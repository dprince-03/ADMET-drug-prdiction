"""Lightning DataModule over the featurised layer.

Reads what `admet data prepare` already wrote; it never computes a feature. The split boundary is
inherited from the fold index on disk, so there is no way to construct a loader that mixes folds
(04-DATA section 9).

Every branch's input travels in one `Data` object, so a batch is assembled once regardless of which
branches a config turns on. The GNN reads `x`/`edge_index`/`edge_attr`, the sequence branch reads
`token_ids`/`token_mask`, the CNN branch reads `fingerprint`/`descriptors`. Carrying all of them
costs a little memory and removes a whole class of bug where the branches disagree about which
molecule is at position *i*.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import lightning as L
import numpy as np
import numpy.typing as npt
import torch
from torch.utils.data import DataLoader
from torch_geometric.data import Data
from torch_geometric.loader import DataLoader as GeoDataLoader

from admet.data.prepare import Fold, load_fold
from admet.featurisers.graph import graph_from_dict
from admet.tasks import is_classification

logger = logging.getLogger(__name__)

SPLITS = ("train", "val", "test")


@dataclass(frozen=True)
class TargetScaler:
    """Standardises a regression target. Fitted on the TRAIN fold only (CLAUDE.md section 6).

    Without this the network spends its budget learning an offset rather than a structure-activity
    relationship. The labels are not centred and their scales differ by orders of magnitude between
    endpoints -- `caco2_wang` sits near -5.2, `ppbr_az` near 87.3, `vdss_lombardo` reaches 700 -- so
    an untrained net predicting zero starts at an MSE of 28, 7600 and worse respectively. One
    learning rate cannot serve all of them.

    Classification targets are left alone: a 0/1 label is already on a sensible scale, and
    standardising it would break `binary_cross_entropy_with_logits`.
    """

    mean: float
    std: float

    @classmethod
    def fit(cls, y: npt.NDArray[np.float64], *, task: str) -> TargetScaler:
        """Fit on labelled entries of the train fold. An identity scaler for classification."""
        if is_classification(task):
            return cls(mean=0.0, std=1.0)
        finite = y[np.isfinite(y)]
        if finite.size == 0:
            return cls(mean=0.0, std=1.0)
        std = float(finite.std())
        # A constant target would divide by zero. Falling back to 1.0 keeps the values finite; the
        # endpoint is degenerate either way and the metric will say so.
        return cls(mean=float(finite.mean()), std=std if std > 1e-12 else 1.0)

    def transform(self, value: float) -> float:
        return (value - self.mean) / self.std

    def inverse(self, values: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
        """Back to the endpoint's own units, so a reported MAE is comparable with the leaderboard."""
        return values * self.std + self.mean

    @property
    def is_identity(self) -> bool:
        return self.mean == 0.0 and self.std == 1.0


def fold_to_graphs(fold: Fold, *, scaler: TargetScaler | None = None) -> list[Data]:
    """One `Data` per molecule, carrying every branch's view of it plus its label.

    The views are the graph itself, `token_ids`/`token_mask` for the sequence branch, `image` for
    the CNN branch (absent when the dataset was prepared without renders), and `fingerprint` and
    `descriptors` for the tabular paths.

    The label is stored as `y` with shape `[1, 1]` rather than `[1]`: PyG concatenates along dim 0
    when batching, so `[1, 1]` gives `[B, 1]`, which is the shape the heads and `masked_loss`
    expect. A bare `[1]` would batch to `[B]` and broadcast against `[B, 1]` predictions to produce
    a `[B, B]` loss -- silently, and with a plausible-looking value.
    """
    graphs: list[Data] = []
    for i, payload in enumerate(fold.graphs):
        data = graph_from_dict(payload)
        raw_label = float(fold.y[i])
        label = raw_label if scaler is None else scaler.transform(raw_label)
        data.y = torch.tensor([[label]], dtype=torch.float32)
        # NaN marks an absent label; the mask is what `masked_loss` reads.
        # Masked on the RAW label: scaling a NaN leaves a NaN, but testing the raw value is the
        # clearer statement of what is being asked.
        data.label_mask = torch.tensor([[not np.isnan(raw_label)]], dtype=torch.bool)
        # Carried so a prediction can be traced back to a molecule. PyG collates a non-tensor
        # attribute into a list, so a batch arrives with `batch.smiles` as list[str]. Without an
        # identity on each row, a predictions file is a column of numbers nobody can join to
        # anything -- no error analysis, no calibration curve, no conformal set.
        data.smiles = fold.smiles[i]
        data.token_ids = torch.as_tensor(fold.token_ids[i], dtype=torch.long).unsqueeze(0)
        data.token_mask = torch.as_tensor(fold.token_mask[i], dtype=torch.long).unsqueeze(0)
        data.fingerprint = torch.as_tensor(fold.fingerprints[i], dtype=torch.float32).unsqueeze(0)
        data.descriptors = torch.as_tensor(fold.descriptors[i], dtype=torch.float32).unsqueeze(0)
        if fold.images is not None:
            # Kept as uint8 all the way to the encoder, which scales it. Converting to float32
            # here would quadruple what a batch holds in memory for no gain.
            data.image = torch.as_tensor(fold.images[i], dtype=torch.uint8).unsqueeze(0)
        if fold.minimol is not None:
            data.minimol = torch.as_tensor(fold.minimol[i], dtype=torch.float32).unsqueeze(0)
        graphs.append(data)
    return graphs


class AdmetDataModule(L.LightningDataModule):
    """One endpoint, one seed. Single-task, per [ADR-0007](../../../docs/adr/0007-single-task-before-multitask.md)."""

    def __init__(
        self,
        dataset: str,
        *,
        featurised_dir: Any,
        processed_dir: Any,
        seed: int = 0,
        batch_size: int = 64,
        num_workers: int = 0,
        shuffle_train: bool = True,
        task: str = "regression",
        cv_folds: int | None = None,
        cv_fold: int | None = None,
    ) -> None:
        super().__init__()
        self.task = task
        self.dataset = dataset
        self.descriptor_dim: int = 0
        self.fingerprint_dim: int = 0
        self.vocab_size: int = 0
        self.has_images: bool = False
        self.has_minimol: bool = False
        self.featurised_dir = featurised_dir
        self.processed_dir = processed_dir
        self.seed = seed
        self.batch_size = batch_size
        self.num_workers = num_workers
        self.shuffle_train = shuffle_train
        # Cross-validated model selection reads `seed{N}/cv{K}_fold{F}` instead of `seed{N}`.
        # Both carry all three splits, so a CV fold CAN serve a test set -- which is why the
        # training loop gates testing on an explicit flag rather than on which fold it loaded.
        self.cv_folds = cv_folds
        self.cv_fold = cv_fold
        self._folds: dict[str, list[Data]] = {}
        self._sizes: dict[str, int] = {}
        self.target_scaler = TargetScaler(mean=0.0, std=1.0)

    def setup(self, stage: str | None = None) -> None:  # noqa: ARG002 (Lightning signature)
        """Load every split once. Cheap -- the features are already on disk."""
        if self._folds:
            return

        folds = {
            split: load_fold(
                self.dataset,
                split=split,
                featurised_dir=self.featurised_dir,
                processed_dir=self.processed_dir,
                seed=self.seed,
                cv_folds=self.cv_folds,
                cv_fold=self.cv_fold,
            )
            for split in SPLITS
        }

        # Fitted on TRAIN ONLY, then applied to validation and test (CLAUDE.md section 6).
        # Fitting on all three, or on train_val before the split, is the most common silent leak
        # in this field -- it hands the model the test fold's mean.
        self.target_scaler = TargetScaler.fit(folds["train"].y, task=self.task)

        # Widths the model must match, read from the featurised layer rather than a config
        # literal. A hand-copied width that disagrees with what is on disk trains happily and
        # reports wrong numbers.
        train = folds["train"]
        self.descriptor_dim = int(train.descriptors.shape[-1])
        self.fingerprint_dim = int(np.prod(train.fingerprints.shape[1:]))
        self.has_images = train.images is not None
        self.has_minimol = train.minimol is not None
        # Read from the vocabulary file the fold was encoded with, not inferred from the ids
        # present. `max(id) + 1` would undersize the embedding whenever the train fold happens not
        # to use the highest-id token, and the first validation molecule that did use it would
        # index past the embedding and abort the run. The vocabulary is already fitted on the
        # train split only (05-MODELS section 3), so reading it keeps that guarantee.
        vocab_path = Path(self.featurised_dir) / self.dataset / f"seed{self.seed}" / "vocab.json"
        self.vocab_size = len(json.loads(vocab_path.read_text(encoding="utf-8")))

        for split, fold in folds.items():
            self._folds[split] = fold_to_graphs(fold, scaler=self.target_scaler)
            self._sizes[split] = len(fold)
        logger.info(
            "%s seed %d: train=%d val=%d test=%d | target scaler mean=%.4f std=%.4f (train fold)",
            self.dataset,
            self.seed,
            self._sizes["train"],
            self._sizes["val"],
            self._sizes["test"],
            self.target_scaler.mean,
            self.target_scaler.std,
        )

    def _loader(self, split: str, *, shuffle: bool) -> DataLoader[Any]:
        if split not in self._folds:
            raise RuntimeError(f"setup() has not run; no {split} fold loaded")
        loader: DataLoader[Any] = GeoDataLoader(
            self._folds[split],
            batch_size=self.batch_size,
            shuffle=shuffle,
            num_workers=self.num_workers,
            # Dropping a trailing batch of one keeps BatchNorm from failing on a single sample.
            # Only ever applied to train: dropping a validation or test molecule would change the
            # number the run reports.
            drop_last=shuffle and self._sizes[split] % self.batch_size == 1,
        )
        return loader

    def train_dataloader(self) -> DataLoader[Any]:
        return self._loader("train", shuffle=self.shuffle_train)

    def val_dataloader(self) -> DataLoader[Any]:
        return self._loader("val", shuffle=False)

    def test_dataloader(self) -> DataLoader[Any]:
        """Read once, at the very end (CLAUDE.md section 5)."""
        return self._loader("test", shuffle=False)

    def size(self, split: str) -> int:
        """Row count for a split, for logging and for the run's record."""
        return self._sizes[split]

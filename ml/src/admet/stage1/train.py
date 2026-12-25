"""Run one stage-1 objective and write a checkpoint with its card (ADR-0014).

The checkpoint produced here is the thing stage 2 starts from. It is ours: trained by this code,
on this hardware, from unlabelled structures. No third-party weights are loaded at any point.
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import torch
from torch.utils.data import DataLoader, random_split

from admet.featurisers.graph import edge_feature_dim, node_feature_dim
from admet.featurisers.vocab import build_vocab, save_vocab
from admet.seeding import seed_everything
from admet.stage1.corpus import (
    ContrastiveImageDataset,
    MaskedAtomDataset,
    SmilesLanguageDataset,
    load_stage1_smiles,
)
from admet.stage1.objectives import (
    ContrastiveImagePretrainer,
    MaskedAtomPretrainer,
    SmilesLanguageModel,
)
from admet.training.loop import git_sha

logger = logging.getLogger(__name__)

OBJECTIVES = ("gnn", "lstm", "cnn")

#: Held out from the corpus to watch for overfitting. Not a test set -- stage 1 has no test, since
#: its loss is not a result, only a signal that the objective is being learned.
VALIDATION_FRACTION = 0.02


@dataclass(frozen=True)
class Stage1Card:
    """What produced a checkpoint. Written beside it (14-MODEL-ARTIFACTS)."""

    objective: str
    corpus: str
    corpus_size: int
    n_train: int
    n_val: int
    epochs: int
    best_val_loss: float
    final_train_loss: float
    batch_size: int
    seed: int
    git_sha: str
    created: str
    checkpoint: str
    note: str = (
        "Trained by this project on unlabelled structures. No third-party weights "
        "(ADR-0014). Stage-1 loss is a training signal, not a reported result."
    )


def _build(
    objective: str, smiles: list[str], *, image_size: int, batch_size: int
) -> tuple[Any, Any, dict[str, int] | None]:
    """The module and dataset for one objective."""
    if objective == "gnn":
        return (
            MaskedAtomPretrainer(node_dim=node_feature_dim(), edge_dim=edge_feature_dim()),
            MaskedAtomDataset(smiles),
            None,
        )
    if objective == "lstm":
        # Built over the whole stage-1 corpus. There is no train/test boundary to respect here --
        # the corpus is unlabelled and disjoint from every TDC test split by construction
        # (data/zinc.py). The stage-2 vocabulary stays separate and train-fold-only.
        vocab = build_vocab(smiles)
        return (
            SmilesLanguageModel(vocab_size=len(vocab)),
            SmilesLanguageDataset(smiles, vocab=vocab),
            vocab,
        )
    if objective == "cnn":
        if batch_size < 2:
            raise ValueError("the contrastive objective needs a batch of at least 2")
        return (
            ContrastiveImagePretrainer(),
            ContrastiveImageDataset(smiles, size=image_size),
            None,
        )
    raise ValueError(f"unknown objective {objective!r}; expected one of {list(OBJECTIVES)}")


def train_stage1(
    objective: str,
    *,
    corpus: Path,
    out_dir: Path,
    limit: int | None = None,
    epochs: int = 10,
    batch_size: int = 64,
    num_workers: int = 4,
    image_size: int = 224,
    seed: int = 0,
    precision: str = "bf16-mixed",
) -> Stage1Card:
    """Train one objective and write `<objective>.ckpt` plus its card."""
    import lightning as L
    from lightning.pytorch.callbacks import ModelCheckpoint
    from torch_geometric.loader import DataLoader as GeoDataLoader

    if objective not in OBJECTIVES:
        raise ValueError(f"unknown objective {objective!r}; expected one of {list(OBJECTIVES)}")

    seed_everything(seed)
    smiles = load_stage1_smiles(corpus, limit=limit)
    if len(smiles) < 10:
        raise ValueError(f"stage-1 corpus has only {len(smiles)} molecules; nothing to learn")

    module, dataset, vocab = _build(
        objective, smiles, image_size=image_size, batch_size=batch_size
    )

    n_val = max(1, int(len(dataset) * VALIDATION_FRACTION))
    n_train = len(dataset) - n_val
    train_set, val_set = random_split(
        dataset, [n_train, n_val], generator=torch.Generator().manual_seed(seed)
    )

    loader_cls = GeoDataLoader if objective == "gnn" else DataLoader
    train_loader = loader_cls(
        train_set, batch_size=batch_size, shuffle=True, num_workers=num_workers, drop_last=True
    )
    val_loader = loader_cls(
        val_set, batch_size=batch_size, shuffle=False, num_workers=num_workers
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    checkpoint = ModelCheckpoint(
        dirpath=str(out_dir),
        filename=objective,
        monitor="stage1/val_loss",
        mode="min",
        save_top_k=1,
        enable_version_counter=False,
    )

    trainer = L.Trainer(
        max_epochs=epochs,
        accelerator="auto",
        devices=1,
        precision=precision,  # type: ignore[arg-type]
        callbacks=[checkpoint],
        gradient_clip_val=1.0,
        log_every_n_steps=50,
        enable_progress_bar=False,
    )
    trainer.fit(module, train_loader, val_loader)

    if vocab is not None:
        # Saved beside the checkpoint: the embedding is meaningless without the vocabulary that
        # produced its row order.
        save_vocab(vocab, out_dir / f"{objective}_vocab.json")

    card = Stage1Card(
        objective=objective,
        corpus=str(corpus),
        corpus_size=len(smiles),
        n_train=n_train,
        n_val=n_val,
        epochs=trainer.current_epoch,
        best_val_loss=float(checkpoint.best_model_score)
        if checkpoint.best_model_score is not None
        else float("nan"),
        final_train_loss=float(
            trainer.callback_metrics.get("stage1/train_loss", torch.tensor(float("nan")))
        ),
        batch_size=batch_size,
        seed=seed,
        git_sha=git_sha(),
        created=datetime.now(UTC).isoformat(timespec="seconds"),
        checkpoint=checkpoint.best_model_path or str(out_dir / f"{objective}.ckpt"),
    )
    card_path = out_dir / f"{objective}_card.json"
    card_path.write_text(json.dumps(asdict(card), indent=2), encoding="utf-8")
    logger.info(
        "stage-1 %s: best val loss %.4f over %d epochs; card at %s",
        objective,
        card.best_val_loss,
        card.epochs,
        card_path,
    )
    return card


def load_stage1_encoder(
    module: Any, checkpoint: Path, *, branch: str, strict: bool = False
) -> int:
    """Copy stage-1 encoder weights into a stage-2 module. Returns the number of tensors adopted.

    Non-strict by design. The stage-2 model is a different shape: it carries a head, a trunk and
    possibly three other branches that stage 1 never saw, and the LSTM is bidirectional where
    stage 1 was not. Matching tensors by name and shape, and reporting the count, is honest about
    a partial transfer where `load_state_dict(strict=True)` would simply fail.

    A count of zero means nothing transferred, which is reported as a warning rather than passing
    silently -- a "stage1" run that secretly trained from scratch would quietly invalidate the
    entire regime axis of the ablation grid.
    """
    state = torch.load(checkpoint, map_location="cpu", weights_only=False)
    source: dict[str, torch.Tensor] = state.get("state_dict", state)

    prefix = {"gnn": "encoder.", "cnn": "encoder.", "lstm": ""}[branch]
    target_attr = {"gnn": "gnn", "cnn": "image", "lstm": "sequence"}[branch]
    target = getattr(module, target_attr, None)
    if target is None:
        raise ValueError(f"module has no {target_attr} branch to load stage-1 weights into")

    destination = target.state_dict()
    adopted: dict[str, torch.Tensor] = {}
    for name, tensor in source.items():
        key = name[len(prefix):] if prefix and name.startswith(prefix) else name
        if key in destination and destination[key].shape == tensor.shape:
            adopted[key] = tensor

    if not adopted:
        logger.warning(
            "no stage-1 tensors matched the %s branch from %s; this run would train from "
            "scratch while being recorded as stage1",
            branch,
            checkpoint,
        )
        if strict:
            raise ValueError(f"no stage-1 tensors matched the {branch} branch from {checkpoint}")
    else:
        target.load_state_dict(adopted, strict=False)
        logger.info(
            "adopted %d/%d stage-1 tensors into the %s branch",
            len(adopted),
            len(destination),
            branch,
        )
    return len(adopted)


__all__ = ["OBJECTIVES", "Stage1Card", "load_stage1_encoder", "train_stage1"]

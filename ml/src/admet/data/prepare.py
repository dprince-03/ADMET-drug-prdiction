"""Phase 1 orchestration: raw CSV -> processed parquet -> featurised tensors.

Featurisation happens once, to disk, never inside a dataloader (04-DATA section 9). The layer is
split in two because of CLAUDE.md section 6:

``data/featurised/<dataset>/``
    Molecule-level artefacts -- graphs, fingerprints, unscaled descriptors, token strings. These
    are pure functions of the molecule, so they are identical for every seed and written once.

``data/featurised/<dataset>/seed<k>/``
    Fold-level artefacts -- the token vocabulary, the fitted descriptor scaler, the encoded token
    ids and the scaled descriptors. Every one of these is fitted on the train fold, and the
    train/validation carve-out varies by seed, so sharing them across seeds would leak one fold's
    statistics into another's.

Keeping the second group out of the first is the difference between a cache and a leak.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import pandas as pd
import torch

from admet.data.clean import (
    assert_no_leakage,
    clean_dataset,
    resolve_cross_split_duplicates,
    summarise_drops,
    write_drop_log,
)
from admet.data.splits import scaffold_kfold, scaffold_split, tdc_train_valid_split
from admet.featurisers.descriptors import (
    apply_scaler,
    descriptor_names,
    featurise_descriptors,
    fit_scaler,
    select_columns,
)
from admet.featurisers.fingerprint import featurise_fingerprint
from admet.featurisers.graph import featurise_graph, graph_to_dict
from admet.featurisers.image import featurise_image, image_shape
from admet.featurisers.minimol_embed import (
    check_alignment,
    embedding_path,
    load_embedding_rows,
)
from admet.featurisers.tokens import encode, tokenise, would_truncate
from admet.featurisers.vocab import build_vocab, save_vocab

logger = logging.getLogger(__name__)

SPLITS = ("train_val", "test")


@dataclass(frozen=True)
class PrepareReport:
    """What one endpoint's preparation did. Printed by the CLI and asserted by the gate."""

    dataset: str
    raw_rows: int
    dropped: int
    merged: int
    cleaned_rows: int
    train_rows: int
    val_rows: int
    test_rows: int
    vocab_size: int
    descriptor_columns: int
    truncated: int
    drop_log_hash: str

    def reconciles(self) -> bool:
        """Whether raw == cleaned + dropped + merged.

        The phase 1 gate requires the gap between the published size and the trained size to be
        explainable. This is that arithmetic, checked rather than described.
        """
        return self.raw_rows == self.cleaned_rows + self.dropped + self.merged


def _get(config: Any, key: str, default: Any = None) -> Any:
    if isinstance(config, dict):
        return config.get(key, default)
    return getattr(config, key, default)


def load_raw(dataset: str, raw_dir: Path) -> pd.DataFrame:
    """Read one endpoint's two TDC CSVs and tag each row with its official split.

    The CSVs are read directly rather than through PyTDC. The files on disk ARE the benchmark
    group's own, and reading them here keeps the pipeline working without a network round trip or
    a PyTDC version in the path -- while the split tag still comes from which file a row was in,
    never from a local resplit (CLAUDE.md section 2).
    """
    frames = []
    for split in SPLITS:
        path = raw_dir / "admet_group" / dataset / f"{split}.csv"
        if not path.is_file():
            raise FileNotFoundError(
                f"{path} is missing. Run `admet data download` first; if that fails, the TDC "
                f"source may be unavailable (see 12-RISKS R-14)."
            )
        frame = pd.read_csv(path)
        frame["split"] = split
        frames.append(frame)
    return pd.concat(frames, ignore_index=True)


def _featurise_molecules(
    smiles: list[str], *, featuriser_cfg: Any
) -> tuple[
    list[dict[str, Any]],
    npt.NDArray[np.uint8],
    npt.NDArray[np.float64],
    list[list[str]],
]:
    """Compute the seed-independent artefacts for every surviving molecule.

    A failure here is fatal rather than a drop: these molecules already passed cleaning, so a
    featuriser that cannot handle one means the featuriser and the cleaner disagree about what is
    valid, and silently dropping the row would hide that.
    """
    graphs: list[dict[str, Any]] = []
    fingerprints = np.zeros((len(smiles), *_fp_shape(featuriser_cfg)), dtype=np.uint8)
    descriptors = np.zeros((len(smiles), len(descriptor_names())), dtype=np.float64)
    token_lists: list[list[str]] = []

    for index, molecule in enumerate(smiles):
        graphs.append(graph_to_dict(featurise_graph(molecule, config=featuriser_cfg)))
        fingerprints[index] = featurise_fingerprint(molecule, config=featuriser_cfg)
        descriptors[index] = featurise_descriptors(molecule)
        token_lists.append(tokenise(molecule))

    return graphs, fingerprints, descriptors, token_lists


def _render_images(smiles: list[str], *, featuriser_cfg: Any) -> npt.NDArray[np.uint8]:
    """Render every molecule to a greyscale depiction for the CNN branch (ADR-0014).

    Kept out of `_featurise_molecules` and written as its own artefact deliberately. Rendering is
    the slowest featuriser by an order of magnitude and the only one measured in gigabytes, so it
    must be reusable and skippable on its own -- a dataset prepared before the CNN branch existed
    should not have its graphs and fingerprints recomputed just to gain images.
    """
    channels, height, width = image_shape(_get(featuriser_cfg, "image", None))
    images = np.zeros((len(smiles), channels, height, width), dtype=np.uint8)
    for index, molecule in enumerate(smiles):
        images[index] = featurise_image(molecule, size=height)
    return images


def _fp_shape(featuriser_cfg: Any) -> tuple[int, ...]:
    node = _get(featuriser_cfg, "fingerprint", None)
    shape = _get(node, "shape", (1, 32, 64)) if node is not None else (1, 32, 64)
    return tuple(int(v) for v in shape)


def fold_dir_name(*, seed: int, cv_folds: int | None = None, cv_fold: int | None = None) -> str:
    """Where one fold's artefacts live, under the dataset's featurised directory.

    ``seed{N}`` for the ordinary fold the reported score comes from, and
    ``seed{N}/cv{K}_fold{i}`` for a cross-validation fold used only to choose a stopping epoch.
    The two are kept in separate directories on purpose: a CV fold has its own scaler and vocabulary
    fitted on less data, so loading one in place of the other would quietly change what a reported
    number means.
    """
    if cv_folds is None and cv_fold is None:
        return f"seed{seed}"
    if cv_folds is None or cv_fold is None:
        raise ValueError("cv_folds and cv_fold must be given together")
    return f"seed{seed}/cv{cv_folds}_fold{cv_fold}"


def prepare_dataset(
    dataset: str,
    *,
    raw_dir: Path,
    processed_dir: Path,
    featurised_dir: Path,
    drop_log: Path,
    clean_cfg: Any,
    featuriser_cfg: Any,
    task: str = "regression",
    seed: int = 0,
    val_fraction: float = 0.1,
    use_tdc_split: bool = True,
    reuse_molecule_features: bool = True,
    write_drops: bool = True,
    cv_folds: int | None = None,
    cv_fold: int | None = None,
) -> PrepareReport:
    """Clean and featurise one endpoint end to end. Returns the reconciliation report.

    ``use_tdc_split`` takes the train/validation partition from TDC's own ``get_train_valid_split``
    rather than carving one locally; it is the default because anything compared with the
    leaderboard must use the supplied split (CLAUDE.md section 2). ``val_fraction`` is then
    ignored -- TDC holds out 0.125 and that is not ours to change.

    ``reuse_molecule_features`` skips recomputing the seed-independent artefacts when they are
    already on disk and the row count matches. Five seeds otherwise recompute ~200 descriptors for
    every molecule five times over, for a result that is identical by construction.
    """
    raw = load_raw(dataset, raw_dir)
    logger.info("%s: %d raw rows", dataset, len(raw))

    cleaned, drops = clean_dataset(raw, config=clean_cfg, dataset=dataset, task=task)
    # Count absorbed replicates BEFORE the cross-split step. A row removed there carries its
    # own absorbed replicates out of the frame with it, so measuring afterwards loses them and
    # the reconciliation below stops closing -- which is how this was caught.
    merged = int(cleaned["n_replicates"].sum() - len(cleaned)) if not cleaned.empty else 0

    cleaned, cross_drops = resolve_cross_split_duplicates(
        cleaned,
        dataset=dataset,
        policy=str(_get(clean_cfg, "cross_split_duplicates", "drop_from_train")),
    )
    drops.extend(cross_drops)
    assert_no_leakage(cleaned, dataset=dataset)
    # Cleaning does not depend on the seed, so a multi-seed run writes the log once. Writing it
    # per seed would multiply every drop by the number of seeds.
    drop_hash = write_drop_log(drops, drop_log) if write_drops else ""

    processed_dir.mkdir(parents=True, exist_ok=True)
    cleaned.to_parquet(processed_dir / f"{dataset}.parquet", index=False)

    # ---- seed-independent artefacts -------------------------------------------------------
    out = featurised_dir / dataset
    out.mkdir(parents=True, exist_ok=True)
    smiles = cleaned["smiles"].tolist()
    cached = (
        reuse_molecule_features
        and (out / "graphs.pt").is_file()
        and (out / "fingerprints.npy").is_file()
        and (out / "descriptors_raw.npy").is_file()
        and len(np.load(out / "fingerprints.npy", mmap_mode="r")) == len(smiles)
    )
    if cached:
        logger.info("%s: reusing molecule-level features (%d rows)", dataset, len(smiles))
        graphs = torch.load(out / "graphs.pt", weights_only=False)
        fingerprints = np.load(out / "fingerprints.npy")
        raw_descriptors = np.load(out / "descriptors_raw.npy")
        token_lists = [tokenise(s) for s in smiles]
    else:
        graphs, fingerprints, raw_descriptors, token_lists = _featurise_molecules(
            smiles, featuriser_cfg=featuriser_cfg
        )
        torch.save(graphs, out / "graphs.pt")
        np.save(out / "fingerprints.npy", fingerprints)
        np.save(out / "descriptors_raw.npy", raw_descriptors)
        (out / "descriptor_names.json").write_text(
            json.dumps(list(descriptor_names()), indent=1), encoding="utf-8"
        )

    # Images are gated on their own file, not on `cached`: see `_render_images`.
    image_cfg = _get(featuriser_cfg, "image", None)
    want_images = bool(_get(image_cfg, "enabled", True)) if image_cfg is not None else True
    image_path = out / "images.npy"
    images_cached = (
        reuse_molecule_features
        and image_path.is_file()
        and len(np.load(image_path, mmap_mode="r")) == len(smiles)
    )
    if want_images and not images_cached:
        logger.info("%s: rendering %d depictions for the CNN branch", dataset, len(smiles))
        np.save(image_path, _render_images(smiles, featuriser_cfg=featuriser_cfg))
    elif want_images:
        logger.info("%s: reusing %d rendered depictions", dataset, len(smiles))

    # ---- fold-level artefacts, per seed ---------------------------------------------------
    train_val = cleaned[cleaned["split"] == "train_val"].reset_index(drop=True)
    test = cleaned[cleaned["split"] == "test"].reset_index(drop=True)
    if cv_folds is not None or cv_fold is not None:
        # Cross-validated model SELECTION, for small imbalanced endpoints. Each fold is
        # written as a complete fold of its own -- its own descriptor scaler, keep-mask and
        # token vocabulary, all fitted on that fold's train side alone. Sharing the
        # seed-level scaler across folds would fit it on rows that then serve as validation,
        # which is the silent leak CLAUDE.md section 6 exists to prevent. The cost is K times
        # the featurisation; the alternative is a selection signal contaminated by the thing
        # it selects on.
        if cv_folds is None or cv_fold is None:
            raise ValueError("cv_folds and cv_fold must be given together")
        if not 0 <= cv_fold < cv_folds:
            raise ValueError(f"cv_fold must lie in [0, {cv_folds}), got {cv_fold}")
        train, validation = scaffold_kfold(train_val, folds=cv_folds, seed=seed)[cv_fold]
    elif use_tdc_split:
        train, validation = tdc_train_valid_split(
            train_val, dataset=dataset, seed=seed, raw_dir=raw_dir
        )
    else:
        train, validation = scaffold_split(train_val, val_fraction=val_fraction, seed=seed)

    # Row positions in the molecule-level arrays, so the fold files are indices rather than
    # duplicated tensors. One copy of each graph on disk, whatever the seed.
    position = {key: i for i, key in enumerate(cleaned["inchikey"])}
    fold_index = {
        "train": [position[k] for k in train["inchikey"]],
        "val": [position[k] for k in validation["inchikey"]],
        "test": [position[k] for k in test["inchikey"]],
    }

    seed_dir = out / fold_dir_name(seed=seed, cv_folds=cv_folds, cv_fold=cv_fold)
    seed_dir.mkdir(parents=True, exist_ok=True)
    (seed_dir / "fold_index.json").write_text(json.dumps(fold_index, indent=1), encoding="utf-8")

    tokens_cfg = _get(featuriser_cfg, "tokens", None)
    max_len = int(_get(tokens_cfg, "max_len", 128))
    specials = list(_get(tokens_cfg, "specials", ["<pad>", "<unk>", "<bos>", "<eos>"]))
    min_frequency = int(_get(tokens_cfg, "min_frequency", 1))

    # TRAIN FOLD ONLY. Not train_val, not the whole dataset.
    vocab = build_vocab(
        [smiles[i] for i in fold_index["train"]],
        specials=specials,
        min_frequency=min_frequency,
    )
    save_vocab(vocab, seed_dir / "vocab.json")

    ids = np.zeros((len(smiles), max_len), dtype=np.int64)
    masks = np.zeros((len(smiles), max_len), dtype=np.int64)
    truncated = 0
    for index, tokens in enumerate(token_lists):
        if would_truncate(tokens, max_len=max_len):
            truncated += 1
        row_ids, row_mask = encode(tokens, vocab=vocab, max_len=max_len)
        ids[index] = row_ids
        masks[index] = row_mask
    np.save(seed_dir / "token_ids.npy", ids)
    np.save(seed_dir / "token_mask.npy", masks)
    if truncated:
        logger.warning(
            "%s: %d molecule(s) exceeded max_len=%d and were truncated", dataset, truncated, max_len
        )

    # TRAIN FOLD ONLY, again. Column selection and scaler statistics both.
    descriptors_cfg = _get(featuriser_cfg, "descriptors", None)
    train_descriptors = raw_descriptors[fold_index["train"]]
    keep = select_columns(
        train_descriptors,
        drop_non_finite=bool(_get(descriptors_cfg, "drop_non_finite", True)),
        drop_constant=bool(_get(descriptors_cfg, "drop_constant", True)),
    )
    scaler = fit_scaler(train_descriptors[:, keep])
    scaled = apply_scaler(scaler, np.nan_to_num(raw_descriptors[:, keep], nan=0.0))
    np.save(seed_dir / "descriptors.npy", scaled.astype(np.float32))
    np.save(seed_dir / "descriptor_keep.npy", keep)

    import joblib

    joblib.dump(scaler, seed_dir / "descriptor_scaler.joblib")

    report = PrepareReport(
        dataset=dataset,
        raw_rows=len(raw),
        dropped=len(drops),
        merged=merged,
        cleaned_rows=len(cleaned),
        train_rows=len(train),
        val_rows=len(validation),
        test_rows=len(test),
        vocab_size=len(vocab),
        descriptor_columns=int(keep.sum()),
        truncated=truncated,
        drop_log_hash=drop_hash,
    )
    if not report.reconciles():
        raise ValueError(
            f"{dataset}: row arithmetic does not reconcile -- {report.raw_rows} raw != "
            f"{report.cleaned_rows} cleaned + {report.dropped} dropped + {report.merged} merged. "
            f"The drop count must be explainable (phase 1 gate)."
        )
    logger.info(
        "%s: %d raw -> %d cleaned (%d dropped, %d merged); train/val/test = %d/%d/%d",
        dataset,
        report.raw_rows,
        report.cleaned_rows,
        report.dropped,
        report.merged,
        report.train_rows,
        report.val_rows,
        report.test_rows,
    )
    return report


def drop_summary_frame(drop_log: Path) -> pd.DataFrame:
    """Re-read the drop log and summarise it by dataset and reason."""
    if not drop_log.is_file():
        return summarise_drops([])
    frame = pd.read_csv(drop_log, dtype=str, keep_default_na=False)
    if frame.empty:
        return summarise_drops([])
    return (
        frame.groupby(["dataset", "reason"], sort=True)
        .size()
        .reset_index(name="count")
        .sort_values(["dataset", "count"], ascending=[True, False], ignore_index=True)
    )


@dataclass(frozen=True)
class Fold:
    """One fold's features, as written by :func:`prepare_dataset` and read back.

    Everything here is already featurised. Nothing in this class computes a feature -- that is the
    point of writing the layer to disk once (04-DATA section 9).
    """

    dataset: str
    split: str
    graphs: list[dict[str, Any]]
    fingerprints: npt.NDArray[np.uint8]
    descriptors: npt.NDArray[np.float32]
    token_ids: npt.NDArray[np.int64]
    token_mask: npt.NDArray[np.int64]
    y: npt.NDArray[np.float64]
    smiles: list[str]
    images: npt.NDArray[np.uint8] | None = None
    """Rendered depictions, or None when the dataset was prepared without them.

    Optional rather than required so a GNN-only or XGBoost-only run needs no 4 GB of renders. A
    model that asks for the CNN branch without them fails loudly in the data module instead.
    """

    minimol: npt.NDArray[np.float32] | None = None
    """MiniMol embeddings, `[n, 512]`, or None when they have not been extracted.

    Optional for the same reason as `images`: they come from a separate environment
    (`envs/minimol-requirements.txt`), so a run that does not use the branch must not require
    them. A model that asks for the MiniMol branch without them fails loudly in the data module.
    """

    def __len__(self) -> int:
        return len(self.smiles)


def load_fold(
    dataset: str,
    *,
    split: str,
    featurised_dir: Path,
    processed_dir: Path,
    seed: int = 0,
    cv_folds: int | None = None,
    cv_fold: int | None = None,
) -> Fold:
    """Read one fold back off disk.

    ``split`` is ``train``, ``val`` or ``test``. Note that ``train`` and ``val`` exist only
    relative to a seed: they are the carve-out of ``train_val``, so asking for them without the
    seed that produced them is meaningless.
    """
    if split not in {"train", "val", "test"}:
        raise ValueError(f"split must be train, val or test, got {split!r}")

    root = featurised_dir / dataset
    seed_dir = root / fold_dir_name(seed=seed, cv_folds=cv_folds, cv_fold=cv_fold)
    if not seed_dir.is_dir():
        raise FileNotFoundError(
            f"{seed_dir} is missing. Run `admet data prepare --dataset {dataset} --seed {seed}`."
        )

    index: list[int] = json.loads((seed_dir / "fold_index.json").read_text())[split]
    frame = pd.read_parquet(processed_dir / f"{dataset}.parquet")

    graphs: list[dict[str, Any]] = torch.load(root / "graphs.pt", weights_only=False)
    fingerprints = np.load(root / "fingerprints.npy")
    descriptors = np.load(seed_dir / "descriptors.npy")
    token_ids = np.load(seed_dir / "token_ids.npy")
    token_mask = np.load(seed_dir / "token_mask.npy")

    # Memory-mapped, then indexed: that materialises only this fold's rows rather than the whole
    # render. For the largest endpoint the difference is ~450 MB against 660 MB per fold, and it
    # keeps three folds of cyp2d6_veith comfortably inside RAM.
    image_path = root / "images.npy"
    images: npt.NDArray[np.uint8] | None = None
    if image_path.is_file():
        images = np.asarray(np.load(image_path, mmap_mode="r")[index], dtype=np.uint8)

    # MiniMol embeddings are written by a script in another environment, so they may simply not
    # be there. Checked for alignment first: the matrix is indexed by row position, and a matrix
    # computed from a different set of molecules would pair each row with another molecule's
    # representation without changing a single shape.
    minimol: npt.NDArray[np.float32] | None = None
    if embedding_path(dataset, root=featurised_dir).is_file():
        check_alignment(dataset, frame["smiles"].tolist(), root=featurised_dir)
        minimol = load_embedding_rows(dataset, index, root=featurised_dir)

    return Fold(
        dataset=dataset,
        split=split,
        graphs=[graphs[i] for i in index],
        fingerprints=fingerprints[index],
        descriptors=descriptors[index],
        token_ids=token_ids[index],
        token_mask=token_mask[index],
        y=frame["y"].to_numpy()[index],
        smiles=[frame["smiles"].iloc[i] for i in index],
        images=images,
        minimol=minimol,
    )

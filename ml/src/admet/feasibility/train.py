"""Train the retrosynthesis model and evaluate it with beam search."""

from __future__ import annotations

import json
import logging
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

import lightning.pytorch as pl
import torch
from lightning.pytorch.callbacks import EarlyStopping, ModelCheckpoint
from lightning.pytorch.loggers import CSVLogger

from admet.feasibility.beam import beam_search, beams_to_smiles
from admet.feasibility.data import CANONICAL_UNVERIFIED
from admet.feasibility.dataset import load_split, make_loader
from admet.feasibility.eval import RetroMetrics, top_k_accuracy, verify_decode
from admet.feasibility.lit_module import RetrosynthesisModule
from admet.feasibility.scoring import candidates_from_beam, score_beam
from admet.feasibility.vocab import ReactionVocab, build_vocab
from admet.seeding import seed_everything

logger = logging.getLogger(__name__)


@dataclass
class RetroCard:
    """What a trained feasibility model is, recorded next to its weights."""

    task: str
    target: str
    source: str
    n_train: int
    n_valid: int
    n_test: int
    vocab_size: int
    parameters: int
    epochs_run: int
    split_note: str
    #: Which partition the splits came from. Recorded because top-k is only comparable with
    #: published numbers under "canonical", and the card travels with the weights.
    split_rule: str = "unknown"
    #: The epoch the kept checkpoint came from, and its validation loss. `epochs_run` alone is
    #: ambiguous: with early stopping it is the stopping epoch, which is NOT the best epoch, and
    #: reading it as the latter is exactly the mistake the 2026-12-26 run invited.
    best_epoch: int = -1
    best_val_loss: float = float("nan")


def _split_note(split_rule: str) -> str:
    """The comparability caveat that belongs with this partition, stated on the card itself."""
    if split_rule == "canonical":
        return (
            "the canonical USPTO-50k partition, reproduced from retrosim's get_data.py and "
            "verified against the published 40008/5001/5007; top-k IS comparable with published "
            "USPTO-50k numbers, which are measured on this same partition -- including its "
            "train/test product overlap"
        )
    if split_rule == "product_hash":
        return (
            "split hashed from the product, NOT the published partition; no product spans train "
            "and test, and top-k is not directly comparable with published USPTO-50k numbers"
        )
    if split_rule == CANONICAL_UNVERIFIED:
        return (
            "the canonical RULE applied to something that is not the canonical corpus, so the "
            "published partition was not reproduced and could not be verified; top-k from this "
            "model is NOT comparable with published USPTO-50k numbers"
        )
    return f"unrecognised split rule {split_rule!r}; comparability unknown"


def _best_epoch(best_model_path: str) -> int:
    """The epoch of the kept checkpoint, read from the filename ModelCheckpoint wrote.

    Returns -1 when it cannot be read rather than guessing: a wrong epoch on the card is worse
    than an absent one, because the card is what a later reader trusts.
    """
    stem = Path(best_model_path).stem
    for field in stem.split("-"):
        if field.isdigit():
            return int(field)
    return -1


def train_retrosynthesis(
    reactions: Path,
    out_dir: Path,
    *,
    seed: int = 0,
    max_epochs: int = 100,
    batch_size: int = 64,
    accumulate: int = 4,
    patience: int = 10,
    hidden_size: int = 512,
    num_layers: int = 3,
    embedding_dim: int = 256,
    limit_train_batches: float | int | None = None,
) -> RetroCard:
    """Train on USPTO-50k. The target is a reactant SMILES; it is never a score.

    `accumulate` reaches 13-FEASIBILITY section 5's effective batch of 256 from a physical 64,
    since this is the only model in the project that strains the GPU's memory.
    """
    seed_everything(seed)
    out_dir.mkdir(parents=True, exist_ok=True)

    train = load_split(reactions, "train")
    valid = load_split(reactions, "valid")
    test = load_split(reactions, "test")

    # Read from the data rather than passed in, so the card cannot disagree with the partition
    # the model was actually trained on.
    split_rule = str(train["split_rule"].iloc[0]) if "split_rule" in train.columns else "unknown"
    logger.info("split rule: %s", split_rule)

    # Vocabulary from TRAIN ONLY: a symbol first seen in test must arrive as <unk>, not as a
    # token the model was quietly given an embedding for (CLAUDE.md section 6's discipline).
    vocab = build_vocab([*train["product"], *train["reactants"]])
    vocab.save(out_dir / "vocab.json")
    logger.info("vocabulary: %d tokens from the training split", len(vocab))

    module = RetrosynthesisModule(
        vocab,
        embedding_dim=embedding_dim,
        hidden_size=hidden_size,
        num_layers=num_layers,
    )
    logger.info("model: %.1fM parameters", module.model.parameter_count / 1e6)

    checkpoint = ModelCheckpoint(
        dirpath=out_dir / "checkpoints",
        filename="retro-{epoch:03d}-{val/loss:.4f}",
        monitor="val/loss",
        mode="min",
        save_top_k=1,
        auto_insert_metric_name=False,
    )
    # A PER-EPOCH RECORD, always on. The 2026-12-26 run was configured `logger=False`, and with
    # `save_top_k=1` deleting every superseded checkpoint the only surviving trace of its loss
    # curve was one filename. "Where did training stop and was the loss still falling?" then had
    # to be reconstructed from callback arithmetic instead of read off an artefact. CSVLogger
    # rather than the stack table's MLflow because this needs no server and cannot fail a
    # three-hour run; MLflow stays correct for the ADMET loop, which has a tracking URI.
    csv_logger = CSVLogger(save_dir=str(out_dir), name="logs")
    trainer = pl.Trainer(
        max_epochs=max_epochs,
        accelerator="auto",
        devices=1,
        precision="bf16-mixed" if torch.cuda.is_available() else "32-true",
        gradient_clip_val=1.0,
        accumulate_grad_batches=accumulate,
        callbacks=[
            checkpoint,
            EarlyStopping(monitor="val/loss", mode="min", patience=patience),
        ],
        logger=csv_logger,
        log_every_n_steps=50,
        enable_progress_bar=False,
        limit_train_batches=limit_train_batches or 1.0,
    )
    trainer.fit(
        module,
        make_loader(train, vocab, batch_size=batch_size, shuffle=True),
        make_loader(valid, vocab, batch_size=batch_size),
    )

    card = RetroCard(
        task="one-step retrosynthesis",
        target="reactant SMILES (a measured reaction), never a synthesisability score",
        source="USPTO-50k via retrosim",
        n_train=len(train),
        n_valid=len(valid),
        n_test=len(test),
        vocab_size=len(vocab),
        parameters=module.model.parameter_count,
        epochs_run=trainer.current_epoch,
        split_note=_split_note(split_rule),
        split_rule=split_rule,
        best_epoch=_best_epoch(checkpoint.best_model_path),
        best_val_loss=(
            float(checkpoint.best_model_score)
            if checkpoint.best_model_score is not None
            else float("nan")
        ),
    )
    (out_dir / "retro_card.json").write_text(json.dumps(asdict(card), indent=2), encoding="utf-8")
    return card


@torch.no_grad()
def evaluate_retrosynthesis(
    module: RetrosynthesisModule,
    reactions: Path,
    *,
    split: str = "test",
    width: int = 10,
    limit: int | None = None,
    batch_size: int = 16,
    building_blocks: frozenset[str] | None = None,
    catalogue_name: str | None = None,
    exclude_products: frozenset[str] | None = None,
) -> RetroMetrics:
    """Beam-decode `split` and report top-k, the invalid rate and the three-way verdict.

    `limit` exists because a width-10 beam over ~5,000 test products is slow; a truncated run is
    reported with its own n_examples so a partial evaluation cannot be mistaken for a full one.

    `exclude_products` drops contaminated products before decoding. Under the canonical partition
    some test products also appear in train -- a property of the published benchmark, not of this
    pipeline -- and top-k over those is recall, not prediction.

    `building_blocks` decides the `feasible` bucket. With none, nothing is purchasable and every
    parsing candidate is `one_step_short` by construction, so `catalogue_name` is recorded
    alongside the counts and a verdict distribution without one must not be read as a
    purchasability rate.
    """
    frame = load_split(reactions, split)
    if exclude_products:
        before = len(frame)
        frame = frame[~frame["product"].isin(exclude_products)].reset_index(drop=True)
        logger.info(
            "excluded %d of %d %s products as contaminated; %d remain",
            before - len(frame),
            before,
            split,
            len(frame),
        )
    if limit is not None:
        frame = frame.head(limit)

    vocab: ReactionVocab = module.vocab
    module.eval()

    predictions: list[list[str]] = []
    targets: list[str] = [str(value) for value in frame["reactants"]]
    verdicts: Counter[str] = Counter()

    loader = make_loader(frame, vocab, batch_size=batch_size, num_workers=0)
    for batch in loader:
        beams = beam_search(
            module.model,
            batch["source"].to(module.device),
            batch["source_lengths"],
            vocab,
            width=width,
        )
        predictions.extend(beams_to_smiles(row, vocab) for row in beams)
        # The product-facing verdict, from the SAME decode as top-k. Computed here rather than in
        # a second pass so the two numbers cannot disagree -- and so `score_beam` is reached by
        # the pipeline at all. Until 2026-12-28 it was called from tests only (section 7).
        for row in beams:
            verdicts[
                score_beam(
                    candidates_from_beam(row, vocab), building_blocks=building_blocks
                ).verdict
            ] += 1

    # Section 7b, before anything is reported: a decode that produced nothing yields a flawless
    # all-zero metrics object, which reads as a score rather than as an absence.
    verify_decode(predictions, targets, width=width)

    metrics = top_k_accuracy(predictions, targets)
    metrics.verdict_counts = dict(verdicts)
    metrics.catalogue = catalogue_name
    logger.info("retrosynthesis %s: %s", split, metrics)
    return metrics


__all__ = ["RetroCard", "evaluate_retrosynthesis", "train_retrosynthesis"]

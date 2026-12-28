"""Train the retrosynthesis model and evaluate it with beam search."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from pathlib import Path

import lightning.pytorch as pl
import torch
from lightning.pytorch.callbacks import EarlyStopping, ModelCheckpoint

from admet.feasibility.beam import beam_search, beams_to_smiles
from admet.feasibility.dataset import load_split, make_loader
from admet.feasibility.eval import RetroMetrics, top_k_accuracy
from admet.feasibility.lit_module import RetrosynthesisModule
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
        logger=False,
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
        split_note=(
            "split hashed from the product, NOT the published Liu et al. partition; top-k here "
            "is not directly comparable with published USPTO-50k numbers"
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
) -> RetroMetrics:
    """Beam-decode `split` and report top-k plus the invalid rate.

    `limit` exists because a width-10 beam over ~5,000 test products is slow; a truncated run is
    reported with its own n_examples so a partial evaluation cannot be mistaken for a full one.
    """
    frame = load_split(reactions, split)
    if limit is not None:
        frame = frame.head(limit)

    vocab: ReactionVocab = module.vocab
    module.eval()

    predictions: list[list[str]] = []
    targets: list[str] = [str(value) for value in frame["reactants"]]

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

    metrics = top_k_accuracy(predictions, targets)
    logger.info("retrosynthesis %s: %s", split, metrics)
    return metrics


__all__ = ["RetroCard", "evaluate_retrosynthesis", "train_retrosynthesis"]

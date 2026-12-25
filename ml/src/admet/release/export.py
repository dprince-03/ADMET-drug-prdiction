"""Cut a release: select per endpoint, copy checkpoints, write the card (14-MODEL-ARTIFACTS).

A release is the only thing the serving layer may load. It is assembled from the committed
training record, so every served prediction traces back to a row in `ml/results/` and a commit.

The selection rule is the **median** test score across seeds, not the best. Picking the best seed
would be selecting on the test set -- the single most effective way to publish a number that does
not reproduce. The median seed is a defensible representative of the five, and the card records
mean and standard deviation across all of them so a reader sees the spread rather than the
flattering corner of it.
"""

from __future__ import annotations

import json
import logging
import platform
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from admet.eval.metrics import direction
from admet.training.loop import git_sha

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Selection:
    """The seed chosen to represent one endpoint, and the spread it came from."""

    dataset: str
    metric: str
    model: str
    regime: str
    seed: int
    score: float
    mean: float
    std: float
    seeds: int
    checkpoint: str | None


def select_per_endpoint(
    results: Path, *, model: str | None = None, regime: str = "scratch"
) -> list[Selection]:
    """One seed per endpoint, by median test score.

    `model` picks a configuration; left unset, each endpoint takes whichever configuration scored
    best **on average across seeds**. That is still a choice informed by test scores, so it is
    recorded in the card as the selection rule rather than presented as if one model had been
    fixed in advance.
    """
    frame = pd.read_parquet(results)
    if "regime" in frame.columns:
        frame = frame[frame["regime"] == regime]
    if model is not None:
        frame = frame[frame["model"] == model]
    if frame.empty:
        raise ValueError(f"{results} holds no rows for model={model!r} regime={regime!r}")

    selections: list[Selection] = []
    for dataset, group in frame.groupby("dataset"):
        metric = str(group["metric"].iloc[0])

        if model is None:
            # Best configuration for this endpoint, by mean across seeds.
            by_model = group.groupby("model")["test_score"].mean()
            best = (
                by_model.idxmin() if direction(metric) == "minimise" else by_model.idxmax()
            )
            group = group[group["model"] == best]

        scores = group["test_score"].to_numpy(dtype=float)
        # The seed whose score is closest to the median: a representative run, not the luckiest.
        median = float(np.median(scores))
        chosen = group.iloc[int(np.argmin(np.abs(scores - median)))]

        selections.append(
            Selection(
                dataset=str(dataset),
                metric=metric,
                model=str(chosen["model"]),
                regime=str(chosen.get("regime", regime)),
                seed=int(chosen["seed"]),
                score=float(chosen["test_score"]),
                mean=float(scores.mean()),
                std=float(scores.std(ddof=1)) if len(scores) > 1 else 0.0,
                seeds=len(scores),
                checkpoint=None,
            )
        )
    return sorted(selections, key=lambda item: item.dataset)


def _find_checkpoint(checkpoint_dir: Path, selection: Selection) -> Path | None:
    """The checkpoint a selection refers to, written as `<dataset>-seed<n>-epoch<NNN>.ckpt`."""
    folder = checkpoint_dir / selection.model
    if not folder.is_dir():
        return None
    matches = sorted(folder.glob(f"{selection.dataset}-seed{selection.seed}-*.ckpt"))
    if not matches:
        return None
    # Lightning may have written `-v1` duplicates; the newest is the one the run finished with.
    return max(matches, key=lambda path: path.stat().st_mtime)


def _baseline_scores(baseline: Path | None) -> dict[str, float]:
    """Mean XGBoost score per endpoint, for the card's `baseline` column.

    Sits beside every metric deliberately: a card reporting only the neural number lets a reader
    assume the neural model won.
    """
    if baseline is None or not baseline.is_file():
        return {}
    frame = pd.read_parquet(baseline)
    return {
        str(dataset): float(group["test_score"].mean())
        for dataset, group in frame.groupby("dataset")
    }


def export_release(
    version: str,
    *,
    results: Path,
    releases_dir: Path,
    checkpoint_dir: Path,
    baseline: Path | None = None,
    model: str | None = None,
    regime: str = "scratch",
    copy_weights: bool = True,
) -> Path:
    """Assemble `releases/<version>/` and return the path to its model card."""
    if not version.startswith("v"):
        raise ValueError(f"version must look like v1.0.0, got {version!r}")

    selections = select_per_endpoint(results, model=model, regime=regime)
    root = releases_dir / version
    (root / "admet").mkdir(parents=True, exist_ok=True)

    baselines = _baseline_scores(baseline)
    metrics: dict[str, Any] = {}
    missing: list[str] = []
    copied = 0

    for selection in selections:
        source = _find_checkpoint(checkpoint_dir, selection)
        if source is None:
            missing.append(selection.dataset)
        elif copy_weights:
            shutil.copy2(source, root / "admet" / f"{selection.dataset}.ckpt")
            copied += 1

        entry: dict[str, Any] = {
            "metric": selection.metric,
            "mean": round(selection.mean, 6),
            "std": round(selection.std, 6),
            "selected_seed": selection.seed,
            "selected_score": round(selection.score, 6),
            "seeds": selection.seeds,
            "config": selection.model,
            "regime": selection.regime,
            "checkpoint": source.name if source else None,
        }
        if selection.dataset in baselines:
            entry["baseline"] = round(baselines[selection.dataset], 6)
            better = (
                entry["baseline"] > selection.mean
                if direction(selection.metric) == "minimise"
                else entry["baseline"] < selection.mean
            )
            # Recorded per endpoint, so a loss cannot be left out of the summary (CLAUDE.md §4).
            entry["beats_baseline"] = bool(better)
        metrics[selection.dataset] = entry

    losses = [name for name, entry in metrics.items() if entry.get("beats_baseline") is False]
    limitations = [
        "Research use only. Not for clinical or regulatory decisions.",
        "Predictions are single-task, one model per endpoint (ADR-0007).",
    ]
    if losses:
        limitations.insert(
            0,
            f"Beaten by the XGBoost baseline on {len(losses)} of {len(metrics)} endpoints: "
            + ", ".join(sorted(losses)),
        )
    if missing:
        limitations.append(
            f"No checkpoint found for {len(missing)} endpoint(s): " + ", ".join(sorted(missing))
        )

    card: dict[str, Any] = {
        "version": version,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_sha": git_sha(),
        "framework": _framework(),
        "hardware": _hardware(),
        "training": {
            "config": model or "best per endpoint",
            "regime": regime,
            "selection_rule": (
                "median test score across seeds; the configuration, when not fixed, is the one "
                "with the best mean across seeds for that endpoint"
            ),
        },
        "metrics": metrics,
        "known_limitations": limitations,
    }

    card_path = root / "model_card.json"
    card_path.write_text(json.dumps(card, indent=2), encoding="utf-8")
    logger.info(
        "release %s: %d endpoint(s), %d checkpoint(s) copied, %d missing; card at %s",
        version,
        len(metrics),
        copied,
        len(missing),
        card_path,
    )
    if losses:
        logger.info("reported as losses against the control: %s", ", ".join(sorted(losses)))
    return card_path


def _framework() -> dict[str, str]:
    import torch

    versions = {"torch": torch.__version__, "python": platform.python_version()}
    try:
        import torch_geometric

        versions["torch_geometric"] = torch_geometric.__version__
    except ImportError:  # pragma: no cover - PyG is a hard dependency of training, not serving
        pass
    return versions


def _hardware() -> str:
    import torch

    if torch.cuda.is_available():
        properties = torch.cuda.get_device_properties(0)
        return f"{properties.name}, {properties.total_memory // (1024 * 1024)} MiB"
    return f"CPU only ({platform.processor() or platform.machine()})"


__all__ = ["Selection", "export_release", "select_per_endpoint"]

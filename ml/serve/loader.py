"""Loads checkpoints and model cards at startup. Fails loudly if a card is missing.

A checkpoint without its model card is refused rather than served. The card states which
endpoints the model is trusted on; serving predictions without it means serving numbers whose
reliability nobody can look up.

Models are loaded once at process start, not per request -- the 500 ms latency budget
(02-SRS NFR-7) excludes model load precisely because it happens once.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LoadedModel:
    version: str
    endpoints: list[str]
    card: dict[str, object]
    checkpoints: dict[str, Path] = field(default_factory=dict)
    """Endpoint -> checkpoint path. An endpoint in the card with no weights on disk is listed in
    `unavailable` instead; it is not served."""
    unavailable: list[str] = field(default_factory=list)

    def metric_for(self, endpoint: str) -> str:
        entry = self.card.get("metrics", {})
        if isinstance(entry, dict):
            detail = entry.get(endpoint)
            if isinstance(detail, dict):
                return str(detail.get("metric", "unknown"))
        return "unknown"

    def beats_baseline(self, endpoint: str) -> bool | None:
        """Whether this endpoint beat the XGBoost control, as recorded in the card.

        Exposed so a consumer can surface it. An endpoint the control beats is still served --
        suppressing it would be choosing which losses to report -- but a caller should be able to
        say so.
        """
        metrics = self.card.get("metrics", {})
        if isinstance(metrics, dict):
            detail = metrics.get(endpoint)
            if isinstance(detail, dict) and "beats_baseline" in detail:
                return bool(detail["beats_baseline"])
        return None


def load_version(artifacts_root: Path, version: str) -> LoadedModel:
    """Load one artefact version. Raises if the card is absent or lists unknown endpoints."""
    root = Path(artifacts_root) / version
    card_path = root / "model_card.json"

    if not card_path.is_file():
        raise FileNotFoundError(
            f"no model card at {card_path}. A checkpoint without its card is refused: the card "
            f"states which endpoints the model is trusted on, and serving without it means "
            f"serving numbers nobody can look up."
        )

    card: dict[str, Any] = json.loads(card_path.read_text(encoding="utf-8"))
    if card.get("version") != version:
        raise ValueError(
            f"{card_path} declares version {card.get('version')!r} but sits in {version!r}; "
            f"a card that does not match its directory cannot identify what is being served"
        )

    metrics = card.get("metrics")
    if not isinstance(metrics, dict) or not metrics:
        raise ValueError(f"{card_path} lists no endpoints under `metrics`")

    checkpoints: dict[str, Path] = {}
    unavailable: list[str] = []
    for endpoint in metrics:
        path = root / "admet" / f"{endpoint}.ckpt"
        if path.is_file():
            checkpoints[endpoint] = path
        else:
            unavailable.append(endpoint)

    if unavailable:
        # Logged rather than fatal: a partial release is a real state during development, and the
        # service reports exactly which endpoints it can answer for.
        logger.warning(
            "release %s has no weights for %d endpoint(s): %s. They will not be served.",
            version,
            len(unavailable),
            ", ".join(sorted(unavailable)),
        )

    logger.info(
        "loaded release %s: %d endpoint(s) with weights, %d without",
        version,
        len(checkpoints),
        len(unavailable),
    )
    return LoadedModel(
        version=version,
        endpoints=sorted(checkpoints),
        card=card,
        checkpoints=checkpoints,
        unavailable=sorted(unavailable),
    )


__all__ = ["LoadedModel", "load_version"]

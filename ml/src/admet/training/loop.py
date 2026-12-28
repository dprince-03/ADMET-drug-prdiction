"""Train one endpoint at one seed, and read the test fold exactly once at the end.

The ordering in :func:`train_one` is the protocol, not a preference:

1. Seed, before anything random happens (R-1).
2. Build the data module and the model.
3. Fit, with early stopping and checkpoint selection monitoring **validation**.
4. Reload the best **validation** checkpoint.
5. Only then, test.

Step 4 matters as much as step 5. Testing whatever happened to be in memory after `fit` returns
would report the last epoch, not the selected model, and would make early stopping decorative.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4

import pandas as pd
from lightning.pytorch.callbacks import Callback

from admet.data.splits import select_epoch
from admet.eval.metrics import direction
from admet.featurisers.minimol_embed import embedding_provenance
from admet.seeding import seed_everything
from admet.training.artefacts import check_artefacts
from admet.training.record import (
    RunRecorder,
    data_hash,
    write_predictions,
    write_run_record,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TrainResult:
    """One endpoint, one seed. The committed record of what happened (R-5)."""

    dataset: str
    seed: int
    task: str
    metric: str
    test_score: float
    val_score: float
    n_train: int
    n_val: int
    n_test: int
    epochs_run: int
    best_epoch: int
    model: str
    branches: str
    git_sha: str
    params: int
    regime: str = field(default="scratch")
    """`scratch` or `stage1` -- the second axis of the ablation grid (06-EVALUATION section 4a)."""
    gates: str = field(default="{}")
    """Mean test-set gate value per path, as JSON. Empty for a single-path configuration."""
    config: str = field(default="{}")


class FreezeEncoders(Callback):
    """Hold the stage-1 encoders fixed for the first few epochs of stage 2 (05-MODELS section 7).

    Subclasses Lightning's `Callback`: the trainer calls hooks it expects every callback to
    carry (`setup`, `teardown`, ...), so a duck-typed class with only the two hooks it uses fails
    at fit time with AttributeError. The point is to let the randomly-initialised head and
    trunk settle before the pretrained encoders are allowed to move: without it the first few
    large gradients from an untrained head flow straight into the stage-1 weights and undo much
    of what stage 1 learned.
    """

    def __init__(self, module: Any, *, epochs: int = 2) -> None:
        self.epochs = epochs
        self._encoders = [
            encoder
            for encoder in (
                getattr(module, "gnn", None),
                getattr(module, "sequence", None),
                getattr(module, "image", None),
            )
            if encoder is not None
        ]

    def _set(self, frozen: bool) -> None:
        for encoder in self._encoders:
            for parameter in encoder.parameters():
                parameter.requires_grad = not frozen

    def on_train_start(self, trainer: Any, pl_module: Any) -> None:  # noqa: ARG002
        if self.epochs > 0:
            self._set(True)
            logger.info("stage-2: encoders frozen for the first %d epoch(s)", self.epochs)

    def on_train_epoch_start(self, trainer: Any, pl_module: Any) -> None:  # noqa: ARG002
        if trainer.current_epoch == self.epochs:
            self._set(False)
            logger.info("stage-2: encoders unfrozen at epoch %d", self.epochs)


def git_sha() -> str:
    """The commit a run came from. A result that cannot be traced to a commit is not a result (R-2).

    A dirty tree is tagged rather than refused, so exploratory runs record honestly instead of
    tempting anyone to commit noise just to launch one (`tracking/mlflow.yaml`).
    """
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--porcelain"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout.strip()
    except (subprocess.SubprocessError, OSError) as error:
        logger.warning("could not read git sha: %s", error)
        return "unknown"
    return f"{sha}-dirty" if dirty else sha


def train_one(
    dataset: str,
    *,
    seed: int,
    task: str,
    metric: str,
    featurised_dir: Path,
    processed_dir: Path,
    model_config: dict[str, Any] | None = None,
    trainer_config: dict[str, Any] | None = None,
    tracking_uri: str | None = None,
    experiment: str = "admet",
    checkpoint_dir: Path | None = None,
    stage1_dir: Path | None = None,
    freeze_epochs: int = 2,
    stage1_lr_scale: float = 0.1,
    results_dir: Path = Path("results"),
    cv_folds: int | None = None,
    cv_fold: int | None = None,
    max_epochs: int | None = None,
    touch_test: bool = True,
) -> TrainResult:
    """Train and evaluate one endpoint at one seed.

    The last four arguments exist for cross-validated model selection and are not used by an
    ordinary run:

    * ``cv_folds`` / ``cv_fold`` read ``seed{N}/cv{K}_fold{F}`` in place of ``seed{N}``.
    * ``max_epochs`` overrides the trainer's ceiling AND turns early stopping off, which is what
      a refit on a selected epoch count needs: the epoch was already chosen, and stopping early
      again would discard that choice.
    * ``touch_test=False`` skips the test pass entirely. CLAUDE.md section 5 allows the test set
      to be touched once per seed per endpoint, and a K-fold selection run would otherwise touch
      it K+1 times. A CV fold directory carries a test index like any other, so nothing about the
      data prevents this -- only this flag does.
    """
    import lightning as L
    from lightning.pytorch.callbacks import EarlyStopping, ModelCheckpoint

    from admet.data.datamodule import AdmetDataModule
    from admet.featurisers.graph import edge_feature_dim, node_feature_dim
    from admet.models.lit_module import AdmetLitModule
    from admet.training.selection import (
        WarmupAwareEarlyStopping,
        WarmupAwareModelCheckpoint,
        warmup_epochs_of,
    )

    trainer_cfg = dict(trainer_config or {})
    model_cfg = dict(model_config or {})
    # The config's own name, kept rather than discarded: it labels the row in
    # ablation.parquet and the MLflow run. Hardcoding "gnn" here would mislabel every cell of
    # the 1,320-run grid as the GNN configuration.
    model_name = str(model_cfg.pop("name", "gnn"))

    seed_everything(seed, deterministic=bool(trainer_cfg.get("deterministic", True)))

    data = AdmetDataModule(
        dataset,
        featurised_dir=featurised_dir,
        processed_dir=processed_dir,
        seed=seed,
        batch_size=int(trainer_cfg.get("batch_size", 64)),
        num_workers=int(trainer_cfg.get("num_workers", 0)),
        task=task,
        cv_folds=cv_folds,
        cv_fold=cv_fold,
    )
    data.setup()

    module = AdmetLitModule(
        dataset=dataset,
        task=task,
        metric=metric,
        # Read from the featuriser, never from a config literal: a hand-copied width that disagrees
        # with the featurised layer trains happily and reports wrong numbers.
        node_dim=node_feature_dim(),
        edge_dim=edge_feature_dim(),
        vocab_size=data.vocab_size,
        descriptor_dim=data.descriptor_dim,
        fingerprint_dim=data.fingerprint_dim,
        # Fitted on the train fold inside the data module, carried here so the module can report
        # metrics in the endpoint's own units.
        target_mean=data.target_scaler.mean,
        target_std=data.target_scaler.std,
        **model_cfg,
    )

    # ---- stage-1 transfer -------------------------------------------------------------
    # `scratch` means the encoder started from random weights. The MiniMol branch never does:
    # its representation is third-party pretrained (ADR-0014), and only the head on top is
    # trained here. Recording those rows as `scratch` would put them on the wrong side of the
    # very axis the from-scratch and stage-1 configurations were kept to measure -- the return on
    # pretraining scale -- and ADR-0014 requires every MiniMol result labelled as such in every
    # table. The branch column says it too, but `regime` is what the grid groups by.
    regime = "minimol" if "minimol" in module.branches else "scratch"
    if stage1_dir is not None:
        from admet.stage1.train import load_stage1_encoder

        adopted = 0
        for branch, filename in (("gnn", "gnn.ckpt"), ("lstm", "lstm.ckpt"), ("cnn", "cnn.ckpt")):
            path = Path(stage1_dir) / filename
            attribute = {"gnn": "gnn", "lstm": "sequence", "cnn": "image"}[branch]
            if getattr(module, attribute, None) is None or not path.is_file():
                continue
            adopted += load_stage1_encoder(module, path, branch=branch)

        if adopted == 0:
            # Recording a scratch run as stage1 would invalidate the whole regime axis of the
            # grid, so the run is refused rather than silently mislabelled.
            raise ValueError(
                f"stage1 was requested but no weights were adopted from {stage1_dir}. "
                f"Expected gnn.ckpt / lstm.ckpt / cnn.ckpt matching the configured branches."
            )
        regime = "stage1"
        # A pretrained encoder needs a gentler step than a random one, or the first epochs
        # overwrite what stage 1 learned (05-MODELS section 7).
        module.learning_rate *= stage1_lr_scale
        logger.info(
            "stage-2 on stage-1 weights: %d tensors adopted, lr scaled to %.2e",
            adopted,
            module.learning_rate,
        )

    monitor = f"val/{metric}"
    mode = "min" if direction(metric) == "minimise" else "max"
    callbacks: list[Any] = []
    if regime == "stage1" and freeze_epochs > 0:
        callbacks.append(FreezeEncoders(module, epochs=freeze_epochs))
    # A refit on a selected epoch count must run exactly that many epochs. Early stopping
    # would re-decide the thing cross-validation was run to decide, on the single noisy
    # validation fold whose instability motivated the cross-validation.
    #
    # SELECTION DOES NOT BEGIN UNTIL THE GATE WARMUP HOLD IS OVER. `gate_warmup_epochs` pins every
    # gate at exactly 0.5, so a checkpoint chosen from inside that window is an equal-weight
    # fusion, not gated fusion -- 8 of 40 fusion_all runs were exactly that, and the HELD set and
    # the `best_epoch < warmup` set were identical. Zero for every configuration without a gate,
    # where these behave as the Lightning originals.
    warmup_hold = warmup_epochs_of(module)
    if trainer_cfg.get("early_stopping", True) and max_epochs is None:
        stopper: EarlyStopping = (
            WarmupAwareEarlyStopping(
                monitor=monitor,
                mode=mode,
                patience=int(trainer_cfg.get("patience", 20)),
                min_delta=float(trainer_cfg.get("min_delta", 0.0)),
                warmup_epochs=warmup_hold,
            )
            if warmup_hold > 0
            else EarlyStopping(
                monitor=monitor,
                mode=mode,
                patience=int(trainer_cfg.get("patience", 20)),
                min_delta=float(trainer_cfg.get("min_delta", 0.0)),
            )
        )
        callbacks.append(stopper)

    # A selection fold is tagged in the run id, the checkpoint name and the predictions
    # filename, because a fold's artefacts must never be mistaken for a scored run's.
    suffix = "" if cv_fold is None else f"-cv{cv_folds}f{cv_fold}"

    # One run, one id -- the key that joins the history, the run record and the predictions.
    run_id = f"{dataset}-{model_name}-{regime}-seed{seed}{suffix}-{uuid4().hex[:8]}"
    recorder = RunRecorder(
        run_id=run_id,
        dataset=dataset,
        config=model_name,
        regime=regime,
        seed=seed,
        metric=metric,
        history_path=Path(results_dir) / "history.parquet",
    )
    callbacks.append(recorder)

    checkpoint: ModelCheckpoint | None = None
    if trainer_cfg.get("checkpoint", True):
        checkpoint_kwargs: dict[str, Any] = {
            # Per model config, so the six ablation configurations cannot collide with one
            # another's checkpoints -- which is what produced the `-v1` suffixes above.
            "dirpath": str(Path(checkpoint_dir) / model_name) if checkpoint_dir else None,
            "monitor": monitor,
            "mode": mode,
            "save_top_k": int(trainer_cfg.get("save_top_k", 1)),
            # The fold is in the filename. Without it a K-fold selection run writes K+1
            # checkpoints whose names differ only by Lightning's `-v1`, `-v2` suffixes, so
            # which file belongs to which fold is decided by write order -- and a later
            # `--resume` against that directory cannot tell the refit from a fold.
            "filename": f"{dataset}-seed{seed}{suffix}-{{epoch:03d}}",
        }
        # Nothing is saved from inside the gate warmup hold, so `best_model_path` -- which is what
        # `best_epoch` is parsed from and what `ckpt_path="best"` reloads for the test pass --
        # cannot name an epoch where the gate was still pinned at 0.5.
        checkpoint = (
            WarmupAwareModelCheckpoint(**checkpoint_kwargs, warmup_epochs=warmup_hold)
            if warmup_hold > 0
            else ModelCheckpoint(**checkpoint_kwargs)
        )
        callbacks.append(checkpoint)

    logger_backend: Any = False
    if tracking_uri:
        from lightning.pytorch.loggers import MLFlowLogger

        logger_backend = MLFlowLogger(
            experiment_name=experiment,
            tracking_uri=tracking_uri,
            run_name=f"{dataset}-seed{seed}",
            tags={
                "dataset": dataset,
                "seed": str(seed),
                "git_sha": git_sha(),
                "model": model_name,
            },
        )

    # A FLOOR ON EPOCHS. Its only job is to guarantee a run outlasts the gate warmup: a run that
    # stopped inside the hold would report a model whose gate never trained at all, and the hold
    # is new, so nothing else guarantees it.
    #
    # It is NOT guarding the `caco2_wang` seed-2 case, which was misdiagnosed on 2026-12-26 from
    # the wrong column. Seed 2's BEST epoch was 8; it ran 39. With `patience: 30` a run cannot
    # stop before about epoch 31, so there was never a short run to prevent -- the minimum
    # `epochs_run` across the whole probe was 39. A floor chosen to stop runs ending at 8 would
    # have been machinery against a failure the existing patience already precludes.
    #
    # Skipped entirely when `max_epochs` is passed: that is the cross-validation refit, which must
    # run EXACTLY the selected epoch count and has early stopping off by construction.
    min_epochs = int(trainer_cfg.get("min_epochs", 0))
    if max_epochs is None:
        warmup = module.fusion.gate_warmup_epochs if module.fusion is not None else 0
        if warmup > min_epochs:
            logger.info(
                "min_epochs raised %d -> %d: a run must outlast the gate warmup", min_epochs, warmup
            )
            min_epochs = warmup
    else:
        min_epochs = 0

    trainer = L.Trainer(
        max_epochs=int(trainer_cfg.get("max_epochs", 100)) if max_epochs is None else max_epochs,
        min_epochs=min_epochs,
        accelerator=str(trainer_cfg.get("accelerator", "auto")),
        devices=trainer_cfg.get("devices", 1),
        precision=trainer_cfg.get("precision", 32),
        deterministic=False,  # seed_everything already set warn_only determinism
        gradient_clip_val=float(trainer_cfg.get("gradient_clip_val", 5.0)),
        callbacks=callbacks,
        logger=logger_backend,
        fast_dev_run=bool(trainer_cfg.get("fast_dev_run", False)),
        enable_progress_bar=bool(trainer_cfg.get("progress_bar", False)),
        log_every_n_steps=10,
    )

    trainer.fit(module, datamodule=data)

    val_score = float(trainer.callback_metrics.get(monitor, float("nan")))
    best_epoch = -1
    best_path = ""
    if checkpoint is not None and checkpoint.best_model_path:
        best_path = checkpoint.best_model_path
        # Parsed with a digit match, not a bare split: Lightning appends `-v1`, `-v2` ... when a
        # checkpoint filename already exists, so the stem can end `epoch=022-v1` and int() on that
        # raises mid-sweep. It aborted a 110-run GNN sweep after 6 runs.
        matched = re.search(r"epoch=(\d+)", Path(best_path).stem)
        best_epoch = int(matched.group(1)) if matched else -1

    # Test the SELECTED model, not whatever fit() left in memory. `ckpt_path="best"` reloads the
    # best-validation checkpoint; without it early stopping would be decorative and the reported
    # number would describe the last epoch.
    if touch_test:
        trainer.test(
            module,
            datamodule=data,
            ckpt_path="best" if best_path else None,
            verbose=False,
        )
        test_score = float(module.test_metrics.get(metric, float("nan")))
    else:
        # A selection fold reports its best epoch and its validation score and nothing else.
        # NaN rather than 0.0: a zero would average into a leaderboard as a real score, and
        # `summarise` would report a configuration as catastrophically bad rather than absent.
        test_score = float("nan")
        logger.info(
            "%s seed %d cv%s fold %s: selection run, test set not touched",
            dataset,
            seed,
            cv_folds,
            cv_fold,
        )

    recorder.flush()
    predictions_path = (
        None
        if not touch_test
        else write_predictions(
            module,
            data,
            run_id=run_id,
            out_dir=Path(results_dir) / "predictions",
            trainer=trainer,
            ckpt_path="best" if best_path else None,
        )
    )
    n_params = sum(p.numel() for p in module.parameters())
    # Only for runs that actually read the vectors: every other config would carry three columns
    # of provenance for an input it never saw.
    minimol_provenance = (
        embedding_provenance(dataset, root=Path(featurised_dir))
        if "minimol" in module.branches
        else {}
    )
    write_run_record(
        {
            "run_id": run_id,
            "dataset": dataset,
            "config": model_name,
            "regime": regime,
            "seed": seed,
            "git_sha": git_sha(),
            "data_hash": data_hash(Path(featurised_dir) / dataset),
            "best_epoch": best_epoch,
            "epochs_run": int(trainer.current_epoch),
            "test_metric_name": metric,
            "test_metric": test_score,
            "val_metric": val_score,
            "n_train": data.size("train"),
            "n_val": data.size("val"),
            "n_test": data.size("test"),
            "params": n_params,
            "total_time_s": time.monotonic() - recorder.started,
            "ckpt_path": best_path,
            "predictions_path": str(predictions_path) if predictions_path else "",
            "branches": ",".join(module.branches),
            "gates": json.dumps(module.test_gates),
            "config_values": repr(dict(sorted(model_cfg.items()))),
            **minimol_provenance,
        },
        Path(results_dir) / "runs.parquet",
    )

    # The run has reported its score by this point. Check that it also wrote what it says it
    # wrote, rather than trusting that the code path ran: on 2026-12-25 a figure was found
    # never to have rendered across every run, because its error was caught and logged at
    # debug level. An exit status proves a process ended, not that a file exists.
    promised = {
        "the run record": Path(results_dir) / "runs.parquet",
        "the per-epoch history": Path(results_dir) / "history.parquet",
    }
    if predictions_path:
        promised["the test-set predictions"] = Path(predictions_path)
    if best_path:
        promised["the selected checkpoint"] = Path(best_path)
    check_artefacts(promised, context=f"{dataset} seed {seed} ({model_name})")

    return TrainResult(
        dataset=dataset,
        seed=seed,
        task=task,
        metric=metric,
        test_score=test_score,
        val_score=val_score,
        n_train=data.size("train"),
        n_val=data.size("val"),
        n_test=data.size("test"),
        epochs_run=int(trainer.current_epoch),
        best_epoch=best_epoch,
        model=model_name,
        branches=",".join(module.branches),
        git_sha=git_sha(),
        params=n_params,
        # Averaged over the test set by the module. This is the project's interesting
        # output: which representation each ADMET property actually depends on.
        gates=json.dumps(module.test_gates),
        regime=regime,
        config=repr(dict(sorted(model_cfg.items()))),
    )


def train_with_cv_selection(
    dataset: str,
    *,
    seed: int,
    cv_folds: int,
    **kwargs: Any,
) -> TrainResult:
    """K-fold selection of the stopping epoch, then one refit that is scored on the test set.

    Why this exists. On a small imbalanced endpoint the single validation fold is too small to
    select on: `bioavailability_ma` carves out 64 molecules at 77% positive, and the selected
    epoch across its five seeds ranged from 1 to 14. That is not five measurements of one
    quantity, it is five draws from a fold too small to measure it. K scaffold-disjoint folds
    give K selections of the same quantity, and their median is stable where any single one is
    not.

    What it does, in order:

    1. Train K folds, each early-stopping on its own validation side. Every fold is a complete
       fold -- its own scaler, keep-mask and vocabulary, fitted on its train side alone.
       **None of them touches the test set.**
    2. Take the median of their chosen epoch counts (`select_epoch`; ties round up).
    3. Refit once on the ordinary seed-level train split for exactly that many epochs, early
       stopping off, and score that model on the test set.

    So the test set is touched exactly once per seed per endpoint, as CLAUDE.md section 5
    requires, no matter how large K is.

    The refit trains on the same train split as an ordinary run, NOT on train+val combined. The
    textbook recipe refits on all of train_val and would gain ~10% more data, which is worth
    having on a 640-molecule endpoint -- but it would change `n_train` relative to every other
    row in the grid, and comparability is the thing the benchmark is for. Doing it would also
    need a fold on disk whose train side is all of train_val, with its own scaler and vocabulary;
    reusing a fold fitted on a subset would leak. It is deliberately not done here rather than
    approximated.

    Returns:
        The refit's result -- the only one of the K+1 runs carrying a test score. All K+1 are
        written to the run record, the folds with a NaN test score and a `cv{K}f{i}` run id.

    Raises:
        ValueError: if no fold reported a stopping epoch, via `select_epoch`. Every fold failing
            is a real failure and is not worth a silent default.
    """
    if cv_folds < 2:
        raise ValueError(f"cross-validated selection needs at least 2 folds, got {cv_folds}")

    chosen: list[int] = []
    for fold in range(cv_folds):
        fold_result = train_one(
            dataset,
            seed=seed,
            cv_folds=cv_folds,
            cv_fold=fold,
            touch_test=False,
            **kwargs,
        )
        # `best_epoch` is the 0-based epoch index parsed out of the checkpoint filename;
        # `max_epochs` is a count. Off by one here would train every refit one epoch short,
        # and on an endpoint whose folds stop at epoch 1 that is half the training.
        if fold_result.best_epoch >= 0:
            chosen.append(fold_result.best_epoch + 1)
        else:
            logger.warning(
                "%s seed %d fold %d reported no best epoch; excluded from the selection",
                dataset,
                seed,
                fold,
            )

    selected = select_epoch(chosen)
    logger.info(
        "%s seed %d: folds chose %s, refitting for %d epoch(s)",
        dataset,
        seed,
        chosen,
        selected,
    )

    return train_one(
        dataset,
        seed=seed,
        max_epochs=selected,
        touch_test=True,
        **kwargs,
    )


def result_to_row(result: TrainResult) -> dict[str, Any]:
    """Flatten for the Parquet record."""
    return dict(vars(result))


#: What makes a row unique. `model` and `regime` are part of the key, not just labels: without
#: them, writing the `gnn+lstm` configuration into ablation.parquet would delete the `gnn` rows it
#: is meant to be compared against, and the grid would silently hold only its last configuration.
IDENTITY_COLUMNS = ("dataset", "seed", "model", "regime")


def write_results(rows: list[dict[str, Any]], path: Path) -> None:
    """Merge into the existing record, the newest answer per identity winning."""
    path.parent.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(rows)
    if path.exists():
        frame = pd.concat([pd.read_parquet(path), frame], ignore_index=True)
    # Older records predate `regime`; concat fills them with NaN, which would make every old row
    # its own identity. Filling restores the value they were actually produced under.
    for column in ("model", "regime"):
        if column in frame.columns:
            frame[column] = frame[column].fillna("scratch" if column == "regime" else "gnn")
    key = [column for column in IDENTITY_COLUMNS if column in frame.columns]
    frame = frame.drop_duplicates(subset=key, keep="last").reset_index(drop=True)
    frame.to_parquet(path, index=False)
    logger.info("wrote %d row(s) to %s (key: %s)", len(rows), path, ", ".join(key))


def summarise(path: Path) -> pd.DataFrame:
    """Mean and standard deviation across seeds, per endpoint."""
    frame = pd.read_parquet(path)
    by = ["dataset", "metric"]
    # Grouped by configuration too, when the record holds more than one, so an ablation file does
    # not average the GNN and the full fusion into a single meaningless mean.
    for column in ("model", "regime"):
        if column in frame.columns and not (frame[column] == frame[column].iloc[0]).all():
            by.append(column)
    grouped = (
        frame.groupby(by)["test_score"]
        .agg(["mean", "std", "count"])
        .reset_index()
        .rename(columns={"count": "seeds"})
    )
    grouped["std"] = grouped["std"].fillna(0.0)
    return grouped

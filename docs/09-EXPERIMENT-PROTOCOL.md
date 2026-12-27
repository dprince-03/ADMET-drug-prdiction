# 09 — Experiment protocol

How a run is specified, launched, tracked and reproduced.

---

## 1. One run = one config + one seed

Nothing else. No edited constants, no notebook state, no "I changed the learning rate and reran it".

```bash
admet train model \
  data=bbb_martins \
  model=fusion_all \
  trainer=default \
  seed=3
```

Hydra composes `configs/train.yaml` from the named groups and writes the fully resolved config into
the run directory. That resolved file, plus the seed, is the complete description of the run.

## 2. Config layout

```yaml
# configs/train.yaml
defaults:
  - paths: default
  - clean: default
  - featuriser: default
  - tracking: mlflow
  - data: caco2_wang
  - model: fusion_all
  - trainer: default
  - _self_

seed: 0
```

`paths`, `clean`, `featuriser` and `tracking` are config **groups**, not inline mappings, because
`train.yaml` is not the only entrypoint that needs them — `data.yaml` composes the same four. Inlining
them would mean two copies of the processed-data path, and the day they disagree is the day a run
trains on features a different config wrote. The training and data pipelines share these groups, so
the features a run trains on are by construction the features the pipeline produced.

The `data` group holds one file per endpoint, all 22 generated from PyTDC's own metadata by
`scripts/generate_data_configs.py`. `task` and `metric` are benchmark protocol, so they are read from
the source of truth rather than hand-written; see [CLAUDE.md](../CLAUDE.md) §2.

```yaml
# configs/model/fusion_all.yaml
_target_: admet.models.lit_module.AdmetLitModule
branches: [gnn, lstm, cnn]
gate: true
gnn:
  layers: 5
  hidden: 300
  out_dim: 256
  dropout: 0.2
lstm:
  layers: 2
  hidden: 256
  out_dim: 256
  dropout: 0.3
  max_len: 128
cnn:
  channels: [32, 64, 128]
  fp_shape: [1, 32, 64]
  out_dim: 128
trunk:
  dims: [640, 512, 256]
  dropout: 0.2
optim:
  lr: 1.0e-3
  weight_decay: 1.0e-5
```

Turning a branch off is a config change, not a code change:

```bash
admet train model model=fusion_all model.branches='[gnn,cnn]'
```

## 3. Seeding

One call, at the top of every entrypoint, before anything random happens:

```python
import lightning as L
L.seed_everything(seed, workers=True)
torch.use_deterministic_algorithms(True, warn_only=True)
```

Seeds `[0, 1, 2, 3, 4]` for every reported result. The seed controls the train/validation split of
`train_val`, weight initialisation, dropout and dataloader shuffling.

The validation split is **TDC's own**, via `group.get_train_valid_split(seed=..., benchmark=...)`,
not a split carved locally. An earlier draft of this document specified a local Bemis-Murcko
scaffold split holding out 0.1; that was a protocol deviation and was corrected in phase 2. TDC
targets a 0.125 hold-out and applies the split method each benchmark declares for itself, and the
realised fraction is uneven because scaffold splitting assigns whole groups -- `caco2_wang` lands on
0.125, `solubility_aqsoldb` on 0.220. The unevenness is reproduced rather than corrected: a locally
carved split that hit 0.125 on every endpoint would be a different protocol from the one the
published numbers were produced under (CLAUDE.md section 2). `scaffold_split` remains in
`admet.data.splits` as a fallback for datasets outside the benchmark group; it is not used for the
22.

## 3a. Target standardisation

Regression targets are standardised with statistics fitted on the **train fold only**, applied to
validation and test, and inverted before any metric is computed (CLAUDE.md section 6). Implemented
as `admet.data.datamodule.TargetScaler`.

This is not a nicety. The labels are not centred and their scales differ by orders of magnitude
between endpoints:

| Endpoint | Mean | Std | Range | MSE of predicting 0 |
|---|---|---|---|---|
| `caco2_wang` | -5.234 | 0.771 | [-7.76, -3.51] | 28 |
| `ppbr_az` | 87.311 | 17.283 | [11.18, 99.95] | ~7,600 |
| `solubility_aqsoldb` | -2.931 | 2.319 | [-13.17, 2.14] | ~14 |
| `vdss_lombardo` | 4.120 | 22.529 | [0.01, 700.00] | ~524 |

No single learning rate serves that. Measured on `caco2_wang`, the GNN scored **0.7222** test MAE
without standardisation and **0.3124** with it — the first number is near the mean-predictor floor,
because the network was spending its entire budget discovering that the labels sit near -5.2 rather
than near 0. XGBoost is indifferent to target scale, which is why phase 2 never surfaced this.

Two rules follow, both tested:

- **Fitted on train only.** Fitting on all three folds, or on `train_val` before the split, hands
  the model the test fold's mean. Nothing errors; the numbers merely come out slightly flattering.
  `test_target_scaler_is_fitted_on_train_only` asserts the statistics match the train fold and
  *do not* match the combined folds — the second half matters, or the first proves nothing.
- **Inverted before scoring.** A validation MAE computed on standardised targets is in standard
  deviations, not the endpoint's units. On `caco2_wang` (sigma 0.771) an error of 0.5 sigma would
  print as `0.5` beside a published `0.274` and read as mediocre rather than broken.

Classification targets are left alone: a 0/1 label is already on a sensible scale, and standardising
it would break `binary_cross_entropy_with_logits`. `TargetScaler.fit` returns the identity for any
classification task.

## 4. Tracking

MLflow with a SQLite backend. No server to run, one file to back up.

Logged for every run:

| Category | Contents |
|---|---|
| Params | The fully resolved Hydra config, flattened |
| Metrics | Train/validation loss per epoch; final test metric; runtime |
| Tags | `dataset`, `config_name`, `seed`, `git_sha`, `phase` |
| Artefacts | Best checkpoint path, resolved config, drop-log hash, gate values |

`git_sha` is mandatory. A result that cannot be traced to a commit is not a result.

## 5. Running a sweep

```bash
# one endpoint, five seeds
admet train model data=bbb_martins model=gnn_only --multirun seed=0,1,2,3,4

# the full grid: 5 configs x 22 endpoints x 5 seeds = 550 runs
bash scripts/run_ablation_grid.sh
```

The grid script is a loop over three lists. It writes one row per run into
`results/ablation.parquet` and is safely resumable — a completed `(dataset, config, seed)` triple is
skipped.

## 6. Smoke test before any long run

```bash
admet train model trainer=debug data=dili model=fusion_all
```

`trainer=debug` is 2 epochs over 100 rows. It catches shape errors, config typos and broken
collates in about twenty seconds. Run it before launching anything that costs GPU hours.

## 7. Reproducibility requirements

| # | Requirement |
|---|---|
| R-1 | **Scoped 2026-12-28 to configurations that do not run message passing at training time.** Two runs of the same config and seed produce **bit-identical** metrics. Measured: `dnn` and `minimol` both at delta exactly `0.000000`. |
| R-7 | **For configurations that DO train a graph, run-to-run variation is measured and reported, never assumed.** Bit-exactness is not achievable: `torch.use_deterministic_algorithms(True, warn_only=True)` *warns and proceeds*, it does not make scatter-add deterministic, and several PyG scatter ops have no deterministic kernel. Observed 2026-12-27 on `dili` at a fixed seed: `gnn` 0.0220, `fusion_all` 0.0365 (roc-auc). **No bound is claimed** -- one pair per configuration cannot establish one. Any per-endpoint claim about such a configuration must account for variation of this order; see [23-MODEL-RESULTS](23-MODEL-RESULTS.md). |
| R-2 | Every run records its git SHA; a dirty working tree is tagged `dirty` |
| R-3 | Dependencies are pinned in a lockfile committed to the repository |
| R-4 | The drop log is hashed and the hash recorded per run, so data changes are visible |
| R-5 | `ml/results/*.parquet` is committed; checkpoints are not. Retention and versioning: [14-MODEL-ARTIFACTS](14-MODEL-ARTIFACTS.md) |
| R-6 | Figures and tables are generated by `scripts/make_report_tables.py`, never edited by hand |

`tests/test_reproducibility.py` enforces R-1 on a small **non-graph** config, and asserts that
graph configurations are out of R-1's scope and in R-7's.

> **Why R-1 was rewritten rather than guarded.** As originally written it applied to every
> configuration, and it was **unachievable** for graph ones — not merely unmet. A requirement that
> cannot be satisfied does not belong on the books behind a caveat: it either gets scoped to where
> it holds or retired with a reason. Scoping was chosen over retiring because bit-exactness for the
> non-graph configurations is real, measured, and load-bearing — the project's headline result rests
> on it (see [23-MODEL-RESULTS](23-MODEL-RESULTS.md)). Retiring R-1 would have discarded a property
> that is both met and valuable in order to tidy away one that is not.
>
> The earlier version of this row recorded R-1 as "VIOLATED ... see the test below", with the test
> pinned to the CPU. That was a guard on an impossible requirement, which is a worse state than
> either a scoped requirement or none: it reads as covered.

## 8. Hyperparameter tuning

- Optuna, searching against the **validation** metric only.
- 50 trials for the XGBoost baseline per endpoint; 20–30 for neural configurations.
- The chosen configuration is written back into a config file and committed, so the final runs are
  reproducible without rerunning the search.
- Search spaces live in `configs/sweep/`, not in code.

Never tune against test. Never select the ablation winner by test score.

## 9. Compute notes

Everything runs on the local machine: HP Victus, NVIDIA RTX 3060 Laptop (6 GB VRAM), 32 GB RAM,
Ubuntu on the dual boot. No rented GPU, no free-tier quotas, no upload of data anywhere.

| Work | Where |
|---|---|
| Featurisation, XGBoost baseline, DuckDB analysis | Local CPU |
| All neural training | Local GPU |
| The 550-run ablation grid | Local GPU, overnight |
| Retrosynthesis LSTM | Local GPU, several hours, once |

Practical notes for training on a laptop:

- **Train from Ubuntu, not Windows.** CUDA under WSL works but costs throughput and complicates
  `nvidia-smi` reporting.
- **Confirm the card once:** `nvidia-smi --query-gpu=name,memory.total --format=csv`. Record the
  result in the tracker's environment tags so results are attributable to hardware.
- **Budget for 4 GB.** Molecular graphs are small, so the ADMET model will not come close. The
  retrosynthesis seq2seq is the one job that can exceed it — reduce batch size and use gradient
  accumulation rather than treating the card as insufficient.
- **Thermals matter more than VRAM.** A Victus chassis under a multi-hour grid will throttle.
  Expect later runs to be slower than earlier ones; this affects `runtime_s` in the results table,
  not correctness. Elevate the laptop, and prefer running the grid overnight.
- **Set a power profile that does not sleep.** A suspended laptop mid-grid loses the in-flight run;
  the grid script resumes, but the run is wasted.
- **32 GB RAM is generous here.** Featurisation can use all cores; set `num_workers` to physical
  core count minus one.

Expected durations on this hardware: a GNN on 1,000 molecules in 2–3 minutes; CYP2D6_Veith at
13,130 compounds in roughly ten; the full grid in 8–14 hours.

## 10. When a result surprises you

An R² above ~0.95 on a biological endpoint, or near-perfect classification, is a leak until proven
otherwise. Before reporting it:

1. Check the scaler fitting (trap 1 in [06-EVALUATION](06-EVALUATION.md) §3).
2. Check train/test InChIKey overlap.
3. Check that `y` is not a computed function of the input.
4. Check that early stopping monitored validation, not test.

The previous version of this project reported MAE 0.2134 and described predictions as identical to
the actual values. The labels were RDKit descriptors. Treat excellent results as a symptom.

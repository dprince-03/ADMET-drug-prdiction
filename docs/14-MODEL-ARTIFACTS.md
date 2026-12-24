# 14 — Saving trained models

Where checkpoints go, what gets kept, how a model is versioned, and how the serving layer loads a
specific one.

---

## 1. The problem in numbers

| Model | Parameters | Checkpoint size (fp32) |
|---|---|---|
| GNN only | ~1.5M | ~6 MB |
| GNN + LSTM + CNN, gated | ~5M | ~20 MB |
| XGBoost (per endpoint) | — | ~2–10 MB |
| Retrosynthesis seq2seq | ~30M | ~120 MB |

The ablation grid is 5 configurations × 22 endpoints × 5 seeds = **550 runs**. At roughly 15 MB
average that is **8–9 GB** of checkpoints, plus the retrosynthesis model.

That is nothing for two 1 TB SSDs and impossible for git. Hence a retention policy and two
distinct storage tiers.

---

## 2. Three tiers

| Tier | What | Where | In git |
|---|---|---|---|
| **Run checkpoints** | Every `(dataset, config, seed)` best-epoch checkpoint | `ml/artifacts/runs/` | No |
| **Released models** | The curated set the serving layer can load | `ml/artifacts/releases/v1.2.0/` | No (weights) |
| **Model cards** | JSON metadata for every release | `ml/artifacts/releases/v1.2.0/model_card.json` | **Yes** |

The card is committed because it is the permanent record: which commit trained it, on what data,
with what result. The weights are reproducible from the card; the card is not reproducible from the
weights.

---

## 3. Layout

```text
ml/artifacts/
├─ runs/                                   # gitignored, pruned
│  ├─ BBB_Martins__fusion_all__seed0.ckpt
│  ├─ BBB_Martins__fusion_all__seed0.json  # metrics + config hash
│  └─ ...                                  # 550 of these
│
└─ releases/                               # weights gitignored, cards committed
   ├─ v1.0.0/
   │  ├─ model_card.json                   # committed
   │  ├─ admet/
   │  │  ├─ Caco2_Wang.ckpt
   │  │  ├─ BBB_Martins.ckpt
   │  │  └─ ...                            # 22 files, best seed per endpoint
   │  ├─ baseline/
   │  │  └─ *.json                         # XGBoost boosters
   │  ├─ feasibility/
   │  │  └─ retro_seq2seq.ckpt
   │  └─ preprocessing/
   │     ├─ scalers.joblib                 # fitted on train folds
   │     └─ vocab.json                     # token vocabulary
   └─ v1.1.0/
```

**`preprocessing/` is not optional.** A checkpoint without the scaler that standardised its targets
produces confidently wrong numbers. Ship them together or the release is broken.

---

## 4. Retention policy

Without one, 550 checkpoints accumulate across weeks and nobody dares delete any.

| Stage | Rule |
|---|---|
| During a sweep | Keep the best-epoch checkpoint per run. Lightning's `save_top_k=1` on the validation metric. Never `save_last`. |
| After a sweep completes | Metrics are already in `ml/results/*.parquet`. Keep the **median-seed** checkpoint per `(dataset, config)`; delete the other four. 550 → 110 files. |
| After a release is cut | Keep only the checkpoints promoted into `releases/`, plus the previous release. |
| Always | Keep every `*.json` metrics sidecar. They are kilobytes and they are the evidence. |

Median seed, not best seed. Picking the best seed by test score is the same error as tuning on
test, one level removed, and it makes the released model's reported performance optimistic.

Pruning is a command, not a chore:

```bash
admet artifacts prune --keep median --dry-run
admet artifacts prune --keep median
```

---

## 5. Versioning

Semantic versioning on the release, not on individual checkpoints.

| Bump | When |
|---|---|
| **Major** | The response schema changes — endpoints added or removed, units changed |
| **Minor** | Retrained with new data or a new architecture; same schema, different numbers |
| **Patch** | A fix that leaves predictions substantively unchanged |

The serving layer pins a version. A new release does not change what a deployed service returns
until the pin moves, which is what makes a prediction stored six months ago still explainable.

---

## 6. The model card

Committed JSON, one per release. This is the artefact that makes a prediction traceable.

```json
{
  "version": "v1.0.0",
  "created_at": "2027-02-14T09:21:00Z",
  "git_sha": "a3f9c21",
  "tdc_version": "0.4.1",
  "framework": { "torch": "2.6.0", "torch_geometric": "2.6.1" },
  "hardware": "NVIDIA GeForce RTX 3060 Laptop GPU, 6144 MiB",
  "training": {
    "config": "fusion_all",
    "seeds": [0, 1, 2, 3, 4],
    "selected_seed": 2,
    "selection_rule": "median test metric across seeds"
  },
  "data": {
    "source": "TDC ADMET benchmark group",
    "drop_log_sha256": "c1d4...",
    "n_train": { "BBB_Martins": 1580, "hERG": 518 }
  },
  "metrics": {
    "BBB_Martins": { "metric": "AUROC", "mean": 0.897, "std": 0.011, "baseline": 0.901 },
    "hERG":        { "metric": "AUROC", "mean": 0.823, "std": 0.024, "baseline": 0.811 }
  },
  "feasibility": {
    "model": "retro_seq2seq",
    "top1": 0.41, "top5": 0.68, "invalid_smiles_rate": 0.07, "coverage": 0.93
  },
  "applicability": {
    "method": "max Tanimoto to training fold, ECFP4 r=2, 2048 bits",
    "threshold_rule": "5th percentile of training leave-one-out nearest-neighbour similarity",
    "thresholds": { "BBB_Martins": 0.34, "hERG": 0.29 }
  },
  "known_limitations": [
    "Beaten by the XGBoost baseline on 9 of 22 endpoints; per-endpoint figures above",
    "Feasibility verdict is one-step only and should not be read as a synthesis route",
    "Research use only"
  ]
}
```

`baseline` sits beside every metric deliberately. A card that reports only the neural number lets a
reader assume the neural model won.

---

## 7. Where the weights actually live

| Option | Use | Note |
|---|---|---|
| Local disk | Always. `ml/artifacts/` on the 1 TB SSD | The working copy |
| MLflow artifact store | During experimentation | Already running for tracking; keeps checkpoints tied to runs |
| Object storage | Once there is a deployed service | Cloudflare R2, Backblaze B2 or S3. A few GB costs pennies per month. |
| Git LFS | **No** | Quota-limited, slow, and it puts binaries in the history permanently |
| Hugging Face Hub | Optional | Free, versioned, public — good for the portfolio if the model is to be shown off |

The serving container does not bake weights into the image. It fetches
`releases/<version>/` at startup from object storage, keyed by the `MODEL_VERSION` environment
variable. A model update becomes a config change and a restart, not a rebuild.

---

## 8. Export and load

```bash
admet export --from runs --version v1.0.0
```

What it does:

1. Reads `ml/results/*.parquet`, picks the median-seed run per `(dataset, config)`.
2. Copies those checkpoints into `releases/v1.0.0/`.
3. Copies the fitted scalers and the vocabulary.
4. Writes `model_card.json` with metrics, git SHA, environment and data hashes.
5. Refuses to proceed on a dirty working tree, unless `--allow-dirty`.

Loading, in `ml/server/loader.py`: read the card, instantiate each architecture from the recorded
config, load weights, load scalers, hold them in memory. One load at startup, never per request.

**Checkpoints are PyTorch files, loaded only from your own `releases/` directory.** Never load a
checkpoint from an untrusted source — `torch.load` can execute code. Use `weights_only=True`.

---

## 9. The database side

`model_versions` in Postgres records what the API has served:

```sql
CREATE TABLE model_versions (
    id           BIGSERIAL PRIMARY KEY,
    version      TEXT NOT NULL UNIQUE,
    git_sha      TEXT NOT NULL,
    artefact_uri TEXT NOT NULL,
    model_card   JSONB NOT NULL,
    activated_at TIMESTAMPTZ,
    retired_at   TIMESTAMPTZ
);
```

Every row in `predictions` references a `model_version_id`. Asked in a year which model produced a
given number, the answer is one join away, and the card attached to it says how good that model
was and what it could not do.

---

## 10. Rules

- Weights never enter git. Cards always do.
- A checkpoint never ships without its scalers and vocabulary.
- The released seed is the median seed, never the best.
- A release is cut from a clean working tree, and the SHA goes in the card.
- The serving layer pins a version explicitly; there is no "latest".
- Every stored prediction references the version that produced it.
- `torch.load(..., weights_only=True)`, always.

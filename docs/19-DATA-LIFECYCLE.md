# 19 — Data lifecycle

[04-DATA](04-DATA.md) covers what the datasets contain. This covers what lives on disk, what it
costs to lose, and what is actually backed up.

The live risk: **one laptop currently holds every copy of everything.** Two SSDs in one chassis is
redundancy against disk failure, not against theft, fire, a dead motherboard or an accidental
`rm -rf`.

---

## 1. What exists, and what losing it costs

| Tier | Contents | Size | Cost to regenerate | Policy |
|---|---|---|---|---|
| **Free** | `data/raw/` TDC downloads | ~50 MB | One command, minutes | Never back up |
| **Free** | `data/processed/` Parquet | ~80 MB | One command, minutes | Never back up |
| **Cheap** | `data/featurised/` tensors | ~600 MB | One command, ~15 min CPU | Never back up |
| **Cheap** | `data/uspto/` | ~200 MB | Download + parse, ~20 min | Never back up |
| **Expensive** | `ml/artifacts/runs/` checkpoints | 8–9 GB | ~1 GPU-day | Prune, then mirror the survivors |
| **Expensive** | Retrosynthesis checkpoint | ~120 MB | Several GPU-hours | Mirror |
| **Expensive** | Released weights | ~400 MB per release | A GPU-day plus the export | **Mirror to object storage** |
| **Irreplaceable** | `ml/results/*.parquet` | < 5 MB | Cannot be regenerated without rerunning everything | **Committed to git** |
| **Irreplaceable** | Model cards | < 100 KB | — | **Committed to git** |
| **Irreplaceable** | `data/logs/drops.csv` | < 1 MB | Regenerable, but it is evidence for the write-up | **Committed to git** |
| **Irreplaceable** | Configs and seeds | — | — | **Committed to git** |

The design goal behind this table: **nothing is irreplaceable and large.** Everything small and
precious goes in git. Everything large is either regenerable in minutes or reproducible from a
committed config plus a seed. That is the real reason the project is strict about configs and
seeds — it converts a 9 GB backup problem into a 5 MB one.

---

## 2. Backup rule

Three lines, and they are enough:

1. **Git holds everything irreplaceable.** Results, cards, drop logs, configs. Push daily.
2. **Object storage holds released weights.** `infra/scripts/upload-release.sh` runs as part of
   cutting a release, not as a separate chore to forget.
3. **Nothing else is backed up**, because everything else regenerates from a command.

What this costs: a few hundred megabytes on R2 or B2, which is pennies a month.

What it does not cover, deliberately: the 8–9 GB of intermediate run checkpoints. If the laptop
dies mid-project you lose a GPU-day of sweeps and rerun them from the committed configs. That is
an acceptable loss and not worth a nightly 9 GB upload over a Nigerian connection.

---

## 3. Directory layout and ownership

```text
data/                      # gitignored except logs/
├─ raw/                    # TDC writes. Immutable after download.
├─ processed/              # clean.py writes. Parquet.
├─ featurised/             # featurisers write. Tensors.
├─ uspto/                  # feasibility data
└─ logs/
   ├─ drops.csv            # committed
   └─ uspto_drops.csv      # committed

ml/artifacts/
├─ runs/                   # gitignored, pruned after each sweep
└─ releases/
   └─ v1.2.0/
      ├─ model_card.json   # committed
      └─ …weights          # gitignored, mirrored to object storage
```

`ml/` is the only writer to `data/`. The backend, the worker and the inference service never touch
it — the serving layer gets weights from object storage and everything else from Postgres.

---

## 4. Immutability

| Stage | Rule |
|---|---|
| `raw/` | Written once by `admet data download`. Never edited. A fix means re-downloading. |
| `processed/` | Rebuilt wholesale by `admet data prepare`. Never patched in place. |
| `featurised/` | Rebuilt wholesale. Keyed by a hash of the featuriser config, so a config change invalidates it automatically. |
| `runs/` | Append-only during a sweep; pruned afterwards by command, never by hand. |
| `releases/` | Immutable once cut. A fix is a new version, never an edit. |

Editing a processed file in place is how you end up with results that cannot be reproduced and no
record of why.

---

## 5. Provenance

Every result traces to the data that produced it:

- `drops.csv` is hashed, and the hash is recorded in every run's tracking parameters.
- Every run records its git SHA and the TDC package version.
- Model cards carry the drop-log hash, the TDC version, the framework versions and the hardware.

If the dataset changes under you — a TDC release alters a split, or a cleaning rule is fixed — the
hash changes and old runs become visibly incomparable rather than silently so.

---

## 6. Disk budget

Rough steady state on the Victus:

```
data/                 ~0.9 GB
ml/artifacts/runs/    8–9 GB during a sweep, ~2 GB after pruning
ml/artifacts/releases ~0.4 GB per release, keep two
mlruns.db + artefacts ~1 GB
conda/uv environments ~12 GB  (CUDA wheels are large)
──────────────────────────────
                      ~25 GB peak
```

Comfortable on two 1 TB drives. Put `data/` and `ml/artifacts/` on the drive that is **not** the
Ubuntu root volume — a full root partition mid-sweep fails in confusing ways.

---

## 7. Retention

| When | Action |
|---|---|
| Sweep completes | `admet artifacts prune --keep median`. 550 checkpoints → 110. |
| Release cut | Keep only promoted checkpoints plus the previous release |
| Always | Keep every `*.json` metrics sidecar — kilobytes, and they are the evidence |
| Monthly | `infra/scripts/restore-check.sh` — restore the newest Postgres backup into a scratch database and count rows |

Pruning is a command with a `--dry-run`, not a judgement call made at midnight.

---

## 8. Privacy of submitted molecules

Once the service is live, `data/` is no longer the only data in the system. Submitted structures
land in Postgres.

A chemist pasting an unpublished structure is disclosing intellectual property. With no accounts
there is no per-user deletion path, so the honest handling is:

- Say on the page that submitted structures are stored.
- State a retention period and enforce it — 90 days for molecules with no associated job, by a
  scheduled delete.
- Provide `DELETE /v1/jobs/{id}` so a batch submitter can remove their own results.
- Do not log full SMILES strings in application logs; log the InChIKey.

If the tool is ever used with genuinely proprietary compounds, that is when accounts, encryption
at rest and a real deletion endpoint become necessary — and the right moment to build them.

### Name resolution leaves the perimeter

Everything above concerns data at rest on your own server. Name resolution
([16-BACKEND](16-BACKEND.md) §2) is different in kind: it **sends the user's query to PubChem**, a
third party, over the public internet. Nothing stored locally is disclosed, but the query string
itself is — and a query is not always innocuous. "Our internal candidate for the hERG series" is a
disclosure even though PubChem will return nothing for it.

| Measure | Detail |
|---|---|
| OPSIN first, always | A formal IUPAC name resolves offline. No network call, nothing disclosed. |
| Say so at the input | The page states that names — not structures — are sent to PubChem for lookup |
| SMILES never leaves | A pasted structure goes only to your own inference service. Resolution is skipped entirely. |
| Cache negative results | A name that resolved to nothing is not re-sent on every retry |

The reassuring part is that the two concerns pull in opposite directions and the safer path is
also the common one: a chemist with a novel compound has no name to look up, so they paste SMILES,
and nothing is transmitted. Resolution only fires for compounds that are already public knowledge.

## 9. Rules

- Nothing irreplaceable is large; nothing large is irreplaceable.
- `raw/` is immutable. Intermediates are rebuilt, never patched.
- Released weights go to object storage at release time, automatically.
- Results, cards, drop logs, configs: committed, pushed daily.
- Pruning is a command. Restore is tested monthly.
- Log InChIKeys, not SMILES.

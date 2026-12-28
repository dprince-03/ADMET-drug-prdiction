# Feasibility contamination: the exclusion sets the reported numbers depend on

Produced by `ml/scripts/feasibility_contamination.py`, 2026-12-28. Copied here because the
canonical §1b location — `data/logs/contamination.csv` — sits under `data/`, which this repository
does not track. A reported top-k that depends on files absent from the repo is not reproducible
from the repo, so the sets live here as well.

| file | what | rows |
|---|---|---|
| `canonical_test_products.txt` | USPTO test products also appearing as canonical-split **train** products. **Excluded from the reported canonical top-k.** | 33 |
| `canonical_admet_keys.txt` | ADMET benchmark test molecules appearing as retro **train** products. Excluded from reported feasibility statistics; verdicts still served, flagged `route_in_training_data`. | 114 |
| `product_hash_test_products.txt` | The same, for the `product_hash` partition. | 19 |
| `product_hash_admet_keys.txt` | The same, for the `product_hash` partition. | 105 |
| `contamination_*.csv` | The per-direction counts, as §1b requires them logged. | 1 row each |

## Reading the counts

| direction | partition | exact InChIKey | connectivity |
|---|---|---:|---:|
| 1 — USPTO test vs USPTO train products | canonical | 20 | 33 |
| 1 — USPTO test vs USPTO train products | product_hash | **0** | 19 |
| 2 — retro train products vs 22 ADMET test splits | canonical | 74 | 90 skeletons → **114 molecules** |
| 2 — retro train products vs 22 ADMET test splits | product_hash | 66 | 85 skeletons → **105 molecules** |

Direction 1's exact count is **zero by construction** under `product_hash` — that rule hashes the
product, so a product cannot straddle the split. It is 20 under the canonical rule because the
published rule keys on the reaction row. That is the measured cost of comparability, recorded in
[ADR-0015](../../../docs/adr/0015-canonical-uspto-split-and-section-1b-scope.md), and every
published baseline carries the same overlap.

**90 skeletons and 114 molecules are not in conflict.** The connectivity figure counts distinct
InChIKey first blocks in the intersection; the molecule figure counts the distinct full keys that
match one, and several stereoisomers or salt forms share a skeleton. An earlier version of the
script reported "164" by unioning the two key spaces — a full key has three blocks and a skeleton
key has one, so that number denoted nothing. Fixed before any figure was reported.

### dnn (scratch) vs XGBoost control

| Endpoint | Metric | Model | Control | Δ | Verdict |
|---|---|---|---:|---:|---|
| ames | roc-auc | 0.8259 ± 0.0136 (n=5) | 0.8399 | -0.0140 | loss |
| bbb_martins | roc-auc | 0.9167 ± 0.0201 (n=5) | 0.9136 | +0.0032 | **win** |
| bioavailability_ma | roc-auc | 0.7060 ± 0.0505 (n=5) | 0.6958 | +0.0102 | **win** |
| caco2_wang | mae | 0.3205 ± 0.0493 (n=5) | 0.2911 | +0.0294 | loss |
| clearance_hepatocyte_az | spearman | 0.5113 ± 0.0249 (n=5) | 0.5029 | +0.0084 | **win** |
| clearance_microsome_az | spearman | 0.5786 ± 0.0242 (n=5) | 0.5310 | +0.0476 | **win** |
| cyp2c9_substrate_carbonmangels | pr-auc | 0.3626 ± 0.0399 (n=5) | 0.3172 | +0.0453 | **win** |
| cyp2c9_veith | pr-auc | — | 0.7641 | — | not yet run |
| cyp2d6_substrate_carbonmangels | pr-auc | — | 0.6466 | — | not yet run |
| cyp2d6_veith | pr-auc | — | 0.6936 | — | not yet run |
| cyp3a4_substrate_carbonmangels | roc-auc | — | 0.6283 | — | not yet run |
| cyp3a4_veith | pr-auc | — | 0.8769 | — | not yet run |
| dili | roc-auc | — | 0.8673 | — | not yet run |
| half_life_obach | spearman | — | 0.1825 | — | not yet run |
| herg | roc-auc | — | 0.8430 | — | not yet run |
| hia_hou | roc-auc | — | 0.9591 | — | not yet run |
| ld50_zhu | mae | — | 0.6075 | — | not yet run |
| lipophilicity_astrazeneca | mae | — | 0.5391 | — | not yet run |
| pgp_broccatelli | roc-auc | — | 0.8918 | — | not yet run |

**5 win(s), 2 loss(es)**, 12 endpoint(s) not yet run.

_No gated runs recorded for `dnn` yet._

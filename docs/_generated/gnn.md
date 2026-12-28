### gnn (scratch) vs XGBoost control

| Endpoint | Metric | Model | Control | Δ | Verdict |
|---|---|---|---:|---:|---|
| ames | roc-auc | 0.7976 ± 0.0207 (n=5) | 0.8399 | -0.0424 | loss |
| bbb_martins | roc-auc | 0.8692 ± 0.0351 (n=5) | 0.9136 | -0.0443 | loss |
| bioavailability_ma | roc-auc | 0.5855 ± 0.0443 (n=5) | 0.6958 | -0.1103 | loss |
| caco2_wang | mae | 0.4000 ± 0.0735 (n=5) | 0.2911 | +0.1089 | loss |
| clearance_hepatocyte_az | spearman | 0.4042 ± 0.0447 (n=5) | 0.5029 | -0.0987 | loss |
| clearance_microsome_az | spearman | 0.5389 ± 0.0575 (n=5) | 0.5310 | +0.0079 | **win** |
| cyp2c9_substrate_carbonmangels | pr-auc | 0.3483 ± 0.0341 (n=5) | 0.3172 | +0.0310 | **win** |
| cyp2c9_veith | pr-auc | 0.7623 ± 0.0116 (n=5) | 0.7641 | -0.0018 | loss |
| cyp2d6_substrate_carbonmangels | pr-auc | 0.6672 ± 0.0209 (n=5) | 0.6466 | +0.0206 | **win** |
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

**3 win(s), 6 loss(es)**, 10 endpoint(s) not yet run.

_No gated runs recorded for `gnn` yet._

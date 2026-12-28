### minimol (minimol) vs XGBoost control

| Endpoint | Metric | Model | Control | Δ | Verdict |
|---|---|---|---:|---:|---|
| ames | roc-auc | 0.8417 ± 0.0049 (n=5) | 0.8399 | +0.0018 | **win** |
| bbb_martins | roc-auc | 0.9117 ± 0.0163 (n=5) | 0.9136 | -0.0018 | loss |
| bioavailability_ma | roc-auc | 0.6783 ± 0.0296 (n=5) | 0.6958 | -0.0175 | loss |
| caco2_wang | mae | 0.3085 ± 0.0118 (n=5) | 0.2911 | +0.0174 | loss |
| clearance_hepatocyte_az | spearman | 0.5398 ± 0.0244 (n=5) | 0.5029 | +0.0369 | **win** |
| clearance_microsome_az | spearman | 0.5872 ± 0.0139 (n=5) | 0.5310 | +0.0562 | **win** |
| cyp2c9_substrate_carbonmangels | pr-auc | 0.4218 ± 0.0164 (n=5) | 0.3172 | +0.1045 | **win** |
| cyp2c9_veith | pr-auc | 0.8163 ± 0.0066 (n=5) | 0.7641 | +0.0521 | **win** |
| cyp2d6_substrate_carbonmangels | pr-auc | 0.6731 ± 0.0270 (n=5) | 0.6466 | +0.0265 | **win** |
| cyp2d6_veith | pr-auc | 0.6866 ± 0.0082 (n=5) | 0.6936 | -0.0070 | loss |
| cyp3a4_substrate_carbonmangels | roc-auc | 0.6395 ± 0.0194 (n=5) | 0.6283 | +0.0112 | **win** |
| cyp3a4_veith | pr-auc | 0.8670 ± 0.0027 (n=5) | 0.8769 | -0.0099 | loss |
| dili | roc-auc | 0.9297 ± 0.0119 (n=5) | 0.8673 | +0.0623 | **win** |
| half_life_obach | spearman | 0.5454 ± 0.0561 (n=5) | 0.1825 | +0.3629 | **win** |
| herg | roc-auc | 0.8408 ± 0.0197 (n=5) | 0.8430 | -0.0022 | loss |
| hia_hou | roc-auc | 0.9883 ± 0.0043 (n=5) | 0.9591 | +0.0292 | **win** |
| ld50_zhu | mae | 0.6204 ± 0.0244 (n=5) | 0.6075 | +0.0129 | loss |
| lipophilicity_astrazeneca | mae | 0.4796 ± 0.0102 (n=5) | 0.5391 | -0.0596 | **win** |
| pgp_broccatelli | roc-auc | 0.9275 ± 0.0163 (n=5) | 0.8918 | +0.0357 | **win** |
| ppbr_az | mae | 7.2941 ± 0.2052 (n=5) | 7.4603 | -0.1663 | **win** |
| solubility_aqsoldb | mae | 0.7670 ± 0.0139 (n=5) | 0.7735 | -0.0065 | **win** |
| vdss_lombardo | spearman | 0.6187 ± 0.0202 (n=5) | 0.5251 | +0.0936 | **win** |

**15 win(s), 7 loss(es)**.

_No gated runs recorded for `fusion_all` yet._

# 12 — Machine Learning & Deep Learning

---

## A. ML project (tabular / classic ML, production-bound)
```
ml-project/
├── pyproject.toml  uv.lock
├── configs/                     # Hydra/YAML: data.yaml, model/xgboost.yaml, train.yaml
├── data/                        # DVC-tracked, not raw in git
├── notebooks/                   # EDA, error analysis
├── src/mlproject/
│   ├── data/                    # ingestion, validation (pandera), splits (time/entity-aware)
│   ├── features/                # feature definitions shared by training AND serving
│   ├── models/                  # model wrappers, baselines
│   ├── training/                # train.py, tuning
│   ├── evaluation/              # metrics, slice analysis, calibration, reports
│   ├── inference/               # predict.py (batch) + schemas for online input/output
│   └── utils/
├── pipelines/                   # orchestrated steps (DVC stages, Kubeflow/ZenML/Metaflow/Prefect)
├── serving/                     # API (FastAPI/BentoML), Dockerfile
├── monitoring/                  # drift and performance jobs
├── tests/                       # data tests, feature tests, model quality thresholds
├── dvc.yaml  params.yaml
└── models/                      # local artifacts only; real registry = MLflow/W&B
```

## B. Deep learning research → production repo (PyTorch)
```
dl-project/
├── configs/
│   ├── experiment/              # vit_base_lr3e-4.yaml …
│   ├── model/  data/  trainer/
├── src/dlproject/
│   ├── data/
│   │   ├── datasets.py          # Dataset classes
│   │   ├── transforms.py        # augmentations
│   │   └── datamodule.py        # loaders, splits, distributed samplers
│   ├── models/
│   │   ├── components/          # blocks/layers
│   │   └── model.py
│   ├── losses.py  metrics.py
│   ├── train.py                 # entry: config → seed → data → model → trainer
│   ├── eval.py
│   ├── export.py                # TorchScript/ONNX/safetensors export
│   └── callbacks/               # checkpointing, early stopping, logging
├── scripts/                     # launch scripts: single GPU, multi-GPU (torchrun), SLURM
├── tests/                       # shapes, overfit-one-batch, determinism
├── notebooks/
└── outputs/ (gitignored)        # runs/<date>/<exp>/ checkpoints, logs
```
Template references: *lightning-hydra-template*. Experiment tracking: MLflow, Weights & Biases, Trackio.

## C. Model serving service
```
model-service/
├── app/
│   ├── main.py                  # FastAPI / BentoML / Triton client
│   ├── schemas.py               # validated input/output
│   ├── model_loader.py          # load from registry by version, warm-up
│   └── preprocessing.py         # SAME code as training features
├── model_repository/            # Triton/TorchServe layout if used: <model>/<version>/model.onnx + config.pbtxt
├── tests/                       # golden inputs → expected outputs
├── loadtest/
└── Dockerfile                   # pinned CUDA/runtime base
```

**Production must-haves:** fixed train/val/test splits recorded, leakage checks, experiment tracking, model registry with stages and model cards, reproducible environment (lockfile + container), feature parity train/serve, shadow/canary deployment, drift and performance monitoring, safe weight formats (safetensors).

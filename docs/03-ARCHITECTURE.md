# 03 — Architecture

## 1. The central decision: parallel fusion, not a chain

The three architectures are **three encoders of the same object**, run side by side. No encoder's
output is another encoder's input.

Chaining them is not merely suboptimal — it is undefined. A GNN consumes a node-feature matrix and
an edge index. A CNN emits a feature map; an LSTM emits a hidden-state vector. Neither contains
atoms or bonds, so there is nothing for a downstream GNN to pass messages along. The structure the
GNN exists to exploit has already been destroyed by the layer in front of it.

Fusion avoids the problem: each encoder reads the raw molecule in the representation it was designed
for, and combination happens at the vector level, where combining is meaningful.

## 2. Data flow

```
                      SMILES string
                 "CC(=O)OC1=CC=CC=C1C(=O)O"
                             |
         +-------------------+-------------------+
         |                   |                   |
         v                   v                   v
   RDKit graph          Tokeniser         Morgan + descriptors
   atoms, bonds         60-symbol          ECFP4 radius 2
   stereo               vocabulary         + ~200 descriptors
         |                   |                   |
   x [13, 9]            tokens [128]       bits [1, 32, 64]
   edge_index [2, 26]   mask   [128]       desc [200]
   edge_attr  [26, 4]         |                   |
         |                   |                   |
         v                   v                   v
   +-----------+       +-----------+       +-----------+
   |    GNN    |       |   LSTM    |       |    CNN    |
   | 5x GINE   |       | 2 layers  |       | 3 conv    |
   | mean+max  |       | bi-dir    |       | blocks    |
   |  pool     |       | last h    |       | GAP + MLP |
   +-----------+       +-----------+       +-----------+
         |                   |                   |
     [B, 256]            [B, 256]            [B, 128]
         |                   |                   |
         +-------------------+-------------------+
                             |
                             v
                 +-------------------------+
                 |  concat -> [B, 640]     |
                 |  gate g in R^3, sigmoid |
                 |  per-branch scaling     |
                 +-------------------------+
                             |
                         [B, 640]
                             v
                 +-------------------------+
                 | shared trunk            |
                 | 640 -> 512 -> 256       |
                 | GELU, dropout 0.2       |
                 +-------------------------+
                             |
                         [B, 256]
                             v
            +--------------------------------+
            | 22 heads, Linear(256 -> 1)     |
            | 9 regression, 13 classification|
            | masked loss                    |
            +--------------------------------+
                             |
                        [B, 22] + mask
```

`B` is batch size. Tensor shapes shown for aspirin: 13 heavy atoms, 13 bonds, one ring.

## 3. The gate

```python
h = torch.cat([h_gnn, h_lstm, h_cnn], dim=-1)   # [B, 640]
g = torch.sigmoid(self.gate_proj(h))             # [B, 3]
h = torch.cat([
    h_gnn  * g[:, 0:1],
    h_lstm * g[:, 1:2],
    h_cnn  * g[:, 2:3],
], dim=-1)                                       # [B, 640]
```

The gate is the interpretable part of the model. A branch the network finds unhelpful for a given
endpoint gets its weight driven toward zero. Averaging `g` over the test set, per endpoint, yields a
table of which representation each ADMET property depends on — a finding no single accuracy number
can give.

## 4. Independent subsystem: synthetic feasibility

Shares only the tokeniser with the ADMET model. It can be built in parallel and by a different
person.

```
   product SMILES  -->  encoder LSTM  -->  context  -->  decoder LSTM  -->  reactant SMILES
                                                                  |
                                                        top-k beam search
                                                                  |
                                      decomposable into purchasable blocks?  -->  feasible / flagged
```

Trained on USPTO-50k, evaluated by top-k exact match against the recorded reaction.

## 5. Reporting layer (no learning)

```
   molecule --> RDKit --> QED, Lipinski violations, SAscore, MolWt, LogP, TPSA
```

Deterministic. Combined with the ADMET predictions and the feasibility flag into one profile. These
quantities are **reported**, never predicted — see [CLAUDE.md](../CLAUDE.md) §1.

## 6. Pipeline architecture

```
  raw/              processed/           featurised/          models/         results/
  +-- CSV      -->  +-- *.parquet   -->  +-- *.pt        -->  +-- *.ckpt --> +-- *.parquet
      from TDC          cleaned              graphs               Lightning      metrics
      immutable         canonical            tokens               checkpoints    gates
                        deduped              fingerprints                        ablation
                        split-tagged         descriptors
```

Each stage is a separate CLI command, writes to its own directory, and is idempotent. Featurisation
runs once; training reads tensors only.

## 7. Serving architecture (phase 6, optional)

Three processes, two languages, two deployment targets.

```
   browser
      |  HTTPS
      v
   frontend/            Next.js, plain JavaScript, hosted separately
      |  HTTPS, cross-origin
      v
   backend/             Node 22 + Express, plain JavaScript
      |   +-- Redis         cache: canonical SMILES + model version
      |   +-- PostgreSQL    molecules, predictions, jobs, model versions
      |   +-- worker        batch jobs
      |  HTTP, internal network only
      v
   ml/server/            Python + FastAPI, stateless, one endpoint
      |
      v
   ml/artifacts/releases/<version>/   fetched at startup
```

The Node backend never loads a model. Exporting a message-passing GNN to ONNX so that Node could
run it directly is a known difficulty — the scatter operations at the core of message passing have
persistent gaps in ONNX support — so inference stays in Python behind an HTTP boundary. That is
also the better separation regardless: the API's concerns change on a different cadence from the
model's, and a retrain should not restart the API.

Cache key: canonical SMILES plus model version. Full detail in [10-SERVING](10-SERVING.md);
the decision in [ADR-0009](adr/0009-node-backend-python-inference.md).

## 8. What runs where

All training happens locally on the HP Victus (RTX 3060 Laptop, 6 GB VRAM, 32 GB RAM, Ubuntu).
Nothing in this project needs rented compute.

| Stage | Hardware | Typical duration |
|---|---|---|
| Download | CPU, network | < 5 min |
| Clean + featurise | Local CPU, parallel over cores | < 15 min, all 22 datasets |
| XGBoost baseline | Local CPU | minutes per endpoint |
| GNN / CNN training | Local GPU | 2–10 min per endpoint per seed |
| LSTM training | Local GPU | 3–15 min per endpoint per seed |
| Retrosynthesis LSTM | Local GPU | several hours, once; the only long job |
| Full ablation grid | Local GPU, run overnight | ~8–14 hours total |
| Inference | CPU | < 500 ms per molecule, ADMET profile only; feasibility adds 1–3 s |

Molecular graphs are tiny — a drug-like molecule has 20–50 atoms — so GPU memory is not the binding
constraint for the ADMET model at any sensible batch size. The retrosynthesis seq2seq is the only
component that can strain 4 GB; cap batch size and use gradient accumulation rather than reaching
for a bigger card.

Run `nvidia-smi` once and record the exact card and VRAM in the experiment tracker's environment
tags. On a laptop, also watch thermals during the overnight grid: sustained load on a Victus
chassis will throttle, which shows up as runs that get slower rather than runs that fail.

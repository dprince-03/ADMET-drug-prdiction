# 11 — Glossary

## Chemistry

**ADMET** — Absorption, Distribution, Metabolism, Excretion, Toxicity. The five questions about what
the body does to a drug: does it get in, where does it go, how is it broken down, how does it leave,
and does it poison you. A molecule can bind its target perfectly and still fail on any one of these,
which is why most late-stage trial failures are ADMET failures rather than potency failures.

**SMILES** — Simplified Molecular Input Line Entry System. A molecule written as a text string.
Aspirin is `CC(=O)OC1=CC=CC=C1C(=O)O`. Atoms are letters, bonds are implied or written with `=` and
`#`, branches use parentheses, rings use matching digits.

**Canonical SMILES** — The one agreed string for a molecule. The same molecule can be written many
valid ways; canonicalisation picks one, so that identity comparisons and tokenisation work.

**InChIKey** — A fixed-length hash identifying a molecule, used here as the deduplication and
leakage-check key. Two different SMILES strings for the same compound give the same InChIKey.

**Molecular graph** — Atoms as nodes, bonds as edges. The representation a GNN consumes.

**Heavy atom** — Any atom that is not hydrogen. Hydrogens are usually left implicit and carried as a
per-atom count, which keeps graphs small.

**ECFP4 / Morgan fingerprint** — A fixed-length bit vector where each bit records the presence of a
particular circular substructure up to radius 2. The workhorse molecular feature; the reason tree
models are so strong on this problem.

**RDKit descriptors** — Around 200 computed numbers describing a molecule: weight, polar surface
area, rotatable bond count, ring counts, and so on. Legitimate **inputs**. Never labels.

**Bemis–Murcko scaffold** — A molecule reduced to its ring systems and the linkers between them,
with side chains stripped. Two drugs that are variations on a theme share a scaffold.

**Scaffold split** — Splitting data so that no scaffold appears in both train and test. Required
here, because a random split lets close analogues of test molecules sit in training and inflates
every metric.

**Tanimoto similarity** — How alike two fingerprints are, 0 to 1. Used for the applicability-domain
check: if a query molecule's nearest training neighbour is distant, the prediction is flagged.

**QED** — Quantitative Estimate of Drug-likeness, 0 to 1. Computed, not predicted.

**Lipinski's rule of five** — A rough filter for oral drug-likeness: weight ≤ 500, LogP ≤ 5, at most
5 hydrogen-bond donors and 10 acceptors. Counted, not predicted.

**SAscore** — Synthetic accessibility score, 1 (easy to make) to 10 (hard). A deterministic formula.
Computed, not predicted.

**LogP / logD** — Partition coefficient between octanol and water; how greasy a molecule is. LogP is
usually calculated; the Lipophilicity dataset here uses **measured** logD at pH 7.4, which is why it
is a legitimate label.

**Retrosynthesis** — Working backwards from a target molecule to the reactants that would make it.
One-step retrosynthesis predicts a single reaction; this project does one step only.

**USPTO-50k** — Around 50,000 reactions extracted from US patents, the standard retrosynthesis
benchmark.

**hERG** — A cardiac potassium channel. Blocking it causes fatal arrhythmia, and hERG liability is a
common reason drugs are withdrawn.

**CYP (cytochrome P450)** — A family of liver enzymes that metabolise most drugs. Inhibiting one is
the main cause of drug–drug interactions.

**Assay** — An experimental measurement. The source of every legitimate label in this project.

---

## Machine learning

**GNN** — Graph neural network. Learns a vector per atom by repeatedly aggregating information from
neighbouring atoms along bonds, then pools those into one molecule vector.

**Message passing** — The GNN's core operation: each atom updates its representation from its
neighbours' representations. Five rounds means information travels up to five bonds.

**GINE** — Graph Isomorphism Network with Edge features. The GNN layer used here; expressive and
able to use bond features.

**AttentiveFP** — A GNN with attention-based readout, strong on small molecular datasets. The
phase-5 alternative.

**LSTM** — Long Short-Term Memory. A recurrent network that reads a sequence one token at a time and
carries a state, with gates controlling what is remembered. Used here over SMILES tokens.

**Bidirectional** — Reading the sequence forwards and backwards and combining both, so every
position has context from each side.

**CNN** — Convolutional neural network. Applies small learned filters across a grid, detecting local
patterns wherever they occur. **VGG16 is a CNN** — a specific one from 2014 trained on photographs,
not a separate category.

**Encoder** — Any network that turns an input into a fixed-length vector summarising it. This
project has three, reading three views of the same molecule.

**Embedding** — The fixed-length vector an encoder produces.

**Late fusion** — Running encoders independently and combining their output vectors at the end. What
this project does.

**Gate** — A learned weight, here one per branch, that scales how much of each encoder's vector
reaches the trunk. Reading the gates out after training shows which representation each endpoint
depends on.

**Head** — A small output layer, one per prediction target, sitting on the shared trunk.

**Masked loss** — Computing loss only on the heads for which a row actually has a label. Essential
here, because most molecules are labelled for exactly one endpoint.

**Multi-task learning** — Training one model to predict several targets at once, so that
representations are shared.

**Ablation** — Removing one component and remeasuring, to establish what that component contributed.
The ablation grid is this project's main result.

**Baseline / control** — A simpler model the complex one must beat. Here, XGBoost on fingerprints
and descriptors.

**XGBoost** — Gradient-boosted decision trees. Not deep learning, and frequently better than deep
learning on tabular molecular features at this data scale.

**Leakage** — Information from the test set influencing training, directly or indirectly. Produces
results that look excellent and do not reproduce.

**Applicability domain** — The region of chemical space where a model's predictions are trustworthy,
because it saw similar molecules in training.

---

## Metrics

**MAE** — Mean absolute error. Average size of the mistake, in the target's own units. Lower is
better.

**RMSE** — Root mean squared error. Like MAE but punishes large errors more.

**Spearman** — Rank correlation, −1 to 1. Measures whether the ordering is right, ignoring absolute
values. Used where magnitude spans orders of magnitude.

**AUROC** — Area under the ROC curve, 0.5 (chance) to 1. The probability a random positive is ranked
above a random negative.

**AUPRC** — Area under the precision–recall curve. The right metric when positives are rare; AUROC
flatters a model on imbalanced data.

**Accuracy** — Fraction correct. **Not used here.** Several endpoints are imbalanced enough that a
constant predictor scores well.

---

## Tooling

**RDKit** — The open-source cheminformatics library. Parses SMILES, builds graphs, computes
fingerprints and descriptors, draws molecules.

**TDC (Therapeutics Data Commons)** — The curated benchmark collection supplying the 22 ADMET
datasets, their official splits and their evaluator.

**PyTorch Geometric** — PyTorch extension for graph neural networks; handles batching molecules of
different sizes.

**PyTorch Lightning** — Removes training-loop boilerplate and standardises checkpointing, logging
and multi-device handling.

**Hydra** — Composable YAML configuration. Makes every run a config rather than an edited file.

**MLflow** — Experiment tracking: parameters, metrics and artefacts per run.

**Optuna** — Hyperparameter search.

**Parquet** — Columnar file format; the processed-data layer.

**DuckDB** — An in-process SQL engine that queries Parquet files directly, with no server and no
import step.

**TorchScript** — A serialised, Python-free form of a trained model, for serving.

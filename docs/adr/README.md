# Architecture Decision Records

One file per decision that would otherwise be re-argued. Format: context, decision, consequences.

| ADR | Decision | Status |
|---|---|---|
| [0001](0001-keep-three-architectures.md) | Keep GNN, CNN and RNN, fused in parallel rather than chained | Accepted |
| [0002](0002-pytorch-over-tensorflow.md) | PyTorch and PyTorch Geometric, not TensorFlow/Keras | Accepted |
| [0003](0003-tdc-as-data-source.md) | TDC ADMET benchmark group as the sole ADMET data source | Accepted |
| [0004](0004-drop-vgg16.md) | Drop VGG16; small CNN on fingerprints instead | Accepted |
| [0005](0005-feasibility-as-retrosynthesis.md) | Feasibility is retrosynthesis on USPTO-50k, not SAscore regression | Accepted |
| [0006](0006-no-database-for-training.md) | Parquet and DuckDB for training data; PostgreSQL only in serving | Accepted |
| [0007](0007-single-task-before-multitask.md) | Single-task models before the 22-head joint model | Accepted |
| [0008](0008-monorepo-shape.md) | One monorepo split by audience; the model gets its own top-level directory | Accepted |
| [0009](0009-node-backend-python-inference.md) | Node + Express backend with a Python inference service behind it | Accepted |
| [0010](0010-per-endpoint-applicability-domain.md) | Applicability domain is per endpoint, graded, and threshold-calibrated per training set | Accepted |
| [0011](0011-no-user-accounts.md) | No user accounts in v1; IP rate limiting, capability links, API keys if gating is needed | Accepted |
| [0012](0012-cross-split-duplicates.md) | Standardisation collapses 30 molecules across the TDC split; the training-side copy is removed | Accepted |
| [0013](0013-tdc-supplied-validation-split.md) | The validation split is TDC's own, uneven fractions included | Accepted |
| [0014](0014-no-third-party-weights.md) | No third-party weights; two-stage training of our own networks | **Reversed 2026-12-25** — GNN branch is MiniMol |
| [0015](0015-canonical-uspto-split-and-section-1b-scope.md) | Adopt the canonical USPTO-50k partition; §1b is not a retrain mandate where no label is shared | Accepted |
| [0016](0016-two-way-feasibility-verdict.md) | The feasibility verdict ships two-way; `feasible` returns only when a catalogue is supplied | Accepted |

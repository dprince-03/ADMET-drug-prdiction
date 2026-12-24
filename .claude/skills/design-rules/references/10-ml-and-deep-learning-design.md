# 10 — Machine Learning, Deep Learning & LLM System Design Rules

## 1. Before ML
- **Do you need ML?** If rules or heuristics get you 80% there, ship them first and collect data (Google's Rules of ML #1).
- Define the objective as a measurable business metric, then a proxy ML metric that correlates with it.
- Establish a **baseline** (heuristic, majority class, linear/logistic regression, gradient-boosted trees). Every complex model must beat it meaningfully.
- Tabular data: gradient-boosted trees (XGBoost/LightGBM/CatBoost) usually beat deep learning. Images, audio, text, sequences: deep learning / pretrained models.

## 2. Data
- Data quality and labels matter more than architecture. Audit labels (agreement rates, guidelines, edge cases).
- **Splits**: train/validation/test fixed before modeling; test set touched only at the end.
- **Prevent leakage**: split by time for temporal problems, by entity (user/patient/tenant) when rows from the same entity are correlated; fit preprocessing on training data only; no future information in features.
- Handle imbalance with the right metric and class weights/resampling — not by inflating accuracy.
- Version datasets (DVC, lakeFS, or dated snapshots) and record data lineage.

## 3. Features & training
- Feature logic shared between training and serving (feature store or shared code) to avoid **training–serving skew**.
- Start simple, add complexity one change at a time; track every experiment (MLflow, Weights & Biases, Trackio).
- Hyperparameter search after the pipeline is correct, not before.
- Reproducibility: seeds, pinned dependencies, config files, logged code commit and data version.

## 4. Deep learning recipe
1. Become one with the data (look at many examples; inspect label noise and class balance).
2. Set up end-to-end training + evaluation skeleton with a tiny model; verify loss at initialisation is sensible.
3. **Overfit a single small batch** to prove the model/pipeline can learn.
4. Regularise: more data/augmentation, pretrained backbones (transfer learning), dropout, weight decay, early stopping.
5. Tune: learning rate first (warm-up + cosine/one-cycle), then batch size, then architecture.
6. Squeeze: ensembles, longer training, test-time augmentation — only if the gain justifies cost.
- Prefer **fine-tuning pretrained models** (Hugging Face) over training from scratch; consider parameter-efficient fine-tuning (LoRA/QLoRA) for large models.
- Mixed precision, gradient accumulation and checkpointing to fit hardware; monitor gradients and loss curves for divergence.
- Load untrusted weights only in safe formats (**safetensors**), never untrusted pickles.

## 5. Evaluation
- Metric fits the cost of errors: precision/recall/F1/PR-AUC for imbalanced classes; ROC-AUC for ranking; MAE/RMSE/MAPE for regression; calibration (Brier score, reliability plots) when probabilities drive decisions.
- Slice-based evaluation: performance per segment, region, language, device, tenant — averages hide failures.
- Error analysis on misclassified examples drives the next iteration.
- Offline gains must be confirmed online (A/B test or shadow deployment).

## 6. Serving & MLOps
- Choose batch vs. real-time inference by latency need; cache predictions when inputs repeat.
- Model registry with versions, stages and model cards (intended use, data, metrics, limitations).
- CI/CD for models: automated tests (data schema, model quality thresholds, latency), canary or shadow rollout, instant rollback.
- **Monitor**: input data drift, prediction drift, performance against delayed labels, latency, cost; alert and retrain on triggers or schedules.
- Keep a human in the loop for high-stakes decisions; log predictions with inputs for audit.

## 7. LLM application design
- **Prompting first, then RAG, then fine-tuning**: most problems are solved by clear prompts + good retrieval; fine-tune for style/format/latency/cost, not for knowledge that changes.
- **Evals before features**: build a test set of real tasks with graders (exact match, rubric, model-graded with spot checks); run on every prompt/model change.
- **RAG**: good chunking (by structure, with overlap), hybrid search (keyword + vector), reranking, metadata filters (tenant/permissions), citations, and "I don't know" when retrieval is weak.
- **Structured outputs** with JSON schemas validated server-side.
- **Agents**: smallest set of narrow tools, bounded loops, human confirmation for consequential actions, full tracing; prefer deterministic workflows when the steps are known.
- Cost/latency: choose the smallest model that passes evals; prompt caching; streaming; batch APIs for offline work.
- Security: treat model output as untrusted; prompt-injection-aware design; least-privilege tools (Security Audit set file 11).

## 8. Responsible AI
- Fairness: evaluate across demographic groups where relevant and legal; document trade-offs.
- Transparency: disclose AI use to users (EU AI Act Art. 50 transparency applies from Aug 2026); explanations where decisions affect people.
- Privacy: minimise personal data in training and prompts; honour deletion requests across datasets, embeddings and fine-tunes where feasible.
- Governance: model inventory, risk classification (EU AI Act, NIST AI RMF), incident process.

## Sources
Martin Zinkevich, "Rules of Machine Learning" (Google); Andrej Karpathy, "A Recipe for Training Neural Networks"; *Designing Machine Learning Systems* (Chip Huyen); Google "ML Test Score" paper; Anthropic and OpenAI guidance on evals and building agents; NIST AI RMF.

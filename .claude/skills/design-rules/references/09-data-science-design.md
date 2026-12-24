# 09 — Data Science & Analytics Design Rules

## 1. Start from the decision
- Every analysis answers a **decision question**: "Should we expand membership renewals by SMS?" not "Analyse renewals".
- Write down beforehand: the question, the metric, the decision each outcome would trigger, and who decides.
- Prefer the simplest method that answers the question (a well-built SQL query often beats a model).

## 2. Data quality first
- Profile before analysing: row counts, nulls, duplicates, ranges, distributions, freshness, join cardinality.
- Know how each field is produced (who enters it, which system, when it changes). "Garbage in, gospel out" is the main failure mode.
- Document assumptions and exclusions (test accounts, internal users, refunds, time zones).
- Validate with tests in pipelines (dbt tests, Great Expectations/Soda): not null, unique, accepted values, referential integrity, freshness.

## 3. Metrics design
- Define each metric precisely: numerator, denominator, filters, time window, grain, owner (a metrics/semantic layer keeps definitions consistent).
- Pair metrics: a goal metric with guardrail metrics (e.g., conversion ↑ with refund rate and support tickets ≯).
- Prefer rates and cohorts over raw counts; beware vanity metrics.
- **North Star metric** + input metrics for product teams.

## 4. Statistics pitfalls to avoid
- **Correlation ≠ causation** — use experiments or causal methods (DiD, regression discontinuity, synthetic control) for causal claims.
- **Simpson's paradox** — check results within segments.
- **Survivorship and selection bias** — who is missing from the data?
- **Multiple comparisons / p-hacking** — pre-register hypotheses; correct for many tests (Bonferroni/FDR).
- **Regression to the mean** — extreme periods tend to normalise.
- **Small samples** — report confidence intervals, not just point estimates; uncertainty is part of the answer.
- **Base rates** — a 99% accurate test for a rare event still produces mostly false positives.

## 5. Experiment (A/B test) design
- One primary metric chosen in advance; guardrails defined.
- Power analysis → required sample size and duration **before** starting; run full business cycles (at least 1–2 weeks).
- Randomise at the right unit (user, account, tenant) and avoid contamination between groups.
- Check sample ratio mismatch (SRM); don't peek and stop early (or use sequential/Bayesian methods designed for it).
- Report effect size with confidence intervals and practical significance, not just "p < 0.05".

## 6. Analysis workflow & reproducibility
- Code over clicks: SQL/Python/R in version control; notebooks for exploration, scripts/pipelines for anything reused.
- Pin environments (uv/poetry/conda lockfiles); seeds for randomness; parameterised notebooks.
- Separate raw → cleaned → modelled data (e.g., **medallion**: bronze/silver/gold, or dbt staging/intermediate/marts); never edit raw data.
- Peer-review analyses like code; keep a short methods note with every published result.

## 7. Data modeling for analytics
- Dimensional modeling: **facts** (events, transactions) and **dimensions** (who/what/where/when); star schema for BI.
- Define grain explicitly ("one row per invoice line per day").
- Slowly changing dimensions where history matters (SCD type 2).
- ELT with dbt or equivalent; orchestration (Airflow, Dagster, Prefect) with retries and alerts; data contracts with source teams.

## 8. Visualization & communication
- Lead with the answer (one-sentence takeaway), then the evidence, then the method.
- Right chart for the question (see 01 §9); label directly; show uncertainty; start bars at zero; consistent colours for the same entities across charts.
- Dashboards: few metrics, clear definitions, comparison periods, owner and refresh time visible.
- Tailor to the audience: executives get decisions and trade-offs; analysts get methods.

## 9. Ethics & privacy
- Minimise and pseudonymise personal data; aggregate before sharing; suppress small cells (e.g., < 10) to prevent re-identification.
- Lawful basis and purpose limitation (NDPA/GDPR) apply to analytics too.
- Check for disparate impact across groups when analyses drive decisions about people.

## Sources
*Trustworthy Online Controlled Experiments* (Kohavi, Tang, Xu); *The Data Warehouse Toolkit* (Kimball); *Storytelling with Data* (Knaflic); dbt best-practice guides; *Causal Inference: The Mixtape* (Cunningham).

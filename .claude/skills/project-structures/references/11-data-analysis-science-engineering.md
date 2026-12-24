# 11 — Data Analysis, Data Science & Data Engineering

---

## Data analysis / data science project (Cookiecutter Data Science v2 style)
```
project/
├── pyproject.toml  uv.lock
├── README.md                    # question, decision it informs, how to reproduce
├── Makefile                     # make data, make features, make report
├── data/                        # NOT in git (DVC, object storage, or .gitignore)
│   ├── raw/                     # immutable original dumps
│   ├── external/                # third-party data
│   ├── interim/                 # intermediate transforms
│   └── processed/               # final datasets for analysis/modeling
├── notebooks/                   # exploration only; numbered + initials: 1.0-aa-initial-eda.ipynb
├── src/project/                 # reusable code imported by notebooks and pipelines
│   ├── config.py                # paths, constants
│   ├── dataset.py               # load/clean
│   ├── features.py
│   ├── plots.py
│   └── modeling/{train.py,predict.py}   # if any modeling
├── reports/
│   ├── figures/
│   └── analysis.qmd / .md       # Quarto/Markdown report: answer first, then evidence, then method
├── references/                  # data dictionaries, papers
└── tests/                       # tests for src/ (cleaning logic is code!)
```
**Rules:** raw data is read-only; every number in a report is reproducible by a command; logic graduates from notebooks into `src/` once reused; notebooks stripped of outputs in git (`nbstripout`) or paired with scripts (Jupytext).

## SQL-first analytics (dbt)
```
analytics/
├── dbt_project.yml  packages.yml  profiles.yml (not committed with secrets)
├── models/
│   ├── staging/<source>/        # stg_paystack__transactions.sql: 1:1 with sources, renamed/cast
│   ├── intermediate/            # int_* : joins/business logic building blocks
│   └── marts/<domain>/          # fct_payments.sql, dim_members.sql — what BI tools read
├── seeds/  snapshots/  macros/  analyses/
├── tests/                       # singular tests (+ generic tests in .yml)
└── models/**/*.yml              # docs, tests (unique, not_null, relationships), contracts
```

## Data engineering platform (pipelines)
```
data-platform/
├── pipelines/ (or dags/ / assets/)
│   ├── ingestion/               # extract-load: APIs, DB replication (dlt, Airbyte, Fivetran configs)
│   ├── transformation/          # dbt project or Spark jobs
│   └── activation/              # reverse ETL, exports
├── orchestration/               # Dagster definitions / Airflow DAGs / Prefect flows
├── quality/                     # Great Expectations / Soda checks, data contracts
├── schemas/                     # source contracts, event schemas
├── infra/                       # warehouse/lakehouse IaC (BigQuery, Snowflake, Databricks, ClickHouse)
└── tests/
```
**Architecture:** medallion layers (**bronze** raw → **silver** cleaned/conformed → **gold** business-ready) or staging → intermediate → marts. Formats: Parquet + table format (Apache Iceberg / Delta Lake) for lakehouses.

**Production must-haves:** idempotent, re-runnable jobs (partition overwrite), data quality tests that block downstream runs, lineage, freshness SLAs with alerts, PII tagging and masking, cost monitoring on the warehouse.

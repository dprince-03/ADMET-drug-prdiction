# ADR-0006 — Parquet and DuckDB for training data; PostgreSQL only in serving

**Status:** Accepted · **Date:** 2026-12-23

## Context

The author's background is backend engineering, where a relational database is the default home for
data. The question "what kind of database will we use?" arrived early.

## Decision

Training uses no database. Raw CSV from TDC, cleaned Parquet, featurised tensors on disk, DuckDB for
ad-hoc analysis. PostgreSQL and Redis appear only in the optional serving layer.

## Rationale

The whole ADMET benchmark group is under a gigabyte, read-only once written, and read sequentially
in full every epoch. That is the workload a flat columnar file is best at and a relational database
is worst at — there are no point lookups, no concurrent writers, no transactions and no referential
integrity to enforce. Introducing Postgres here would add a service to run, a schema to migrate and
an import step to keep in sync, in exchange for nothing.

DuckDB covers what a database would have been used for during research: it queries Parquet in place
with no server and no import, so `SELECT ... FROM 'data/processed/*.parquet'` works from a notebook
or a script. Label distributions, scaffold overlap checks and error analysis all run through it.

Featurised tensors go to `.pt` files or LMDB because RDKit featurisation is slow enough to dominate
epoch time if repeated; writing once and reading tensors thereafter is the difference between
minutes and hours across 550 runs.

## Consequences

- No database service during development; the repository runs on a laptop with no infrastructure.
- Data directories are gitignored; `results/*.parquet` is committed because it is small and is the
  record of what happened.
- The serving layer carries its own schema and is wholly separate — see [10-SERVING](../10-SERVING.md).
- The RDKit PostgreSQL cartridge, which would enable substructure search over stored molecules, is
  available later if the serving layer grows. Not now.

## Alternatives rejected

- **PostgreSQL for everything** — a backend reflex applied to a sequential-scan workload.
- **SQLite for processed data** — better than Postgres here, but still slower than Parquet for
  full-column scans and with no advantage over DuckDB, which reads Parquet directly.
- **CSV throughout** — no typing, no compression, slow to parse at every stage.

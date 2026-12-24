# 07 — Database & Data Modeling Rules

## 1. Choosing a store
| Need | Default choice |
|---|---|
| Business data with relationships, transactions, reporting | **PostgreSQL** (or MySQL) |
| Flexible documents, nested data read together, rapid schema change | MongoDB — or PostgreSQL `jsonb` first |
| Cache, sessions, rate limits, ephemeral queues | Redis / Valkey |
| Full-text and faceted search | PostgreSQL FTS/`pg_trgm` first; Meilisearch/Typesense/OpenSearch at scale |
| Analytics over large event volumes | ClickHouse, BigQuery, DuckDB (local) |
| Vector similarity (RAG) | `pgvector` first; dedicated vector DB when scale demands |
| Files and media | Object storage (S3/R2/GCS) — store only metadata in the DB |
| Time series | TimescaleDB / ClickHouse |
Rule: **PostgreSQL until proven otherwise.** Every extra datastore is another thing to back up, secure, monitor and keep consistent.

## 2. Modeling rules
- Model the domain, not the screens. Name tables after business concepts (plural, `snake_case`).
- **Normalise to 3NF/BCNF** for transactional data: every non-key column depends on the key, the whole key, and nothing but the key. Denormalise deliberately (read models, materialised views, counters) with a documented sync mechanism.
- Primary keys: surrogate keys (UUIDv7 or identity bigint); natural keys get UNIQUE constraints.
- **Constraints in the database**: NOT NULL, FOREIGN KEY, UNIQUE, CHECK. The application is not the only writer forever.
- Correct types: `timestamptz`, `numeric`/integer minor units for money (never float), `boolean`, `uuid`, `citext` for case-insensitive emails, enums via CHECK or lookup tables.
- Multi-tenant: `tenant_id NOT NULL` on every tenant-owned table, included in unique constraints and leading composite indexes; consider Row-Level Security.
- Audit columns: `created_at`, `updated_at`, `created_by`; history/audit tables for sensitive changes.
- **Soft delete is a decision, not a reflex**: it complicates every query and unique constraint and conflicts with erasure rights. Prefer hard delete + audit log, or archive tables, unless you need restore.
- Avoid EAV (entity-attribute-value) and polymorphic foreign keys without strong reason; `jsonb` for genuinely schemaless attributes.
- Many-to-many via a join table with its own constraints (and its own columns, if the relationship has data).

## 3. Indexing
- Index every foreign key and the columns used in WHERE/JOIN/ORDER BY of frequent queries.
- Composite index order: equality columns first (usually `tenant_id`), then range/sort columns. One good composite beats several single-column indexes.
- Partial indexes for common filters (`WHERE deleted_at IS NULL`, `WHERE status = 'pending'`); covering indexes (`INCLUDE`) for hot read paths.
- Verify with `EXPLAIN (ANALYZE, BUFFERS)` on production-like data; remove unused indexes (they slow writes).
- Use keyset pagination for deep pages; avoid `OFFSET 100000`.

## 4. Queries
- Parameterised queries only. Select only needed columns. No N+1 — batch or join.
- Transactions short; never call external services inside a DB transaction.
- Set `statement_timeout`, `lock_timeout`, `idle_in_transaction_session_timeout`.
- Choose isolation deliberately (Read Committed default; Serializable or row locks for money/inventory) and retry serialization failures.

## 5. Migrations
- Versioned, reviewed, reversible where possible; **expand → migrate → contract** for breaking changes.
- Create indexes concurrently; add constraints `NOT VALID` then validate; backfill in batches outside the schema migration.
- Back up before destructive changes. (Details: `database-migrations` skill.)

## 6. Scaling the database
1. Fix queries and indexes.
2. Connection pooling (PgBouncer); right-size pools.
3. Caching for read-heavy data.
4. Read replicas for reporting and read traffic (accept replication lag).
5. Partition very large tables (by time or tenant).
6. Shard (by tenant) only when one primary can't keep up — it's expensive and permanent.

## 7. Document databases (MongoDB)
- Design for access patterns: embed data read together and bounded; reference unbounded or shared data.
- Schema validation (`$jsonSchema`) even though it's "schemaless".
- Compound indexes start with `tenantId`; avoid unbounded arrays; transactions only when necessary.

## 8. Data lifecycle & privacy
- Retention period per table/category; automated deletion/archival jobs.
- Encrypt sensitive columns (national IDs, BVN/NIN, health data); restrict who can query production.
- Mask or synthesise data for non-production environments.
- Erasure requests must reach backups (by expiry), replicas, caches, search indexes, vector stores and analytics.

## 9. Backup & recovery
- Point-in-time recovery enabled; backups in a separate account/region; restore tested quarterly; RPO/RTO documented.

## Sources
*Designing Data-Intensive Applications* (Kleppmann); *SQL Antipatterns* (Karwin); *The Art of PostgreSQL* (Fontaine); Use The Index, Luke (Winand); MongoDB data-modeling docs.

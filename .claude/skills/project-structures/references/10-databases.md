# 10 — Databases

Two very different meanings: (A) the database layer *of an application*, and (B) *building* a database engine.

---

## A1. Database inside an app repo
```
db/
├── migrations/                  # ordered, immutable once merged
│   ├── 20261210120000_create_members.up.sql
│   └── 20261210120000_create_members.down.sql
├── seeds/
│   ├── dev/                     # fake data for local dev
│   └── reference/               # lookup data required in every env (countries, plans)
├── queries/                     # named SQL (sqlc, pgTyped) — reviewed like code
├── schema.sql                   # generated dump of current schema (for review/diff, not applied)
├── functions/ views/ policies/  # repeatable objects (RLS policies, views) if using a tool that supports them
└── README.md                    # how to migrate, rollback, seed, restore
```
Tools: golang-migrate/goose/Atlas (Go), Flyway/Liquibase (JVM), Alembic (Python), Drizzle/Prisma (TS), EF Core migrations (.NET).

## A2. Dedicated schema/data repo (shared database, data platform team)
```
database/
├── schemas/{core,billing,analytics}/      # per-schema migrations
├── roles/                                 # least-privilege roles & grants as code
├── policies/                              # row-level security
├── jobs/                                  # pg_cron / scheduled maintenance
├── tests/                                 # pgTAP tests for constraints, RLS, functions
├── ci/                                    # migrate against a throwaway DB, lint (squawk), drift check
└── runbooks/                              # backup/restore, failover, upgrade
```
**Must-haves:** migration linting (e.g., `squawk` for PostgreSQL), backward-compatible (expand/contract) changes, PITR backups with tested restores, roles as code, no manual prod changes.

## A3. MongoDB / document stores
```
db/
├── migrations/                  # migrate-mongo scripts (idempotent)
├── validators/                  # $jsonSchema per collection
├── indexes/                     # index definitions as code
└── seeds/
```

---

## B. Building a database engine
```
mydb/
├── src/ (or crates/, internal/)
│   ├── server/                  # wire protocol (e.g., PostgreSQL protocol), connection handling, auth
│   ├── sql/
│   │   ├── parser/              # lexer + parser → AST
│   │   ├── analyzer/            # binding, name resolution, type checking
│   │   ├── planner/             # logical plan → optimizer rules → physical plan
│   │   └── executor/            # operators (scan, filter, join, aggregate), vectorized or volcano
│   ├── catalog/                 # tables, indexes, statistics
│   ├── storage/
│   │   ├── buffer/              # buffer pool, eviction (LRU/clock)
│   │   ├── page/                # page layout, slotted pages
│   │   ├── btree/ or lsm/       # index structure (B+tree or LSM: memtable, SSTables, compaction)
│   │   ├── wal/                 # write-ahead log, checkpoints, recovery (ARIES-style)
│   │   └── fs/                  # file IO abstraction (direct IO, io_uring)
│   ├── txn/                     # MVCC, locks, isolation levels, deadlock detection
│   ├── replication/             # log shipping / Raft
│   └── common/                  # types, errors, config
├── tests/
│   ├── sqllogictest/            # .slt files: SQL in, expected rows out
│   ├── crash/                   # kill -9 and verify recovery
│   └── fuzz/                    # SQL and storage fuzzers
├── bench/                       # TPC-C/TPC-H/YCSB harnesses
└── docs/design/                 # file format spec, recovery protocol, isolation guarantees
```
**Why:** mirrors the classic layering (CMU 15-445 / *Database Internals*): query processing on top, storage and transactions below, each testable alone. File formats and on-disk compatibility are versioned and documented from day one.

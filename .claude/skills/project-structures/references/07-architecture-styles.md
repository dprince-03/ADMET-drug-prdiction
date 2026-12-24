# 07 — Architecture Styles: Monolith, Modular Monolith, Microservices, Distributed

Same product — a membership & billing platform — shown four ways so the differences are concrete.

---

## 1. Layered monolith
One deployable, one database, code organised by layer. Fine for small apps and prototypes.
```
app/
├── controllers/   member_controller, invoice_controller
├── services/      member_service, invoice_service
├── repositories/  member_repo, invoice_repo
├── models/
└── main
```
**Problem at scale:** every feature spans every folder; nothing stops `invoice_service` reaching into member tables. Move to a modular monolith before it hurts.

## 2. Modular monolith (recommended default)
One deployable, one database (ideally schema-per-module), **hard module boundaries**.
```
app/
├── cmd/app/main.go                  # composes modules
├── modules/
│   ├── members/
│   │   ├── api.go                   # PUBLIC: the only thing other modules may import (interfaces, DTOs, events)
│   │   ├── internal/                # handlers, service, repository, models — private
│   │   └── migrations/              # owns its tables (schema: members.*)
│   ├── billing/
│   │   ├── api.go
│   │   ├── internal/
│   │   └── migrations/              # schema: billing.*
│   └── notifications/
├── platform/                        # db pool, event bus (in-process), auth, logging
└── tests/architecture/              # tests that fail when a module imports another's internals
```
**Rules**
- Modules talk via **public interfaces** or **in-process events** (outbox table if delivery must be reliable).
- No cross-module joins or foreign keys across module schemas; reference by ID.
- Each module could become a service by swapping the in-process call for a network call — that's the test of a good boundary.
- Enforcement tools: Go `internal/`, Java **Spring Modulith**/ArchUnit, .NET ArchUnitNET/NetArchTest, TS `eslint-plugin-boundaries`/dependency-cruiser, Nx module boundaries.

## 3. Microservices
Independent deployables, **each with its own database**, owned by separate teams.
```
org/
├── services/                        # (monorepo) or one repo per service (polyrepo)
│   ├── member-service/
│   │   ├── cmd/  internal/  migrations/
│   │   ├── api/openapi.yaml  proto/
│   │   ├── deploy/{helm,k8s}/
│   │   └── Dockerfile
│   ├── billing-service/
│   ├── notification-service/
│   └── gateway/                     # API gateway / BFF (auth, routing, rate limiting)
├── contracts/                       # shared proto/OpenAPI/AsyncAPI + event schemas (versioned)
├── libs/                            # small shared libs: telemetry, auth middleware (keep thin!)
├── platform/                        # service template, Helm base charts, CI templates
└── infra/                           # cluster, databases, broker, observability
```
**Each service must have:** its own datastore, health/readiness endpoints, OpenTelemetry traces, structured logs with trace IDs, metrics, timeouts/retries/circuit breakers, versioned contracts, independent CI/CD, runbook, owner.
**Use when** you have multiple teams, different scaling profiles, or independent release needs. **Don't** use it to fix messy code — you'll get a distributed mess.

## 4. Distributed system (beyond "services calling services")
Systems where correctness depends on coordination: replication, consensus, sharding, stream processing, multi-region.
```
dist/
├── cmd/{node,coordinator,cli}/
├── internal/
│   ├── cluster/            # membership, gossip/heartbeats, failure detection
│   ├── consensus/          # Raft (etcd/raft, hashicorp/raft) or use an external store
│   ├── replication/        # log shipping, quorum reads/writes
│   ├── partitioning/       # consistent hashing / range partitions, rebalancing
│   ├── transport/          # gRPC/QUIC, backpressure, deadlines
│   ├── storage/            # WAL, snapshots, compaction
│   ├── clock/              # injectable clock, hybrid logical clocks
│   └── coordination/       # leases, leader election, fencing tokens
├── sim/                    # deterministic simulation testing harness
├── jepsen/ (or chaos/)     # fault-injection tests: partitions, clock skew, crashes
└── docs/design/            # protocol specs, invariants, TLA+ models (spec/)
```
**Must-haves:** written invariants, deterministic simulation or Jepsen-style tests, injectable time and randomness, idempotent operations, explicit consistency guarantees per API, observability of cluster state.

---

## Choosing
| Signal | Style |
|---|---|
| 1 team, product still changing fast | Modular monolith |
| Several teams blocked on one deploy pipeline | Extract services along proven module boundaries |
| One component needs 50× the scale of others | Extract just that component |
| Need for consensus, replication, multi-region writes | Distributed-system design (or buy: managed DB, Kafka, etcd) |

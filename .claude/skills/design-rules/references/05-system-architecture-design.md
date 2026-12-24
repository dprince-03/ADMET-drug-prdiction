# 05 — System & Architecture Design Rules

## 1. Process (use for any non-trivial system)
1. **Clarify requirements**: users, core use cases, what's out of scope.
2. **Non-functional requirements**: scale (users, RPS, data size), latency targets (p95/p99), availability (SLO), consistency needs, security/compliance, budget, team size.
3. **Back-of-the-envelope estimates** (below).
4. **High-level design**: clients, edge, services, data stores, async paths. Draw it (see `architecture-diagrams`).
5. **Deep dive** the riskiest component (data model, hot path, consistency).
6. **Failure analysis**: what breaks, how we detect it, how we recover.
7. **Evolution**: what changes at 10× and 100× — and what we deliberately won't build yet.
8. Record decisions as ADRs.

## 2. Estimation cheat sheet
- 1 day ≈ 86,400 s ≈ 10⁵ s. 1M requests/day ≈ 12 RPS average; peak ≈ 2–10× average.
- Latency orders of magnitude: L1 cache ~1 ns · RAM ~100 ns · SSD random read ~100 µs · same-datacenter round trip ~0.5 ms · disk seek ~10 ms · cross-continent round trip ~100–150 ms (Lagos ↔ Europe ~80–120 ms, Lagos ↔ US East ~150–200 ms).
- A single well-tuned PostgreSQL primary handles thousands of simple queries/second; most startups never outgrow one primary + read replicas.
- Storage: rows × row size × replication × years; add indexes (often 30–100% extra).

## 3. Scalability rules
- **Start simple**: one region, modular monolith, managed PostgreSQL, Redis, object storage, CDN. Scale the bottleneck you measured.
- **Stateless app servers** (sessions in Redis/DB/JWT) so you can scale horizontally behind a load balancer.
- **Scale reads** with caching and read replicas before sharding.
- **Scale writes** by batching, queueing, partitioning hot tables, then sharding (by tenant ID is natural for multi-tenant SaaS).
- **Move slow work async**: email, PDF generation, webhooks, imports, notifications → queue + workers.
- **CDN** for static assets and cacheable pages — especially important for users far from your servers.
- Watch the **Universal Scalability Law**: contention and coordination make adding nodes give diminishing (even negative) returns.

## 4. Caching rules
- Cache-aside by default; TTL on everything; explicit invalidation on writes.
- Cache keys include tenant and user scope where data differs.
- Protect against **stampedes**: request coalescing, jittered TTLs, early refresh.
- Never cache errors for long; never cache authorization decisions without short TTLs.
- Layers: browser (`Cache-Control`) → CDN → application cache (Redis) → database buffer cache.

## 5. Data & consistency
- Use **strong consistency** for money, inventory, permissions; eventual consistency is fine for feeds, counts, search, analytics.
- One service owns each piece of data; others read via API/events, not by querying its tables.
- **Transactional outbox** for publishing events reliably; **idempotent consumers** (dedupe by event ID).
- **Sagas** with compensations for multi-service workflows; avoid distributed 2PC.
- CAP/PACELC: know what each store does under partition and in normal operation (see the security set, file 08).

## 6. Messaging & async
- Queue (work distribution: RabbitMQ, SQS, BullMQ/Redis, PostgreSQL-backed queues like pg-boss/River) vs. log/stream (event history, replay, many consumers: Kafka, Redpanda, Kinesis).
- At-least-once delivery is the norm → consumers must be idempotent.
- Dead-letter queues with alerts; bounded retries with exponential backoff + jitter.
- Preserve ordering only where needed (per-key partitions).

## 7. Resilience
- Timeouts on every network call; **retries** only for idempotent operations, with backoff + jitter and a budget (avoid retry storms).
- **Circuit breakers** around flaky dependencies; **bulkheads** to isolate pools; **load shedding** under overload.
- **Graceful degradation**: serve cached/partial results if a dependency is down.
- Health checks: liveness (process alive) vs. readiness (can serve traffic).
- Design for **failure of any single instance, zone, and dependency**; know your blast radius.
- Backups tested by restoring; RPO/RTO agreed with the business.

## 8. Multi-tenancy
| Model | Isolation | Cost | When |
|---|---|---|---|
| Shared DB, `tenant_id` column (+ RLS) | Logical | Lowest | Most SaaS; many small tenants |
| Schema per tenant | Medium | Medium | Dozens–hundreds of tenants needing some isolation |
| Database per tenant | Strong | Highest | Few large/regulated tenants, data residency |
- Tenant resolved from the authenticated identity server-side; enforced in every query, cache key, file path, queue message, search index and log.
- Per-tenant rate limits and quotas (noisy neighbours); per-tenant config/branding; tenant-aware observability.

## 9. Security by design
- Threat model at design time (STRIDE); trust boundaries on the diagram.
- AuthN centralised; authZ enforced at every service; least privilege everywhere; secrets in a vault.
- Encrypt in transit and at rest; minimise PII; data classification drives storage and logging decisions.
- Full checklists: the Security Audit set (files 00–11).

## 10. Observability
- **Three signals**: structured logs (with request ID, tenant, user), metrics (RED for services: Rate, Errors, Duration; USE for resources: Utilisation, Saturation, Errors), traces (OpenTelemetry).
- SLOs with error budgets for critical user journeys; alert on symptoms users feel, not on every CPU spike.
- Dashboards per service + one business dashboard.

## 11. API & integration boundaries
- Synchronous APIs for queries and commands needing immediate answers; async events for side effects.
- Versioned contracts; backward-compatible changes by default (see 06).
- Wrap every third-party service behind an internal gateway interface so it can be swapped or mocked.

## 12. Cost & simplicity
- Prefer managed services until the bill or a constraint justifies running it yourself ("boring technology").
- Every new technology needs a defence against the boring alternative: who operates it, what it costs, what we lose.
- Right-size, autoscale, set budgets and alerts; delete unused resources.

## Sources
*Designing Data-Intensive Applications* (Kleppmann); Google SRE books; AWS Well-Architected Framework; *System Design Interview* (Alex Xu); Dan McKinley, "Choose Boring Technology"; Neil Gunther's Universal Scalability Law.

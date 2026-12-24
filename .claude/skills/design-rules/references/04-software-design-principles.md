# 04 — Software Design Principles

## 1. The goal
Good design keeps the **cost of change low**. Every principle below is a tactic for that. When two principles conflict, choose the option that makes the most likely future change cheapest.

## 2. Core principles
- **KISS** — the simplest solution that meets today's requirements. Clever code is a liability.
- **YAGNI** — don't build for imagined requirements. Abstractions arrive when the second or third real case does ("rule of three").
- **DRY** — every piece of *knowledge* has one authoritative place. Duplicated *code* that represents different knowledge is fine; premature deduplication couples unrelated things ("prefer duplication over the wrong abstraction").
- **Separation of concerns** — transport, business rules, and data access live in different places.
- **High cohesion, low coupling** — things that change together live together; modules talk through small, stable interfaces.
- **Law of Demeter** — talk to your direct collaborators, not their internals (`order.total()` not `order.items[0].price.amount`).
- **Composition over inheritance** — inheritance for true is-a with shared invariants; otherwise compose.
- **Make illegal states unrepresentable / parse, don't validate** — convert raw input into rich types at the boundary once (e.g., `Email`, `Money`, `TenantID`), so the core never handles unvalidated data.
- **Fail fast, fail loudly** — detect errors at the earliest point; never silently swallow them; never fail *open* on security decisions.
- **Principle of least astonishment** — names and behaviour do what readers expect.
- **Boy Scout rule** — leave code a little better than you found it (in the same PR only if small and related).

## 3. SOLID (for object/module design)
- **S — Single Responsibility**: a module has one reason to change (one actor it serves).
- **O — Open/Closed**: extend behaviour by adding code (new strategy, new handler), not by editing stable code — applied where change is expected, not everywhere.
- **L — Liskov Substitution**: subtypes honour the contract of their base (no stronger preconditions, no weaker guarantees).
- **I — Interface Segregation**: small, client-specific interfaces (Go: define interfaces where they're consumed).
- **D — Dependency Inversion**: business logic depends on abstractions it owns; infrastructure implements them (repositories, gateways).

## 4. Architecture styles
| Style | Use when | Watch out for |
|---|---|---|
| **Layered** (handler → service → repository) | Most CRUD-heavy business apps | Anaemic services, leaky layers |
| **Hexagonal / Ports & Adapters / Clean** | Rich domain logic, many integrations, long-lived systems | Over-abstraction in small apps |
| **Modular monolith** | Default for new products and small teams | Needs enforced module boundaries |
| **Microservices** | Independent scaling/deploy per domain, multiple teams, proven boundaries | Distributed-systems tax: network failures, data consistency, ops cost |
| **Event-driven** | Decoupled workflows, audit trails, integrations | Debuggability, eventual consistency, ordering |
| **Serverless functions** | Spiky, event-triggered, glue workloads | Cold starts, vendor lock-in, local dev |

Default: **modular monolith** with clear module boundaries and a single database with per-module schemas or ownership rules. Extract a service only when a module has a proven, different scaling, deployment, or ownership need.

## 5. Domain-Driven Design (when the domain is complex)
- **Ubiquitous language**: code uses the business's words (shared with `project-domain-knowledge`).
- **Bounded contexts**: the same word can mean different things in different contexts (e.g., "member" in billing vs. events) — separate models, explicit translation at the boundary.
- **Entities** (identity), **value objects** (immutable, compared by value: Money, Address), **aggregates** (consistency boundary — one transaction modifies one aggregate), **domain events** ("InvoicePaid").
- Repositories per aggregate root; no repository for every table.

## 6. Design patterns that pay off (GoF and beyond)
- **Strategy** — interchangeable algorithms (pricing rules, payment providers).
- **Adapter / Gateway** — wrap third-party APIs behind your own interface (Paystack, Flutterwave, email/SMS).
- **Factory** — complex construction; hides concrete types.
- **Decorator / Middleware** — cross-cutting concerns (logging, auth, retries, caching).
- **Observer / Pub-Sub / Domain events** — decouple side effects from core actions.
- **Command** — encapsulate actions (queues, undo, audit).
- **Repository / Unit of Work** — persistence abstraction and transactional boundaries.
- **State machine** — explicit lifecycles (order, invoice, membership, application status).
- **Outbox / Saga** — reliable cross-service consistency (see 05).
Avoid: Singleton as global state, deep inheritance hierarchies, "Manager"/"Helper"/"Util" god objects.

## 7. Functions & code
- Functions do one thing at one level of abstraction; short enough to read without scrolling.
- Few parameters (≤ 3; otherwise an options object/struct).
- No hidden side effects; pure functions where possible (**functional core, imperative shell**).
- Guard clauses / early returns over deep nesting.
- Names: intention-revealing nouns for data, verbs for functions, booleans as questions (`isActive`).
- Comments explain *why*; code explains *what*.

## 8. Errors
- Distinguish **expected domain errors** (not found, invalid, conflict, forbidden) from **unexpected failures** (bugs, outages).
- Handle errors at the layer that can do something about them; wrap with context elsewhere.
- Every external call has a timeout; every retry is bounded and only for idempotent operations.
- Errors are part of the API contract — design them.

## 9. Testability as a design check
- If code is hard to test, it's usually doing too much or reaching for globals. Inject dependencies (clock, ID generator, HTTP client, repository).
- Test behaviour through public interfaces; mock only at system boundaries.

## 10. Evolvability
- **Expand–contract** for breaking changes (schemas, APIs, events).
- **Hyrum's law**: every observable behaviour will be depended on — keep public surfaces small.
- **Feature flags** for risky changes; remove them when done.
- **ADRs** for decisions that are costly to reverse.
- Measure complexity hotspots (churn × complexity) and refactor there first.

## Sources
*Clean Architecture* / *Clean Code* (R. C. Martin); *A Philosophy of Software Design* (Ousterhout — deep modules); *Domain-Driven Design* (Evans); *Design Patterns* (Gamma et al.); *Refactoring* (Fowler); Alexis King, "Parse, don't validate".

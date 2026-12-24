# 05 — Backend: Web Frameworks & Non-Web Application Backends

---

## Gin (Go)
```
api/
├── cmd/api/main.go                  # load config → open db → build router → http.Server with timeouts → graceful shutdown
├── internal/
│   ├── config/
│   ├── server/
│   │   ├── router.go                # gin.New(), middleware order, route groups
│   │   └── middleware/              # requestid, logger, recovery, auth, tenant, ratelimit, cors
│   ├── httpx/                       # respond.go (envelope), errors.go (domain error → status)
│   ├── member/                      # feature
│   │   ├── handler.go               # Gin handlers: bind → validate → service → DTO
│   │   ├── dto.go
│   │   ├── service.go
│   │   ├── repository.go            # interface + postgres impl (sqlc or pgx)
│   │   ├── model.go
│   │   └── *_test.go
│   ├── billing/
│   └── platform/{postgres,redis,mailer,storage}/
├── db/
│   ├── migrations/
│   ├── queries/                     # sqlc .sql files
│   └── sqlc.yaml
├── api/openapi.yaml
└── Makefile
```
Gin is only the transport layer: keep `gin.Context` out of services (pass `ctx context.Context` and plain structs).

---

## Express / Fastify (Node.js)
See file 03 "Node.js service". Same feature-module shape; with Express 5 async errors propagate natively.

## NestJS (Node.js, opinionated)
```
src/
├── main.ts
├── app.module.ts
├── config/                          # @nestjs/config + validation schema
├── common/                          # guards/, interceptors/, filters/, pipes/, decorators/
├── modules/
│   └── invoices/
│       ├── invoices.module.ts
│       ├── invoices.controller.ts
│       ├── invoices.service.ts
│       ├── invoices.repository.ts
│       ├── dto/  entities/
│       └── invoices.controller.spec.ts
└── database/migrations/
test/                                 # e2e specs
```

---

## Spring Boot (Java/Kotlin)
**Convention:** package-by-feature under the root package containing the `@SpringBootApplication` class.
```
src/main/java/com/acme/platform/
├── PlatformApplication.java         # root: component scan starts here
├── member/                          # feature (= Spring Modulith module)
│   ├── MemberController.java
│   ├── MemberService.java           # public API of the module
│   ├── MemberRepository.java        # Spring Data
│   ├── Member.java                  # entity
│   ├── internal/                    # implementation details (Modulith keeps these private)
│   └── dto/
├── billing/
│   └── ...
├── shared/                          # truly shared kernel (Money, TenantId)
└── config/                          # SecurityConfig, OpenApiConfig, WebConfig
src/main/resources/
├── application.yml
├── application-{dev,prod}.yml
└── db/migration/                    # Flyway: V1__init.sql (or Liquibase changelogs)
src/test/java/com/acme/platform/
├── member/MemberControllerTest.java # @WebMvcTest
├── ModularityTests.java             # ApplicationModules.of(...).verify() — Spring Modulith
└── ...IntegrationTest.java          # @SpringBootTest + Testcontainers (@ServiceConnection)
```
**Why:** each top-level package is a module; **Spring Modulith** verifies modules don't reach into each other's internals and lets modules communicate via application events — a modular monolith you can later split.

**Production must-haves:** Actuator (health/readiness/metrics) secured, Flyway migrations, profiles for config, Testcontainers, `spring-boot-docker-compose` for local dev, OpenTelemetry/Micrometer tracing, Buildpacks or layered jar Docker image.

## Spring (without Boot)
Same package-by-feature code; the differences are infrastructure you wire yourself:
```
src/main/java/com/acme/app/
├── config/
│   ├── AppConfig.java               # @Configuration @ComponentScan
│   ├── WebConfig.java               # @EnableWebMvc, DispatcherServlet init (WebApplicationInitializer)
│   ├── DataConfig.java              # DataSource, TransactionManager, JPA
│   └── SecurityConfig.java
├── <feature packages>/
src/main/webapp/WEB-INF/             # only for WAR deployment to Tomcat/Jetty
```
Use plain Spring when embedding into an existing container/platform or for libraries; otherwise prefer Boot.

---

## FastAPI (Python)
```
app/
├── pyproject.toml  uv.lock
├── src/app/
│   ├── main.py                      # create_app(): routers, middleware, lifespan (startup/shutdown)
│   ├── core/                        # config.py (pydantic-settings), security.py, logging.py
│   ├── db/                          # session.py, base.py
│   ├── modules/
│   │   └── invoices/
│   │       ├── router.py            # APIRouter
│   │       ├── schemas.py           # Pydantic models (request/response)
│   │       ├── service.py
│   │       ├── repository.py
│   │       ├── models.py            # SQLAlchemy 2.0 models
│   │       └── dependencies.py      # Depends(): current_user, tenant
│   └── workers/                     # Celery/arq/Dramatiq tasks
├── alembic/  alembic.ini
└── tests/
```

## Django (Python)
```
project/
├── manage.py
├── config/                          # settings/{base,dev,prod}.py, urls.py, asgi.py, wsgi.py
├── apps/
│   ├── members/                     # models.py, views.py (or api/), serializers.py, admin.py, services.py, selectors.py, tests/
│   └── billing/
├── templates/  static/
└── requirements / pyproject.toml
```
Keep business logic in `services.py` (writes) and `selectors.py` (reads), not in views or model `save()` overrides (HackSoft Django Styleguide).

## ASP.NET Core (C#)
See file 02 (.NET solution). API host uses **Minimal APIs** grouped per feature (`app.MapGroup("/invoices")`) or controllers; endpoints in `Features/<Feature>/` for vertical slices.

---

## Application backends that aren't web APIs

### Background worker / job processor
```
worker/
├── cmd/worker/main.go               # or src/worker.ts, src/app/worker.py
├── internal/
│   ├── jobs/                        # one handler per job type: send_email.go, generate_pdf.go
│   ├── queue/                       # consumer: ack/nack, retries, DLQ, concurrency limit
│   ├── scheduler/                   # cron-like triggers with distributed locks
│   └── platform/
└── deploy/
```
Rules: idempotent handlers, bounded retries with backoff, DLQ with alerting, graceful drain on SIGTERM, per-job metrics.

### Long-running daemon / system service
```
mydaemon/
├── cmd/mydaemon/main.go
├── internal/{config,service,ipc,health}/
├── packaging/
│   ├── systemd/mydaemon.service     # Type=notify, Restart=on-failure, hardening (ProtectSystem, NoNewPrivileges)
│   ├── windows/                     # Windows Service wrapper / installer
│   └── launchd/com.acme.mydaemon.plist
└── configs/mydaemon.example.toml
```

### gRPC service
```
svc/
├── proto/acme/billing/v1/billing.proto   # versioned package path
├── buf.yaml  buf.gen.yaml                # Buf: lint, breaking-change detection, codegen
├── gen/                                  # generated code (never hand-edited)
├── cmd/server/main.go
└── internal/{server,service,store}/
```

### Event/stream processor (Kafka, etc.)
```
processor/
├── src/
│   ├── topology/            # stream graph definitions
│   ├── handlers/            # per event type
│   ├── schemas/             # Avro/Protobuf/JSON Schema (+ schema registry config)
│   └── sinks/               # DB, search, other topics
├── config/                  # consumer groups, partitions, offsets policy
└── tests/                   # replay fixtures
```

### Real-time / game server
```
gameserver/
├── src/
│   ├── net/                 # transport (UDP/WebSocket/QUIC), session management
│   ├── protocol/            # message definitions (flatbuffers/protobuf), versioning
│   ├── simulation/          # authoritative game loop, fixed tick rate
│   ├── rooms/ (matches/)    # lifecycle of a match/room
│   ├── persistence/
│   └── admin/               # metrics, health, admin API
├── shared/                  # code shared with client (types, deterministic logic)
└── loadtest/
```

# 02 — Python, Java, Kotlin (JVM), C# / .NET

---

## Python

**Convention:** `pyproject.toml` (PEP 621) + **src layout**. Tooling default in 2026: **uv** (envs, lockfile, Python versions), **Ruff** (lint + format), **mypy** or **pyright** (types), **pytest**.

### Library / package
```
mypkg/
├── pyproject.toml           # metadata, deps, [tool.ruff], [tool.pytest.ini_options]
├── uv.lock
├── .python-version
├── src/mypkg/
│   ├── __init__.py
│   ├── py.typed             # ship type hints
│   ├── core.py
│   └── _internal/           # leading underscore = private
├── tests/
│   ├── conftest.py
│   └── test_core.py
├── docs/                    # mkdocs-material or sphinx
└── README.md
```
**Why src layout:** tests import the *installed* package, catching packaging mistakes; prevents accidental imports from the working directory.

### Application (service, worker, script suite)
```
myapp/
├── pyproject.toml  uv.lock
├── src/myapp/
│   ├── __main__.py          # python -m myapp
│   ├── settings.py          # pydantic-settings
│   ├── domain/              # pure logic
│   ├── services/
│   ├── adapters/            # db, http clients, queues
│   └── entrypoints/         # api.py, worker.py, cli.py
├── tests/{unit,integration}/
├── migrations/              # alembic
└── Dockerfile
```
Django and FastAPI layouts: see file 05.

**Production must-haves:** pinned lockfile, type checking in CI, `ruff check` + `ruff format --check`, `pip-audit`, multi-stage Docker with non-root user, structured logging, no `print` in services.

---

## Java (plain, Maven or Gradle)

```
myapp/
├── pom.xml                  # or build.gradle.kts + settings.gradle.kts + gradle/libs.versions.toml
├── mvnw  .mvn/              # wrapper: pinned build tool version
├── src/
│   ├── main/
│   │   ├── java/com/acme/myapp/      # reverse-domain packages
│   │   │   ├── billing/              # package-by-feature
│   │   │   └── shared/
│   │   └── resources/
│   └── test/
│       ├── java/com/acme/myapp/
│       └── resources/
└── README.md
```
### Multi-module
```
platform/
├── pom.xml                  # parent: <modules>, dependencyManagement, pluginManagement
├── domain/        pom.xml  src/…
├── application/   pom.xml  src/…
├── infrastructure/pom.xml  src/…
└── app/           pom.xml  src/…      # the runnable module
```
**Why:** the Maven standard directory layout is universal; modules make dependency direction compile-enforced. JPMS (`module-info.java`) adds stronger encapsulation for libraries.

**Production must-haves:** Java 21 or 25 LTS, build wrapper committed, dependency convergence (BOMs), Checkstyle/Spotless, SpotBugs+FindSecBugs, OWASP Dependency-Check or Snyk, reproducible builds.

Spring Boot / Spring layouts: file 05.

---

## Kotlin (JVM backend / library)

```
myservice/
├── settings.gradle.kts
├── build.gradle.kts
├── gradle/libs.versions.toml     # version catalog — single source of versions
├── gradlew  gradle/wrapper/
├── build-logic/                  # convention plugins (shared build config) for multi-module
├── app/src/main/kotlin/com/acme/…   # Ktor or Spring Boot
├── domain/src/main/kotlin/…
└── app/src/test/kotlin/…
```
Android and Kotlin Multiplatform: file 08.

**Production must-haves:** ktlint or detekt, explicit API mode for libraries (`explicitApi()`), coroutines with structured concurrency, Kover/JaCoCo coverage.

---

## C# / .NET

**Convention:** one solution, projects under `src/` and `tests/`, shared build settings at the root. .NET 10 (LTS, Nov 2025) creates the XML-based **`.slnx`** solution format by default.

```
MyApp/
├── MyApp.slnx                    # (or MyApp.sln on older SDKs)
├── global.json                   # pins the SDK version
├── Directory.Build.props         # shared: TargetFramework, Nullable, TreatWarningsAsErrors, analyzers
├── Directory.Packages.props      # Central Package Management: all NuGet versions in one place
├── .editorconfig                 # analyzer severities + formatting
├── src/
│   ├── MyApp.Api/                # ASP.NET Core host (thin)
│   ├── MyApp.Application/        # use cases, DTOs, validators
│   ├── MyApp.Domain/             # entities, value objects, domain events — no dependencies
│   ├── MyApp.Infrastructure/     # EF Core, external services
│   └── MyApp.Worker/             # BackgroundService host
├── tests/
│   ├── MyApp.UnitTests/
│   ├── MyApp.IntegrationTests/   # WebApplicationFactory + Testcontainers
│   └── MyApp.ArchitectureTests/  # NetArchTest/ArchUnitNET: enforce dependency rules
└── deploy/
```
**Why:** "Clean Architecture" project split is the industry default for business apps; project references enforce dependency direction. For smaller apps, a single project with **vertical slices** (`Features/Invoices/CreateInvoice.cs`) is simpler and increasingly preferred.

**.NET Aspire** (optional): adds `MyApp.AppHost` (orchestrates services locally) and `MyApp.ServiceDefaults` (OpenTelemetry, health checks, resilience) projects.

**Production must-haves:** nullable reference types on, warnings as errors, Central Package Management, `dotnet format --verify-no-changes`, health checks, OpenTelemetry, secrets in Key Vault/user-secrets (never `appsettings.json`).

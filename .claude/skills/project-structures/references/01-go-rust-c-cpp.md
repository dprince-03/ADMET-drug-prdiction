# 01 — Go, Rust, C, C++

---

## Go

**Convention source:** the official "Organizing a Go module" guide (go.dev/doc/modules/layout). `golang-standards/project-layout` is popular but *not* official — borrow from it selectively.

### Small service or tool
```
myservice/
├── go.mod  go.sum
├── main.go
├── handler.go  handler_test.go
└── store.go
```
Start here. Add structure when it hurts.

### Production service (multiple binaries)
```
myservice/
├── go.mod  go.sum
├── cmd/
│   ├── api/main.go          # wiring only: config → deps → server → graceful shutdown
│   ├── worker/main.go
│   └── migrate/main.go
├── internal/                # importable only inside this module (compiler-enforced)
│   ├── config/              # env parsing + validation
│   ├── platform/            # infra adapters: postgres/, redis/, httpserver/, logger/, mailer/
│   ├── billing/             # feature package: model.go service.go repository.go handler.go *_test.go
│   ├── member/
│   └── auth/
├── pkg/                     # ONLY code you intend other modules to import (often omit)
├── api/                     # OpenAPI specs, .proto files
├── migrations/              # 0001_init.up.sql / .down.sql
├── deployments/             # Dockerfile, k8s/Helm, render.yaml
├── scripts/
├── testdata/                # fixtures (ignored by go build)
├── Makefile
└── .golangci.yml
```
**Why:** `cmd/<name>` gives one binary per folder; `internal/` hides implementation; feature packages keep cohesion. Avoid package names like `models`, `utils`, `common`.

**Library module:** put the package at the repo root (`github.com/you/lib`), sub-packages as folders, `internal/` for helpers, `example_test.go` for docs.

**Multi-module monorepo:** one `go.mod` per independently versioned module + a `go.work` for local development (don't commit `go.work` unless the whole team uses it).

**Production must-haves:** `go vet`, `golangci-lint`, `govulncheck`, `go test -race`, `toolchain` line in `go.mod`, distroless/scratch image, graceful shutdown, `log/slog` JSON logs.

---

## Rust

### Binary or library crate
```
mycrate/
├── Cargo.toml  Cargo.lock      # commit Cargo.lock for binaries (and now commonly for libs too)
├── src/
│   ├── main.rs                 # or lib.rs for a library
│   ├── config.rs
│   ├── error.rs                # thiserror enums for libs; anyhow at the binary edge
│   └── billing/                # module folder
│       ├── mod.rs  (or billing.rs next to the folder)
│       └── service.rs
├── tests/                      # integration tests (each file = separate crate)
├── benches/                    # criterion benchmarks
├── examples/
├── build.rs                    # only if needed (codegen, linking)
├── rust-toolchain.toml
├── rustfmt.toml  clippy.toml  deny.toml (cargo-deny)
└── .cargo/config.toml
```

### Workspace (production service / multiple crates)
```
myproject/
├── Cargo.toml                  # [workspace] members, [workspace.dependencies], [workspace.lints]
├── Cargo.lock
├── crates/
│   ├── app-server/             # binary: axum/actix wiring
│   ├── app-worker/             # binary
│   ├── domain/                 # pure logic, no IO
│   ├── storage/                # sqlx/diesel/sea-orm
│   ├── api-types/              # shared request/response types (serde)
│   └── xtask/                  # project automation in Rust (cargo xtask …)
├── migrations/
└── deploy/
```
**Why:** crates are Rust's compile and privacy unit; splitting speeds incremental builds and enforces boundaries. Use `pub(crate)` liberally.

**Production must-haves:** `cargo clippy -- -D warnings`, `cargo fmt --check`, `cargo deny` (licences/advisories), `cargo audit`, release profile (`lto`, `codegen-units = 1` where worth it), `#![forbid(unsafe_code)]` unless needed, `tracing` for logs.

---

## C

```
myproj/
├── CMakeLists.txt              # or meson.build / Makefile (autotools for legacy)
├── CMakePresets.json
├── include/myproj/             # PUBLIC headers only (namespaced folder avoids collisions)
│   └── myproj.h
├── src/                        # .c files + PRIVATE headers
│   ├── core.c  core_internal.h
│   └── io.c
├── tests/                      # Unity, CMocka or Check; CTest registration
├── examples/
├── cmake/                      # find modules, toolchain files (cross-compiling)
├── third_party/                # vendored deps (or use Conan/vcpkg)
├── docs/                       # Doxygen config
└── .clang-format  .clang-tidy
```
**Why:** `include/<project>/` is the installable API; everything else stays private. Out-of-source builds (`build/` ignored).

**Production must-haves:** `-Wall -Wextra -Werror` in CI, sanitizers (ASan, UBSan) in test builds, fuzzing (libFuzzer/AFL++) for parsers, static analysis (clang-tidy, cppcheck, CodeQL), install/export targets, versioned SONAME for shared libs.

---

## C++

```
myproj/
├── CMakeLists.txt  CMakePresets.json
├── vcpkg.json  (or conanfile.py)
├── include/myproj/             # public headers (.hpp)
├── src/
│   ├── core/                   # component folders, each with its own CMakeLists.txt (target)
│   ├── net/
│   └── app/main.cpp
├── tests/                      # GoogleTest / Catch2 / doctest
├── benchmarks/                 # Google Benchmark
├── examples/
├── cmake/
├── tools/
├── docs/
└── .clang-format  .clang-tidy
```
Alternative widely used layout: **Pitchfork** (`src/` holding both headers and sources per module, `libs/` for sub-libraries). Pick one and stay consistent.

**Modern CMake rules:** targets not variables (`target_include_directories`, `target_link_libraries`, `PRIVATE/PUBLIC/INTERFACE`); one target per component; `cmake --preset` for configurations; C++20/23 set per target.

**C++20 modules:** supported by CMake 3.28+ with recent compilers; adopt deliberately — tooling is still uneven across compilers and IDEs.

**Production must-haves:** sanitizers, clang-tidy, warnings as errors, package manager lockfile, reproducible builds, ABI policy for shared libraries, crash reporting (Crashpad/Sentry Native) for apps.

# 00 — Principles & Root Files (read first)

Every structure in this set follows the same handful of rules. Learn these and you can lay out a project in a language that isn't listed.

## 1. Rules that apply everywhere

1. **Follow the ecosystem's convention first.** `cmd/` + `internal/` in Go, `src/` layout in Python, Maven layout in Java, Cargo workspaces in Rust. Tools, IDEs and new hires all expect it. Invent structure only where the ecosystem is silent.
2. **Group by feature (domain), not by technical type**, once the app has more than a handful of files. `billing/{handler,service,repo}` beats `handlers/ services/ repos/` with 40 files each — a change touches one folder, and boundaries are visible.
3. **Separate the deployable from the reusable.** Entry points (`cmd/`, `apps/`, `bin/`) are thin; logic lives in libraries/packages that can be tested without starting the app.
4. **Make the public surface small.** Use the language's privacy tools: Go `internal/`, Rust `pub(crate)`, Java package-private + JPMS/Spring Modulith, TS package `exports`, C/C++ private headers in `src/`.
5. **Dependencies point inward.** UI/transport → application/service → domain. Domain code never imports frameworks, HTTP or the ORM.
6. **Config is outside code.** Environment variables or config files loaded and validated at startup; secrets never in the repo.
7. **Tests mirror the source** (or sit next to it, per ecosystem). Unit tests close to code; integration/e2e tests in their own folder.
8. **Everything needed to run it is in the repo**: build scripts, container files, CI, migrations, docs, IaC (or a link to the infra repo).
9. **Generated code is clearly separated** (`gen/`, `generated/`, `*.pb.go`) and either committed consistently or always regenerated — never hand-edited.
10. **Structure grows with the project.** Start flat; split when a folder becomes hard to scan (~15–20 files) or when two teams touch it.

## 2. Standard root files (production-ready repo)

```
.
├── README.md                # what it is, how to run, how to test, how to deploy
├── CLAUDE.md / AGENTS.md    # instructions for AI coding agents (build/test commands, conventions)
├── LICENSE
├── CHANGELOG.md
├── CONTRIBUTING.md          # if others contribute
├── SECURITY.md              # how to report vulnerabilities (+ /.well-known/security.txt on sites)
├── CODEOWNERS               # or .github/CODEOWNERS
├── .editorconfig
├── .gitignore  .gitattributes
├── .env.example             # every env var, dummy values only
├── Makefile / justfile / Taskfile.yml   # one entry point: make dev, make test, make lint
├── Dockerfile  .dockerignore
├── compose.yaml             # local dependencies (DB, cache, queue)
├── .github/
│   ├── workflows/           # ci.yml, release.yml, security.yml
│   ├── dependabot.yml       # or renovate.json
│   └── pull_request_template.md
├── docs/
│   ├── architecture.md
│   ├── adr/                 # 0001-record-architecture-decisions.md …
│   └── runbooks/
└── scripts/                 # dev/ops scripts (not app code)
```

## 3. Monorepo vs polyrepo

| | Monorepo | Polyrepo |
|---|---|---|
| Best for | One product, shared code/types, small–mid teams, atomic cross-cutting changes | Independent products/teams, different release cadences, strict access separation |
| Tooling | Turborepo/Nx/pnpm workspaces (JS), Go workspaces, Cargo workspaces, Gradle/Maven multi-module, Bazel/Pants (polyglot, large) | Shared libraries published as packages; contract repos for APIs |
| Risk | Slow CI without caching/affected-only builds; boundary erosion | Version drift, duplicated tooling, painful cross-repo changes |

Default for a small team building web + mobile + backend: **one monorepo** with `apps/` and `packages/` (see file 06).

## 4. Naming
- Folders: lowercase; kebab-case (JS/TS, docs) or snake_case (Python, Rust modules) or single lowercase words (Go packages) — per ecosystem.
- No `utils/`, `helpers/`, `common/`, `misc/` dumping grounds. If you need one, name it by what it holds (`timeutil/`, `money/`).
- Name packages after what they provide, not what they contain (`auth`, not `authstuff`; Go: `user`, not `models`).

## 5. How to read the other files
Each section gives: **when to use it → the tree → why it's shaped that way → production must-haves**. Trees show a realistic mid-size project; delete what you don't need.

| File | Covers |
|---|---|
| 01 | Go, Rust, C, C++ |
| 02 | Python, Java, Kotlin (JVM), C# / .NET |
| 03 | JavaScript & TypeScript (libraries, Node services) |
| 04 | Frontend: React (Vite), Next.js, generic frontend |
| 05 | Backend: Gin, Express/NestJS, Spring Boot, Spring (non-Boot), FastAPI/Django, ASP.NET Core, application backends that aren't web (workers, daemons, gRPC, game servers) |
| 06 | Fullstack & monorepos |
| 07 | Architecture styles: monolith, modular monolith, microservices, distributed systems |
| 08 | Mobile (Flutter, Kotlin Android, Swift iOS, React Native/Expo, KMP) & desktop (Tauri, Electron, Qt, .NET, native) |
| 09 | CLI & TUI tools |
| 10 | Databases: schema/migrations repos, and building a database engine |
| 11 | Data analysis, data science, data engineering |
| 12 | Machine learning & deep learning |
| 13 | AI: MCP servers, agents, RAG systems, model training repos, AI infrastructure (your own ChatGPT/Claude-style platform) |
| 14 | DevOps & cloud: IaC, GitOps, Kubernetes, platform engineering |
| 15 | Embedded systems, OS engineering, device drivers |
| 16 | Security software: scanners, agents/EDR, SIEM pipelines, crypto libraries, security tooling |

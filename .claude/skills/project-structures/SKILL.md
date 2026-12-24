---
name: project-structures
description: Industry-standard, production-ready folder and file structures for projects in any language or domain — Go, Rust, C, C++, Python, Java, Kotlin, C#/.NET, JavaScript/TypeScript, React, Next.js, Gin, Express, NestJS, Spring Boot, FastAPI, Django, frontend, backend, fullstack, monorepos, monolith, modular monolith, microservices, distributed systems, mobile (Flutter, Android, iOS, React Native), desktop (Tauri, Electron, Qt, .NET), CLI/TUI, databases, data science, ML/DL, DevOps/cloud, MCP servers, AI agents, RAG, model training, AI platforms, embedded, OS kernels, drivers, and security software. Use this skill whenever the user starts a new project, asks how to structure, organise or lay out a codebase or repo, asks "what folders should I have", wants to restructure or split a project, or is setting up a monorepo.
---

# Project Structures

## How to use

1. Identify the language/framework **and** the kind of system (it's usually both: "Go + modular monolith", "Python + RAG").
2. Always read `references/00-principles-and-root-files.md` first, then the matching files:

| Need | Read |
|---|---|
| Go, Rust, C, C++ | `references/01-go-rust-c-cpp.md` |
| Python, Java, Kotlin, C#/.NET | `references/02-python-java-kotlin-csharp.md` |
| JS/TS libraries, Node services | `references/03-javascript-typescript.md` |
| React, Next.js, other frontends | `references/04-frontend-react-nextjs.md` |
| Gin, Express, NestJS, Spring Boot/Spring, FastAPI, Django, ASP.NET, workers, daemons, gRPC, stream processors, game servers | `references/05-backend-frameworks.md` |
| Fullstack apps, monorepos | `references/06-fullstack-monorepos.md` |
| Monolith, modular monolith, microservices, distributed systems | `references/07-architecture-styles.md` |
| Mobile and desktop apps | `references/08-mobile-and-desktop.md` |
| CLI and TUI tools | `references/09-cli-tui.md` |
| Database layer, schema repos, database engines | `references/10-databases.md` |
| Data analysis, data science, data engineering | `references/11-data-analysis-science-engineering.md` |
| ML, deep learning, model serving | `references/12-ml-and-deep-learning.md` |
| MCP servers, agents, RAG, LLM training, AI platforms | `references/13-ai-mcp-agents-rag-models-infra.md` |
| IaC, GitOps, Kubernetes, platform engineering | `references/14-devops-cloud.md` |
| Embedded, OS kernels, drivers | `references/15-embedded-os-drivers.md` |
| Security tools | `references/16-security-software.md` |

3. **Size it to the project.** Trees in the references are mid-size production shapes. For a small project, give the smallest version and say what to add when it grows. Never scaffold empty folders "for later".
4. **If a codebase exists, follow it.** Propose a migration path in small steps rather than a rewrite of the layout.
5. Deliver: the tree, one line per folder on *why*, the root files (README, CLAUDE.md, CI, Dockerfile, .env.example), and the production must-haves for that project type.

## Defaults when the user hasn't decided
- New product, small team → modular monolith in one repo; split later along module boundaries.
- Web + mobile + API → monorepo with `apps/`, `packages/`, `contracts/` (file 06).
- Group by feature, keep entry points thin, keep the public surface small.

Related skills: `module-scaffolding` (generate a feature inside a structure), `design-rules`, `devops-deployment`, `architecture-diagrams`, `coding-conventions`.

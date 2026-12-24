# 06 — Fullstack Apps & Monorepos

---

## A. Single fullstack app (Next.js or similar, one deployable)
Use when one team ships one product and the backend is mostly for that frontend.
```
app/
├── src/app/          # routes, server actions, route handlers (webhooks)
├── src/server/       # db, auth, services — server-only
├── src/components/   # ui + feature components
├── drizzle/ or prisma/   # schema + migrations
├── e2e/              # Playwright
└── ...               # see file 04 (Next.js)
```
Move to a separate API (B or C) when mobile apps, third parties or heavy background processing need the same backend.

## B. Polyglot fullstack monorepo (web + mobile + Go/Java API)
Typical for a product with a web app, mobile app and a backend in another language.
```
product/
├── apps/
│   ├── web/                  # Next.js
│   ├── admin/                # internal dashboard (Vite React or Next)
│   ├── mobile/               # Expo / React Native  (or Flutter, managed outside the JS workspace)
│   ├── api/                  # Go (Gin) or Spring Boot — own build tool, own Dockerfile
│   └── worker/
├── packages/                 # JS/TS shared packages
│   ├── ui/                   # shared React components (web) / design tokens
│   ├── api-client/           # generated from openapi/ (typed fetch client + types)
│   ├── validation/           # shared zod schemas (where both sides are TS)
│   ├── tsconfig/  eslint-config/
├── contracts/
│   ├── openapi/api.yaml      # source of truth for the HTTP contract
│   └── proto/                # if gRPC/events
├── infra/                    # IaC (Terraform/Pulumi) or render.yaml
├── docs/
├── pnpm-workspace.yaml
├── turbo.json                # task graph + caching (or nx.json)
├── go.work                   # if multiple Go modules (optional)
└── .github/workflows/        # path-filtered jobs per app
```
**Rules**
- The **contract** (OpenAPI/proto) sits between frontend and backend; clients are generated, never hand-written.
- Each app owns its build, Dockerfile and deploy; CI runs only affected apps.
- Shared packages have their own `package.json` with `exports`; apps never import another app.
- Dependency direction: `apps/* → packages/*`; `packages/ui` must not import `packages/api-client` unless intended.

## C. TypeScript-only fullstack monorepo (Turborepo/Nx)
```
repo/
├── apps/{web,api,mobile,docs}/
├── packages/{ui,db,auth,config,types,emails}/   # db = Drizzle/Prisma schema + client
├── turbo.json  pnpm-workspace.yaml
```
End-to-end types via tRPC/oRPC or a shared zod contract; `packages/db` is imported only by server apps.

## Production must-haves
- Remote build cache (Turborepo/Nx) and affected-only CI.
- One version policy per ecosystem (pnpm catalogs, Gradle version catalog, Go workspace).
- Contract tests or generated clients so frontend/backend can't silently drift.
- Per-app environments and secrets; preview deployments per PR.
- CODEOWNERS per app/package.

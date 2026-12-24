# 03 — JavaScript & TypeScript

Prefer **TypeScript** for anything that will live longer than a weekend. Package managers: **pnpm** (default for monorepos), npm, or Bun; pick one and commit its lockfile.

---

## Publishable library (npm package)
```
my-lib/
├── package.json             # "type": "module", "exports" map (the public API), "files", "sideEffects"
├── tsconfig.json            # strict: true
├── tsup.config.ts           # or tsdown / unbuild: emits ESM (+ CJS if needed) and .d.ts
├── src/
│   ├── index.ts             # the only public entry (re-exports)
│   ├── feature-a.ts
│   └── internal/            # not exported via "exports"
├── test/                    # vitest
├── CHANGELOG.md             # changesets
└── .changeset/
```
**Rules:** the `exports` field *is* your API — anything not exported is private. Ship types. Publish with **npm trusted publishing** (OIDC from CI) and provenance. Check output with `publint` and `@arethetypeswrong/cli`.

---

## Node.js service (plain, Express/Fastify/Hono)
```
api/
├── package.json  pnpm-lock.yaml
├── tsconfig.json
├── src/
│   ├── server.ts            # http server + graceful shutdown
│   ├── app.ts               # framework app: middleware + route registration
│   ├── config/env.ts        # zod-validated env
│   ├── modules/             # feature folders
│   │   └── invoices/
│   │       ├── invoices.routes.ts
│   │       ├── invoices.controller.ts
│   │       ├── invoices.service.ts
│   │       ├── invoices.repository.ts
│   │       ├── invoices.schema.ts
│   │       └── invoices.test.ts
│   ├── middleware/          # auth, tenant, error handler, request-id, rate limit
│   ├── lib/                 # db, redis, logger, queue clients
│   └── jobs/                # background job handlers
├── migrations/              # drizzle/prisma/knex
├── test/                    # integration (supertest + testcontainers)
└── Dockerfile
```
NestJS layout: file 05.

---

## Script / automation repo
```
scripts/
├── package.json
├── src/
│   ├── commands/            # one file per task
│   └── lib/
└── README.md                # how to run each script, required env
```

---

## Shared config packages (in monorepos)
```
packages/
├── tsconfig/                # base.json, nextjs.json, node.json, react-library.json
├── eslint-config/           # flat config presets
└── typescript-config/       # alternative name used by Turborepo templates
```

**Production must-haves (all JS/TS):** `strict` TypeScript, ESLint flat config or Biome, lockfile committed, `pnpm audit`/Socket for dependencies, install-script allow-list, Node LTS pinned (`.nvmrc` / `engines` / `packageManager` field), no secrets in client bundles.

# 04 — Frontend: React (Vite), Next.js, Generic Frontend

---

## React SPA (Vite)
```
web/
├── index.html
├── vite.config.ts
├── package.json  tsconfig.json
├── public/                      # static files copied as-is (favicon, robots.txt)
└── src/
    ├── main.tsx                 # bootstrap: providers, router
    ├── app/
    │   ├── router.tsx           # React Router / TanStack Router route tree
    │   ├── providers.tsx        # QueryClient, theme, auth
    │   └── layouts/
    ├── features/                # ← most code lives here
    │   ├── invoices/
    │   │   ├── api/             # queries/mutations (TanStack Query hooks), API calls
    │   │   ├── components/      # InvoiceTable.tsx, InvoiceForm.tsx
    │   │   ├── hooks/
    │   │   ├── routes/          # pages for this feature
    │   │   ├── types.ts
    │   │   └── index.ts         # public API of the feature
    │   └── auth/
    ├── components/ui/           # shared primitives (button, dialog, input…) — shadcn/ui lives here
    ├── lib/                     # api client, utils with specific names (format-money.ts)
    ├── hooks/                   # truly shared hooks
    ├── styles/globals.css       # Tailwind v4 @theme tokens
    ├── assets/
    └── test/                    # setup, msw handlers
```
**Rules:** features import from `components/ui` and `lib`, never from each other's internals (only via `features/x/index.ts`). Enforce with ESLint `import/no-restricted-paths` or `eslint-plugin-boundaries`. Popular references: *bulletproof-react*, **Feature-Sliced Design** (layers: app → pages → widgets → features → entities → shared) for large apps.

---

## Next.js (App Router, Next.js 16)
```
web/
├── next.config.ts
├── proxy.ts                     # Next 16 (formerly middleware.ts): redirects/rewrites/headers — not your only auth
├── instrumentation.ts           # OpenTelemetry / Sentry registration
├── package.json  tsconfig.json
├── public/
└── src/
    ├── app/
    │   ├── layout.tsx           # root layout (html, body, fonts, providers)
    │   ├── page.tsx
    │   ├── not-found.tsx  error.tsx  global-error.tsx  loading.tsx
    │   ├── (marketing)/         # route group: no URL segment
    │   │   ├── layout.tsx
    │   │   └── pricing/page.tsx
    │   ├── (app)/               # authenticated area
    │   │   ├── layout.tsx       # checks session server-side
    │   │   ├── dashboard/page.tsx
    │   │   └── invoices/
    │   │       ├── page.tsx
    │   │       ├── [id]/page.tsx
    │   │       ├── actions.ts   # 'use server' — authN + authZ + zod inside each
    │   │       └── _components/ # private folder (underscore = not a route)
    │   ├── api/                 # route handlers: webhooks, public API
    │   │   └── webhooks/paystack/route.ts
    │   ├── sitemap.ts  robots.ts  opengraph-image.tsx
    ├── components/ui/           # shared primitives
    ├── features/                # optional: domain logic shared across routes
    ├── server/                  # 'server-only': db/, auth/, queries/, services/
    ├── lib/                     # client-safe utilities
    ├── styles/globals.css
    └── env.ts                   # zod-validated env (server vs NEXT_PUBLIC_*)
```
**Rules:** colocate route-specific components in `_components`; keep DB access in `server/` with `import 'server-only'`; Server Components by default, `'use client'` at the leaves; never trust `proxy.ts` alone for auth.

---

## Generic frontend (framework-agnostic rules)
Whatever the framework (Vue/Nuxt, Svelte/SvelteKit, Angular, Astro, Solid):
- **Entry/bootstrap** separate from **features**; **shared UI kit** separate from feature components.
- **Routes/pages** thin — they compose feature components and load data.
- **API layer** in one place per feature (typed client, ideally generated from OpenAPI).
- **State**: server state in a query cache (TanStack Query, Nuxt `useFetch`, SvelteKit load); client UI state local; global store only for real cross-cutting state.
- **Design tokens** in one stylesheet/theme; no hard-coded colours.
- **Tests**: component tests next to components; e2e (Playwright) in `e2e/`.

Framework conventions to follow rather than override:
| Framework | Convention |
|---|---|
| Angular | standalone components, `src/app/<feature>/`, Angular CLI schematics, signals |
| Vue / Nuxt | `components/`, `composables/`, `pages/`, `server/` (Nuxt), auto-imports |
| SvelteKit | `src/routes/` (+page.svelte, +page.server.ts), `src/lib/` (`$lib`), `src/lib/server/` |
| Astro | `src/pages/`, `src/components/`, `src/content/` (content collections), islands for interactivity |

**Production must-haves:** CSP + security headers, env split (public vs server), error boundaries, loading/empty/error states, a11y checks (axe), Lighthouse budget in CI, Playwright smoke tests, source maps uploaded privately (not served).

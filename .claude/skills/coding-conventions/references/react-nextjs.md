# React / Next.js Conventions

_Verified against Next.js 16 and React 19.2 (Dec 2026). If the project is on an older version, follow its version's patterns and flag the upgrade._

## Next.js App Router layout
```
app/
  (marketing)/            # route groups
  (dashboard)/
    layout.tsx
    page.tsx
    @modal/default.tsx    # Next 16: every parallel-route slot needs default.tsx
  api/                    # route handlers
proxy.ts                  # Next 16: replaces middleware.ts (Node.js runtime)
components/
  ui/                     # primitives (button, input, dialog)
  <feature>/              # feature components
lib/                      # api client, auth, utils
hooks/
server/                   # server-only code (import 'server-only')
types/
```

## Next.js 16 rules
- **`proxy.ts`, not `middleware.ts`**: export a function named `proxy`. Use it for redirects/rewrites/headers only — auth must still be checked in route handlers, Server Actions and the data layer.
- **Async request APIs**: `await params`, `await searchParams`, `await cookies()`, `await headers()`, `await draftMode()`. Sync access is removed.
- **Caching is opt-in**: enable `cacheComponents: true` and use the `"use cache"` directive (+ `cacheLife`, `cacheTag`) for pages/components/functions that can be cached. Never cache per-user or per-tenant data under a shared key.
- **Revalidation**: `revalidateTag(tag, 'max')` (profile argument now required) for stale-while-revalidate; `updateTag(tag)` inside Server Actions when the user must see their own write immediately; `refresh()` for uncached data.
- **Turbopack** is the default bundler; only drop to `--webpack` for a real incompatibility.
- **React Compiler** (`reactCompiler: true`) is stable — when enabled, don't hand-write `useMemo`/`useCallback` for render performance.
- `next lint` is gone: run ESLint (flat config) or Biome directly.
- Node.js 20.9+ required; prefer the current LTS.

## Components
- Function components + hooks only; PascalCase filenames for components (or the project's kebab-case convention — match it).
- Server Components by default; add `'use client'` only for state, effects, or browser APIs, and push it as far down the tree as possible.
- Props typed; avoid `any`.
- Keep components small; extract hooks for logic (`useInvoices`).
- React 19.2 tools where they fit: `<ViewTransition>` for animated navigations, `useEffectEvent` for non-reactive logic inside effects, `<Activity>` to keep hidden UI state alive.

## Data fetching & mutations
- Server Components fetch on the server; TanStack Query (or SWR) for client-side fetching and caching.
- Server Actions: validate input with zod and check **authentication and authorization inside every action** — they are public POST endpoints.
- Never pass secrets or full DB objects to Client Components.
- Keep React and Next.js on patched versions (React2Shell, CVE-2025-55182, was an unauthenticated RCE in Server Components).

## State
- Local state first; lift only when needed. URL state (search params) for filters/pagination. Context for low-frequency global values (theme, session). Zustand only for genuinely complex client state.

## Forms
- React Hook Form + zod resolver, or native `<form action={serverAction}>` with `useActionState` for simple forms; share zod schemas with the backend.
- Field-level errors; disable submit while pending (`useFormStatus`).

## Styling
- Tailwind v4: tokens live in CSS via `@theme` (no `tailwind.config.js` needed); compose with a `cn()` helper; extract repeated class sets into components, not `@apply` everywhere.
- See `frontend-design-system` for tokens and `anti-slop-ui` for visual quality.

## Env vars
- Only `NEXT_PUBLIC_*` reaches the browser — never put secrets there.

## Accessibility
- Semantic HTML first; label every input; keyboard-operable interactive elements; visible focus states.

## Performance
- `next/image` (configure `remotePatterns`/`localPatterns`), `next/font`, dynamic import for heavy client components, avoid unnecessary `'use client'`.

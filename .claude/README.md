# Claude Skills Pack — 24 Project Skills (updated December 2026)

## What changed in this update
- **Refreshed to current versions**: Next.js 16 (`proxy.ts`, async request APIs, Cache Components, Turbopack, React Compiler), React 19.2, Node.js 22/24/26 LTS, Express 5, Go 1.27, Expo SDK 58 / React Native 0.88 (New Architecture only), PostgreSQL 18 (`uuidv7()`), Redis 8, Tailwind v4 (`@theme`, OKLCH).
- **Security references** synced with the updated audit set (OWASP Top 10:2025, ASVS 5.0, NIST SP 800-63B-4, AI/LLM/agent security file). The quick scan script now also flags unpinned GitHub Actions, workflow script injection, npm install scripts, React2Shell-affected React/Next.js versions, and unsafe model loading.
- **CI template** hardened (workflow linting with zizmor, install-script warning); Docker/compose images bumped.
- **7 new skills** for design, web craft and diagrams (below).

## Skills

| Skill | Triggers on | Status |
|---|---|---|
| `coding-conventions` | Writing/editing code in Go, Node, React/Next.js, Java | updated |
| `module-scaffolding` | "Add a new module/endpoint/CRUD/feature" | updated |
| `security-audit` | Audits, security reviews, compliance readiness, AI feature reviews | updated |
| `code-review` | Reviewing code or PRs (now incl. AI-generated code smells) | updated |
| `testing-standards` | Writing/fixing tests, coverage, test setup | — |
| `database-migrations` | Schemas, migrations, indexes | updated |
| `api-design` | Endpoint design, OpenAPI specs | — |
| `devops-deployment` | Docker, Nginx, CI/CD, Render, AWS | updated |
| `git-workflow` | Commits, branches, PRs, releases | — |
| `debugging-runbooks` | Bugs, errors, outages | — |
| `performance-optimization` | Slow APIs, queries, Web Vitals | updated |
| `frontend-design-system` | UI, components, tokens, accessibility | updated |
| `mobile-development` | React Native/Expo, Flutter, store releases | updated |
| `technical-docs` | READMEs, ADRs, runbooks, CLAUDE.md/AGENTS.md | updated |
| `client-deliverables` | Proposals, estimates, progress reports, handovers | — |
| `project-domain-knowledge` | Project business rules (fill in per project) | — |
| `design-rules` | Any "how should I design/architect X" question — UI, UX, software, systems, API, DB, cloud/DevOps, data science, ML/DL | **new** |
| `anti-slop-ui` | "Looks generic / AI-made / vibecoded", polish, redesign | **new** |
| `premium-web-design` | Premium, high-end, Awwwards-style websites and landing pages | **new** |
| `web-animation` | GSAP, Motion, Lenis, scroll storytelling, page transitions, Reanimated | **new** |
| `3d-web-experiences` | three.js, React Three Fiber, WebGPU, shaders, 3D product viewers | **new** |
| `2d-web-graphics` | SVG animation, canvas, particles, Lottie/Rive, shader backgrounds | **new** |
| `project-structures` | Starting a project, "how should I structure this", restructuring, monorepo setup — 16 reference files covering every language and system type | **new** |
| `architecture-diagrams` | Stack diagrams with logos, C4, sequence, ER, deployment (includes a working HTML/SVG renderer) | **new** |

## Popular community skills worth installing alongside
These are maintained by their authors and go deeper than a general pack can. The new skills above are written independently and complement them, but **avoid installing two skills that cover the exact same job** — overlapping descriptions compete for triggering and you'll get inconsistent results. Pick one per job.

| Job | Community skill | Install (Claude Code) |
|---|---|---|
| Unslop AI-looking UI | heydamir/unslop | `claude plugin install unslop --marketplace heydamir/unslop` |
| Stack diagrams with official logos, PNG/React export | caru-ini/stack-diagram | `npx skills add caru-ini/stack-diagram` |
| Design commands (/audit, /polish, /critique…) | pbakaus/impeccable | see its README |
| Premium company websites with browser checks | Leonxlnx/taste-skill | `/plugin marketplace add Leonxlnx/taste-skill` |
| Official GSAP reference (8 skills) | greensock/gsap-skills | `/plugin marketplace add greensock/gsap-skills` |
| three.js deep reference (13 skills) | cloudai-x/threejs-skills | see its README |
| Design-system data (styles, palettes, fonts) | nextlevelbuilder/ui-ux-pro-max-skill | `npx ui-ux-pro-max-cli init --ai claude` |
| Distinctive frontend design | anthropics/skills → frontend-design | built into Claude apps |

Review any third-party skill's files before installing — skills can run scripts on your machine.

## Installing this pack
- **Claude Code (per project):** copy `.claude/skills/` into the repo root and commit it.
- **Claude Code (personal):** copy the skill folders into `~/.claude/skills/`.
- **Claude.ai:** open each `.skill` file in `packaged/` and save it.
- Updating: replace the old folder for each skill (same name) so you don't end up with two copies.

## Customize first
1. `project-domain-knowledge` — one file per project (TRP, SWAN, Padise, Bibliotheca…).
2. `coding-conventions` — edit to your exact house style.
3. `client-deliverables` — your rates, terms and branding.

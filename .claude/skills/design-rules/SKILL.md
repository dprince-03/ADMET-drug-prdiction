---
name: design-rules
description: Senior-level design rules and review checklists across UI/visual design, UX and interaction, motion/premium/2D/3D web, software design principles (SOLID, DRY, KISS, DDD, patterns), system and architecture design (scaling, caching, consistency, resilience, multi-tenancy), API design, database design, cloud and DevOps (Well-Architected, 12-factor, CI/CD, SRE, FinOps), data science and analytics, and machine learning, deep learning and LLM systems. Use this skill whenever the user asks how to design, structure, or architect something, asks for best practices, principles, or rules, wants a design or architecture reviewed, or is choosing between approaches in any of these areas.
---

# Design Rules

## How to use

1. Identify the area and read only the relevant reference file(s):

| Area | Read |
|---|---|
| Visual design, layout, typography, colour, charts | `references/01-ui-visual-design.md` |
| UX, forms, navigation, states, accessibility, copy | `references/02-ux-interaction-design.md` |
| Motion, premium websites, 2D/3D graphics | `references/03-motion-and-premium-web.md` |
| Code and module design, architecture styles, DDD, patterns | `references/04-software-design-principles.md` |
| Distributed systems, scaling, caching, queues, resilience, multi-tenancy | `references/05-system-architecture-design.md` |
| REST/GraphQL/gRPC/webhook contracts | `references/06-api-design-rules.md` |
| Data stores, schemas, indexing, scaling the DB | `references/07-database-design-rules.md` |
| Cloud, IaC, CI/CD, Kubernetes, SRE, DR, cost | `references/08-cloud-and-devops-design.md` |
| Analysis, metrics, experiments, analytics engineering | `references/09-data-science-design.md` |
| ML, deep learning, MLOps, LLM apps, RAG, agents | `references/10-ml-and-deep-learning-design.md` |

2. Apply rules to the user's actual situation — their scale, team size, budget, deadline. A rule that doesn't fit the context is noise; say why you're departing from it.
3. When reviewing a design, report: **what's good → violations by severity (blocker / should fix / consider) → recommended changes → open questions**.
4. When choosing between options, give a comparison of trade-offs and a clear recommendation with the reason, plus what would change the recommendation.

## Principles that cut across every area
- Optimise for the cost of change; prefer simple, boring, reversible choices.
- Decide with data and explicit requirements (users, scale, SLOs, compliance), not fashion.
- Every rule has a goal behind it; know the goal so you know when the rule doesn't apply.
- Record significant decisions as ADRs (see `technical-docs`).

Related skills: `anti-slop-ui`, `premium-web-design`, `web-animation`, `3d-web-experiences`, `2d-web-graphics`, `frontend-design-system`, `api-design`, `database-migrations`, `devops-deployment`, `architecture-diagrams`, `security-audit`.

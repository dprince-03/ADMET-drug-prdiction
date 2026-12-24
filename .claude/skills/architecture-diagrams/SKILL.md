---
name: architecture-diagrams
description: Produce clear, good-looking architecture and tech-stack diagrams — stack diagrams with product logos, system context/container diagrams (C4), data-flow, deployment, sequence and ER diagrams — as self-contained HTML/SVG, Mermaid, or D2. Use this skill whenever the user asks to diagram, draw, visualize or map an architecture, tech stack, infrastructure, system design, data flow, request flow, database schema, or deployment, or wants a diagram for a README, pitch deck, client proposal, or ADR.
---

# Architecture Diagrams

## Pick the right diagram

| Question the reader has | Diagram | Format |
|---|---|---|
| "What is this built with?" | **Stack diagram** (grouped logos) | `scripts/render_stack.py` → HTML/SVG |
| "What talks to what?" | **C4 Context / Container** | Mermaid `flowchart` or D2 |
| "What happens when a user does X?" | **Sequence** | Mermaid `sequenceDiagram` |
| "Where does data go / who sees it?" | **Data-flow (with trust boundaries)** | Mermaid flowchart + subgraphs |
| "Where does it run?" | **Deployment** | D2 or Mermaid with cloud groups |
| "What are the tables?" | **ER** | Mermaid `erDiagram` |
| "What states can it be in?" | **State machine** | Mermaid `stateDiagram-v2` |

One diagram answers one question. If you need two answers, draw two diagrams.

## Stack diagrams (logos, groups, arrows)

1. Collect the stack in a fixed order: clients → edge/CDN → frontend → backend/API → workers/queues → data stores → auth → payments → email/SMS → observability → CI/CD → hosting/cloud. Ask for anything essential that's missing; don't invent products.
2. Write a JSON spec (see `assets/example-stack.json`): groups (columns or rows), nodes with `label`, optional `icon` (a simple-icons slug, an image URL, or a local SVG path), and edges `[from, to, label]`.
3. Run: `python3 scripts/render_stack.py spec.json -o stack.html` (add `--theme dark`, `--direction TB`). The output is one self-contained HTML file with inline SVG, light/dark aware.
4. Logos: the script uses Simple Icons by slug (`cdn.simpleicons.org/<slug>`) when online and falls back to a monogram tile when an icon can't load. Use **official** logos only; never redraw or recolour a brand mark. For cloud services, use the provider's official architecture icon packs (AWS, Google Cloud, Azure).
5. Open the result in a browser (or screenshot it) and check: no arrow crosses a label, groups aligned, nothing clipped at 1280px and 390px.

## Mermaid / D2 rules

- Direction: `LR` for flows and stacks, `TB` for hierarchies.
- Name nodes by role + product: `API["API (Go/Gin)"]`, `DB[("PostgreSQL 18")]`.
- Use subgraphs for boundaries: trust boundaries, VPCs, tenants, environments.
- Label every edge with the verb or protocol: `-->|HTTPS/JSON|`, `-->|enqueue|`.
- ≤ 15 nodes per diagram; split beyond that.
- No colour without meaning; if you colour, add a legend.
- Keep the source next to the docs (`docs/diagrams/*.mmd` or `.d2`) so it stays editable.

Templates for each diagram type: `references/templates.md`.

## Quality checklist

- [ ] Title says what and when (e.g., "TRP Platform — production, Dec 2026")
- [ ] Every box is a real component; every arrow has a label and direction
- [ ] External systems visually distinct from ours
- [ ] Trust boundaries / networks shown where security matters
- [ ] Readable at the size it will be shown (slide, README, phone)
- [ ] Source file committed alongside any exported PNG/SVG

Inspired by community stack-diagram skills (e.g., caru-ini/stack-diagram, which resolves official logos and renders HTML/PNG/React); this version is independent and dependency-free.

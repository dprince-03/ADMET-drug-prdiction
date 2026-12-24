---
name: anti-slop-ui
description: Detect and remove "AI slop" from user interfaces — the generic, vibecoded look (purple/cyan gradients, glows, glassmorphism everywhere, emoji labels, shouty copy, uneven spacing, centred-everything heroes, three identical feature cards) — and redesign screens so they have their own character. Use this skill whenever the user says a UI looks generic, AI-generated, templated, "vibecoded", cheap, or "like every other SaaS", asks to polish, unslop, deslop, redesign, or make a dashboard/landing page/app look professional, or before shipping any UI Claude generated.
---

# Anti-Slop UI

Generated UI drifts to the statistical average of the web. This skill pulls it back to something a real designer would sign off on. It doesn't replace the project's design system — it enforces it.

## Workflow

### 1. Audit (before touching code)
Look at the actual rendered screen (screenshot via browser tools if available; otherwise read the components). List every slop sign with its location, using `references/slop-catalog.md`. Rate the screen: **clean / some slop / heavy slop**. If it's already clean, say so and suggest only small refinements — don't redesign for the sake of it.

### 2. Direction (propose, then wait if the user is present)
Write a 4-line direction drawn from the *product*, not from trends:
- **Character**: 2–3 adjectives (e.g., "calm, exacting, archival").
- **World**: where the visual language comes from (e.g., "legal filing systems, ledger paper, library stamps").
- **Colour moments**: the one or two places colour is allowed to be loud; everything else neutral.
- **Signature detail**: one memorable, product-specific element (a custom divider, a data-ink chart style, a stamp motif).

### 3. Passes — in this order (each pass makes the next one easier)
1. **Spacing** — one scale (4/8 px base), consistent section rhythm, align to a grid, equal content edges.
2. **Colour** — strip decorative gradients/glows; tinted neutrals; one accent; semantic colours only for meaning.
3. **Icons** — one icon family, one stroke weight, one size per context; remove decorative and emoji icons.
4. **Copy** — specific, calm, sentence case; replace hype ("Supercharge your workflow 🚀") with what the thing does.
5. **Type** — at most two families, a real scale, tighter headings, comfortable body measure (60–75 characters).
6. **Layout** — break the template: vary section structure, use asymmetry where it helps, real hierarchy (one primary action per view).
7. **Details** — borders vs shadows (pick one primary depth cue), radii consistent, focus/hover/active/disabled states, empty/loading/error states.
8. **Visuals** — real screenshots, real photos, or purposeful illustration; no generic 3D blobs or stock "abstract AI" art.
9. **Motion** — remove gratuitous motion; keep a quiet entrance and meaningful state transitions (see `web-animation`).

### 4. Verify
Re-screenshot at 390, 768, 1280 and 1440 px, light and dark if supported. Re-run the audit list; every item should be fixed or deliberately kept with a reason.

## Hard rules

- Never introduce: purple→blue/cyan gradients as default branding, neon glows on dark backgrounds, glassmorphism as a general surface style, emoji as UI labels, bounce/elastic easing, gradient text on body headings, "✨ AI-powered" badges without substance.
- Never use pure `#000`/`#fff`/neutral grey as the whole palette — tint neutrals toward the brand hue.
- Never put grey text on coloured backgrounds; check contrast (WCAG AA).
- Don't invent fake social proof, fake logos, fake metrics or fake testimonials — use clearly marked placeholders.
- Keep the user's brand colours, logo and content; restyle around them.

## Output

```
## Slop audit — <screen>
Rating: heavy slop
1. Purple→cyan gradient hero background (Hero.tsx:12)
2. Emoji used as feature icons (Features.tsx:30–48)
...
## Direction
Character / World / Colour moments / Signature detail
## Changes by pass
Spacing: ... Colour: ... (file:line)
## Before → after notes
```

## References
- `references/slop-catalog.md` — the full catalogue of slop patterns and what to do instead.

Inspired by the approach of community skills such as heydamir/unslop, pbakaus/impeccable and Leonxlnx/taste-skill; written independently. Install those originals too if you want their scripts and maintained rule sets.

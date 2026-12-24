---
name: premium-web-design
description: Design and build premium, high-end, award-calibre marketing websites and landing pages — company sites, product launches, portfolios, agency and studio sites — with strong art direction, editorial typography, real assets, deliberate layout, restrained cinematic motion, and fast, accessible delivery. Use this skill whenever the user asks for a premium, luxury, high-end, Awwwards-style, Apple-like, Stripe-like, cinematic, elegant or "expensive-looking" website or landing page, or wants an existing site to look more premium or professional.
---

# Premium Web Design

Premium is not effects. It is **restraint, precision and specificity**: a clear idea, executed consistently, with nothing generic in it.

## Workflow

1. **Classify the site** — the class decides how much spectacle is appropriate:
   | Class | Examples | Effects budget |
   |---|---|---|
   | `software` / `tech` | SaaS, dev tools, AI products | Product UI as hero, subtle shader/3D allowed |
   | `gaming` / `creative studio` / `portfolio` | Studios, agencies, artists | Highest — scroll scenes, WebGL, bold type |
   | `product` | Physical goods, apps | Product photography/3D model, scroll reveal of features |
   | `service` / `professional` | Law, consulting, institutes, NGOs | Low — editorial type, photography, near-zero gimmicks |
   | `place` / `hospitality` | Restaurants, hotels, events | Photography-led, warm, menus/booking front and centre |
2. **Write a one-page art direction** (save as `DESIGN.md` if the project has none): positioning line, audience, 3 adjectives, references (real sites, named), type pairing, palette with roles, imagery style, motion stance, signature element.
3. **Plan section by section** — each section has one job (claim, proof, how it works, details, social proof, pricing, CTA). Write the copy first; layout serves the copy.
4. **Build** with the project's stack (see `references/build-rules.md`), motion via `web-animation`, 3D via `3d-web-experiences`.
5. **Check in a real browser** at 1440, 1280, 1024, 768 and 390 px; light/dark if offered; `prefers-reduced-motion`; Lighthouse ≥ 90 performance on mobile for the hero page.

## Principles

- **One big idea per page.** A strong headline + one undeniable visual beats ten sections of features.
- **Typography carries the brand.** Use a display face with character (paid foundry or a quality free one: e.g., Fraunces, Instrument Serif, Space Grotesk, Geist, Satoshi, General Sans), a calm text face, a strict scale, tight display tracking, generous line-height for body.
- **Grid and white space.** 12-column grid, generous margins, consistent section spacing; break the grid deliberately, never accidentally.
- **Real assets only.** Real product screenshots, real photography (licensed), real logos with permission, real numbers. Placeholders must be obviously placeholders.
- **Colour restraint.** Mostly neutrals with a single confident accent, or a bold full-colour brand used consistently. No default purple gradients (see `anti-slop-ui`).
- **Motion with purpose.** A hero entrance + one or two signature moments per page; micro-interactions on hover/focus. Never block content behind animation.
- **Details signal quality**: optical alignment, hanging punctuation, consistent icon stroke, custom cursor/selection colour only if on-brand, crisp favicon and OG image, real 404 page.
- **Speed is part of premium.** A beautiful site that takes 6 s to load on a Lagos 4G connection is not premium. Budget: LCP < 2.5 s, JS for the hero < 200 KB gzipped where possible, video posters, lazy WebGL.

## Section patterns that read as high-end
- Editorial hero: oversized serif headline, short subline, one CTA, full-bleed photo or product.
- Product-as-hero: real UI in a device-free frame with subtle depth, annotated on scroll.
- Sticky storytelling: pinned visual that changes as text steps scroll past (3–5 steps max).
- Proof strip: real customer logos (greyscale, consistent height) + one quantified result.
- Bento with real content (not icon cards) — each tile shows the actual feature.
- Closing CTA with a single sentence and a single button; footer that's useful (sitemap, contact, legal).

## References
- `references/build-rules.md` — implementation rules (stack, assets, fonts, images, SEO, accessibility, performance budgets).

Approach informed by community skills such as Anthropic's frontend-design, Leonxlnx/taste-skill and pbakaus/impeccable; written independently.

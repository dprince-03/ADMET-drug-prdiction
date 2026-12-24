# 01 — UI & Visual Design Rules

Rules for how interfaces *look*. Pair with 02 (how they behave) and 03 (motion).

## 1. Hierarchy
- Every screen has **one primary action** and one main message. If everything is emphasised, nothing is.
- Create hierarchy with, in order of subtlety: **position → size → weight → colour → decoration**. Reach for decoration last.
- Squint test: blur the screen; the most important thing should still stand out.
- De-emphasise secondary content instead of over-emphasising primary content (lighter colour, smaller size).

## 2. Layout & grid
- Use a grid: 12 columns desktop, 8 tablet, 4 mobile; consistent gutters (16–32 px).
- Shared container with **equal left/right content edges**. Max content width ~1200–1440 px; text measure **45–75 characters** (aim ~66).
- Align to edges, not to "visually close enough". Optical adjustments (icons, round shapes, punctuation) are deliberate exceptions.
- Group related items by proximity (Gestalt): space *within* a group < space *between* groups.
- Mobile first: design the 360–390 px layout before the desktop one.

## 3. Spacing
- One spacing scale on a **4 or 8 px base**: 4, 8, 12, 16, 24, 32, 48, 64, 96, 128. No arbitrary values.
- Start with too much white space, then remove. Cramped is the most common amateur signal.
- Vertical rhythm: consistent section padding from the scale (e.g., 96/128 desktop, 64 mobile).

## 4. Typography
- **Max two typefaces** (one display/heading, one text) — often one family is enough.
- A modular scale (e.g., 1.2–1.333 ratio): 12, 14, 16, 18, 20, 24, 30, 36, 48, 60, 72.
- Body text **16 px minimum** on web (17–18 for reading-heavy pages); line-height 1.4–1.6 for body, 1.05–1.25 for large headings.
- Tighten letter-spacing on large display text (−1% to −3%); loosen slightly on small caps/labels (+2–8%).
- Left-align body text; centre only short headlines/statements. Never justify on the web without hyphenation.
- Limit weights: regular, medium/semibold, bold. Use weight and size before colour for emphasis.
- Use real typographic characters: curly quotes ’ “ ”, en dash – for ranges, em dash —, ellipsis …, × for dimensions; tabular numerals in tables and prices.

## 5. Colour
- Build palettes by **role**, not by hue: background, surface, text (primary/secondary/muted), border, primary/accent, and semantic success/warning/danger/info.
- 60-30-10 as a starting point: dominant neutral, secondary, one accent.
- Use **OKLCH** (or HSL) to generate even tint/shade ramps (50–950); keep hue consistent across a ramp.
- Tint neutrals slightly toward the brand hue; avoid pure #000 on pure #fff for large areas (use near-black/near-white).
- **Contrast (WCAG 2.2 AA)**: text ≥ 4.5:1, large text (≥ 24 px, or ≥ 18.66 px bold) ≥ 3:1, UI components and graphics ≥ 3:1.
- Never rely on colour alone to convey meaning — pair with icon, text or pattern (≈ 8% of men have a colour-vision deficiency).
- Dark mode is a separate palette, not an inversion: lower contrast surfaces, desaturated accents, elevation by lighter surfaces instead of shadows.

## 6. Depth, shape & surfaces
- Pick a **primary depth cue**: borders *or* shadows *or* surface tint — not all three on one element.
- Shadows: 2–3 elevation levels, soft and consistent light direction (top), slightly tinted.
- Radius scale tied to brand character (sharp = serious/technical; rounded = friendly). Nested radius: inner = outer − padding.

## 7. Iconography & imagery
- One icon family, one stroke width, sized to the text (16/20/24 px), aligned to the text baseline/cap height.
- Icons support labels; icon-only buttons need an accessible name and a tooltip.
- Images: real, relevant, high quality, consistent treatment (crop, colour grade, ratio). No generic stock "team high-five".
- Use consistent aspect ratios in grids (1:1, 4:3, 16:9, 3:4).

## 8. Components
- Design every state: default, hover, focus-visible, active/pressed, disabled, loading, selected, error.
- Buttons: verb + object labels; one primary per view; secondary/tertiary visually quieter; destructive styled distinctly.
- Inputs: visible labels above fields, helper text, inline errors under the field; 44 px tall touch target on mobile.
- Cards only when content is genuinely a unit; lists and tables are often clearer.

## 9. Data visualisation
- Choose by question: comparison → bar; change over time → line; part-to-whole (≤ 5 parts) → stacked bar or (sparingly) donut; distribution → histogram/box; relationship → scatter.
- Start bar axes at zero; label axes and units; direct-label lines instead of legends when possible.
- Maximise data-ink: remove heavy gridlines, 3D effects, shadows, and decorative fills.
- Colour: sequential for ordered data, diverging for above/below a midpoint, categorical (≤ 7) for categories; colour-blind-safe palettes.
- Show context: comparison period, target, units, source, last updated.

## 10. Consistency & systems
- Tokens (colour, type, space, radius, shadow, motion) are the single source of truth; components consume tokens only.
- Document decisions in a `DESIGN.md` or design-system site; new patterns get added, not improvised.
- Consistency beats novelty within a product; novelty belongs to marketing moments.

## 11. Anti-patterns ("AI slop")
Default purple/cyan gradients, neon glows, glassmorphism as a general style, emoji as icons, three identical icon cards, gradient headline text, hype copy, uneven spacing, everything centred, pure-grey palettes. See the `anti-slop-ui` skill catalogue.

## Sources & further reading
Refactoring UI (Wathan & Schoger); Butterick's Practical Typography; WCAG 2.2; Material Design 3 and Apple Human Interface Guidelines; Edward Tufte, *The Visual Display of Quantitative Information*.

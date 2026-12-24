# Slop Catalogue

Each entry: **pattern → why it reads as AI → what to do instead.**

## Colour & surfaces
- **Purple/indigo → cyan gradients** (backgrounds, buttons, text) → the default of countless generators → solid brand colour; if a gradient is used, make it subtle, same-hue, and purposeful.
- **Neon glows / box-shadow halos on dark UI** → "futuristic" cliché, hurts readability → flat surfaces, one subtle elevation shadow.
- **Glassmorphism everywhere** (blur + translucent cards) → low contrast, heavy GPU cost → opaque surfaces; reserve blur for overlays where context matters.
- **Pure black/white/grey neutrals** → lifeless → neutrals tinted 1–3% toward the brand hue (OKLCH chroma ~0.005–0.02).
- **Rainbow of accent colours** → no hierarchy → one accent + semantic success/warning/danger/info.
- **Grey text on coloured background** → fails contrast → use a foreground colour derived from the background.

## Typography
- **Inter/system font for everything with no scale** → generic → pick a typeface with character for display, keep a readable text face; define a modular scale.
- **Huge centred hero headline + small grey subline + two buttons** → the template → vary: left-aligned editorial, split layout with product, statement + proof.
- **Gradient or outlined text on headings** → gimmick → solid text, weight and size do the work.
- **ALL CAPS shouty labels, excessive bold** → noise → sentence case; bold only for emphasis.
- **Body lines wider than ~80 characters** → tiring → max-width ~65ch.

## Layout & spacing
- **Three identical feature cards with icon + title + two lines** → the most generated section on the web → vary card sizes (bento with real content), use a list, a comparison, or a product screenshot with callouts.
- **Uneven spacing** (random 13px, 22px, 37px) → feels unfinished → one spacing scale, consistent section padding.
- **Everything centred** → no reading line → left-align text blocks; centre only short statements.
- **Every section the same height and structure** → monotone → change rhythm: full-bleed, narrow text, dense data, white space.
- **Mismatched left/right content edges** → sloppy → shared container and grid.

## Iconography & imagery
- **Emoji as icons/labels** (🚀 ✨ 💡 🔥) → unprofessional in product UI → one icon set (Lucide, Phosphor, Tabler…) at consistent size/stroke.
- **Decorative icons on every heading** → clutter → icons only where they aid scanning or action.
- **Generic 3D blobs, abstract "AI brain" art, stock handshake photos** → meaningless → real product UI, real photography, or a custom illustration style tied to the product.
- **Mixed icon styles** (filled + outline + duotone) → inconsistent → one style.

## Copy
- **Hype**: "Supercharge", "Revolutionize", "Unleash", "Seamless", "Next-gen", "Effortlessly" → says nothing → state what it does, for whom, with a concrete outcome.
- **Fake specificity**: "Trusted by 10,000+ teams" with no source → dishonest → real numbers or nothing.
- **Exclamation marks and emoji in UI copy** → childish → calm, direct sentences.
- **Lorem ipsum / "John Doe" / invented addresses** shipped → unfinished → real content or clearly marked placeholders.
- **Button labels like "Submit", "Click here"** → vague → verb + object ("Create invoice").

## Components & states
- **Rounded-2xl everything with soft shadow** → template → choose a radius scale tied to the character (sharp for archival/legal, soft for consumer).
- **Borders AND shadows AND background tints on the same card** → over-decorated → pick one primary depth cue.
- **Missing states** (no hover/focus/disabled, no empty/loading/error) → demo-ware → design all states.
- **Tooltips explaining obvious things** → noise → remove or clarify the label.

## Motion
- **Everything fades/slides up on scroll** → monotone, slows reading → animate only key moments.
- **Bounce/elastic easing** → toy-like → ease-out for entrances, ease-in-out for state changes.
- **Long durations (>500 ms) on UI feedback** → sluggish → 150–250 ms for interactions.
- **Parallax/scroll-jacking on content pages** → disorienting → native scroll; reserve scroll scenes for storytelling pages.

## Dashboards specifically
- **KPI cards with giant numbers and green "+12%" everywhere** → meaningless without context → show comparison period, units, and trend sparkline; colour only for real thresholds.
- **Pie/donut charts for everything** → hard to compare → bars, or a table.
- **Sidebar with 15 icon-only items** → unusable → group, label, collapse secondary items.

# 03 — Motion, Premium Web, 2D & 3D Design Rules

## 1. Purpose of motion
Motion must do at least one job: **orient** (where did this come from/go), **focus** (look here), **feedback** (your action worked), **continuity** (this is the same object), or **delight** (sparingly, at peaks). If it does none, remove it.

## 2. Timing & easing
| Kind | Duration |
|---|---|
| Hover/press feedback | 100–150 ms |
| Small UI changes (toggle, dropdown) | 150–250 ms |
| Larger transitions (modal, drawer, card expand) | 250–400 ms |
| Page/route transitions | 400–700 ms |
| Stagger between items | 20–60 ms |
- Exits faster than entrances (~70–80% of the duration).
- Ease-out to enter, ease-in to exit, ease-in-out to move. Springs for interactive/gesture-driven motion.
- Larger distance → slightly longer duration; mobile → slightly shorter than desktop.
- No bounce or elastic in product UI; acceptable in playful illustration.

## 3. Choreography
- One thing leads; the rest follows. Don't animate everything at once.
- Shared elements keep identity across views (View Transitions / Flip).
- Scroll reveals: subtle (opacity + ≤ 24 px translate), once only, trigger early (10–20% visible).
- Pinned scroll stories: 3–5 steps; text never waits on animation to be readable.

## 4. Performance
- Only `transform` and `opacity` per frame; test at 60 fps with 4× CPU throttling.
- Pause anything off-screen; stop loops in background tabs.
- Budget heavy effects (WebGL, video, blur) — they cost battery and data, which matters a lot on mobile networks.

## 5. Accessibility
- `prefers-reduced-motion`: remove parallax, scroll-jacking, auto-play, large movements; keep instant state changes and opacity fades.
- Nothing flashes more than 3 times per second.
- Auto-moving content > 5 s needs pause/stop controls (WCAG 2.2.2).
- Smooth scrolling must not break keyboard scrolling, anchor links, or find-in-page.

## 6. Premium web rules
- One clear idea per page; copy first, design second.
- Editorial typography, generous white space, strict grid, one accent colour (or one bold brand colour used consistently).
- Real assets: product UI, photography, logos with permission, true numbers.
- Effects budget matches the business: studios/games/launches high; professional services low.
- Fast is premium: LCP < 2.5 s on mobile 4G; JS and WebGL loaded after first paint.
- Details: favicon, OG image, 404, selection colour, consistent icon strokes, optical alignment.

## 7. 2D graphics rules
- SVG for crisp vector UI and illustration; Canvas/PixiJS for many moving objects; Lottie/Rive for designer-authored motion.
- Decorative graphics hidden from assistive tech; meaningful ones get text alternatives.
- Cap DPR at 2; reuse objects; one animation loop per page.

## 8. 3D rules
- Use 3D only when the object or experience *is* the story; always provide a static fallback.
- Budgets (mid-range phone): < 100 draw calls, < 500k triangles, hero GLB < 2–5 MB compressed, DPR ≤ 2.
- glTF + Meshopt/Draco + KTX2; environment lighting over many lights; bake static lighting/shadows.
- Render on demand for viewers; dispose resources on unmount; pause off-screen.
- Controls constrained (no camera under the floor), damping on, keyboard alternative for essential actions.

## Sources
Material Design motion guidance; Apple HIG motion; Val Head, *Designing Interface Animation*; GSAP and three.js documentation; WCAG 2.2 (2.2.2, 2.3.1, 2.3.3).

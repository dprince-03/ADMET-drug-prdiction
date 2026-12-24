# Build Rules for Premium Sites

## Stack defaults
- Next.js 16 (App Router, static where possible) or Astro for content-heavy sites; Tailwind v4 with tokens in `@theme`.
- Motion: GSAP (all plugins are free since 2025, incl. SplitText/ScrollTrigger/MorphSVG) + Lenis for smooth scroll, or Motion for React state-driven animation. See `web-animation`.
- 3D: three.js / React Three Fiber, lazy-loaded. See `3d-web-experiences`.

## Fonts
- Self-host via `next/font` or `@font-face` with `font-display: swap`; subset; preload only the hero weights.
- Max 2 families, ~4 weights total. Variable fonts preferred.
- Check licences for commercial web use.

## Images & video
- AVIF/WebP with responsive `srcset`; explicit width/height (no CLS); hero image `priority`/`fetchpriority="high"`.
- Background video: muted, `playsinline`, poster image, < 3 MB, H.264 + AV1/VP9, paused when off-screen and under reduced motion.
- Art-direct crops per breakpoint with `<picture>`.

## Layout
- Container max ~1280–1440 px, side gutters ≥ 16 px mobile / 32–64 px desktop.
- Section vertical rhythm from one scale (e.g., 96/128/160 px desktop, 64/80 mobile).
- Equal left/right content edges; text measure 55–75ch.

## Accessibility
- WCAG 2.2 AA: contrast, focus visible, keyboard path through every interactive element, alt text, reduced-motion variants, captions for video with speech.
- Never hide content until an animation runs; content must exist in the DOM for SEO and screen readers.

## SEO & sharing
- Unique `<title>` and meta description per page; OG/Twitter images (1200×630); `sitemap.xml`, `robots.txt`; JSON-LD (Organization, Product, Article as relevant); canonical URLs.

## Performance budgets (mobile, mid-range Android, 4G)
- LCP < 2.5 s, INP < 200 ms, CLS < 0.1.
- Total JS on landing route ideally < 300 KB gzipped; WebGL and heavy animation libraries loaded after first paint.
- Max ~4 WebGL contexts per page; static fallback for low-power devices and reduced motion.

## Final checks
- [ ] No lorem ipsum, fake testimonials, or invented stats
- [ ] Real favicon, OG image, 404 page
- [ ] Forms work and have success/error states
- [ ] Tested at 390/768/1024/1280/1440 px and on a real phone
- [ ] Lighthouse mobile performance ≥ 90 on the home page

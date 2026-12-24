---
name: web-animation
description: Build high-end web and app animation — micro-interactions, page and route transitions, scroll-driven storytelling, pinned sections, text reveals, parallax, smooth scrolling, layout and shared-element transitions — with GSAP (ScrollTrigger, SplitText, Flip), Motion (formerly Framer Motion), Lenis, CSS scroll-driven animations and the View Transitions API, plus React Native Reanimated. Use this skill whenever the user asks for animations, motion, transitions, scroll effects, "make it feel smooth/alive/premium", Awwwards-style interactions, or reports janky/laggy animation.
---

# Web Animation

## Pick the tool

| Need | Use |
|---|---|
| Hover/focus/press feedback, simple enter/exit | **CSS transitions/keyframes** |
| Scroll-linked progress (reading bars, simple reveals) without JS | **CSS scroll-driven animations** (`animation-timeline: view()/scroll()`) with a fallback |
| Page/route transitions, shared elements | **View Transitions API** (`document.startViewTransition`, React 19.2 `<ViewTransition>`), or GSAP Flip |
| React state-driven motion, layout animations, gestures | **Motion** (`motion/react`) |
| Complex timelines, pinning, scrubbing, text splitting, SVG morphing | **GSAP** + ScrollTrigger/SplitText/MorphSVG (all free) |
| Smooth scrolling | **Lenis**, synced to GSAP's ticker |
| React Native | **Reanimated 4** + Gesture Handler (UI thread) |
| 3D | three.js / R3F driven by GSAP — see `3d-web-experiences` |

Don't add GSAP *and* Motion to the same page unless each has a distinct job.

## Rules that matter

1. **Animate only `transform` and `opacity`** (and `filter` sparingly). Never animate `width`, `height`, `top`, `left`, `margin` — they trigger layout every frame.
2. **Durations**: micro-interactions 120–250 ms; UI transitions 250–400 ms; page transitions 400–700 ms; stagger 20–60 ms per item. Faster for frequent actions.
3. **Easing**: ease-out (`power2.out`, `cubic-bezier(.2,.8,.2,1)`) for entering, ease-in for exiting, ease-in-out for moving between states. No bounce/elastic in product UI.
4. **Purpose**: every animation explains something (where it came from, what changed, what to look at). Remove the rest.
5. **Reduced motion is mandatory**: respect `prefers-reduced-motion` — replace movement with instant or opacity-only changes; disable smooth scroll, parallax and auto-playing video.
6. **Never gate content**: text is in the DOM and readable even if JS fails or animations are off.
7. **Clean up**: React → `useGSAP({ scope })` (auto-reverts); wrap event-handler animations in `contextSafe`; call `ScrollTrigger.refresh()` after layout changes (fonts loaded, images, route change).
8. **Responsive**: `gsap.matchMedia()` to define desktop/mobile/reduced-motion variants; simplify or remove scroll scenes on touch devices.
9. **60 fps**: test with DevTools Performance + CPU 4× throttling; `will-change` only on elements about to animate, removed after.

## Scroll storytelling recipe
1. Section pinned with ScrollTrigger (`pin: true`, `scrub: 0.5–1`), 3–5 steps max.
2. Visual changes per step; text steps scroll normally beside it.
3. `end` sized to content (`+=200%` etc.), markers off in production.
4. Mobile: unpin, show steps stacked.

## Setup snippets
See `references/recipes.md` (Lenis + GSAP sync in Next.js, SplitText reveal, Flip layout transition, View Transitions in Next.js, CSS scroll-driven reveal, Motion layout animation, Reanimated gesture).

## Debugging jank
- Layout thrash → you're animating layout properties or reading layout in a loop.
- Scroll stutter with Lenis → ticker not synced / lagSmoothing on.
- Triggers misplaced → refresh after fonts/images load; check pinned parent's `transform`.
- Memory leak / duplicated animations in dev → missing cleanup (React Strict Mode runs effects twice).

Built with knowledge from GreenSock's official gsap-skills and community skills like DevMartinese/awwwards-animations-skill; install `greensock/gsap-skills` for the maintained official GSAP reference.

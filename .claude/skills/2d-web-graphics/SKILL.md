---
name: 2d-web-graphics
description: Build 2D interactive and animated graphics for websites and apps — SVG illustration and animation, Canvas 2D, generative art, particle effects, PixiJS/WebGL 2D, Lottie and Rive animations, animated icons, illustrated scroll stories, data-driven graphics, and lightweight shader backgrounds (gradients, noise, grain). Use this skill whenever the user wants animated illustrations, SVG or canvas effects, interactive 2D scenes, particles, a generative/creative-coding background, Lottie/Rive integration, or a "2D website" with playful motion.
---

# 2D Web Graphics

## Pick the medium

| Need | Use | Why |
|---|---|---|
| Icons, logos, line illustration, crisp at any size | **SVG** (inline) | DOM-accessible, styleable, small |
| Morphing shapes, line-drawing, path motion | SVG + GSAP (MorphSVG, DrawSVG, MotionPath — free) | precise timeline control |
| Designer-made complex animation | **Lottie** (dotLottie) or **Rive** (interactive state machines) | designers own the motion; Rive files are small and interactive |
| Hundreds–thousands of moving particles/sprites | **Canvas 2D** (≤ a few thousand) or **PixiJS** (WebGL/WebGPU, many thousands) | SVG DOM chokes past a few hundred nodes |
| Generative art / sketches | Canvas 2D or p5.js | fast iteration |
| Animated gradient / noise / grain backgrounds | Small **fragment shader** (WebGL) or CSS | GPU-cheap, resolution-independent |
| Charts and data viz | SVG via D3/visx/Recharts (see `design-rules` data-viz rules) | accessibility, interactivity |

## Rules
- **Accessibility**: decorative graphics get `aria-hidden="true"`; meaningful SVGs get `role="img"` + `<title>`; canvas content that conveys information needs a text/DOM equivalent.
- **Reduced motion**: stop loops, show a static frame.
- **Performance**: `requestAnimationFrame` only, pause when off-screen (`IntersectionObserver`) or tab hidden; size canvas with `devicePixelRatio` capped at 2; avoid per-frame object allocation; batch draws.
- **SVG hygiene**: optimise with SVGO; `viewBox` always; no inline `width/height` that breaks responsiveness; use `currentColor` so icons follow text colour; one stroke width per icon set.
- **Lottie**: prefer dotLottie (`.lottie`, compressed); keep files < 300 KB; lazy-load the player; don't autoplay offscreen.
- **Rive**: use state machines for interactive states (hover, success, error); load the runtime lazily.
- **Shader backgrounds**: keep them subtle; render at reduced resolution and upscale; fallback CSS gradient; never behind body text without a contrast scrim.
- **Brand fit**: 2D motion should match the art direction (see `premium-web-design`); playful bounces are fine in illustration, not in product UI controls.

## Canvas skeleton (DPR-correct, pausable)
```ts
const canvas = document.querySelector('canvas')!;
const ctx = canvas.getContext('2d')!;
let raf = 0, running = false;
function resize() {
  const dpr = Math.min(devicePixelRatio, 2);
  const { width, height } = canvas.getBoundingClientRect();
  canvas.width = width * dpr; canvas.height = height * dpr; ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
}
function frame(t: number) { /* update + draw */ raf = requestAnimationFrame(frame); }
const io = new IntersectionObserver(([e]) => {
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (e.isIntersecting && !reduce && !running) { running = true; raf = requestAnimationFrame(frame); }
  else if (!e.isIntersecting && running) { running = false; cancelAnimationFrame(raf); }
});
new ResizeObserver(resize).observe(canvas); io.observe(canvas);
```

## Shader gradient skeleton (fragment)
```glsl
precision mediump float;
uniform vec2 u_res; uniform float u_time;
void main() {
  vec2 uv = gl_FragCoord.xy / u_res;
  float n = sin(uv.x * 3.0 + u_time * 0.2) * cos(uv.y * 2.0 - u_time * 0.15);
  vec3 a = vec3(0.96, 0.94, 0.90), b = vec3(0.86, 0.80, 0.72);
  gl_FragColor = vec4(mix(a, b, 0.5 + 0.5 * n), 1.0);
}
```
Render to a canvas at 0.5× resolution and scale up with CSS; stop the loop under reduced motion.

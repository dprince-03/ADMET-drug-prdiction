# Animation Recipes

## Lenis + GSAP (Next.js App Router)
```tsx
'use client';
import { useEffect } from 'react';
import Lenis from 'lenis';
import gsap from 'gsap';
import { ScrollTrigger } from 'gsap/ScrollTrigger';
gsap.registerPlugin(ScrollTrigger);

export function SmoothScroll({ children }: { children: React.ReactNode }) {
  useEffect(() => {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const lenis = new Lenis({ lerp: 0.1 });
    lenis.on('scroll', ScrollTrigger.update);
    const tick = (t: number) => lenis.raf(t * 1000);
    gsap.ticker.add(tick);
    gsap.ticker.lagSmoothing(0);
    return () => { gsap.ticker.remove(tick); lenis.destroy(); };
  }, []);
  return <>{children}</>;
}
```

## SplitText headline reveal (masked)
```tsx
'use client';
import { useRef } from 'react';
import gsap from 'gsap';
import { SplitText } from 'gsap/SplitText';
import { useGSAP } from '@gsap/react';
gsap.registerPlugin(SplitText, useGSAP);

export function Reveal({ text }: { text: string }) {
  const ref = useRef<HTMLHeadingElement>(null);
  useGSAP(() => {
    const mm = gsap.matchMedia();
    mm.add('(prefers-reduced-motion: no-preference)', () => {
      const split = SplitText.create(ref.current!, { type: 'lines,words', mask: 'lines' });
      gsap.from(split.words, { yPercent: 110, duration: 0.8, ease: 'power3.out', stagger: 0.04 });
      return () => split.revert();
    });
  }, { scope: ref });
  return <h1 ref={ref}>{text}</h1>;
}
```

## Pinned scroll scene
```ts
gsap.timeline({ scrollTrigger: { trigger: '.story', pin: true, scrub: 0.8, end: '+=250%' } })
  .to('.visual', { scale: 1.15 })
  .to('.step-1', { autoAlpha: 0 }, '<')
  .from('.step-2', { autoAlpha: 0, y: 40 });
```

## Flip layout transition
```ts
import { Flip } from 'gsap/Flip';
const state = Flip.getState('.card');
container.classList.toggle('grid--list');
Flip.from(state, { duration: 0.5, ease: 'power2.inOut', absolute: true });
```

## View Transitions (same-document)
```ts
function navigate(update: () => void) {
  if (!document.startViewTransition || matchMedia('(prefers-reduced-motion: reduce)').matches) return update();
  document.startViewTransition(update);
}
```
```css
::view-transition-old(root), ::view-transition-new(root) { animation-duration: 300ms; }
.product-image { view-transition-name: product-hero; }
```
In React 19.2/Next 16, wrap changing content in `<ViewTransition>` instead.

## CSS scroll-driven reveal (progressive enhancement)
```css
@supports (animation-timeline: view()) {
  @media (prefers-reduced-motion: no-preference) {
    .reveal { animation: reveal linear both; animation-timeline: view(); animation-range: entry 0% cover 30%; }
  }
}
@keyframes reveal { from { opacity: 0; transform: translateY(24px); } }
```

## Motion layout animation
```tsx
import { motion, AnimatePresence } from 'motion/react';
<AnimatePresence mode="popLayout">
  {items.map(i => (
    <motion.li key={i.id} layout initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0 }} transition={{ type: 'spring', stiffness: 400, damping: 32 }} />
  ))}
</AnimatePresence>
```

## Magnetic button (pointer devices only)
```ts
if (matchMedia('(hover: hover) and (pointer: fine)').matches) {
  const xTo = gsap.quickTo(btn, 'x', { duration: 0.4, ease: 'power3' });
  const yTo = gsap.quickTo(btn, 'y', { duration: 0.4, ease: 'power3' });
  btn.addEventListener('pointermove', e => {
    const r = btn.getBoundingClientRect();
    xTo((e.clientX - r.left - r.width / 2) * 0.3); yTo((e.clientY - r.top - r.height / 2) * 0.3);
  });
  btn.addEventListener('pointerleave', () => { xTo(0); yTo(0); });
}
```

## React Native: Reanimated drag with spring back
```tsx
const x = useSharedValue(0);
const pan = Gesture.Pan()
  .onChange(e => { x.value += e.changeX; })
  .onEnd(() => { x.value = withSpring(0, { damping: 18, stiffness: 220 }); });
const style = useAnimatedStyle(() => ({ transform: [{ translateX: x.value }] }));
// <GestureDetector gesture={pan}><Animated.View style={style} /></GestureDetector>
```

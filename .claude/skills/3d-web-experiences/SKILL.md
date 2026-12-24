---
name: 3d-web-experiences
description: Build 3D on the web — three.js and React Three Fiber scenes, product viewers and configurators, 3D hero sections, scroll-driven 3D storytelling, shaders (GLSL and TSL), WebGPU/WebGL rendering, glTF asset pipelines (Draco, Meshopt, KTX2), lighting, post-processing, interaction, and performance on mobile. Use this skill whenever the user wants 3D, WebGL, WebGPU, three.js, R3F, a 3D model on a site, an interactive 3D scene, shaders, or an immersive/award-style website, or when a 3D page is slow or broken.
---

# 3D Web Experiences

## First ask: does this need 3D?
3D earns its cost when the object *is* the story (a product, a place, data with depth) or the brand is experiential (studio, game, launch). For a service business, a great photo is better. If 3D is optional, make it a progressive enhancement.

## Stack defaults (verify current versions before pinning)
- **three.js** (recent releases ship `WebGPURenderer` with WebGL 2 fallback and **TSL**, the Three Shading Language) — or **React Three Fiber 9 + drei** in React/Next.js apps.
- Assets: **glTF/GLB** only for delivery; compress with **gltf-transform** (Meshopt or Draco geometry, **KTX2/Basis** textures, WebP fallback); decoders served locally.
- Motion: GSAP driving object/camera properties, ScrollTrigger for scroll-linked scenes (see `web-animation`).
- Physics if needed: Rapier (`@react-three/rapier`).

## Workflow
1. **Define the experience in one sentence** and the fallback ("hero shows rotating product; fallback is a still render").
2. **Budget first** (`references/performance.md`): draw calls, triangles, texture memory, target fps on a mid-range phone.
3. **Asset pipeline**: model → clean in Blender (apply transforms, merge meshes, bake lighting/AO where static) → export GLB → `gltf-transform optimize` → test file size (hero model ideally < 2–5 MB).
4. **Scene**: renderer + camera + lighting (image-based lighting from a small HDR/EXR env map beats many lights) + tone mapping (ACES/AgX/Neutral) + correct colour space (`SRGBColorSpace` for colour textures).
5. **Interaction**: OrbitControls with limits (no going under the floor), pointer raycasting, damping; keyboard-accessible alternative controls for essential functions.
6. **Load gracefully**: lazy-load the canvas after LCP, show a poster image, progress indicator for large assets, `Suspense` in R3F.
7. **Ship checks**: test on a real mid-range Android and iPhone; reduced-motion → static frame; WebGL unavailable → poster; dispose on unmount.

## Rules
- Render on demand (`frameloop="demand"` in R3F) for static viewers; continuous loop only for animated scenes.
- Pause rendering when the canvas is off-screen or the tab is hidden.
- Cap device pixel ratio (`dpr={[1, 2]}`) — 3× DPR quadruples fill cost for little gain.
- Instancing (`InstancedMesh`/`BatchedMesh`) for repeated objects; merge static geometry.
- Reuse materials and geometries; dispose geometries, materials, textures and render targets you create.
- Shadows: bake when static; otherwise one shadow-casting light, small shadow map, tight camera frustum.
- Post-processing is expensive on mobile — one or two passes max, disabled on low tier.
- Don't put 3D canvas behind text in a way that hurts readability or contrast.
- Never block scrolling or navigation with a canvas capturing all pointer/wheel events.

## R3F skeleton
```tsx
'use client';
import { Canvas } from '@react-three/fiber';
import { Environment, OrbitControls, useGLTF } from '@react-three/drei';
import { Suspense } from 'react';

function Product() {
  const { scene } = useGLTF('/models/product.glb'); // gltf-transform optimized
  return <primitive object={scene} />;
}
export default function Viewer() {
  return (
    <Canvas dpr={[1, 2]} frameloop="demand" camera={{ position: [0, 1, 3], fov: 40 }}>
      <Suspense fallback={null}>
        <Product />
        <Environment files="/hdr/studio_small.hdr" />
      </Suspense>
      <OrbitControls enablePan={false} minDistance={2} maxDistance={5} maxPolarAngle={Math.PI / 2} enableDamping />
    </Canvas>
  );
}
// Next.js: import with dynamic(() => import('./Viewer'), { ssr: false }) and show a poster meanwhile.
```

## References
- `references/performance.md` — budgets, profiling, device tiers, asset compression commands.

For deep, maintained three.js references (13 topic skills targeting current three.js), install `cloudai-x/threejs-skills`.

# 3D Performance

## Budgets (mid-range phone, 60 fps target; halve for low tier)
| Metric | Budget |
|---|---|
| Draw calls | < 100 (aim 30–50) |
| Triangles on screen | < 300k–500k |
| Texture memory | < 100–150 MB GPU; hero textures 2K max on mobile |
| Hero GLB download | < 2–5 MB compressed |
| JS for 3D route | three.js core + loaders lazy-loaded after first paint |

## Device tiers
- Detect roughly: `navigator.hardwareConcurrency`, `deviceMemory`, GPU via `detect-gpu`, and measured frame time (drei `PerformanceMonitor`).
- High: full effects, shadows, 2× DPR. Mid: no post-processing, baked shadows, 1.5× DPR. Low / reduced motion / no WebGL: static image or video.

## Profiling
- `renderer.info` (calls, triangles, textures, geometries) — watch for growth = leaks.
- r3f-perf / stats-gl overlay in development.
- Chrome Performance panel with CPU throttling; Spector.js to inspect GL calls.
- Shader compile stalls: warm up with `renderer.compileAsync(scene, camera)` before revealing.

## Asset compression (gltf-transform CLI)
```bash
npx @gltf-transform/cli optimize in.glb out.glb --compress meshopt --texture-compress ktx2
npx @gltf-transform/cli inspect out.glb   # check sizes, texture dims, draw counts
```
- Resize textures to the size they're actually seen at; power-of-two dimensions.
- Separate textures by role: base colour (sRGB), normal/roughness/metalness/AO (linear) — pack ORM into one texture.
- Serve Draco/Meshopt/KTX2 decoders from your own origin; set long cache headers on models.

## Common mistakes
- Creating materials/geometries inside render loops or React renders → memory growth.
- Not disposing on route change → GPU memory leak, crashes on iOS Safari.
- Huge uncompressed PNG textures from the model export.
- Dozens of real-time lights instead of an environment map.
- `antialias: true` + high DPR + post-processing on mobile.
- Wrong colour space → washed-out or too-dark textures.

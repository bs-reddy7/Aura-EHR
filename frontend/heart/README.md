# AURA glass heart — build sources

Public-site only. The running application needs **no Node.js**: the outputs below are committed.
Node is needed only to rebuild the JavaScript bundle; Python + numpy are needed only to rebuild the model.

| Output (committed) | Built from | Tool |
|---|---|---|
| `app/static/js/heart-stage.js` (≈ 560 KB, minified ES module) | `heart-stage.js` + three.js 0.187.0 (MIT) | esbuild 0.28.2 (`npm run build`) |
| `app/static/vendor/bodyparts3d-4.0/aura-heart.glb` (≈ 515 KB) | BodyParts3D 4.0 OBJ meshes (CC BY 4.0) | `build_heart.py` (numpy, scipy, scikit-image, fast-simplification) |
| `app/static/img/heart/heart-{light,dark}[-story]-{700,1400}.webp` | the GLB (and, for `-story`, three butterflies placed with the stage's `compose` state) rendered by `heart-stage.js` at the hero pose | headless Chromium screenshot with transparent background, converted with Pillow |

## Rebuild the bundle

```powershell
cd frontend/heart
npm ci --ignore-scripts          # exact versions from package-lock.json (integrity-checked)
npm run build                    # writes ../../app/static/js/heart-stage.js
```

The bundle keeps three.js's licence header (`--legal-comments=eof`). It contains no `eval`,
`new Function`, `innerHTML` or network code other than one same-origin `fetch` of the model.

## Rebuild the model

1. Download `partof_BP3D_4.0_obj_99.zip`, `partof_element_parts.txt` and
   `isa_element_parts.txt` from <https://dbarchive.biosciencedbc.jp/data/bodyparts3d/LATEST/>
   into an empty folder, and create `heart_names.json` (element id → name, from the IS-A list).
2. In a separate virtual environment: `pip install numpy scipy scikit-image fast-simplification`
   (build-time only; none of these is an AURA runtime dependency).
3. `AURA_HEART_MARGIN=14 AURA_HEART_COLUMN=36 AURA_HEART_ARCH=60 python build_heart.py <folder> aura-heart.glb 24000`
4. Copy the GLB to `app/static/vendor/bodyparts3d-4.0/`, update `app/static/vendor/MANIFEST.json`
   and re-render the eight still images (plain and `-story`, light and dark, 700 and 1400 px).

The build is deterministic (seeded sampling): the same inputs produce the same geometry.

### Why the body is re-surfaced (revision 3, 6 Dec 2026)

The chamber and vessel elements of BodyParts3D overlap, share coincident walls and contain
the valves. Merged and drawn as transparent glass they showed every internal layer, sorted
unpredictably and z-fought (the "shattered glass" look); the coronary tree had been decimated
into shards and box-clipped vessels left detached tubes. The body is now one closed surface
(union voxelised at 0.7 mm, filled per slice and in 3-D, Gaussian-smoothed, marching cubes,
Taubin-smoothed, simplified to ≈ 24 k triangles): 0 open edges, 1 component. Each great vessel
is limited to a reach from the chamber walls (aorta and arch 70 mm, pulmonary trunk 34 mm,
superior vena cava 30 mm; the pulmonary arteries and veins and the inferior vena cava are
omitted). Coronary tubes are moved, as whole sections, onto the new surface and segments more
than 3.5 mm inside or 7 mm outside it are dropped. The renderer draws the body with a depth
pre-pass and shades only its outer skin.

Attribution (required): "BodyParts3D, © The Database Center for Life Science licensed under
CC Attribution 4.0 International". It is shown in the site footer and recorded in
`app/static/vendor/bodyparts3d-4.0/LICENSE.txt` and in the GLB's `asset.copyright`.

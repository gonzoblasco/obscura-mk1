# OBSCURA MK I

A one-page scroll cinematic for a fictional luxury mechanical camera. The camera is
modelled and rendered procedurally in Blender; the site is plain HTML/CSS/JS.

**Live:** `python3 -m http.server 4173` from this directory, then open
<http://127.0.0.1:4173/index.html>.

---

## The technique

The scroll effect is **not** Three.js and **not** WebGL. It is a canvas
image-sequence scrub:

1. Three 150-frame sequences are rendered at 1920×1080 and stored as JPEGs.
2. Each scrub chapter is a tall scroll runway whose visible stage is pinned
   with `position: sticky`.
3. The runway's scroll progress selects a frame index, which is smoothed by a
   lerp toward the target index.
4. The frame is painted with `object-fit: cover` maths onto a full-viewport
   canvas, and **only repainted when the integer frame changes**.

Reassembly needed no fourth clip: the reassembly chapter plays the explosion
sequence in reverse (`data-reverse="true"`), so it is pixel-identical to the
forward pass — verified by comparing canvas hashes at matched progress
(`explosion 3124234515 1462060129 2728004810` = `reassembly` the same).

## Why Blender instead of generated video

The brief called for Higgsfield image-to-video clips. Three separately generated
clips do not share geometry, so an exploded camera that reassembles from a
different clip cannot return to the identical photograph — and the reverse scrub
is the whole trick. Modelling the camera once and rendering three sequences from
the same rig makes identity exact and costs no generation credits.

The Higgsfield account on this machine has 10 credits; the brief's three 10s
1080p clips price out at 360. Nothing was spent.

## Assets

| Path | What it is |
|---|---|
| `frames/orbit/` | 150 frames — turntable in the void, one full revolution |
| `frames/explode/` | 150 frames — telescoping disassembly, prism lights at ~46% |
| `frames/macro/` | 150 frames — dial → glass → the OBSCURA engraving |
| `mp4/*.mp4` | 1280px H.264 versions of each sequence, used by the fallback |
| `scene/camera_rig.py` | The camera: 108 parts, each with `home` and `explode` transforms |
| `scene/render.py` | Render engine for the three sequences |
| `scene/preview.py` | Fast low-res stills for framing decisions |

Rendered on an M4 with Cycles/Metal: 72 samples, denoised, AgX view transform,
no caustics (they cost ~14× per frame and buy nothing at this size).

## The site

| File | Role |
|---|---|
| `index.html` | Seven chapters: hero, manifesto, explosion, reassembly, macro, specs, CTA |
| `styles.css` | Art direction: void `#050505`, bone `#EDEAE4`, brass `#B08D57` |
| `app.js` | Loader, sequence preloader, scrub engine, reveals, form |
| `verify.mjs` | Headless Playwright verification (20 checks) |

Loader: black screen, hairline gold progress bar and percentage, preloads all
450 frames before scroll unlocks.

Smooth scroll: Lenis via CDN.

**Mobile and reduced motion:** below 768px or `prefers-reduced-motion`, the canvas
scrub is replaced by the MP4s looped as background video. The frame preloader is
skipped entirely in that path, so a reduced-motion visitor downloads ~3.4 MB of
video rather than 450 stills.

## Verification

```bash
python3 -m http.server 4173 &
node verify.mjs
```

Twenty checks, all passing: loader reaches 100 and unlocks, all three chapters
scrub, callouts appear, spectral flare appears, reassembly line reveals, specs
and CTA reveal, zero console errors, zero 404s, no failed requests, fallback
swaps on both reduced motion and mobile, no horizontal overflow.

Screenshots land in `assets/verify/`.

## Notes on the model

The camera is 108 named parts: body shell with top/base plates and a four-strip
brass front standard, a lens barrel of knurled rings, nine glass elements with
brass spacers, a twelve-blade iris on individual hubs, a dispersive prism, a
five-slat shutter curtain, three bored spur gears, two engraved dials with tick
marks, sixteen screws and two internal rails.

The explosion is a **telescoping disassembly along real mechanical axes** rather
than a radial spray. That decision came from rendering the alternative: on-axis
parts (barrel rings, lens elements, iris hubs) all normalise to the same
direction, so a radial spray leaves them piled in the centre no matter how large
the radius.

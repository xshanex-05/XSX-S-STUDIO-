# XSX Studio

Original code-animation studio by **xshanex**. Experiment. Study. Execute.

This public repo is the project's shared memory: source code, development
logs, and review reports live here so reviewers (GPTWeb) can read the current
state directly instead of receiving handoff packages. Rendered videos and
large output folders are **not** in git — see "What is not here" below.

## Direction (owner, Dec 2026)

- Short, punchy videos, many of them. No long episodes needed.
- Big leaps, not tiny incremental tweaks. Best effort, heavy studio work.
- Reusable technique systems that carry across future stories.
- Handmade / miniature stop-motion look (Wildwood / Laika as style
  reference, not copied) is the current visual target.
- Judge quality at phone size (390px), not by test counts or metrics.
- Demo-only until owner approval. Nothing here is published or deployed.

## Where things stand (30 Dec 2026)

Two production routes, both in this repo:

1. **Code engine** (pure Python + Pillow/numpy, no AI images)
   - v6–v13: detective character, face/hands rigs, mesh renderer,
     props/sound demos, reflection, synthesized sound design.
   - v14–v16: visual quality upgrade — silhouette, lighting, materials,
     natural motion (envelope pocket insertion, planted-foot walk,
     acting). GPTWeb verdict on v14: partial acceptance.
   - Multi-story production layer (`production/`): reusable cast/sets/
     props/timeline/score. Story B "The Last Tick" (clockmaker) and
     Story C "Wind Above the City" (rooftop kite), 36s each.
2. **Blender pipeline** (`blender/`, Blender 5.2 LTS, Cycles CPU)
   - Noir street proof shot: environment/lighting clearly above the
     code engine; character still the bottleneck.
   - Shorts batches 1–7 (`shorts/`): 6s vertical variants from hero
     shots, template-driven (one config dict per variant).
   - **Leap 1 "The Seed Keeper"** and **Leap 2 "The First Light"**:
     handmade clay/felt puppet worlds, stop-motion on twos,
     replacement faces, spring cloth chains, light cascades.
     Reusable system: `blender/handmade_system.py`.
   - **Leap 3 "The Day Keeper"**: heavy lighting + visual background
     system (`blender/lighting_presets.py` 9 mood presets,
     `blender/lighting_system.py` sky/rig/atmosphere/layered
     backdrop/particles, `blender/grade_post.py` post grade) proven
     by one cliff-top set transforming dawn → golden → dusk → night
     from a preset timeline alone. Report:
     `docs/reports/LEAP3-day-keeper-report.md`.

Full history: `DEVELOPMENT_LOG.md`, then `docs/STATUS-2026-12-30.md`
for everything after 28 Dec. Reports: `docs/reports/`.

> Hero poster image is a binary asset kept local; see `docs/BINARY-INVENTORY-LOCAL.md`.

## Layout

| Path | What |
| --- | --- |
| `main.py`, `core/`, `character/`, `rendering/`, `scene/`, `animation/`, `audio/`, `physics/`, `rig/`, `presets/`, `story/` | Code engine |
| `production/` | Multi-story production layer (cast, sets, kit, score, stories, render) |
| `blender/` | Blender character versions, hero batches, Leap 1/2/3, `handmade_system.py`, `lighting_system.py` + `lighting_presets.py`, `grade_post.py` |
| `shorts/` | Short-batch templates (`make_batch*.py`) and batch reports |
| `tests/` | Unit tests (face, hands, sound, reflection, motion, production) |
| `legacy/` | Pre-package detective rigs (v1–v5), reference only |
| `docs/reports/` | Version reports v14–v16, multi-story, Blender, Leap 1/2 |
| `docs/images/` | Proof posters kept local (binary, see inventory) |
| `docs/output-records/`, `docs/shorts-records/` | Metrics, verification and report records from output folders |
| `docs/handoffs/` | GPTWeb review briefs and handoffs |
| `part1/` | Part 1 web animation code and profile asset scripts |
| `DEVELOPMENT_LOG.md` | Main development log (through 28 Dec 2026) |
| `CHANGELOG.md`, `GPTWEB_HANDOFF.md`, `H*_*.md` | Earlier handoffs and evidence notes |

## Run / test

Code engine needs Python 3 + Pillow + numpy. Blender scripts need
Blender 5.2 LTS (run with `blender -b -P <script>`); Cycles CPU renders
are slow (~7–10 s/frame at small size on a 4-core VM, no GPU).

```sh
python3 -m compileall .
python3 -m unittest tests.test_production_engine   # 35 tests
python3 main.py                                     # code-engine renders
```

Outputs are written to `output/` (gitignored).

## Honest weaknesses (current)

- Faces/hands still stylised; exact Laika/Wildwood level needs puppet
  fabrication and asset labour, not claimed here.
- Walk/run foot planting approximate; FK arms can read stiff.
- Replacement faces have no phoneme in-betweens; dialogue lip-sync unsolved.
- Cloth is segmented felt chains, not cloth simulation.
- Sound is synthesized and not ear-verified.
- Videos render small and upscale; soft at full size, phone-intended.

## What is not here

Rendered MP4s, frame folders, `.blend` files, evidence ZIPs, and source
checkpoint tarballs stay in local storage (several GB). This repo holds
the code and written record needed to rebuild and review them.
No secrets, credentials, or account data are in this repo.

## Review loop

Owner: xshanex (final approval). Implementation: MuseCold.
Independent review: GPTWeb reads this repo directly.
Next big steps: third handmade world + second puppet family member,
phoneme set for talking shorts, many-shorts batch from Leap 1+2 worlds.

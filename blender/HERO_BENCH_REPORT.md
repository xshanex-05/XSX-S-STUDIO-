# Hero-shot render bench — 29 Dec 2026

Scene: output/xsx-noir-blender-proof.blend, frame 72, Blender 5.2.6, CPU only.
Script: bench_hero.py (new; build_noir_shot.py untouched). Stills/anim frames:
output/hero-bench-*.png, contact sheets hero-bench-contact-390.png /
hero-bench-contact2-390.png (each panel 390px wide).

CAVEAT: parallel batch2 agents were rendering during the bench (load 0.4-12.6).
Wall times below are contended; ratios and anim5 per-frame are the signal.
Uncontended reference from output/render-anim.log: shipped Cycles 450x800
8spp = 22.68 s/frame mean over 60 frames.

## Timings (wall, contended)

| config | res | time |
|---|---|---|
| Workbench STUDIO/MATERIAL | 450x800 | 3.62 s still |
| Eevee flat brick/ground taa16 shadow | 225x400 | 41.1 / 38.0 s pass1/2 |
| Eevee flat taa16 NO shadow | 450x800 | 134.9 / 20.5 s pass1/2 (compile+contention) |
| Eevee flat taa4 NO shadow | 450x800 | 19.7 / 13.5 s pass1/2; anim5 9.72 s/f |
| Eevee flat taa1 NO shadow | 450x800 | 18.5 s still (aliasing visible) |
| Eevee as-is materials taa16 shadow | 450x800 | 30.1 s still — finishes under xvfb |
| Eevee as-is taa4 shadow | 450x800 | anim5 12.67 s/f |
| Cycles base 8spp thr.06 DOF (shipped) | 450x800 | 57.0 s still (22.68 s/f uncontended log) |
| Cycles simp 4spp (bounces2/1/2, transp1, DOF off, 386 small geo hidden, rain on) | 450x800 | 53.2 s still; anim5 17.19 s/f |
| Cycles simp 4spp | 360x640 | 33.0 s still; anim5 24.60 s/f (load 11) |
| Cycles simp 4spp rain OFF + point/area shadows OFF | 450x800 | 15.1 s still |
| Cycles simp 2spp OIDN rain on | 450x800 | anim5 9.78 s/f; DOF-on still 11.3 s |
| Cycles simp 2spp OIDN | 360x640 | 7.2 s still |
| Cycles cap16 thr0.20 min2 simp | 450x800 | anim5 38.31 s/f — WORSE, do not use |

Key findings:
- Eevee headless works with `LIBGL_ALWAYS_SOFTWARE=1 xvfb-run -a blender -b ...`
  (llvmpipe/swrast). Prior 2.5 min kill was compile/context, not a hard block.
  Enum in 5.2 is BLENDER_EEVEE (not BLENDER_EEVEE_NEXT).
- Eevee cost drivers: taa samples, shadow maps (9 lights), procedural
  brick/noise shaders. Flat brick/ground + taa4 + shadows off = fastest Eevee.
- Cycles cost driver is the sample CAP: dark scene never reaches adaptive
  threshold, so raising threshold with cap16 backfires. 2spp+OIDN is the win.
- Persistent data: little gain (particles/camera move each frame; sampling
  dominates). Still enable it, one process per shot.
- Hiding 386 mullion/frame/rail/grate objects: invisible at 390px, keep hidden.
- Rain on vs off + light shadows: rain-off variant was fast, but rain is the
  look; keep rain for hero, drop only if schedule forces it.

## Quality at 390px

- Cycles 2spp vs 4spp vs base 8spp: near-identical still (OIDN). Wet-ground
  neon reflection, puddle texture, red scarf reflection all present.
  Frame-to-frame mean|diff| 3.1 (2spp) vs 2.8 (4spp): slight denoise shimmer
  risk, masked by bloom+grain postprocess.
- Eevee (flat or as-is): JAZZ/windows/character read well, but ground becomes
  a smooth gradient hotspot — no puddle texture, no coloured reflection.
  Acceptable for inserts/previs, not the hero money shot.
- Workbench: grey clay (viewport diffuse colour, no emission/reflection).
  Reject for hero regardless of speed.

## Recommendation: 3 hero shots, 2-3 s each (60-90 f @30fps, ~225 f total)

Primary (hero quality): Cycles simp 2spp, 450x800, OIDN, DOF ON (f/2.4),
bounces max2/diffuse1/glossy2/transparent1, fast GI, clamp indirect 1.5,
blur glossy 2, caustics off, light tree on, rain ON, small geo hidden,
persistent data, one Blender process per shot, PNG sequence, then upscale
720x1280 + existing bloom/grain postprocess.
- Measured contended: 9.78 s/f -> ~37 min for 225 f. Uncontended estimate
  6-8 s/f -> ~23-30 min. (Estimate, not measured; load varied.)
- Safer quality if time allows: 4spp same settings, 17.19 s/f contended
  -> ~64 min for 225 f. Use for the single best shot, 2spp for the others.
- 360x640 2spp (7.2 s still contended) only if deadline forces; softer at
  720p upscale, still readable at 390px.

Fast fallback / previs: Eevee flat taa4 shadows off 450x800, 9.72 s/f
contended anim, compile once per process. Do not use taa16 or Workbench.

No existing files edited; no deploy/publish/commit.

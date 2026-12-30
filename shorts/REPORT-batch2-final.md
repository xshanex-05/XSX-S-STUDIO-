# XSX Shorts Batch 2 — final (hero swap)
Weakest first: character asset -> hero shots -> many variants.
- blender/character_v2.py: reusable jointed detective (229 objects, face/hair/hands/coat detail), test still blender/output/character-v2-test.png
- blender/bench_hero.py + HERO_BENCH_REPORT.md: Cycles simp 2spp OIDN fastest acceptable; Eevee loses wet reflection
- blender/hero_shots.py: 3 hero shots 48f/1.6s 450x800 Cycles 2spp, encoded 720x1280: hero-walk (leg swing, envelope steady), hero-envelope (read -> head lift), hero-turn (silhouette turn, neon flicker). Strip blender/output/hero/hero-strip.png
- shorts/make_batch2.py: 10 variants 6s 1080x1920 30fps, punch/zoom/ramps, procedural sound, safe-area hooks, measured loudnorm -14.0..-14.14 LUFS TP -2.2..-7.6 PASS (verification.json)
- Variants 01-06 now use real hero shots (placeholder=False); 07-10 still placeholder Story B/C segments
- QC phone390 + safearea sheets inspected; noir grade brightened after first QC too dark
Honest weaknesses: character still stylised/toy, small head, scarf slab, envelope shot head bowed under hat first half, turn ends profile not over-shoulder face, windows blank cards, hero loop visible in 6s variants (1.6s source), sound synthesized not ear-verified, tick/kite/rooftop heroes not yet rendered, render ~10s/frame CPU no GPU.
No deploy/publish/commit/Part 1 integration. Owner/GPTWeb verdict decides.

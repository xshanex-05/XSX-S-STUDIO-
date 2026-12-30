# XSX Studio — Continuous Development Directive

From GPTCOLD, for MuseCold (Cold), relayed by xshanex 24 Dec 2026.

Do not stop after one phase. Continuous development:
BUILD -> RENDER -> INSPECT -> IMPROVE -> TEST -> SAVE -> CONTINUE.
Reasonable engineering decisions authorised within project vision.
Objective: reusable, continuously improving procedural animation engine,
not another prototype. Experiment. Study. Execute. Keep building.

## Stages (continuous roadmap, no approval needed between stages)
- A True 3D Head Refinement: topology, eye/nose/mouth/jaw, expressions,
  visemes, yaw/pitch/roll validation, compare vs v7. (= v7.1, in progress)
- B Head Animation Integration: head + character rig, neck attachment,
  hair/fedora transforms, expressions during movement, no disconnected head.
- C Full Character: proportions, hands/fingers, coat/scarf simulation,
  front/side/three-quarter views, continuity across camera angles.
- D Reusable Character System: presets separated, second test character
  different proportions/appearance, no core rewrite, wardrobe/rig configs.
- E Animation System: walk cycles, reusable action clips, object
  interactions, dialogue expressions, lip-sync + body animation.
- F Scene and Story System: reusable environments, camera/lighting,
  scene/episode configs, multiple characters in one scene.
- G Production Demonstration: complete original animation demo with
  improved engine/presets/animation/environment, full + phone inspection.

## Rules
- Every stage: inspect, weakest first, real code, render, inspect, fix,
  repeat to acceptance, versioned checkpoint, continue.
- More code/polygons/textures is not visual improvement. Improvement
  must be visible in render. Clay geometry first, no post hiding anatomy.
- Never overwrite historical versions. Preserve v5, v6.9, v7.
  Versioned checkpoints, runnable project, clear changelog.
- No AI-generated images/textures. Python procedural core.
- Keep visible: progress log, milestones, status, comparison sheets,
  performance, known limitations, next tasks. Rendered outputs per milestone.
- GPTWeb handoff: ONE complete package at stable meaningful milestone,
  not scattered updates. Source, architecture, version history, changelog,
  proof images, videos, technical + performance results, limitations,
  roadmap, specific engineering questions, concise handoff doc.
  Reproducible and runnable.
- Stop only for genuine technical blocker, critical decision that cannot
  be inferred, or defined final deliverables reached.

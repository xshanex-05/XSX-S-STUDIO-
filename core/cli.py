"""Engine CLI dispatch (Phase 7+ commands).

main.py is the legacy v6 render script (1,199 lines of phase
renders); it must not grow into a larger monolith.  New commands
dispatch here, each importing only the engine module it needs.
Legacy v6 commands still route through main.py unchanged.

Commands:
  v7         Phase 7 full GPTWeb proof package: sheet + hero +
             wireframe/axes/expressions/visemes/clay/vs-v6.9
             sheets + turntable + speaking videos
  head3d     Phase 7 sheet + hero only
  v7proof    proof sheets + turntable + speaking (no sheet/hero)
  speaking   speaking animation only
  turntable  turntable animation only
  v72        Cycle 2: body anatomy sheet, hand sheet, stroke-
             field sheet+hero, street scene sheet, walk video
"""
from __future__ import annotations

import os

PHASE7_COMMANDS = ("v7", "head3d", "v7proof", "speaking", "turntable",
                   "v71", "stages", "demo", "v72")


def run_phase7(arg, final_dir):
    """Handle a Phase 7 command; return True if handled."""
    if arg not in PHASE7_COMMANDS:
        return False
    os.makedirs(final_dir, exist_ok=True)
    if arg in ("v7", "head3d"):
        from animation.head3d_motion import render_hero, render_sheet
        print("wrote", render_sheet(os.path.join(
            final_dir, "head3d-sheet-v7.png")), flush=True)
        print("wrote", render_hero(os.path.join(
            final_dir, "detective-head3d-hero-v7.png")), flush=True)
        if arg == "head3d":
            return True
    if arg in ("v7", "v7proof"):
        from animation.head3d_proof import render_all_proof
        render_all_proof(final_dir, videos=True)
        return True
    if arg == "speaking":
        from animation.head3d_proof import render_speaking_v7
        print("wrote", render_speaking_v7(os.path.join(
            final_dir, "head3d-speaking-v7.mp4")))
        return True
    if arg in ("v71", "stages"):
        from animation.stage_proof import render_all_stages
        render_all_stages(final_dir, videos=True)
        return True
    if arg == "demo":
        from animation.stage_proof import render_demo, render_demo_poster
        print("wrote", render_demo_poster(os.path.join(
            final_dir, "demo-poster-stage-g.png")), flush=True)
        print("wrote", render_demo(os.path.join(
            final_dir, "xsx-studio-demo-stage-g.mp4")), flush=True)
        return True
    if arg == "v72":
        from animation.cycle2_proof import render_all_cycle2
        render_all_cycle2(final_dir, videos=True)
        return True
    if arg == "turntable":
        from animation.head3d_proof import render_turntable_v7
        print("wrote", render_turntable_v7(os.path.join(
            final_dir, "head3d-turntable-v7.mp4")))
        return True
    return False

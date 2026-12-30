"""v13/v14/v15 hands/body comparison, same camera/pose/
lighting/scale: mesh geometry+albedo come from each
version's checkpoint source, all three render through the
CURRENT renderer, so only the character differs.

Outputs (output/final/):
  hands-v13-v14-v15-compare.png  body / fist / envelope rows
  hands-v13-v14-v15-phone.png    same at 390px columns
  hands-v15-cinematic.png        separate cinematic frame
                                 (street scene, envelope beat)
  hands-v15-cinematic-phone.png  cinematic at 390px wide

  python3 -m animation.hands_v15_compare
"""
from __future__ import annotations

import os
import subprocess
import sys
import tarfile
import tempfile

import numpy as np
from PIL import Image

from animation.hands_v11_proof import BG, _rot
from animation.hands_v14_proof import _sheet
from presets.detective import PRESETS
from rendering.mesh_renderer import (Mesh, painterly_finish,
                                     render_meshes)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")

DUMP = """
import json, sys
import numpy as np
sys.path.insert(0, sys.argv[1])
from character.body3d import (BodyPose, _envelope_grip_meshes,
                              _hand, assemble_character)
from character.head3d import compose
from presets.detective import PRESETS
p, wd = PRESETS["detective"]
skin = np.array([196, 152, 118.0])
sets = {
    "body": assemble_character(
        p, wd, compose("neutral"),
        BodyPose(hold_envelope=0.85, hand_detail=1.0)),
    "fist": _hand(np.zeros(3), np.array([0, 0, 1.0]), 1,
                  skin, grip=1.0),
    "envelope": _envelope_grip_meshes(np.zeros(3), skin,
                                      tightness=0.85),
}
out = {}
for label, meshes in sets.items():
    out[label] = [{
        "verts": m.verts.tolist(), "faces": m.faces.tolist(),
        "colors": m.colors.tolist(),
        "specular": float(m.specular),
        "shininess": float(m.shininess),
        "double_sided": bool(m.double_sided),
        "name": m.name,
    } for m in meshes]
json.dump(out, open(sys.argv[2], "w"))
"""


def _meshes_for(version, tmp):
    """Geometry+albedo from a checkpoint (v13/v14) or the
    live tree (v15), as current-renderer Mesh objects."""
    if version == "v15":
        src = ROOT
    else:
        src = os.path.join(tmp, version)
        os.makedirs(src)
        tar = os.path.join(
            ROOT, "checkpoints",
            f"xsx-studio-{version}-source.tar.gz")
        with tarfile.open(tar) as tf:
            tf.extractall(src)
        # v14 checkpoint omits core/ (colour constants only);
        # overlay the live copy so its modules import
        if not os.path.isdir(os.path.join(src, "core")):
            import shutil
            shutil.copytree(os.path.join(ROOT, "core"),
                            os.path.join(src, "core"))
    dump_py = os.path.join(tmp, "dump.py")
    with open(dump_py, "w") as fh:
        fh.write(DUMP)
    out_json = os.path.join(tmp, f"{version}.json")
    run = subprocess.run([sys.executable, dump_py, src, out_json],
                         cwd=src, capture_output=True, text=True)
    if run.returncode:
        raise RuntimeError(f"{version} dump failed:\n"
                           f"{run.stderr[-2000:]}")
    import json
    raw = json.load(open(out_json))
    return {label: [Mesh(np.array(m["verts"]),
                         np.array(m["faces"]),
                         np.array(m["colors"]),
                         m["specular"], m["shininess"],
                         m["double_sided"], m["name"])
                    for m in meshes]
            for label, meshes in raw.items()}


def _cell(meshes, kind, cw, ch):
    if kind == "body":
        img = render_meshes(
            meshes, (cw, ch), focal=ch * 1.55, center=(0, 3.0),
            cam_dist=11,
            background=Image.new("RGB", (cw, ch), BG),
            mode="painterly")
    elif kind == "fist":
        rot = _rot(meshes, yaw=180)
        rot = _rot(rot, pitch=78, roll=-4)
        img = render_meshes(
            rot, (cw, ch), focal=ch * 4.4, center=(0, 0.14),
            cam_dist=3.2,
            background=Image.new("RGB", (cw, ch), BG),
            mode="painterly")
    else:  # envelope
        img = render_meshes(
            meshes, (cw, ch), focal=ch * 3.2, center=(0, 0),
            cam_dist=3.2,
            background=Image.new("RGB", (cw, ch), BG),
            mode="painterly")
    return painterly_finish(img, grain=3.5, vignette=0.25)


def main():
    os.makedirs(FINAL, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        versions = {v: _meshes_for(v, tmp)
                    for v in ("v13", "v14", "v15")}
    for fname, cw, ch in (
            ("hands-v13-v14-v15-compare.png", 560, 640),
            ("hands-v13-v14-v15-phone.png", 390, 446)):
        cells = []
        for kind, label in (("body", "BODY envelope"),
                            ("fist", "FIST dorsal"),
                            ("envelope", "ENVELOPE grip")):
            for v in ("v13", "v14", "v15"):
                cells.append((
                    f"{v} {label}",
                    _cell(versions[v][kind], kind, cw, ch)))
        _sheet(os.path.join(FINAL, fname),
               "XSX STUDIO HANDS/BODY v13 v14 v15",
               "same camera, pose, lighting (current renderer), "
               "scale; geometry+albedo per version",
               cells, cols=3, cw=cw, ch=ch)

    # cinematic frame kept separate from the comparison
    from animation.props_sound_demo_v14 import render_frame
    p, wd = PRESETS["detective"]
    frame = render_frame(6.3, p, wd)
    frame.save(os.path.join(FINAL, "hands-v15-cinematic.png"))
    print("wrote hands-v15-cinematic.png", frame.size)
    frame.resize((390, 693)).save(
        os.path.join(FINAL, "hands-v15-cinematic-phone.png"))
    print("wrote hands-v15-cinematic-phone.png (390, 693)")


if __name__ == "__main__":
    main()

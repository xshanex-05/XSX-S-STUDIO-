"""Build the multi-story evidence package from rendered frames:
contact/storyboard sheets, phone-size sheets, animation strips,
character + environment sheets, source checkpoint, evidence zip.
Run after production.render finishes both stories.
"""
from __future__ import annotations

import os
import tarfile
import zipfile

from production import evidence, sets
from production.cast import CAST
from production.render import FINAL, FPS, ROOT
from production.stories import STORIES

CHECKPOINT = os.path.join(ROOT, "checkpoints",
                          "xsx-studio-multistory-source.tar.gz")
EVIDENCE_ZIP = os.path.join(FINAL, "xsx-multistory-evidence.zip")


def frame_path(story, t):
    return os.path.join(ROOT, "output", "preview",
                        f"{story}-frames",
                        f"frame_{int(t * FPS):04d}.jpg")


def build_sheets():
    made = []
    for name, cfg in STORIES.items():
        short = "story-b" if "last-tick" in name else "story-c"
        paths = [frame_path(name, t) for t in cfg.contact_times]
        labels = [f"{cfg.title} {t:.1f}s"
                  for t in cfg.contact_times]
        made.append(evidence.save_contact_sheet(
            paths, os.path.join(FINAL, f"{short}-storyboard.png"),
            cols=4, thumb_w=390, labels=labels))
        made.append(evidence.save_phone_sheet(
            paths, os.path.join(FINAL, f"{short}-phone390.png"),
            labels=labels, cols=4))
        for strip_name, times in cfg.strip_times.items():
            made.append(evidence.save_frame_strip(
                [frame_path(name, t) for t in times],
                os.path.join(FINAL,
                             f"{short}-strip-{strip_name}.png"),
                label=f"{cfg.title}: {strip_name} "
                      + " ".join(f"{t:.1f}s" for t in times)))
    made.append(evidence.save_character_sheet(
        list(CAST.values()),
        os.path.join(FINAL, "production-character-sheet.png")))
    made.append(evidence.save_environment_sheet(
        [lambda: sets.workshop_meshes(14.0),
         lambda: sets.rooftop_meshes(24.0)],
        os.path.join(FINAL, "production-environment-sheet.png"),
        labels=["Workshop (Story B)", "Rooftop (Story C)"]))
    return made


def build_checkpoint():
    """Source-only checkpoint: engine + production + tests,
    no output, no previous checkpoints, no pycache."""
    include_dirs = ["production", "character", "rendering",
                    "animation", "audio", "scene", "presets",
                    "core", "tests", "physics", "rig", "story"]
    with tarfile.open(CHECKPOINT, "w:gz") as tar:
        for d in include_dirs:
            tar.add(os.path.join(ROOT, d), arcname=d,
                    filter=lambda info: None
                    if "__pycache__" in info.name else info)
        for f in ("main.py", "README.md", "DEVELOPMENT_LOG.md"):
            path = os.path.join(ROOT, f)
            if os.path.exists(path):
                tar.add(path, arcname=f)
    return CHECKPOINT


def build_zip(extra_files):
    with zipfile.ZipFile(EVIDENCE_ZIP, "w",
                         zipfile.ZIP_DEFLATED) as z:
        for path in extra_files:
            if os.path.exists(path):
                z.write(path, arcname=os.path.basename(path))
    return EVIDENCE_ZIP


if __name__ == "__main__":
    sheets = build_sheets()
    checkpoint = build_checkpoint()
    print("sheets:", sheets)
    print("checkpoint:", checkpoint,
          os.path.getsize(checkpoint))

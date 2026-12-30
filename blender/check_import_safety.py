"""Blender integration check: import safety in a real Blender.

Run: blender -b --python blender/check_import_safety.py

Imports every library module and asserts the default scene objects
and material count are untouched (before Phase B, importing
leap_seedkeeper deleted all objects and created ~45 materials).
Also asserts script-only shot scripts refuse import. Prints
IMPORT_SAFETY_PASS / IMPORT_SAFETY_FAIL; exits nonzero on failure.
Does not save or render anything.
"""
import importlib
import os
import sys

import bpy

if __name__ != "__main__":
    raise ImportError(
        "check_import_safety.py is script-only. Run: "
        "blender -b --python blender/check_import_safety.py")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

LIBRARY = ["leap_seedkeeper", "handmade_system", "leap2_firstlight",
           "leap3_daycycle", "lighting_system", "lighting_presets",
           "character_v4", "character_v5", "character_v6"]
SCRIPT_ONLY = ["build_noir_shot", "hero_batch3", "hero_batch4",
               "hero_batch5", "hero_batch6", "hero_batch7", "hero_shots",
               "bench_hero", "face_v3_proof", "face_v4_proof",
               "face_v5_proof", "face_v6_proof"]

failures = []
before_objects = sorted(o.name for o in bpy.data.objects)
before_materials = len(bpy.data.materials)
print("BEFORE objects=%s materials=%d" % (before_objects, before_materials))

for name in LIBRARY:
    importlib.import_module(name)
    now = sorted(o.name for o in bpy.data.objects)
    if now != before_objects:
        failures.append("%s changed objects %s -> %s"
                        % (name, before_objects, now))
    if len(bpy.data.materials) != before_materials:
        failures.append("%s created materials %d -> %d"
                        % (name, before_materials, len(bpy.data.materials)))
    print("IMPORTED %s objects=%d materials=%d"
          % (name, len(now), len(bpy.data.materials)), flush=True)

for name in SCRIPT_ONLY:
    try:
        importlib.import_module(name)
        failures.append("%s imported without script-only guard" % name)
    except ImportError:
        print("SCRIPT_ONLY_OK %s" % name, flush=True)
    now = sorted(o.name for o in bpy.data.objects)
    if now != before_objects:
        failures.append("%s mutated scene despite guard" % name)

if failures:
    for f in failures:
        print("IMPORT_SAFETY_FAIL", f, flush=True)
    sys.exit(1)
print("IMPORT_SAFETY_PASS objects=%s materials=%d"
      % (before_objects, before_materials), flush=True)

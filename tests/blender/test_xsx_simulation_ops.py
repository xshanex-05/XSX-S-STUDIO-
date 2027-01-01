"""Headless Blender test for XSX simulation/audio operators.

Run:
  ~/workspace/.tools/blender/blender -b --factory-startup \
      --python tests/blender/test_xsx_simulation_ops.py

Prints XSX_SIM_TEST_PASS with the check count; raises on failure.
Importing outside Blender is a no-op skip for plain pytest.
"""
import json
import math
import os
import struct
import sys
import tempfile
import wave

try:
    import bpy
except ImportError:
    bpy = None

CHECKS = []


def check(name, condition, detail=""):
    CHECKS.append(name)
    print("XSX_CHECK %-42s %s %s"
          % (name, "ok" if condition else "FAIL", detail))
    if not condition:
        raise AssertionError("check failed: %s %s" % (name, detail))


def expect_error(name, call, needle):
    """ERROR-reporting operators raise RuntimeError via bpy.ops."""
    try:
        result = call()
    except RuntimeError as exc:
        check(name, needle in str(exc), str(exc))
        return
    check(name, result == {'CANCELLED'}, str(result))


def activate(obj):
    for other in bpy.context.view_layer.objects:
        other.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def main():
    repo = os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))))
    sys.path.insert(0, os.path.join(repo, "studio_addon"))
    import xsx_studio
    xsx_studio.register()
    try:
        run_checks()
    finally:
        xsx_studio.unregister()
    print("XSX_SIM_TEST_PASS checks=%d" % len(CHECKS))


def run_checks():
    tmp = tempfile.mkdtemp(prefix="xsx_sim_test_")
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 1, 48
    scene.render.fps = 24

    bpy.ops.mesh.primitive_grid_add(x_subdivisions=8, y_subdivisions=8)
    cape = bpy.context.active_object
    cape.name = "Cape"
    pin = cape.vertex_groups.new(name="pin")
    pin.add([0, 1, 2], 1.0, 'REPLACE')

    # --- cloth: applied, settings real, re-apply updates in place
    bpy.ops.xsx.add_cloth(quality=8, mass=0.4, pin_group="pin",
                          self_collision=True)
    cloth = [m for m in cape.modifiers if m.type == 'CLOTH']
    check("cloth modifier", len(cloth) == 1)
    check("cloth settings", cloth[0].settings.quality == 8
          and abs(cloth[0].settings.mass - 0.4) < 1e-6
          and cloth[0].settings.vertex_group_mass == "pin"
          and cloth[0].collision_settings.use_self_collision)
    check("cloth cache range", cloth[0].point_cache.frame_end == 48)
    bpy.ops.xsx.add_cloth(quality=12)
    cloth = [m for m in cape.modifiers if m.type == 'CLOTH']
    check("cloth re-apply updates", len(cloth) == 1
          and cloth[0].settings.quality == 12)
    expect_error("cloth bad pin group cancelled",
                 lambda: bpy.ops.xsx.add_cloth(pin_group="missing_group"),
                 "missing_group")

    # --- collision + soft body on a second mesh
    bpy.ops.mesh.primitive_cube_add(location=(3, 0, 0))
    floor = bpy.context.active_object
    floor.name = "Floor"
    bpy.ops.xsx.add_collision(thickness_outer=0.05, cloth_friction=9.0)
    collision = [m for m in floor.modifiers if m.type == 'COLLISION']
    check("collision modifier", len(collision) == 1
          and abs(collision[0].settings.thickness_outer - 0.05) < 1e-6
          and collision[0].settings.cloth_friction == 9.0)
    bpy.ops.xsx.add_soft_body(mass=2.0, goal_stiffness=0.9)
    soft = [m for m in floor.modifiers if m.type == 'SOFT_BODY']
    check("soft body", len(soft) == 1
          and soft[0].settings.mass == 2.0
          and abs(soft[0].settings.goal_default - 0.9) < 1e-6)

    # --- rigid body: world created, settings applied, idempotent
    activate(floor)
    bpy.ops.xsx.add_rigid_body(body_type='PASSIVE',
                               collision_shape='BOX')
    check("rigid world", scene.rigidbody_world is not None)
    check("rigid passive", floor.rigid_body.type == 'PASSIVE'
          and floor.rigid_body.collision_shape == 'BOX')
    activate(cape)
    bpy.ops.xsx.add_rigid_body(body_type='ACTIVE', mass=2.5,
                               friction=0.8, restitution=0.3,
                               linear_damping=0.2)
    check("rigid active", cape.rigid_body.type == 'ACTIVE'
          and cape.rigid_body.mass == 2.5
          and abs(cape.rigid_body.linear_damping - 0.2) < 1e-6)
    bpy.ops.xsx.add_rigid_body(body_type='ACTIVE', mass=3.0)
    check("rigid re-apply updates", cape.rigid_body.mass == 3.0)

    # --- hair particles
    bpy.ops.xsx.add_hair(count=500, length=0.4, segments=7,
                         children=3, dynamics=True, seed=42)
    systems = [m.particle_system for m in cape.modifiers
               if m.type == 'PARTICLE_SYSTEM']
    hair = [s for s in systems if s.settings.type == 'HAIR']
    check("hair system", len(hair) == 1
          and hair[0].settings.count == 500
          and abs(hair[0].settings.hair_length - 0.4) < 1e-6
          and hair[0].settings.hair_step == 7
          and hair[0].settings.rendered_child_count == 3
          and hair[0].use_hair_dynamics and hair[0].seed == 42)
    bpy.ops.xsx.add_hair(count=800)
    hair = [m.particle_system for m in cape.modifiers
            if m.type == 'PARTICLE_SYSTEM'
            and m.particle_system.settings.type == 'HAIR']
    check("hair re-apply updates", len(hair) == 1
          and hair[0].settings.count == 800)

    # --- emitter particles
    bpy.ops.xsx.add_particles(count=300, lifetime=24.0, velocity=2.5,
                              gravity_factor=0.5, frame_start=5,
                              frame_end=40, seed=7)
    emitters = [m.particle_system for m in cape.modifiers
                if m.type == 'PARTICLE_SYSTEM'
                and m.particle_system.settings.type == 'EMITTER']
    check("particle emitter", len(emitters) == 1
          and emitters[0].settings.count == 300
          and emitters[0].settings.normal_factor == 2.5
          and emitters[0].settings.effector_weights.gravity == 0.5
          and emitters[0].settings.frame_start == 5
          and emitters[0].seed == 7)
    expect_error("particles bad range cancelled",
                 lambda: bpy.ops.xsx.add_particles(frame_start=40,
                                                   frame_end=5),
                 "before start")

    # --- VSE audio clip: trim lands on the requested frame
    wav_path = os.path.join(tmp, "tone.wav")
    with wave.open(wav_path, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(48000)
        wav.writeframes(b"".join(
            struct.pack("<h", int(8000 * math.sin(
                2 * math.pi * 440 * i / 48000)))
            for i in range(48000 * 3)))
    bpy.ops.xsx.add_audio_clip(filepath=wav_path, name="Theme",
                               channel=2, frame_start=25,
                               source_in_seconds=1.0,
                               duration_seconds=1.0, gain_db=-6.0,
                               pan=0.5)
    strips = list(scene.sequence_editor.strips)
    check("audio strip", len(strips) == 1 and strips[0].name == "Theme")
    check("audio strip timing", strips[0].frame_final_start == 25
          and strips[0].frame_final_duration == 24,
          "start=%d dur=%d" % (strips[0].frame_final_start,
                               strips[0].frame_final_duration))
    check("audio strip gain/pan",
          abs(strips[0].volume - math.pow(10, -6.0 / 20.0)) < 1e-4
          and strips[0].pan == 0.5 and strips[0].channel == 2)
    expect_error("audio missing file cancelled",
                 lambda: bpy.ops.xsx.add_audio_clip(
                     filepath="/nope/missing.wav"),
                 "not found")

    # --- bake manifest: entries, hashes, invalidation diff
    manifest_path = os.path.join(tmp, "sim_bake_manifest.json")
    bpy.ops.xsx.sim_bake_manifest(filepath=manifest_path)
    with open(manifest_path, encoding="utf-8") as handle:
        manifest = json.load(handle)
    ids = [e["id"] for e in manifest["entries"]]
    check("manifest entries",
          "cloth:Cape" in ids and "rigid:Cape" in ids
          and "rigid:Floor" in ids and "soft:Floor" in ids
          and any(i.startswith("particles:Cape:") for i in ids), str(ids))
    check("manifest hashes", all(len(e["spec_hash"]) == 64
                                 for e in manifest["entries"]))
    check("manifest first diff added",
          manifest["diff_from_previous"]["added"] == sorted(ids))
    # Unchanged scene: identical hashes, nothing changed.
    bpy.ops.xsx.sim_bake_manifest(filepath=manifest_path)
    with open(manifest_path, encoding="utf-8") as handle:
        manifest2 = json.load(handle)
    check("manifest deterministic",
          [e["spec_hash"] for e in manifest2["entries"]]
          == [e["spec_hash"] for e in manifest["entries"]]
          and manifest2["diff_from_previous"]["changed"] == [])
    # Change one setting: exactly that entry invalidates.
    activate(cape)
    bpy.ops.xsx.add_cloth(quality=15)
    bpy.ops.xsx.sim_bake_manifest(filepath=manifest_path)
    with open(manifest_path, encoding="utf-8") as handle:
        manifest3 = json.load(handle)
    check("manifest invalidation",
          manifest3["diff_from_previous"]["changed"] == ["cloth:Cape"],
          str(manifest3["diff_from_previous"]))


if __name__ == "__main__" and bpy is not None:
    main()

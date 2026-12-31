"""Headless Blender test for the XSX Studio add-on/workspace.

Run:
  ~/workspace/.tools/blender/blender -b --factory-startup \
      --python tests/blender/test_xsx_studio_platform.py

Exits non-zero (via exception) on the first failed check and prints
XSX_STUDIO_TEST_PASS with the check count on success. Importing this
file outside Blender is a no-op skip for plain pytest collection.
"""
import os
import sys
import tempfile

try:
    import bpy
except ImportError:  # plain pytest collection outside Blender
    bpy = None

CHECKS = []


def check(name, condition, detail=""):
    CHECKS.append(name)
    status = "ok" if condition else "FAIL"
    print("XSX_CHECK %-42s %s %s" % (name, status, detail))
    if not condition:
        raise AssertionError("check failed: %s %s" % (name, detail))


def main():
    repo = os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))))
    sys.path.insert(0, os.path.join(repo, "studio_addon"))
    import xsx_studio
    xsx_studio.register()
    try:
        run_checks(repo)
    finally:
        xsx_studio.unregister()
    print("XSX_STUDIO_TEST_PASS checks=%d" % len(CHECKS))


def run_checks(repo):
    tmp = tempfile.mkdtemp(prefix="xsx_studio_test_")
    # --- project + workspace -------------------------------------------
    bpy.ops.xsx.create_project(name="Test Project", root=tmp,
                               project_type='CHARACTER',
                               art_direction="test", fps=24, frame_end=24)
    scene = bpy.context.scene
    check("project props", scene.xsx.project_name == "Test Project")
    check("project folders",
          os.path.isdir(os.path.join(tmp, "renders")))
    check("workspace layout recorded",
          "VIEW_3D" in scene.xsx.workspace_layout
          and "TEXT_EDITOR" in scene.xsx.workspace_layout)
    bpy.ops.xsx.create_workspace()
    check("workspace text block",
          bpy.data.texts.get("XSX_WORKSPACE_LAYOUT.json") is not None)

    # --- templates: every project type, same studio --------------------
    bpy.ops.xsx.template(kind='HUMANOID', name="Hero")
    hero = bpy.data.objects["Hero"]
    check("humanoid mesh", len(hero.data.vertices) > 500,
          "%d verts" % len(hero.data.vertices))
    check("humanoid groups", "upper_arm.L" in hero.vertex_groups)
    check("facial shape keys",
          hero.data.shape_keys is not None
          and "Smile" in hero.data.shape_keys.key_blocks)
    bpy.ops.xsx.template(kind='SCENE_PROPS', name="Set")
    check("scene props", bpy.data.objects.get("Set_Floor") is not None)
    bpy.ops.xsx.template(kind='VEHICLE', name="Car")
    check("vehicle wheels",
          bpy.data.objects.get("Car_Wheel_FL") is not None)
    bpy.ops.xsx.template(kind='PRODUCT', name="Bottle")
    check("product", bpy.data.objects.get("Bottle") is not None)
    bpy.ops.xsx.template(kind='MECHANICAL', name="Arm")
    check("mechanical mesh", "boom" in bpy.data.objects["Arm"].vertex_groups)
    bpy.ops.xsx.template(kind='QUADRUPED', name="Dog")
    check("quadruped mesh",
          "front_upper.L" in bpy.data.objects["Dog"].vertex_groups)
    bpy.ops.xsx.template(kind='BIRD', name="Bird")
    check("bird mesh", "wing_upper.L" in bpy.data.objects["Bird"].vertex_groups)
    bpy.ops.xsx.lathe_profile(name="Vase")
    check("lathe", len(bpy.data.objects["Vase"].data.vertices) > 50)
    bpy.ops.xsx.curve_to_mesh(name="Tube")
    check("curve to mesh",
          len(bpy.data.objects["Tube_Mesh"].data.vertices) > 50)

    # --- rigs ------------------------------------------------------------
    scene.xsx.character_name = "Hero"
    bpy.ops.xsx.create_rig(kind='HUMANOID', name="HeroRig")
    rig = bpy.data.objects["HeroRig"]
    check("humanoid bones", len(rig.data.bones) >= 55,
          "%d bones" % len(rig.data.bones))
    check("finger bones", "index.3.L" in rig.data.bones)
    forearm = rig.pose.bones["forearm.L"]
    ik = [c for c in forearm.constraints if c.type == 'IK']
    check("arm IK + pole", bool(ik) and ik[0].pole_subtarget == "pole_arm.L")
    bpy.ops.xsx.bind_mesh_to_rig(mesh_name="Hero", rig_name="HeroRig")
    check("skinning modifier",
          any(m.type == 'ARMATURE' for m in hero.modifiers))
    bpy.ops.xsx.ik_fk_switch(limb='ARM_L', ik_amount=0.0)
    check("IK/FK switch to FK", abs(ik[0].influence) < 1e-6)
    bpy.ops.xsx.ik_fk_switch(limb='ARM_L', ik_amount=1.0)
    check("IK/FK switch to IK", abs(ik[0].influence - 1.0) < 1e-6)
    bpy.ops.xsx.foot_lock(side='L', enabled=0.0)
    foot_cons = [c for c in rig.pose.bones["foot.L"].constraints
                 if c.name == "XSX_FootLock"]
    check("foot lock toggle", foot_cons and foot_cons[0].influence == 0.0)
    scene.xsx.finger_curl_r = 1.0
    check("finger curl",
          rig.pose.bones["index.1.R"].rotation_euler.x > 0.5)
    bpy.ops.xsx.facial_morph(key_name="Smile", value=0.8, mesh_name="Hero")
    check("facial morph",
          abs(hero.data.shape_keys.key_blocks["Smile"].value - 0.8) < 1e-6)
    # Prop in hand via Child Of.
    bpy.ops.mesh.primitive_cube_add(location=(0.8, -0.2, 0.9))
    prop = bpy.context.view_layer.objects.active
    prop.name = "Prop"
    bpy.ops.xsx.attach_prop_to_hand(prop_name="Prop", side='R')
    check("hand prop constraint",
          any(c.type == 'CHILD_OF' for c in prop.constraints))
    bpy.ops.xsx.detach_prop(prop_name="Prop")
    check("prop detach",
          not any(c.name == "XSX_HandProp" for c in prop.constraints))
    for kind in ('QUADRUPED', 'BIRD', 'MECHANICAL', 'CUSTOM'):
        spec = ";".join(
            "b%d,%s,0,0,%f,0,0,%f" % (i, "b%d" % (i - 1) if i else "",
                                       i * 0.2, (i + 1) * 0.2)
            for i in range(8))
        bpy.ops.xsx.create_rig(kind=kind, name="Rig_" + kind,
                               custom_spec=spec)
        check("rig " + kind,
              len(bpy.data.objects["Rig_" + kind].data.bones) >= 8)
    scene.xsx.rig_name = "HeroRig"
    scene.xsx.character_name = "Hero"

    # --- modifiers / import ---------------------------------------------
    bpy.context.view_layer.objects.active = hero
    for kind in ('SUBSURF', 'BEVEL', 'SOLIDIFY', 'DISPLACE'):
        before = len(hero.modifiers)
        bpy.ops.xsx.add_modifier(kind=kind, amount=0.02)
        check("modifier " + kind, len(hero.modifiers) == before + 1)
        hero.modifiers.remove(hero.modifiers[-1])
    obj_path = os.path.join(tmp, "tri.obj")
    with open(obj_path, "w") as handle:
        handle.write("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
    bpy.ops.xsx.import_asset(filepath=obj_path)
    check("OBJ import registered",
          any(a.path == obj_path for a in scene.xsx.assets))

    # --- assets / hierarchy ----------------------------------------------
    bpy.context.view_layer.objects.active = hero
    bpy.ops.xsx.register_asset(category="Characters")
    bpy.ops.xsx.asset_organize(category="Characters")
    check("asset organized into collection",
          "Characters" in [c.name for c in hero.users_collection])
    bpy.ops.xsx.select_object(object_name="Car")
    check("hierarchy select",
          bpy.context.view_layer.objects.active.name == "Car")
    bpy.ops.xsx.viewport_shading(mode='SOLID')
    check("viewport shading op ran", True)

    # --- animation: keyframes, scrub, NLA --------------------------------
    bpy.context.view_layer.objects.active = rig
    for bone in rig.pose.bones:
        bone.select = bone.name == "root"
    rig.pose.bones["root"].location = (0, 0, 0)
    scene.frame_set(1)
    bpy.ops.xsx.insert_keyframe(channel='LOC')
    rig.pose.bones["root"].location = (0, -0.4, 0.15)
    scene.frame_set(12)
    bpy.ops.xsx.insert_keyframe(channel='LOC')
    bpy.ops.xsx.scrub(action='START')
    check("scrub to start", scene.frame_current == 1)
    bpy.ops.xsx.scrub(action='NEXT_KEY')
    check("scrub to next key", scene.frame_current == 12)
    bpy.ops.xsx.edit_keyframe(set_value='OFFSET', amount=0.05)
    bpy.ops.xsx.scrub(action='PREV_KEY')
    bpy.ops.xsx.delete_keyframe()
    from xsx_studio.animation_ops import all_fcurves
    remaining = [round(p.co.x) for fc in all_fcurves(rig)
                 for p in fc.keyframe_points]
    check("keyframe edit/delete", 1 not in remaining and 12 in remaining,
          str(sorted(set(remaining))))
    bpy.ops.xsx.push_clip_layer(track_name="Body Layer", blend='ADD',
                                frame_start=1)
    anim = rig.animation_data
    check("NLA additive layer",
          len(anim.nla_tracks) == 1
          and anim.nla_tracks[0].strips[0].blend_type == 'ADD')
    scene.xsx.clip_repeat = 2.0
    scene.xsx.clip_scale = 1.5
    scene.xsx.clip_reverse = True
    bpy.ops.xsx.edit_clip()
    strip = anim.nla_tracks[0].strips[0]
    check("clip retime/reverse/loop",
          strip.repeat == 2.0 and abs(strip.scale - 1.5) < 1e-6
          and strip.use_reverse)
    bpy.ops.xsx.set_timeline(fps=30, frame_start=1, frame_end=36)
    check("fps/duration edit",
          scene.render.fps == 30 and scene.frame_end == 36)
    bpy.ops.xsx.set_timeline(fps=24, frame_start=1, frame_end=24)

    # --- camera / shots ----------------------------------------------------
    bpy.ops.xsx.create_shot(name="Wide", frame_start=1, frame_end=12,
                            lens=35.0, distance=4.5)
    bpy.ops.xsx.create_shot(name="Close", frame_start=13, frame_end=24,
                            lens=70.0, distance=2.4, angle_deg=25.0)
    check("shots + markers",
          len(scene.xsx.shots) == 2
          and scene.timeline_markers.get("XSX_Close") is not None
          and scene.timeline_markers["XSX_Close"].camera is not None)
    bpy.ops.xsx.activate_shot(index=1)
    check("shot activation binds camera/frame",
          scene.camera.name == scene.xsx.shots[1].camera_name
          and scene.frame_current == 13)
    orbit_cam = scene.camera
    bpy.ops.xsx.lens_keyframe(lens=85.0, frame=24)
    bpy.ops.xsx.dolly_keyframe(distance=0.4, frame=24)
    bpy.ops.xsx.camera_orbit(frame_start=1, frame_end=24, radius=5.0)
    check("lens/dolly/orbit keys",
          orbit_cam.animation_data is not None
          and orbit_cam.animation_data.action is not None
          and orbit_cam.data.animation_data is not None)

    # --- materials / lighting ----------------------------------------------
    from xsx_studio.materials_lighting import LIGHT_PRESETS, PRESETS
    bpy.context.view_layer.objects.active = hero
    for preset in PRESETS:
        bpy.ops.xsx.material_preset(preset=preset, target='ACTIVE')
        check("material " + preset,
              hero.data.materials[0].name == "XSX_" + preset)
    for preset in LIGHT_PRESETS:
        bpy.ops.xsx.lighting_preset(preset=preset)
        check("lighting " + preset,
              any(o.type == 'LIGHT' for o in scene.objects))

    # --- code runner ---------------------------------------------------------
    bpy.ops.xsx.create_code_text(name="XSX_UserScript.py")
    text = bpy.data.texts["XSX_UserScript.py"]
    text.clear()
    text.write("import bpy\n"
               "bpy.ops.mesh.primitive_uv_sphere_add(location=(1.2, 0, 1.0))\n"
               "bpy.context.active_object.name = 'CodeMade'\n"
               "print('code runner ok', xsx)\n")
    bpy.ops.xsx.run_code()
    check("code runner changes scene",
          bpy.data.objects.get("CodeMade") is not None
          and scene.xsx.code_status == "ok")
    text.clear()
    text.write("raise RuntimeError('boom')\n")
    try:
        bpy.ops.xsx.run_code()  # ERROR report may raise through bpy.ops
    except RuntimeError:
        pass
    check("code runner captures error",
          scene.xsx.code_status.startswith("error")
          and "boom" in scene.xsx.code_output)

    # --- render queue + export ------------------------------------------------
    render_dir = os.path.join(tmp, "renders")
    bpy.ops.xsx.add_render_job(name="preview", kind='PREVIEW',
                               frame_start=1, frame_end=3,
                               resolution_x=90, resolution_y=160,
                               samples=2, output_dir=render_dir)
    bpy.ops.xsx.run_render_job(index=0)
    job = scene.xsx.jobs[0]
    check("preview render frames", job.rendered == 3, job.status)
    bpy.ops.xsx.run_render_job(index=0)
    check("resume skips existing", job.skipped == 3 and job.rendered == 0,
          job.status)
    mp4 = os.path.join(tmp, "exports", "preview.mp4")
    bpy.ops.xsx.export_mp4(index=0, export_path=mp4)
    check("ffmpeg export + ffprobe",
          os.path.exists(mp4) and scene.xsx.export_status.startswith("ok"),
          scene.xsx.export_status)

    # --- save / reopen persistence ---------------------------------------------
    blend = os.path.join(tmp, "scenes", "project.blend")
    bpy.ops.xsx.save_project(filepath=blend)
    check("blend + manifest saved",
          os.path.exists(blend)
          and os.path.exists(os.path.join(tmp, "scenes", "project.xsx.json")))
    bpy.ops.xsx.open_project(filepath=blend)
    scene = bpy.context.scene
    check("reopen: project state persists",
          scene.xsx.project_name == "Test Project"
          and len(scene.xsx.shots) == 2 and len(scene.xsx.jobs) == 1
          and bpy.data.objects.get("Hero") is not None
          and bpy.data.objects.get("CodeMade") is not None)


if bpy is not None and __name__ == "__main__":
    main()

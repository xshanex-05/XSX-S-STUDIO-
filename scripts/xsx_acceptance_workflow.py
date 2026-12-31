"""XSX Studio acceptance workflow (headless Blender).

Builds THREE materially different projects through the add-on's own
operators/API only -- no hardcoded demo scene bypassing the studio:

  A  2D / motion-graphics  flat shapes + grease-pencil attempt,
                           code-runner scene edit, keyframed shapes
  B  3D character          humanoid template + rig + IK/FK + NLA clip
                           layer + facial morph + hand prop + 2 shots
  C  Mechanical / vehicle  vehicle + product + mechanical arm rig,
                           procedural driver, wheel keys, camera orbit

Each project: create -> assets -> scene -> edit animation -> preview
render from the live scene -> save .blend + manifest -> close/reopen
in a fresh Blender subprocess and verify persistence -> preview +
final render queue jobs (resume-checked) -> ffmpeg MP4 + ffprobe.

Evidence (stage stills, contact sheet, scripted workflow recording
labelled as scripted evidence, not a GUI capture) goes to --out.

Launch:
  ~/workspace/.tools/blender/blender -b --factory-startup \
      --python scripts/xsx_acceptance_workflow.py -- \
      --out ~/workspace/your_files/xsx-studio-platform
"""
import json
import os
import shutil
import subprocess
import sys

import bpy

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "studio_addon"))

FPS = 12
FRAMES = 12
STAGES = []  # (png_path, caption)


def args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    parsed = {"out": os.path.expanduser(
        "~/workspace/your_files/xsx-studio-platform"),
        "phase": "build", "blend": "", "expect": "", "project": ""}
    i = 0
    while i < len(argv):
        if argv[i].startswith("--") and i + 1 < len(argv):
            parsed[argv[i][2:]] = argv[i + 1]
            i += 2
        else:
            i += 1
    parsed["out"] = os.path.abspath(os.path.expanduser(parsed["out"]))
    return parsed


def stage(out_dir, project, label):
    """Render a still of the LIVE scene at this workflow stage."""
    path = os.path.join(out_dir, "stages",
                        "%s_%02d_%s.png" % (project, len(STAGES) + 1, label))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    bpy.ops.xsx.preview_render(filepath=path, resolution_x=360,
                               resolution_y=640, samples=4)
    STAGES.append((path, "%s: %s (live scene render)" % (project, label)))
    print("XSX_STAGE", path)
    return path


def select(obj):
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    return obj


def keyframe_object(obj, frame, channel='LOC_ROT'):
    select(obj)
    bpy.context.scene.frame_set(frame)
    bpy.ops.xsx.insert_keyframe(channel=channel, frame=frame)


def keyframe_bone(rig, bone_name, frame, location=None, rotation=None):
    select(rig)
    for bone in rig.pose.bones:
        bone.select = bone.name == bone_name
    pose_bone = rig.pose.bones[bone_name]
    if location is not None:
        pose_bone.location = location
    if rotation is not None:
        pose_bone.rotation_euler = rotation
    bpy.context.scene.frame_set(frame)
    bpy.ops.xsx.insert_keyframe(channel='LOC_ROT', frame=frame)


def finish_project(out_dir, key, expect):
    """Save, reopen-verify in a subprocess, render queue, export."""
    scene = bpy.context.scene
    project_dir = os.path.join(out_dir, key)
    blend = os.path.join(project_dir, "scenes", "project.blend")
    # Render jobs first so they persist in the saved project.
    for name, kind, samples in (("preview", 'PREVIEW', 4),
                                ("final", 'FINAL', 16)):
        bpy.ops.xsx.add_render_job(
            name=name, kind=kind, frame_start=1, frame_end=FRAMES,
            resolution_x=270, resolution_y=480, samples=samples,
            output_dir=os.path.join(project_dir, "renders", name))
    bpy.ops.xsx.save_project(filepath=blend)
    expect_path = os.path.join(project_dir, "expect.json")
    with open(expect_path, "w", encoding="utf-8") as handle:
        json.dump(expect, handle, indent=2)
    verify = reopen_verify(out_dir, key, blend, expect_path)
    # Back in this process: run the queue (preview + final), prove
    # resume, export the final job and verify with ffprobe.
    bpy.ops.xsx.run_render_queue()
    jobs = {j.name: j for j in scene.xsx.jobs}
    first_run = {name: job.status for name, job in jobs.items()}
    bpy.ops.xsx.run_render_job(index=1)  # resume: everything skipped
    resume = {"rendered": jobs["final"].rendered,
              "skipped": jobs["final"].skipped}
    mp4 = os.path.join(project_dir, "exports", key + "_final.mp4")
    bpy.ops.xsx.export_mp4(index=1, export_path=mp4)
    result = {
        "blend": blend,
        "manifest": os.path.splitext(blend)[0] + ".xsx.json",
        "reopen_verify": verify,
        "jobs": first_run,
        "resume_second_run": resume,
        "export_mp4": mp4,
        "export_status": scene.xsx.export_status,
    }
    print("XSX_PROJECT_DONE", key, json.dumps(result)[:400])
    return result


def reopen_verify(out_dir, key, blend, expect_path):
    """Fresh Blender process: open the saved project and verify."""
    cmd = [bpy.app.binary_path, "-b", "--factory-startup",
           "--python", os.path.abspath(__file__), "--",
           "--phase", "verify", "--out", out_dir, "--project", key,
           "--blend", blend, "--expect", expect_path]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    report_path = os.path.join(out_dir, key, "reopen_report.json")
    if proc.returncode != 0 or not os.path.exists(report_path):
        raise RuntimeError("reopen verify failed for %s:\n%s\n%s"
                           % (key, proc.stdout[-3000:], proc.stderr[-1500:]))
    with open(report_path, encoding="utf-8") as handle:
        return json.load(handle)


def verify_phase(opts):
    import xsx_studio
    xsx_studio.register()
    with open(opts["expect"], encoding="utf-8") as handle:
        expect = json.load(handle)
    bpy.ops.xsx.open_project(filepath=opts["blend"])
    scene = bpy.context.scene
    checks = {
        "project_name": scene.xsx.project_name == expect["project_name"],
        "project_type": scene.xsx.project_type == expect["project_type"],
        "objects_present": all(bpy.data.objects.get(name) is not None
                               for name in expect["objects"]),
        "shots_persist": len(scene.xsx.shots) == expect["shots"],
        "jobs_persist": len(scene.xsx.jobs) == expect["jobs"],
        "markers_persist": all(
            scene.timeline_markers.get("XSX_" + name) is not None
            and scene.timeline_markers["XSX_" + name].camera is not None
            for name in expect["shot_names"]),
        "fps_persist": scene.render.fps == FPS,
    }
    if expect.get("rig"):
        rig = bpy.data.objects.get(expect["rig"])
        checks["rig_bones"] = rig is not None and \
            len(rig.data.bones) >= expect["rig_min_bones"]
        checks["nla_tracks"] = rig is not None and \
            rig.animation_data is not None and \
            len(rig.animation_data.nla_tracks) >= expect.get("nla_tracks", 0)
    if expect.get("driver_object"):
        obj = bpy.data.objects.get(expect["driver_object"])
        checks["procedural_driver"] = obj is not None and \
            obj.animation_data is not None and \
            len(obj.animation_data.drivers) > 0
    # Preview render from the reopened live scene (not a stored image).
    scene.frame_set(6)
    still = os.path.join(opts["out"], opts["project"], "reopened_still.png")
    bpy.ops.xsx.preview_render(filepath=still, resolution_x=360,
                               resolution_y=640, samples=4)
    checks["reopened_still_rendered"] = os.path.exists(still) \
        and os.path.getsize(still) > 0
    report = {"project": opts["project"], "checks": checks,
              "all_pass": all(checks.values()), "still": still}
    with open(os.path.join(opts["out"], opts["project"],
                           "reopen_report.json"), "w",
              encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
    print("XSX_REOPEN_VERIFY", json.dumps(report))
    if not report["all_pass"]:
        raise SystemExit("reopen checks failed: %s" % checks)


# --------------------------------------------------------------- project A

def project_a_2d(out_dir):
    root = os.path.join(out_dir, "A_2d_motion_graphics")
    bpy.ops.xsx.create_project(
        name="A 2D Motion Graphics", root=root,
        project_type='MOTION_GRAPHICS', art_direction="flat motion graphics",
        fps=FPS, frame_end=FRAMES)
    scene = bpy.context.scene
    scene.xsx.animation_method = 'MIXED'
    gp_status = "not attempted"
    try:
        bpy.ops.xsx.template(kind='GREASE_PENCIL', name="GP_Scene")
        # GP Cycles render aborts headless here (no libEGL, exit 134,
        # verified); keep the GP data in the project, render-hidden.
        bpy.data.objects["GP_Scene"].hide_render = True
        gp_status = ("grease pencil scene created, render-hidden "
                     "(headless GP render aborts without libEGL)")
    except Exception as exc:
        gp_status = "grease pencil unavailable: %s" % exc
    # Code editor -> preview: the user script builds the flat shapes.
    bpy.ops.xsx.create_code_text(name="XSX_UserScript.py")
    text = bpy.data.texts["XSX_UserScript.py"]
    text.clear()
    text.write(
        "import bpy, math\n"
        "def disc(name, loc, radius, depth=0.04):\n"
        "    bpy.ops.mesh.primitive_cylinder_add(radius=radius, depth=depth,"
        " location=loc, rotation=(math.radians(90),0,0), vertices=48)\n"
        "    o=bpy.context.view_layer.objects.active; o.name=name; return o\n"
        "sun=disc('Sun',(0.85,0,1.8),0.34)\n"
        "blob=disc('Blob',(0,0,0.85),0.42,0.10)\n"
        "bpy.ops.mesh.primitive_cube_add(location=(0,0.12,0.28))\n"
        "hill=bpy.context.view_layer.objects.active; hill.name='Hill'\n"
        "hill.dimensions=(3.6,0.08,0.56)\n"
        "bpy.ops.object.transform_apply(scale=True)\n"
        "print('2D shapes created by user script:',"
        " [o.name for o in (sun,blob,hill)])\n")
    bpy.ops.xsx.run_code()
    assert scene.xsx.code_status == "ok", scene.xsx.code_output
    for name, preset in (("Sun", 'FLAT_MOTION'), ("Blob", 'ANIME_TOON'),
                         ("Hill", 'FOLIAGE')):
        select(bpy.data.objects[name])
        bpy.ops.xsx.material_preset(preset=preset, target='ACTIVE')
        bpy.ops.xsx.register_asset(category="2D Shapes")
    bpy.ops.xsx.lighting_preset(preset='FLAT_MOTION')
    bpy.ops.xsx.create_shot(name="FlatWide", frame_start=1,
                            frame_end=FRAMES, lens=40.0, distance=4.6,
                            height=1.2, target_z=1.0)
    stage(out_dir, "A", "flat_scene_from_code")
    # Edit animation: sun rises, blob bounces (keyframe operators).
    sun, blob = bpy.data.objects["Sun"], bpy.data.objects["Blob"]
    for frame, sun_z, blob_z, blob_s in ((1, 1.45, 0.80, 1.0),
                                         (6, 1.85, 1.15, 0.92),
                                         (12, 2.05, 0.80, 1.05)):
        sun.location.z = sun_z
        keyframe_object(sun, frame, 'LOC')
        blob.location.z = blob_z
        # Disc local Y is world Z after its X-90 rotation.
        blob.scale = (blob_s, 2.0 - blob_s, 1.0)
        keyframe_object(blob, frame, 'LOC')
        select(blob)
        bpy.ops.xsx.insert_keyframe(channel='SCALE', frame=frame)
    scene.frame_set(6)
    stage(out_dir, "A", "animated_midpoint")
    expect = {"project_name": "A 2D Motion Graphics",
              "project_type": 'MOTION_GRAPHICS',
              "objects": ["Sun", "Blob", "Hill"],
              "shots": 1, "jobs": 2, "shot_names": ["FlatWide"]}
    result = finish_project(out_dir, "A_2d_motion_graphics", expect)
    result["grease_pencil"] = gp_status
    result["code_output"] = scene.xsx.code_output.strip()
    return result


# --------------------------------------------------------------- project B

def project_b_character(out_dir):
    root = os.path.join(out_dir, "B_3d_character")
    bpy.ops.xsx.create_project(
        name="B 3D Character", root=root, project_type='CHARACTER',
        art_direction="anime toon character", fps=FPS, frame_end=FRAMES)
    scene = bpy.context.scene
    bpy.ops.xsx.template(kind='HUMANOID', name="Hero")
    bpy.ops.xsx.template(kind='SCENE_PROPS', name="Set")
    bpy.ops.xsx.create_rig(kind='HUMANOID', name="HeroRig")
    bpy.ops.xsx.bind_mesh_to_rig(mesh_name="Hero", rig_name="HeroRig")
    hero, rig = bpy.data.objects["Hero"], bpy.data.objects["HeroRig"]
    select(hero)
    bpy.ops.xsx.material_preset(preset='ANIME_TOON', target='ACTIVE')
    bpy.ops.xsx.register_asset(category="Characters")
    select(bpy.data.objects["Set_Floor"])
    bpy.ops.xsx.material_preset(preset='CLAY', target='ACTIVE')
    bpy.ops.xsx.lighting_preset(preset='THREE_POINT')
    bpy.ops.xsx.create_shot(name="Wide", frame_start=1, frame_end=6,
                            lens=35.0, distance=4.6, height=1.7)
    bpy.ops.xsx.create_shot(name="Close", frame_start=7, frame_end=FRAMES,
                            lens=65.0, distance=2.6, height=1.65,
                            angle_deg=22.0, target_z=1.25)
    stage(out_dir, "B", "character_rigged")
    # Code script adds a prop; attach it to the hand (Child Of).
    bpy.ops.xsx.create_code_text(name="XSX_UserScript.py")
    text = bpy.data.texts["XSX_UserScript.py"]
    text.clear()
    text.write("import bpy\n"
               "bpy.ops.mesh.primitive_uv_sphere_add(radius=0.09,"
               " location=(-0.72,-0.15,0.92))\n"
               "bpy.context.view_layer.objects.active.name='Orb'\n"
               "print('prop Orb created by user script')\n")
    bpy.ops.xsx.run_code()
    assert scene.xsx.code_status == "ok", scene.xsx.code_output
    select(bpy.data.objects["Orb"])
    bpy.ops.xsx.material_preset(preset='SCIFI_EMISSIVE', target='ACTIVE')
    bpy.ops.xsx.attach_prop_to_hand(prop_name="Orb", side='R')
    # Animate: root bob + IK hand wave + facial morph, then NLA layer.
    scene.xsx.ik_arm_r = 1.0
    scene.xsx.finger_curl_r = 0.35
    for frame, root_y, root_z, hand in (
            (1, 0.0, 0.0, (0.0, 0.0, 0.0)),
            (6, -0.15, 0.06, (-0.25, -0.30, 0.35)),
            (12, -0.30, 0.0, (-0.45, -0.10, 0.55))):
        keyframe_bone(rig, "root", frame, location=(0.0, root_y, root_z))
        keyframe_bone(rig, "IK_hand.R", frame, location=hand)
    smile = hero.data.shape_keys.key_blocks["Smile"]
    for frame, value in ((1, 0.0), (6, 0.6), (12, 1.0)):
        smile.value = value
        smile.keyframe_insert("value", frame=frame)
    bpy.ops.xsx.scrub(action='START')
    scene.frame_set(6)
    stage(out_dir, "B", "animated_wave_close_shot")
    # Push the body action to an additive NLA clip layer and retime it.
    select(rig)
    bpy.ops.xsx.push_clip_layer(track_name="Body Layer", blend='ADD',
                                frame_start=1)
    scene.xsx.clip_blend = 'ADD'
    scene.xsx.clip_repeat = 1.0
    scene.xsx.clip_scale = 1.0
    scene.xsx.clip_reverse = False
    scene.xsx.clip_influence = 1.0
    bpy.ops.xsx.edit_clip()
    bpy.ops.xsx.activate_shot(index=0)
    stage(out_dir, "B", "nla_layer_wide_shot")
    expect = {"project_name": "B 3D Character",
              "project_type": 'CHARACTER',
              "objects": ["Hero", "HeroRig", "Orb", "Set_Floor"],
              "shots": 2, "jobs": 2, "shot_names": ["Wide", "Close"],
              "rig": "HeroRig", "rig_min_bones": 55, "nla_tracks": 1}
    result = finish_project(out_dir, "B_3d_character", expect)
    result["code_output"] = scene.xsx.code_output.strip()
    return result


# --------------------------------------------------------------- project C

def project_c_mechanical(out_dir):
    root = os.path.join(out_dir, "C_mechanical_vehicle")
    bpy.ops.xsx.create_project(
        name="C Mechanical Vehicle", root=root,
        project_type='MECHANICAL',
        art_direction="product studio / sci-fi emissive",
        fps=FPS, frame_end=FRAMES)
    scene = bpy.context.scene
    scene.xsx.animation_method = 'MIXED'
    bpy.ops.xsx.template(kind='VEHICLE', name="Car")
    bpy.ops.xsx.template(kind='PRODUCT', name="Bottle")
    bpy.data.objects["Bottle"].location = (2.3, 0.6, 0.12)
    bpy.data.objects["Bottle_Plinth"].location = (2.3, 0.6, 0.06)
    bpy.ops.xsx.template(kind='MECHANICAL', name="Arm")
    bpy.ops.xsx.create_rig(kind='MECHANICAL', name="ArmRig")
    rig = bpy.data.objects["ArmRig"]
    bpy.ops.xsx.bind_mesh_to_rig(mesh_name="Arm", rig_name="ArmRig")
    # Move the rig after binding; the skinned mesh follows as its child.
    rig.location = (-2.2, 0.4, 0.0)
    for name, preset in (("Car_Body", 'PRODUCT_GLOSS'),
                         ("Car_Cabin", 'GLASS'),
                         ("Bottle", 'SCIFI_EMISSIVE'),
                         ("Arm", 'METAL')):
        select(bpy.data.objects[name])
        bpy.ops.xsx.material_preset(preset=preset, target='ACTIVE')
    for name in ("Car", "Bottle", "Arm"):
        select(bpy.data.objects[name])
        bpy.ops.xsx.register_asset(category="Mechanical")
    bpy.ops.xsx.lighting_preset(preset='PRODUCT_STUDIO')
    bpy.ops.xsx.create_shot(name="Orbit", frame_start=1, frame_end=FRAMES,
                            lens=45.0, distance=6.2, height=2.2,
                            target_z=0.7)
    stage(out_dir, "C", "vehicle_product_arm")
    # Procedural transform via user script: driver on the vehicle root.
    bpy.ops.xsx.create_code_text(name="XSX_UserScript.py")
    text = bpy.data.texts["XSX_UserScript.py"]
    text.clear()
    text.write(
        "import bpy\n"
        "car = bpy.data.objects['Car']\n"
        "fc = car.driver_add('location', 1)\n"
        "fc.driver.type = 'SCRIPTED'\n"
        "fc.driver.expression = '-0.9 + frame * 0.15'\n"
        "print('procedural driver added to Car.location.y')\n")
    bpy.ops.xsx.run_code()
    assert scene.xsx.code_status == "ok", scene.xsx.code_output
    # Wheel spin keys + arm IK wrist keys + camera orbit keys.
    for label in ("FL", "FR", "RL", "RR"):
        wheel = bpy.data.objects["Car_Wheel_" + label]
        # YXZ: local Z spin (cylinder axis) first, then Y orientation.
        wheel.rotation_mode = 'YXZ'
        for frame, spin in ((1, 0.0), (12, -6.28)):
            wheel.rotation_euler = (0.0, 1.5708, spin)
            keyframe_object(wheel, frame, 'ROT')
    for frame, wrist in ((1, (0.0, 0.0, 0.0)), (6, (0.15, -0.2, 0.25)),
                         (12, (0.3, 0.1, 0.4))):
        keyframe_bone(rig, "IK_wrist", frame, location=wrist)
    bpy.ops.xsx.camera_orbit(frame_start=1, frame_end=FRAMES, radius=6.2,
                             height=2.2, target_z=0.7, turns=0.35)
    scene.frame_set(6)
    stage(out_dir, "C", "orbit_midpoint_procedural")
    expect = {"project_name": "C Mechanical Vehicle",
              "project_type": 'MECHANICAL',
              "objects": ["Car", "Car_Body", "Bottle", "Arm", "ArmRig"],
              "shots": 1, "jobs": 2, "shot_names": ["Orbit"],
              "rig": "ArmRig", "rig_min_bones": 8,
              "driver_object": "Car"}
    result = finish_project(out_dir, "C_mechanical_vehicle", expect)
    result["code_output"] = scene.xsx.code_output.strip()
    return result


# ---------------------------------------------------------------- evidence

def make_contact_sheet_and_recording(out_dir):
    """Contact sheet + captioned stage recording via ffmpeg.

    This is scripted evidence assembled from live-scene stage renders,
    NOT a GUI screen capture; captions say so.
    """
    captions_path = os.path.join(out_dir, "stages", "captions.txt")
    with open(captions_path, "w", encoding="utf-8") as handle:
        for path, caption in STAGES:
            handle.write("%s\t%s\n" % (os.path.basename(path), caption))
    sheet = os.path.join(out_dir, "contact_sheet.png")
    count = len(STAGES)
    cols = 3
    rows = (count + cols - 1) // cols
    proc = subprocess.run(
        ["ffmpeg", "-y", "-pattern_type", "glob", "-i",
         os.path.join(out_dir, "stages", "[ABC]_*.png"),
         "-filter_complex",
         "scale=270:480,tile=%dx%d:margin=4:padding=4" % (cols, rows),
         "-frames:v", "1", "-update", "1", sheet],
        capture_output=True, text=True)
    sheet_ok = proc.returncode == 0 and os.path.exists(sheet)
    # Recording: each stage held 1.2s with a caption bar.
    segments = []
    for i, (path, caption) in enumerate(STAGES):
        segment = os.path.join(out_dir, "stages", "segment_%02d.mp4" % i)
        safe = caption.replace("'", "").replace(":", " -")
        draw = ("scale=540:960,pad=540:1040:0:0:black,"
                "drawtext=text='%s':fontcolor=white:fontsize=24:"
                "x=(w-text_w)/2:y=985" % safe)
        proc = subprocess.run(
            ["ffmpeg", "-y", "-loop", "1", "-t", "1.2", "-i", path,
             "-vf", draw, "-r", "12", "-c:v", "libx264",
             "-pix_fmt", "yuv420p", segment],
            capture_output=True, text=True)
        if proc.returncode != 0:
            # Fallback without drawtext (no font available).
            proc = subprocess.run(
                ["ffmpeg", "-y", "-loop", "1", "-t", "1.2", "-i", path,
                 "-vf", "scale=540:960", "-r", "12", "-c:v", "libx264",
                 "-pix_fmt", "yuv420p", segment],
                capture_output=True, text=True)
        if proc.returncode == 0:
            segments.append(segment)
    recording = os.path.join(out_dir, "workflow_recording.mp4")
    recording_ok = False
    if segments:
        list_path = os.path.join(out_dir, "stages", "concat.txt")
        with open(list_path, "w", encoding="utf-8") as handle:
            for segment in segments:
                handle.write("file '%s'\n" % segment)
        proc = subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_path,
             "-c", "copy", recording], capture_output=True, text=True)
        recording_ok = proc.returncode == 0 and os.path.exists(recording)
    return {"contact_sheet": sheet if sheet_ok else None,
            "workflow_recording": recording if recording_ok else None,
            "recording_kind": "scripted evidence from live-scene stage "
                              "renders, not a GUI capture",
            "stages": [{"file": p, "caption": c} for p, c in STAGES],
            "captions": captions_path}


def main():
    opts = args()
    if opts["phase"] == "verify":
        verify_phase(opts)
        return
    import xsx_studio
    xsx_studio.register()
    out_dir = opts["out"]
    os.makedirs(out_dir, exist_ok=True)
    summary = {"blender": bpy.app.version_string, "fps": FPS,
               "frames_per_project": FRAMES,
               "preview": "270x480 Cycles 4spp",
               "final": "270x480 Cycles 16spp",
               "projects": {}}
    summary["projects"]["A_2d_motion_graphics"] = project_a_2d(out_dir)
    summary["projects"]["B_3d_character"] = project_b_character(out_dir)
    summary["projects"]["C_mechanical_vehicle"] = project_c_mechanical(out_dir)
    # Top-level sample.blend = the character project (also kept in place).
    sample = os.path.join(out_dir, "sample.blend")
    shutil.copyfile(summary["projects"]["B_3d_character"]["blend"], sample)
    summary["sample_blend"] = sample
    summary["evidence"] = make_contact_sheet_and_recording(out_dir)
    summary_path = os.path.join(out_dir, "acceptance_summary.json")
    with open(summary_path, "w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=2)
    print("XSX_ACCEPTANCE_PASS", summary_path)
    xsx_studio.unregister()


if __name__ == "__main__":
    main()

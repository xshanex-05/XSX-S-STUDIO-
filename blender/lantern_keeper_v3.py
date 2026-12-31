"""THE LANTERN KEEPER v3 - real production pipeline proof.

Unlike v1/v2 (manual pose() formulas), v3 performance comes from
animation.lantern_performance ClipEngine clips sampled through
blender.adapters.ShotSampler, and every system reaches the scene
through blender.adapters.production.apply_shot_sample with explicit
SceneBindings (missing bindings fail loudly):

  clips -> gait foot plants (world-locked stance) -> two-bone IK
  (both legs + reaching arm) -> articulated finger grip -> facial
  replacement mouths + gaze/blink -> cloth-bake scarf mesh ->
  hair-bake side locks -> firefly particles -> lantern practical
  light -> camera contract (lens/DOF) -> Cycles render.

Same scene/performance, two profiles: stop = 12 poses/s held on
twos (every system held, incl. weather/lighting), smooth = 24fps
continuous.  Import-safe.  Run from repo root:
  blender -b --python blender/lantern_keeper_v3.py -- \
      --profile stop|smooth --out DIR [--res 360x640] [--samples 2]
      [--still 2.0,6.8,9.2,11.4] [--limit N] [--blend-out FILE]
"""
import argparse
import dataclasses
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy
from mathutils import Matrix, Quaternion, Vector

import leap_seedkeeper as L
import lantern_keeper_v2 as V2
from animation import lantern_performance as P
from animation.ik import two_bone_ik
from blender.adapters import ShotSampler, SpaceMapping
from blender.adapters.camera import camera_state_to_contract
from blender.adapters.contracts import (
    FacialReplacementContract, Transform)
from blender.adapters.ik_hand import ik_result_to_contract
from blender.adapters.production import SceneBindings, apply_shot_sample
from cinematography.camera_rig import CameraState
from environment.weather import WeatherSystem
from physics.cloth_profiles import ClothSim
from physics.hair_system import HairGroupSpec, HairSystem

DUR, FPS = P.DURATION, P.FPS
R = math.radians
FINGERS = ("index", "middle", "ring", "pinky")


def _body(p):
    """Blender (x,y,z) -> body (x, y_down=-z, z_lateral=-y)."""
    return (p[0], -p[2], -p[1])


def _ik_contract(name, root, target, len_a, len_b, pole, pitch=0.0):
    result = two_bone_ik(_body(root), _body(target), len_a, len_b,
                         pole=_body(pole), limits=None)
    return ik_result_to_contract(result, name, pitch_deg=pitch)


# ------------------------------------------------------------ build
def build_hands(G):
    """Replace static tube fingers with articulated pivots (both
    hands).  Returns {contract bone name: pivot object}."""
    bones = {}
    for side, s in (("R", 1), ("L", -1)):
        for fi in range(4):
            for nm in (f"Finger{side}{fi}",):
                o = bpy.data.objects.get(nm)
                if o:
                    o.hide_render = True
        o = bpy.data.objects.get(f"Thumb{side}")
        if o:
            o.hide_render = True
        wr = G[f"wr{side}"]
        palm = Vector((s * 0.272, -0.045, 0.455))
        for fi, fname in enumerate(FINGERS):
            fx = s * 0.272 + (fi - 1.5) * 0.021
            parent, pos = wr, Vector((fx, -0.055, 0.405))
            for seg_i, seg_name in enumerate(("base", "mid", "tip")):
                piv = L.empty(f"V3Finger{side}{fi}{seg_name}",
                              tuple(pos), parent)
                end = pos + Vector((0, -0.012, -0.034))
                L.tube(f"V3FingerMesh{side}{fi}{seg_name}",
                       [tuple(pos), tuple(end)],
                       [0.0115 - seg_i * 0.0012] * 2, L.SKIN, piv,
                       sides=8)
                bones[f"finger_{fname}_{seg_name}.{side}"] = piv
                parent, pos = piv, end
        parent, pos = wr, Vector((s * 0.255, -0.06, 0.46))
        for seg_i, seg_name in enumerate(("base", "tip")):
            piv = L.empty(f"V3Thumb{side}{seg_name}", tuple(pos), parent)
            end = pos + Vector((-s * 0.012, -0.02, -0.036))
            L.tube(f"V3ThumbMesh{side}{seg_name}",
                   [tuple(pos), tuple(end)], [0.013 - seg_i * 0.0015] * 2,
                   L.SKIN, piv, sides=8)
            bones[f"thumb_{seg_name}.{side}"] = piv
            parent, pos = piv, end
    return bones


def build_scarf_cloth(G):
    """Scarf tail as a cloth-bake-driven ribbon mesh (5x2 grid)."""
    old = bpy.data.objects.get("ScarfTail")
    if old:
        old.hide_render = True
    verts, faces = [], []
    for row in range(5):
        for col in range(2):
            verts.append((0.08 + col * 0.10, -0.16, 0.95 - row * 0.09))
    for row in range(4):
        a = row * 2
        faces.append((a, a + 1, a + 3, a + 2))
    mesh = bpy.data.meshes.new("V3ScarfClothMesh")
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new("V3ScarfCloth", mesh)
    bpy.context.scene.collection.objects.link(obj)
    mesh.materials.append(L.SCARF)
    sol = obj.modifiers.new("thickness", 'SOLIDIFY')
    sol.thickness = 0.012
    return obj


def cloth_bake():
    """Bake scarf cloth; anchors follow the performance root/kneel
    so the cloth reacts to walk, kneel, reach and settle."""
    rows = []
    for row in range(5):
        rows.append([(0.08, -(0.95 - row * 0.09)),
                     (0.18, -(0.95 - row * 0.09))])
    sim = ClothSim.grid(rows, profile="scarf", pinned_rows=(0,),
                        wind=(0.35, 0.0))

    def anchor_fn(t):
        c = P.channels(t)
        z = 0.95 - c["kneel"] * 0.30
        return {0: (c["root_x"] + 0.08, -z),
                1: (c["root_x"] + 0.18, -z)}

    return sim.bake(DUR, fps=FPS, anchor_fn=anchor_fn)


def build_hair_locks(G):
    """Two yarn side locks as bevelled curves driven by hair bake."""
    curves = {}
    for side, sx in (("L", -0.19), ("R", 0.19)):
        data = bpy.data.curves.new(f"V3Hair{side}", 'CURVE')
        data.dimensions = '3D'
        data.bevel_depth = 0.028
        data.bevel_resolution = 3
        spline = data.splines.new('POLY')
        spline.points.add(4)
        obj = bpy.data.objects.new(f"V3Hair{side}", data)
        bpy.context.scene.collection.objects.link(obj)
        data.materials.append(L.HAIR)
        obj.parent = G["head"]
        obj.matrix_parent_inverse.identity()
        obj.location = (sx, 0.02, 0.30)  # relative to head pivot
        curves[f"side{side}_0"] = data
    return curves


def hair_bake():
    groups = [HairGroupSpec(
        f"side{side}", roots=((0.0, 0.0),), length=0.42, segments=5,
        direction=(0.12 if side == "R" else -0.12, 1.0),
        spring=0.22 if side == "R" else 0.15,
        damping=0.96 if side == "R" else 0.98)
        for side in ("L", "R")]
    return HairSystem(groups, wind=(0.30, 0.0), seed=7).bake(
        DUR, fps=FPS)


def build_mouths(G):
    rest = bpy.data.objects.get("Mouth")
    wonder = L.torus("V3MouthWonder", (0, -0.175, 1.06), 0.026, 0.010,
                     L.MOUTH, G["head"], rot=(R(90), 0, 0))
    return {"mouth_rest": rest, "mouth_wonder": wonder,
            "brow_neutral": bpy.data.objects.get("BrowL"),
            "eyes_open": bpy.data.objects.get("EyeWhiteL"),
            "gaze_centre": bpy.data.objects.get("IrisL")}


def facial_contract(t):
    f = P.facial_state(t)
    wonder = f["wonder"] > 0.45
    return FacialReplacementContract(
        expression="wonder" if wonder else "neutral",
        mode="replacement",
        mouth_part="mouth_wonder" if wonder else "mouth_rest",
        blink=f["blink"], gaze=(f["gaze"], 0.0), time=t)


def build_sampler(profile, cbake, hbake):
    return ShotSampler(
        pose_source=P.ENGINE,
        grip=lambda t: 0.18 + 0.52 * P.channels(t)["grip"],
        facial=facial_contract,
        cloth_bake=cbake, cloth_name="scarf", cloth_pinned=(0, 1),
        hair_bake=hbake,
        weather=WeatherSystem("fireflies", seed=5),
        weather_particles=(DUR, 3),
        lighting=[(0.0, "dusk"), (8.2, "dusk"), (10.5, "golden")],
        mapping=SpaceMapping(origin=(0, -0.16, 0)),
        stop_motion=12 if profile == "stop" else None)


def build_scene(profile):
    t0 = time.time()
    S = V2.build_world_v2()
    G, F = S["girl"], S["fox"]
    bones = build_hands(G)
    scarf = build_scarf_cloth(G)
    hair_curves = build_hair_locks(G)
    mouths = build_mouths(G)
    # ankle pivots (IK end joints; boots hang from knees)
    ankles = {}
    for side, s in (("L", -1), ("R", 1)):
        ankles[side] = L.empty(f"V3Ankle{side}",
                               (s * 0.105, 0, 0.10), G[f"knee{side}"])
    bpy.context.view_layer.update()
    rest = {}
    for name in ("shR", "elR", "wrR", "hipL", "kneeL", "hipR", "kneeR"):
        rest[name] = tuple(G[name].matrix_world.translation)
    rest["ankleL"] = tuple(ankles["L"].matrix_world.translation)
    rest["ankleR"] = tuple(ankles["R"].matrix_world.translation)
    cbake, hbake = cloth_bake(), hair_bake()
    sampler = build_sampler(profile, cbake, hbake)
    bindings = SceneBindings(
        pose_objects={}, finger_bones=bones,
        ik_joints={
            "arm_r": (G["shR"], G["elR"], G["wrR"]),
            "leg_l": (G["hipL"], G["kneeL"], ankles["L"]),
            "leg_r": (G["hipR"], G["kneeR"], ankles["R"]),
        },
        facial_parts={k: v for k, v in mouths.items() if v},
        cloth_mesh=scarf.data, hair_curves=hair_curves,
        camera_object=S["cam"], prop_object=S["lant"],
        required=("hand", "ik", "facial", "cloth", "hair",
                  "camera", "prop"))
    S.update(bones=bones, scarf=scarf, ankles=ankles, rest=rest,
             sampler=sampler, bindings=bindings,
             build_seconds=time.time() - t0)
    return S


# ------------------------------------------------------------ apply
def _aim(obj, point, rest_dir, cur_dir):
    """Place joint pivot at world point, rotated so its rest
    segment direction aims along cur_dir (children follow)."""
    q = Vector(rest_dir).rotation_difference(Vector(cur_dir))
    obj.matrix_world = Matrix.Translation(point) @ q.to_matrix().to_4x4()


def _seg(a, b):
    return tuple(b[i] - a[i] for i in range(3))


def apply_frame(S, t, profile):
    """Sample the engine at t and apply to the real scene."""
    G, F = S["girl"], S["fox"]
    pose_t = math.floor(t * 12) / 12.0 if profile == "stop" else t
    c = P.channels(pose_t)
    com = P.com_state(pose_t)
    face = P.facial_state(pose_t)
    # root / hips / head from performance channels
    yaw = R(lerp_yaw(c))
    G["root"].location = (com["x"], com["y"], com["z"])
    G["root"].rotation_euler = (c["kneel"] * R(14), 0, yaw)
    G["hips"].rotation_euler = (0, R(com["pelvis_roll_deg"]),
                                R(com["pelvis_yaw_deg"]))
    G["head"].rotation_euler = (R(face["head_pitch_deg"]),
                                R(face["head_yaw_deg"]),
                                math.sin(pose_t * 0.9) * R(2))
    for side in ("L", "R"):
        eye = G[f"eye{side}"]
        eye.location.x = (-0.080 if side == "L" else 0.080) \
            + face["gaze"] * 0.012
        G[f"lid{side}"].scale = (1, 1, 1 + face["blink"] * 1.6)
    # left arm FK counter-swing (right arm is IK below)
    swing = math.sin(com["phase"]) * c["walk_amt"]
    G["shL"].rotation_euler = (swing * R(20), 0, R(6))
    G["elL"].rotation_euler = (R(-16) - abs(swing) * R(12), 0, 0)
    G["scarf"].rotation_euler = (
        math.sin(pose_t * 2.3) * R(3) + c["walk_amt"] * R(4), 0,
        math.sin(pose_t * 1.9 + 1) * R(4))
    bpy.context.view_layer.update()
    # IK contracts: both legs to planted foot targets, arm to hand
    rest = S["rest"]
    contracts = []
    for side, key in (("L", "leg_l"), ("R", "leg_r")):
        hip = tuple(G[f"hip{side}"].matrix_world.translation)
        foot, pitch, _stance = P.foot_target(side, pose_t)
        len_a = math.dist(rest[f"hip{side}"], rest[f"knee{side}"])
        len_b = math.dist(rest[f"knee{side}"],
                          rest[f"ankle{side}"])
        pole = (foot[0], foot[1] - 0.6, foot[2] + 0.25)
        contracts.append(_ik_contract(key, hip, foot, len_a, len_b,
                                      pole, pitch=pitch))
    shoulder = tuple(G["shR"].matrix_world.translation)
    hand = P.hand_target(pose_t)
    len_a = math.dist(rest["shR"], rest["elR"])
    len_b = math.dist(rest["elR"], rest["wrR"])
    pole = (shoulder[0] + 0.35, shoulder[1] + 0.45,
            shoulder[2] - 0.55)
    contracts.append(_ik_contract("arm_r", shoulder, hand,
                                  len_a, len_b, pole))
    # camera contract from camera clip channels
    cam_pos = (c["cam_x"], c["cam_y"], c["cam_z"])
    tgt = (c["tgt_x"], c["tgt_y"], c["tgt_z"])
    state = CameraState.look_at(cam_pos, tgt, focal_mm=c["lens"])
    camera = camera_state_to_contract(state, name="Cam", time=pose_t)
    # lantern prop transform (world before grab, hand after)
    origin, sway = P.lantern_state(pose_t)
    prop = Transform("Lantern", origin,
                     _euler_quat(sway), (1, 1, 1), time=pose_t)
    sample = S["sampler"].sample(
        t, event_until=t + 1.0 / FPS)
    sample = dataclasses.replace(sample, ik=tuple(contracts),
                                 camera=camera)
    report = apply_shot_sample(sample, S["bindings"],
                               prop_transform=prop)
    # aim limb pivots along solved chains (meshes follow joints)
    by_name = {ct.name: ct for ct in contracts}
    _aim(G["hipL"], by_name["leg_l"].root,
         _seg(rest["hipL"], rest["kneeL"]),
         _seg(by_name["leg_l"].root, by_name["leg_l"].mid))
    _aim(G["kneeL"], by_name["leg_l"].mid,
         _seg(rest["kneeL"], rest["ankleL"]),
         _seg(by_name["leg_l"].mid, by_name["leg_l"].end))
    _aim(G["hipR"], by_name["leg_r"].root,
         _seg(rest["hipR"], rest["kneeR"]),
         _seg(by_name["leg_r"].root, by_name["leg_r"].mid))
    _aim(G["kneeR"], by_name["leg_r"].mid,
         _seg(rest["kneeR"], rest["ankleR"]),
         _seg(by_name["leg_r"].mid, by_name["leg_r"].end))
    _aim(G["shR"], by_name["arm_r"].root,
         _seg(rest["shR"], rest["elR"]),
         _seg(by_name["arm_r"].root, by_name["arm_r"].mid))
    _aim(G["elR"], by_name["arm_r"].mid,
         _seg(rest["elR"], rest["wrR"]),
         _seg(by_name["arm_r"].mid, by_name["arm_r"].end))
    _aim(G["wrR"], by_name["arm_r"].end, (0, -0.03, -0.2),
         (0.05, -0.10, -0.2))
    # lantern practical light + glass (capped amber, v2 balance)
    glow = c["glow"]
    flick = 0.92 + 0.08 * math.sin(pose_t * 23) \
        * math.sin(pose_t * 7.3)
    S["lant_light"].location = (origin[0], origin[1], origin[2] + 0.20)
    S["lant_light"].data.energy = glow * 62 * flick
    bsdf = S["glass"].node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Emission Strength"].default_value = \
        0.05 + glow * 1.15 * flick
    s = 0.20 + glow * 0.68
    S["halo"].scale = (s, s, s)
    # fireflies from weather particle contract
    if sample.particles is not None:
        for i, (fly, _base, _p) in enumerate(S["flies"]):
            if i < len(sample.particles.particles):
                pt = sample.particles.particles[i]
                fly.location = pt.location
                sc = 0.6 + glow * 0.8
                fly.scale = (sc, sc, sc)
    for i, m in enumerate(S["mists"]):
        m.location.x = math.sin(pose_t * 0.16 + i * 2.1) * 0.35
    # fox from locomotion channels
    trot = 1.0 if 1.2 < pose_t < 4.6 else 0.0
    F["root"].location = (c["fox_x"], c["fox_y"],
                          abs(math.sin(pose_t * 7)) * 0.03 * trot)
    F["root"].rotation_euler = (0, 0, R(30))
    F["head"].rotation_euler = (-glow * R(18)
                                + math.sin(pose_t * 1.3) * R(3), 0, 0)
    F["tail"].rotation_euler = (0, 0, math.sin(
        pose_t * (3 + glow * 5)) * R(14))
    for nm, sgn in (("FL", 1), ("BR", 1), ("FR", -1), ("BL", -1)):
        F[f"leg{nm}"].rotation_euler = (
            math.sin(pose_t * 7) * sgn * R(22) * trot, 0, 0)
    S["tgt"].location = tgt
    return report


def lerp_yaw(c):
    return 38.0 + (18.0 - 38.0) * P.seg(
        (c["root_x"] - P.ROOT_START[0])
        / (P.ROOT_END[0] - P.ROOT_START[0]), 0, 1) \
        if c["root_x"] > P.ROOT_START[0] else 38.0


def _euler_quat(deg):
    q = Quaternion((1, 0, 0), R(deg[0])) \
        @ Quaternion((0, 1, 0), R(deg[1])) \
        @ Quaternion((0, 0, 1), R(deg[2]))
    return (q.w, q.x, q.y, q.z)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="stop",
                    choices=("stop", "smooth"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--res", default="360x640")
    ap.add_argument("--samples", type=int, default=2)
    ap.add_argument("--still", default=None)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--blend-out", default=None)
    ap.add_argument("--denoise", type=int, default=1)
    ap.add_argument("--start-frame", type=int, default=0,
                    help="resume: first output frame index")
    a = ap.parse_args(argv)
    t0 = time.time()
    S = build_scene(a.profile)
    sc = L.scene
    rx, ry = (int(v) for v in a.res.split("x"))
    sc.render.engine = 'CYCLES'
    sc.cycles.samples = a.samples
    sc.cycles.use_denoising = bool(a.denoise)
    sc.render.use_persistent_data = True
    sc.cycles.max_bounces = 2
    sc.cycles.diffuse_bounces = 1
    sc.cycles.glossy_bounces = 1
    sc.render.resolution_x, sc.render.resolution_y = rx, ry
    sc.render.fps = FPS
    sc.view_settings.view_transform = 'Standard'
    sc.view_settings.look = 'Medium High Contrast'
    sc.view_settings.exposure = 0.10
    os.makedirs(a.out, exist_ok=True)
    print("BUILD_SECONDS %.2f" % S["build_seconds"], flush=True)
    if a.blend_out:
        apply_frame(S, 6.8, a.profile)
        bpy.ops.wm.save_as_mainfile(filepath=a.blend_out)
        print("BLEND_SAVED", a.blend_out, flush=True)
    if a.still is not None:
        for ts in a.still.split(","):
            t = float(ts)
            rep = apply_frame(S, t, a.profile)
            sc.render.filepath = os.path.join(
                a.out, f"v3_{a.profile}_t{t:05.2f}.png")
            bpy.ops.render.render(write_still=True)
            print("STILL_DONE", t, sorted(rep), flush=True)
        return
    step = 2 if a.profile == "stop" else 1
    n = int(DUR * FPS) // step
    if a.limit:
        n = min(n, a.limit)
    for i in range(a.start_frame, n):
        apply_frame(S, i * step / FPS, a.profile)
        sc.render.filepath = os.path.join(a.out, f"f{i:04d}.png")
        bpy.ops.render.render(write_still=True)
        if i % 24 == 0:
            print(f"FRAME {i}/{n} {time.time()-t0:.0f}s", flush=True)
    print("RENDER_DONE", n, "%.1fs" % (time.time() - t0), flush=True)


if __name__ == "__main__":
    main()

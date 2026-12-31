"""THE CLOCKWORK GARDEN - performance data (pure python, no bpy).

A brass robot gardener carries a seed pod into a dawn greenhouse,
plants it, grips a pump crank and turns it (hand locked to the
handle, water flows), a flower blooms, and the robot celebrates.

Acting is authored as layered ClipEngine clips (locomotion /
upper / face / camera) with prop events; deterministic helpers
derive gait foot plants (world-locked stance), hand targets, prop
states, crank angle, water flow, flower growth and gaze/blink.
Everything is a pure function of time: scrub-safe, no hidden state.
Coordinates are Blender world space: x right, y away from camera,
z up, ground z=0.
"""
from __future__ import annotations

import math

from animation.clip_engine import Clip, ClipEngine, ClipInstance, Marker, Track
from animation.curves import clamp01, smootherstep

DURATION = 16.0
FPS = 24

ROOT_START = (-1.75, -0.55)
ROOT_HOME = (-0.30, -0.30)      # working spot between pump/planter
ROOT_BACK = (-0.42, -0.62)      # reaction step-back
WALK_T0, WALK_T1 = 0.7, 4.4
STEP_DT = 0.42

POD_REST = (0.40, 0.02, 0.60)   # planted in planter soil
POD_RELEASE_T = 7.15
CRANK_CENTER = (-0.86, -0.02, 0.82)
CRANK_RADIUS = 0.17
CRANK_GRAB_T, CRANK_RELEASE_T = 8.55, 11.9
CRANK_TURNS = 3.0
SPOUT = (-0.30, 0.30, 1.28)     # water outlet above planter
SOIL_HIT = (0.42, 0.10, 0.56)

# arm segment lengths (must match blender/clockwork_garden.py rig)
UPPER_ARM, FOREARM = 0.32, 0.30
THIGH, SHIN = 0.36, 0.36
SHOULDER_Z, HIP_Z = 1.02, 0.66
SHOULDER_DX, HIP_DX = 0.30, 0.15


def _t(channel, keys):
    return Track(channel, [(float(a), float(b), "smooth")
                           for a, b in keys])


def build_engine():
    loco = Clip("enter_walk", duration=DURATION, tracks=[
        _t("root_x", [(0, ROOT_START[0]), (WALK_T0, ROOT_START[0]),
                      (WALK_T1, ROOT_HOME[0]), (12.6, ROOT_HOME[0]),
                      (13.4, ROOT_BACK[0]), (16, ROOT_BACK[0])]),
        _t("root_y", [(0, ROOT_START[1]), (WALK_T0, ROOT_START[1]),
                      (WALK_T1, ROOT_HOME[1]), (12.6, ROOT_HOME[1]),
                      (13.4, ROOT_BACK[1]), (16, ROOT_BACK[1])]),
        _t("walk_amt", [(0, 0), (WALK_T0, 0), (1.0, 1), (4.1, 1),
                        (WALK_T1, 0), (12.6, 0), (12.9, 0.7),
                        (13.4, 0), (16, 0)]),
        _t("yaw_deg", [(0, 52), (4.4, 30), (5.6, 12), (8.2, -14),
                       (11.9, -8), (13.4, 6), (16, 4)]),
    ])
    upper = Clip("plant_crank_bloom", duration=DURATION, tracks=[
        _t("gaze", [(0, 0.4), (4.4, 0.4), (5.0, 1), (7.4, 1),
                    (8.2, -1), (11.9, -0.6), (12.8, 1), (16, 0.8)]),
        _t("head_follow", [(0, 0), (4.7, 0), (5.5, 1), (7.6, 1),
                           (8.4, -1), (12.0, -0.5), (13.0, 1),
                           (16, 0.9)]),
        _t("crouch", [(0, 0), (5.2, 0), (6.2, 1), (7.3, 1),
                      (8.1, 0.25), (11.9, 0.25), (12.7, 0),
                      (13.2, 0.35), (13.9, 0), (16, 0)]),
        _t("lean_deg", [(0, 4), (4.4, 4), (5.4, 10), (6.4, 24),
                        (7.3, 24), (8.2, 8), (11.9, 10),
                        (12.8, -4), (14.2, -6), (16, -3)]),
        # grip: carries pod, opens at release, grips crank, opens
        _t("grip", [(0, 0.85), (6.9, 0.85), (7.15, 0.15),
                    (7.7, 0.2), (8.55, 0.9), (11.9, 0.9),
                    (12.4, 0.25), (14.0, 0.1), (16, 0.1)]),
        _t("flow", [(0, 0), (8.9, 0), (9.5, 1), (11.6, 1),
                    (12.3, 0), (16, 0)]),
        _t("sprout", [(0, 0), (10.2, 0), (12.6, 1), (16, 1)]),
        _t("bloom", [(0, 0), (12.4, 0), (14.2, 1), (16, 1)]),
        _t("celebrate", [(0, 0), (13.6, 0), (14.4, 1), (15.4, 1),
                         (16, 0.85)]),
        _t("sun", [(0, 0.25), (9.0, 0.45), (13.0, 0.8),
                   (16, 1.0)]),
    ], events=[
        Marker(POD_RELEASE_T, "prop_release",
               {"prop": "pod", "side": "R",
                "prop_center": POD_REST, "prop_radius": 0.09}),
        Marker(CRANK_GRAB_T, "prop_grab",
               {"prop": "crank", "side": "L",
                "prop_center": CRANK_CENTER, "prop_radius": 0.035}),
        Marker(CRANK_RELEASE_T, "prop_release",
               {"prop": "crank", "side": "L",
                "prop_center": CRANK_CENTER, "prop_radius": 0.035}),
    ], markers=[Marker(4.4, "arrive"), Marker(5.0, "notice"),
                Marker(7.15, "planted"), Marker(9.5, "water"),
                Marker(12.8, "bloom_notice"),
                Marker(14.4, "hero")])
    face = Clip("face", duration=DURATION, tracks=[
        _t("wonder", [(0, 0), (12.6, 0), (13.4, 1), (16, 0.9)]),
        _t("breath", [(0, 0), (4, 1), (8, 0), (12, 1), (16, 0)]),
    ])
    camera = Clip("camera", duration=DURATION, tracks=[
        _t("cam_x", [(0, -0.9), (4.4, -0.35), (7.2, 0.15),
                     (10.0, -0.95), (13.0, -0.05), (16, -0.05)]),
        _t("cam_y", [(0, -6.6), (4.4, -5.2), (7.2, -3.7),
                     (10.0, -4.3), (13.0, -3.9), (16, -5.7)]),
        _t("cam_z", [(0, 2.2), (4.4, 1.7), (7.2, 1.25),
                     (10.0, 1.35), (13.0, 1.45), (16, 1.9)]),
        _t("tgt_x", [(0, -0.9), (4.4, -0.1), (7.2, 0.0),
                     (10.0, -0.45), (13.0, -0.05), (16, 0.0)]),
        _t("tgt_y", [(0, 0.2), (16, 0.0)]),
        _t("tgt_z", [(0, 0.9), (7.2, 0.72), (10.0, 0.85),
                     (13.0, 0.95), (16, 0.92)]),
        _t("lens", [(0, 40), (7.2, 52), (10.0, 50), (13.0, 54),
                    (16, 44)]),
    ])
    engine = ClipEngine()
    engine.add(ClipInstance(loco), layer_name="locomotion")
    engine.add(ClipInstance(upper), layer_name="upper")
    engine.add(ClipInstance(face), layer_name="face")
    engine.add(ClipInstance(camera), layer_name="camera")
    return engine


ENGINE = build_engine()


def channels(t):
    return ENGINE.sample(max(0.0, min(DURATION, float(t))))


def seg(t, a, b):
    return smootherstep(clamp01((t - a) / (b - a)))


def lerp(a, b, f):
    return a + (b - a) * f


def lerp3(a, b, f):
    return tuple(lerp(a[i], b[i], f) for i in range(3))


HEADING = math.atan2(ROOT_HOME[1] - ROOT_START[1],
                     ROOT_HOME[0] - ROOT_START[0])


def _root_at(t):
    c = channels(t)
    return c["root_x"], c["root_y"]


def _plant(side, plant_time):
    rx, ry = _root_at(plant_time)
    lat = 0.13 if side == "R" else -0.13
    fx, fy = math.cos(HEADING), math.sin(HEADING)
    px, py = -fy, fx
    return (rx + fx * 0.17 + px * lat, ry + fy * 0.17 + py * lat)


def foot_target(side, t):
    """World ankle target + pitch + stance flag (foot-locked)."""
    first = WALK_T0 if side == "R" else WALK_T0 + STEP_DT
    if t <= WALK_T0:
        p = _plant(side, first)
        return (p[0], p[1], 0.09), 0.0, True
    if t >= WALK_T1:
        last = first
        while last + 2 * STEP_DT <= WALK_T1:
            last += 2 * STEP_DT
        p = _plant(side, last)
        pos, pitch = (p[0], p[1], 0.09), 0.0
        # reaction step-back: both feet shuffle to ROOT_BACK stance
        back = seg(t, 12.6, 13.4)
        if back > 0:
            lat = 0.15 if side == "R" else -0.15
            target = (ROOT_BACK[0] + lat, ROOT_BACK[1] + 0.05, 0.09)
            hop = math.sin(back * math.pi) * 0.05
            pos = lerp3(pos, target, back)
            pos = (pos[0], pos[1], pos[2] + hop)
            pitch = math.sin(back * math.pi) * -12.0
        return pos, pitch, back == 0.0 or back == 1.0
    k = int((t - first) // (2 * STEP_DT))
    plant_t = first + max(k, 0) * 2 * STEP_DT
    swing_start = plant_t + STEP_DT
    if t < swing_start or plant_t + 2 * STEP_DT > WALK_T1 + 0.01:
        p = _plant(side, plant_t)
        u = clamp01((t - plant_t) / STEP_DT)
        pitch = (lerp(-13.0, 17.0, smootherstep(u)) if u > 0.55
                 else lerp(-13.0, 0.0, smootherstep(u / 0.55)))
        return (p[0], p[1], 0.09), pitch, True
    a = _plant(side, plant_t)
    b = _plant(side, plant_t + 2 * STEP_DT)
    u = clamp01((t - swing_start) / STEP_DT)
    e = smootherstep(u)
    pos = (lerp(a[0], b[0], e), lerp(a[1], b[1], e),
           0.09 + math.sin(u * math.pi) * 0.14)
    return pos, lerp(17.0, -13.0, e), False


def com_state(t):
    c = channels(t)
    walk = c["walk_amt"]
    phase = (t - WALK_T0) / (2 * STEP_DT) * 2 * math.pi
    sway = math.sin(phase) * 0.04 * walk
    bob = abs(math.cos(phase)) * 0.03 * walk
    crouch = c["crouch"]
    hop = c["celebrate"] * max(0.0, math.sin((t - 14.0) * 5.2)) \
        * 0.035 if t > 14.0 else 0.0
    return {
        "x": c["root_x"] + sway * -math.sin(HEADING),
        "y": c["root_y"] + sway * math.cos(HEADING),
        "z": bob - crouch * 0.20 + hop,
        "phase": phase,
        "pelvis_yaw_deg": math.sin(phase) * 7.0 * walk,
        "pelvis_roll_deg": math.sin(phase) * 4.5 * walk,
        "shoulder_yaw_deg": -math.sin(phase) * 6.0 * walk,
    }


def crank_angle(t):
    """Crank rotation (rad); eased start/stop, 3 full turns."""
    if t <= CRANK_GRAB_T:
        return -0.6
    if t >= CRANK_RELEASE_T:
        return -0.6 + CRANK_TURNS * 2 * math.pi
    u = (t - CRANK_GRAB_T) / (CRANK_RELEASE_T - CRANK_GRAB_T)
    # ease in/out but keep turning: smootherstep on total angle
    e = u * u * (3 - 2 * u)
    return -0.6 + e * CRANK_TURNS * 2 * math.pi


def crank_handle(t):
    a = crank_angle(t)
    return (CRANK_CENTER[0] + math.cos(a) * CRANK_RADIUS,
            CRANK_CENTER[1] - 0.13,
            CRANK_CENTER[2] + math.sin(a) * CRANK_RADIUS)


def _shoulder(side, t):
    c = channels(t)
    com = com_state(t)
    dx = SHOULDER_DX if side == "R" else -SHOULDER_DX
    return (com["x"] + dx, c["root_y"] - 0.02,
            SHOULDER_Z + com["z"])


def hand_target(side, t):
    """World wrist target. R (screen right) carries/plants pod then
    celebrates; L (screen left) swings, grips crank, celebrates."""
    c = channels(t)
    com = com_state(t)
    rx, ry = c["root_x"], c["root_y"]
    walk = c["walk_amt"]
    swing = math.sin(com["phase"]) * walk
    if side == "R":
        carry = (rx + 0.34, ry - 0.30, 0.78 + com["z"]
                 + math.sin(com["phase"] * 2) * 0.012 * walk)
        plant = (POD_REST[0] - 0.02, POD_REST[1] - 0.10,
                 POD_REST[2] + 0.13)
        retreat = (rx + 0.42, ry - 0.34, 0.72)
        hero = (rx + 0.52, ry - 0.28, 1.52 + com["z"])
        if t < 5.6:
            return carry
        if t < POD_RELEASE_T:
            return lerp3(carry, plant, seg(t, 5.6, POD_RELEASE_T))
        if t < 8.2:
            return lerp3(plant, retreat, seg(t, 7.3, 8.2))
        if t < 13.6:
            idle = (rx + 0.44, ry - 0.30,
                    0.70 + math.sin(t * 1.7) * 0.015)
            return lerp3(retreat, idle, seg(t, 8.2, 9.0))
        return lerp3((rx + 0.44, ry - 0.30, 0.70), hero,
                     seg(t, 13.6, 14.4))
    # L hand
    swing_pos = (rx - 0.40, ry - 0.18 - swing * 0.16,
                 0.68 + com["z"] + abs(swing) * 0.03)
    handle = crank_handle(t)
    hero = (rx - 0.52, ry - 0.28, 1.52 + com["z"])
    if t < 7.8:
        return swing_pos
    if t < CRANK_GRAB_T:
        return lerp3(swing_pos, crank_handle(CRANK_GRAB_T),
                     seg(t, 7.8, CRANK_GRAB_T))
    if t <= CRANK_RELEASE_T:
        return handle                     # locked to handle
    if t < 13.6:
        idle = (rx - 0.44, ry - 0.30,
                0.70 + math.sin(t * 1.7 + 2) * 0.015)
        return lerp3(crank_handle(CRANK_RELEASE_T), idle,
                     seg(t, CRANK_RELEASE_T, 12.6))
    return lerp3((rx - 0.44, ry - 0.30, 0.70), hero,
                 seg(t, 13.6, 14.4))


def pod_state(t):
    """Pod origin: carried under R hand, planted after release.
    At release the carried position equals POD_REST (no jump)."""
    if t >= POD_RELEASE_T:
        settle = seg(t, POD_RELEASE_T, POD_RELEASE_T + 0.35)
        return (POD_REST[0], POD_REST[1],
                POD_REST[2] - math.sin(settle * math.pi) * 0.012)
    hand = hand_target("R", t)
    carried = (hand[0] + 0.02, hand[1] + 0.10, hand[2] - 0.13)
    if t > 6.4:   # blend exactly into rest so release has no pop
        carried = lerp3(carried, POD_REST, seg(t, 6.4, POD_RELEASE_T))
    return carried


def facial_state(t):
    c = channels(t)
    # deterministic non-periodic blink schedule
    blink = 0.0
    for bt in (1.9, 4.05, 6.3, 8.9, 11.2, 13.05, 15.1):
        d = abs(t - bt)
        if d < 0.09:
            blink = max(blink, 1.0 - d / 0.09)
    return {
        "gaze": c["gaze"],
        "head_yaw_deg": c["head_follow"] * 26.0,
        "head_pitch_deg": (c["crouch"] * 16.0
                           - c["wonder"] * 12.0
                           + c["celebrate"] * -6.0),
        "blink": blink,
        "wonder": c["wonder"],
        "eye_scale": 1.0 + c["wonder"] * 0.35,
    }


def flower_state(t):
    c = channels(t)
    return {"sprout": c["sprout"], "bloom": c["bloom"],
            "flow": c["flow"], "sun": c["sun"],
            "celebrate": c["celebrate"]}


def butterfly_state(t):
    """Enters after bloom, circles flower, lands on petal."""
    if t < 13.2:
        return (2.2, 1.2, 1.9), 0.0
    u = seg(t, 13.2, 15.2)
    ang = (t - 13.2) * 2.6
    cx = lerp(2.2, POD_REST[0] + 0.16, u)
    cy = lerp(1.2, POD_REST[1] - 0.05, u)
    cz = lerp(1.9, 1.42, u)
    r = (1 - u) * 0.35
    pos = (cx + math.cos(ang) * r, cy + math.sin(ang) * r * 0.6,
           cz + math.sin(t * 3.1) * 0.04 * (1 - u))
    flap = math.sin(t * (26 if u < 1 else 6)) * (0.9 if u < 1 else 0.35)
    return pos, flap


def validation_frame(t):
    """Plain-data frame for animation.validation checks."""
    c = channels(t)
    frame = {"time": t, "root": (c["root_x"], c["root_y"],
                                 com_state(t)["z"]),
             "feet": {}, "hands": {}, "grip": c["grip"]}
    for side in ("L", "R"):
        pos, pitch, stance = foot_target(side, t)
        frame["feet"][side] = {"pos": pos, "pitch": pitch,
                               "stance": stance}
        frame["hands"][side] = hand_target(side, t)
    frame["pod"] = pod_state(t)
    frame["crank_handle"] = crank_handle(t)
    frame["crank_angle"] = crank_angle(t)
    frame["camera"] = (c["cam_x"], c["cam_y"], c["cam_z"])
    frame["sun"] = c["sun"]
    return frame

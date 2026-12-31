"""Lantern Keeper v3 performance data (pure python, no bpy).

The acting is authored as reusable ClipEngine clips (locomotion /
upper-body / face / camera layers with blend envelopes and a
prop_grab event), not as per-frame formulas inside a Blender
script.  Deterministic helper functions derive gait foot plants
(world-locked stance feet), hand/lantern trajectories, gaze/blink
and fox motion from the sampled channels.  Everything is a pure
function of time: sampling frame 100, then 10, then 100 again
returns identical data (scrub-safe, no hidden state).
"""
from __future__ import annotations

import math
import random

from animation.clip_engine import Clip, ClipEngine, ClipInstance, Marker, Track
from animation.curves import clamp01, smootherstep

DURATION = 12.0
FPS = 24
LANTERN_REST = (0.62, -0.28, 0.16)          # lantern empty origin
HANDLE_REST = (0.62, -0.28, 0.60)           # grip point on handle
GRAB_T = 7.0
ROOT_START = (-1.45, -0.75)
ROOT_END = (0.05, -0.30)


def _t(channel, keys):
    return Track(channel, [(float(a), float(b), "smooth") for a, b in keys])


def build_engine():
    """ClipEngine with layered clips; same data drives stop+smooth."""
    loco = Clip("enter_walk", duration=DURATION, tracks=[
        _t("root_x", [(0, ROOT_START[0]), (0.8, ROOT_START[0]),
                      (4.2, ROOT_END[0]), (12, ROOT_END[0])]),
        _t("root_y", [(0, ROOT_START[1]), (0.8, ROOT_START[1]),
                      (4.2, ROOT_END[1]), (12, ROOT_END[1])]),
        _t("walk_amt", [(0, 0), (0.8, 0), (1.1, 1), (3.9, 1),
                        (4.2, 0), (12, 0)]),
        _t("fox_x", [(0, -1.9), (1.2, -1.9), (4.6, -0.55), (12, -0.55)]),
        _t("fox_y", [(0, -1.05), (1.2, -1.05), (4.6, -0.62), (12, -0.62)]),
    ])
    upper = Clip("notice_kneel_reach_hero", duration=DURATION, tracks=[
        _t("gaze", [(0, 0), (4.2, 0), (4.7, 1), (12, 1)]),
        _t("head_follow", [(0, 0), (4.5, 0), (5.2, 1), (12, 1)]),
        _t("kneel", [(0, 0), (5.2, 0), (6.4, 1), (7.4, 1),
                     (8.6, 0), (12, 0)]),
        _t("reach", [(0, 0), (5.8, 0), (7.0, 1), (12, 1)]),
        _t("grip", [(0, 0.15), (6.6, 0.15), (7.0, 0.55),
                    (7.35, 1.0), (12, 1.0)]),
        _t("lift", [(0, 0), (7.2, 0), (8.6, 1), (12, 1)]),
        _t("raise_amt", [(0, 0), (10.0, 0), (11.2, 1), (12, 1)]),
        _t("glow", [(0, 0), (8.2, 0), (9.8, 1), (12, 1)]),
    ], events=[Marker(GRAB_T, "prop_grab",
                      {"prop": "lantern", "side": "R",
                       "prop_center": HANDLE_REST,
                       "prop_radius": 0.062})],
        markers=[Marker(4.2, "notice"), Marker(6.4, "kneel_settle"),
                 Marker(8.6, "lifted"), Marker(11.2, "hero_settle")])
    face = Clip("face", duration=DURATION, tracks=[
        _t("wonder", [(0, 0), (8.6, 0), (9.6, 1), (12, 0.85)]),
        _t("breath", [(0, 0), (3, 1), (6, 0), (9, 1), (12, 0)]),
    ])
    camera = Clip("camera", duration=DURATION, tracks=[
        _t("cam_x", [(0, -0.55), (4.2, -0.4), (7.2, 0.75),
                     (9.6, 0.45), (12, 0.05)]),
        _t("cam_y", [(0, -5.6), (4.2, -4.3), (7.2, -3.05),
                     (9.6, -2.5), (12, -3.95)]),
        _t("cam_z", [(0, 1.9), (4.2, 1.55), (7.2, 1.2),
                     (9.6, 1.35), (12, 1.79)]),
        _t("tgt_x", [(0, -0.75), (4.2, -0.1), (7.2, 0.35),
                     (9.6, 0.30), (12, 0.06)]),
        _t("tgt_y", [(0, 0.3), (4.2, -0.2), (7.2, -0.35),
                     (9.6, -0.35), (12, -0.3)]),
        _t("tgt_z", [(0, 0.85), (4.2, 0.8), (7.2, 0.62),
                     (9.6, 0.95), (12, 0.9)]),
        _t("lens", [(0, 42), (7.2, 50), (9.6, 55), (12, 46)]),
    ])
    engine = ClipEngine()
    engine.add(ClipInstance(loco), layer_name="locomotion")
    engine.add(ClipInstance(upper), layer_name="upper")
    engine.add(ClipInstance(face), layer_name="face")
    engine.add(ClipInstance(camera), layer_name="camera")
    return engine


ENGINE = build_engine()


def channels(t):
    """Sampled scalar channels at time t (clamped to the shot)."""
    return ENGINE.sample(max(0.0, min(DURATION, float(t))))


def seg(t, a, b):
    return smootherstep(clamp01((t - a) / (b - a)))


def lerp(a, b, f):
    return a + (b - a) * f


def lerp3(a, b, f):
    return tuple(lerp(a[i], b[i], f) for i in range(3))


# ------------------------------------------------------------ gait
# Alternating plants every 0.4s during the walk.  A stance foot's
# world target is its plant point and does not move while the body
# travels over it (foot lock); the swing foot arcs to its next
# plant with heel-strike pitch at landing and toe-off pitch at lift.
STEP_DT = 0.4
WALK_T0, WALK_T1 = 0.8, 4.2
HEADING = math.atan2(ROOT_END[1] - ROOT_START[1],
                     ROOT_END[0] - ROOT_START[0])


def _root_at(t):
    c = channels(t)
    return c["root_x"], c["root_y"]


def _plant(side, plant_time):
    rx, ry = _root_at(plant_time)
    lat = 0.10 if side == "L" else -0.10
    # lateral is perpendicular to heading; forward offset puts the
    # plant ahead of the body at strike time
    fx, fy = math.cos(HEADING), math.sin(HEADING)
    px, py = -fy, fx
    return (rx + fx * 0.16 + px * lat, ry + fy * 0.16 + py * lat)


def foot_target(side, t):
    """World ankle target (x, y, z) + pitch_deg for one foot.

    Before/after the walk both feet stand at their final plants;
    kneel blends the right ankle back (toe kneel) and keeps the
    left foot planted forward as support.
    """
    c = channels(t)
    # plant schedule: R strikes at 0.8, L at 1.2, alternating
    first = 0.8 if side == "R" else 1.2
    if t <= WALK_T0:
        p = _plant(side, first)
        pos, pitch, stance = (p[0], p[1], 0.07), 0.0, True
    elif t >= WALK_T1:
        last = first
        while last + 0.8 <= WALK_T1:
            last += 0.8
        p = _plant(side, last)
        pos, pitch, stance = (p[0], p[1], 0.07), 0.0, True
    else:
        # find current stance plant and next plant for this foot
        k = int((t - first) // 0.8)
        plant_t = first + max(k, 0) * 0.8
        swing_start = plant_t + STEP_DT
        if t < swing_start or plant_t + 0.8 > WALK_T1 + 0.01:
            p = _plant(side, plant_t)
            # heel-to-toe roll through stance: heel strike pitch
            # settles flat, then toe-off pitch before lift
            u = clamp01((t - plant_t) / STEP_DT)
            pitch = lerp(-14.0, 18.0, smootherstep(u)) if u > 0.55 \
                else lerp(-14.0, 0.0, smootherstep(u / 0.55))
            pos, stance = (p[0], p[1], 0.07), True
        else:
            a = _plant(side, plant_t)
            b = _plant(side, plant_t + 0.8)
            u = clamp01((t - swing_start) / STEP_DT)
            e = smootherstep(u)
            pos = (lerp(a[0], b[0], e), lerp(a[1], b[1], e),
                   0.07 + math.sin(u * math.pi) * 0.13)
            pitch = lerp(18.0, -14.0, e)   # toe-off -> heel strike
            stance = False
    kneel = c["kneel"]
    if kneel > 0:
        rx, ry = c["root_x"], c["root_y"]
        if side == "R":      # kneeling leg: ankle back, toe down
            target = (rx - 0.05, ry + 0.34, 0.10)
            pitch = lerp(pitch, 55.0, kneel)
        else:                # support leg: foot forward, flat
            target = (rx + 0.16, ry - 0.22, 0.07)
            pitch = lerp(pitch, 0.0, kneel)
        pos = lerp3(pos, target, kneel)
        stance = True
    return pos, pitch, stance


def com_state(t):
    """Centre of mass + pelvis/shoulder counter-rotation."""
    c = channels(t)
    walk = c["walk_amt"]
    phase = (t - WALK_T0) / (2 * STEP_DT) * 2 * math.pi
    sway = math.sin(phase) * 0.035 * walk
    bob = abs(math.cos(phase)) * 0.028 * walk
    kneel = c["kneel"]
    return {
        "x": c["root_x"] + sway * -math.sin(HEADING),
        "y": c["root_y"] + sway * math.cos(HEADING),
        "z": bob - kneel * 0.30 + math.sin(t * 1.7) * 0.006,
        "pelvis_yaw_deg": math.sin(phase) * 6.0 * walk,
        "pelvis_roll_deg": math.sin(phase) * 4.0 * walk,
        "shoulder_yaw_deg": -math.sin(phase) * 5.0 * walk
        + c["head_follow"] * -6.0,
        "phase": phase,
    }


def hand_target(t):
    """Right wrist world target: swing -> reach handle -> lift/hero.

    At GRAB_T the target equals HANDLE_REST exactly, so switching
    the lantern from world to hand attachment has no jump.
    """
    c = channels(t)
    rx, ry = c["root_x"], c["root_y"]
    com = com_state(t)
    swing = math.sin(com["phase"]) * 0.16 * c["walk_amt"]
    rest = (rx + 0.30 + swing * 0.4, ry - 0.10 - swing, 0.52 + com["z"])
    # within arm reach of the shoulder (IK must not clamp: the
    # lantern hangs from the hand target, so an unreachable target
    # would leave the prop floating above the fingers)
    lift_pos = (rx + 0.38, ry - 0.20, 1.02)
    hero_pos = (rx + 0.28, ry - 0.08, 1.38)
    pos = lerp3(rest, HANDLE_REST, c["reach"])
    pos = lerp3(pos, lift_pos, c["lift"])
    pos = lerp3(pos, hero_pos, c["raise_amt"])
    return pos


def lantern_state(t):
    """Lantern origin + sway; attached to hand after the grab."""
    c = channels(t)
    if t < GRAB_T:
        return LANTERN_REST, (0.0, 0.0, 0.0)
    hand = hand_target(t)
    origin = (hand[0], hand[1], hand[2] - (HANDLE_REST[2]
                                           - LANTERN_REST[2]))
    sway = (math.sin(t * 2.0) * 3.0 * c["lift"],
            0.0, math.sin(t * 1.6) * 4.0 * c["lift"])
    return origin, sway


# deterministic non-periodic blinks (seeded intervals 2.2-4.1s)
def _blink_times():
    rnd = random.Random(20261231)
    times, t = [], 1.4
    while t < DURATION:
        times.append(t)
        t += rnd.uniform(2.2, 4.1)
    return tuple(times)


BLINKS = _blink_times()


def blink_amount(t):
    for b in BLINKS:
        if abs(t - b) < 0.09:
            return 1.0 - abs(t - b) / 0.09
    return 0.0


def facial_state(t):
    c = channels(t)
    return {
        "gaze": c["gaze"], "head_follow": c["head_follow"],
        "wonder": c["wonder"], "blink": blink_amount(t),
        "breath": c["breath"],
        "head_pitch_deg": lerp(0.0, 20.0, c["head_follow"])
        - c["raise_amt"] * 16.0,
        "head_yaw_deg": lerp(0.0, -14.0, c["head_follow"]),
    }

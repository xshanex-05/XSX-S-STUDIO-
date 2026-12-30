"""Story configurations: The Last Tick (B) and Wind Above the
City (C).  Each story is data (cast, shots, tracks) plus a
frame-state function composed from production.kit / sets /
cast.  No story copies a demo script; both run through the
same production.render pipeline.
"""
from __future__ import annotations

import math

import numpy as np

from character.body3d import BodyPose, assemble_character
from production import sets
from production.cast import ARUN, MINA, NILA, OLD_TAM
from production.kit import (Shot, Track, VecTrack, clamp, face_at,
                            grade_golden, grade_warm,
                            gradient_bg, hand_anchor, lerp, place,
                            pose_at, pulse, smoother,
                            transform_point)
from production.render import SIZE, StoryConfig
from production.score import render_story_b, render_story_c
from rendering.grade import character_shadow_meshes
from rendering.mesh_renderer import LightRig

# ------------------------------------------------------------ actor helper


_BG_CACHE = {}


def _bg(key, *args, **kwargs):
    if key not in _BG_CACHE:
        _BG_CACHE[key] = gradient_bg(SIZE, *args, **kwargs)
    return _BG_CACHE[key]


def actor(spec, pose_tracks, face_keys, pos_track, yaw_track, t,
          hand_detail=0.4, extra_pose=None):
    """Assemble + place one character; return (meshes, anchors)
    with anchors = {side: world palm point} for prop parenting."""
    pose = pose_at(pose_tracks, t,
                   base=BodyPose(hand_detail=hand_detail))
    if extra_pose is not None:
        extra_pose(pose, t)
    local = assemble_character(spec.params, spec.wardrobe,
                               face_at(face_keys, t), pose)
    pos = pos_track(t)
    yaw = yaw_track(t)
    anchors = {side: transform_point(hand_anchor(local, side),
                                     yaw=yaw, offset=pos,
                                     scale=spec.scale)
               for side in (-1, 1)}
    meshes = place(local, yaw=yaw, offset=pos, scale=spec.scale)
    meshes += character_shadow_meshes(pos[0], pos[2],
                                      height=4.4 * spec.scale)
    return meshes, anchors


def blend_point(a, b, k, arc=0.12):
    p = np.asarray(a, float) * (1 - k) + np.asarray(b, float) * k
    p[1] += arc * math.sin(math.pi * clamp(k))
    return p


def prop_path(t, segments):
    """segments: [(t0, t1, point_fn_a, point_fn_b)] evaluated in
    order; outside segments the last reached point holds.
    point_fn are callables t -> world point (anchors/bench)."""
    current = segments[0][2](t)
    for t0, t1, fa, fb in segments:
        if t < t0:
            return current
        if t <= t1:
            return blend_point(fa(t), fb(t), smoother(t0, t1, t))
        current = fb(t)
    return current


# ============================================================ STORY B
# The Last Tick: warm clockmaker workshop, morning.

BENCH_WATCH = np.array([0.18, 2.66, -0.38])
BENCH_REPAIR = np.array([-0.72, 2.66, -0.72])

B_RIG = LightRig(
    key_dir=(0.72, 0.55, 0.48), key_col=(1.16, 0.93, 0.68),
    key_gain=1.02, rim_dir=(-0.62, 0.42, -0.58),
    rim_col=(1.02, 0.76, 0.50), rim_gain=0.52, edge_warm=0.20,
    fill_dir=(-0.52, 0.12, 0.80), fill_col=(0.56, 0.50, 0.46),
    fill_gain=0.24, amb=(0.30, 0.26, 0.22), exposure=1.14)

B_SHOTS = [
    Shot(0, 3.2, dict(cx=-0.3, cy=3.1, focal_k=0.88, yaw=-7),
         dict(cx=-0.1, cy=3.05, focal_k=0.95, yaw=-3),
         "wide workshop, Tam alone"),
    Shot(3.2, 7.2, dict(cx=0.55, cy=3.0, focal_k=1.02, yaw=6),
         dict(cx=0.35, cy=3.0, focal_k=1.10, yaw=2),
         "Mina enters, Tam looks up"),
    Shot(7.2, 11.2, dict(cx=0.15, cy=3.15, focal_k=1.28, yaw=-9),
         dict(cx=0.05, cy=3.0, focal_k=1.38, yaw=-5),
         "watch placed on bench"),
    Shot(11.2, 16.2, dict(cx=-0.72, cy=3.9, focal_k=1.72, yaw=10),
         dict(cx=-0.78, cy=4.05, focal_k=1.86, yaw=6),
         "Tam examines the watch"),
    Shot(16.2, 23.4, dict(cx=-0.35, cy=2.95, focal_k=1.55, yaw=-12),
         dict(cx=-0.45, cy=2.90, focal_k=1.68, yaw=-8),
         "repair and winding, hands"),
    Shot(23.4, 29.2, dict(cx=0.1, cy=3.25, focal_k=1.30, yaw=8),
         dict(cx=0.15, cy=3.30, focal_k=1.42, yaw=4),
         "it ticks, handover"),
    Shot(29.2, 36.0, dict(cx=0.72, cy=4.15, focal_k=1.95, yaw=-14),
         dict(cx=0.25, cy=3.35, focal_k=1.12, yaw=-5),
         "Mina listens, pull back"),
]

MINA_POS = VecTrack([(0, (3.1, 0, 1.55)), (2.4, (2.75, 0, 1.40)),
                     (6.4, (1.08, 0, 0.72)), (36, (1.08, 0, 0.72))])
MINA_YAW = Track([(0, -96), (6.4, -122), (23, -118), (27, -104),
                  (30, -72), (36, -64)])
MINA_POSE = {
    "walk_amp": Track([(0, 0), (2.6, 0), (3.2, 0.42), (5.8, 0.42),
                       (6.6, 0), (36, 0)]),
    "walk_phase": Track([(0, 0), (2.6, 0), (6.6, 9.5), (36, 9.5)]),
    "arm_r_raise": Track([(0, 46), (7.6, 46), (8.8, 44),
                          (9.8, 42), (10.8, 30), (12, 40),
                          (23, 40), (25.6, 50), (26.8, 60),
                          (27.8, 58), (29.5, 56), (31, 80),
                          (36, 78)]),
    "arm_r_out": Track([(0, 10), (9, 4), (12, 2), (23, 2),
                        (27, 6), (36, 12)]),
    "elbow_r": Track([(0, 52), (8.8, 16), (10.8, 34), (12, 58),
                      (23, 58), (26.8, 30), (29.5, 66),
                      (31, 96), (36, 94)]),
    "arm_l_raise": Track([(0, 8), (7, 14), (9.5, 34), (12, 42),
                          (23, 42), (26.8, 52), (29.5, 40),
                          (36, 26)]),
    "arm_l_out": Track([(0, 8), (12, 2), (23, 2), (36, 10)]),
    "elbow_l": Track([(0, 16), (12, 60), (23, 60), (27, 44),
                      (36, 52)]),
    "grip_r": Track([(0, 0.78), (9.4, 0.78), (10.2, 0.22),
                     (12, 0.5), (23, 0.5), (26.6, 0.3),
                     (27.6, 0.82), (36, 0.8)]),
    "grip_l": Track([(0, 0.25), (12, 0.52), (23, 0.52),
                     (27, 0.6), (36, 0.45)]),
    "head_yaw": Track([(0, 6), (6.4, 10), (11, 4), (16, 8),
                       (23, 6), (27, 2), (30, -16), (36, -12)]),
    "head_pitch": Track([(0, 4), (8.8, 16), (11, 10), (16, 6),
                         (23, 8), (27, 12), (30, 2), (36, 0)]),
    "head_roll": Track([(0, 0), (30, 0), (32, 7), (36, 6)]),
    "lean": Track([(0, 2), (8.8, 5), (11, 3), (36, 2)]),
    "twist": Track([(0, 0), (27, -4), (36, -2)]),
}
MINA_FACE = [
    (0, "grief", 0.55, (-0.4, -0.2)),
    (6.4, "grief", 0.7, (-0.5, 0.1)),
    (9.6, "grief", 0.85, (-0.3, -0.5)),
    (16, "tired", 0.7, (-0.5, -0.1)),
    (23, "grief", 0.6, (-0.4, 0.0)),
    (25.5, "surprised", 0.55, (-0.3, 0.2)),
    (28.5, "smile", 0.75, (-0.2, 0.1)),
    (31.5, "smile", 1.0, (0.15, 0.25)),
    (36, "smile", 0.95, (0.1, 0.2)),
]

TAM_POS = VecTrack([(0, (-0.85, 0, -1.48)), (36, (-0.85, 0, -1.48))])
TAM_YAW = Track([(0, 14), (3.2, 16), (4.2, 34), (11, 30),
                 (16, 18), (23, 22), (26, 36), (36, 30)])
TAM_POSE = {
    "arm_r_raise": Track([(0, 50), (3.4, 50), (4.6, 24),
                          (10.5, 30), (11.8, 48), (13.2, 84),
                          (16, 80), (16.9, 56), (23, 56),
                          (24.2, 62), (26.6, 64), (28, 40),
                          (36, 30)]),
    "arm_r_out": Track([(0, 12), (13, 16), (23, 10), (36, 12)]),
    "elbow_r": Track([(0, 46), (4.6, 30), (11.8, 18),
                      (13.2, 82), (16, 78), (16.9, 48),
                      (23, 48), (24.2, 40), (26.6, 34),
                      (36, 38)]),
    "arm_l_raise": Track([(0, 52), (4.6, 26), (11.8, 44),
                          (13.2, 66), (16, 62), (16.9, 58),
                          (23, 58), (26.6, 44), (36, 28)]),
    "arm_l_out": Track([(0, 14), (13, 20), (36, 14)]),
    "elbow_l": Track([(0, 50), (13.2, 70), (16.9, 56),
                      (36, 40)]),
    "grip_r": Track([(0, 0.6), (11.8, 0.35), (13.2, 0.85),
                     (16.9, 0.7), (23, 0.75), (26.6, 0.8),
                     (27.6, 0.3), (36, 0.35)]),
    "grip_l": Track([(0, 0.6), (13.2, 0.55), (23, 0.65),
                     (36, 0.35)]),
    "head_yaw": Track([(0, -4), (3.6, -4), (4.6, 14), (11, 8),
                       (16, 2), (23, 4), (27, 10), (36, 8)]),
    "head_pitch": Track([(0, 20), (3.6, 20), (4.8, 2), (9.6, 14),
                         (13.2, 16), (16, 14), (20, 20),
                         (23.4, 12), (25, 4), (36, 2)]),
    "head_roll": Track([(0, 0), (14.5, 0), (15.3, -6),
                        (16.1, 5), (16.9, 0), (36, 0)]),
    "lean": Track([(0, 6), (4.8, 3), (13.2, 7), (20, 7),
                   (25, 4), (36, 4)]),
    "twist": Track([(0, 0), (26, 5), (36, 3)]),
    "crouch": Track([(0, 0.10), (36, 0.10)]),
}
TAM_FACE = [
    (0, "determined", 0.6, (0.1, -0.6)),
    (3.8, "determined", 0.5, (0.2, -0.4)),
    (4.8, "surprised", 0.5, (0.6, 0.1)),
    (6.5, "smile", 0.65, (0.6, 0.0)),
    (10, "grief", 0.55, (0.3, -0.5)),
    (14, "determined", 0.85, (0.1, -0.45)),
    (20, "determined", 0.9, (0.0, -0.6)),
    (24.5, "surprised", 0.45, (0.2, -0.2)),
    (26.5, "smile", 0.8, (0.6, 0.05)),
    (36, "smile", 0.85, (0.5, 0.1)),
]


def _tam_extra(pose, t):
    # repair micro-motion: small tool strokes, then winding circles
    work = pulse(t, 16.9, 17.6, 19.6, 20.2)
    pose.arm_r_raise += work * 3.2 * math.sin(t * 7.0)
    pose.elbow_r += work * 4.0 * math.sin(t * 7.0 + 1.2)
    pose.arm_l_raise += work * 1.6 * math.sin(t * 3.5)
    wind = pulse(t, 20.1, 20.6, 22.7, 23.3)
    pose.arm_r_raise += wind * 5.0 * math.sin(t * 11.0)
    pose.elbow_r += wind * 7.0 * math.cos(t * 11.0)
    # gentle nod at the end
    pose.head_pitch += pulse(t, 31.5, 32.0, 33.6, 34.2) \
        * 4.0 * math.sin((t - 31.5) * 4.4)


def _mina_extra(pose, t):
    # anxious finger squeeze while waiting; soft sway listening
    wait = pulse(t, 12, 13, 22.5, 23.5)
    pose.grip_l = clamp((pose.grip_l or 0.4)
                        + wait * 0.10 * math.sin(t * 2.6))
    pose.twist += pulse(t, 30, 31, 35, 36) \
        * 1.6 * math.sin(t * 1.8)


def story_b_frame(t):
    meshes = sets.workshop_meshes(t)
    mina, mina_hands = actor(MINA, MINA_POSE, MINA_FACE, MINA_POS,
                             MINA_YAW, t, extra_pose=_mina_extra)
    tam, tam_hands = actor(OLD_TAM, TAM_POSE, TAM_FACE, TAM_POS,
                           TAM_YAW, t, extra_pose=_tam_extra)
    meshes += tam + mina
    watch = prop_path(t, [
        (8.6, 9.6, lambda tt: mina_hands[1] + (0, 0.05, 0.10),
         lambda tt: BENCH_WATCH),
        (12.0, 13.0, lambda tt: BENCH_WATCH,
         lambda tt: tam_hands[1] + (0, 0.06, 0.08)),
        (16.0, 16.9, lambda tt: tam_hands[1] + (0, 0.06, 0.08),
         lambda tt: BENCH_REPAIR),
        (23.2, 24.1, lambda tt: BENCH_REPAIR,
         lambda tt: tam_hands[1] + (0, 0.06, 0.08)),
        (26.5, 27.4, lambda tt: tam_hands[1] + (0, 0.06, 0.08),
         lambda tt: mina_hands[1] + (0, 0.05, 0.10)),
    ])
    lid = Track([(0, 0), (13.6, 0), (14.6, 1), (22.4, 1),
                 (23.2, 0.15), (29.8, 0.15), (30.8, 1),
                 (36, 1)])(t)
    ticking = max(t - 23.9, 0.0)
    meshes += sets.pocket_watch(
        watch, yaw=Track([(0, -70), (9.6, -35), (13, 25),
                          (16.9, 10), (24.1, 30), (27.4, -55),
                          (36, -48)])(t),
        pitch=Track([(0, 18), (9.6, 72), (13, 22), (16.9, 78),
                     (24.1, 20), (36, 14)])(t),
        lid_open=lid, tick_phase=ticking, scale=1.15)
    bg = _bg("workshop", (58, 42, 34), (92, 66, 46),
             (64, 46, 34), sun=(0.82, 0.30, 0.42, (90, 58, 26)))
    return meshes, bg


# ============================================================ STORY C
# Wind Above the City: rooftop, golden hour, kite.

C_RIG = LightRig(
    key_dir=(-0.74, 0.30, 0.38), key_col=(1.26, 0.79, 0.46),
    key_gain=1.06, rim_dir=(0.68, 0.38, -0.62),
    rim_col=(1.12, 0.64, 0.40), rim_gain=0.88, edge_warm=0.16,
    fill_dir=(0.42, 0.20, 0.82), fill_col=(0.46, 0.52, 0.78),
    fill_gain=0.30, amb=(0.31, 0.27, 0.35), exposure=1.16)

C_SHOTS = [
    Shot(0, 5.2, dict(cx=0.0, cy=3.2, focal_k=0.86, yaw=8),
         dict(cx=-0.2, cy=3.1, focal_k=0.94, yaw=3),
         "wide rooftop, preparing kite"),
    Shot(5.2, 10.4, dict(cx=-0.35, cy=3.6, focal_k=1.12, yaw=-10),
         dict(cx=-0.2, cy=3.9, focal_k=1.22, yaw=-5),
         "lift kite, test wind"),
    Shot(10.4, 15.2, dict(cx=0.25, cy=4.1, focal_k=1.05, yaw=12),
         dict(cx=0.1, cy=3.5, focal_k=1.12, yaw=6),
         "first attempt struggles"),
    Shot(15.2, 21.2, dict(cx=-0.5, cy=3.3, focal_k=0.98, yaw=-13),
         dict(cx=0.55, cy=3.7, focal_k=1.04, yaw=-4),
         "run together, kite rises"),
    Shot(21.2, 27.4, dict(cx=0.35, cy=4.3, focal_k=1.18, yaw=9),
         dict(cx=0.45, cy=4.6, focal_k=1.28, yaw=4),
         "catches wind, spool handover"),
    Shot(27.4, 36.0, dict(cx=0.3, cy=4.4, focal_k=1.05, yaw=-6),
         dict(cx=0.1, cy=4.9, focal_k=0.78, yaw=2),
         "wide golden ending"),
]

NILA_POS = VecTrack([(0, (-1.05, 0, 0.55)), (10.4, (-1.05, 0, 0.55)),
                     (13.5, (-0.75, 0, 0.75)),
                     (15.2, (-1.55, 0, 0.95)),
                     (20.6, (0.55, 0, 0.95)),
                     (22.5, (0.72, 0, 0.90)),
                     (36, (0.72, 0, 0.90))])
NILA_YAW = Track([(0, 38), (5.2, 30), (10.4, 12), (13.5, 24),
                  (15.2, 74), (20.6, 66), (21.4, 30),
                  (22.5, 28), (36, 18)])
NILA_POSE = {
    "crouch": Track([(0, 0.72), (4.4, 0.72), (5.6, 0.08),
                     (36, 0.05)]),
    "walk_amp": Track([(0, 0), (15.0, 0), (15.8, 0.95),
                       (20.2, 0.95), (21.2, 0), (36, 0)]),
    "walk_phase": Track([(0, 0), (15.0, 0), (21.2, 26.0),
                         (36, 26.0)]),
    "arm_r_raise": Track([(0, 58), (4.4, 58), (5.8, 96),
                          (9.5, 104), (10.6, 88), (13.5, 46),
                          (15.2, 30), (21.2, 44), (24.2, 62),
                          (25.4, 74), (36, 96)]),
    "arm_r_out": Track([(0, 16), (9.5, 22), (15.2, 12),
                        (36, 26)]),
    "elbow_r": Track([(0, 34), (5.8, 22), (10.6, 30),
                      (15.2, 52), (21.2, 48), (25.4, 36),
                      (36, 24)]),
    "arm_l_raise": Track([(0, 52), (5.8, 88), (9.5, 96),
                          (13.5, 38), (15.2, 34), (21.2, 52),
                          (24.6, 68), (36, 72)]),
    "arm_l_out": Track([(0, 18), (9.5, 26), (36, 20)]),
    "elbow_l": Track([(0, 38), (5.8, 26), (15.2, 56),
                      (36, 34)]),
    "grip_r": Track([(0, 0.65), (10.4, 0.65), (11, 0.3),
                     (24.6, 0.55), (36, 0.7)]),
    "grip_l": Track([(0, 0.6), (10.4, 0.6), (11, 0.3),
                     (36, 0.62)]),
    "head_yaw": Track([(0, -6), (5.2, 4), (10.4, 10),
                       (15.2, -14), (21.2, -8), (36, -4)]),
    "head_pitch": Track([(0, 24), (4.8, 18), (6.5, -12),
                         (10.4, -16), (13.5, 8), (15.2, -4),
                         (20.6, -14), (36, -18)]),
    "lean": Track([(0, 10), (5.6, 3), (15.2, 5), (18, 8),
                   (21.2, 2), (36, -2)]),
    "bob": Track([(0, 0), (27.8, 0), (28.25, 0.30),
                  (28.7, 0), (29.15, 0.22), (29.6, 0),
                  (36, 0)]),
}
NILA_FACE = [
    (0, "determined", 0.65, (0.1, -0.6)),
    (5.6, "smile", 0.55, (0.2, 0.3)),
    (9.5, "determined", 0.7, (0.3, 0.6)),
    (13.5, "grief", 0.55, (0.2, -0.2)),
    (15.2, "determined", 0.8, (0.5, 0.2)),
    (19, "smile", 0.6, (0.4, 0.5)),
    (22.5, "surprised", 0.7, (0.3, 0.8)),
    (26, "smile", 1.0, (0.3, 0.7)),
    (36, "smile", 0.95, (0.25, 0.65)),
]

ARUN_POS = VecTrack([(0, (0.95, 0, 0.75)), (13.5, (0.75, 0, 0.85)),
                     (15.2, (-0.55, 0, 1.25)),
                     (20.6, (1.55, 0, 1.25)),
                     (22.5, (1.95, 0, 1.10)),
                     (36, (1.95, 0, 1.10))])
ARUN_YAW = Track([(0, -34), (5.2, -26), (10.4, -14),
                  (15.2, 70), (20.6, 62), (21.4, 14),
                  (22.5, 8), (36, 2)])
ARUN_POSE = {
    "crouch": Track([(0, 0.18), (36, 0.05)]),
    "walk_amp": Track([(0, 0), (15.0, 0), (15.8, 1.0),
                       (20.2, 1.0), (21.2, 0), (36, 0)]),
    "walk_phase": Track([(0, 0), (15.0, 0), (21.2, 27.5),
                         (36, 27.5)]),
    "arm_r_raise": Track([(0, 52), (5.2, 54), (10.4, 56),
                          (13.5, 54), (15.2, 36), (21.2, 54),
                          (24.2, 62), (25.6, 40), (28, 88),
                          (36, 92)]),
    "arm_r_out": Track([(0, 8), (24.2, 8), (36, 24)]),
    "elbow_r": Track([(0, 58), (10.4, 56), (15.2, 58),
                      (21.2, 60), (24.2, 44), (36, 26)]),
    "arm_l_raise": Track([(0, 44), (10.4, 54), (15.2, 32),
                          (21.2, 46), (25.6, 36), (36, 64)]),
    "arm_l_out": Track([(0, 16), (36, 28)]),
    "elbow_l": Track([(0, 52), (15.2, 60), (36, 36)]),
    "grip_r": Track([(0, 0.8), (24.8, 0.8), (25.8, 0.35),
                     (36, 0.4)]),
    "grip_l": Track([(0, 0.55), (13.5, 0.7), (36, 0.4)]),
    "head_yaw": Track([(0, 6), (10.4, -6), (15.2, -12),
                       (21.2, -6), (36, -2)]),
    "head_pitch": Track([(0, 10), (6.5, -10), (10.4, -14),
                         (13.5, 6), (18, -8), (36, -17)]),
    "lean": Track([(0, 5), (15.2, 6), (18, 8), (21.2, 2),
                   (36, -2)]),
    "bob": Track([(0, 0), (30.2, 0), (30.65, 0.34),
                  (31.1, 0), (36, 0)]),
}
ARUN_FACE = [
    (0, "smile", 0.5, (-0.4, -0.3)),
    (6.5, "determined", 0.6, (-0.3, 0.5)),
    (10.4, "determined", 0.75, (-0.2, 0.6)),
    (13.8, "grief", 0.5, (-0.3, 0.0)),
    (15.2, "determined", 0.85, (0.5, 0.2)),
    (19.5, "smile", 0.7, (0.4, 0.5)),
    (22.5, "surprised", 0.75, (0.2, 0.8)),
    (27, "smile", 1.0, (0.2, 0.7)),
    (36, "smile", 0.95, (0.2, 0.65)),
]

KITE_POS = VecTrack([
    (0, (-0.55, 0.55, 1.75)), (4.4, (-0.55, 0.55, 1.75)),
    (6.2, (-1.15, 5.6, 0.9)), (8.5, (-0.85, 6.3, 0.4)),
    (10.4, (-0.35, 6.9, -0.2)), (12.0, (0.35, 5.4, -0.7)),
    (13.6, (0.75, 2.6, -0.5)), (15.2, (0.15, 3.4, 0.1)),
    (17.5, (-0.4, 5.8, -0.6)), (19.5, (0.7, 7.6, -1.0)),
    (21.2, (1.9, 9.2, -1.4)), (24, (2.6, 10.4, -1.8)),
    (28, (2.2, 11.0, -2.0)), (36, (2.7, 11.6, -2.2))])
KITE_YAW = Track([(0, 18), (6.2, 6), (10.4, -14), (13.6, 32),
                  (17.5, -8), (21.2, -20), (36, -14)])
KITE_PITCH = Track([(0, 62), (6.2, 24), (10.4, 10),
                    (13.6, 44), (17.5, 16), (21.2, 6),
                    (36, 4)])
KITE_ROLL = Track([(0, 0), (8.5, 10), (12, -26), (13.6, 18),
                   (17.5, -12), (21.2, 8), (36, 5)])


def _run_swing(pose, t):
    run = pulse(t, 15.0, 15.8, 20.2, 21.2)
    swing = math.sin(pose.walk_phase) * 26 * run
    pose.arm_r_raise += swing
    pose.arm_l_raise -= swing
    pose.twist += math.sin(pose.walk_phase) * 7 * run


def story_c_frame(t):
    meshes = sets.rooftop_meshes(t)
    nila, nila_hands = actor(NILA, NILA_POSE, NILA_FACE, NILA_POS,
                             NILA_YAW, t, extra_pose=_run_swing)
    arun, arun_hands = actor(ARUN, ARUN_POSE, ARUN_FACE, ARUN_POS,
                             ARUN_YAW, t, extra_pose=_run_swing)
    meshes += nila + arun
    kite = KITE_POS(t).copy()
    air = smoother(5.2, 6.2, t)
    kite[0] += air * 0.16 * math.sin(t * 1.7)
    kite[1] += air * 0.13 * math.sin(t * 2.3 + 1.0)
    meshes += sets.kite_meshes(
        kite, yaw=KITE_YAW(t) + air * 6 * math.sin(t * 1.9),
        pitch=KITE_PITCH(t), roll=KITE_ROLL(t)
        + air * 7 * math.sin(t * 2.6), t=t, scale=1.05)
    # spool: Arun holds it, hands it to Nila at 24.4-25.4
    spool = prop_path(t, [
        (24.4, 25.4, lambda tt: arun_hands[1] + (0, 0.02, 0.08),
         lambda tt: nila_hands[1] + (0, 0.02, 0.08))])
    meshes += sets.spool(spool, yaw=20)
    holder = spool
    meshes.append(sets.string_mesh(
        holder, kite, sag=lerp(0.85, 0.22, smoother(15.2, 21.2, t)),
        t=t))
    bg = _bg("rooftop", (64, 76, 138), (238, 148, 92),
             (252, 196, 128), sun=(0.16, 0.42, 0.34, (120, 70, 30)))
    return meshes, bg


STORIES = {
    "xsx-story-b-last-tick": StoryConfig(
        name="xsx-story-b-last-tick", title="The Last Tick",
        duration=36.0, shots=B_SHOTS, frame_fn=story_b_frame,
        audio_fn=render_story_b, grade_fn=grade_warm,
        light_rig=B_RIG, poster_t=27.8,
        strip_times={"handover": [25.8, 26.5, 27.0, 27.4, 28.2],
                     "examine": [12.2, 13.0, 14.2, 15.4]},
        contact_times=[1.5, 5.0, 9.2, 14.2, 20.8, 24.6, 27.2,
                       32.5]),
    "xsx-story-c-wind-above-city": StoryConfig(
        name="xsx-story-c-wind-above-city",
        title="Wind Above the City",
        duration=36.0, shots=C_SHOTS, frame_fn=story_c_frame,
        audio_fn=render_story_c, grade_fn=grade_golden,
        light_rig=C_RIG, poster_t=30.5,
        strip_times={"kite-catch": [19.5, 20.6, 21.2, 22.5, 24.0],
                     "run": [15.8, 17.5, 19.0, 20.6]},
        contact_times=[2.5, 7.5, 12.4, 17.5, 21.8, 25.0, 30.5,
                       34.5]),
}

"""XSX Studio v16 demo (motion track A: envelope pocket
insertion + planted-foot walk; face/hands tracks integrate
in parallel).  Edited in place from the v15 demo file; function
names kept.

14s vertical, demo only (no Part 1 integration):
walk in carrying the envelope low -> stop at passing, raise
and read -> put the envelope INTO the left coat pocket
(corner to the mouth, flap lifts, slide along the pocket axis
with the envelope clipped at the mouth plane so it is
progressively occluded, hands release one at a time, pat) ->
eyes up, lightning/thunder, look up -> walk off.

Motion contract (v16):
  * walk: compensated gait (animation/walk_cycle.py).  Stride
    amp = sqrt(speed) (short steps at low speed) and phase rate
    is compensated for the amp' term, so the primary planted
    stance foot travels backward at exactly scroll speed at
    start, full speed, stop and restart -- no foot skating
    from the stride-length ramp (v15 skate up to 1.24 u/s).
    Start/stop/restart all pass through the passing pose
    (feet together), so no planted foot is dragged sideways
    into or out of standing.  Hips sway over the stance foot
    (body3d), shoulders counter-rotate against the hips, bob
    dips at each plant.
  * envelope: authored pocket insertion
    (animation/envelope_action.pocket_insertion) applied as a
    mesh post-process in render_frame, because body3d's own
    put-away is a centre lerp to the hip with alpha fades.
    Envelope and grip hands are rotated/translated to the
    authored path, forced opaque, and envelope geometry is
    CLIPPED at the pocket mouth plane once the corner enters:
    occlusion shrinks the visible envelope to zero, no alpha
    fade, no one-frame vanish.  The left pocket flap lifts
    while the envelope slides in and settles after; a dark
    mouth slit sits under the flap.
  * hands: NO alpha crossfade ghost.  Exactly one hand set per
    side is rendered, always opaque.  Release is a single-mesh
    pose blend: the normal hand's vertices morph from the grip
    pose (nearest grip vertex, same side) to its own pose
    while the FK wrist -- keyframed to track the envelope
    wrist targets, so both wrists coincide -- withdraws and
    the grip curl opens.  Left hand releases at corner contact,
    right hand pushes the insertion, slips off the top edge,
    then releases; left palm pats the pocket.
  * eyes move before the head, head/body anticipate and settle
    with damped springs, scarf/coat cloth clock gusts at thunder;
  * camera keys are smootherstep segments (zero end velocity).

Audio: two-pass loudnorm to -14 LUFS, true-peak ceiling
-1.7 dBTP in the limiter, then the DELIVERED file is measured
(ffmpeg loudnorm analysis, one stated method) and re-muxed
with a gain correction until |I + 14| <= 0.3 and TP <= -1.5.

Run: python3 -m animation.props_sound_demo_v15
Outputs: output/final/xsx-props-sound-demo-v16.mp4 / .png,
xsx-v16-audio-metrics.json, preview contact sheet.
"""
from __future__ import annotations

import json
import math
import os
import subprocess

import numpy as np
from PIL import Image

from animation.clips import CLIPS
from animation.envelope_action import (POCKET_CLIP_NORMAL,
                                       POCKET_FLAP_CENTRE,
                                       POCKET_MOUTH,
                                       pocket_insertion)
from animation.head_motion import blink_at, breath_at
from animation.walk_cycle import compensated_gait, gait_speed
from audio.sound_design import render_soundtrack, write_wav
from character.body3d import BodyPose, assemble_character, \
    ground_speed, transform_meshes
from character.head3d import compose
from presets.detective import PRESETS
from rendering.grade import (apply_wet_reflection,
                             character_shadow_meshes, final_grade)
from rendering.mesh_renderer import Mesh, painterly_finish, \
    render_meshes
from rendering.shadows import apply_shadow_map, build_shadow_map
from scene.props import lightning_intensity, prop_meshes, \
    prop_reflection_meshes
from scene.street3d import apply_fog, reflection_source_meshes, \
    street_meshes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FINAL = os.path.join(ROOT, "output", "final")
SIZE = (1080, 1920)
FPS = 30
DURATION = 14.0
WALK_SPANS = ((0.35, 5.1), (10.6, 14.0))
OMEGA = 5.2


def _ss(a, b, x):
    """Smootherstep segment (zero velocity at both ends)."""
    k = min(max((x - a) / (b - a), 0.0), 1.0)
    return k * k * k * (k * (k * 6 - 15) + 10)


def _lerp(a, b, k):
    return a + (b - a) * k


def _track(keys, t):
    """Piecewise smootherstep keyframe track [(t, value)]."""
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if t <= t1:
            return _lerp(v0, v1, _ss(t0, t1, t))
    return keys[-1][1]


def _spring(t, t0, amp, freq=2.6, decay=3.2):
    """Damped settle oscillation starting at t0 (0 before)."""
    if t <= t0:
        return 0.0
    d = t - t0
    return amp * math.exp(-decay * d) * math.sin(
        2 * math.pi * freq * d)


# FK arm keyframes (raise, out, elbow) solved offline against
# body3d._limb_points so the FK wrist hits the authored envelope
# wrist targets (carry/read/approach/contact/insert/release/pat).
_LEFT_ARM_KEYS = [
    (4.75, (-4.5, -9.5, 46.0)),      # low carry wrist
    (5.65, (-18.6, -12.1, 95.2)),    # chest read wrist
    (7.70, (-18.6, -12.1, 95.2)),
    (8.02, (-3.9, -10.4, 48.3)),     # approach, left edge
    (8.12, (-1.4, -4.6, 36.6)),      # corner at pocket mouth
    (8.36, (5.8, 3.1, 6.3)),         # released, withdrawn
    (8.68, (5.8, 3.1, 6.3)),
    (8.88, (-8.5, -7.7, 56.1)),      # palm over pocket flap
    (8.94, (-9.7, -7.6, 52.7)),      # pat press 1
    (9.00, (-8.5, -7.7, 56.1)),
    (9.06, (-9.7, -7.6, 52.7)),      # pat press 2
    (9.24, (5.8, 3.1, 6.3)),
    (9.60, (2.0, 6.0, 14.0)),        # hang
    (10.35, (2.0, 6.0, 14.0)),
]
_RIGHT_ARM_KEYS = [
    (4.75, (-4.5, -9.5, 46.0)),
    (5.65, (-18.6, -12.1, 95.2)),
    (7.70, (-18.6, -12.1, 95.2)),
    (8.02, (-16.4, -15.6, 86.6)),    # approach, right edge
    (8.20, (-18.2, -24.5, 80.7)),    # contact, across body
    (8.45, (0.2, -23.9, 16.2)),      # pushing insertion down
    (8.62, (3.5, -27.4, 23.5)),      # fingertips at the mouth
    (8.90, (5.3, 3.0, 3.1)),         # released, withdrawn
    (9.60, (2.0, 6.0, 14.0)),
    (10.35, (2.0, 6.0, 14.0)),
]


def _arm_track(keys, t):
    return tuple(_track([(kt, v[i]) for kt, v in keys], t)
                 for i in range(3))


def speed_at(t):
    """Walk speed envelope 0..1 (walk_cycle.gait_speed): start
    0-0.9, full, stop 4.20-5.10 landing at passing, stand,
    restart 10.35-11.35.  Phase/scroll come from the
    compensated gait, not a plain integral of this."""
    return gait_speed(t)


# scroll origin chosen so the street framing at the read beat
# matches v15 (scroll 6.59 at 6.3 s) despite the new gait
SCROLL_OFFSET = 0.30


def _gait(t):
    return compensated_gait(t, ground_speed(), omega=OMEGA,
                            scroll_offset=SCROLL_OFFSET)


def _integrate(t):
    """(phase, scroll) from the compensated gait: phase rate is
    compensated for the stride-amp ramp so the planted stance
    foot matches scroll speed at all speeds (see walk_cycle).
    Deterministic, no state: frame t always agrees."""
    phase, _amp, scroll, _s, _q = _gait(t)
    return phase, scroll


def frame_state(t):
    """(pose, face, yaw, focal_k, center_y, scroll) at time t."""
    phase, amp, scroll, s, _q = _gait(t)
    # amp = sqrt(speed): stride length envelope tied to speed so
    # the compensated phase rate plants the stance foot exactly
    walk_pose, _ = CLIPS["walk"](phase / OMEGA)
    idle_pose, _ = CLIPS["idle"](t)
    # blend walk/idle by stride envelope; phase/time/envelope
    # fields are set explicitly below, never blended
    pose = BodyPose()
    for f in BodyPose.__dataclass_fields__:
        va, vb = getattr(idle_pose, f), getattr(walk_pose, f)
        if isinstance(va, (int, float)) and isinstance(
                vb, (int, float)):
            setattr(pose, f, _lerp(va, vb, amp))
    pose.walk_phase = phase
    pose.walk_amp = amp
    breath = breath_at(t)
    # --- envelope: carry low -> raise to chest -> pocket insert
    # (authored path in envelope_action.pocket_insertion, applied
    # to the meshes in render_frame; the pose fields here only
    # drive body3d's wrist parenting: envelope_away ramps to 0.97
    # during the approach so hand_k -> ~0.06 and the FK wrists
    # below rule the sleeves, while grip/prop meshes are still
    # emitted for the post-process; it reaches 1.0 only after
    # both hands have released and the envelope is clipped away)
    raise_k = _ss(4.75, 5.65, t)
    carry = 1.0 - raise_k - 0.05 * math.sin(
        math.pi * raise_k) * raise_k      # slight overshoot up
    pose.envelope_carry = max(carry, 0.0) if t < 7.7 else 0.0
    pose.envelope_away = 0.97 * _ss(7.60, 8.20, t) \
        + 0.03 * _ss(8.62, 8.80, t)
    pose.hold_envelope = 0.88 * (1.0 - _ss(8.55, 9.05, t))
    # normal-hand curl per side: firm at the release morph start
    # (matches the grip pose), opening as the hand withdraws
    pose.grip_l = _track([(0.0, 0.30), (4.75, 0.30),
                          (5.65, 0.62), (7.70, 0.62),
                          (8.08, 0.85), (8.34, 0.30),
                          (8.86, 0.15), (9.20, 0.15),
                          (10.35, 0.20), (11.0, 0.24),
                          (14.0, 0.24)], t)
    pose.grip_r = _track([(0.0, 0.30), (4.75, 0.30),
                          (5.65, 0.62), (8.20, 0.70),
                          (8.50, 0.85), (8.90, 0.25),
                          (10.35, 0.20), (11.0, 0.24),
                          (14.0, 0.24)], t)
    pose.hand_detail = _lerp(0.6, 0.8, _ss(4.8, 5.8, t)) \
        * (1 - _ss(9.0, 10.5, t)) + 0.6 * _ss(9.0, 10.5, t)
    # FK arm angles (raise, out, elbow) keyframed so the FK wrist
    # tracks the authored envelope wrist targets: read -> approach
    # -> contact -> insert push / release withdraw -> pat -> hang.
    # Invisible while hand_k=1 (carry/read, IK wrists rule), they
    # take over seamlessly as envelope_away drops hand_k, and
    # blend back to the walk clip for the walk-off.
    if t >= 4.6:
        clip_arms = (pose.arm_l_raise, pose.arm_l_out,
                     pose.elbow_l, pose.arm_r_raise,
                     pose.arm_r_out, pose.elbow_r)
        left = _arm_track(_LEFT_ARM_KEYS, t)
        right = _arm_track(_RIGHT_ARM_KEYS, t)
        k_out = _ss(10.35, 10.90, t)
        pose.arm_l_raise = _lerp(left[0], clip_arms[0], k_out)
        pose.arm_l_out = _lerp(left[1], clip_arms[1], k_out)
        pose.elbow_l = _lerp(left[2], clip_arms[2], k_out)
        pose.arm_r_raise = _lerp(right[0], clip_arms[3], k_out)
        pose.arm_r_out = _lerp(right[1], clip_arms[4], k_out)
        pose.elbow_r = _lerp(right[2], clip_arms[5], k_out)
    # --- acting: anticipation, eyes first, head lag, settle
    # head pitch: walk -> read down -> anticipation dip ->
    # look up (spring settle) -> forward for walk-off
    pitch = _track([(0.0, 4.0), (4.6, 5.0), (5.7, 13.0),
                    (7.9, 13.5), (8.35, 15.5), (9.15, -8.0),
                    (10.2, -7.0), (11.0, 3.5), (14.0, 3.5)], t)
    pitch += _spring(t, 5.65, 1.6) + _spring(t, 9.15, 2.2)
    pitch += (breath - 0.5) * 1.2 * (1 - amp)
    # reading scan: gaze leads, head yaw lags the same scan
    scan_env = _ss(5.7, 6.1, t) * (1 - _ss(7.45, 7.75, t))
    scan = math.tanh(1.7 * math.sin((t - 5.7) * 1.15)) \
        / math.tanh(1.7)
    scan_lag = math.tanh(1.7 * math.sin((t - 5.7) * 1.15
                                         - 0.38)) / math.tanh(1.7)
    yaw_head = _track([(0.0, 2.0), (4.6, 0.0), (8.4, 0.0),
                       (9.2, -12.0), (10.3, -10.0),
                       (11.2, 2.0), (14.0, 2.0)], t)
    yaw_head += 6.0 * scan_lag * scan_env
    yaw_head += _spring(t, 9.2, 1.8, freq=2.2)
    # single continuous blend: acting track when standing,
    # walk-clip head when striding, no branch switch pop
    pose.head_pitch = _lerp(pitch, pose.head_pitch, amp)
    pose.head_yaw = _lerp(yaw_head, pose.head_yaw, amp)
    pose.head_roll = pose.head_roll * amp \
        + 2.0 * _ss(5.0, 5.8, t) * (1 - _ss(8.3, 9.0, t)) \
        + _spring(t, 9.15, 1.2, freq=2.0)
    # body: lean into stop/start (anticipation), settle springs,
    # breathing bob while standing, thunder startle dip
    pose.lean = pose.lean * amp + _track(
        [(0.0, 1.0), (4.3, 2.5), (5.3, 4.5), (7.9, 4.5),
         (8.35, 6.0), (9.2, -1.5), (10.2, -0.5),
         (10.5, 3.5), (11.4, 1.0), (14.0, 1.0)], t) * (1 - amp)
    pose.twist *= 0.85 * amp
    # shoulder counter-rotation against the hips (hip_z peaks
    # cos(phase-0.35) in body3d; shoulders answer opposite,
    # lagged), damped while both hands carry the envelope
    pose.twist += -3.2 * math.cos(phase - 0.5) * amp \
        * (1.0 - 0.55 * min(pose.hold_envelope / 0.88, 1.0))
    pose.twist += 2.5 * scan_lag * scan_env \
        + _spring(t, 9.2, 1.5, freq=2.0)
    # head roll follows the weight transfer over the stance
    # foot (body3d sway_x = sin(phase)*0.055*amp), lagged
    pose.head_roll += 1.4 * math.sin(phase - 0.3) * amp
    pose.bob += (breath - 0.45) * 0.016 * (1 - amp)
    # contact absorption: extra dip just after each plant
    # (contacts at phase = k*pi), scaled by stride amp so the
    # first/last short steps absorb proportionally less
    d_contact = phase % math.pi
    pose.bob -= 0.012 * amp * math.exp(
        -((d_contact - 0.55) / 0.42) ** 2)
    pose.bob -= 0.020 * math.sin(math.pi * _ss(8.1, 8.65, t)) \
        if 8.1 < t < 8.65 else 0.0
    pose.bob += _spring(t, 5.65, 0.008) \
        + _spring(t, 9.15, 0.010) + _spring(t, 11.35, 0.006)
    # cloth clock: gust accelerates through the thunder beat so
    # scarf/coat spring after the look-up (continuous offset)
    pose.time = t + 0.35 * _ss(8.55, 9.4, t)
    # --- face: expression beats + gaze (eyes lead the head)
    read_face = compose("grief")
    walk_face = compose("determined")
    look_face = compose("determined")
    look_face.brow_raise = 0.55 * _ss(8.55, 8.8, t) \
        * (1 - _ss(9.4, 10.2, t))
    look_face.jaw_drop = 0.18 * _ss(8.55, 8.8, t) \
        * (1 - _ss(9.2, 10.0, t))
    face = walk_face.blended(read_face, _ss(5.5, 6.2, t))
    face = face.blended(look_face, _ss(8.3, 8.9, t))
    face = face.blended(walk_face, _ss(10.3, 11.0, t))
    # gaze stays on the pocket through the insertion, then
    # eyes lead the head up at the thunder beat
    gaze_y = _track([(0.0, -0.25), (4.45, -0.25), (4.75, -0.62),
                     (8.55, -0.62), (8.85, 0.72), (10.15, 0.72),
                     (10.45, -0.05), (14.0, -0.05)], t)
    face.gaze_y = gaze_y
    face.gaze_x = 0.38 * scan * scan_env \
        + _track([(0.0, 0.05), (8.4, 0.0), (8.7, -0.30),
                  (10.2, -0.25), (10.6, 0.05), (14.0, 0.05)], t)
    blink = blink_at(t + 0.4)
    # forced blink on the thunder flash + before walk-off
    for bt in (8.62, 10.28):
        d = (t - bt) / 0.24
        if 0 <= d <= 1:
            blink = max(blink, math.sin(math.pi * d))
    face.lid_open *= (1.0 - blink)
    # --- camera: smootherstep keys, micro drift
    yaw = _track([(0.0, 30.0), (4.3, 28.0), (5.8, 13.0),
                  (8.4, 10.0), (9.4, 16.0), (10.6, 20.0),
                  (12.0, 26.0), (14.0, 26.0)], t)
    focal_k = _track([(0.0, 1.34), (4.6, 1.36), (7.0, 1.82),
                      (8.4, 1.82), (9.6, 1.58), (11.0, 1.42),
                      (12.4, 1.34), (14.0, 1.34)], t)
    cy = _track([(0.0, 3.12), (4.6, 3.14), (7.0, 3.38),
                 (9.6, 3.26), (12.4, 3.12), (14.0, 3.12)], t)
    cy += 0.010 * math.sin(t * 0.37 + 1.0)
    return pose, face, yaw, focal_k, cy, scroll


# ------------------------------------------------ pocket post-process
# body3d owns the character meshes; the authored pocket insertion
# is applied here as a mesh post-process (transform + clip +
# single-hand morph), so character/* stays untouched by this track.

_NORMAL_HAND = {
    "hand-palm", "finger", "thumb", "knuckle", "nail",
    "fingertip-pad", "webbing", "thenar", "hypothenar", "wrist",
    "dorsal-bridge", "dorsal-metacarpal", "palm-crease",
    "palm-heel", "finger-base-pad", "finger-crease",
    "knuckle-crease", "keratin-bed", "thumb-base",
    "thumb-knuckle", "thumb-nail", "cuticle",
}


def _opaque(mesh):
    mesh.alpha[:] = 1.0
    mesh._translucent = False
    return mesh


def _rot_z(verts, pivot, deg):
    a = math.radians(deg)
    ca, sa = math.cos(a), math.sin(a)
    rel = verts - pivot
    out = rel.copy()
    out[:, 0] = rel[:, 0] * ca - rel[:, 1] * sa
    out[:, 1] = rel[:, 0] * sa + rel[:, 1] * ca
    return out + pivot


def _clip_plane(mesh, point, normal):
    """Clip a mesh to the half-space (p-point).normal >= 0
    (Sutherland-Hodgman per triangle, colours interpolated).
    Returns None when nothing survives.  Vertices are duplicated
    per triangle, so callers apply it consistently through a
    gesture to avoid a shading-topology pop mid-motion."""
    n = np.asarray(normal, float)
    n = n / np.linalg.norm(n)
    pt = np.asarray(point, float)
    verts, faces, colors = [], [], []
    weld = {}

    def vid(p_, c_):
        key = (tuple(np.round(p_, 5)), tuple(np.round(c_, 3)))
        idx = weld.get(key)
        if idx is None:
            idx = len(verts)
            weld[key] = idx
            verts.append(p_)
            colors.append(c_)
        return idx
    for tri in mesh.faces:
        poly = [(mesh.verts[i], mesh.colors[i]) for i in tri]
        clipped = []
        for (p0, c0), (p1, c1) in zip(poly, poly[1:] + poly[:1]):
            d0 = float((p0 - pt) @ n)
            d1 = float((p1 - pt) @ n)
            if d0 >= 0:
                clipped.append((p0, c0))
            if (d0 >= 0) != (d1 >= 0):
                k = d0 / (d0 - d1)
                clipped.append((p0 + (p1 - p0) * k,
                                c0 + (c1 - c0) * k))
        for i in range(1, len(clipped) - 1):
            faces.append(tuple(vid(p_, c_) for p_, c_ in
                               (clipped[0], clipped[i],
                                clipped[i + 1])))
    if not faces:
        return None
    return Mesh(np.array(verts), np.array(faces),
                np.array(colors), mesh.specular, mesh.shininess,
                mesh.double_sided, mesh.name, alpha=1.0)


def _box_mesh(center, size, color, name, yaw_deg=0.0):
    c = np.asarray(center, float)
    hx, hy, hz = (s / 2 for s in size)
    local = np.array([[x, y, z] for x in (-hx, hx)
                      for y in (-hy, hy) for z in (-hz, hz)])
    a = math.radians(yaw_deg)
    rot = np.array([[math.cos(a), 0, -math.sin(a)],
                    [0, 1, 0],
                    [math.sin(a), 0, math.cos(a)]])
    verts = local @ rot.T + c
    faces = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5),
             (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6),
             (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
    colors = np.tile(np.asarray(color, float), (8, 1))
    return Mesh(verts, np.array(faces), colors, specular=0.03,
                shininess=9, name=name)


def _morph_to(normal_meshes, grip_verts, k):
    """Single-mesh pose blend: normal-hand vertices move from
    the grip pose (k=1, nearest grip vertex same side) to the
    normal hand's own pose (k=0).  One opaque mesh set only --
    no alpha crossfade ghost."""
    if k <= 0.001 or len(grip_verts) == 0:
        return [_opaque(m) for m in normal_meshes]
    gv = grip_verts.astype(np.float32)
    for m in normal_meshes:
        v = m.verts.astype(np.float32)
        target = np.empty_like(v)
        for i in range(0, len(v), 128):
            chunk = v[i:i + 128]
            d2 = ((chunk[:, None, :] - gv[None, :, :]) ** 2
                  ).sum(axis=2)
            target[i:i + 128] = gv[np.argmin(d2, axis=1)]
        m.verts = (m.verts * (1.0 - k)
                   + target.astype(float) * k)
        _opaque(m)
    return normal_meshes


def pocket_postprocess(meshes, t):
    """Apply the authored pocket insertion to assembled
    character meshes (character space, before scene yaw)."""
    st = pocket_insertion(t)
    # torso offset (bob/lean as a translation) from the left
    # pocket flap, so authored rest coords land on the coat
    flap_l = [m for m in meshes if m.name == "pocket-flap"
              and m.verts[:, 0].mean() < 0]
    offset = np.zeros(3)
    flap_color = np.array([52.0, 62.0, 78.0])
    if flap_l:
        offset = flap_l[0].verts.mean(axis=0) \
            - np.array(POCKET_FLAP_CENTRE)
        flap_color = flap_l[0].colors.mean(axis=0)
    # pocket mouth slit + lip under the left flap, always present
    # as coat detail so it never pops in during the gesture
    mouth = np.array(POCKET_MOUTH) + offset
    slit = _box_mesh(mouth + np.array([0, 0.005, -0.035]),
                     (0.20, 0.030, 0.018), flap_color * 0.42,
                     "pocket-mouth", yaw_deg=30)
    lip = _box_mesh(mouth + np.array([0, -0.028, -0.018]),
                    (0.20, 0.010, 0.014), flap_color * 1.30,
                    "pocket-lip", yaw_deg=30)
    if t < 7.70 or t > 9.20:
        return meshes + [slit, lip]

    env = [m for m in meshes if m.name.startswith("envelope-")]
    grip = [m for m in meshes if m.name.startswith("grip-")]
    normal = [m for m in meshes if m.name in _NORMAL_HAND]
    rest = [m for m in meshes
            if m not in env and m not in grip and m not in normal]
    centre = np.array(st.centre) + offset
    pivot = env[0].verts.mean(axis=0) if env else centre
    # body3d envelope-prop centroid is the authored pivot; use
    # the prop mesh itself when present for exactness
    prop = [m for m in env if m.name == "envelope-prop"]
    if prop:
        pivot = prop[0].verts.mean(axis=0)
    delta = centre - pivot

    def follow(verts):
        return _rot_z(verts, pivot, st.roll_deg) + delta

    out = list(rest)
    # envelope: authored path, opaque, clipped at the mouth
    # plane (plane pushed far out before contact so the clip
    # topology is consistent through the whole gesture)
    clip_n = np.array(POCKET_CLIP_NORMAL, float)
    clip_n /= np.linalg.norm(clip_n)
    clip_pt = mouth if st.clip_active else mouth - clip_n * 5.0
    for m in env:
        m.verts = follow(m.verts)
        clipped = _clip_plane(m, clip_pt, clip_n)
        if clipped is not None:
            out.append(clipped)
    # grip hands split by side of the authored centre
    grip_side = {-1: [], 1: []}
    for m in grip:
        side = -1 if m.verts.mean(axis=0)[0] < pivot[0] else 1
        grip_side[side].append(m)
    # right grip transform: follow the envelope, then blend to
    # the mouth hover as the fingers slip off the top edge
    wrist_body = pivot + np.array([0.36, -0.16, -0.08])
    hover_wrist = np.array([-0.02, 3.58, 0.42]) + offset

    def right_grip_verts(verts):
        v_follow = follow(verts)
        if st.right_decouple <= 0.0:
            return v_follow
        v_hover = _rot_z(verts, wrist_body, 40.0) \
            + (hover_wrist - wrist_body)
        return v_follow * (1.0 - st.right_decouple) \
            + v_hover * st.right_decouple

    # transformed grip verts per side (morph targets, contact
    # shadows excluded -- they sit on the paper)
    grip_verts = {}
    for side, sel in grip_side.items():
        pts = [(follow(m.verts) if side < 0
                else right_grip_verts(m.verts))
               for m in sel if m.name != "grip-contact-shadow"]
        grip_verts[side] = np.concatenate(pts) if pts \
            else np.zeros((0, 3))
    normal_side = {-1: [], 1: []}
    for m in normal:
        side = -1 if m.verts.mean(axis=0)[0] < centre[0] else 1
        normal_side[side].append(m)
    # left hand: grip until release, then normal-hand morph
    if st.left_release <= 0.0:
        left_hand = []
        for m in grip_side[-1]:
            m.verts = follow(m.verts)
            left_hand.append(_opaque(m))
    else:
        left_hand = _morph_to(normal_side[-1], grip_verts[-1],
                              1.0 - st.left_release)
    # right hand: grip pushes the insertion, fingers slip off
    # to a mouth hover (vertex blend), then normal-hand morph
    if st.right_release <= 0.0:
        right_hand = []
        for m in grip_side[1]:
            m.verts = right_grip_verts(m.verts)
            right_hand.append(_opaque(m))
    else:
        right_hand = _morph_to(normal_side[1], grip_verts[1],
                               1.0 - st.right_release)
    # fingers on the part of the envelope that has entered the
    # pocket are occluded by the flap/coat front: clip both
    # hands at the mouth plane too.  The plane starts slightly
    # proud of the mouth and lowers as each hand releases and
    # withdraws, so the hand is revealed gradually, never cut
    # in half once it has left the pocket area.
    if t >= 8.10:
        proud = 0.06 * (1.0 - _ss(8.10, 8.25, t))
        for hand, release in ((left_hand, st.left_release),
                              (right_hand, st.right_release)):
            plane_pt = mouth + clip_n * (proud
                                         - 0.40 * release)
            clipped_hand = []
            for m in hand:
                cm = _clip_plane(m, plane_pt, clip_n)
                if cm is not None:
                    clipped_hand.append(cm)
            out += clipped_hand
    else:
        out += left_hand + right_hand
    # left pocket flap lifts clear during insertion, settles
    # shut, presses in slightly on each pat
    lift = st.flap_lift - 0.18 * st.pat
    if abs(lift) > 0.001:
        axis = np.array([math.cos(math.radians(30)), 0.0,
                         math.sin(math.radians(30))])
        ang = math.radians(-38.0 * lift)
        for m in out:
            if m.name in ("pocket-flap", "pocket-button") \
                    and m.verts[:, 0].mean() < 0:
                piv = np.array(POCKET_FLAP_CENTRE) + offset \
                    + np.array([0, 0.045, 0])
                rel = m.verts - piv
                m.verts = piv + rel * math.cos(ang) \
                    + np.cross(axis, rel) * math.sin(ang) \
                    + axis * (rel @ axis)[:, None] \
                    * (1.0 - math.cos(ang))
    out += [slit, lip]
    return out


def render_frame(t, p, wd, camera=None):
    pose, face, yaw, focal_k, cy, scroll = frame_state(t)
    if camera is not None:
        yaw, focal_k, cy, scroll = camera
    street = street_meshes(time=t, scroll=scroll,
                           planar_reflection=True)
    props = prop_meshes(time=t, scroll=scroll,
                        planar_reflection=True)
    char = transform_meshes(
        pocket_postprocess(assemble_character(p, wd, face, pose),
                           t),
        yaw=yaw)
    flash = lightning_intensity(t)
    bg = tuple(int(c + flash * (150 - c)) for c in (13, 18, 30))
    focal = SIZE[1] * focal_k
    img, depth = render_meshes(
        street + props + character_shadow_meshes(
            0.0, 0.0, height=4.2) + char, SIZE, focal=focal,
        center=(-0.30, cy), cam_dist=12.5,
        background=Image.new("RGB", SIZE, bg),
        mode="painterly", return_depth=True)
    img = apply_wet_reflection(
        img, depth,
        reflection_source_meshes(street, char)
        + prop_reflection_meshes(props),
        focal, center=(-0.30, cy), cam_dist=12.5, time=t,
        scale=0.35)
    img = apply_shadow_map(
        img, depth, build_shadow_map(char + props),
        focal, center=(-0.30, cy), cam_dist=12.5)
    img = apply_fog(img, depth)
    if flash > 0.01:
        a = np.asarray(img).astype(np.float32)
        a = a * (1 - 0.30 * flash) \
            + np.array([168, 188, 225], np.float32) * 0.30 * flash
        img = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    return painterly_finish(final_grade(img), grain=2.4,
                            vignette=0.37)


def _measure(path):
    """One stated method: ffmpeg loudnorm analysis pass."""
    meas = subprocess.run(
        ["ffmpeg", "-i", path, "-map", "0:a", "-af",
         "loudnorm=print_format=json", "-f", "null", "-"],
        capture_output=True, text=True)
    return json.loads(meas.stderr[meas.stderr.rindex("{"):
                                   meas.stderr.rindex("}") + 1])


def _loudnorm_mux(silent_mp4, wav, out_mp4):
    """Loudnorm to -14 LUFS / TP ceiling -1.7, verify the
    delivered file with _measure, correct gain, re-mux."""
    stats = _measure(wav)
    print("source measured:", stats["input_i"], "LUFS, TP",
          stats["input_tp"], flush=True)
    # dynamic loudnorm undershoots integrated loudness by
    # ~1.6 LU on this mix and AAC adds true-peak overshoot,
    # so aim high with peak headroom, then verify/correct
    # on the delivered file (measured -14.26 LUFS / -1.87)
    gain = 0.15
    delivered = None
    for attempt in range(4):
        filt = ("loudnorm=I=-12.65:TP=-2.45:LRA=11"
                f",volume={gain:.2f}dB")
        subprocess.run(
            ["ffmpeg", "-y", "-i", silent_mp4, "-i", wav,
             "-map", "0:v", "-map", "1:a", "-c:v", "copy",
             "-af", filt, "-c:a", "aac", "-b:a", "192k",
             "-ar", "48000", "-shortest",
             "-movflags", "+faststart", out_mp4],
            check=True, capture_output=True, text=True)
        delivered = _measure(out_mp4)
        i_val = float(delivered["input_i"])
        tp_val = float(delivered["input_tp"])
        print(f"attempt {attempt}: delivered {i_val} LUFS, "
              f"TP {tp_val} dBTP, gain {gain:.2f} dB", flush=True)
        if abs(i_val + 14.0) <= 0.3 and tp_val <= -1.5:
            break
        # gain toward -14, but never push TP over -1.6
        step = (-14.0 - i_val)
        if tp_val + step > -1.6:
            step = -1.6 - tp_val
        gain += step
    metrics = {"method": "ffmpeg loudnorm analysis pass "
               "(loudnorm=print_format=json) on delivered file",
               "target_lufs": -14.0, "tp_ceiling_dbtp": -1.5,
               "delivered": delivered, "gain_db": gain}
    with open(os.path.join(FINAL, "xsx-v16-audio-metrics.json"),
              "w") as fh:
        json.dump(metrics, fh, indent=1)
    return metrics


FRAME_DIR = os.path.join(ROOT, "output", "preview",
                         "props-sound-v16-frames")


def _render_one(i):
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    p, wd = PRESETS["detective"]
    path = os.path.join(FRAME_DIR, f"frame_{i:04d}.jpg")
    render_frame(i / FPS, p, wd).save(path, quality=95)
    return path


def main():
    from multiprocessing import Pool
    os.makedirs(FINAL, exist_ok=True)
    os.makedirs(FRAME_DIR, exist_ok=True)
    p, wd = PRESETS["detective"]
    silent = "/tmp/xsx-props-sound-v16-silent.mp4"
    wav = "/tmp/xsx-props-sound-v16.wav"
    out = os.path.join(FINAL, "xsx-props-sound-demo-v16.mp4")
    poster = os.path.join(FINAL, "xsx-props-sound-demo-v16.png")
    write_wav(wav, render_soundtrack(DURATION, WALK_SPANS))
    print("soundtrack written", flush=True)
    render_frame(6.3, p, wd).save(poster)
    print("poster written", flush=True)
    n = int(DURATION * FPS)
    with Pool(3) as pool:
        for done, _path in enumerate(
                pool.imap(_render_one, range(n))):
            if done % 30 == 0:
                print(f"frame {done}/{n}", flush=True)
    subprocess.run(
        ["ffmpeg", "-y", "-framerate", str(FPS), "-i",
         os.path.join(FRAME_DIR, "frame_%04d.jpg"),
         "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
         "-profile:v", "high", "-crf", "17", "-preset", "medium",
         "-g", str(FPS * 2), silent],
        check=True, capture_output=True, text=True)
    print(_loudnorm_mux(silent, wav, out))
    times = [0.5, 2.5, 4.0, 5.8, 7.5, 8.8, 9.5, 11.0, 12.5, 13.7]
    thumbs = []
    for tt in times:
        im = Image.open(os.path.join(
            FRAME_DIR, f"frame_{int(tt * FPS):04d}.jpg"))
        thumbs.append(im.resize((390, 693)))
    sheet = Image.new("RGB", (390 * 5, 693 * 2), (0, 0, 0))
    for i, th in enumerate(thumbs):
        sheet.paste(th, ((i % 5) * 390, (i // 5) * 693))
    sheet.save(os.path.join(ROOT, "output", "preview",
                            "props-sound-v16-contact390.png"))
    print("wrote", out)


if __name__ == "__main__":
    main()

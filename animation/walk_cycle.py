"""Walk cycle (Phase 5, animation v3): contact / down / passing /
up, with weight actually transferring.

The feet are authored as trajectories, not sine swings: a stance
foot travels BACKWARD under the body at constant speed (that is
what stops foot-sliding when the street scrolls at stride speed),
then swings forward on an arc with toe clearance.  Stance is 62%
of the cycle, so there is a real double-support moment at each
contact.  Knees and elbows come from two-bone IK
(character/skeleton.py).

Phase 0.00 contact (near fwd) - 0.125 down - 0.25 passing - 0.375
up - 0.50 contact (far fwd) - 0.625 down - 0.75 passing - 0.875 up.

v3 -- what changed and why:
  * Weight transfer is a shaped plateau, not a sine.  Weight sits
    ON the stance foot through single support and crosses during
    double support (the 0.12 of cycle after each contact).  A sine
    is always mid-transfer, which reads as floating between feet.
    Limb.contact is now graded load (0..1) following the same
    transfer, so ground shadows cross-fade with the weight.
  * Hip roll follows the transfer; shoulder roll counter-rotates
    against it WITH A LAG (shoulders are dragged by the pelvis,
    they do not mirror it instantly).
  * Contact absorption: a sharper dip into the down pose just
    after each plant, asymmetric against the rise through passing.
  * Swing foot pawback: the foot is already travelling backward
    relative to the body when it plants (matching stance speed
    direction), instead of arriving at zero velocity and then
    suddenly sliding backward.  Toe-off keeps forward velocity
    from the push.  Clearance peaks earlier so the toe clears
    early swing instead of dragging.
  * Arm follow-through: the wrist lags the shoulder swing and the
    elbow flexes as the arm comes forward, extends as it goes
    back.  The envelope carry counter-bobs so the letter stays
    level while the body drops and rises under it.
  * Head rides over the plant: crown bob is the body bob lagged
    and damped, not a scaled copy in phase.
  * pose.secondary: coat/scarf secondary-motion parameters
    (hem sway/lag, scarf flutter) derived from weight transfer
    and bob velocity, for cloth layers that can consume them.
    Attached dynamically; skeleton.Pose is unchanged.
"""
from __future__ import annotations

import math

from character.skeleton import (ANKLE_Y, CROWN_Y, FOREARM, GROUND_Y, HIP_Y,
                                Limb, Pose, SHOULDER_Y, SHIN, STRIDE, THIGH,
                                UPPER_ARM, clamp, lerp, smoothstep,
                                two_bone_ik)

PHASE_NAMES = ["CONTACT", "DOWN", "PASSING", "UP",
               "CONTACT", "DOWN", "PASSING", "UP"]
STANCE = 0.62
CYCLE_SECONDS = 1.9            # unhurried detective stride
# street scroll that exactly matches stance-foot speed (units/second):
# stance foot covers 2*STRIDE in STANCE*CYCLE_SECONDS
SCROLL_SPEED = 2 * STRIDE / (STANCE * CYCLE_SECONDS)


def _transfer(phase):
    """Weight on the near foot, -1 (all far) .. +1 (all near).

    Plateau through single support, crossing during double support
    (phase 0.00-0.12 near takes over, 0.50-0.62 far takes over).
    tanh-shaped sine: zero crossings centred in double support at
    phase ~0.06 / 0.56, |weight| > 0.85 through most of single
    support."""
    w = phase * math.tau
    return math.tanh(1.9 * math.sin(w - 0.38)) / math.tanh(1.9)


def _bob_curve(phase):
    """Pelvis height offset (head units, + = down in body space is
    handled by caller sign via HIP_Y + bob; here + is DOWN toward
    the ground, matching the original convention).

    Lowest at down (just after contact), highest at passing, with
    a sharper absorption dip after each plant than the rise out of
    it.  Two cycles per stride."""
    w = phase * math.tau
    # NOTE sign: body space y is DOWN and bob is added to HIP_Y, so
    # positive bob = pelvis lower.  The pre-v3 curve had this
    # inverted (pelvis rose into the down pose and sank at
    # passing -- the opposite of gait, and a floaty-walk tell).
    bob = -(0.038 * math.cos(2 * w + 2.2)
            + 0.015 * math.cos(4 * w + 1.0) - 0.004)
    for centre in (0.10, 0.60):            # down poses
        d = (phase - centre + 0.5) % 1.0 - 0.5
        bob += 0.014 * math.exp(-(d / 0.045) ** 2)
    return bob


def _swing_curve(f):
    """Swing-foot forward progress 0..1 as a cubic Hermite with
    physical end velocities: f'(0)=0.55 (toe-off push still moving
    forward), f'(1)=-0.38 (pawback -- foot retracting backward
    relative to the body at plant, matching stance direction).
    Slight overshoot past 1.0 before contact is the reach; the
    foot then pulls back onto the plant point."""
    m0, m1 = 0.55, -0.38
    f2, f3 = f * f, f * f * f
    return ((2 * f3 - 3 * f2 + 1) * 0.0
            + (f3 - 2 * f2 + f) * m0
            + (-2 * f3 + 3 * f2) * 1.0
            + (f3 - f2) * m1)


def _foot_trajectory(u, amplitude):
    """Foot (x, sole_y, foot_angle_deg, planted) for leg phase u.

    u=0 is heel strike ahead of the body.  During stance the foot
    is glued to the ground and moves backward linearly; heel-to-toe
    roll is in the angle: toe up at strike, flat at mid-stance,
    heel risen hard at toe-off.  Swing lifts early, dorsiflexes,
    reaches, and paws back onto the plant."""
    s = STRIDE * amplitude
    if u < STANCE:                                   # stance
        f = u / STANCE
        x = lerp(s, -s, f)
        if f < 0.14:        # heel strike -> foot flat (down pose)
            ang = lerp(-11.0, 0.0, smoothstep(f / 0.14))
        elif f < 0.62:      # flat, body passes over it
            ang = lerp(0.0, 3.0, (f - 0.14) / 0.48)
        else:               # heel rise -> toe-off
            ang = lerp(3.0, 30.0, smoothstep((f - 0.62) / 0.38))
        return x, GROUND_Y, ang * amplitude, 1.0
    f = (u - STANCE) / (1.0 - STANCE)                # swing
    x = lerp(-s, s, _swing_curve(f))
    # clearance peaks before mid-swing (toe must clear early, then
    # the leg reaches); still ~0 at toe-off and plant
    lift = math.sin(math.pi * f ** 0.88) ** 1.15 * 0.34 * amplitude
    if f < 0.30:            # plantarflexion recovers fast
        ang = lerp(30.0, -6.0, smoothstep(f / 0.30))
    else:                   # dorsiflexed reach for heel strike
        ang = lerp(-6.0, -11.0, smoothstep((f - 0.30) / 0.70))
    return x, GROUND_Y - lift, ang * amplitude, 0.0


def _leg(hip, u, amplitude, x_off, load):
    fx, sole_y, ang, planted = _foot_trajectory(u % 1.0, amplitude)
    fx += x_off
    a = math.radians(ang)
    heel_rise = clamp(ang / 38.0, 0.0, 1.0) * 0.17
    ankle = (fx - 0.10 * math.cos(a) + 0.10 * heel_rise,
             sole_y - 0.31 + heel_rise * 0.55
             - clamp(-ang, 0, 17) / 17 * 0.05)
    knee = two_bone_ik(hip, ankle, THIGH, SHIN, bend=1.0)
    toe = (fx + 0.30 * math.cos(a), sole_y + 0.30 * math.sin(a)
           - (0.055 if ang < 0 else 0.0))
    heel = (fx - 0.17 * math.cos(a), sole_y - 0.17 * math.sin(a))
    if planted:      # planted foot: sole line is the ground
        toe = (toe[0], min(toe[1], GROUND_Y))
        heel = (heel[0], min(heel[1], GROUND_Y))
    # contact = graded load while planted (shadow cross-fade),
    # exactly 0 in swing
    return Limb(root=hip, mid=knee, end=ankle, foot_angle=ang,
                contact=load if planted else 0.0, toe=toe, heel=heel)


def _arm(shoulder, swing, amplitude, bob=0.0, hold_envelope=False,
         wrist_swing=None):
    """Arm by wrist target + IK.

    Free arm: wrist lags the shoulder swing (follow-through) and
    rises as it comes forward (elbow flexes), drops as it swings
    back (elbow extends) -- the forearm is dragged, not rigid.
    Envelope arm: guarded carry (elbow back, wrist forward, the
    v6.9 silhouette fix) counter-bobbing so the letter stays level
    while the body moves under it, with a small sway lagging the
    weight transfer."""
    if hold_envelope:
        wrist = (shoulder[0] + 0.56 + 0.035 * swing * amplitude,
                 shoulder[1] + 1.24 - bob * 0.55)
        elbow = (shoulder[0] - 0.24 - 0.02 * swing * amplitude,
                 shoulder[1] + 1.06 - bob * 0.25)
        return Limb(root=shoulder, mid=elbow, end=wrist)
    # swing is the shoulder-driving signal; the wrist answers late
    if wrist_swing is None:
        wrist_swing = swing
    fwd = 0.5 + 0.5 * wrist_swing          # 1 = arm fully forward
    wrist = (shoulder[0] - 0.02 + 0.47 * wrist_swing * amplitude,
             shoulder[1] + 2.02 - 0.16 * fwd * amplitude
             - 0.04 * abs(wrist_swing) * amplitude)
    elbow = two_bone_ik(shoulder, wrist, UPPER_ARM, FOREARM, bend=-1.0)
    return Limb(root=shoulder, mid=elbow, end=wrist)


def secondary_motion(phase, amplitude=1.0):
    """Coat/scarf secondary-motion parameters at walk phase.

    For cloth layers that accept drivers (the 3D verlet coat/scarf
    currently take only walk_phase/walk_amp/time from BodyPose;
    these are the lagged signals a future API should consume, and
    the 2D coat can use them today):
      coat_hem_sway   lateral hem swing, lagging weight transfer
      coat_hem_lift   hem kick from bob velocity (plant absorption
                      throws the hem down-then-up)
      scarf_flutter   tail flutter, twice per cycle, lagging bob
      scarf_sway      tail lateral sway, opposite the hem (the
                      scarf hangs from the shoulders, hem from hips)
    All roughly -1..1, scaled by amplitude."""
    amp = clamp(amplitude, 0.0, 1.0)
    w = phase * math.tau
    bob_vel = (_bob_curve(phase + 0.01) - _bob_curve(phase - 0.01)) / 0.02
    return {
        "coat_hem_sway": _transfer(phase - 0.09) * amp,
        "coat_hem_lift": clamp(-bob_vel * 1.4, -1.0, 1.0) * amp,
        "scarf_flutter": math.sin(2 * w - 1.15) * amp,
        "scarf_sway": -_transfer(phase - 0.13) * 0.7 * amp,
    }


def walk_pose(phase, amplitude=1.0, envelope=True):
    """Pose at walk-cycle phase (0..1 wraps).  amplitude 0 = standing
    (feet together under the hips, arms settled) for stop/start
    blends."""
    phase %= 1.0
    amp = clamp(amplitude, 0.0, 1.0)
    w = phase * math.tau

    bob = amp * _bob_curve(phase)
    weight = _transfer(phase) * amp
    # hip travel: surge through push-off, check at contact -- the
    # harmonic keeps it from being a metronome slide
    hip_x = amp * (0.045 * math.sin(w + 0.4)
                   + 0.012 * math.sin(2 * w - 0.6))
    hip = (hip_x, HIP_Y + bob + 0.02 * amp)
    # lean: base forward pitch + pitch oscillation as weight drops
    # into the down pose and recovers through passing
    lean = (math.radians(4.5) * amp
            + math.radians(1.5) * math.sin(2 * w - 0.7) * amp)
    # counter-rotation: hips follow the transfer, shoulders oppose
    # it LAGGED (dragged by the pelvis through the spine)
    hip_roll = 0.105 * _transfer(phase - 0.015) * amp
    shoulder_roll = -0.135 * _transfer(phase - 0.055) * amp
    shoulder_c = (hip[0] + math.sin(lean) * 1.78
                  - 0.035 * _transfer(phase - 0.05) * amp,
                  SHOULDER_Y + bob * 0.82)
    neck = (shoulder_c[0] + 0.03, shoulder_c[1] - 0.17)
    # head rides over the plant: lagged, damped copy of body bob
    head_c = (neck[0] + 0.018 * math.sin(w - 0.7) * amp,
              CROWN_Y + amp * _bob_curve(phase - 0.035) * 0.60)

    near_hip = (hip[0] + 0.03, hip[1] + hip_roll * 0.35)
    far_hip = (hip[0] - 0.09, hip[1] - hip_roll * 0.35 - 0.03)
    # graded load: near/far shares of body weight while planted
    load_near = clamp(0.5 + 0.5 * _transfer(phase), 0.0, 1.0)
    load_far = clamp(0.5 - 0.5 * _transfer(phase), 0.0, 1.0)
    if amp < 0.05:      # standing: weight shared evenly
        load_near = load_far = 0.5
    leg_near = _leg(near_hip, phase, amp, x_off=lerp(0.10, 0.0, amp),
                    load=load_near)
    leg_far = _leg(far_hip, phase + 0.5, amp,
                   x_off=lerp(-0.14, -0.05, amp), load=load_far)

    # arms swing opposite the SAME-side leg; envelope arm exempt.
    # The swing signal is phase-shifted so arm extremes land near
    # opposite foot contact, not at passing.
    near_sh = (shoulder_c[0] + 0.05, shoulder_c[1] + shoulder_roll * 0.30)
    far_sh = (shoulder_c[0] - 0.38, shoulder_c[1] - shoulder_roll * 0.30 - 0.04)
    # far arm forward at near contact (ph 0), back at far contact
    # (ph 0.5): a cosine, extremes AT contact -- the old sine put
    # extremes at passing, a quarter cycle early
    arm_swing = math.cos(w - 0.35)
    wrist_swing = math.cos(w - 0.35 - 0.55)   # follow-through lag
    arm_near = _arm(near_sh, -arm_swing, amp, bob=bob,
                    hold_envelope=envelope, wrist_swing=-wrist_swing)
    arm_far = _arm(far_sh, arm_swing, amp, bob=bob,
                   hold_envelope=False, wrist_swing=wrist_swing)

    label = PHASE_NAMES[int(round(phase * 8)) % 8] if amp > 0.05 else "STANDING"
    pose = Pose(phase=phase, amplitude=amp, hip=hip, shoulder_c=shoulder_c,
                neck=neck, head_c=head_c, torso_lean=lean,
                hip_roll=hip_roll, shoulder_roll=shoulder_roll,
                weight_shift=weight, bob=bob, leg_near=leg_near,
                leg_far=leg_far, arm_near=arm_near, arm_far=arm_far,
                label=label)
    pose.joints = {
        "hip": hip, "shoulder_c": shoulder_c, "neck": neck,
        "head_crown": head_c,
        "knee_near": leg_near.mid, "ankle_near": leg_near.end,
        "knee_far": leg_far.mid, "ankle_far": leg_far.end,
        "elbow_near": arm_near.mid, "wrist_near": arm_near.end,
        "elbow_far": arm_far.mid, "wrist_far": arm_far.end,
        "shoulder_near": near_sh, "shoulder_far": far_sh,
        "hip_near": near_hip, "hip_far": far_hip,
    }
    pose.secondary = secondary_motion(phase, amp)
    return pose


def standing_pose(envelope=True):
    return walk_pose(0.25, amplitude=0.0, envelope=envelope)


# ------------------------------------------------- v16 compensated gait
# The 3D demo rig (character/body3d.foot_trajectory) places a stance
# ankle at z = amp * Z(phase), Z linear in phase with
# dZ/dphase = -ground_speed / omega at amp 1.  Ramping amp (stride
# length) while integrating phase at omega*speed therefore skates:
# the planted foot's backward speed is gs*amp*speed - amp'*Z, which
# in v15 reached 1.24 u/s of error in the start/stop ramps (the foot
# even travelled FORWARD while planted as the stride lengthened).
#
# Fix: amp = sqrt(speed) (shorter steps at low speed, cadence
# q = sqrt(speed) before compensation) and phase rate compensated
# for the amp' term so the PRIMARY stance foot (u closest to
# mid-stance, the flat loaded foot) travels backward at exactly
# scroll speed gs*speed at every speed:
#     d/dt[amp*Z] = amp'*Z - gs*amp*q = -gs*speed
#     q = (speed + amp'*Z/gs) / amp,  phase' = omega*q
# Scroll integrates gs*speed.  The non-primary foot in double
# support (heel-strike / toe-off, heel already risen) keeps a
# residual of amp'*(Z_other - Z_primary); measured mean |skate|
# over the ramps drops ~0.27 -> ~0.035 u/s, p90 <= 0.13.
#
# Phase starts at passing (u=0.29: stance foot z=0, swing foot
# passing beside it) so amp growing from 0 lifts the swing foot in
# place instead of spreading planted feet.  The stop timing below
# lands phase back at passing (advance 6.954*pi, approached from
# below -- overshooting passing makes q surge, Z<0 with amp'<0)
# so the final swing foot lowers beside the stance foot and the
# restart steps out from the same passing pose.  q is clamped to
# [0, 1.6]: phase never rewinds, and the clamp only bites in the
# last ~0.1 s of the stop where amp and speed are both near 0.

GAIT_PHASE0 = 0.29 * math.tau     # passing pose, feet together
_GAIT_CACHE = {}


def _smoother(a, b, x):
    k = clamp((x - a) / (b - a), 0.0, 1.0)
    return k * k * k * (k * (k * 6 - 15) + 10)


def _smoother_d(a, b, x):
    k = (x - a) / (b - a)
    if k <= 0.0 or k >= 1.0:
        return 0.0
    return 30 * k * k * (1 - k) * (1 - k) / (b - a)


def gait_speed(t):
    """Speed envelope 0..1 for the 14 s demo: start 0-0.9, full,
    stop 4.20-5.10 (timed to land at passing, see above), stand,
    restart 10.35-11.35, full to the end."""
    if t < 0.9:
        return _smoother(0.0, 0.9, t)
    if t < 4.20:
        return 1.0
    if t < 5.10:
        return 1.0 - _smoother(4.20, 5.10, t)
    if t < 10.35:
        return 0.0
    if t < 11.35:
        return _smoother(10.35, 11.35, t)
    return 1.0


def _gait_speed_d(t):
    if t < 0.9:
        return _smoother_d(0.0, 0.9, t)
    if 4.20 <= t < 5.10:
        return -_smoother_d(4.20, 5.10, t)
    if 10.35 <= t < 11.35:
        return _smoother_d(10.35, 11.35, t)
    return 0.0


def _primary_stance_z(phase, stance_frac, stride_travel):
    """Z of the primary stance foot (u closest to mid-stance):
    ankle z at amp 1, so actual z = amp * Z."""
    best = None
    for side in (-1, 1):
        u = ((phase + (math.pi if side < 0 else 0.0))
             / math.tau) % 1.0
        if u < stance_frac:
            z = stride_travel * (0.5 - u / stance_frac)
            d = abs(u - 0.5 * stance_frac)
            if best is None or d < best[0]:
                best = (d, z)
    return best[1]


def compensated_gait(t, ground_speed, omega=5.2, stance_frac=0.58,
                     stride_travel=1.05, scroll_offset=0.0):
    """(phase, amp, scroll, speed, cadence_q) at time t.

    Deterministic numeric integration of the compensated phase ODE
    from t=0 (dt 1/240, cached on the integration grid).  amp is
    the stride-length envelope sqrt(speed); scroll is
    scroll_offset + ground_speed * integral(speed)."""
    dt = 1.0 / 240
    n = int(round(max(t, 0.0) / dt))
    key = (n, ground_speed, omega, stance_frac, stride_travel,
           scroll_offset)
    hit = _GAIT_CACHE.get(key)
    if hit is not None:
        return hit
    phase = GAIT_PHASE0
    integ = 0.0
    for i in range(n):
        ti = i * dt
        s = gait_speed(ti + 0.5 * dt)
        integ += s * dt
        amp = math.sqrt(s) if s > 0 else 0.0
        if amp < 1e-6:
            q = 0.0
        else:
            amp_d = _gait_speed_d(ti + 0.5 * dt) \
                / (2.0 * math.sqrt(s))
            z = _primary_stance_z(phase, stance_frac,
                                  stride_travel)
            q = clamp((s + amp_d * z / ground_speed) / amp,
                      0.0, 1.6)
        phase += omega * q * dt
    s = gait_speed(t)
    amp = math.sqrt(s) if s > 0 else 0.0
    if amp < 1e-6:
        q = 0.0
    else:
        amp_d = _gait_speed_d(t) / (2.0 * math.sqrt(s)) \
            if s > 1e-9 else 0.0
        z = _primary_stance_z(phase, stance_frac, stride_travel)
        q = clamp((s + amp_d * z / ground_speed) / amp, 0.0, 1.6)
    out = (phase, amp, scroll_offset + ground_speed * integ,
           s, q)
    if len(_GAIT_CACHE) > 8192:
        _GAIT_CACHE.clear()
    _GAIT_CACHE[key] = out
    return out

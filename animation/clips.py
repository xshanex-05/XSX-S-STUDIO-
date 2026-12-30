"""Reusable action clips (Stage E, animation v3): named,
parameterised motions that produce (BodyPose, FaceState) at time t
for ANY preset.  A clip knows nothing about which character
performs it; episode scripts schedule clips per character
(story/episode.py).

v3 principles (applied in every clip):
  * Anticipation before action, overshoot/settle after it.  Nothing
    starts at full speed or stops dead on a number.
  * Follow-through: elbows, head and torso answer late.  Secondary
    parts lag primaries by a phase, they do not copy them.
  * Counter-rotation: shoulders oppose hips, head cancels part of
    the shoulder yaw so the gaze stays where it is going.
  * Weight: bob/crouch dips land BEFORE lifts and thrusts; the
    body absorbs each foot plant.
  * pose.time is always set, so the verlet coat/scarf gust clock
    runs (pre-v3 clips left it 0 and cloth wind was frozen unless
    the caller patched it).
  * Blinks run forever (head_motion.blink_at), asymmetric lids.

BodyPose API note: torso twist is a single yaw (no separate hip
yaw) and arm swing is added inside body3d as
-cos(walk_phase-0.35)*24deg when arm raise < 20deg, peaking at
opposite foot contact (v3 integration; the old sine peaked at
passing).  clip_walk drives elbow follow-through off that total.
"""
from __future__ import annotations

import math

from animation.hand_actions import (damped_oscillation, ease,
                                    keyframe_track)
from animation.head3d_motion import track, viseme_at
from animation.head_motion import blink_at, breath_at
from character.body3d import BodyPose
from character.head3d import compose

_INTERNAL_SWING = 24.0  # body3d internal arm swing amplitude, deg


def _dwell_sine(x, k=1.7):
    return math.tanh(k * math.sin(x)) / math.tanh(k)


def _pulse(t, centre, width):
    """Smooth bump 0..1 centred at `centre` (contact absorption)."""
    d = (t - centre) / width
    return math.exp(-d * d) if abs(d) < 3.0 else 0.0


def secondary_motion(t, walk_phase=0.0, walk_amp=0.0):
    """Coat/scarf secondary-motion parameters for a clip frame.

    BodyPose currently exposes only `time` (cloth gust clock),
    walk_phase and walk_amp to the verlet coat/scarf, so these
    lagged drivers are returned for callers/future API rather than
    forced into the pose.  Values ~-1..1:
      coat_hem_sway  hem lateral swing lagging weight transfer
      scarf_flutter  tail flutter lagging the bob
      gust           slow wind gust envelope for pose.time scaling
    """
    w = walk_phase
    return {
        "coat_hem_sway": _dwell_sine(w - 0.55) * walk_amp,
        "scarf_flutter": math.sin(2 * w - 1.15) * walk_amp,
        "gust": 0.5 + 0.5 * math.sin(t * 0.37) * math.sin(t * 0.13 + 2.0),
    }


def clip_idle(t, dialogue=None):
    """Standing alive: asymmetric breath, slow weight shift with
    dwell, arms answering the breath, head scan that holds."""
    breath = breath_at(t)
    weight = _dwell_sine(t * 0.42, k=2.0)        # ~15s shift cycle
    scan = _dwell_sine(t * 0.34 + 0.8)
    pose = BodyPose(
        bob=(breath - 0.45) * 0.020 - 0.004 * abs(weight),
        lean=1.2 + (breath - 0.5) * 1.1,
        twist=weight * 3.2,
        arm_l_out=7 + breath * 1.6 + max(weight, 0.0) * 1.2,
        arm_r_out=7 + breath * 1.6 + max(-weight, 0.0) * 1.2,
        arm_l_raise=-2.0 + breath * 1.5,
        arm_r_raise=-2.0 + breath * 1.5,
        # loaded-side arm hangs straighter, free side stays soft
        elbow_l=15 - max(weight, 0.0) * 5 + breath * 2,
        elbow_r=15 - max(-weight, 0.0) * 5 + breath * 2,
        grip_l=0.16 + 0.05 * math.sin(t * 0.5),
        grip_r=0.16 + 0.05 * math.sin(t * 0.5 + 2.1),
        head_yaw=scan * 9 - weight * 1.8,
        head_pitch=2.5 - (breath - 0.5) * 2.2 + _dwell_sine(t * 0.21) * 1.5,
        head_roll=weight * 1.6,
        time=t)
    gaze = (scan * 0.4, -0.08 + (breath - 0.5) * 0.1)
    return pose, compose("neutral", blink=blink_at(t), gaze=gaze)


def clip_walk(t, speed=1.0, dialogue=None, envelope=0.0):
    """Walk with counter-rotation, plant absorption and arm
    follow-through.  envelope>0: two-hand envelope carry (grip
    tightness), twist damped so the letter stays readable."""
    ph = t * 5.2 * speed
    w = ph
    env = min(max(envelope, 0.0), 1.0)
    # shoulder counter-rotation peaks at foot contact (cos), not
    # passing (the old sin twist); shaped for a dwell at extremes,
    # lagged a touch behind the pelvis
    twist = 6.8 * _dwell_sine(w + math.pi / 2 - 0.35, k=1.35) \
        * (1.0 - 0.55 * env)
    # plant absorption: body dips into each down pose (just after
    # contact at ph = 0, pi), on top of body3d's internal bob
    dip = _pulse((w % math.tau), 0.55, 0.42) \
        + _pulse((w % math.tau), math.pi + 0.55, 0.42)
    # total arm swing incl. body3d internal sin term; elbow flex
    # follows the arm forward with a lag (forearm dragged)
    total_r = -_INTERNAL_SWING * math.cos(w - 0.35)
    total_l = -total_r
    flex_r = 23 + 15 * max(total_r, 0.0) / 24.0 \
        + 5 * math.sin(w - 1.15)
    flex_l = 23 + 15 * max(total_l, 0.0) / 24.0 \
        + 5 * math.sin(w + math.pi - 1.15)
    pose = BodyPose(
        walk_phase=ph, walk_amp=1.0,
        bob=-0.020 * dip,
        lean=4.6 + 1.6 * math.sin(2 * w - 0.7),
        twist=twist,
        arm_l_raise=0.0,
        arm_r_raise=0.0,
        arm_l_out=6.5 + 2.2 * max(total_l, 0.0) / 24.0,
        arm_r_out=6.5 + 2.2 * max(total_r, 0.0) / 24.0,
        elbow_l=flex_l, elbow_r=flex_r,
        grip_l=0.24 + 0.08 * math.sin(w + math.pi - 0.8),
        grip_r=0.24 + 0.08 * math.sin(w - 0.8),
        hold_envelope=0.85 * env,
        # head cancels ~55% of shoulder yaw + slow street scan;
        # nod lags the plant; roll counters shoulder roll
        head_yaw=-0.55 * twist + 4.5 * _dwell_sine(t * 0.45),
        head_pitch=3.2 + 2.1 * math.sin(2 * w - 0.9),
        head_roll=-2.0 * math.sin(w - 0.45),
        time=t)
    return pose, compose("determined", blink=blink_at(t + 0.4),
                         gaze=(0.25 * _dwell_sine(t * 0.45), -0.05))


def clip_wave(t, dialogue=None):
    """Right arm raised, forearm waves; smile.

    Anticipation dip + arm pull-back, raise overshoots and settles,
    wave amplitude envelopes in/out (the old clip jumped the elbow
    ~21deg in one frame at wave start/stop), torso/head counter
    the raised arm, lower with a settle ring."""
    raise_ = keyframe_track([
        (0.0, 0.0, "ease_in_out"),
        (0.24, -9.0, "smooth"),         # anticipation pull-back
        (0.68, 134.0, "settle"),         # overshoot...
        (1.05, 128.0, "smooth"),         # ...settle to wave height
        (2.55, 128.0, "smooth"),
        (3.05, -4.0, "settle"),
        (3.45, 0.0),
    ], t)
    # wave envelope: smooth in, hold, smooth out -- no pops
    env = ease("smooth", (t - 0.55) / 0.45) \
        * (1.0 - ease("smooth", (t - 2.35) / 0.45))
    wave = math.sin((t - 0.55) * 9.2) * 23 * env
    # forearm follow-through: elbow leads, out-angle answers late
    out_wave = math.sin((t - 0.55) * 9.2 - 0.7) * 7 * env
    dip = _pulse(t, 0.16, 0.14) + _pulse(t, 3.02, 0.16)
    pose = BodyPose(
        bob=-0.016 * dip + damped_oscillation(t, 3.05, 0.006, 2.4, 4.0),
        lean=1.5 - 1.2 * env,
        twist=-6.0 * ease("smooth", t / 0.6)
        * (1.0 - ease("smooth", (t - 2.7) / 0.6)),
        arm_r_raise=raise_, arm_r_out=17 + out_wave,
        elbow_r=16 + 24 * ease("smooth", raise_ / 128.0) + wave,
        elbow_l=14 + 4 * env,
        arm_l_out=8 + 3 * env,
        grip_r=0.08, grip_l=0.18,
        head_yaw=9 * ease("ease_in_out", t / 0.62)
        * (1.0 - ease("smooth", (t - 2.8) / 0.6)),
        head_roll=4.5 * env + 1.5 * math.sin((t - 0.55) * 4.6) * env,
        head_pitch=-2.0 * env,
        time=t)
    return pose, compose("smile", blink=blink_at(t + 1.1))


def clip_point(t, dialogue=None):
    """Point: head turns first, arm winds back, thrusts with an
    overshoot, holds with aim corrections, retracts and settles."""
    raise_ = keyframe_track([
        (0.0, 0.0, "ease_in_out"),
        (0.26, -8.0, "smooth"),         # wind back
        (0.62, 90.0, "settle"),          # thrust overshoot
        (0.98, 83.0, "smooth"),
        (2.15, 83.0, "smooth"),
        (2.62, -3.0, "settle"),
        (3.0, 0.0),
    ], t)
    # elbow stays flexed through the wind-up, extends LATE into the
    # thrust (forearm whips straight), softens on retract
    elbow = keyframe_track([
        (0.0, 18.0, "ease_in_out"),
        (0.34, 46.0, "ease_in_out"),
        (0.72, 7.0, "settle"),
        (2.15, 9.0, "ease_in_out"),
        (2.62, 22.0, "settle"),
        (3.0, 16.0),
    ], t)
    aim = _pulse(t, 1.25, 0.30) * 2.2 - _pulse(t, 1.75, 0.26) * 1.6
    head_k = ease("ease_in_out", t / 0.44) \
        * (1.0 - ease("smooth", (t - 2.45) / 0.55))
    pose = BodyPose(
        bob=-0.014 * _pulse(t, 0.18, 0.15)
        + damped_oscillation(t, 2.62, 0.005, 2.4, 4.0),
        lean=3.5 * head_k,
        twist=-10.0 * ease("smooth", t / 0.5)
        * (1.0 - ease("smooth", (t - 2.4) / 0.6)),
        arm_r_raise=raise_ + aim, arm_r_out=5,
        elbow_r=elbow, elbow_l=16 + 8 * head_k,
        arm_l_raise=-6.0 * head_k, arm_l_out=9,
        grip_r=0.32, grip_l=0.30 * head_k + 0.15,
        head_yaw=17 * head_k, head_pitch=-1.0 * head_k,
        head_roll=2.0 * head_k,
        time=t)
    return pose, compose("determined", blink=blink_at(t + 0.7),
                         gaze=(0.55 * head_k, 0.0))


def clip_hold_envelope(t, dialogue=None):
    """Both forearms up holding an envelope at chest.

    Sequenced like a real pick-up-and-read: head drops FIRST,
    anticipation dip, arms lift with overshoot, the envelope only
    appears once hands are at the chest, grip tightens AFTER
    contact, settle ring through the shoulders, reading scan;
    release reverses the order (grip loosens, arms lower, head
    lifts last).  Pre-v3, head pitch snapped to 13deg at t=0 and
    the envelope faded in while arms were still rising."""
    raise_ = keyframe_track([
        (0.0, 0.0, "ease_in_out"),
        (0.26, -4.0, "smooth"),         # anticipation dip-back
        (0.74, 49.0, "settle"),          # lift overshoot
        (1.12, 44.0, "smooth"),
        (3.35, 44.0, "smooth"),
        (3.95, -3.0, "settle"),
        (4.35, 0.0),
    ], t)
    # envelope appears after hands arrive; grip tightens after that
    hold = keyframe_track([
        (0.0, 0.0), (0.50, 0.0, "smooth"),
        (0.85, 0.62, "smooth"),          # contact (gentle appear)
        (1.20, 0.88, "smooth"),          # grip firms
        (3.30, 0.88, "smooth"),
        (3.58, 0.45, "smooth"),          # grip loosens first
        (3.85, 0.0),
    ], t)
    head_k = ease("ease_in_out", t / 0.58) \
        * (1.0 - ease("smooth", (t - 3.85) / 0.65))
    settle = damped_oscillation(t, 0.85, 1.0, 2.1, 3.4)
    # reading scan: dwell-shaped yaw steps across the letter
    read = _dwell_sine((t - 1.1) * 1.15, k=2.2) \
        * ease("smooth", (t - 1.1) / 0.5) \
        * (1.0 - ease("smooth", (t - 3.2) / 0.5))
    pose = BodyPose(
        bob=-0.018 * _pulse(t, 0.20, 0.16) + 0.007 * settle,
        lean=4.5 * head_k + 1.2 * settle,
        twist=2.5 * read,
        arm_l_raise=raise_, arm_r_raise=raise_ + 1.5 * settle,
        arm_l_out=4, arm_r_out=4,
        # elbows flex as the forearms come up (not locked at 72deg
        # from t=0 with hands already raised in anticipation)
        elbow_l=16 + 56 * ease("smooth", raise_ / 44.0) + 3 * settle,
        elbow_r=16 + 56 * ease("smooth", raise_ / 44.0) - 3 * settle,
        grip_l=hold, grip_r=hold,
        hold_envelope=hold,
        head_pitch=13.5 * head_k + 1.0 * settle,
        head_yaw=6.5 * read,
        head_roll=2.5 * head_k,
        time=t)
    expr = "grief" if t > 1.35 else "neutral"
    return pose, compose(expr, blink=blink_at(t + 0.2),
                         gaze=(0.35 * read, -0.55 * head_k))


def clip_dialogue(t, dialogue=None):
    """Speaking: viseme track + expression + gesture beats + head
    motion, body alive (breath, weight shift, hand gestures).

    Gesture beats are driven by the dialogue itself: each new
    viseme after a pause can trigger a beat pulse with anticipation
    (hand dips before it rises), the elbow answers the shoulder
    late, and the head nods on the beat instead of sine-waving."""
    dialogue = dialogue or [(0.2, "MBP"), (0.55, "A"), (0.95, "E"),
                            (1.3, "O"), (1.7, "U"), (2.1, "A"),
                            (2.5, "I"), (2.9, "closed"), (3.3, "rest")]
    prev, cur, w = viseme_at(t, dialogue=dialogue)
    blink = blink_at(t + 0.9)
    # beat pulses at phrase starts (gap > 0.32s before a viseme)
    beats = [dialogue[0][0]] + [
        dialogue[i][0] for i in range(1, len(dialogue))
        if dialogue[i][0] - dialogue[i - 1][0] > 0.32]
    gesture = 0.0
    nod = 0.0
    for b in beats:
        # anticipation dip just before the beat, rise on it, decay
        gesture += -0.35 * _pulse(t, b - 0.16, 0.12) \
            + _pulse(t, b + 0.12, 0.27)
        nod += _pulse(t, b + 0.16, 0.18)
    gesture = min(max(gesture, -0.4), 1.15)
    # elbow lags the gesture (sampled 0.13s late)
    gesture_lag = 0.0
    for b in beats:
        gesture_lag += _pulse(t - 0.13, b + 0.12, 0.27)
    gesture_lag = min(gesture_lag, 1.15)

    breath = breath_at(t + 0.6, period=3.9)
    weight = _dwell_sine(t * 0.55, k=1.9)
    scan = _dwell_sine(t * 0.62 + 0.4)
    gaze = (scan * 0.38, -0.06 + 0.10 * math.sin(t * 0.9))
    base = compose("determined", prev, blink=blink, gaze=gaze)
    target = compose("determined", cur, blink=blink, gaze=gaze)
    st = base.blended(target, w)
    pose = BodyPose(
        bob=(breath - 0.45) * 0.016 - 0.006 * nod,
        lean=2.2 + 2.4 * max(gesture, 0.0),
        twist=weight * 3.6 - 4.0 * max(gesture, 0.0),
        arm_r_raise=16 + gesture * 36,
        elbow_r=40 + gesture_lag * 24,
        arm_r_out=9 + 4 * max(gesture, 0.0),
        arm_l_raise=7 + gesture_lag * 9,   # sympathetic, delayed
        elbow_l=24 + gesture_lag * 8,
        arm_l_out=8,
        grip_r=0.28 + 0.30 * max(gesture, 0.0),
        grip_l=0.20 + 0.10 * gesture_lag,
        head_yaw=scan * 11 - weight * 1.5,
        head_pitch=3.0 + 3.4 * nod - (breath - 0.5) * 1.6,
        head_roll=weight * 1.8 + 1.2 * math.sin(t * 0.8),
        time=t)
    return pose, st


CLIPS = {
    "idle": clip_idle,
    "walk": clip_walk,
    "wave": clip_wave,
    "point": clip_point,
    "hold-envelope": clip_hold_envelope,
    "dialogue": clip_dialogue,
}

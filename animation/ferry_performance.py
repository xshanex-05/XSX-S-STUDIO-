"""THE NIGHT FERRY - performance data (pure python, no bpy).

A tall ferryman poles a small lantern ferry across a night river
(x -1.6 -> +1.6) while a small passenger holds a glowing paper
star.  Just after the second cut the passenger releases the star;
it floats up and drifts, the ferryman stops poling and looks up,
and both hold the hero pose as the boat glides on.

Acting is authored as layered ClipEngine clips (boat / upper /
face / secondary) with prop events; deterministic helpers derive
boat bob/rock, the sliding pole grip, the star path, gaze/blink,
lantern pendulum, ripples and the three camera shots.  Everything
is a pure function of time: scrub-safe, no hidden state.  The same
data serves smooth playback and stop-on-twos (see ``pose_time`` /
``sample_frame``: quantising time to 12 poses/sec holds each pose
for exactly two 24 fps frames).

Coordinates are Blender world space: x right, y away from camera,
z up, water z=0, boat deck z=0.35.  The boat's bow points +x (its
direction of travel); the pole works on the camera side (-y) so
the stroke reads in every shot.  Ferryman-local space has its
origin at the ferryman's feet on the deck, axes aligned with the
boat (+x toward the bow, -y toward camera, +z up).
"""
from __future__ import annotations

import math
from functools import lru_cache

from animation.clip_engine import Clip, ClipEngine, ClipInstance, Marker, Track
from animation.curves import Keyframe, clamp01, smootherstep

DURATION = 12.0
FPS = 24

# ------------------------------------------------------------------ boat
BOAT_X0, BOAT_X1 = -1.6, 1.6
BOAT_LENGTH, BOAT_WIDTH = 2.6, 0.95
DECK_Z = 0.35                    # deck height above water (boat-local)
WATER_Z = 0.0

# character placement, boat-local (origin at waterline centre)
FERRYMAN_LOCAL = (-0.72, -0.18, DECK_Z)    # stern, camera-side gunwale
PASSENGER_LOCAL = (0.42, 0.08, DECK_Z)     # seated toward the bow
FERRYMAN_HEIGHT = 1.86
PASSENGER_HEIGHT = 1.05          # seated figure, head ~0.82 above deck

# ferryman rig constants (ferryman-local; builder must match these)
# near (camera-side) shoulder, the one whose hand locks to the pole
SHOULDER_LOCAL = (0.02, -0.24, 1.48)
FAR_SHOULDER_LOCAL = (0.02, 0.20, 1.48)
UPPER_ARM, FOREARM = 0.42, 0.40
ARM_REACH = UPPER_ARM + FOREARM  # 0.82

# ------------------------------------------------------------------ pole
POLE_PERIOD = 2.4                # seconds per full stroke cycle
POLE_PHASE0 = 2.094              # phase at t=0; phase(4)=4*pi, mid-stroke at cut 1
POLE_LENGTH = 2.6
POLE_PIVOT_LOCAL = (-0.02, -0.38, -0.30)  # ferryman-local, in the water
# (boat-local y=-0.56: outside the hull, half-width 0.475)
POLE_REST_ANGLE_DEG = 8.0       # from vertical, + leaning toward bow
POLE_STROKE_ANGLE_DEG = 11.0     # stroke swing amplitude about rest
GRIP_SLIDE_CENTER = 1.34         # grip distance along pole from pivot
GRIP_SLIDE_AMP = 0.14            # hand slides this far up/down the pole
POLE_EASE_T0, POLE_EASE_T1 = 8.4, 9.8     # poling winds down after release

# ------------------------------------------------------------------ star
STAR_RELEASE_T = 8.15            # just after cut 2 (8.0), ~8 s beat
STAR_RADIUS = 0.11
STAR_HELD_LOCAL = (0.64, -0.06, 0.92)     # boat-local, at passenger chest
STAR_RAISED_LOCAL = (0.68, -0.08, 1.30)   # boat-local, lifted for release
STAR_RAISE_T0, STAR_RAISE_T1 = 6.8, STAR_RELEASE_T
STAR_RISE = 0.52                 # total float-up height scale (exp approach)
STAR_RISE_TAU = 1.4              # float-up time constant, seconds
STAR_DRIFT = (0.16, 0.10)        # slow wind drift after release (x, y)

# ------------------------------------------------------------------ props
LANTERN_PIVOT_LOCAL = (1.02, 0.0, 1.58)   # boat-local, bow post top
LANTERN_LENGTH = 0.40
LANTERN_PERIOD = 2.3
MOON_POS = (-3.6, 7.0, 4.6)

BLINK_SEED_FERRYMAN = 0.0
BLINK_SEED_PASSENGER = 0.7

# camera shots: (name, t_start, t_end); cuts exactly at 4.0 and 8.0
CUT_1_T, CUT_2_T = 4.0, 8.0
SHOTS = (
    ("wide_crossing", 0.0, CUT_1_T),
    ("close_two_shot", CUT_1_T, CUT_2_T),
    ("reverse_hero", CUT_2_T, DURATION),
)


def _t(channel, keys):
    return Track(channel, [(float(a), float(b), "smooth")
                           for a, b in keys])


def build_engine():
    boat = Clip("crossing", duration=DURATION, tracks=[
        # hermite tangents keep boat speed continuous through the
        # keys (no pulse-stop at the cuts); gentle in/out at shores
        Track("boat_x", [
            Keyframe(0.0, BOAT_X0, "hermite", tangent=0.08),
            Keyframe(4.0, -0.53, "hermite", tangent=0.28),
            Keyframe(8.0, 0.53, "hermite", tangent=0.28),
            Keyframe(DURATION, BOAT_X1, "hermite", tangent=0.06),
        ]),
        # poling effort: full until the star is released, then the
        # ferryman lets the pole rest and the boat glides
        _t("pole_amt", [(0, 1), (POLE_EASE_T0, 1),
                        (POLE_EASE_T1, 0.10), (DURATION, 0.10)]),
        _t("wake", [(0, 0.35), (2.0, 0.8), (8.4, 0.85),
                    (10.5, 0.45), (DURATION, 0.30)]),
    ])
    upper = Clip("hold_release_hero", duration=DURATION, tracks=[
        # passenger lifts the star, opens hands at release
        _t("star_raise", [(0, 0), (STAR_RAISE_T0, 0),
                          (STAR_RAISE_T1, 1), (DURATION, 1)]),
        _t("passenger_grip", [(0, 0.85), (STAR_RELEASE_T, 0.85),
                              (8.55, 0.10), (DURATION, 0.10)]),
        _t("passenger_reach", [(0, 0), (STAR_RELEASE_T, 0),
                               (8.9, 1), (10.2, 0.55),
                               (DURATION, 0.45)]),
        # ferryman attention: river -> star -> up at the floating star
        _t("ferryman_attention", [(0, 0), (6.2, 0), (8.0, 1),
                                  (DURATION, 1)]),
        _t("hero_hold", [(0, 0), (9.2, 0), (10.2, 1),
                         (DURATION, 1)]),
        _t("star_glow_base", [(0, 0.58), (6.8, 0.62),
                              (STAR_RELEASE_T, 0.78), (8.45, 1.0),
                              (9.6, 0.86), (DURATION, 0.88)]),
    ], events=[
        Marker(STAR_RELEASE_T, "prop_release",
               {"prop": "star", "side": "both",
                "prop_radius": STAR_RADIUS}),
    ], markers=[Marker(CUT_1_T, "cut_1"), Marker(CUT_2_T, "cut_2"),
                Marker(STAR_RELEASE_T, "star_release"),
                Marker(10.2, "hero")])
    face = Clip("face", duration=DURATION, tracks=[
        _t("ferryman_wonder", [(0, 0), (8.3, 0), (9.4, 1),
                               (DURATION, 0.9)]),
        _t("passenger_wonder", [(0, 0.25), (6.8, 0.45),
                                (8.45, 1), (DURATION, 0.95)]),
        _t("breath", [(0, 0), (3, 1), (6, 0), (9, 1),
                      (DURATION, 0)]),
    ])
    secondary = Clip("secondary", duration=DURATION, tracks=[
        _t("lantern_glow", [(0, 0.82), (4.0, 0.88), (8.0, 0.84),
                            (DURATION, 0.90)]),
        _t("mist", [(0, 0.45), (6.0, 0.55), (DURATION, 0.40)]),
    ])
    engine = ClipEngine()
    engine.add(ClipInstance(boat), layer_name="boat")
    engine.add(ClipInstance(upper), layer_name="upper")
    engine.add(ClipInstance(face), layer_name="face")
    engine.add(ClipInstance(secondary), layer_name="secondary")
    return engine


ENGINE = build_engine()


def _clamp_t(t):
    return max(0.0, min(DURATION, float(t)))


@lru_cache(maxsize=8192)
def _channels_cached(t):
    return ENGINE.sample(t)


def channels(t):
    # cached sample (pure function of t, so scrub-safe); a copy
    # is returned so callers can never mutate the cached pose
    return dict(_channels_cached(_clamp_t(t)))


def seg(t, a, b):
    return smootherstep(clamp01((t - a) / (b - a)))


def lerp(a, b, f):
    return a + (b - a) * f


def lerp3(a, b, f):
    return tuple(lerp(a[i], b[i], f) for i in range(3))


# ------------------------------------------------------------------ boat

def boat_pos(t):
    """World position of the boat origin (waterline centre).

    x crosses -1.6 -> +1.6 on the hermite channel; y drifts a
    little off the straight line; z bobs on the water, coupled
    slightly to the pole stroke while poling."""
    t = _clamp_t(t)
    c = channels(t)
    y = 0.06 * math.sin(t * 0.45 + 0.3)
    z = (0.032 * math.sin(t * 2 * math.pi / 3.1 + 0.4)
         + 0.012 * math.sin(pole_phase(t)) * c["pole_amt"])
    return (c["boat_x"], y, z)


def boat_rock(t):
    """Roll about the boat's long axis (x), degrees.  Positive
    rolls the camera side (-y) down toward the water."""
    t = _clamp_t(t)
    return (2.1 * math.sin(t * 2 * math.pi / 3.1 + 0.4)
            + 0.7 * math.sin(pole_phase(t)) * channels(t)["pole_amt"])


def boat_pitch(t):
    """Pitch about y, degrees; positive dips the bow (+x) down."""
    t = _clamp_t(t)
    return (0.9 * math.sin(t * 2 * math.pi / 4.3 + 1.1)
            + 0.5 * math.cos(pole_phase(t)) * channels(t)["pole_amt"])


def boat_local_to_world(local, t):
    """Boat-local point -> world, applying bob, rock and pitch so
    held props and standing figures ride the hull exactly."""
    t = _clamp_t(t)
    x, y, z = (float(local[0]), float(local[1]), float(local[2]))
    pitch = math.radians(boat_pitch(t))   # about y, bow down = -z at +x
    x, z = (x * math.cos(pitch) + z * math.sin(pitch),
            -x * math.sin(pitch) + z * math.cos(pitch))
    roll = math.radians(boat_rock(t))     # about x
    y, z = (y * math.cos(roll) - z * math.sin(roll),
            y * math.sin(roll) + z * math.cos(roll))
    bx, by, bz = boat_pos(t)
    return (bx + x, by + y, bz + z)


def ferryman_world(t):
    """World position of the ferryman's feet."""
    return boat_local_to_world(FERRYMAN_LOCAL, t)


def passenger_world(t):
    """World position of the passenger's seat base."""
    return boat_local_to_world(PASSENGER_LOCAL, t)


# ------------------------------------------------------------------ pole

def pole_phase(t):
    """Stroke phase (radians), continuous for the whole shot:
    the cut at t=4 lands mid-stroke and the phase never resets,
    so the stroke matches across the cut.  Winding down after
    the release scales amplitude (pole_amt), never phase."""
    return POLE_PHASE0 + _clamp_t(t) * 2 * math.pi / POLE_PERIOD


def pole_angle(t):
    """Pole angle from vertical, degrees; positive leans the top
    of the pole toward the bow (+x).  Swings with the stroke and
    settles near rest once the ferryman stops poling."""
    t = _clamp_t(t)
    amt = channels(t)["pole_amt"]
    return POLE_REST_ANGLE_DEG + POLE_STROKE_ANGLE_DEG \
        * math.sin(pole_phase(t)) * amt


def pole_dir(t):
    """Unit direction from pole tip (in water) to pole top,
    ferryman-local.  Slight -y tilt keeps the pole on the
    camera side of the hull."""
    a = math.radians(pole_angle(t))
    d = (math.sin(a), -0.05, math.cos(a))
    n = math.sqrt(sum(v * v for v in d))
    return tuple(v / n for v in d)


def pole_grip(t):
    """Near-hand target on the pole, ferryman-local xyz.

    The hand is locked to the pole and slides along it: grip
    distance from the water pivot breathes with the stroke
    (reach out / draw in), so the hand travels the pole rather
    than floating beside it.  Always within ARM_REACH of
    SHOULDER_LOCAL (tested every frame)."""
    t = _clamp_t(t)
    amt = channels(t)["pole_amt"]
    slide = GRIP_SLIDE_CENTER \
        + GRIP_SLIDE_AMP * math.cos(pole_phase(t)) * amt
    d = pole_dir(t)
    return tuple(POLE_PIVOT_LOCAL[i] + d[i] * slide for i in range(3))



def pole_state(t):
    """Pole tip/top in ferryman-local and world space."""
    d = pole_dir(t)
    tip_local = tuple(POLE_PIVOT_LOCAL[i] - d[i] * 0.25
                      for i in range(3))
    top_local = tuple(POLE_PIVOT_LOCAL[i]
                      + d[i] * (POLE_LENGTH - 0.25) for i in range(3))
    # ferryman-local -> boat-local -> world
    def to_world(p):
        return boat_local_to_world(
            (FERRYMAN_LOCAL[0] + p[0], FERRYMAN_LOCAL[1] + p[1],
             FERRYMAN_LOCAL[2] + p[2]), t)
    return {
        "angle_deg": pole_angle(t),
        "phase": pole_phase(t),
        "dir": d,
        "grip": pole_grip(t),
        "tip_local": tip_local,
        "top_local": top_local,
        "tip_world": to_world(tip_local),
        "top_world": to_world(top_local),
        "grip_world": to_world(pole_grip(t)),
    }


def ferryman_lean_deg(t):
    """Torso lean into the stroke, degrees forward (+ toward bow);
    straightens into the hero hold."""
    t = _clamp_t(t)
    c = channels(t)
    stroke = 5.0 * math.sin(pole_phase(t) - 0.5) * c["pole_amt"]
    return (6.0 + stroke) * (1.0 - 0.75 * c["hero_hold"]) \
        + 1.5 * c["hero_hold"]


# ------------------------------------------------------------------ star

def _star_held_world(t):
    c = channels(t)
    local = lerp3(STAR_HELD_LOCAL, STAR_RAISED_LOCAL,
                  c["star_raise"])
    # gentle breathing sway while held, fading as it is raised
    sway = 0.012 * (1.0 - c["star_raise"]) \
        * math.sin(_clamp_t(t) * 1.9)
    local = (local[0], local[1] + sway, local[2]
             + 0.008 * math.sin(_clamp_t(t) * 2.3 + 1.0))
    return boat_local_to_world(local, t)


@lru_cache(maxsize=1)
def _release_state():
    """Star world position and velocity at the release instant,
    derived from the held path itself so the free path starts
    exactly where (and how) the held path ends: no pop."""
    eps = 1.0 / FPS
    p0 = _star_held_world(STAR_RELEASE_T)
    p1 = _star_held_world(STAR_RELEASE_T - eps)
    vel = tuple((p0[i] - p1[i]) / eps for i in range(3))
    return p0, vel


def star_pos(t):
    """Paper star, world xyz.

    Held (riding the boat, raised 6.8 -> release), then free:
    it keeps the boat's forward momentum (exponentially shed),
    floats up on an exponential approach, and drifts slowly
    with the night air.  Position and horizontal velocity are
    continuous at STAR_RELEASE_T; vertical lift starts gently."""
    t = _clamp_t(t)
    if t <= STAR_RELEASE_T:
        return _star_held_world(t)
    (x0, y0, z0), (vx, vy, _vz) = _release_state()
    tau = t - STAR_RELEASE_T
    shed = 1.2 * (1.0 - math.exp(-tau / 1.2))   # momentum distance
    drift = seg(t, STAR_RELEASE_T, DURATION)
    sway_env = tau / (tau + 0.5)                # 0 at release
    x = x0 + vx * shed + STAR_DRIFT[0] * drift \
        + 0.05 * sway_env * math.sin(tau * 1.15)
    y = y0 + vy * shed + STAR_DRIFT[1] * drift \
        + 0.04 * sway_env * math.sin(tau * 0.9 + 1.3)
    z = z0 + STAR_RISE * (1.0 - math.exp(-tau / STAR_RISE_TAU)) \
        + 0.03 * sway_env * math.sin(tau * 1.4 + 0.6)
    return (x, y, z)


def star_glow(t):
    """Star glow 0..1: warm while held, flares at release,
    settles bright for the hero hold; faint paper flicker."""
    t = _clamp_t(t)
    base = channels(t)["star_glow_base"]
    flicker = 0.03 * math.sin(t * 7.3) + 0.02 * math.sin(t * 11.7 + 2.0)
    return clamp01(base + flicker)


def passenger_hands(t):
    """Passenger hand targets, boat-local xyz per side.

    Both hands cradle the star from below while held; at release
    they open and reach after it briefly, then settle to the lap
    for the hero hold."""
    t = _clamp_t(t)
    c = channels(t)
    local = lerp3(STAR_HELD_LOCAL, STAR_RAISED_LOCAL,
                  c["star_raise"])
    cradle_l = (local[0] - 0.03, local[1] - 0.10, local[2] - 0.10)
    cradle_r = (local[0] - 0.03, local[1] + 0.10, local[2] - 0.10)
    reach_l = (STAR_RAISED_LOCAL[0] + 0.10,
               STAR_RAISED_LOCAL[1] - 0.16,
               STAR_RAISED_LOCAL[2] + 0.06)
    reach_r = (STAR_RAISED_LOCAL[0] + 0.10,
               STAR_RAISED_LOCAL[1] + 0.16,
               STAR_RAISED_LOCAL[2] + 0.06)
    lap_l = (PASSENGER_LOCAL[0] + 0.22, PASSENGER_LOCAL[1] - 0.14,
             DECK_Z + 0.34)
    lap_r = (PASSENGER_LOCAL[0] + 0.22, PASSENGER_LOCAL[1] + 0.14,
             DECK_Z + 0.34)
    reach = c["passenger_reach"]
    # reach peaks just after release, then eases to the lap
    settle = seg(t, 9.6, 11.0)
    left = lerp3(lerp3(cradle_l, reach_l, reach), lap_l, settle)
    right = lerp3(lerp3(cradle_r, reach_r, reach), lap_r, settle)
    return {"L": left, "R": right, "grip": c["passenger_grip"]}


# ------------------------------------------------------------------ face

_BLINK_CENTERS = (1.2, 3.6, 5.9, 9.8)


def blink(t, seed=0.0):
    """Eyelid closure 0..1, deterministic.  ``seed`` is a time
    offset in seconds shifting the whole schedule, so the two
    characters never blink in sync (use BLINK_SEED_* constants).
    No blink is scheduled across the release beat."""
    t = _clamp_t(t)
    value = 0.0
    for center in _BLINK_CENTERS:
        c = (center + float(seed)) % DURATION
        d = abs(t - c)
        if d < 0.09:
            value = max(value, 0.5 - 0.5 * math.cos(
                math.pi * (1.0 - d / 0.09)))
    return clamp01(value)


def ferryman_gaze_target(t):
    """World point the ferryman looks at: the river ahead while
    poling, drawn to the star as it is raised, then following
    the floating star up into the hero hold."""
    t = _clamp_t(t)
    bx, by, _bz = boat_pos(t)
    ahead = (bx + 2.4, by - 0.2, 0.85)
    return lerp3(ahead, star_pos(t),
                 channels(t)["ferryman_attention"])


def passenger_gaze_target(t):
    """World point the passenger looks at: mostly the star, with
    one glance back at the ferryman during the close two-shot."""
    t = _clamp_t(t)
    glance = seg(t, 5.2, 5.8) * (1.0 - seg(t, 6.2, 6.8))
    head = boat_local_to_world(
        (FERRYMAN_LOCAL[0], FERRYMAN_LOCAL[1],
         FERRYMAN_LOCAL[2] + FERRYMAN_HEIGHT - 0.18), t)
    return lerp3(star_pos(t), head, glance)


def gaze_targets(t):
    return {"ferryman": ferryman_gaze_target(t),
            "passenger": passenger_gaze_target(t)}


def facial_state(t):
    c = channels(t)
    return {
        "ferryman_blink": blink(t, BLINK_SEED_FERRYMAN),
        "passenger_blink": blink(t, BLINK_SEED_PASSENGER),
        "ferryman_wonder": c["ferryman_wonder"],
        "passenger_wonder": c["passenger_wonder"],
        "ferryman_gaze": ferryman_gaze_target(t),
        "passenger_gaze": passenger_gaze_target(t),
    }


# ------------------------------------------------------- water / lantern

def ripple_phase(t):
    """Water ripple phase in cycles, 0..1 wrapping (shader /
    displacement offset).  Ripples travel with the crossing:
    phase advances steadily and never resets at the cuts."""
    return (_clamp_t(t) * 0.55) % 1.0


def moon_shimmer(t):
    """Moon-reflection shimmer strength 0..1 on the water."""
    t = _clamp_t(t)
    return clamp01(0.55 + 0.28 * math.sin(t * 2.7)
                   + 0.14 * math.sin(t * 6.3 + 1.7))


def lantern_swing(t):
    """Lantern pendulum angle, degrees from vertical in the
    x-z plane (+ toward the bow).  Driven by the hull rock and
    the pole stroke, so it calms as the poling stops."""
    t = _clamp_t(t)
    amt = channels(t)["pole_amt"]
    return (6.5 * math.sin(t * 2 * math.pi / LANTERN_PERIOD + 0.9)
            * (0.65 + 0.35 * amt)
            + 0.6 * boat_rock(t))


def lantern_pos(t):
    """Lantern centre, boat-local and world."""
    a = math.radians(lantern_swing(t))
    local = (LANTERN_PIVOT_LOCAL[0] + LANTERN_LENGTH * math.sin(a),
             LANTERN_PIVOT_LOCAL[1],
             LANTERN_PIVOT_LOCAL[2] - LANTERN_LENGTH * math.cos(a))
    return {"local": local,
            "world": boat_local_to_world(local, t),
            "swing_deg": lantern_swing(t),
            "glow": channels(t)["lantern_glow"]}


# ---------------------------------------------------------------- camera

def camera_at(t):
    """Camera for time t: dict with shot index/name, world pos,
    world target and lens (mm).  Three shots, hard cuts at
    exactly 4.0 and 8.0; within a shot the move is smooth.
    All shots stay on the -y side of the river (axis kept), so
    the boat always travels screen-left to screen-right; shot 3
    is the reverse angle from the bow quarter, pulling back and
    up as the star rises.  Match on action: the pole stroke is
    mid-cycle at cut 1, the star releases just after cut 2."""
    t = _clamp_t(t)
    bx, by, _bz = boat_pos(t)
    if t < CUT_1_T:
        u = seg(t, 0.0, CUT_1_T)
        # wide: partial tracking, boat crosses the frame
        pos = (-0.75 + 0.30 * bx, -6.1 + 0.6 * u, 1.95 - 0.25 * u)
        target = (0.78 * bx, by, 0.95)
        lens = lerp(35.0, 38.0, u)
        shot = 0
    elif t < CUT_2_T:
        u = seg(t, CUT_1_T, CUT_2_T)
        # close two-shot: full tracking dolly-in
        pos = (bx + lerp(-0.30, -0.10, u), by - lerp(4.7, 4.3, u),
               lerp(1.45, 1.35, u))
        target = (bx - 0.30, by, 1.02)
        lens = 46.0
        shot = 1
    else:
        u = seg(t, CUT_2_T, DURATION)
        # reverse/wide hero from the bow quarter, pull back + rise
        pos = (bx + lerp(3.2, 3.9, u), by - lerp(3.4, 4.4, u),
               lerp(1.35, 1.90, u))
        boat_target = (bx, by, 1.0)
        target = lerp3(boat_target, star_pos(t),
                       0.35 * seg(t, STAR_RELEASE_T, 10.0))
        lens = lerp(40.0, 36.0, u)
        shot = 2
    name, t0, t1 = SHOTS[shot]
    return {"shot": shot, "name": name, "pos": pos,
            "target": target, "lens": lens,
            "t_start": t0, "t_end": t1}


# ------------------------------------------------- stop-on-twos sampling

def pose_time(t, hold_frames=2):
    """Quantise time for stop-motion holds.  hold_frames=2 at
    24 fps is stop-on-twos (12 poses/sec); hold_frames=1 is the
    smooth version.  Same performance data either way."""
    t = _clamp_t(t)
    if hold_frames <= 1:
        return t
    step = hold_frames / FPS
    return min(DURATION, math.floor(t / step) * step)


def validation_frame(t):
    """Plain-data frame: every channel and derived value the
    Blender builder needs at time t."""
    t = _clamp_t(t)
    c = channels(t)
    frame = {"time": t, "channels": c}
    frame["boat_pos"] = boat_pos(t)
    frame["boat_rock_deg"] = boat_rock(t)
    frame["boat_pitch_deg"] = boat_pitch(t)
    frame["pole"] = pole_state(t)
    frame["ferryman_lean_deg"] = ferryman_lean_deg(t)
    frame["ferryman_world"] = ferryman_world(t)
    frame["passenger_world"] = passenger_world(t)
    frame["passenger_hands"] = passenger_hands(t)
    frame["star_pos"] = star_pos(t)
    frame["star_glow"] = star_glow(t)
    frame["gaze"] = gaze_targets(t)
    frame["face"] = facial_state(t)
    frame["lantern"] = lantern_pos(t)
    frame["ripple_phase"] = ripple_phase(t)
    frame["moon_shimmer"] = moon_shimmer(t)
    frame["camera"] = camera_at(t)
    return frame


def sample_frame(frame_index, hold_frames=2):
    """Validation frame for an output frame index (0-based).
    hold_frames=2: stop-on-twos; hold_frames=1: smooth."""
    t = pose_time(frame_index / FPS, hold_frames)
    return validation_frame(t)

"""XSX Handmade System -- reusable stop-motion production techniques.

Built for Leap 2 (The First Light) but designed to be reused by every
future handmade world. Importing this module imports leap_seedkeeper
for its geometry helpers only -- import is scene-safe (no delete, no
material creation); the destructive reset happens in
leap_seedkeeper.reset_scene(), called from build entries.
Everything here is world-agnostic:

  ReplacementFaces  Laika-style replacement animation: sculpted mouth /
                    brow / eye variants swapped per beat (hide_render
                    keyframes), originals hidden only where replaced.
  ClothChain        segmented felt cloth (scarf tails, coat tails, fox
                    scarf) driven by a damped-spring follow-through
                    solver: wind + body drive in, lagged joint angles
                    out. Handmade felt panels, not a cloth sim -- that
                    is the stop-motion look and it never explodes.
  Cascade           timed emissive/light ramps (village windows lighting
                    one by one, string bulbs, aurora) from one schedule.
  Snowfall          looping stop-motion snowflakes.
  Bunting           catenary string + cloth flags that flutter.
  SmokePuffs        looping chimney smoke.
  set_constant()    stop-motion held-pose interpolation for objects,
                    lights AND material node trees.
"""
import math, random
import bpy
from mathutils import Vector
import leap_seedkeeper as L

scene = L.scene
empty, ellipsoid, ico, box, cyl, tube = (L.empty, L.ellipsoid, L.ico,
                                         L.box, L.cyl, L.tube)
curve_tube, torus, mat = L.curve_tube, L.torus, L.mat
clamp01, smooth, seg, lerp, lerp3, key = (L.clamp01, L.smooth, L.seg,
                                          L.lerp, L.lerp3, L.key)


def set_constant():
    """Held stop-motion poses everywhere, incl. material animation."""
    owners = list(bpy.data.objects) + list(bpy.data.lights)
    owners += [m.node_tree for m in bpy.data.materials if m.use_nodes]
    for owner in owners:
        ad = getattr(owner, "animation_data", None)
        if ad and ad.action:
            for fc in L._all_fcurves(ad.action):
                for kp in fc.keyframe_points:
                    kp.interpolation = 'CONSTANT'


# ------------------------------------------------------- replacement faces
class ReplacementFaces:
    """Swap sculpted face variants per story beat.

    originals: dict name -> [objects] (e.g. {"mouth": [...], "brows": [...]})
    add_variant(name, objects, hides=[original-group names to hide])
    schedule: [(t_start, t_end, variant_name), ...]; outside the schedule
    the neutral original face shows.
    """

    def __init__(self, originals):
        self.originals = originals
        self.variants = {}          # name -> (objects, hides)
        self.schedule = []

    def add_variant(self, name, objects, hides=()):
        self.variants[name] = (list(objects), list(hides))
        for o in objects:
            o.hide_render = True
            o.hide_viewport = True
        return objects

    def set_schedule(self, schedule):
        self.schedule = list(schedule)

    def active(self, t):
        for a, b, name in self.schedule:
            if a <= t < b:
                return name
        return None

    def apply(self, t, frame):
        name = self.active(t)
        hidden_groups = set()
        if name and name in self.variants:
            hidden_groups = set(self.variants[name][1])
        for gname, objs in self.originals.items():
            hide = gname in hidden_groups
            for o in objs:
                o.hide_render = hide
                o.hide_viewport = hide
                o.keyframe_insert("hide_render", frame=frame)
        for vname, (objs, _h) in self.variants.items():
            hide = (vname != name)
            for o in objs:
                o.hide_render = hide
                o.hide_viewport = hide
                o.keyframe_insert("hide_render", frame=frame)
        return name


# ------------------------------------------------------------- cloth chain
def cloth_chain_step(state, targets, stiffness, damping, dt, seg_len,
                     max_angle=1.25, max_vel=7.0, max_bend=0.62,
                     min_dist=None, substeps=2):
    """One pure-math cloth-chain solver step (no bpy; unit-testable).

    state:   [[ax, az, vx, vz], ...] per joint (mutated in place)
    targets: [(tx, tz), ...] spring targets per joint

    Stability: semi-implicit Euler in `substeps` substeps, a damping
    floor (zeta >= 0.30 of critical, so a too-low damping value can
    never ring forever), and hard angle/velocity clamps -- a gust or
    drive spike cannot explode the chain at stop-motion dt=1/12.

    Self-collision avoidance: neighbour bend limit (adjacent segments
    cannot fold back through each other) plus a min-distance pass:
    non-adjacent segment midpoints, projected from cumulative joint
    angles, are pushed apart to at least `min_dist` (default
    1.85 * seg_len; a straight chain sits at 2.0 * seg_len, so this
    only fires on a hard fold) by nudging the later joint's angle
    and bleeding
    its velocity. Approximate (angle-space, not mesh collision) --
    right scale for felt panels that must never visibly interpenetrate.
    """
    if min_dist is None:
        min_dist = 1.85 * seg_len
    damp = max(damping, 0.60 * math.sqrt(max(stiffness, 0.0)))
    h = dt / max(1, substeps)
    for _ in range(max(1, substeps)):
        for st, (tx, tz) in zip(state, targets):
            for axis, target in ((0, tx), (1, tz)):
                acc = stiffness * (target - st[axis]) \
                    - damp * st[axis + 2]
                st[axis + 2] = max(-max_vel, min(max_vel,
                                                 st[axis + 2] + acc * h))
                st[axis] = max(-max_angle, min(max_angle,
                                               st[axis] + st[axis + 2] * h))
    # neighbour bend limit: no segment folds through its neighbour
    for i in range(1, len(state)):
        for axis in (0, 1):
            diff = state[i][axis] - state[i - 1][axis]
            if abs(diff) > max_bend:
                state[i][axis] = state[i - 1][axis] \
                    + math.copysign(max_bend, diff)
                state[i][axis + 2] *= 0.5
    # min-distance between non-adjacent segment midpoints
    for _ in range(2):
        pts, cum_x, cum_z, px, py, pz = [], 0.0, 0.0, 0.0, 0.0, 0.0
        scale = 1.9 / max(1, len(state))
        for st in state:
            cum_x += st[0] * scale
            cum_z += st[1] * scale
            # segment direction from cumulative rot-x / rot-z
            dx = math.sin(cum_z)
            dy = math.sin(cum_x) * math.cos(cum_z)
            dz = -math.cos(cum_x) * math.cos(cum_z)
            pts.append((px + dx * seg_len * 0.5, py + dy * seg_len * 0.5,
                        pz + dz * seg_len * 0.5))
            px += dx * seg_len; py += dy * seg_len; pz += dz * seg_len
        moved = False
        for i in range(len(pts)):
            for j in range(i + 2, len(pts)):
                ddx = pts[j][0] - pts[i][0]
                ddy = pts[j][1] - pts[i][1]
                ddz = pts[j][2] - pts[i][2]
                dist = math.sqrt(ddx * ddx + ddy * ddy + ddz * ddz)
                if dist < min_dist:
                    deficit = (min_dist - dist) / max(seg_len, 1e-6)
                    # Straighten the later joint toward zero bend --
                    # that is what actually separates folded midpoints
                    # (pushing along the offset curls it tighter).
                    for axis, gain in ((1, 0.35), (0, 0.20)):
                        state[j][axis] -= math.copysign(
                            deficit * gain, state[j][axis] or 1.0)
                        state[j][axis] = max(-max_angle, min(
                            max_angle, state[j][axis]))
                    state[j][2] *= 0.6
                    state[j][3] *= 0.6
                    moved = True
        if not moved:
            break
    return state


class ClothChain:
    """Segmented felt cloth with spring follow-through.

    Joints hang from root_parent; each segment is a felt panel box.
    update() runs a damped spring per joint: wind + drive (body motion)
    push the chain, stiffness/damping/lag make the tip trail behind --
    classic stop-motion cloth feel, fully deterministic.
    """

    def __init__(self, name, root_parent, start, count, seg_len, width,
                 material, thick=0.030, droop=(0.0, 0.02), taper=0.82,
                 stiffness=26.0, damping=4.2, phase=0.0):
        self.name = name
        self.count = count
        self.seg_len = seg_len
        self.stiffness = stiffness
        self.damping = damping
        self.phase = phase
        self.joints = []
        self.state = [[0.0, 0.0, 0.0, 0.0] for _ in range(count)]  # x,z,vx,vz
        parent = root_parent
        pos = Vector(start)
        w = width
        for i in range(count):
            j = empty(f"{name}Joint{i}", tuple(pos), parent)
            mid = pos + Vector((droop[0] * 0.5, droop[1] * 0.5,
                                -seg_len * 0.5))
            box(f"{name}Seg{i}", tuple(mid), (w, thick, seg_len * 1.12),
                material, j, bevel=min(0.016, thick * 0.45))
            if i == count - 1:      # fringe teeth on the last panel
                for k in range(4):
                    fx = pos.x + (k - 1.5) * w * 0.24
                    tube(f"{name}Fringe{k}",
                         [(fx, pos.y + droop[1], pos.z - seg_len),
                          (fx, pos.y + droop[1] + 0.008,
                           pos.z - seg_len - 0.045)],
                         0.006, material, j, sides=6)
            self.joints.append(j)
            parent = j
            pos = pos + Vector((droop[0], droop[1], -seg_len))
            w *= taper

    def update(self, t, frame, wind=0.3, drive_x=0.0, drive_z=0.0,
               dt=1.0 / 12.0):
        gust = wind * (0.75 + 0.45 * math.sin(t * 2.3 + self.phase)
                       + 0.25 * math.sin(t * 5.1 + self.phase * 2.0))
        targets = []
        for i in range(self.count):
            lag = i / max(1, self.count - 1)
            # target angle: wind lifts panels back (+x rot), drive swings z
            tx = 0.55 * gust * (0.35 + 0.85 * lag) + drive_x * (0.4 + lag)
            tz = 0.38 * gust * math.sin(t * 3.1 + self.phase + i * 0.9) \
                + drive_z * (0.4 + lag)
            targets.append((tx, tz))
        cloth_chain_step(self.state, targets, self.stiffness,
                         self.damping, dt, self.seg_len)
        for j, st in zip(self.joints, self.state):
            key(j, frame, rot=(st[0] / max(1, self.count) * 1.9, 0.0,
                               st[1] / max(1, self.count) * 1.9))


# ----------------------------------------------------------------- cascade
class Cascade:
    """Timed ramps for emissive materials and lights from one schedule.

    register_socket(bsdf, t_on, lo, hi): emission strength ramp.
    register_light(light_obj, t_on, lo, hi): energy ramp.
    """

    def __init__(self, ramp=0.35):
        self.items = []             # (kind, target, t_on, lo, hi)
        self.ramp = ramp

    def register_socket(self, material, t_on, lo=0.02, hi=2.6):
        bsdf = material.node_tree.nodes["Principled BSDF"]
        self.items.append(("socket", bsdf.inputs["Emission Strength"],
                           t_on, lo, hi))
        return material

    def register_light(self, light, t_on, lo=0.0, hi=3.0):
        self.items.append(("light", light, t_on, lo, hi))
        return light

    def apply(self, t, frame):
        for kind, target, t_on, lo, hi in self.items:
            f = seg(t, t_on, t_on + self.ramp)
            # tiny handmade flicker while a lamp catches
            flick = 1.0
            if 0.0 < f < 1.0:
                flick = 0.82 + 0.18 * math.sin(t * 47.0 + t_on * 31.0)
            val = lerp(lo, hi, f) * flick
            if kind == "socket":
                target.default_value = val
                target.keyframe_insert("default_value", frame=frame)
            else:
                target.data.energy = val
                target.data.keyframe_insert("energy", frame=frame)


# ---------------------------------------------------------------- snowfall
class Snowfall:
    def __init__(self, count=64, bounds=(-3.4, 3.4, -2.2, 2.6, 0.1, 3.6),
                 material=None, seed=7):
        rng = random.Random(seed)
        self.flakes = []
        x0, x1, y0, y1, z0, z1 = bounds
        for i in range(count):
            base = (rng.uniform(x0, x1), rng.uniform(y0, y1),
                    rng.uniform(z0, z1))
            r = rng.uniform(0.008, 0.019)
            f = ellipsoid(f"Snow{i}", base, (r, r, r * 0.8), material,
                          seg=8, rings=6)
            self.flakes.append((f, base, rng.uniform(0.22, 0.42),
                                rng.uniform(0, 6.28)))

    def apply(self, t, frame, wind=0.3):
        for f, base, speed, ph in self.flakes:
            z = 3.6 - ((3.6 - base[2] + t * speed) % 3.5)
            key(f, frame, loc=(
                base[0] + math.sin(t * 0.9 + ph) * 0.14 + wind * t * 0.05,
                base[1] + math.cos(t * 0.7 + ph) * 0.08, z))


# ----------------------------------------------------------------- bunting
class Bunting:
    """Catenary string with fluttering cloth flags between two points."""

    def __init__(self, name, a, b, sag, flag_mats, n=9, flag=0.13):
        a, b = Vector(a), Vector(b)
        pts = []
        for i in range(13):
            f = i / 12
            p = a.lerp(b, f)
            p.z -= sag * 4 * f * (1 - f)
            pts.append(tuple(p))
        curve_tube(f"{name}String", pts, 0.008, L.BARK_D)
        self.flags = []
        for i in range(n):
            f = (i + 0.5) / n
            p = a.lerp(b, f)
            p.z -= sag * 4 * f * (1 - f)
            g = empty(f"{name}Flag{i}", tuple(p))
            # triangle-ish felt flag: two stacked tapering boxes
            box(f"{name}FlagTop{i}", (p.x, p.y, p.z - flag * 0.28),
                (flag, 0.014, flag * 0.56), flag_mats[i % len(flag_mats)],
                g, bevel=0.006)
            box(f"{name}FlagTip{i}", (p.x, p.y, p.z - flag * 0.78),
                (flag * 0.45, 0.014, flag * 0.5),
                flag_mats[i % len(flag_mats)], g, bevel=0.006)
            self.flags.append((g, i))

    def apply(self, t, frame, wind=0.3):
        for g, i in self.flags:
            key(g, frame, rot=(
                math.sin(t * 4.2 + i * 1.3) * 0.30 * (0.4 + wind),
                0, math.cos(t * 3.4 + i * 0.9) * 0.18 * (0.4 + wind)))


# -------------------------------------------------------------- smoke puffs
class SmokePuffs:
    def __init__(self, name, origin, material, n=5, rise=0.85, period=2.6):
        self.origin = Vector(origin)
        self.period = period
        self.rise = rise
        self.puffs = []
        for i in range(n):
            p = ico(f"{name}Puff{i}", tuple(self.origin),
                    (0.09, 0.09, 0.08), material, subdiv=2, jitter=0.25)
            self.puffs.append((p, i / n))

    def apply(self, t, frame, wind=0.3):
        for p, off in self.puffs:
            f = ((t / self.period) + off) % 1.0
            s = 0.35 + f * 0.95
            key(p, frame,
                loc=(self.origin.x + f * (0.35 + wind * 0.5)
                     + math.sin(f * 9.0 + off * 7.0) * 0.05,
                     self.origin.y + f * 0.10,
                     self.origin.z + f * self.rise),
                scale=(s, s, s * 0.85))

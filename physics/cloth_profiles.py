"""Material-profile cloth on top of the existing verlet core.

``physics.verlet`` / ``physics.cloth_solver`` already solve one cloth
well; what scenes kept re-inventing was *which numbers make a scarf a
scarf and a coat a coat*, plus a render-friendly way to ask for frame
N without simulating frames 0..N-1 in the caller.  This module adds
exactly that, and nothing about drawing:

* :data:`PROFILES` -- named materials (scarf, coat, dress, cape,
  ribbon, flag, felt) as immutable :class:`ClothMaterial` values:
  mass, damping, stretch / bend / shear stiffness, wind response,
  gravity scale, thickness, solver iterations and substeps.
* :class:`ClothSim` -- a chain or grid cloth stepped on a *fixed*
  timestep (accumulator in, whole fixed steps out, so 30 Hz and
  144 Hz callers see the same cloth), each fixed step split into the
  profile's substeps.  Distance + bend (+ shear on grids) constraints,
  wind, pinning / moving anchors, body collision via the analytic
  colliders in ``physics.collision``, and an approximate
  self-collision pass (non-neighbour points pushed apart to the
  material thickness -- enough to stop a scarf tail folding through
  itself, not a cloth-cloth solver).
* :class:`ClothBake` -- deterministic bake cache: simulate once,
  then ``frame_at(t)`` / ``sample(t)`` in any order (scrubbing,
  loops, held frames) with no re-simulation.  Same profile, wind,
  anchors and seed inputs reproduce the bake bit for bit.

Units follow the rest of ``physics``: character space, y down,
seconds.  Pure python, no rendering imports.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace

from physics.collision import resolve_all
from physics.verlet import BendConstraint, Constraint, Point
from physics.wind import WindField

GRAVITY = 5.2            # matches physics.cloth_solver.GRAVITY
REFERENCE_DT = 1.0 / 60.0  # damping is quoted per reference step


@dataclass(frozen=True)
class ClothMaterial:
    """One fabric.  ``damping`` is velocity retained per 1/60 s."""

    name: str
    mass: float = 1.0
    damping: float = 0.985
    stretch_stiffness: float = 1.0
    bend_stiffness: float = 0.35
    bend_straightness: float = 0.96   # see BendConstraint: keep >= 0.95
    shear_stiffness: float = 0.6
    wind_response: float = 1.0        # 0 = ignores wind entirely
    gravity_scale: float = 1.0
    thickness: float = 0.02           # collision / self-collision radius
    iterations: int = 6               # constraint passes per substep
    substeps: int = 2                 # substeps per fixed step
    self_collision: float = 0.0       # min non-neighbour separation;
    #                                   0 disables the pass

    def __post_init__(self):
        if self.mass <= 0:
            raise ValueError("mass must be positive")
        if not 0.0 <= self.damping <= 1.0:
            raise ValueError("damping must be in [0, 1]")
        for field in ("stretch_stiffness", "bend_stiffness",
                      "shear_stiffness"):
            if not 0.0 <= getattr(self, field) <= 1.0:
                raise ValueError(f"{field} must be in [0, 1]")
        if not 0.5 < self.bend_straightness <= 1.0:
            raise ValueError("bend_straightness must be in (0.5, 1]")
        if self.thickness < 0 or self.self_collision < 0:
            raise ValueError("thickness/self_collision must be >= 0")
        if self.iterations < 1 or self.substeps < 1:
            raise ValueError("iterations and substeps must be >= 1")

    def with_overrides(self, **kw):
        """A copy with scene-specific tweaks; the profile stays intact."""
        return replace(self, **kw)


# The numbers are the art direction: a ribbon is nearly all wind, felt
# barely answers it and holds a fold, a flag is pinned stiff and light
# enough to stream, a coat is heavy and settles fast.
PROFILES = {
    "scarf": ClothMaterial(
        "scarf", mass=0.55, damping=0.988, bend_stiffness=0.22,
        wind_response=1.35, gravity_scale=0.82, thickness=0.02,
        iterations=6, substeps=2, self_collision=0.045),
    "coat": ClothMaterial(
        "coat", mass=1.9, damping=0.962, bend_stiffness=0.55,
        shear_stiffness=0.8, wind_response=0.38, gravity_scale=1.05,
        thickness=0.035, iterations=8, substeps=2,
        self_collision=0.06),
    "dress": ClothMaterial(
        "dress", mass=0.95, damping=0.978, bend_stiffness=0.34,
        shear_stiffness=0.55, wind_response=0.85, gravity_scale=0.95,
        thickness=0.025, iterations=7, substeps=2,
        self_collision=0.05),
    "cape": ClothMaterial(
        "cape", mass=1.25, damping=0.972, bend_stiffness=0.42,
        shear_stiffness=0.7, wind_response=0.95, gravity_scale=0.9,
        thickness=0.03, iterations=8, substeps=3,
        self_collision=0.055),
    "ribbon": ClothMaterial(
        "ribbon", mass=0.28, damping=0.992, bend_stiffness=0.12,
        wind_response=1.8, gravity_scale=0.55, thickness=0.012,
        iterations=5, substeps=3, self_collision=0.03),
    "flag": ClothMaterial(
        "flag", mass=0.7, damping=0.98, stretch_stiffness=1.0,
        bend_stiffness=0.3, shear_stiffness=0.75, wind_response=1.5,
        gravity_scale=0.7, thickness=0.015, iterations=7, substeps=3,
        self_collision=0.04),
    "felt": ClothMaterial(
        "felt", mass=1.5, damping=0.94, bend_stiffness=0.8,
        bend_straightness=0.99, shear_stiffness=0.9,
        wind_response=0.22, gravity_scale=1.1, thickness=0.045,
        iterations=8, substeps=1, self_collision=0.08),
}


def profile_names():
    return tuple(sorted(PROFILES))


def get_profile(name):
    """Look a material up by name (``ClothMaterial`` passes through)."""
    if isinstance(name, ClothMaterial):
        return name
    try:
        return PROFILES[name]
    except KeyError:
        raise KeyError(
            f"unknown cloth profile {name!r}; have {profile_names()}"
        ) from None


def _wind_sampler(wind):
    """Normalise WindField / (fx, fy) / callable(x, y, t) / None."""
    if wind is None:
        return lambda x, y, t: (0.0, 0.0)
    if isinstance(wind, WindField):
        return wind.sample
    if callable(wind):
        return wind
    fx, fy = wind
    return lambda x, y, t: (float(fx), float(fy))


class ClothBake:
    """Baked frames with random access; frame 0 is the rest state."""

    def __init__(self, frames, fps, profile_name=""):
        if fps <= 0:
            raise ValueError("fps must be positive")
        if not frames:
            raise ValueError("a bake needs at least one frame")
        self.frames = tuple(tuple(frame) for frame in frames)
        self.fps = float(fps)
        self.profile_name = profile_name

    def __len__(self):
        return len(self.frames)

    def __getitem__(self, index):
        return self.frames[index]

    @property
    def duration(self):
        return (len(self.frames) - 1) / self.fps

    def frame_at(self, t):
        """Nearest baked frame at time ``t`` (clamped to the bake)."""
        i = int(round(max(0.0, t) * self.fps))
        return self.frames[min(i, len(self.frames) - 1)]

    def sample(self, t):
        """Linearly interpolated positions at time ``t``."""
        pos = min(max(0.0, t) * self.fps, len(self.frames) - 1)
        lo = int(math.floor(pos))
        hi = min(lo + 1, len(self.frames) - 1)
        f = pos - lo
        if f == 0.0 or lo == hi:
            return self.frames[lo]
        return tuple(
            (ax + (bx - ax) * f, ay + (by - ay) * f)
            for (ax, ay), (bx, by) in zip(self.frames[lo],
                                          self.frames[hi]))


class ClothSim:
    """A profile-driven cloth: fixed timestep, substeps, anchors.

    Build with :meth:`chain` (scarf tail, ribbon, cape centreline) or
    :meth:`grid` (coat skirt, dress, flag), or pass explicit points
    and constraints.  ``wind`` accepts a ``WindField``, a constant
    ``(fx, fy)`` acceleration, a callable ``(x, y, t) -> (fx, fy)``,
    or ``None`` for still air.  ``exposure`` is per-point wind
    exposure 0..1 (free edges flutter, cloth on the body does not).
    """

    def __init__(self, points, constraints, profile="scarf", wind=None,
                 exposure=None, fixed_dt=REFERENCE_DT, gravity=GRAVITY,
                 extra_force=(0.0, 0.0)):
        if fixed_dt <= 0:
            raise ValueError("fixed_dt must be positive")
        self.profile = get_profile(profile)
        self.points = list(points)
        self.constraints = list(constraints)
        if not self.points:
            raise ValueError("cloth needs at least one point")
        self._wind = _wind_sampler(wind)
        self.wind = wind
        self.fixed_dt = float(fixed_dt)
        self.gravity = float(gravity)
        self.extra_force = (float(extra_force[0]),
                            float(extra_force[1]))
        self.exposure = ([float(e) for e in exposure]
                         if exposure is not None
                         else [1.0] * len(self.points))
        if len(self.exposure) != len(self.points):
            raise ValueError("exposure must match the point count")
        # pairs joined by a constraint are neighbours: self-collision
        # must not fight the weave that holds them at rest length
        index = {id(p): i for i, p in enumerate(self.points)}
        self._neighbours = set()
        for con in self.constraints:
            inner = getattr(con, "inner", con)
            a, b = index.get(id(inner.a)), index.get(id(inner.b))
            if a is not None and b is not None:
                self._neighbours.add((min(a, b), max(a, b)))
        self.time = 0.0
        self._accumulator = 0.0
        self._initial = self._snapshot_full()
        self._bake_cache = {}

    # -- construction -------------------------------------------------
    @classmethod
    def chain(cls, points_xy, profile="scarf", pinned=(0,), **kw):
        mat = get_profile(profile)
        pts = [Point(x, y, pinned=(i in pinned), mass=mat.mass,
                     radius=mat.thickness, drag=mat.damping)
               for i, (x, y) in enumerate(points_xy)]
        cons = [Constraint(pts[i], pts[i + 1],
                           stiffness=mat.stretch_stiffness)
                for i in range(len(pts) - 1)]
        cons += [BendConstraint(pts[i], pts[i + 1], pts[i + 2],
                                straightness=mat.bend_straightness,
                                stiffness=mat.bend_stiffness)
                 for i in range(len(pts) - 2)]
        return cls(pts, cons, profile=mat, **kw)

    @classmethod
    def grid(cls, rows_xy, profile="coat", pinned_rows=(0,),
             pinned_points=(), **kw):
        mat = get_profile(profile)
        pinned_points = set(pinned_points)
        grid = [[Point(x, y,
                       pinned=(r in pinned_rows
                               or (r, c) in pinned_points),
                       mass=mat.mass, radius=mat.thickness,
                       drag=mat.damping)
                 for c, (x, y) in enumerate(row)]
                for r, row in enumerate(rows_xy)]
        if not grid or not grid[0]:
            raise ValueError("grid needs at least one row and column")
        cons = []
        rows, cols = len(grid), len(grid[0])
        for r in range(rows):
            if len(grid[r]) != cols:
                raise ValueError("grid rows must all be the same width")
            for c in range(cols):
                if c + 1 < cols:
                    cons.append(Constraint(
                        grid[r][c], grid[r][c + 1],
                        stiffness=mat.stretch_stiffness))
                if r + 1 < rows:
                    cons.append(Constraint(
                        grid[r][c], grid[r + 1][c],
                        stiffness=mat.stretch_stiffness))
                if r + 1 < rows and c + 1 < cols:
                    cons.append(Constraint(
                        grid[r][c], grid[r + 1][c + 1],
                        stiffness=mat.shear_stiffness))
                    cons.append(Constraint(
                        grid[r][c + 1], grid[r + 1][c],
                        stiffness=mat.shear_stiffness))
                if c + 2 < cols:      # horizontal bend resistance
                    cons.append(BendConstraint(
                        grid[r][c], grid[r][c + 1], grid[r][c + 2],
                        straightness=mat.bend_straightness,
                        stiffness=mat.bend_stiffness))
                if r + 2 < rows:      # vertical bend resistance
                    cons.append(BendConstraint(
                        grid[r][c], grid[r + 1][c], grid[r + 2][c],
                        straightness=mat.bend_straightness,
                        stiffness=mat.bend_stiffness))
        sim = cls([p for row in grid for p in row], cons,
                  profile=mat, **kw)
        sim.grid = grid
        sim.rows, sim.cols = rows, cols
        return sim

    # -- anchors --------------------------------------------------------
    def pin(self, index, x=None, y=None):
        p = self.points[index]
        p.pinned = True
        p.set_pin(p.x if x is None else x, p.y if y is None else y)
        return p

    def unpin(self, index):
        self.points[index].pinned = False

    def move_anchor(self, index, x, y):
        """Move a pinned point; the cloth trails and overshoots."""
        p = self.points[index]
        if not p.pinned:
            raise ValueError(f"point {index} is not pinned")
        p.set_pin(x, y)

    def set_anchors(self, anchors):
        """``{index: (x, y)}`` -- one call per body-pose update."""
        for index, (x, y) in anchors.items():
            self.move_anchor(index, x, y)

    # -- simulation -----------------------------------------------------
    def _snapshot_full(self):
        return tuple((p.x, p.y, p.px, p.py, p.pinned, p.pin_x, p.pin_y)
                     for p in self.points)

    def reset(self):
        for p, (x, y, px, py, pinned, pin_x, pin_y) in zip(
                self.points, self._initial):
            p.x, p.y, p.px, p.py = x, y, px, py
            p.pinned, p.pin_x, p.pin_y = pinned, pin_x, pin_y
        self.time = 0.0
        self._accumulator = 0.0

    def state(self):
        return tuple(p.pos for p in self.points)

    def kinetic_energy(self):
        return sum((p.x - p.px) ** 2 + (p.y - p.py) ** 2
                   for p in self.points if not p.pinned)

    def _self_collide(self):
        """Push non-neighbour points apart to the material separation.

        O(n^2) on purpose: these cloths are tens of points, and an
        exact pair loop is deterministic where a spatial hash with
        dict ordering would need care to stay so.
        """
        min_dist = self.profile.self_collision
        if min_dist <= 0:
            return 0
        hits = 0
        pts = self.points
        for i in range(len(pts)):
            for j in range(i + 1, len(pts)):
                if (i, j) in self._neighbours:
                    continue
                a, b = pts[i], pts[j]
                dx, dy = b.x - a.x, b.y - a.y
                dist = math.hypot(dx, dy)
                if dist >= min_dist:
                    continue
                if dist < 1e-9:      # folded exactly onto itself
                    dx, dy, dist = 1.0, 0.0, 1.0
                push = (min_dist - dist) / dist
                wa = 0.0 if a.pinned else 1.0 / a.mass
                wb = 0.0 if b.pinned else 1.0 / b.mass
                total = wa + wb
                if total == 0:
                    continue
                a.x -= dx * push * (wa / total)
                a.y -= dy * push * (wa / total)
                b.x += dx * push * (wb / total)
                b.y += dy * push * (wb / total)
                hits += 1
        return hits

    def _substep(self, dt, colliders):
        mat = self.profile
        # damping is quoted per REFERENCE_DT; rescale so substepping
        # changes accuracy, not how fast the cloth settles
        drag = mat.damping ** (dt / REFERENCE_DT)
        t = self.time
        for p, expo in zip(self.points, self.exposure):
            wx, wy = self._wind(p.x, p.y, t)
            wind_scale = expo * mat.wind_response
            # Point.integrate divides force by mass; multiply back so
            # mass shapes constraint weighting, not fall speed, and
            # wind_response alone decides how much wind moves it
            fx = (wx * wind_scale + self.extra_force[0]) * p.mass
            fy = (self.gravity * mat.gravity_scale
                  + wy * wind_scale + self.extra_force[1]) * p.mass
            p.drag = drag
            p.integrate(dt, fx, fy)
        for _ in range(mat.iterations):
            for con in self.constraints:
                con.satisfy()
            if colliders:
                resolve_all(self.points, colliders)
            self._self_collide()
        self.time += dt

    def step_fixed(self, colliders=(), anchor_fn=None):
        """Advance exactly one fixed step (profile substeps inside).

        ``anchor_fn(t)`` runs first and may move anchors / return a
        ``{index: (x, y)}`` mapping; ``colliders`` may be a sequence
        or a callable ``t -> sequence`` (a moving body).
        """
        if anchor_fn is not None:
            anchors = anchor_fn(self.time)
            if anchors:
                self.set_anchors(anchors)
        cols = colliders(self.time) if callable(colliders) else colliders
        dt = self.fixed_dt / self.profile.substeps
        for _ in range(self.profile.substeps):
            self._substep(dt, cols)
        return self.state()

    def step(self, dt, colliders=(), anchor_fn=None):
        """Advance by ``dt`` in whole fixed steps; remainder is kept.

        Returns how many fixed steps ran.  Leftover time carries to
        the next call, so the cloth is frame-rate independent.
        """
        if dt < 0:
            raise ValueError("dt must be >= 0")
        self._accumulator += dt
        steps = 0
        # epsilon: 1/30 at fixed 1/60 must be exactly two steps
        while self._accumulator >= self.fixed_dt - 1e-12:
            self.step_fixed(colliders=colliders, anchor_fn=anchor_fn)
            self._accumulator -= self.fixed_dt
            steps += 1
        if abs(self._accumulator) < 1e-12:
            self._accumulator = 0.0
        return steps

    def simulate(self, duration, colliders=(), anchor_fn=None):
        """Run ``duration`` seconds from the current state."""
        if duration < 0:
            raise ValueError("duration must be >= 0")
        steps = int(round(duration / self.fixed_dt))
        for _ in range(steps):
            self.step_fixed(colliders=colliders, anchor_fn=anchor_fn)
        return self.state()

    # -- bake cache -------------------------------------------------------
    def bake(self, duration, fps=24.0, colliders=(), anchor_fn=None,
             use_cache=True):
        """Bake from the rest state; cached, deterministic, scrubbable.

        The cache key covers duration/fps/profile and the identity of
        the anchor/collider callables, so re-baking the same shot is
        free and a changed anchor function re-bakes.  The sim is left
        reset to its rest state, not at the bake's end.
        """
        if duration < 0:
            raise ValueError("duration must be >= 0")
        if fps <= 0:
            raise ValueError("fps must be positive")
        key = (round(duration, 9), float(fps), self.profile.name,
               id(anchor_fn), id(colliders) if callable(colliders)
               else tuple(id(c) for c in colliders))
        if use_cache and key in self._bake_cache:
            return self._bake_cache[key]
        # one fixed step per baked frame at most: if fps is finer
        # than the fixed step, frames repeat rather than inventing
        # sub-fixed-step states the solver never produced
        steps_per_frame = max(1, int(round(1.0 / (fps * self.fixed_dt))))
        frame_count = int(round(duration * fps)) + 1
        self.reset()
        frames = [self.state()]
        for _ in range(frame_count - 1):
            for _ in range(steps_per_frame):
                self.step_fixed(colliders=colliders,
                                anchor_fn=anchor_fn)
            frames.append(self.state())
        baked = ClothBake(frames, fps, self.profile.name)
        if use_cache:
            self._bake_cache[key] = baked
        self.reset()
        return baked

    def clear_bake_cache(self):
        self._bake_cache.clear()

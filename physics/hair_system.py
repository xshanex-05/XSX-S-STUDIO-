"""Strand-group hair: clumps that sway, in held or smooth time.

Hair here is not thousands of strands; it is a handful of *groups*
(fringe, left fall, right fall, back mass...), each a bundle of
verlet chains sharing roots along the scalp.  Three forces shape a
group, in order of how much the eye notices them:

* spring to the rest shape -- hair remembers its styled silhouette,
  strongest near the root, loosest at the tip;
* gravity + wind -- the tip answers weather and head turns late,
  which is the whole follow-through read;
* clumping -- strands in a group are pulled toward the group's
  centreline at each segment, so the bundle moves as a sculpted
  lock (stop-motion hair is clumps, not fibres) instead of spraying.

Collision reuses ``physics.collision`` analytic shapes (a head
circle, shoulder capsules), so hair slides over the skull instead of
sinking into it.

Time comes in two flavours.  ``smooth`` exposes the simulated pose
every step.  ``held`` is the stop-motion read: the simulation still
runs at the fixed timestep, but the *exposed* pose only changes on
hold boundaries (default 12 poses/sec -- animation on twos at 24),
so a render sampling ``pose()`` gets stepped, handmade motion while
the underlying physics stays stable and deterministic.

Pure python; positions are character space, y down, seconds.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from physics.cloth_profiles import _wind_sampler
from physics.collision import resolve_all
from physics.verlet import BendConstraint, Constraint, Point

GRAVITY = 5.2
REFERENCE_DT = 1.0 / 60.0


@dataclass(frozen=True)
class HairGroupSpec:
    """One clump bundle: roots on the scalp, one styled fall."""

    name: str
    roots: tuple                 # ((x, y), ...) scalp anchor points
    length: float = 0.9          # root-to-tip rest length
    segments: int = 6            # points per strand (root included)
    direction: tuple = (0.0, 1.0)  # rest fall direction (y down)
    spread: float = 0.06         # sideways fan across the roots
    curl: float = 0.0            # rest sideways bow, -1..1-ish
    spring: float = 0.18         # rest-shape pull at the tip
    root_spring: float = 0.55    # rest-shape pull near the root
    bend_stiffness: float = 0.45
    damping: float = 0.97        # velocity retained per 1/60 s
    mass: float = 0.6
    gravity_scale: float = 0.85
    wind_response: float = 0.9
    clump: float = 0.35          # 0 = free strands, 1 = one lock
    thickness: float = 0.03
    colour: tuple = (40, 32, 28)

    def __post_init__(self):
        if not self.roots:
            raise ValueError("a hair group needs at least one root")
        if self.length <= 0 or self.segments < 2:
            raise ValueError("length > 0 and segments >= 2 required")
        if not 0.0 <= self.damping <= 1.0:
            raise ValueError("damping must be in [0, 1]")
        if not 0.0 <= self.clump <= 1.0:
            raise ValueError("clump must be in [0, 1]")
        if self.mass <= 0:
            raise ValueError("mass must be positive")


@dataclass
class _Strand:
    points: list
    rest_offsets: list           # rest position relative to the root
    phase: float                 # deterministic sway phase
    length_scale: float


@dataclass
class _Group:
    spec: HairGroupSpec
    strands: list = field(default_factory=list)
    constraints: list = field(default_factory=list)


class HairBake:
    """Baked hair poses with random access (see ClothBake's contract).

    Each frame is ``{group_name: (strand, ...)}`` where a strand is a
    tuple of ``(x, y)`` points root-to-tip.  In held mode consecutive
    frames repeat exactly -- that repetition *is* the stop-motion.
    """

    def __init__(self, frames, fps, mode):
        if fps <= 0 or not frames:
            raise ValueError("a bake needs fps > 0 and >= 1 frame")
        self.frames = tuple(frames)
        self.fps = float(fps)
        self.mode = mode

    def __len__(self):
        return len(self.frames)

    @property
    def duration(self):
        return (len(self.frames) - 1) / self.fps

    def frame_at(self, t):
        i = int(round(max(0.0, t) * self.fps))
        return self.frames[min(i, len(self.frames) - 1)]


class HairSystem:
    """All hair groups on one head, stepped on a fixed timestep.

    ``wind`` accepts the same shapes as ``ClothSim`` (WindField,
    constant tuple, callable, None).  ``mode`` is ``"smooth"`` or
    ``"held"``; ``hold_fps`` is the pose rate in held mode.  The
    seed only drives per-strand length/phase variation, so the same
    seed + inputs replay identically.
    """

    def __init__(self, groups, wind=None, mode="smooth", hold_fps=12.0,
                 fixed_dt=REFERENCE_DT, seed=11, gravity=GRAVITY,
                 sway=0.35, iterations=5):
        if mode not in ("smooth", "held"):
            raise ValueError("mode must be 'smooth' or 'held'")
        if hold_fps <= 0 or fixed_dt <= 0:
            raise ValueError("hold_fps and fixed_dt must be positive")
        specs = [g if isinstance(g, HairGroupSpec)
                 else HairGroupSpec(**g) for g in groups]
        if not specs:
            raise ValueError("hair needs at least one group")
        names = [g.name for g in specs]
        if len(set(names)) != len(names):
            raise ValueError(f"duplicate hair group names: {names}")
        self.mode = mode
        self.hold_fps = float(hold_fps)
        self.fixed_dt = float(fixed_dt)
        self.gravity = float(gravity)
        self.sway = float(sway)          # idle sway strength
        self.iterations = int(iterations)
        self._wind = _wind_sampler(wind)
        self.wind = wind
        rng = random.Random(seed)
        self.groups = [self._build(spec, rng) for spec in specs]
        self.time = 0.0
        self._accumulator = 0.0
        self._held_pose = self._pose_now()
        self._next_hold = 1.0 / self.hold_fps
        self._initial = self._snapshot_full()

    # -- construction -------------------------------------------------
    def _build(self, spec, rng):
        group = _Group(spec)
        dx, dy = spec.direction
        norm = math.hypot(dx, dy) or 1.0
        dx, dy = dx / norm, dy / norm
        px, py = -dy, dx                     # sideways
        n = len(spec.roots)
        for i, (rx, ry) in enumerate(spec.roots):
            fan = 0.0 if n == 1 else (i / (n - 1) - 0.5) * 2.0
            length_scale = rng.uniform(0.92, 1.08)
            phase = rng.uniform(0.0, math.tau)
            seg_len = spec.length * length_scale / (spec.segments - 1)
            points, offsets = [], []
            for s in range(spec.segments):
                f = s / (spec.segments - 1)
                # rest shape: fall + fan that opens toward the tip +
                # a curl bow that peaks mid-strand
                ox = (dx * seg_len * s
                      + px * (fan * spec.spread * f
                              + spec.curl * 0.18 * math.sin(math.pi * f)
                              * spec.length))
                oy = (dy * seg_len * s
                      + py * (fan * spec.spread * f
                              + spec.curl * 0.18 * math.sin(math.pi * f)
                              * spec.length))
                offsets.append((ox, oy))
                points.append(Point(rx + ox, ry + oy, pinned=(s == 0),
                                    mass=spec.mass,
                                    radius=spec.thickness,
                                    drag=spec.damping))
            for s in range(spec.segments - 1):
                group.constraints.append(
                    Constraint(points[s], points[s + 1]))
            for s in range(spec.segments - 2):
                group.constraints.append(BendConstraint(
                    points[s], points[s + 1], points[s + 2],
                    straightness=0.97,
                    stiffness=spec.bend_stiffness))
            group.strands.append(_Strand(points, offsets, phase,
                                         length_scale))
        return group

    # -- inspection -----------------------------------------------------
    def group(self, name):
        for group in self.groups:
            if group.spec.name == name:
                return group
        raise KeyError(f"no hair group {name!r}")

    def _pose_now(self):
        return {g.spec.name: tuple(
                    tuple(p.pos for p in strand.points)
                    for strand in g.strands)
                for g in self.groups}

    def pose(self):
        """The exposed pose: live in smooth mode, held in held mode."""
        if self.mode == "held":
            return self._held_pose
        return self._pose_now()

    def quantized_time(self, t):
        """The hold-boundary time ``t`` snaps to (identity if smooth)."""
        if self.mode == "smooth":
            return t
        return math.floor(t * self.hold_fps) / self.hold_fps

    def set_mode(self, mode, hold_fps=None):
        if mode not in ("smooth", "held"):
            raise ValueError("mode must be 'smooth' or 'held'")
        self.mode = mode
        if hold_fps is not None:
            if hold_fps <= 0:
                raise ValueError("hold_fps must be positive")
            self.hold_fps = float(hold_fps)
        # re-hold from here: current pose shows until the next boundary
        self._held_pose = self._pose_now()
        self._next_hold = (math.floor(self.time * self.hold_fps) + 1) \
            / self.hold_fps

    def kinetic_energy(self):
        return sum((p.x - p.px) ** 2 + (p.y - p.py) ** 2
                   for g in self.groups for s in g.strands
                   for p in s.points if not p.pinned)

    # -- roots / head motion ---------------------------------------------
    def move_roots(self, dx, dy):
        """Shift every root (head translation); strands trail behind."""
        for g in self.groups:
            for strand in g.strands:
                root = strand.points[0]
                root.set_pin(root.pin_x + dx, root.pin_y + dy)

    def set_roots(self, positions):
        """``{group_name: [(x, y), ...]}`` absolute root placement."""
        for name, roots in positions.items():
            group = self.group(name)
            if len(roots) != len(group.strands):
                raise ValueError(
                    f"group {name!r} has {len(group.strands)} strands, "
                    f"got {len(roots)} roots")
            for strand, (x, y) in zip(group.strands, roots):
                strand.points[0].set_pin(x, y)

    # -- simulation -------------------------------------------------------
    def _snapshot_full(self):
        return tuple(
            tuple((p.x, p.y, p.px, p.py, p.pin_x, p.pin_y)
                  for p in strand.points)
            for g in self.groups for strand in g.strands)

    def reset(self):
        flat = [strand for g in self.groups for strand in g.strands]
        for strand, saved in zip(flat, self._initial):
            for p, (x, y, px, py, pin_x, pin_y) in zip(strand.points,
                                                       saved):
                p.x, p.y, p.px, p.py = x, y, px, py
                p.pin_x, p.pin_y = pin_x, pin_y
        self.time = 0.0
        self._accumulator = 0.0
        self._held_pose = self._pose_now()
        self._next_hold = 1.0 / self.hold_fps

    def _step_fixed(self, colliders):
        t = self.time
        drag_scale = self.fixed_dt / REFERENCE_DT
        for g in self.groups:
            spec = g.spec
            for strand in g.strands:
                root = strand.points[0]
                for s, p in enumerate(strand.points):
                    if p.pinned:
                        p.integrate(self.fixed_dt, 0.0, 0.0)
                        continue
                    f = s / (spec.segments - 1)
                    wx, wy = self._wind(p.x, p.y, t)
                    # idle sway: a slow per-strand breath, stronger
                    # at the tip, so still air is never statue-still
                    sway_x = self.sway * f * math.sin(
                        1.7 * t + strand.phase)
                    fx = (wx * spec.wind_response * (0.35 + 0.65 * f)
                          + sway_x) * p.mass
                    fy = (self.gravity * spec.gravity_scale
                          + wy * spec.wind_response * f) * p.mass
                    p.drag = spec.damping ** drag_scale
                    p.integrate(self.fixed_dt, fx, fy)
                    # rest-shape spring: positional pull, root-stiff
                    # and tip-loose, scaled to the fixed step
                    spring = (spec.root_spring
                              + (spec.spring - spec.root_spring) * f)
                    ox, oy = strand.rest_offsets[s]
                    k = spring * min(1.0, self.fixed_dt / REFERENCE_DT)
                    # small per-step factor: at 60 steps/s even 0.012
                    # is a firm memory, and wind must be able to win
                    p.x += (root.pin_x + ox - p.x) * k * 0.012
                    p.y += (root.pin_y + oy - p.y) * k * 0.012
            for _ in range(self.iterations):
                for con in g.constraints:
                    con.satisfy()
                if spec.clump > 0 and len(g.strands) > 1:
                    self._clump(g)
                if colliders:
                    resolve_all(
                        [p for s in g.strands for p in s.points],
                        colliders)
        self.time += self.fixed_dt
        if self.mode == "held" and self.time >= self._next_hold - 1e-12:
            self._held_pose = self._pose_now()
            while self._next_hold <= self.time + 1e-12:
                self._next_hold += 1.0 / self.hold_fps

    @staticmethod
    def _clump(group):
        """Pull each segment ring toward its centreline (the lock)."""
        spec = group.spec
        strands = group.strands
        for s in range(1, spec.segments):
            cx = sum(st.points[s].x for st in strands) / len(strands)
            cy = sum(st.points[s].y for st in strands) / len(strands)
            # roots keep their fan; the lock tightens toward the tip
            k = spec.clump * 0.16 * (s / (spec.segments - 1))
            for st in strands:
                p = st.points[s]
                if not p.pinned:
                    p.x += (cx - p.x) * k
                    p.y += (cy - p.y) * k

    def step(self, dt, colliders=(), root_fn=None):
        """Advance ``dt`` in whole fixed steps; returns steps run.

        ``root_fn(t)`` may return an ``(dx, dy)`` head shift for this
        step or a ``{group: [(x, y), ...]}`` absolute placement;
        ``colliders`` may be a sequence or ``t -> sequence``.
        """
        if dt < 0:
            raise ValueError("dt must be >= 0")
        self._accumulator += dt
        steps = 0
        while self._accumulator >= self.fixed_dt - 1e-12:
            if root_fn is not None:
                moved = root_fn(self.time)
                if moved:
                    if isinstance(moved, dict):
                        self.set_roots(moved)
                    else:
                        self.move_roots(moved[0], moved[1])
            cols = (colliders(self.time) if callable(colliders)
                    else colliders)
            self._step_fixed(cols)
            self._accumulator -= self.fixed_dt
            steps += 1
        if abs(self._accumulator) < 1e-12:
            self._accumulator = 0.0
        return steps

    def simulate(self, duration, colliders=(), root_fn=None):
        if duration < 0:
            raise ValueError("duration must be >= 0")
        steps = int(round(duration / self.fixed_dt))
        for _ in range(steps):
            self.step(self.fixed_dt, colliders=colliders,
                      root_fn=root_fn)
        return self.pose()

    def bake(self, duration, fps=24.0, colliders=(), root_fn=None):
        """Deterministic bake from rest; held mode bakes held frames.

        Leaves the system reset to its rest state.
        """
        if duration < 0 or fps <= 0:
            raise ValueError("duration >= 0 and fps > 0 required")
        steps_per_frame = max(
            1, int(round(1.0 / (fps * self.fixed_dt))))
        frame_count = int(round(duration * fps)) + 1
        self.reset()
        frames = [self.pose()]
        for _ in range(frame_count - 1):
            for _ in range(steps_per_frame):
                self.step(self.fixed_dt, colliders=colliders,
                          root_fn=root_fn)
            frames.append(self.pose())
        baked = HairBake(frames, fps, self.mode)
        self.reset()
        return baked


def detective_hair(**kw):
    """A ready three-group head: fringe + two side falls.

    Coordinates follow the character space in ``physics.collision``
    (head around y 0..1.84); callers with another rig pass their own
    ``HairGroupSpec`` list to ``HairSystem`` instead.
    """
    groups = [
        HairGroupSpec(
            "fringe",
            roots=tuple((-0.42 + 0.21 * i, 0.28) for i in range(5)),
            length=0.55, segments=5, direction=(0.08, 1.0),
            spread=0.05, curl=0.25, clump=0.45),
        HairGroupSpec(
            "left-fall",
            roots=tuple((-0.62 + 0.07 * i, 0.35 + 0.16 * i)
                        for i in range(4)),
            length=1.15, segments=7, direction=(-0.22, 1.0),
            spread=0.09, curl=-0.3, clump=0.4),
        HairGroupSpec(
            "right-fall",
            roots=tuple((0.62 - 0.07 * i, 0.35 + 0.16 * i)
                        for i in range(4)),
            length=1.15, segments=7, direction=(0.22, 1.0),
            spread=0.09, curl=0.3, clump=0.4),
    ]
    return HairSystem(groups, **kw)

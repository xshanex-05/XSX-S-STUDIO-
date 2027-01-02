"""Deterministic core simulation solver for XSX Studio.

Before this module the core only *declared* physics/VFX (typed
schemas + a bake manifest that recorded bakes a backend ran).  This
module actually simulates, in pure Python with no Blender import:

- rigid bodies (spheres) with gravity, damping, restitution,
  friction, sphere/sphere impulse collision and plane/sphere
  colliders;
- cloth as a Verlet grid with structural + shear distance
  constraints, pinned vertices, wind, and plane/sphere collision;
- hair strands as Verlet chains whose root can be animated
  (``set_root`` each step), with plane/sphere collision;
- particle emitters with a seeded RNG, rate accumulation,
  lifetime/velocity randomness, drag, gravity factor and
  plane bounce.

Everything is deterministic: same inputs + same seed produce
bit-identical snapshots, which is what makes a bake hashable.
``run_bake`` samples any stepper/snapshot pair into a versioned
bake document; ``execute_bake`` runs one entry of a bake manifest
(``xsx.simulation.build_bake_manifest``) for real, writes the
frames into the entry cache directory and records the marker, so
``bake_status`` reports ``fresh`` because a simulation ran here,
not because a backend claimed it did.

Also here: ``FluidParticles`` (SPH-lite water) and
``SmokeParticles`` (buoyant particle smoke), both preview grade.
Honest limits (capability matrix stays Partial): collision shapes
are spheres/planes/boxes only, no mesh/convex collision, no
self-collision, no fire/combustion solver at all, water has no
surface reconstruction and smoke is not volumetric, and cloth/hair
are constraint chains, not a full finite-element / strand solver.
Blender remains the high-end backend; this is the portable
preview/bake solver every platform (Windows, Android companion,
CI) can run identically.  ``xsx.simulation.simulation_capabilities``
is the per-kind table UIs should show.
"""
from __future__ import annotations

import json
import math
import os
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional, Union

from .errors import (ValidationError, content_hash, finite, jsonable,
                     non_negative, positive, require_name, unit_interval,
                     vec3)
from .simulation import record_bake

BAKE_FORMAT = "xsx-sim-bake"
BAKE_VERSION = 1
FRAMES_FILE = "frames.json"

Vec3 = tuple[float, float, float]


def _add(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _scale(a: Vec3, s: float) -> Vec3:
    return (a[0] * s, a[1] * s, a[2] * s)


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _length(a: Vec3) -> float:
    return math.sqrt(_dot(a, a))


def _normalize(a: Vec3, field_name: str) -> Vec3:
    size = _length(a)
    if size == 0.0:
        raise ValidationError(f"{field_name} must not be the zero vector")
    return _scale(a, 1.0 / size)


def _dt(value: Any) -> float:
    dt = finite(value, "dt")
    if dt <= 0.0 or dt > 1.0:
        raise ValidationError(f"dt must be in (0, 1] seconds, got {dt}")
    return dt


# ---------------------------------------------------------------- colliders

@dataclass
class PlaneCollider:
    """Half-space: points with ``dot(normal, p) >= offset`` are free.

    A ground plane at z=0 is ``PlaneCollider((0, 0, 1), 0.0)``.
    """
    normal: Vec3 = (0.0, 0.0, 1.0)
    offset: float = 0.0
    restitution: float = 0.0
    friction: float = 0.5

    def __post_init__(self) -> None:
        self.normal = _normalize(vec3(self.normal, "plane normal"),
                                 "plane normal")
        self.offset = finite(self.offset, "plane offset")
        self.restitution = unit_interval(self.restitution,
                                         "plane restitution")
        self.friction = non_negative(self.friction, "plane friction")

    def penetration(self, point: Vec3, radius: float) -> float:
        """Depth the sphere at ``point`` sinks into the half-space."""
        return self.offset + radius - _dot(self.normal, point)


@dataclass
class SphereCollider:
    center: Vec3
    radius: float
    restitution: float = 0.0
    friction: float = 0.5

    def __post_init__(self) -> None:
        self.center = vec3(self.center, "sphere center")
        self.radius = positive(self.radius, "sphere radius")
        self.restitution = unit_interval(self.restitution,
                                         "sphere restitution")
        self.friction = non_negative(self.friction, "sphere friction")


@dataclass
class BoxCollider:
    """Axis-aligned box (mesh-proxy collider): centre + half extents."""
    center: Vec3
    half_extents: Vec3
    restitution: float = 0.0
    friction: float = 0.5

    def __post_init__(self) -> None:
        self.center = vec3(self.center, "box center")
        self.half_extents = vec3(self.half_extents, "box half_extents")
        if any(v <= 0 for v in self.half_extents):
            raise ValidationError("box half_extents must be positive")
        self.restitution = unit_interval(self.restitution,
                                         "box restitution")
        self.friction = non_negative(self.friction, "box friction")

    def closest(self, point: Vec3) -> Vec3:
        return tuple(max(c - e, min(c + e, p))  # type: ignore[return-value]
                     for c, e, p in zip(self.center, self.half_extents,
                                        point))


Collider = Union[PlaneCollider, SphereCollider, BoxCollider]


def _push_out(point: Vec3, radius: float,
              colliders: list[Collider]) -> Vec3:
    """Move a Verlet point out of every collider (positional only)."""
    for collider in colliders:
        if isinstance(collider, PlaneCollider):
            depth = collider.penetration(point, radius)
            if depth > 0.0:
                point = _add(point, _scale(collider.normal, depth))
        elif isinstance(collider, SphereCollider):
            delta = _sub(point, collider.center)
            dist = _length(delta)
            reach = collider.radius + radius
            if dist < reach:
                normal = (_scale(delta, 1.0 / dist) if dist > 0.0
                          else (0.0, 0.0, 1.0))
                point = _add(collider.center, _scale(normal, reach))
        else:  # BoxCollider
            closest = collider.closest(point)
            delta = _sub(point, closest)
            dist = _length(delta)
            if dist >= radius:
                continue
            if dist > 0.0:
                point = _add(closest, _scale(delta, radius / dist))
            else:  # centre inside box: exit along smallest penetration
                local = [abs(point[i] - collider.center[i])
                         - collider.half_extents[i] for i in range(3)]
                axis = max(range(3), key=lambda i: local[i])
                sign = 1.0 if point[axis] >= collider.center[axis] else -1.0
                moved = list(point)
                moved[axis] = (collider.center[axis]
                               + sign * (collider.half_extents[axis]
                                         + radius))
                point = tuple(moved)  # type: ignore[assignment]
    return point


# ---------------------------------------------------------------- rigid

@dataclass
class RigidBody:
    """A dynamic sphere.  ``radius`` is the collision shape; the
    visual mesh is an asset a backend draws at ``position``."""
    id: str
    position: Vec3
    velocity: Vec3 = (0.0, 0.0, 0.0)
    radius: float = 0.5
    mass_kg: float = 1.0
    restitution: float = 0.1
    friction: float = 0.5
    linear_damping: float = 0.04
    use_gravity: bool = True
    kinematic: bool = False
    angular_velocity: Vec3 = (0.0, 0.0, 0.0)  # rad/s, axis*rate
    orientation: Vec3 = (0.0, 0.0, 0.0)  # integrated axis-angle (rad)
    angular_damping: float = 0.05

    def __post_init__(self) -> None:
        self.id = require_name(self.id, "rigid body id")
        self.position = vec3(self.position, "body position")
        self.velocity = vec3(self.velocity, "body velocity")
        self.radius = positive(self.radius, "body radius")
        self.mass_kg = positive(self.mass_kg, "body mass_kg")
        self.restitution = unit_interval(self.restitution,
                                         "body restitution")
        self.friction = non_negative(self.friction, "body friction")
        self.linear_damping = unit_interval(self.linear_damping,
                                            "body linear_damping")
        self.angular_velocity = vec3(self.angular_velocity,
                                     "body angular_velocity")
        self.orientation = vec3(self.orientation, "body orientation")
        self.angular_damping = unit_interval(self.angular_damping,
                                             "body angular_damping")

    @property
    def inverse_mass(self) -> float:
        return 0.0 if self.kinematic else 1.0 / self.mass_kg

    def snapshot(self) -> dict[str, Any]:
        return {"id": self.id, "position": list(self.position),
                "velocity": list(self.velocity), "radius": self.radius,
                "angular_velocity": list(self.angular_velocity),
                "orientation": list(self.orientation)}


class RigidWorld:
    """Sphere rigid bodies vs planes/spheres/each other.

    Semi-implicit Euler with substeps; impulse collision with
    restitution and Coulomb-style tangential friction damping.
    Bodies below ``sleep_speed`` while resting on a plane are put
    to sleep (velocity zeroed) so stacks settle instead of jitter.
    """

    def __init__(self, bodies: list[RigidBody],
                 colliders: Optional[list[Collider]] = None,
                 gravity: Vec3 = (0.0, 0.0, -9.81),
                 substeps: int = 4, sleep_speed: float = 0.05,
                 wind: Vec3 = (0.0, 0.0, 0.0)) -> None:
        ids = [b.id for b in bodies]
        if len(set(ids)) != len(ids):
            raise ValidationError("duplicate rigid body ids")
        if isinstance(substeps, bool) or not isinstance(substeps, int) \
                or substeps < 1:
            raise ValidationError("substeps must be an int >= 1")
        self.bodies = list(bodies)
        self.colliders = list(colliders or [])
        self.gravity = vec3(gravity, "gravity")
        # Wind is a uniform acceleration (m/s^2) on dynamic bodies,
        # matching cloth/hair wind semantics in this module.
        self.wind = vec3(wind, "wind")
        self.substeps = substeps
        self.sleep_speed = non_negative(sleep_speed, "sleep_speed")
        self.time = 0.0

    def body(self, body_id: str) -> RigidBody:
        for body in self.bodies:
            if body.id == body_id:
                return body
        raise ValidationError(f"unknown rigid body {body_id!r}")

    def step(self, dt: float) -> None:
        dt = _dt(dt)
        step_dt = dt / self.substeps
        for _ in range(self.substeps):
            for body in self.bodies:
                if body.kinematic:
                    continue
                velocity = body.velocity
                if body.use_gravity:
                    velocity = _add(velocity,
                                    _scale(self.gravity, step_dt))
                if self.wind != (0.0, 0.0, 0.0):
                    velocity = _add(velocity,
                                    _scale(self.wind, step_dt))
                damp = max(0.0, 1.0 - body.linear_damping * step_dt)
                body.velocity = _scale(velocity, damp)
                body.position = _add(body.position,
                                     _scale(body.velocity, step_dt))
                adamp = max(0.0, 1.0 - body.angular_damping * step_dt)
                body.angular_velocity = _scale(body.angular_velocity,
                                               adamp)
                body.orientation = _add(
                    body.orientation,
                    _scale(body.angular_velocity, step_dt))
            self._collide(step_dt)
        self.time += dt

    def _collide(self, step_dt: float = 1/240) -> None:
        for body in self.bodies:
            if body.kinematic:
                continue
            for collider in self.colliders:
                self._collide_collider(body, collider, step_dt)
        bodies = self.bodies
        for i in range(len(bodies)):
            for j in range(i + 1, len(bodies)):
                self._collide_pair(bodies[i], bodies[j])

    def _collide_collider(self, body: RigidBody,
                          collider: Collider,
                          step_dt: float = 1/240) -> None:
        if isinstance(collider, PlaneCollider):
            depth = collider.penetration(body.position, body.radius)
            if depth <= 0.0:
                return
            normal = collider.normal
            body.position = _add(body.position, _scale(normal, depth))
        elif isinstance(collider, SphereCollider):
            delta = _sub(body.position, collider.center)
            dist = _length(delta)
            reach = collider.radius + body.radius
            if dist >= reach:
                return
            normal = (_scale(delta, 1.0 / dist) if dist > 0.0
                      else (0.0, 0.0, 1.0))
            body.position = _add(collider.center, _scale(normal, reach))
        else:  # BoxCollider via closest point
            closest = collider.closest(body.position)
            delta = _sub(body.position, closest)
            dist = _length(delta)
            if dist >= body.radius:
                return
            if dist > 0.0:
                normal = _scale(delta, 1.0 / dist)
                body.position = _add(closest,
                                     _scale(normal, body.radius))
            else:
                body.position = _push_out(body.position, body.radius,
                                          [collider])
                normal = _normalize(
                    _sub(body.position, collider.center), "box normal")
        restitution = max(body.restitution, collider.restitution)
        friction = max(body.friction, collider.friction)
        vn = _dot(body.velocity, normal)
        if vn < 0.0:
            # Reflect the normal component; kill small bounces so a
            # resting body sleeps instead of micro-bouncing forever.
            bounce = -vn * restitution
            if bounce < self.sleep_speed:
                bounce = 0.0
            velocity = _add(body.velocity,
                            _scale(normal, -vn + bounce))
            tangent = _sub(velocity, _scale(normal,
                                            _dot(velocity, normal)))
            # dt-scaled so friction is a rate, not a per-substep kill;
            # sliding converts to rolling spin instead of stopping dead.
            keep = max(0.0, 1.0 - friction * step_dt * 8.0)
            velocity = _add(_scale(normal, _dot(velocity, normal)),
                            _scale(tangent, keep))
            body.velocity = velocity
        # Rolling spin from tangential contact velocity (any contact,
        # including resting contact where vn is already ~0).
        tangent = _sub(body.velocity,
                       _scale(normal, _dot(body.velocity, normal)))
        spin = (normal[1] * tangent[2] - normal[2] * tangent[1],
                normal[2] * tangent[0] - normal[0] * tangent[2],
                normal[0] * tangent[1] - normal[1] * tangent[0])
        body.angular_velocity = _scale(spin, 1.0 / body.radius)
        if _length(body.velocity) < self.sleep_speed and \
                _dot(body.velocity, normal) <= 0.0:
            body.velocity = (0.0, 0.0, 0.0)
            body.angular_velocity = (0.0, 0.0, 0.0)

    def _collide_pair(self, a: RigidBody, b: RigidBody) -> None:
        inv_a, inv_b = a.inverse_mass, b.inverse_mass
        if inv_a + inv_b == 0.0:
            return
        delta = _sub(b.position, a.position)
        dist = _length(delta)
        reach = a.radius + b.radius
        if dist >= reach:
            return
        normal = (_scale(delta, 1.0 / dist) if dist > 0.0
                  else (1.0, 0.0, 0.0))
        overlap = reach - dist
        total_inv = inv_a + inv_b
        a.position = _sub(a.position,
                          _scale(normal, overlap * inv_a / total_inv))
        b.position = _add(b.position,
                          _scale(normal, overlap * inv_b / total_inv))
        relative = _dot(_sub(b.velocity, a.velocity), normal)
        if relative >= 0.0:
            return
        restitution = max(a.restitution, b.restitution)
        impulse = -(1.0 + restitution) * relative / total_inv
        a.velocity = _sub(a.velocity, _scale(normal, impulse * inv_a))
        b.velocity = _add(b.velocity, _scale(normal, impulse * inv_b))

    def snapshot(self) -> dict[str, Any]:
        return {"time": self.time,
                "bodies": [b.snapshot() for b in self.bodies]}


# ---------------------------------------------------------------- cloth

class ClothGrid:
    """Verlet cloth: ``cols`` x ``rows`` particles, structural and
    shear distance constraints, pinned indices, wind force.

    The grid starts in the XZ plane hanging down -Z from ``origin``
    (row 0 at the top) unless ``positions`` are supplied.  Pin the
    top row for a curtain/flag, or pass explicit ``pinned`` indices
    for a cape pinned at the shoulders.
    """

    def __init__(self, cols: int, rows: int, spacing: float = 0.1,
                 origin: Vec3 = (0.0, 0.0, 0.0),
                 pinned: Optional[set[int]] = None,
                 pin_top_row: bool = True,
                 gravity: Vec3 = (0.0, 0.0, -9.81),
                 wind: Vec3 = (0.0, 0.0, 0.0),
                 damping: float = 0.02, iterations: int = 3,
                 thickness: float = 0.01,
                 colliders: Optional[list[Collider]] = None,
                 positions: Optional[list[Vec3]] = None) -> None:
        if cols < 2 or rows < 2:
            raise ValidationError("cloth needs at least 2x2 particles")
        if isinstance(iterations, bool) \
                or not isinstance(iterations, int) or iterations < 1:
            raise ValidationError("cloth iterations must be an int >= 1")
        self.cols, self.rows = cols, rows
        self.spacing = positive(spacing, "cloth spacing")
        self.gravity = vec3(gravity, "cloth gravity")
        self.wind = vec3(wind, "cloth wind")
        self.damping = unit_interval(damping, "cloth damping")
        self.iterations = iterations
        self.thickness = non_negative(thickness, "cloth thickness")
        self.colliders = list(colliders or [])
        origin = vec3(origin, "cloth origin")
        if positions is not None:
            if len(positions) != cols * rows:
                raise ValidationError(
                    "cloth positions must have cols*rows entries")
            self.positions = [vec3(p, "cloth position")
                              for p in positions]
        else:
            self.positions = [
                (origin[0] + col * self.spacing, origin[1],
                 origin[2] - row * self.spacing)
                for row in range(rows) for col in range(cols)]
        self._previous = list(self.positions)
        if pinned is None:
            pinned = set(range(cols)) if pin_top_row else set()
        for index in pinned:
            if not 0 <= index < cols * rows:
                raise ValidationError(
                    f"pinned cloth index {index} out of range")
        self.pinned = set(pinned)
        self._pin_positions = {i: self.positions[i]
                               for i in self.pinned}
        self._constraints: list[tuple[int, int, float]] = []
        for row in range(rows):
            for col in range(cols):
                i = row * cols + col
                if col + 1 < cols:
                    self._link(i, i + 1)
                if row + 1 < rows:
                    self._link(i, i + cols)
                if col + 1 < cols and row + 1 < rows:
                    self._link(i, i + cols + 1)      # shear
                    self._link(i + 1, i + cols)      # shear
        self.time = 0.0

    def _link(self, a: int, b: int) -> None:
        rest = _length(_sub(self.positions[a], self.positions[b]))
        self._constraints.append((a, b, rest))

    def set_pin(self, index: int, position: Vec3) -> None:
        """Move a pinned vertex (animated attachment, e.g. a cape
        following the shoulders)."""
        if index not in self.pinned:
            raise ValidationError(f"cloth index {index} is not pinned")
        self._pin_positions[index] = vec3(position, "pin position")

    def step(self, dt: float) -> None:
        dt = _dt(dt)
        accel = _add(self.gravity, self.wind)
        keep = 1.0 - self.damping
        for i, position in enumerate(self.positions):
            if i in self.pinned:
                self.positions[i] = self._pin_positions[i]
                self._previous[i] = self._pin_positions[i]
                continue
            velocity = _scale(_sub(position, self._previous[i]), keep)
            self._previous[i] = position
            self.positions[i] = _add(
                _add(position, velocity), _scale(accel, dt * dt))
        for _ in range(self.iterations):
            for a, b, rest in self._constraints:
                self._satisfy(a, b, rest)
            for i in self.pinned:
                self.positions[i] = self._pin_positions[i]
        if self.colliders:
            for i, position in enumerate(self.positions):
                if i not in self.pinned:
                    self.positions[i] = _push_out(
                        position, self.thickness, self.colliders)
        self.time += dt

    def _satisfy(self, a: int, b: int, rest: float) -> None:
        pa, pb = self.positions[a], self.positions[b]
        delta = _sub(pb, pa)
        dist = _length(delta)
        if dist == 0.0:
            return
        diff = (dist - rest) / dist
        a_pinned, b_pinned = a in self.pinned, b in self.pinned
        if a_pinned and b_pinned:
            return
        if a_pinned:
            self.positions[b] = _sub(pb, _scale(delta, diff))
        elif b_pinned:
            self.positions[a] = _add(pa, _scale(delta, diff))
        else:
            half = _scale(delta, 0.5 * diff)
            self.positions[a] = _add(pa, half)
            self.positions[b] = _sub(pb, half)

    def max_stretch(self) -> float:
        """Worst constraint length / rest length (1.0 = perfect)."""
        worst = 1.0
        for a, b, rest in self._constraints:
            if rest > 0.0:
                worst = max(worst, _length(
                    _sub(self.positions[a], self.positions[b])) / rest)
        return worst

    def snapshot(self) -> dict[str, Any]:
        return {"time": self.time, "cols": self.cols,
                "rows": self.rows,
                "positions": [list(p) for p in self.positions]}


# ---------------------------------------------------------------- hair

class HairStrand:
    """One Verlet hair strand.  ``set_root`` before each step to
    follow an animated head; the chain trails with gravity, wind,
    damping and collider push-out.  Segment lengths are enforced
    by constraint iterations (``stiffness`` scales how fully each
    iteration corrects, 1.0 = inextensible)."""

    def __init__(self, root: Vec3, segments: int = 8,
                 length: float = 0.4,
                 direction: Vec3 = (0.0, 0.0, -1.0),
                 gravity: Vec3 = (0.0, 0.0, -9.81),
                 wind: Vec3 = (0.0, 0.0, 0.0),
                 damping: float = 0.1, stiffness: float = 1.0,
                 iterations: int = 3, thickness: float = 0.005,
                 colliders: Optional[list[Collider]] = None) -> None:
        if isinstance(segments, bool) \
                or not isinstance(segments, int) or segments < 1:
            raise ValidationError("hair segments must be an int >= 1")
        if isinstance(iterations, bool) \
                or not isinstance(iterations, int) or iterations < 1:
            raise ValidationError("hair iterations must be an int >= 1")
        self.root = vec3(root, "hair root")
        self.segments = segments
        self.segment_length = positive(length, "hair length") / segments
        direction = _normalize(vec3(direction, "hair direction"),
                               "hair direction")
        self.gravity = vec3(gravity, "hair gravity")
        self.wind = vec3(wind, "hair wind")
        self.damping = unit_interval(damping, "hair damping")
        self.stiffness = unit_interval(stiffness, "hair stiffness")
        self.iterations = iterations
        self.thickness = non_negative(thickness, "hair thickness")
        self.colliders = list(colliders or [])
        self.positions = [
            _add(self.root,
                 _scale(direction, self.segment_length * i))
            for i in range(segments + 1)]
        self._previous = list(self.positions)
        self.time = 0.0

    def set_root(self, root: Vec3) -> None:
        self.root = vec3(root, "hair root")

    def step(self, dt: float) -> None:
        dt = _dt(dt)
        accel = _add(self.gravity, self.wind)
        keep = 1.0 - self.damping
        self.positions[0] = self.root
        self._previous[0] = self.root
        for i in range(1, len(self.positions)):
            position = self.positions[i]
            velocity = _scale(_sub(position, self._previous[i]), keep)
            self._previous[i] = position
            self.positions[i] = _add(
                _add(position, velocity), _scale(accel, dt * dt))
        for _ in range(self.iterations):
            self.positions[0] = self.root
            for i in range(1, len(self.positions)):
                delta = _sub(self.positions[i], self.positions[i - 1])
                dist = _length(delta)
                if dist == 0.0:
                    continue
                correction = _scale(
                    delta,
                    (dist - self.segment_length) / dist
                    * self.stiffness)
                self.positions[i] = _sub(self.positions[i], correction)
            if self.colliders:
                for i in range(1, len(self.positions)):
                    self.positions[i] = _push_out(
                        self.positions[i], self.thickness,
                        self.colliders)
        self.time += dt

    def snapshot(self) -> dict[str, Any]:
        return {"time": self.time, "root": list(self.root),
                "positions": [list(p) for p in self.positions]}


class HairSystem:
    """Many strands sharing gravity/wind/colliders, roots offset
    from a moving head anchor.  ``set_anchor`` moves every root by
    the same delta, preserving the groom offsets."""

    def __init__(self, strands: list[HairStrand]) -> None:
        if not strands:
            raise ValidationError("hair system needs at least one strand")
        self.strands = list(strands)
        self._anchor = strands[0].root
        self._offsets = [_sub(s.root, self._anchor) for s in strands]

    def set_anchor(self, anchor: Vec3) -> None:
        self._anchor = vec3(anchor, "hair anchor")
        for strand, offset in zip(self.strands, self._offsets):
            strand.set_root(_add(self._anchor, offset))

    def step(self, dt: float) -> None:
        for strand in self.strands:
            strand.step(dt)

    def snapshot(self) -> dict[str, Any]:
        return {"strands": [s.snapshot() for s in self.strands]}


# ---------------------------------------------------------------- particles

@dataclass
class _Particle:
    position: Vec3
    velocity: Vec3
    age: float
    lifetime: float
    size: float


class ParticleEmitter:
    """Seeded deterministic particle emitter (sparks, snow, magic,
    weather).  Emission accumulates fractionally so ``rate`` is
    exact over time; ``max_particles`` is a hard cap (oldest are
    dropped first, never unbounded growth)."""

    def __init__(self, origin: Vec3 = (0.0, 0.0, 0.0),
                 direction: Vec3 = (0.0, 0.0, 1.0),
                 spread_degrees: float = 15.0, speed: float = 2.0,
                 speed_random: float = 0.3, rate: float = 60.0,
                 lifetime: float = 2.0, lifetime_random: float = 0.3,
                 size: float = 0.05, gravity_factor: float = 1.0,
                 gravity: Vec3 = (0.0, 0.0, -9.81),
                 drag: float = 0.1, wind: Vec3 = (0.0, 0.0, 0.0),
                 seed: int = 0, max_particles: int = 10000,
                 colliders: Optional[list[Collider]] = None,
                 bounce: float = 0.4) -> None:
        if isinstance(seed, bool) or not isinstance(seed, int):
            raise ValidationError("particle seed must be an int")
        if isinstance(max_particles, bool) \
                or not isinstance(max_particles, int) \
                or max_particles < 1:
            raise ValidationError("max_particles must be an int >= 1")
        self.origin = vec3(origin, "emitter origin")
        self.direction = _normalize(vec3(direction, "emitter direction"),
                                    "emitter direction")
        self.spread = math.radians(
            non_negative(spread_degrees, "spread_degrees"))
        self.speed = non_negative(speed, "particle speed")
        self.speed_random = unit_interval(speed_random, "speed_random")
        self.rate = non_negative(rate, "particle rate")
        self.lifetime = positive(lifetime, "particle lifetime")
        self.lifetime_random = unit_interval(lifetime_random,
                                             "lifetime_random")
        self.size = non_negative(size, "particle size")
        self.gravity_factor = finite(gravity_factor, "gravity_factor")
        self.gravity = vec3(gravity, "particle gravity")
        self.drag = unit_interval(drag, "particle drag")
        self.wind = vec3(wind, "particle wind")
        self.max_particles = max_particles
        self.colliders = list(colliders or [])
        self.bounce = unit_interval(bounce, "particle bounce")
        self._rng = random.Random(seed)
        self._accumulator = 0.0
        self.particles: list[_Particle] = []
        self.time = 0.0
        self.emitted_total = 0

    def _spawn(self) -> None:
        rng = self._rng
        # Random direction inside the spread cone around `direction`.
        axis = self.direction
        helper = (0.0, 0.0, 1.0) if abs(axis[2]) < 0.9 else (1.0, 0.0, 0.0)
        tangent = _normalize(
            _sub(helper, _scale(axis, _dot(helper, axis))), "tangent")
        bitangent = (axis[1] * tangent[2] - axis[2] * tangent[1],
                     axis[2] * tangent[0] - axis[0] * tangent[2],
                     axis[0] * tangent[1] - axis[1] * tangent[0])
        angle = rng.uniform(0.0, self.spread)
        around = rng.uniform(0.0, 2.0 * math.pi)
        direction = _normalize(_add(
            _scale(axis, math.cos(angle)),
            _scale(_add(_scale(tangent, math.cos(around)),
                        _scale(bitangent, math.sin(around))),
                   math.sin(angle))), "spawn direction")
        speed = self.speed * (1.0 + rng.uniform(-1.0, 1.0)
                              * self.speed_random)
        lifetime = self.lifetime * (1.0 + rng.uniform(-1.0, 1.0)
                                    * self.lifetime_random)
        self.particles.append(_Particle(
            position=self.origin,
            velocity=_scale(direction, speed),
            age=0.0, lifetime=max(lifetime, 1e-6), size=self.size))
        self.emitted_total += 1
        if len(self.particles) > self.max_particles:
            del self.particles[:len(self.particles)
                                - self.max_particles]

    def step(self, dt: float) -> None:
        dt = _dt(dt)
        self._accumulator += self.rate * dt
        while self._accumulator >= 1.0:
            self._accumulator -= 1.0
            self._spawn()
        accel = _add(_scale(self.gravity, self.gravity_factor),
                     self.wind)
        keep = max(0.0, 1.0 - self.drag * dt)
        alive: list[_Particle] = []
        for particle in self.particles:
            particle.age += dt
            if particle.age >= particle.lifetime:
                continue
            particle.velocity = _scale(
                _add(particle.velocity, _scale(accel, dt)), keep)
            particle.position = _add(
                particle.position, _scale(particle.velocity, dt))
            for collider in self.colliders:
                if isinstance(collider, PlaneCollider):
                    depth = collider.penetration(particle.position,
                                                 particle.size)
                    if depth > 0.0:
                        particle.position = _add(
                            particle.position,
                            _scale(collider.normal, depth))
                        vn = _dot(particle.velocity, collider.normal)
                        if vn < 0.0:
                            particle.velocity = _add(
                                particle.velocity,
                                _scale(collider.normal,
                                       -vn * (1.0 + self.bounce)))
                else:
                    particle.position = _push_out(
                        particle.position, particle.size, [collider])
            alive.append(particle)
        self.particles = alive
        self.time += dt

    def snapshot(self) -> dict[str, Any]:
        return {"time": self.time, "count": len(self.particles),
                "particles": [
                    {"position": list(p.position),
                     "velocity": list(p.velocity),
                     "age": p.age, "lifetime": p.lifetime,
                     "size": p.size}
                    for p in self.particles]}


# ---------------------------------------------------------------- fluid/smoke

class FluidParticles:
    """Deterministic SPH-lite fluid: density/pressure from neighbours
    within ``smoothing`` radius, viscosity, gravity, colliders.
    Preview/bake grade, not a production fluid solver."""

    def __init__(self, positions: list[Vec3],
                 velocities: Optional[list[Vec3]] = None,
                 smoothing: float = 0.35, rest_density: float = 12.0,
                 stiffness: float = 40.0, viscosity: float = 0.6,
                 gravity: Vec3 = (0.0, 0.0, -9.81),
                 colliders: Optional[list[Collider]] = None,
                 radius: float = 0.06) -> None:
        if not positions:
            raise ValidationError("fluid needs at least one particle")
        self.positions = [vec3(p, "fluid position") for p in positions]
        vels = velocities or [(0.0, 0.0, 0.0)] * len(positions)
        if len(vels) != len(positions):
            raise ValidationError("fluid velocities length mismatch")
        self.velocities = [vec3(v, "fluid velocity") for v in vels]
        self.smoothing = positive(smoothing, "fluid smoothing")
        self.rest_density = positive(rest_density, "rest_density")
        self.stiffness = non_negative(stiffness, "fluid stiffness")
        self.viscosity = non_negative(viscosity, "fluid viscosity")
        self.gravity = vec3(gravity, "fluid gravity")
        self.colliders = list(colliders or [])
        self.radius = positive(radius, "fluid radius")
        self.time = 0.0

    def densities(self) -> list[float]:
        h = self.smoothing; out = []
        for i, p in enumerate(self.positions):
            total = 0.0
            for j, q in enumerate(self.positions):
                d = _length(_sub(p, q))
                if d < h:
                    total += (1.0 - d / h) ** 2
            out.append(total)
        return out

    def step(self, dt: float) -> None:
        dt = _dt(dt); h = self.smoothing
        density = self.densities()
        accel = []
        for i, p in enumerate(self.positions):
            force = self.gravity
            pressure_i = self.stiffness * max(
                0.0, density[i] - self.rest_density)
            for j, q in enumerate(self.positions):
                if i == j:
                    continue
                delta = _sub(p, q); d = _length(delta)
                if d == 0.0 or d >= h:
                    continue
                pressure_j = self.stiffness * max(
                    0.0, density[j] - self.rest_density)
                grad = (pressure_i + pressure_j) * (1.0 - d / h) / d
                force = _add(force, _scale(delta, grad))
                force = _add(force, _scale(
                    _sub(self.velocities[j], self.velocities[i]),
                    self.viscosity * (1.0 - d / h)))
            accel.append(force)
        for i in range(len(self.positions)):
            self.velocities[i] = _add(self.velocities[i],
                                      _scale(accel[i], dt))
            self.positions[i] = _push_out(
                _add(self.positions[i],
                     _scale(self.velocities[i], dt)),
                self.radius, self.colliders)
        self.time += dt

    def snapshot(self) -> dict[str, Any]:
        return {"time": self.time, "count": len(self.positions),
                "positions": [list(p) for p in self.positions],
                "velocities": [list(v) for v in self.velocities],
                "densities": self.densities()}


class SmokeParticles:
    """Deterministic buoyant smoke: rise, expansion, seeded curl-ish
    turbulence (sin fields), drag, lifetime fade. Preview grade."""

    def __init__(self, origin: Vec3 = (0.0, 0.0, 0.0),
                 rate: float = 30.0, lifetime: float = 3.0,
                 buoyancy: float = 1.6, turbulence: float = 0.35,
                 wind: Vec3 = (0.0, 0.0, 0.0), seed: int = 0,
                 max_particles: int = 4000) -> None:
        if isinstance(seed, bool) or not isinstance(seed, int):
            raise ValidationError("smoke seed must be an int")
        self.origin = vec3(origin, "smoke origin")
        self.rate = non_negative(rate, "smoke rate")
        self.lifetime = positive(lifetime, "smoke lifetime")
        self.buoyancy = finite(buoyancy, "smoke buoyancy")
        self.turbulence = non_negative(turbulence, "smoke turbulence")
        self.wind = vec3(wind, "smoke wind")
        self.max_particles = max_particles
        self._rng = random.Random(seed)
        self._acc = 0.0; self.particles: list[_Particle] = []
        self.time = 0.0

    def step(self, dt: float) -> None:
        dt = _dt(dt); self._acc += self.rate * dt
        while self._acc >= 1.0 and \
                len(self.particles) < self.max_particles:
            self._acc -= 1.0; rng = self._rng
            self.particles.append(_Particle(
                position=_add(self.origin,
                              (rng.uniform(-.08, .08),
                               rng.uniform(-.08, .08), 0.0)),
                velocity=(0.0, 0.0, rng.uniform(0.4, 0.8)),
                age=0.0, lifetime=self.lifetime, size=0.12))
        alive = []
        for p in self.particles:
            p.age += dt
            if p.age >= p.lifetime:
                continue
            t = self.time + p.age
            curl = (math.sin(p.position[1] * 3.1 + t * 1.7),
                    math.cos(p.position[0] * 2.7 - t * 1.3), 0.0)
            vel = _add(p.velocity,
                       _scale(_add(_add((0.0, 0.0, self.buoyancy),
                                        _scale(curl, self.turbulence)),
                                   self.wind), dt))
            p.velocity = _scale(vel, max(0.0, 1.0 - 0.35 * dt))
            p.position = _add(p.position, _scale(p.velocity, dt))
            p.size += 0.25 * dt
            alive.append(p)
        self.particles = alive; self.time += dt

    def snapshot(self) -> dict[str, Any]:
        return {"time": self.time, "count": len(self.particles),
                "particles": [
                    {"position": list(p.position),
                     "velocity": list(p.velocity), "age": p.age,
                     "size": p.size,
                     "alpha": max(0.0, 1.0 - p.age / p.lifetime)}
                    for p in self.particles]}


# ---------------------------------------------------------------- bake

def run_bake(name: str, kind: str,
             stepper: Callable[[float], None],
             snapshot: Callable[[], dict[str, Any]],
             fps: float, frames: int,
             start_frame: int = 1) -> dict[str, Any]:
    """Sample a simulation into a versioned, hashable bake document.

    Frame ``start_frame`` is the initial state; each following
    frame steps ``1/fps`` first, so ``frames`` snapshots cover
    ``(frames - 1) / fps`` seconds of simulated time.
    """
    name = require_name(name, "bake name")
    kind = require_name(kind, "bake kind")
    fps = positive(fps, "bake fps")
    if isinstance(frames, bool) or not isinstance(frames, int) \
            or frames < 1:
        raise ValidationError("bake frames must be an int >= 1")
    if isinstance(start_frame, bool) \
            or not isinstance(start_frame, int):
        raise ValidationError("bake start_frame must be an int")
    baked = []
    for index in range(frames):
        if index > 0:
            stepper(1.0 / fps)
        baked.append({"frame": start_frame + index,
                      "time": index / fps,
                      "state": jsonable(snapshot())})
    document: dict[str, Any] = {
        "format": BAKE_FORMAT, "version": BAKE_VERSION,
        "name": name, "kind": kind, "fps": fps,
        "start_frame": start_frame, "frames": baked}
    document["bake_hash"] = content_hash(document)
    return document


def write_bake_file(document: dict[str, Any],
                    path: Union[str, Path]) -> Path:
    _verify_bake(document)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(document, sort_keys=True, indent=2)
                   + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path


def load_bake_file(path: Union[str, Path]) -> dict[str, Any]:
    try:
        document = json.loads(Path(path).read_text("utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(f"cannot read bake file {path}: {exc}") \
            from exc
    if not isinstance(document, dict):
        raise ValidationError(f"{path} is not a {BAKE_FORMAT} document")
    _verify_bake(document)
    return document


def _verify_bake(document: dict[str, Any]) -> None:
    if document.get("format") != BAKE_FORMAT \
            or document.get("version") != BAKE_VERSION:
        raise ValidationError(f"not a {BAKE_FORMAT} v{BAKE_VERSION} "
                              "document")
    recorded = document.get("bake_hash")
    actual = content_hash({k: v for k, v in document.items()
                           if k != "bake_hash"})
    if recorded != actual:
        raise ValidationError(
            "bake hash mismatch; the file was edited or corrupted "
            "outside the studio")


def execute_bake(manifest: dict[str, Any], entry_id: str,
                 root: Union[str, Path],
                 stepper: Callable[[float], None],
                 snapshot: Callable[[], dict[str, Any]]) -> Path:
    """Run one manifest entry with the core solver and record it.

    Writes ``frames.json`` (the full bake document) into the
    entry's cache directory, then the ``bake.json`` marker via
    ``record_bake``.  Afterwards ``bake_status`` reports the entry
    ``fresh`` and the frames on disk are the simulation that ran.
    Returns the frames file path.
    """
    entry = None
    for candidate in manifest.get("entries", []):
        if candidate["id"] == entry_id:
            entry = candidate
            break
    if entry is None:
        raise ValidationError(f"unknown bake entry {entry_id!r}")
    frames = entry["frame_end"] - entry["frame_start"] + 1
    document = run_bake(entry_id, entry["kind"], stepper, snapshot,
                        fps=float(manifest["fps"]), frames=frames,
                        start_frame=int(entry["frame_start"]))
    cache = Path(root) / entry["cache_dir"]
    frames_path = write_bake_file(document, cache / FRAMES_FILE)
    record_bake(manifest, entry_id, root)
    return frames_path


__all__ = [
    "BAKE_FORMAT", "BAKE_VERSION", "FRAMES_FILE",
    "PlaneCollider", "SphereCollider", "BoxCollider",
    "RigidBody", "RigidWorld",
    "ClothGrid", "HairStrand", "HairSystem", "ParticleEmitter",
    "FluidParticles", "SmokeParticles",
    "run_bake", "write_bake_file", "load_bake_file", "execute_bake",
]

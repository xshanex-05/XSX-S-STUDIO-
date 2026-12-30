"""Cloth solver: gravity + wind + verlet + constraints + collision.

One fixed-step loop drives every cloth in the engine (scarf tail, coat
skirt).  Anchors are moved by a callback each step -- that is how walk
sway, breathing and head turns enter the cloth: the body moves, the
cloth lags, overshoots and settles.  Exposure scales wind per point so
free edges (hem corners, scarf tip) flutter more than cloth pressed
against the body.
"""
from __future__ import annotations

from physics.collision import resolve_all
from physics.wind import WindField

GRAVITY = 5.2          # character units / s^2 (stylised, not 9.8:
                       # real gravity makes a 1-unit scarf fall like rope)


class ClothSolver:
    def __init__(self, points, constraints, wind=None, gravity=GRAVITY,
                 exposure=None, iterations=6, extra_force=(0.0, 0.0)):
        self.points = list(points)
        self.constraints = list(constraints)
        self.wind = wind or WindField.calm()
        self.gravity = gravity
        self.iterations = iterations
        self.extra_force = extra_force  # e.g. scarf drape bias
        # per-point wind exposure 0..1 (default: all fully exposed)
        self.exposure = (list(exposure) if exposure is not None
                         else [1.0] * len(self.points))
        self.time = 0.0

    def step(self, dt, colliders=()):
        t = self.time
        for p, expo in zip(self.points, self.exposure):
            wx, wy = self.wind.sample(p.x, p.y, t)
            # heavier cloth (coat wool) answers wind less than scarf silk
            wind_scale = expo / (0.55 + 0.45 * p.mass)
            p.integrate(dt, wx * wind_scale + self.extra_force[0],
                        self.gravity + wy * wind_scale
                        + self.extra_force[1])
        for _ in range(self.iterations):
            for con in self.constraints:
                con.satisfy()
            if colliders:
                resolve_all(self.points, colliders)
        self.time += dt

    def simulate(self, duration, dt=1.0 / 60.0, colliders=(),
                 anchor_fn=None, snapshot_every=None):
        """Run the cloth; anchor_fn(t) moves pinned points / body first.

        Returns a list of snapshots [(x, y), ...] -- the final state, or
        every `snapshot_every` seconds when animating a walk cycle.
        """
        snapshots = []
        steps = max(1, int(round(duration / dt)))
        snap_step = (max(1, int(round(snapshot_every / dt)))
                     if snapshot_every else None)
        for i in range(steps):
            if anchor_fn is not None:
                anchor_fn(self.time)
            cols = colliders(self.time) if callable(colliders) else colliders
            self.step(dt, cols)
            if snap_step and (i + 1) % snap_step == 0:
                snapshots.append(self.state())
        if not snapshots:
            snapshots.append(self.state())
        return snapshots

    def state(self):
        return [p.pos for p in self.points]

    def kinetic_energy(self):
        """Settle check: a still-air cloth should decay toward zero."""
        return sum((p.x - p.px) ** 2 + (p.y - p.py) ** 2
                   for p in self.points if not p.pinned)

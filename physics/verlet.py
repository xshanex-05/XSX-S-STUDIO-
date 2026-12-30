"""Verlet integration core for XSX Studio cloth.

Points carry current + previous position; velocity is implicit in the
difference, which makes the solver unconditionally stable for the stiff
distance constraints cloth needs and gives natural lag / follow-through
for free: move a pinned anchor (a walking shoulder, a turning neck) and
the free points trail behind it, then overshoot and settle.

All units are character space (head crown y=0, chin y=1.84, hem ~5.1),
time in seconds.  Nothing here knows about drawing.
"""
from __future__ import annotations

import math


class Point:
    __slots__ = ("x", "y", "px", "py", "pinned", "pin_x", "pin_y",
                 "mass", "radius", "drag")

    def __init__(self, x, y, pinned=False, mass=1.0, radius=0.02,
                 drag=0.985):
        self.x = self.px = float(x)
        self.y = self.py = float(y)
        self.pinned = pinned
        self.pin_x, self.pin_y = float(x), float(y)
        self.mass = max(0.05, mass)
        self.radius = radius          # collision thickness
        self.drag = drag              # velocity retained per step

    @property
    def pos(self):
        return (self.x, self.y)

    @property
    def velocity(self):
        return (self.x - self.px, self.y - self.py)

    def set_pin(self, x, y):
        """Move the anchor; the point follows exactly, cloth trails."""
        self.pin_x, self.pin_y = float(x), float(y)
        if self.pinned:
            # keep implicit velocity so a moving anchor throws the cloth
            self.px += self.pin_x - self.x
            self.py += self.pin_y - self.y
            self.x, self.y = self.pin_x, self.pin_y

    def integrate(self, dt, fx, fy):
        if self.pinned:
            self.x, self.y = self.pin_x, self.pin_y
            return
        vx = (self.x - self.px) * self.drag
        vy = (self.y - self.py) * self.drag
        self.px, self.py = self.x, self.y
        inv = dt * dt / self.mass
        self.x += vx + fx * inv
        self.y += vy + fy * inv


class Constraint:
    """Distance constraint between two points (cloth weave / chain link)."""

    __slots__ = ("a", "b", "rest", "stiffness")

    def __init__(self, a, b, rest=None, stiffness=1.0):
        self.a, self.b = a, b
        self.rest = (math.hypot(b.x - a.x, b.y - a.y)
                     if rest is None else float(rest))
        self.stiffness = stiffness

    def satisfy(self):
        a, b = self.a, self.b
        dx, dy = b.x - a.x, b.y - a.y
        dist = math.hypot(dx, dy) or 1e-9
        diff = (dist - self.rest) / dist * self.stiffness
        wa = 0.0 if a.pinned else 1.0 / a.mass
        wb = 0.0 if b.pinned else 1.0 / b.mass
        total = wa + wb
        if total == 0:
            return
        a.x += dx * diff * (wa / total)
        a.y += dy * diff * (wa / total)
        b.x -= dx * diff * (wb / total)
        b.y -= dy * diff * (wb / total)


class BendConstraint:
    """Keeps three consecutive points from folding flat (cloth body).

    Implemented as a soft distance constraint between the outer points.
    Rest length must stay CLOSE to straight (0.95+): a shorter rest
    actively folds every joint and the chain zigzags like a chevron
    ribbon -- learned the hard way on the Phase 3 scarf.
    """

    def __init__(self, a, b, c, straightness=0.96, stiffness=0.35):
        rest = (math.hypot(b.x - a.x, b.y - a.y)
                + math.hypot(c.x - b.x, c.y - b.y)) * straightness
        self.inner = Constraint(a, c, rest=rest, stiffness=stiffness)

    def satisfy(self):
        self.inner.satisfy()


def make_chain(points_xy, pinned=(0,), mass=1.0, radius=0.02, drag=0.985,
               bend=0.86, bend_stiffness=0.35):
    """Build a 1-D chain (scarf centreline, coat hem) with bend resistance."""
    pts = [Point(x, y, pinned=(i in pinned), mass=mass, radius=radius,
                 drag=drag)
           for i, (x, y) in enumerate(points_xy)]
    cons = [Constraint(pts[i], pts[i + 1]) for i in range(len(pts) - 1)]
    cons += [BendConstraint(pts[i], pts[i + 1], pts[i + 2],
                            straightness=bend, stiffness=bend_stiffness)
             for i in range(len(pts) - 2)]
    return pts, cons


def make_grid(rows_xy, pinned_rows=(0,), mass=1.0, radius=0.02, drag=0.98,
              shear=0.6):
    """Build a 2-D cloth grid (coat skirt): structural + shear constraints.

    rows_xy is a list of rows, each a list of (x, y).  Returns
    (points_by_row, constraints).  Shear diagonals stop the grid shearing
    into diamonds under sideways wind.
    """
    grid = [[Point(x, y, pinned=(r in pinned_rows), mass=mass,
                   radius=radius, drag=drag)
             for (x, y) in row]
            for r, row in enumerate(rows_xy)]
    cons = []
    rows, cols = len(grid), len(grid[0])
    for r in range(rows):
        for c in range(cols):
            if c + 1 < cols:
                cons.append(Constraint(grid[r][c], grid[r][c + 1]))
            if r + 1 < rows:
                cons.append(Constraint(grid[r][c], grid[r + 1][c]))
            if r + 1 < rows and c + 1 < cols and shear > 0:
                cons.append(Constraint(grid[r][c], grid[r + 1][c + 1],
                                       stiffness=shear))
                cons.append(Constraint(grid[r][c + 1], grid[r + 1][c],
                                       stiffness=shear))
    return grid, cons

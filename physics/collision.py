"""Body colliders: cloth points are pushed out of the body shapes.

Without collision a wind-blown scarf passes through the neck and the
coat hem slices through the legs.  Colliders are analytic shapes in
character space (ellipse torso, capsule limbs/neck, circle head) so
resolution is exact and cheap: project the point to the surface plus
its cloth thickness.
"""
from __future__ import annotations

import math


class EllipseCollider:
    """Torso / hips volume.  Points inside are pushed to the rim."""

    def __init__(self, cx, cy, rx, ry):
        self.cx, self.cy, self.rx, self.ry = cx, cy, rx, ry

    def resolve(self, p):
        dx, dy = p.x - self.cx, p.y - self.cy
        rx, ry = self.rx + p.radius, self.ry + p.radius
        q = (dx / rx) ** 2 + (dy / ry) ** 2
        if q >= 1.0 or q == 0:
            return False
        s = 1.0 / math.sqrt(q)
        p.x, p.y = self.cx + dx * s, self.cy + dy * s
        return True


class CapsuleCollider:
    """Neck, upper arm, thigh: a thick segment a->b."""

    def __init__(self, a, b, radius):
        self.ax, self.ay = a
        self.bx, self.by = b
        self.radius = radius

    def resolve(self, p):
        abx, aby = self.bx - self.ax, self.by - self.ay
        denom = abx * abx + aby * aby or 1e-9
        t = ((p.x - self.ax) * abx + (p.y - self.ay) * aby) / denom
        t = max(0.0, min(1.0, t))
        cx, cy = self.ax + abx * t, self.ay + aby * t
        dx, dy = p.x - cx, p.y - cy
        dist = math.hypot(dx, dy)
        limit = self.radius + p.radius
        if dist >= limit:
            return False
        if dist < 1e-9:
            dx, dy, dist = 1.0, 0.0, 1.0
        p.x, p.y = cx + dx / dist * limit, cy + dy / dist * limit
        return True


class CircleCollider(EllipseCollider):
    def __init__(self, cx, cy, r):
        super().__init__(cx, cy, r, r)


class FloorCollider:
    """Wet street: cloth never sinks below y = level."""

    def __init__(self, level):
        self.level = level

    def resolve(self, p):
        if p.y > self.level - p.radius:
            p.y = self.level - p.radius
            return True
        return False


def body_colliders(sway_x=0.0, bob_y=0.0, walk_phase=0.0):
    """The detective's body volumes for cloth collision.

    sway/bob shift the whole body with the walk cycle; thigh capsules
    swing opposite each other so the coat hem is pushed by the legs
    instead of intersecting them.
    """
    s = math.sin(walk_phase)
    return [
        CapsuleCollider((sway_x, 1.62 + bob_y), (sway_x, 2.18 + bob_y),
                        0.21),                                   # neck
        EllipseCollider(sway_x, 2.78 + bob_y, 0.74, 0.62),      # chest
        EllipseCollider(sway_x, 3.62 + bob_y, 0.62, 0.55),      # waist/hips
        CapsuleCollider((-0.78 + sway_x, 2.34 + bob_y),
                        (-0.98 + sway_x, 3.30 + bob_y), 0.20),  # left arm
        CapsuleCollider((0.78 + sway_x, 2.34 + bob_y),
                        (0.96 + sway_x, 3.28 + bob_y), 0.20),   # right arm
        CapsuleCollider((-0.30 + sway_x, 4.05 + bob_y),
                        (-0.30 + sway_x + 0.20 * s, 5.55 + bob_y),
                        0.17),                                   # left thigh
        CapsuleCollider((0.30 + sway_x, 4.05 + bob_y),
                        (0.30 + sway_x - 0.20 * s, 5.55 + bob_y),
                        0.17),                                   # right thigh
    ]


def resolve_all(points, colliders):
    hits = 0
    for p in points:
        if p.pinned:
            continue
        for col in colliders:
            if col.resolve(p):
                hits += 1
    return hits


def scarf_colliders(sway_x=0.0, bob_y=0.0, walk_phase=0.0):
    """Colliders for a tail worn IN FRONT of the chest.

    Front view: the chest is behind the scarf, not beside it, so a torso
    ellipse would wrongly shove the tail to the silhouette edge.  Only
    shapes the tail can genuinely wrap or catch on collide: neck,
    shoulders and arms.
    """
    return [
        CapsuleCollider((sway_x, 1.62 + bob_y), (sway_x, 2.18 + bob_y),
                        0.20),
        CapsuleCollider((-0.30 + sway_x, 2.16 + bob_y),
                        (-0.86 + sway_x, 2.42 + bob_y), 0.17),
        CapsuleCollider((0.30 + sway_x, 2.16 + bob_y),
                        (0.86 + sway_x, 2.42 + bob_y), 0.17),
        CapsuleCollider((-0.82 + sway_x, 2.40 + bob_y),
                        (-1.00 + sway_x, 3.30 + bob_y), 0.17),
        CapsuleCollider((0.82 + sway_x, 2.40 + bob_y),
                        (1.00 + sway_x, 3.30 + bob_y), 0.17),
    ]


def coat_colliders(sway_x=0.0, bob_y=0.0, walk_phase=0.0):
    """Colliders for the coat skirt: the legs it hangs over, nothing else.

    The skirt grid IS the coat surface; colliding it with a torso volume
    fights the tailoring.  Thighs push the hem as they swing through it.
    """
    s = math.sin(walk_phase)
    return [
        CapsuleCollider((-0.30 + sway_x, 4.05 + bob_y),
                        (-0.30 + sway_x + 0.20 * s, 5.55 + bob_y), 0.17),
        CapsuleCollider((0.30 + sway_x, 4.05 + bob_y),
                        (0.30 + sway_x - 0.20 * s, 5.55 + bob_y), 0.17),
    ]

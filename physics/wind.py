"""Wind field: steady flow + deterministic gusts + turbulence.

A constant force makes cloth lean like a flag in a wind tunnel.  Real
night-street wind arrives in gusts that travel across the body, so the
scarf tip lifts a beat after the coat hem.  The field here is a sum of
travelling sine waves in space and time -- deterministic for a given
seed, so a rendered sheet cell is reproducible frame for frame.
"""
from __future__ import annotations

import math
import random


class WindField:
    def __init__(self, direction=(1.0, 0.0), strength=1.0, gust=0.55,
                 turbulence=0.35, seed=7):
        n = math.hypot(*direction) or 1.0
        self.dx, self.dy = direction[0] / n, direction[1] / n
        self.strength = strength      # character units / s^2 at full flow
        self.gust = gust              # 0 steady .. 1 fully gusting
        self.turbulence = turbulence
        r = random.Random(seed)
        # travelling-wave components: (spatial freq, speed, phase, weight)
        self._waves = [(r.uniform(0.7, 1.6), r.uniform(1.4, 2.6),
                        r.uniform(0, math.tau), r.uniform(0.4, 1.0))
                       for _ in range(4)]

    def sample(self, x, y, t):
        """Wind acceleration at a point in space/time."""
        if self.strength == 0:
            return (0.0, 0.0)
        # gust envelope: waves travel along the wind direction so a gust
        # reaches the scarf before the hem when blowing from behind
        along = x * self.dx + y * self.dy
        wave = 0.0
        wsum = 0.0
        for freq, speed, phase, weight in self._waves:
            wave += weight * math.sin(freq * along - speed * t + phase)
            wsum += weight
        wave /= max(wsum, 1e-9)                       # -1..1
        envelope = (1.0 - self.gust) + self.gust * (0.55 + 0.75 * wave)
        envelope = max(0.05, envelope)
        # turbulence: small cross-flow flutter, faster near free edges is
        # handled by the cloth solver's per-point exposure factor
        flutter = self.turbulence * math.sin(3.1 * y - 4.3 * t + 1.7 * x)
        lift = self.turbulence * 0.6 * math.sin(2.3 * x - 3.7 * t)
        fx = self.strength * envelope * self.dx - flutter * self.dy
        fy = self.strength * envelope * self.dy + flutter * self.dx - lift
        return (fx, fy)

    @classmethod
    def calm(cls):
        return cls(strength=0.0)

    @classmethod
    def from_left(cls, strength=2.6, **kw):
        """Wind blowing toward screen right (scarf streams right)."""
        return cls(direction=(1.0, -0.12), strength=strength, **kw)

    @classmethod
    def from_right(cls, strength=2.6, **kw):
        """Wind blowing toward screen left (against the key light side)."""
        return cls(direction=(-1.0, -0.12), strength=strength, **kw)

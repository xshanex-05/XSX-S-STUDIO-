"""Timeline: keyframed values with easing, sampled at any time t.

Phase 4 uses it for the living parts of a still frame -- rain phase,
neon flicker, lamp breathing -- so a hero render is one sampled moment
of an animated scene, not a frozen diagram.  Phase 5 (walk cycle /
envelope action) will drive poses from the same tracks.  Deterministic:
sample(t) always returns the same value, so renders are reproducible.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field


def _smoothstep(f):
    return f * f * (3 - 2 * f)


def _ease_in_out(f):
    return 0.5 - 0.5 * math.cos(f * math.pi)


EASINGS = {"linear": lambda f: f, "smooth": _smoothstep,
           "ease_in_out": _ease_in_out,
           "hold": lambda f: 0.0}


@dataclass
class Track:
    """One animated value: sorted (time, value) keys + easing."""
    keys: list
    easing: str = "smooth"
    loop: float = 0.0        # seconds; 0 = clamp at the ends

    def sample(self, t):
        keys = sorted(self.keys)
        if self.loop > 0:
            t = t % self.loop
        if t <= keys[0][0]:
            return keys[0][1]
        if t >= keys[-1][0]:
            return keys[-1][1]
        for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
            if t0 <= t <= t1:
                f = (t - t0) / max(t1 - t0, 1e-9)
                return v0 + (v1 - v0) * EASINGS[self.easing](f)
        return keys[-1][1]


@dataclass
class Timeline:
    tracks: dict = field(default_factory=dict)

    def add(self, name, keys, easing="smooth", loop=0.0):
        self.tracks[name] = Track(keys, easing, loop)
        return self

    def sample(self, name, t, default=0.0):
        track = self.tracks.get(name)
        return track.sample(t) if track else default

    def sample_all(self, t):
        return {name: track.sample(t)
                for name, track in self.tracks.items()}


def noir_scene_timeline():
    """The hero scene's ambient animation: rain falls in a 1.4 s loop,
    the amber lamp breathes slowly, the cyan neon flickers with one
    dropout -- sampled at the render instant for a living still."""
    tl = Timeline()
    tl.add("rain_phase", [(0.0, 0.0), (1.4, 1.0)],
           easing="linear", loop=1.4)
    tl.add("lamp_breath", [(0.0, 0.92), (2.6, 1.0), (5.2, 0.92)],
           easing="ease_in_out", loop=5.2)
    tl.add("neon_flicker",
           [(0.0, 1.0), (1.10, 1.0), (1.16, 0.35), (1.22, 0.9),
            (1.28, 0.45), (1.38, 1.0), (3.4, 1.0)],
           easing="linear", loop=3.4)
    tl.add("fog_drift", [(0.0, 0.0), (8.0, 1.0)],
           easing="linear", loop=8.0)
    return tl

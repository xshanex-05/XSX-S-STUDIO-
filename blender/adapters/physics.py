"""Cloth and hair bakes -> point/strand contracts.

Sampling rules that matter for stop motion:

* A bake is sampled, never re-simulated, by the scene builder:
  ``cloth_frame_at(bake, t)`` is pure lookup, so scrubbing,
  looping and held frames are free and identical every time.
* ``held=True`` snaps the sample time down to the pose rate
  (default 12/s, on twos at 24) BEFORE lookup, so the cloth holds
  with the body instead of boiling smoothly inside a held pose.
  Hair bakes made in held mode already repeat frames; snapping
  again is harmless and keeps one rule for both.
* Interpolation between baked frames is linear and explicit
  (``interpolate=True``); the default is nearest-frame, because a
  held pose must show an authored/simulated state, not a blend
  nobody simulated.
"""
from __future__ import annotations

import math

from .contracts import (
    HairFrameContract, PointFrameContract, SpaceMapping, finite,
)

__all__ = [
    "cloth_frame_at", "cloth_bake_frames", "sample_cloth_bake",
    "hair_frame_at", "hair_bake_frames", "sample_hair_bake",
    "bake_cloth", "bake_hair",
]


def _snap(t, held, hold_fps):
    t = finite(t, "time")
    if t < 0:
        raise ValueError("time must be >= 0")
    if not held:
        return t
    if hold_fps <= 0:
        raise ValueError("hold_fps must be > 0")
    return math.floor(t * hold_fps + 1e-9) / hold_fps


def _frame_number(t, fps, frame_start):
    return frame_start + int(math.floor(t * fps + 1e-9))


def cloth_frame_at(bake, t, name="cloth", mapping=None, pinned=(),
                   held=False, hold_fps=12.0, interpolate=False,
                   fps=24.0, frame_start=0):
    """One ClothBake sample -> PointFrameContract (Blender space).

    ``pinned`` is the anchor index set (the bake itself does not
    record which points were pinned; the sim that made it knows)."""
    mapping = mapping or SpaceMapping()
    sample_t = _snap(t, held, hold_fps)
    if interpolate:
        points = bake.sample(sample_t)
    else:
        points = bake.frame_at(sample_t)
    pinned_set = set(pinned)
    return PointFrameContract(
        name=name,
        points=tuple(mapping.point2d(p) for p in points),
        pinned=tuple(i in pinned_set for i in range(len(points))),
        profile=getattr(bake, "profile_name", ""),
        frame=_frame_number(t, fps, frame_start), time=t)


def cloth_bake_frames(bake, name="cloth", mapping=None, pinned=(),
                      fps=None, frame_start=0):
    """Every baked frame as contracts, in bake order -- the
    shape-key / mesh-cache keyframe list for a scene builder."""
    mapping = mapping or SpaceMapping()
    bake_fps = float(fps if fps is not None else bake.fps)
    pinned_set = set(pinned)
    out = []
    for i, points in enumerate(bake.frames):
        out.append(PointFrameContract(
            name=name,
            points=tuple(mapping.point2d(p) for p in points),
            pinned=tuple(j in pinned_set
                         for j in range(len(points))),
            profile=getattr(bake, "profile_name", ""),
            frame=frame_start + i, time=i / bake_fps))
    return tuple(out)


def sample_cloth_bake(sim, duration, fps=24.0, name="cloth",
                      mapping=None, pinned=(), frame_start=0,
                      **bake_kw):
    """Bake a ClothSim and return its frames as contracts.
    Anchor/collider callables pass through to sim.bake."""
    bake = sim.bake(duration, fps=fps, **bake_kw)
    if not pinned:
        pinned = tuple(i for i, p in enumerate(sim.points) if p.pinned)
    return cloth_bake_frames(bake, name=name, mapping=mapping,
                             pinned=pinned, frame_start=frame_start)


def bake_cloth(sim, duration, fps=24.0, **kw):
    """Alias reading as the action a scene script performs."""
    return sample_cloth_bake(sim, duration, fps=fps, **kw)


# ------------------------------------------------------------ hair
def _hair_groups(frame, mapping):
    return {name: tuple(tuple(mapping.point2d(p) for p in strand)
                        for strand in strands)
            for name, strands in frame.items()}


def hair_frame_at(bake, t, mapping=None, held=False, hold_fps=12.0,
                  fps=24.0, frame_start=0):
    """One HairBake sample -> HairFrameContract."""
    mapping = mapping or SpaceMapping()
    sample_t = _snap(t, held, hold_fps)
    frame = bake.frame_at(sample_t)
    return HairFrameContract(
        groups=_hair_groups(frame, mapping),
        mode=getattr(bake, "mode", "smooth"),
        frame=_frame_number(t, fps, frame_start), time=t)


def hair_bake_frames(bake, mapping=None, frame_start=0):
    mapping = mapping or SpaceMapping()
    return tuple(
        HairFrameContract(groups=_hair_groups(frame, mapping),
                          mode=getattr(bake, "mode", "smooth"),
                          frame=frame_start + i, time=i / bake.fps)
        for i, frame in enumerate(bake.frames))


def sample_hair_bake(system, duration, fps=24.0, mapping=None,
                     frame_start=0, **bake_kw):
    """Bake a HairSystem and return its frames as contracts."""
    bake = system.bake(duration, fps=fps, **bake_kw)
    return hair_bake_frames(bake, mapping=mapping,
                            frame_start=frame_start)


def bake_hair(system, duration, fps=24.0, **kw):
    return sample_hair_bake(system, duration, fps=fps, **kw)

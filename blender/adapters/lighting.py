"""Lighting preset timeline -> LightingFrameContract.

``blender.lighting_presets`` is pure data (no bpy) and
``blender.lighting_system`` is the bpy consumer.  This adapter sits
between them: it samples the preset timeline into typed contracts
so a scene builder, a test, or a golden file can read the exact
lighting state at time t without building a scene.  It never
imports lighting_system (that would drag bpy into every import).

Weather modulation is explicit and optional: pass a
WeatherContract and the frame's sky/key energies dim by
``ambient_dim``, fog takes the denser of preset/weather, and a
lightning flash lifts sky + key.  Without it, the contract is the
preset exactly as authored.
"""
from __future__ import annotations

try:  # repo root on sys.path (tests, demo, Blender with root added)
    from blender import lighting_presets as _presets
except ImportError:  # blender/ itself on sys.path (shot scripts)
    import lighting_presets as _presets

from .contracts import (
    LightContract, LightingFrameContract, WeatherContract, finite,
)

__all__ = [
    "preset_names", "lighting_contract_at", "lighting_timeline",
    "preset_dict_to_contract",
]

_RIG = ("key", "rim", "fill", "bounce")


def preset_names():
    return tuple(_presets.PRESET_NAMES)


def _validate_timeline(timeline):
    items = [(finite(t, "timeline time"), str(name))
             for t, name in timeline]
    if not items:
        raise ValueError("lighting timeline needs at least one key")
    for _t, name in items:
        if name not in _presets.PRESETS:
            raise ValueError("unknown lighting preset %r; have %s"
                             % (name, preset_names()))
    for prev, cur in zip(items, items[1:]):
        if cur[0] <= prev[0]:
            raise ValueError("lighting timeline times must "
                             "strictly increase")
    return items


def preset_dict_to_contract(preset, time, frame=None,
                            target=(0.0, 0.0, 0.9), weather=None):
    """One interpolated preset dict -> LightingFrameContract.

    ``target`` is the subject point the area rig aims at (the
    LightingWorld default).  ``weather`` optionally modulates."""
    lights = []
    for role in _RIG:
        spec = preset[role]
        lights.append(LightContract(
            name="light_" + role, kind="AREA",
            location=tuple(spec["pos"]), colour=tuple(spec["color"]),
            energy=float(spec["energy"]), target=tuple(target)))
    sky_strength = float(preset["sky_strength"])
    fog_density = float(preset["fog_density"])
    fog_colour = tuple(preset["fog_color"])
    exposure = float(preset["exposure"])
    if weather is not None:
        if not isinstance(weather, WeatherContract):
            raise TypeError("weather must be a WeatherContract")
        dim = 1.0 - 0.55 * weather.ambient_dim
        flash = weather.lightning_flash
        sky_strength = sky_strength * dim + 1.6 * flash
        fog_density = max(fog_density, weather.fog_density)
        if weather.fog_density >= fog_density:
            fog_colour = weather.fog_colour
        exposure = exposure - 0.25 * weather.ambient_dim \
            + 0.35 * flash
        lights = [LightContract(
            name=light.name, kind=light.kind,
            location=light.location, colour=light.colour,
            energy=light.energy * dim
            * (1.0 + (2.2 * flash if light.name == "light_key"
                      else 0.6 * flash)),
            target=light.target, size=light.size)
            for light in lights]
    return LightingFrameContract(
        time=time, frame=frame,
        sky=tuple(tuple(stop) for stop in preset["sky"]),
        sky_strength=sky_strength,
        sun_colour=tuple(preset["sun_color"]),
        sun_strength=float(preset["sun_strength"]),
        sun_direction=tuple(preset["sun_dir"]),
        lights=tuple(lights), fog_colour=fog_colour,
        fog_density=fog_density, exposure=exposure,
        practical=float(preset["practical"]),
        stars=float(preset["stars"]), godray=float(preset["godray"]),
        cloud=tuple(preset["cloud"]),
        horizon_glow=tuple(preset["horizon_glow"]))


def lighting_contract_at(timeline, t, fps=24.0, frame_start=0,
                         target=(0.0, 0.0, 0.9), weather=None):
    """Sample a [(time, preset_name), ...] timeline at ``t``.
    Ends hold; segments smoothstep, exactly as preset_at."""
    items = _validate_timeline(timeline)
    t = finite(t, "time")
    preset = _presets.preset_at(items, t)
    frame = frame_start + int(t * fps) if t >= 0 else frame_start
    return preset_dict_to_contract(preset, t, frame=frame,
                                   target=target, weather=weather)


def lighting_timeline(timeline, duration, fps=24.0, frame_start=0,
                      target=(0.0, 0.0, 0.9), weather_at=None):
    """Sample a whole timeline at frame rate -> contracts.

    ``weather_at`` is an optional callable t -> WeatherContract,
    sampled on the same clock (storm dimming a dawn, say)."""
    if duration < 0 or fps <= 0:
        raise ValueError("duration >= 0 and fps > 0 required")
    count = int(round(duration * fps)) + 1
    return tuple(
        lighting_contract_at(
            timeline, i / fps, fps=fps, frame_start=frame_start,
            target=target,
            weather=weather_at(i / fps) if weather_at else None)
        for i in range(count))

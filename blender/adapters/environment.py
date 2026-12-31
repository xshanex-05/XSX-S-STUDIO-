"""Weather, VFX particles, depth layers and procedural set
dressing -> contracts.

Colour boundary: environment/vfx colours are 0..255 tuples;
contracts are 0..1.  Conversion happens here, once, via
:func:`rgb255` -- a 255-tuple reaching Blender would blow out to
white and read as a lighting bug, not a data bug.

Weather -> particles: a WeatherSystem sample names an emitter
preset and a live emission rate/wind.  :func:`sample_weather_particles`
steps a real ``vfx.ParticleSystem`` with the rate re-read from the
weather every frame and the weather's own wind as the particle
wind, so rain, cloth and hair all agree which way the storm goes.
Deterministic in (profile, seed, duration, fps).
"""
from __future__ import annotations

import math

from environment.layers import LayerStack
from environment.weather import WeatherSystem
from vfx.particles import ParticleSystem, get_preset, preset_names

from .contracts import (
    LayerContract, ParticleContract, ParticleFrameContract,
    PropContract, SpaceMapping, Transform, WeatherContract,
    quat_from_euler_deg,
)

__all__ = [
    "rgb255", "weather_contract_at", "weather_emitter_preset",
    "weather_emitter_config", "sample_weather_particles",
    "particle_snapshot_to_contract", "particle_frame_contract",
    "particle_bake_frames", "sample_particle_bake",
    "layer_contracts", "prop_to_contract", "props_to_contracts",
]

# Weather particle names that differ from vfx preset names.
_PRESET_ALIASES = {
    "streak": "speed-lines",
    "leaf": "leaves",
    "firefly": "fireflies",
    "ember": "embers",
    "none": None,
}


def rgb255(colour):
    """(r, g, b) 0..255 -> 0..1 floats, clamped."""
    return tuple(max(0.0, min(1.0, float(c) / 255.0))
                 for c in tuple(colour)[:3])


def _wind_blender(wind, mapping):
    wx, wy = wind
    sx = -mapping.scale if mapping.flip_x else mapping.scale
    return (sx * wx, 0.0, -mapping.scale * wy)


def weather_contract_at(weather, t, mapping=None, frame=None):
    """WeatherSystem sample at ``t`` -> WeatherContract."""
    if not isinstance(weather, WeatherSystem):
        raise TypeError("weather must be a WeatherSystem")
    mapping = mapping or SpaceMapping()
    sample = weather.sample(t)
    return WeatherContract(
        profile=sample["profile"], particle=sample["particle"],
        intensity=sample["intensity"],
        emission_rate=sample["emission_rate"],
        fall_speed=sample["fall_speed"],
        wind=_wind_blender(sample["wind"], mapping),
        turbulence=sample["turbulence"], size=sample["size"],
        opacity=sample["opacity"], colour=rgb255(sample["colour"]),
        fog_density=sample["fog_density"],
        fog_colour=rgb255(sample["fog_colour"]),
        glow=sample["glow"], flutter=sample["flutter"],
        swirl=sample["swirl"],
        lightning_flash=sample["lightning_flash"],
        ambient_dim=sample["ambient_dim"],
        frame=frame, time=t)


def weather_emitter_preset(particle_name):
    """vfx preset name for a weather particle kind, or None when
    the weather has no particles (rate 0 / kind 'none')."""
    name = _PRESET_ALIASES.get(particle_name, particle_name)
    if name is None:
        return None
    if name not in preset_names():
        raise ValueError("no vfx preset for weather particle %r "
                         "(have %s)" % (particle_name,
                                        preset_names()))
    return name


def weather_emitter_config(weather, t=0.0, origin=(0.0, -1.2),
                           shape="box", shape_size=(3.2, 0.4)):
    """EmitterConfig for the weather at ``t``: preset shape/life,
    weather rate/size/opacity/colour/fall.  ``origin``/``shape``
    are scene-space (y down) emitter placement -- rain spawns
    above the frame, embers below it; the caller owns that call."""
    sample = weather.sample(t)
    preset = weather_emitter_preset(sample["particle"])
    if preset is None:
        return None
    base = get_preset(preset)
    fall = sample["fall_speed"]
    direction = base.direction
    speed = base.speed
    if fall != 0.0:
        # weather fall speed is the mean downward speed; keep the
        # preset's spread around it
        spread = max(0.05, (speed[1] - speed[0]) / 2.0)
        centre = abs(fall)
        speed = (max(0.01, centre - spread), centre + spread)
        direction = (direction[0], 1.0 if fall > 0 else -1.0)
    colour = tuple(int(c) for c in sample["colour"])
    return base.with_overrides(
        rate=sample["emission_rate"], origin=tuple(origin),
        shape=shape, shape_size=tuple(shape_size),
        direction=direction, speed=speed,
        size=(sample["size"], sample["size"] * 1.4),
        opacity=(sample["opacity"], 0.0),
        colour=(colour, colour),
        turbulence=max(base.turbulence, sample["turbulence"]))


def particle_snapshot_to_contract(snapshot, mapping=None):
    """One vfx particle snapshot dict -> ParticleContract."""
    mapping = mapping or SpaceMapping()
    sx = -mapping.scale if mapping.flip_x else mapping.scale
    return ParticleContract(
        location=mapping.point2d((snapshot["x"], snapshot["y"])),
        velocity=(sx * snapshot["vx"], 0.0,
                  -mapping.scale * snapshot["vy"]),
        size=snapshot["size"] * mapping.scale,
        opacity=snapshot["opacity"],
        colour=rgb255(snapshot["colour"]) + (snapshot["opacity"],),
        rotation_rad=snapshot.get("rotation", 0.0),
        layer=snapshot.get("layer", ""),
        age=snapshot.get("age", 0.0),
        fraction=snapshot.get("fraction", 0.0))


def particle_frame_contract(snapshots, name="particles", mapping=None,
                            frame=None, time=None):
    return ParticleFrameContract(
        name=name,
        particles=tuple(particle_snapshot_to_contract(s, mapping)
                        for s in snapshots),
        frame=frame, time=time)


def particle_bake_frames(bake, name="particles", mapping=None,
                         frame_start=0):
    """ParticleBake -> tuple[ParticleFrameContract]."""
    return tuple(
        particle_frame_contract(frame, name=name, mapping=mapping,
                                frame=frame_start + i,
                                time=i / bake.fps)
        for i, frame in enumerate(bake.frames))


def sample_particle_bake(system, duration, fps=24.0,
                         name="particles", mapping=None,
                         frame_start=0):
    """Bake a ParticleSystem/LayeredEmitter to contracts."""
    bake = system.bake(duration, fps=fps)
    return particle_bake_frames(bake, name=name, mapping=mapping,
                                frame_start=frame_start)


def sample_weather_particles(weather, duration, fps=24.0, seed=3,
                             mapping=None, frame_start=0,
                             origin=(0.0, -1.2), shape="box",
                             shape_size=(3.2, 0.4), name=None):
    """Step weather-driven particles; return (frames, weather
    contracts) sampled on the same clock.

    The emitter rate is re-read from the weather each frame (gusts
    visibly thicken the rain) and particle wind is the weather's
    wind at that instant.  Frame 0 is the empty emitter at t=0;
    pass a prewarmed preset via origin/shape choices if the shot
    must open mid-storm."""
    if duration < 0 or fps <= 0:
        raise ValueError("duration >= 0 and fps > 0 required")
    config = weather_emitter_config(weather, 0.0, origin=origin,
                                    shape=shape,
                                    shape_size=shape_size)
    label = name or ("weather_" + weather.profile.name)
    frame_count = int(round(duration * fps)) + 1
    weather_frames = tuple(
        weather_contract_at(weather, i / fps, mapping=mapping,
                            frame=frame_start + i)
        for i in range(frame_count))
    if config is None:
        empty = tuple(ParticleFrameContract(
            name=label, particles=(), frame=frame_start + i,
            time=i / fps) for i in range(frame_count))
        return empty, weather_frames
    system = ParticleSystem(
        config, seed=seed,
        wind=lambda x, y, t: weather.wind_at(t))
    frames = [particle_frame_contract(system.snapshot(), name=label,
                                      mapping=mapping,
                                      frame=frame_start, time=0.0)]
    for i in range(1, frame_count):
        t = i / fps
        # live rate: gusts change density, not just wind
        system.config = system.config.with_overrides(
            rate=weather.emission_rate_at(t))
        system.step(1.0 / fps)
        frames.append(particle_frame_contract(
            system.snapshot(), name=label, mapping=mapping,
            frame=frame_start + i, time=t))
    return tuple(frames), weather_frames


# ------------------------------------------------------------ layers / props
def layer_contracts(stack, camera_x=0.0, camera_y=0.0):
    """LayerStack -> tuple[LayerContract] in draw order (far to
    near).  Blender Y places the focus plane at y=0: background
    layers sit at +Y behind the subject, foreground at -Y toward
    the camera, matching the miniature-set convention."""
    if not isinstance(stack, LayerStack):
        raise TypeError("stack must be a LayerStack")
    out = []
    for layer in stack.draw_order():
        treatment = stack.treatment(layer, camera_x=camera_x,
                                    camera_y=camera_y)
        out.append(LayerContract(
            name=layer.name, depth=layer.depth,
            band=treatment["band"],
            location_y=layer.depth - stack.focus_depth,
            opacity=layer.opacity,
            parallax_factor=treatment["parallax_factor"],
            parallax_offset=treatment["parallax_offset"],
            scale_factor=treatment["scale_factor"],
            haze_factor=treatment["haze_factor"],
            dof_factor=treatment["dof_factor"],
            blur_radius=treatment["blur_radius"],
            occlusion_factor=treatment["occlusion_factor"]))
    return tuple(out)


def prop_to_contract(prop, index=0, frame_width=8.0, focus_depth=10.0,
                     ground_z=0.0):
    """Procedural Prop -> PropContract placement.

    Frame x (0..1) spreads across ``frame_width`` Blender units;
    depth places the prop behind/in front of the focus plane;
    grounded props sit at ``ground_z`` (frame y already drove the
    depth in the generator, and is kept in params).  Lean rotation
    is in the picture plane, i.e. about Blender Y."""
    name = "%s_%s_%d" % (prop.kind, prop.variant, index)
    location = ((prop.x - 0.5) * frame_width,
                prop.depth - focus_depth, ground_z)
    rotation = quat_from_euler_deg(
        (0.0, math.degrees(prop.rotation), 0.0))
    params = dict(prop.params)
    params["frame_x"] = prop.x
    params["frame_y"] = prop.y
    return PropContract(
        kind=prop.kind, variant=prop.variant,
        transform=Transform(name, location, rotation,
                            scale=(prop.scale,) * 3),
        colour=rgb255(prop.colour), depth=prop.depth,
        band=prop.band, seed=prop.seed, params=params)


def props_to_contracts(props, **kw):
    """Scatter list -> contracts, preserving far-to-near order."""
    return tuple(prop_to_contract(prop, index=i, **kw)
                 for i, prop in enumerate(props))

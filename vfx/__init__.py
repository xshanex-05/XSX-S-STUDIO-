"""VFX: deterministic particle emitters and presets.

Pure-python effect description -- particles are data (position,
size, opacity, colour) for whichever renderer draws them.
"""
from vfx.particles import (
    PRESETS as PARTICLE_PRESETS,
    EmitterConfig,
    LayeredEmitter,
    Particle,
    ParticleBake,
    ParticleSystem,
    categories as particle_categories,
    get_preset as get_particle_preset,
    make_system as make_particle_system,
    preset_names as particle_preset_names,
    waterfall_layers,
)

__all__ = [
    "PARTICLE_PRESETS", "EmitterConfig", "LayeredEmitter",
    "Particle", "ParticleBake", "ParticleSystem",
    "particle_categories", "get_particle_preset",
    "make_particle_system", "particle_preset_names",
    "waterfall_layers",
]

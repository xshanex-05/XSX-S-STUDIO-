"""Environment: depth layers, procedural scatter, weather.

Pure-python scene description -- no rendering imports.  Layers say
how depth is treated (parallax/haze/DOF/occlusion), procedural says
what is placed where, weather says what the air is doing.
"""
from environment.layers import DepthLayer, LayerStack, default_stack
from environment.procedural import (
    KINDS as PROP_KINDS,
    ArtDirection,
    Prop,
    forest,
    generate_scene,
    make_prop,
    sky_islands,
    village,
)
from environment.weather import (
    PROFILES as WEATHER_PROFILES,
    WeatherProfile,
    WeatherSystem,
    blend as blend_weather,
    get_profile as get_weather_profile,
    profile_names as weather_profile_names,
)

__all__ = [
    "DepthLayer", "LayerStack", "default_stack",
    "PROP_KINDS", "ArtDirection", "Prop", "forest", "generate_scene",
    "make_prop", "sky_islands", "village",
    "WEATHER_PROFILES", "WeatherProfile", "WeatherSystem",
    "blend_weather", "get_weather_profile", "weather_profile_names",
]

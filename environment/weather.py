"""Weather profiles: what the air is doing, sampled over time.

A profile is the whole recipe for one kind of weather -- particle
kind and rate, fall speed, wind, turbulence, fog density, colour,
glow -- and a :class:`WeatherSystem` samples it deterministically
over time: gusting intensity, wind that breathes instead of blowing
flat, lightning that flashes on a seeded schedule, fireflies that
pulse.  Renderers and particle emitters read the samples; cloth
reads :meth:`WeatherSystem.wind_field` so the scarf and the rain
agree about which way the storm is going.

Profiles: rain, snow, fog, wind, dust, storm, lightning, leaves,
fireflies, embers, pollen, magic.  ``blend`` interpolates two
profiles for transitions (fog lifting into pollen morning).
Pure python, deterministic per seed.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, replace

from physics.wind import WindField


@dataclass(frozen=True)
class WeatherProfile:
    name: str
    particle: str = "none"       # emitter preset name / kind
    rate: float = 0.0            # particles per second at intensity 1
    fall_speed: float = 0.0      # scene units/s downward (negative rises)
    wind_strength: float = 0.0   # character units/s^2, as physics.wind
    wind_direction: tuple = (1.0, 0.0)
    gust: float = 0.4            # 0 steady .. 1 fully gusting
    turbulence: float = 0.3
    size: float = 0.02           # particle size, scene units
    opacity: float = 0.7
    colour: tuple = (200, 210, 225)
    fog_density: float = 0.0     # per scene unit, as environment.layers
    fog_colour: tuple = (170, 182, 200)
    glow: float = 0.0            # emissive strength 0..1
    flutter: float = 0.0         # sideways oscillation (leaves, snow)
    swirl: float = 0.0           # rotational drift (magic, embers)
    lightning_per_minute: float = 0.0
    ambient_dim: float = 0.0     # how much it darkens the scene 0..1

    def __post_init__(self):
        if self.rate < 0 or self.fog_density < 0:
            raise ValueError("rate/fog_density must be >= 0")
        for f in ("gust", "opacity", "glow", "ambient_dim"):
            if not 0.0 <= getattr(self, f) <= 1.0:
                raise ValueError(f"{f} must be in [0, 1]")

    def with_overrides(self, **kw):
        return replace(self, **kw)


PROFILES = {
    "rain": WeatherProfile(
        "rain", particle="rain", rate=420, fall_speed=2.6,
        wind_strength=1.1, wind_direction=(0.35, 0.0), gust=0.35,
        turbulence=0.12, size=0.012, opacity=0.55,
        colour=(168, 190, 220), fog_density=0.012, ambient_dim=0.25),
    "snow": WeatherProfile(
        "snow", particle="snow", rate=160, fall_speed=0.32,
        wind_strength=0.55, gust=0.5, turbulence=0.5, size=0.03,
        opacity=0.9, colour=(245, 248, 255), fog_density=0.02,
        fog_colour=(225, 232, 242), flutter=0.8, ambient_dim=0.08),
    "fog": WeatherProfile(
        "fog", particle="fog-puff", rate=14, fall_speed=0.0,
        wind_strength=0.18, gust=0.25, turbulence=0.2, size=0.55,
        opacity=0.32, colour=(196, 206, 220), fog_density=0.16,
        fog_colour=(196, 206, 220), ambient_dim=0.18),
    "wind": WeatherProfile(
        "wind", particle="streak", rate=40, fall_speed=0.0,
        wind_strength=3.4, wind_direction=(1.0, -0.08), gust=0.85,
        turbulence=0.65, size=0.05, opacity=0.35,
        colour=(220, 228, 238), flutter=0.4),
    "dust": WeatherProfile(
        "dust", particle="dust", rate=90, fall_speed=0.05,
        wind_strength=0.8, gust=0.6, turbulence=0.55, size=0.016,
        opacity=0.5, colour=(214, 192, 150), fog_density=0.03,
        fog_colour=(214, 196, 160), ambient_dim=0.12),
    "storm": WeatherProfile(
        "storm", particle="rain", rate=800, fall_speed=3.4,
        wind_strength=4.6, wind_direction=(0.8, 0.1), gust=0.95,
        turbulence=0.9, size=0.014, opacity=0.65,
        colour=(150, 172, 205), fog_density=0.05,
        fog_colour=(120, 134, 158), lightning_per_minute=3.0,
        ambient_dim=0.5),
    "lightning": WeatherProfile(
        "lightning", particle="rain", rate=260, fall_speed=2.8,
        wind_strength=1.6, gust=0.6, turbulence=0.4, size=0.012,
        opacity=0.5, colour=(170, 192, 224), fog_density=0.03,
        lightning_per_minute=9.0, ambient_dim=0.42),
    "leaves": WeatherProfile(
        "leaves", particle="leaf", rate=55, fall_speed=0.42,
        wind_strength=1.3, wind_direction=(0.9, -0.15), gust=0.75,
        turbulence=0.8, size=0.045, opacity=0.95,
        colour=(196, 132, 64), flutter=1.0, swirl=0.6),
    "fireflies": WeatherProfile(
        "fireflies", particle="firefly", rate=38, fall_speed=-0.02,
        wind_strength=0.12, gust=0.3, turbulence=0.7, size=0.022,
        opacity=0.95, colour=(255, 226, 130), glow=1.0,
        flutter=0.7, swirl=0.8, ambient_dim=0.35),
    "embers": WeatherProfile(
        "embers", particle="ember", rate=110, fall_speed=-0.55,
        wind_strength=0.7, wind_direction=(0.5, -0.4), gust=0.55,
        turbulence=0.85, size=0.014, opacity=0.95,
        colour=(255, 150, 60), glow=0.9, flutter=0.5, swirl=0.7),
    "pollen": WeatherProfile(
        "pollen", particle="pollen", rate=70, fall_speed=0.06,
        wind_strength=0.45, gust=0.45, turbulence=0.6, size=0.012,
        opacity=0.75, colour=(250, 232, 160), glow=0.25,
        flutter=0.6),
    "magic": WeatherProfile(
        "magic", particle="sparkle", rate=85, fall_speed=-0.12,
        wind_strength=0.3, wind_direction=(0.2, -0.3), gust=0.4,
        turbulence=0.75, size=0.02, opacity=0.9,
        colour=(190, 160, 255), glow=0.85, flutter=0.8, swirl=1.0),
}


def profile_names():
    return tuple(sorted(PROFILES))


def get_profile(name):
    if isinstance(name, WeatherProfile):
        return name
    try:
        return PROFILES[name]
    except KeyError:
        raise KeyError(
            f"unknown weather profile {name!r}; have {profile_names()}"
        ) from None


_NUMERIC = ("rate", "fall_speed", "wind_strength", "gust",
            "turbulence", "size", "opacity", "fog_density", "glow",
            "flutter", "swirl", "lightning_per_minute", "ambient_dim")


def blend(a, b, f):
    """Interpolate two profiles; ``f`` 0 = a, 1 = b (clamped).

    Particle kind and name follow the nearer end; colours and wind
    direction lerp (direction re-normalised by consumers).
    """
    a, b = get_profile(a), get_profile(b)
    f = max(0.0, min(1.0, float(f)))
    kw = {field: getattr(a, field)
          + (getattr(b, field) - getattr(a, field)) * f
          for field in _NUMERIC}
    kw["colour"] = tuple(int(round(x + (y - x) * f))
                         for x, y in zip(a.colour, b.colour))
    kw["fog_colour"] = tuple(int(round(x + (y - x) * f))
                             for x, y in zip(a.fog_colour,
                                             b.fog_colour))
    kw["wind_direction"] = tuple(
        x + (y - x) * f
        for x, y in zip(a.wind_direction, b.wind_direction))
    nearer = a if f < 0.5 else b
    return WeatherProfile(name=f"{a.name}->{b.name}",
                          particle=nearer.particle, **kw)


class WeatherSystem:
    """Deterministic time sampling of one profile.

    Intensity breathes on seeded sine components scaled by the
    profile's gust amount; lightning strikes are pre-scheduled from
    the seed (exponential gaps at the profile's rate) so a bake and
    a live run flash on the same frames.
    """

    def __init__(self, profile="rain", seed=5, intensity=1.0):
        self.profile = get_profile(profile)
        if intensity < 0:
            raise ValueError("intensity must be >= 0")
        self.base_intensity = float(intensity)
        self.seed = seed
        rng = random.Random(seed)
        self._waves = [(rng.uniform(0.25, 0.9), rng.uniform(0, math.tau),
                        rng.uniform(0.4, 1.0)) for _ in range(3)]
        self._strike_rng = random.Random(seed ^ 0x5EED)
        self._strikes = []          # scheduled strike times, grown lazily
        self._next_strike = self._draw_gap()

    # -- intensity / wind -------------------------------------------------
    def intensity_at(self, t):
        """0..~1.6 multiplier; gusty profiles swing, calm ones hold."""
        gust = self.profile.gust
        wave = sum(w * math.sin(f * math.tau * t + phase)
                   for f, phase, w in self._waves)
        wave /= sum(w for _, _, w in self._waves)     # -1..1
        return max(0.0, self.base_intensity
                   * (1.0 - 0.45 * gust + 0.55 * gust * wave))

    def wind_at(self, t):
        """Wind acceleration vector at time ``t``."""
        p = self.profile
        strength = p.wind_strength * self.intensity_at(t)
        dx, dy = p.wind_direction
        norm = math.hypot(dx, dy) or 1.0
        return (strength * dx / norm, strength * dy / norm)

    def wind_field(self, seed=None):
        """A ``physics.wind.WindField`` matching this weather."""
        p = self.profile
        return WindField(direction=p.wind_direction,
                         strength=p.wind_strength * self.base_intensity,
                         gust=p.gust, turbulence=p.turbulence,
                         seed=self.seed if seed is None else seed)

    def fog_density_at(self, t):
        return self.profile.fog_density * (0.7 + 0.3
                                           * self.intensity_at(t))

    def emission_rate_at(self, t):
        return self.profile.rate * self.intensity_at(t)

    # -- lightning ---------------------------------------------------------
    def _draw_gap(self):
        rate = self.profile.lightning_per_minute
        if rate <= 0:
            return math.inf
        return self._strike_rng.expovariate(rate / 60.0)

    def _ensure_strikes(self, until):
        while self._next_strike <= until:
            self._strikes.append(self._next_strike)
            self._next_strike += self._draw_gap()

    def lightning_events(self, duration):
        """Strike times in ``[0, duration]`` (seeded, stable)."""
        if duration < 0:
            raise ValueError("duration must be >= 0")
        self._ensure_strikes(duration)
        return [s for s in self._strikes if s <= duration]

    def lightning_flash(self, t):
        """Flash brightness 0..1 at ``t``: sharp attack, double decay.

        Real strikes strobe: a main bolt then a weaker re-strike a
        beat later.  Modelled as two exponentials so a renderer can
        just multiply ambient light by ``1 + flash``.
        """
        if self.profile.lightning_per_minute <= 0 or t < 0:
            return 0.0
        self._ensure_strikes(t)
        flash = 0.0
        for strike in self._strikes:
            dt = t - strike
            if dt < 0:
                break
            if dt > 1.2:
                continue
            flash = max(flash, math.exp(-dt * 14.0)
                        + 0.55 * math.exp(-abs(dt - 0.16) * 22.0))
        return min(1.0, flash)

    # -- whole-frame sample --------------------------------------------------
    def sample(self, t):
        """Everything a renderer/emitter needs for one instant."""
        p = self.profile
        intensity = self.intensity_at(t)
        return {
            "profile": p.name,
            "particle": p.particle,
            "intensity": intensity,
            "emission_rate": p.rate * intensity,
            "fall_speed": p.fall_speed,
            "wind": self.wind_at(t),
            "turbulence": p.turbulence,
            "size": p.size,
            "opacity": p.opacity,
            "colour": p.colour,
            "fog_density": self.fog_density_at(t),
            "fog_colour": p.fog_colour,
            "glow": p.glow,
            "flutter": p.flutter,
            "swirl": p.swirl,
            "lightning_flash": self.lightning_flash(t),
            "ambient_dim": p.ambient_dim * min(1.0, intensity),
        }

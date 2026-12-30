"""Particle emitters: rate, lifetime, turbulence, wind, bake cache.

One deterministic system covers the effects a story scene reaches
for -- water (spray, splash, a layered waterfall), smoke, fire
(flame, embers, sparks), atmosphere (dust, fog puffs, pollen,
fireflies) and motion accents (speed streaks, impact bursts, trails,
falling leaves).  A preset is just an :class:`EmitterConfig`; scenes
override fields instead of forking code.

Particles are data: position, velocity, age, size, opacity, colour,
all sampled by the renderer.  Size/opacity/colour follow start->end
curves over each particle's life; turbulence is a deterministic
sine field (same seed, same swirl, frame for frame); wind is a
constant vector or any ``(x, y, t) -> (fx, fy)`` callable, so
``environment.weather`` and cloth share one air.

Like cloth, a system can ``bake(duration, fps)`` into random-access
frames for scrubbing/looping, and the bake is cached.  Pure python.
Units: scene space, y down, seconds; colours ``(r, g, b)`` 0..255.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class EmitterConfig:
    name: str = "emitter"
    category: str = "atmospheric"   # water/smoke/fire/atmospheric/motion
    rate: float = 60.0              # particles per second
    burst: int = 0                  # one-shot count on first step
    lifetime: tuple = (0.8, 1.6)    # (min, max) seconds
    origin: tuple = (0.0, 0.0)
    shape: str = "point"            # point / line / box / disc
    shape_size: tuple = (0.0, 0.0)  # line length / box w,h / disc r
    direction: tuple = (0.0, -1.0)  # initial velocity direction
    speed: tuple = (0.4, 0.9)       # (min, max) units/s
    spread: float = 0.35            # direction cone half-angle, radians
    gravity: float = 0.0            # y acceleration (negative rises)
    drag: float = 0.4               # velocity damping per second
    turbulence: float = 0.3         # sine-field strength
    turbulence_scale: float = 2.2   # sine-field spatial frequency
    wind: tuple = (0.0, 0.0)        # constant wind acceleration
    size: tuple = (0.03, 0.06)      # (start, end) over life
    opacity: tuple = (0.9, 0.0)     # (start, end) over life
    colour: tuple = ((255, 255, 255), (255, 255, 255))  # start, end
    curve: str = "linear"           # linear / ease-in / ease-out
    max_particles: int = 4000
    prewarm: float = 0.0            # seconds simulated before frame 0

    def __post_init__(self):
        if self.rate < 0 or self.burst < 0 or self.max_particles < 1:
            raise ValueError("rate/burst >= 0, max_particles >= 1")
        if self.lifetime[0] <= 0 or self.lifetime[1] < self.lifetime[0]:
            raise ValueError("lifetime must be (positive, >= min)")
        if self.shape not in ("point", "line", "box", "disc"):
            raise ValueError(f"unknown emitter shape {self.shape!r}")
        if self.curve not in ("linear", "ease-in", "ease-out"):
            raise ValueError(f"unknown curve {self.curve!r}")
        if self.drag < 0 or self.turbulence < 0:
            raise ValueError("drag/turbulence must be >= 0")

    def with_overrides(self, **kw):
        return replace(self, **kw)


def _curve_value(curve, f):
    if curve == "ease-in":
        return f * f
    if curve == "ease-out":
        return 1.0 - (1.0 - f) ** 2
    return f


def _lerp(a, b, f):
    return a + (b - a) * f


def _lerp_colour(a, b, f):
    return tuple(max(0, min(255, int(round(_lerp(x, y, f)))))
                 for x, y in zip(a, b))


@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    age: float
    lifetime: float
    size_start: float
    size_end: float
    opacity_start: float
    opacity_end: float
    colour_start: tuple
    colour_end: tuple
    phase: float                 # turbulence / flicker phase
    rotation: float = 0.0
    spin: float = 0.0
    layer: str = ""

    @property
    def fraction(self):
        return min(1.0, self.age / self.lifetime) if self.lifetime else 1.0

    @property
    def alive(self):
        return self.age < self.lifetime

    def _f(self, curve):
        return _curve_value(curve, self.fraction)

    def size_at(self, curve="linear"):
        return _lerp(self.size_start, self.size_end, self._f(curve))

    def opacity_at(self, curve="linear"):
        return max(0.0, min(1.0, _lerp(self.opacity_start,
                                       self.opacity_end,
                                       self._f(curve))))

    def colour_at(self, curve="linear"):
        return _lerp_colour(self.colour_start, self.colour_end,
                            self._f(curve))

    def snapshot(self, curve="linear"):
        """Renderer-ready dict for one particle at its current age."""
        return {"x": self.x, "y": self.y, "vx": self.vx, "vy": self.vy,
                "size": self.size_at(curve),
                "opacity": self.opacity_at(curve),
                "colour": self.colour_at(curve),
                "rotation": self.rotation, "age": self.age,
                "fraction": self.fraction, "layer": self.layer}


class ParticleBake:
    """Baked particle frames with random access.

    Each frame is a tuple of snapshot dicts.  Frame 0 is after any
    prewarm, so a looping waterfall never starts empty.
    """

    def __init__(self, frames, fps, name=""):
        if fps <= 0 or not frames:
            raise ValueError("a bake needs fps > 0 and >= 1 frame")
        self.frames = tuple(tuple(f) for f in frames)
        self.fps = float(fps)
        self.name = name

    def __len__(self):
        return len(self.frames)

    @property
    def duration(self):
        return (len(self.frames) - 1) / self.fps

    def frame_at(self, t):
        i = int(round(max(0.0, t) * self.fps))
        return self.frames[min(i, len(self.frames) - 1)]


class ParticleSystem:
    """One emitter, stepped explicitly; deterministic per seed.

    ``wind`` may override the config's constant wind with a callable
    ``(x, y, t) -> (fx, fy)`` (e.g. a ``WindField.sample``).
    """

    def __init__(self, config=None, seed=3, wind=None, layer=""):
        self.config = config or EmitterConfig()
        self.seed = seed
        self.layer = layer or self.config.name
        self._wind_fn = wind if callable(wind) else None
        self._reset_state()
        if self.config.prewarm > 0:
            steps = max(1, int(round(self.config.prewarm * 60)))
            for _ in range(steps):
                self.step(self.config.prewarm / steps)

    def _reset_state(self):
        self._rng = random.Random(self.seed)
        self.particles = []
        self.time = 0.0
        self._emit_credit = 0.0
        self._burst_done = False
        self._bake_cache = {}
        self.total_spawned = 0

    def reset(self):
        cache = self._bake_cache
        self._reset_state()
        self._bake_cache = cache
        if self.config.prewarm > 0:
            steps = max(1, int(round(self.config.prewarm * 60)))
            for _ in range(steps):
                self.step(self.config.prewarm / steps)

    @property
    def alive_count(self):
        return len(self.particles)

    # -- spawning ---------------------------------------------------------
    def _spawn_position(self):
        cfg, rng = self.config, self._rng
        ox, oy = cfg.origin
        if cfg.shape == "line":
            f = rng.uniform(-0.5, 0.5) * cfg.shape_size[0]
            return ox + f, oy
        if cfg.shape == "box":
            return (ox + rng.uniform(-0.5, 0.5) * cfg.shape_size[0],
                    oy + rng.uniform(-0.5, 0.5) * cfg.shape_size[1])
        if cfg.shape == "disc":
            angle = rng.uniform(0, math.tau)
            radius = cfg.shape_size[0] * math.sqrt(rng.random())
            return ox + radius * math.cos(angle), \
                oy + radius * math.sin(angle)
        return ox, oy

    def _spawn(self):
        cfg, rng = self.config, self._rng
        if len(self.particles) >= cfg.max_particles:
            return None
        x, y = self._spawn_position()
        base = math.atan2(cfg.direction[1], cfg.direction[0])
        angle = base + rng.uniform(-cfg.spread, cfg.spread)
        speed = rng.uniform(cfg.speed[0], cfg.speed[1])
        jitter = rng.uniform(0.8, 1.25)      # per-particle size variety
        particle = Particle(
            x=x, y=y,
            vx=speed * math.cos(angle), vy=speed * math.sin(angle),
            age=0.0,
            lifetime=rng.uniform(cfg.lifetime[0], cfg.lifetime[1]),
            size_start=cfg.size[0] * jitter,
            size_end=cfg.size[1] * jitter,
            opacity_start=cfg.opacity[0], opacity_end=cfg.opacity[1],
            colour_start=cfg.colour[0], colour_end=cfg.colour[1],
            phase=rng.uniform(0, math.tau),
            rotation=rng.uniform(0, math.tau),
            spin=rng.uniform(-1.5, 1.5),
            layer=self.layer)
        self.particles.append(particle)
        self.total_spawned += 1
        return particle

    def burst(self, count=None):
        """Spawn ``count`` (default: config burst) immediately."""
        n = self.config.burst if count is None else count
        return sum(1 for _ in range(n) if self._spawn() is not None)

    # -- simulation ---------------------------------------------------------
    def step(self, dt):
        if dt < 0:
            raise ValueError("dt must be >= 0")
        if dt == 0:
            return self.alive_count
        cfg = self.config
        if not self._burst_done:
            self._burst_done = True
            if cfg.burst:
                self.burst(cfg.burst)
        # fractional credit: rate 90/s at 60fps is 1.5/step, and the
        # half particle must not vanish or double
        self._emit_credit += cfg.rate * dt
        while self._emit_credit >= 1.0:
            self._emit_credit -= 1.0
            if self._spawn() is None:
                self._emit_credit = 0.0
                break
        t = self.time
        drag_factor = math.exp(-cfg.drag * dt)
        survivors = []
        for p in self.particles:
            p.age += dt
            if not p.alive:
                continue
            if self._wind_fn is not None:
                wx, wy = self._wind_fn(p.x, p.y, t)
            else:
                wx, wy = cfg.wind
            # deterministic turbulence: travelling sines + own phase
            s = cfg.turbulence_scale
            tx = cfg.turbulence * math.sin(
                s * p.y + 1.9 * t + p.phase)
            ty = cfg.turbulence * math.cos(
                s * p.x - 1.6 * t + p.phase * 1.7)
            p.vx = (p.vx + (wx + tx) * dt) * drag_factor
            p.vy = (p.vy + (cfg.gravity + wy + ty) * dt) * drag_factor
            p.x += p.vx * dt
            p.y += p.vy * dt
            p.rotation += p.spin * dt
            survivors.append(p)
        self.particles = survivors
        self.time += dt
        return self.alive_count

    def simulate(self, duration, dt=1.0 / 60.0):
        if duration < 0 or dt <= 0:
            raise ValueError("duration >= 0 and dt > 0 required")
        steps = int(round(duration / dt))
        for _ in range(steps):
            self.step(dt)
        return self.snapshot()

    def snapshot(self):
        return tuple(p.snapshot(self.config.curve)
                     for p in self.particles)

    def bake(self, duration, fps=24.0, use_cache=True):
        """Deterministic bake from reset; cached, random-access.

        Leaves the system reset (prewarmed) rather than at bake end.
        """
        if duration < 0 or fps <= 0:
            raise ValueError("duration >= 0 and fps > 0 required")
        key = (round(duration, 9), float(fps))
        if use_cache and key in self._bake_cache:
            return self._bake_cache[key]
        frame_count = int(round(duration * fps)) + 1
        self.reset()
        frames = [self.snapshot()]
        for _ in range(frame_count - 1):
            self.step(1.0 / fps)
            frames.append(self.snapshot())
        baked = ParticleBake(frames, fps, self.config.name)
        if use_cache:
            self._bake_cache[key] = baked
        self.reset()
        return baked

    def clear_bake_cache(self):
        self._bake_cache.clear()


# -- presets ---------------------------------------------------------------
# Category-first so a scene can ask "what water do we have?".

def _preset(name, category, **kw):
    return EmitterConfig(name=name, category=category, **kw)


PRESETS = {
    # water
    "spray": _preset(
        "spray", "water", rate=180, lifetime=(0.35, 0.8),
        direction=(0, -1), speed=(0.7, 1.6), spread=0.5,
        gravity=3.2, drag=0.25, turbulence=0.25,
        size=(0.015, 0.03), opacity=(0.85, 0.0),
        colour=((210, 235, 250), (170, 205, 235))),
    "splash": _preset(
        "splash", "water", rate=0, burst=42, lifetime=(0.3, 0.7),
        direction=(0, -1), speed=(0.5, 1.4), spread=0.9,
        gravity=3.6, drag=0.2, turbulence=0.15,
        size=(0.012, 0.026), opacity=(0.9, 0.0),
        colour=((220, 242, 255), (180, 215, 240))),
    "drips": _preset(
        "drips", "water", rate=26, lifetime=(0.5, 1.1),
        shape="line", shape_size=(0.6, 0), direction=(0, 1),
        speed=(0.02, 0.1), spread=0.05, gravity=2.8, drag=0.05,
        turbulence=0.03, size=(0.014, 0.01), opacity=(0.8, 0.55),
        colour=((200, 228, 248), (190, 220, 245))),
    "rain": _preset(
        "rain", "water", rate=420, lifetime=(0.55, 0.8),
        shape="line", shape_size=(2.4, 0), origin=(0, -1.2),
        direction=(0.18, 1), speed=(2.4, 3.1), spread=0.03,
        gravity=0.6, drag=0.02, turbulence=0.05,
        size=(0.008, 0.008), opacity=(0.55, 0.45),
        colour=((168, 190, 220), (168, 190, 220))),
    # smoke
    "smoke": _preset(
        "smoke", "smoke", rate=22, lifetime=(2.2, 4.0),
        shape="disc", shape_size=(0.09, 0), direction=(0.12, -1),
        speed=(0.22, 0.42), spread=0.22, gravity=-0.06, drag=0.35,
        turbulence=0.32, size=(0.09, 0.42), opacity=(0.42, 0.0),
        colour=((96, 98, 108), (150, 152, 160)), curve="ease-out"),
    "steam": _preset(
        "steam", "smoke", rate=34, lifetime=(1.0, 2.0),
        shape="disc", shape_size=(0.06, 0), direction=(0, -1),
        speed=(0.3, 0.55), spread=0.3, gravity=-0.1, drag=0.5,
        turbulence=0.4, size=(0.05, 0.24), opacity=(0.5, 0.0),
        colour=((238, 244, 250), (225, 233, 242)), curve="ease-out"),
    # fire
    "flame": _preset(
        "flame", "fire", rate=150, lifetime=(0.35, 0.75),
        shape="disc", shape_size=(0.07, 0), direction=(0, -1),
        speed=(0.55, 1.0), spread=0.28, gravity=-0.7, drag=0.6,
        turbulence=0.55, size=(0.07, 0.012), opacity=(0.95, 0.0),
        colour=((255, 196, 84), (214, 74, 32)), curve="ease-in"),
    "embers": _preset(
        "embers", "fire", rate=70, lifetime=(1.2, 2.6),
        shape="disc", shape_size=(0.1, 0), direction=(0.25, -1),
        speed=(0.3, 0.8), spread=0.45, gravity=-0.18, drag=0.3,
        turbulence=0.7, size=(0.014, 0.006), opacity=(1.0, 0.0),
        colour=((255, 176, 72), (160, 52, 28))),
    "sparks": _preset(
        "sparks", "fire", rate=0, burst=60, lifetime=(0.25, 0.7),
        direction=(0, -1), speed=(0.9, 2.2), spread=1.1,
        gravity=2.4, drag=0.35, turbulence=0.1,
        size=(0.01, 0.004), opacity=(1.0, 0.2),
        colour=((255, 226, 150), (255, 140, 50))),
    # atmospheric
    "dust": _preset(
        "dust", "atmospheric", rate=45, lifetime=(2.5, 5.0),
        shape="box", shape_size=(2.0, 1.2), direction=(1, 0.08),
        speed=(0.04, 0.14), spread=0.5, drag=0.12, turbulence=0.22,
        size=(0.01, 0.018), opacity=(0.0, 0.5),
        colour=((226, 208, 172), (226, 208, 172))),
    "fog-puff": _preset(
        "fog-puff", "atmospheric", rate=9, lifetime=(4.0, 7.0),
        shape="box", shape_size=(2.2, 0.5), direction=(1, 0),
        speed=(0.03, 0.09), spread=0.12, drag=0.08, turbulence=0.14,
        size=(0.5, 0.95), opacity=(0.0, 0.3),
        colour=((198, 208, 222), (198, 208, 222)), curve="ease-out"),
    "pollen": _preset(
        "pollen", "atmospheric", rate=55, lifetime=(3.0, 6.0),
        shape="box", shape_size=(2.0, 1.1), direction=(1, 0.15),
        speed=(0.05, 0.16), spread=0.7, gravity=0.015, drag=0.15,
        turbulence=0.4, size=(0.009, 0.013), opacity=(0.75, 0.0),
        colour=((250, 232, 160), (240, 214, 130))),
    "fireflies": _preset(
        "fireflies", "atmospheric", rate=26, lifetime=(3.5, 7.0),
        shape="box", shape_size=(1.9, 1.0), direction=(1, 0),
        speed=(0.03, 0.1), spread=1.2, drag=0.25, turbulence=0.55,
        size=(0.016, 0.02), opacity=(0.95, 0.15),
        colour=((255, 232, 140), (230, 200, 100))),
    "snow": _preset(
        "snow", "atmospheric", rate=150, lifetime=(2.4, 4.2),
        shape="line", shape_size=(2.4, 0), origin=(0, -1.2),
        direction=(0.22, 1), speed=(0.28, 0.45), spread=0.18,
        gravity=0.05, drag=0.3, turbulence=0.5,
        size=(0.016, 0.026), opacity=(0.95, 0.8),
        colour=((248, 250, 255), (240, 246, 255))),
    "sparkle": _preset(
        "sparkle", "atmospheric", rate=65, lifetime=(0.7, 1.6),
        shape="disc", shape_size=(0.35, 0), direction=(0, -1),
        speed=(0.06, 0.22), spread=0.9, gravity=-0.05, drag=0.4,
        turbulence=0.6, size=(0.02, 0.004), opacity=(0.0, 0.95),
        colour=((206, 178, 255), (255, 240, 200)), curve="ease-out"),
    # motion
    "speed-lines": _preset(
        "speed-lines", "motion", rate=90, lifetime=(0.28, 0.5),
        shape="box", shape_size=(0.4, 1.4), origin=(1.3, 0),
        direction=(-1, 0), speed=(2.6, 4.2), spread=0.02,
        drag=0.0, turbulence=0.0, size=(0.05, 0.05),
        opacity=(0.75, 0.0), colour=((240, 246, 255), (240, 246, 255))),
    "impact": _preset(
        "impact", "motion", rate=0, burst=36, lifetime=(0.22, 0.5),
        direction=(1, 0), speed=(0.8, 2.0), spread=math.pi,
        gravity=1.6, drag=0.8, turbulence=0.08,
        size=(0.03, 0.008), opacity=(0.95, 0.0),
        colour=((250, 240, 214), (214, 196, 160))),
    "trail": _preset(
        "trail", "motion", rate=120, lifetime=(0.4, 0.8),
        direction=(0, 0.25), speed=(0.02, 0.09), spread=0.8,
        drag=0.7, turbulence=0.3, size=(0.045, 0.01),
        opacity=(0.7, 0.0), colour=((255, 220, 150), (255, 170, 90))),
    "leaves": _preset(
        "leaves", "motion", rate=42, lifetime=(2.2, 4.0),
        shape="box", shape_size=(2.0, 0.4), origin=(0, -0.9),
        direction=(0.7, 1), speed=(0.3, 0.55), spread=0.45,
        gravity=0.12, drag=0.55, turbulence=0.85,
        size=(0.035, 0.045), opacity=(0.95, 0.85),
        colour=((204, 140, 66), (168, 96, 48))),
}


def preset_names(category=None):
    if category is None:
        return tuple(sorted(PRESETS))
    return tuple(sorted(n for n, p in PRESETS.items()
                        if p.category == category))


def categories():
    return tuple(sorted({p.category for p in PRESETS.values()}))


def get_preset(name, **overrides):
    """A preset config (copy, safe to override per scene)."""
    try:
        config = PRESETS[name]
    except KeyError:
        raise KeyError(
            f"unknown particle preset {name!r}; have {preset_names()}"
        ) from None
    return config.with_overrides(**overrides) if overrides else config


def make_system(name, seed=3, wind=None, **overrides):
    return ParticleSystem(get_preset(name, **overrides),
                          seed=seed, wind=wind)


# -- layered waterfall ------------------------------------------------------
# A waterfall reads as layers, not one emitter: the falling sheet,
# white water streaks inside it, foam where it lands, mist rising
# off the plunge pool, and spray thrown sideways.  Each layer is a
# normal config; the stack steps them together and tags snapshots.

def waterfall_layers(width=0.5, height=1.6, flow=1.0, origin=(0.0, 0.0)):
    """``{layer_name: EmitterConfig}`` for a waterfall of given size.

    ``flow`` scales every rate (dry-season trickle .. flood).
    """
    if width <= 0 or height <= 0 or flow < 0:
        raise ValueError("width/height > 0 and flow >= 0 required")
    ox, oy = origin

    def fall_time(speed, gravity):
        # solve height = speed*t + gravity*t^2/2 so sheet particles
        # die at the pool surface instead of below it
        return (-speed + math.sqrt(speed * speed
                                   + 2.0 * gravity * height)) / gravity

    sheet_time = fall_time(0.475, 3.4)
    streak_time = fall_time(0.8, 3.8)
    return {
        "sheet": EmitterConfig(
            name="waterfall-sheet", category="water",
            rate=260 * flow, lifetime=(sheet_time * 0.92,
                                       sheet_time * 1.05),
            origin=(ox, oy), shape="line", shape_size=(width, 0),
            direction=(0, 1), speed=(0.35, 0.6), spread=0.02,
            gravity=3.4, drag=0.02, turbulence=0.06,
            size=(0.035, 0.05), opacity=(0.55, 0.75),
            colour=((168, 208, 238), (205, 232, 250)),
            prewarm=sheet_time),
        "streaks": EmitterConfig(
            name="waterfall-streaks", category="water",
            rate=150 * flow, lifetime=(streak_time * 0.85,
                                       streak_time * 1.0),
            origin=(ox, oy), shape="line",
            shape_size=(width * 0.92, 0),
            direction=(0, 1), speed=(0.6, 1.0), spread=0.03,
            gravity=3.8, drag=0.01, turbulence=0.1,
            size=(0.016, 0.024), opacity=(0.85, 0.6),
            colour=((240, 250, 255), (215, 238, 252)),
            prewarm=streak_time),
        "foam": EmitterConfig(
            name="waterfall-foam", category="water",
            rate=130 * flow, lifetime=(0.7, 1.5),
            origin=(ox, oy + height), shape="line",
            shape_size=(width * 1.25, 0),
            direction=(0, -0.25), speed=(0.08, 0.3), spread=1.0,
            gravity=0.25, drag=0.9, turbulence=0.35,
            size=(0.03, 0.075), opacity=(0.9, 0.0),
            colour=((248, 252, 255), (215, 235, 248)),
            curve="ease-out", prewarm=1.2),
        "mist": EmitterConfig(
            name="waterfall-mist", category="water",
            rate=20 * flow, lifetime=(1.8, 3.4),
            origin=(ox, oy + height), shape="disc",
            shape_size=(width * 0.7, 0),
            direction=(0.15, -1), speed=(0.12, 0.3), spread=0.5,
            gravity=-0.05, drag=0.45, turbulence=0.4,
            size=(0.12, 0.4), opacity=(0.34, 0.0),
            colour=((232, 244, 252), (225, 238, 248)),
            curve="ease-out", prewarm=2.4),
        "spray": EmitterConfig(
            name="waterfall-spray", category="water",
            rate=110 * flow, lifetime=(0.4, 0.9),
            origin=(ox, oy + height), shape="line",
            shape_size=(width * 1.1, 0),
            direction=(0, -1), speed=(0.5, 1.25), spread=0.75,
            gravity=2.9, drag=0.3, turbulence=0.3,
            size=(0.012, 0.026), opacity=(0.85, 0.0),
            colour=((222, 242, 255), (190, 222, 244)),
            prewarm=0.8),
    }


class LayeredEmitter:
    """Several named systems stepped as one effect (e.g. waterfall)."""

    def __init__(self, layers, seed=3, wind=None):
        if not layers:
            raise ValueError("a layered emitter needs >= 1 layer")
        self.systems = {
            name: ParticleSystem(config, seed=seed + i, wind=wind,
                                 layer=name)
            for i, (name, config) in enumerate(sorted(layers.items()))}
        self.time = 0.0

    @classmethod
    def waterfall(cls, width=0.5, height=1.6, flow=1.0,
                  origin=(0.0, 0.0), seed=3, wind=None):
        return cls(waterfall_layers(width, height, flow, origin),
                   seed=seed, wind=wind)

    @property
    def alive_count(self):
        return sum(s.alive_count for s in self.systems.values())

    def step(self, dt):
        for system in self.systems.values():
            system.step(dt)
        self.time += dt
        return self.alive_count

    def simulate(self, duration, dt=1.0 / 60.0):
        if duration < 0 or dt <= 0:
            raise ValueError("duration >= 0 and dt > 0 required")
        for _ in range(int(round(duration / dt))):
            self.step(dt)
        return self.snapshot()

    def snapshot(self):
        """All particles, tagged by layer, in layer order."""
        out = []
        for name in sorted(self.systems):
            out.extend(self.systems[name].snapshot())
        return tuple(out)

    def snapshot_by_layer(self):
        return {name: self.systems[name].snapshot()
                for name in sorted(self.systems)}

    def reset(self):
        for system in self.systems.values():
            system.reset()
        self.time = 0.0

    def bake(self, duration, fps=24.0):
        if duration < 0 or fps <= 0:
            raise ValueError("duration >= 0 and fps > 0 required")
        frame_count = int(round(duration * fps)) + 1
        self.reset()
        frames = [self.snapshot()]
        for _ in range(frame_count - 1):
            self.step(1.0 / fps)
            frames.append(self.snapshot())
        baked = ParticleBake(frames, fps, "layered")
        self.reset()
        return baked

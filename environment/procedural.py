"""Seeded procedural environment props with art-direction controls.

One seed in, one deterministic set of placed props out: forest trees,
grass, flowers, rocks, mushrooms, clouds, floating islands, water,
buildings.  A prop is data, not pixels -- kind, position, depth,
scale, rotation, variant, colour and a ``params`` dict of the shape
numbers a renderer needs (canopy radius, window grid, wave phase...)
-- so the same scatter can feed the 2D painter, a Blender pass or a
test.

Art direction is explicit, not buried in the generator:
:class:`ArtDirection` carries the palette, density, scale range,
colour jitter, lean, roundness (soft miniature vs jagged), and
silhouette exaggeration.  Same seed + same art direction = identical
scene, bit for bit; change the palette and only colours move.

Placement respects the kind: clouds and islands live in the sky band,
water and grass on the ground band, big props keep a minimum spacing
(rejection sampling with a bounded retry, so generation always
terminates), and the result is sorted far-to-near for drawing.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

KINDS = ("tree", "grass", "flower", "rock", "mushroom", "cloud",
         "island", "water", "building")

# y bands in scene space (y down, 0 = top of frame, 1 = bottom):
# (min_y, max_y, min_depth, max_depth) with depth as in layers.py
_BANDS = {
    "cloud": (0.02, 0.30, 40.0, 90.0),
    "island": (0.08, 0.42, 25.0, 60.0),
    "building": (0.38, 0.72, 18.0, 45.0),
    "tree": (0.45, 0.88, 9.0, 34.0),
    "water": (0.68, 0.97, 7.0, 20.0),
    "rock": (0.55, 0.95, 6.0, 22.0),
    "mushroom": (0.60, 0.95, 5.0, 16.0),
    "flower": (0.62, 0.98, 4.5, 14.0),
    "grass": (0.58, 0.99, 4.0, 15.0),
}

_VARIANTS = {
    "tree": ("round", "pine", "willow", "bare"),
    "grass": ("tuft", "blade-fan", "reed"),
    "flower": ("daisy", "bell", "cluster", "tulip"),
    "rock": ("boulder", "slab", "cluster"),
    "mushroom": ("cap", "cluster", "toadstool"),
    "cloud": ("puff", "streak", "tower"),
    "island": ("rocky", "grassy", "crystal"),
    "water": ("pond", "stream", "falls-pool"),
    "building": ("house", "tower", "shop", "temple"),
}

# kinds big enough to need personal space, and their spacing radius
_SPACING = {"tree": 0.09, "building": 0.14, "island": 0.16,
            "rock": 0.05, "water": 0.12, "cloud": 0.13}


@dataclass(frozen=True)
class ArtDirection:
    """The look knobs.  Defaults: soft miniature storybook."""

    palette: tuple = (
        (86, 140, 92),     # foliage
        (120, 92, 64),     # wood / earth
        (196, 120, 110),   # accent warm
        (110, 150, 190),   # sky / water
        (232, 226, 208),   # pale neutral
        (70, 76, 96),      # shadow blue-grey
    )
    density: float = 1.0           # multiplies requested counts
    scale_min: float = 0.75
    scale_max: float = 1.3
    colour_jitter: float = 0.12    # per-prop palette variation 0..1
    lean: float = 0.05             # max rotation, radians
    roundness: float = 0.8         # 0 jagged .. 1 soft miniature
    exaggeration: float = 1.0      # silhouette push (canopy, caps...)
    saturation: float = 1.0        # colour saturation multiplier

    def __post_init__(self):
        if not self.palette:
            raise ValueError("palette must not be empty")
        if self.density < 0:
            raise ValueError("density must be >= 0")
        if not 0 < self.scale_min <= self.scale_max:
            raise ValueError("need 0 < scale_min <= scale_max")
        if not 0.0 <= self.roundness <= 1.0:
            raise ValueError("roundness must be in [0, 1]")


@dataclass(frozen=True)
class Prop:
    kind: str
    x: float                 # 0..1 across the frame
    y: float                 # 0..1 down the frame (grounding point)
    depth: float             # distance, as in environment.layers
    scale: float
    rotation: float          # radians
    variant: str
    colour: tuple            # (r, g, b) 0..255
    seed: int                # per-prop seed for renderer detail
    params: dict = field(default_factory=dict)

    @property
    def band(self):
        if self.depth < 8.0:
            return "foreground"
        if self.depth > 13.5:
            return "background"
        return "midground"


def _clamp255(v):
    return max(0, min(255, int(round(v))))


def _jitter_colour(rng, base, art):
    f = art.colour_jitter
    r, g, b = (c * rng.uniform(1.0 - f, 1.0 + f) for c in base)
    if art.saturation != 1.0:
        grey = 0.299 * r + 0.587 * g + 0.114 * b
        r = grey + (r - grey) * art.saturation
        g = grey + (g - grey) * art.saturation
        b = grey + (b - grey) * art.saturation
    return (_clamp255(r), _clamp255(g), _clamp255(b))


def _params_for(kind, rng, art):
    """Shape numbers per kind; roundness/exaggeration bend them."""
    ex = art.exaggeration
    soft = art.roundness
    if kind == "tree":
        return {"trunk_height": rng.uniform(0.35, 0.6),
                "trunk_width": rng.uniform(0.05, 0.1),
                "canopy_radius": rng.uniform(0.22, 0.4) * ex,
                "canopy_lobes": rng.randint(3, 7) if soft > 0.4 else 1,
                "branches": rng.randint(2, 6),
                "lean": rng.uniform(-1, 1) * art.lean * 2}
    if kind == "grass":
        return {"blades": rng.randint(5, 14),
                "blade_height": rng.uniform(0.08, 0.22),
                "sway_phase": rng.uniform(0, math.tau),
                "sway_amount": rng.uniform(0.2, 1.0)}
    if kind == "flower":
        return {"petals": rng.choice((5, 6, 8)),
                "head_radius": rng.uniform(0.03, 0.07) * ex,
                "stem_height": rng.uniform(0.1, 0.28),
                "centre_colour": rng.choice(
                    [(240, 200, 90), (250, 240, 220), (200, 120, 60)])}
    if kind == "rock":
        return {"facets": rng.randint(4, 9),
                "width": rng.uniform(0.12, 0.3),
                "height": rng.uniform(0.08, 0.22),
                "moss": round(rng.uniform(0, 0.7) * soft, 3)}
    if kind == "mushroom":
        return {"cap_radius": rng.uniform(0.05, 0.13) * ex,
                "stem_height": rng.uniform(0.06, 0.16),
                "spots": rng.randint(0, 7),
                "glow": round(rng.uniform(0, 1), 3)}
    if kind == "cloud":
        return {"puffs": rng.randint(3, 8),
                "width": rng.uniform(0.25, 0.6) * ex,
                "flatness": round(0.35 + 0.5 * soft, 3),
                "drift_speed": rng.uniform(0.002, 0.02)}
    if kind == "island":
        return {"width": rng.uniform(0.3, 0.7) * ex,
                "underside_depth": rng.uniform(0.25, 0.6),
                "top_trees": rng.randint(0, 4),
                "waterfall": rng.random() < 0.35,
                "bob_phase": rng.uniform(0, math.tau),
                "bob_amount": rng.uniform(0.002, 0.012)}
    if kind == "water":
        return {"width": rng.uniform(0.3, 0.8),
                "wave_amplitude": rng.uniform(0.004, 0.02),
                "wave_frequency": rng.uniform(2.0, 7.0),
                "wave_phase": rng.uniform(0, math.tau),
                "sparkle": round(rng.uniform(0.1, 1.0), 3),
                "flow_direction": rng.choice((-1, 1))}
    if kind == "building":
        floors = rng.randint(1, 6)
        return {"floors": floors,
                "windows_per_floor": rng.randint(2, 6),
                "lit_windows": round(rng.uniform(0, 0.8), 3),
                "width": rng.uniform(0.14, 0.3),
                "height": 0.09 * floors * rng.uniform(0.9, 1.2),
                "roof": rng.choice(("flat", "pitched", "dome", "spire")),
                "chimney": rng.random() < 0.4}
    raise ValueError(f"unknown prop kind {kind!r}")


# which palette entries each kind draws from (indices into palette,
# clamped if a short custom palette is supplied)
_PALETTE_PICK = {
    "tree": (0, 0, 1), "grass": (0,), "flower": (2, 4, 3),
    "rock": (5, 4), "mushroom": (2, 4), "cloud": (4,),
    "island": (0, 5), "water": (3,), "building": (1, 4, 5, 2),
}


def make_prop(kind, rng, art=None, x=None, y=None):
    """One prop of ``kind`` from a caller-owned ``random.Random``."""
    if kind not in KINDS:
        raise ValueError(f"unknown prop kind {kind!r}; have {KINDS}")
    art = art or ArtDirection()
    y_lo, y_hi, d_lo, d_hi = _BANDS[kind]
    y = rng.uniform(y_lo, y_hi) if y is None else y
    # depth follows height in frame: higher (smaller y) = farther,
    # with jitter so rows never line up like a chorus
    f = 0.0 if y_hi == y_lo else (y - y_lo) / (y_hi - y_lo)
    depth = d_hi + (d_lo - d_hi) * f + rng.uniform(-0.08, 0.08) * d_lo
    picks = _PALETTE_PICK[kind]
    base = art.palette[picks[rng.randrange(len(picks))]
                       % len(art.palette)]
    return Prop(
        kind=kind,
        x=rng.uniform(0.0, 1.0) if x is None else x,
        y=y,
        depth=max(0.5, depth),
        scale=rng.uniform(art.scale_min, art.scale_max),
        rotation=rng.uniform(-art.lean, art.lean),
        variant=rng.choice(_VARIANTS[kind]),
        colour=_jitter_colour(rng, base, art),
        seed=rng.randrange(1 << 30),
        params=_params_for(kind, rng, art),
    )


def generate_scene(seed=1, counts=None, art=None):
    """A whole scatter, sorted far-to-near (draw order).

    ``counts`` maps kind -> requested count (density-scaled);
    omitted kinds use a storybook-forest default.  Deterministic in
    ``(seed, counts, art)``.
    """
    art = art or ArtDirection()
    if counts is None:
        counts = {"tree": 26, "grass": 60, "flower": 22, "rock": 10,
                  "mushroom": 8, "cloud": 7, "island": 2,
                  "water": 2, "building": 5}
    unknown = set(counts) - set(KINDS)
    if unknown:
        raise ValueError(f"unknown prop kinds: {sorted(unknown)}")
    rng = random.Random(seed)
    placed = []            # (x, y, spacing) of spaced kinds
    props = []
    # fixed kind order: dict order in `counts` must not change the
    # scene for the same seed
    for kind in KINDS:
        wanted = int(round(counts.get(kind, 0) * art.density))
        spacing = _SPACING.get(kind, 0.0)
        for _ in range(wanted):
            prop = None
            for _attempt in range(24):
                candidate = make_prop(kind, rng, art)
                if spacing == 0 or all(
                        math.hypot(candidate.x - px, candidate.y - py)
                        >= spacing + ps
                        for px, py, ps in placed):
                    prop = candidate
                    break
            if prop is None:
                prop = candidate     # crowded: accept the last try
            if spacing:
                placed.append((prop.x, prop.y, spacing * 0.5))
            props.append(prop)
    props.sort(key=lambda p: (-p.depth, p.y, p.kind, p.seed))
    return props


def forest(seed=1, art=None, trees=30):
    """Convenience preset: a woodland clearing, no buildings."""
    return generate_scene(seed, art=art, counts={
        "tree": trees, "grass": 70, "flower": 26, "rock": 9,
        "mushroom": 10, "cloud": 5, "water": 1})


def sky_islands(seed=1, art=None, islands=5):
    """Convenience preset: floating islands over cloud sea."""
    return generate_scene(seed, art=art, counts={
        "island": islands, "cloud": 14, "tree": 8, "grass": 16,
        "flower": 10, "water": 2})


def village(seed=1, art=None, buildings=9):
    """Convenience preset: rooftops with trees between them."""
    return generate_scene(seed, art=art, counts={
        "building": buildings, "tree": 14, "grass": 30,
        "flower": 14, "rock": 5, "cloud": 6, "water": 1})

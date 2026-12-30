"""Story / episode script layer: data that drives the engine.

An episode script names presets, a scene kit, expression/pose
tracks and a timed dialogue viseme list.  It contains no rendering
or rig code; the engine (character/rig/animation/rendering/scene)
executes it.  The speaking proof below is the smallest possible
episode: one preset, one expression arc, one dialogue line timed
as visemes.  A real episode replaces the data, not the engine.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Episode:
    title: str
    preset: str = "detective"
    seconds: float = 6.5
    # (start_seconds, viseme) -- generated from narration timing in
    # a real episode; hand-timed here for the proof.
    dialogue: list = field(default_factory=list)
    # (start, end, expression) segments
    expressions: list = field(default_factory=list)
    signs: tuple = (("HOTEL", (255, 176, 92), 0.10),
                    ("BAR", (255, 92, 110), 0.82))


SPEAKING_PROOF = Episode(
    title="Phase 7 speaking proof (not a story episode)",
    preset="detective",
    seconds=6.5,
    dialogue=[(0.30, "MBP"), (0.65, "A"), (1.05, "E"), (1.40, "I"),
              (1.80, "O"), (2.20, "U"), (2.60, "FV"), (3.00, "A"),
              (3.45, "E"), (3.90, "O"), (4.35, "MBP"), (4.75, "A"),
              (5.15, "I"), (5.60, "closed"), (6.00, "rest")],
    expressions=[(0.0, 5.6, "neutral"), (5.6, 6.5, "determined")],
)


@dataclass
class SceneConfig:
    """Stage F/G episode scene data: which presets, which clips,
    where they stand, which scene kit/signs.  Engine executes it;
    a new episode is new data, not new code."""
    title: str
    seconds: float = 12.0
    seed: int = 5
    signs: tuple = (("HOTEL", (255, 176, 92), -3.4),
                    ("BAR", (255, 92, 110), 3.6))
    cast: tuple = (("detective", "walk", "dialogue"),
                   ("alt-girl", "walk", "wave"))


DEMO = SceneConfig(
    title="XSX Studio Stage G production demonstration (original, "
          "silent; not a story episode)")

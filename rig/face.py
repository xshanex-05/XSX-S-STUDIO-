"""Rig system layer: facial rig controls, character-agnostic.

The rig is the contract between animation/story code and any
character preset: expressions, visemes and compose() live with the
head mesh builder (character/head3d.py) because morphs are applied
there, and are re-exported here so scene/story code imports the
rig, never a character.  A future body rig (walk, hands) joins
this package the same way.
"""
from character.head3d import EXPRESSIONS, VISEMES, FaceState, compose

__all__ = ["EXPRESSIONS", "VISEMES", "FaceState", "compose"]

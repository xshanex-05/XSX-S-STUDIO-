"""Scene system layer: reusable scene kits, story-agnostic.

A scene kit renders environment only (backdrop, signs, weather);
which characters stand in it and what they say is story data.
The noir street backdrop is parameterised by sign text/colour/
position and seed, so another episode reuses it with different
signage instead of new code.
"""
from animation.head3d_motion import noir_backdrop

__all__ = ["noir_backdrop"]

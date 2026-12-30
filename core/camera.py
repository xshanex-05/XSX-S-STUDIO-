"""Camera: framing character space into a frame, with push-in.

Character space is ~6.6 units tall (hat -0.34 .. shoes 6.25).  A Camera
decides how much of that height fills the frame, where the character
sits horizontally, and how much headroom the hat gets -- the three
decisions every sheet cell and hero used to hard-code inline.  `zoom`
> 1 pushes in (upper-body hero), < 1 pulls back (full figure in the
street); `pan_x`/`tilt_y` shift the subject for composition (rule of
thirds instead of dead centre when the scene wants it).
"""
from __future__ import annotations

from dataclasses import dataclass

from core.renderer import Transform


@dataclass
class Camera:
    zoom: float = 1.0        # 1 = full character height in frame
    cx_frac: float = 0.5     # subject centre, fraction of width
    headroom_frac: float = 0.055
    character_height: float = 6.85   # units the zoom=1 frame contains
    ss: int = 2

    def transform(self, width, height):
        scale = height / self.character_height * self.zoom
        return Transform(cx=width * self.cx_frac,
                         top=height * self.headroom_frac,
                         scale=scale, ss=self.ss)

    @classmethod
    def upper_body(cls, ss=2):
        """Hat-to-hem hero framing (face reads at this scale)."""
        return cls(zoom=6.85 / 5.95, headroom_frac=0.045, ss=ss)

    @classmethod
    def full_figure(cls, ss=2):
        """Whole detective with street above and below."""
        return cls(zoom=0.92, headroom_frac=0.075, ss=ss)

    @classmethod
    def portrait(cls, ss=2):
        """Face-sheet cell framing."""
        return cls(zoom=6.85 / 3.05, headroom_frac=0.145,
                   character_height=6.85, ss=ss)

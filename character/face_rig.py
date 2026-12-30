"""Facial rig: morph-target landmarks + expression controls.

The head is not one flat drawing.  Every landmark exists in three authored
poses -- front (yaw 0), three-quarter (yaw 0.55) and profile (yaw 1.0,
facing screen right) -- and the rig interpolates between them, so turning
the head moves the nose, compresses the far eye, slides the ear back and
pushes the profile chain (forehead, brow, nose, lips, chin) out into the
silhouette exactly where anatomy says it should.

Character space: x -1..1 across the head, y 0 at the crown, 1.84 at the
chin.  Proportions follow the classic thirds: brow ~0.66, nose base
~1.27, chin 1.80, eyes just above the halfway line.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from core.color_pipeline import clamp, lerp

# --------------------------------------------------------------------------
# Landmark poses.  eye_a is the near eye (screen left in 3/4, the visible
# eye in profile); eye_b is the far eye, which compresses and finally
# hides behind the nose bridge as yaw approaches profile.
# --------------------------------------------------------------------------
# R1 geometry: cheekbones are the widest structure, temples inset inside
# them, a hollow under the cheek, then a defined (not square) jaw angle
# tapering to a firmer chin.  The face stays long and tapered.
_FRONT = {
    "crown": (0.0, -0.02), "forehead_c": (0.0, 0.34),
    "temple_a": (-0.535, 0.42), "temple_b": (0.535, 0.42),
    "cheek_a": (-0.685, 0.99), "cheek_b": (0.685, 0.99),
    "jaw_a": (-0.565, 1.40), "jaw_b": (0.565, 1.40),
    "chin": (0.0, 1.82), "chin_a": (-0.30, 1.71), "chin_b": (0.30, 1.71),
    "eye_a": (-0.31, 0.84), "eye_b": (0.31, 0.84),
    "brow_a_out": (-0.51, 0.67), "brow_a_in": (-0.12, 0.64),
    "brow_b_in": (0.12, 0.64), "brow_b_out": (0.51, 0.67),
    "nose_top": (0.0, 0.72), "nose_tip": (0.0, 1.16), "nose_base": (0.0, 1.28),
    "wing_a": (-0.165, 1.235), "wing_b": (0.165, 1.235),
    "mouth_a": (-0.25, 1.48), "mouth_b": (0.25, 1.48), "mouth_c": (0.0, 1.48),
    "ear_a": (-0.67, 0.94), "ear_b": (0.67, 0.94),
    "neck_a": (-0.26, 1.62), "neck_b": (0.26, 1.62),
}
_THREE_Q = {
    "crown": (-0.09, -0.02), "forehead_c": (-0.03, 0.34),
    "temple_a": (-0.535, 0.42), "temple_b": (0.41, 0.44),
    "cheek_a": (-0.665, 0.99), "cheek_b": (0.525, 1.00),
    "jaw_a": (-0.545, 1.40), "jaw_b": (0.415, 1.43),
    "chin": (0.04, 1.82), "chin_a": (-0.28, 1.70), "chin_b": (0.28, 1.72),
    "eye_a": (-0.30, 0.84), "eye_b": (0.20, 0.835),
    "brow_a_out": (-0.51, 0.67), "brow_a_in": (-0.12, 0.64),
    "brow_b_in": (0.075, 0.645), "brow_b_out": (0.375, 0.675),
    # nose tip projects to/past the far cheek line: that break is what
    # makes a three-quarter head read as turned instead of flat
    "nose_top": (0.03, 0.72), "nose_tip": (0.475, 1.16), "nose_base": (0.32, 1.285),
    "wing_a": (0.15, 1.24), "wing_b": (0.45, 1.23),
    "mouth_a": (-0.20, 1.48), "mouth_b": (0.31, 1.47), "mouth_c": (0.055, 1.48),
    "ear_a": (-0.515, 0.95), "ear_b": (0.50, 0.95),
    "neck_a": (-0.26, 1.62), "neck_b": (0.24, 1.62),
}
_PROFILE = {
    # v6.3 profile chain: forehead SLOPES back under the brim (crown ->
    # brow is a receding curve, not a vertical wall), brow ridge is the
    # forward point, socket dips in, nose dorsum falls to a rounded tip
    # pulled back from the old pointy 0.665 spike
    "crown": (-0.18, 0.0), "forehead_c": (0.04, 0.34),
    "temple_a": (-0.56, 0.44), "temple_b": (0.285, 0.44),
    "cheek_a": (-0.53, 1.00), "cheek_b": (0.33, 1.02),
    "jaw_a": (-0.34, 1.45), "jaw_b": (0.22, 1.53),
    "chin": (0.355, 1.81), "chin_a": (0.02, 1.73), "chin_b": (0.40, 1.72),
    "eye_a": (0.20, 0.845), "eye_b": (0.30, 0.845),
    "brow_a_out": (-0.02, 0.68), "brow_a_in": (0.335, 0.645),
    "brow_b_in": (0.335, 0.645), "brow_b_out": (0.365, 0.67),
    "nose_top": (0.335, 0.73), "nose_tip": (0.605, 1.14), "nose_base": (0.43, 1.30),
    "wing_a": (0.345, 1.26), "wing_b": (0.485, 1.245),
    "mouth_a": (0.29, 1.48), "mouth_b": (0.475, 1.47), "mouth_c": (0.41, 1.48),
    "ear_a": (-0.29, 0.96), "ear_b": (0.36, 0.96),
    "neck_a": (-0.26, 1.60), "neck_b": (0.24, 1.66),
}

# Silhouette outline, same 23 semantic points in every pose (R1).
# Front/three-quarter right side: forehead curve -> temple inset -> brow
# side -> socket side -> cheekbone (widest) -> cheek hollow -> jaw angle
# -> jaw lower -> chin side -> chin.  In profile those same points become
# forehead bulge -> brow ridge -> socket dip -> nose tip -> nose base ->
# upper lip -> mouth recess -> lower lip -> chin crease -> chin, so the
# profile chain is a curve with anatomical ins and outs, not a slab.
_OUTLINE_FRONT = [
    (-0.50, 0.20), (-0.30, -0.02), (0.0, -0.05), (0.30, -0.02),
    (0.46, 0.16), (0.535, 0.40), (0.565, 0.63), (0.60, 0.82),
    (0.685, 1.00), (0.63, 1.18), (0.565, 1.38), (0.50, 1.54),
    (0.375, 1.68), (0.18, 1.775), (0.0, 1.82), (-0.18, 1.775),
    (-0.375, 1.68), (-0.50, 1.54), (-0.565, 1.38), (-0.63, 1.18),
    (-0.685, 1.00), (-0.60, 0.80), (-0.535, 0.44),
]
_OUTLINE_THREE_Q = [
    (-0.49, 0.20), (-0.33, -0.02), (-0.09, -0.05), (0.18, -0.02),
    (0.36, 0.16), (0.41, 0.40), (0.435, 0.63), (0.465, 0.82),
    (0.53, 1.00), (0.495, 1.18), (0.43, 1.39), (0.385, 1.54),
    (0.30, 1.68), (0.16, 1.775), (0.04, 1.82), (-0.14, 1.775),
    (-0.335, 1.68), (-0.465, 1.54), (-0.545, 1.38), (-0.61, 1.18),
    (-0.665, 1.00), (-0.575, 0.80), (-0.525, 0.44),
]
_OUTLINE_PROFILE = [
    (-0.56, 0.24), (-0.38, 0.02), (-0.16, -0.04), (0.02, 0.02),
    (0.19, 0.14), (0.285, 0.36), (0.365, 0.62), (0.325, 0.82),
    (0.605, 1.14), (0.43, 1.30), (0.475, 1.415), (0.445, 1.495),
    (0.465, 1.585), (0.40, 1.685), (0.355, 1.81), (0.08, 1.74),
    (-0.18, 1.62), (-0.34, 1.45), (-0.47, 1.24), (-0.545, 1.00),
    (-0.58, 0.76), (-0.585, 0.46), (-0.575, 0.28),
]

_POSES = [(0.0, _FRONT, _OUTLINE_FRONT),
          (0.55, _THREE_Q, _OUTLINE_THREE_Q),
          (1.0, _PROFILE, _OUTLINE_PROFILE)]


def _blend(yaw):
    yaw = clamp(yaw, 0.0, 1.0)
    for (y0, p0, o0), (y1, p1, o1) in zip(_POSES, _POSES[1:]):
        if yaw <= y1:
            t = (yaw - y0) / (y1 - y0)
            t = t * t * (3 - 2 * t)          # smoothstep: no velocity kink
            marks = {k: (lerp(p0[k][0], p1[k][0], t),
                         lerp(p0[k][1], p1[k][1], t)) for k in p0}
            outline = [(lerp(a[0], b[0], t), lerp(a[1], b[1], t))
                       for a, b in zip(o0, o1)]
            return marks, outline
    return dict(_PROFILE), list(_OUTLINE_PROFILE)


@dataclass
class Expression:
    """FACS-style controls, each -1..1 unless noted."""
    brow_raise: float = 0.0     # both brows up (surprise) / down
    brow_anger: float = 0.0     # inner brows down + together
    brow_sad: float = 0.0       # inner brows up (grief)
    lid_open: float = 1.0       # 0 closed .. 1 wide (can exceed 1 slightly)
    lid_lower_raise: float = 0.0  # cheek push: smile / squint
    gaze_x: float = 0.25        # -1 left .. 1 right (toward facing dir)
    gaze_y: float = 0.0         # -1 up .. 1 down
    smile: float = 0.0          # mouth corners up/out; negative = frown
    mouth_open: float = 0.0     # 0 closed .. 1 shout
    jaw_drop: float = 0.0
    nose_wrinkle: float = 0.0   # snarl / disgust
    cheek_raise: float = 0.0


PRESETS = {
    "determined": Expression(brow_anger=0.45, lid_open=0.82, gaze_x=0.55,
                             smile=-0.08, cheek_raise=0.15),
    "angry": Expression(brow_anger=1.0, lid_open=0.72, gaze_x=0.7,
                        smile=-0.35, nose_wrinkle=0.7, mouth_open=0.12),
    "grief": Expression(brow_sad=1.0, brow_raise=0.25, lid_open=0.62,
                        gaze_x=0.1, gaze_y=0.55, smile=-0.55),
    "surprised": Expression(brow_raise=1.0, lid_open=1.18, gaze_x=0.35,
                            mouth_open=0.42, jaw_drop=0.35),
    "smile": Expression(brow_raise=0.18, lid_open=0.88, lid_lower_raise=0.7,
                        gaze_x=0.4, smile=0.85, cheek_raise=0.8),
    "shout": Expression(brow_anger=0.8, lid_open=0.95, gaze_x=0.65,
                        mouth_open=1.0, jaw_drop=0.9, nose_wrinkle=0.4),
    "tired": Expression(brow_raise=-0.15, lid_open=0.16, gaze_x=0.15,
                        gaze_y=0.4, smile=-0.15),
    "neutral": Expression(gaze_x=0.3),
}


@dataclass
class FaceRig:
    yaw: float = 0.55
    expression: Expression = field(default_factory=lambda: PRESETS["determined"])
    marks: dict = field(init=False)
    outline: list = field(init=False)

    def __post_init__(self):
        self.marks, self.outline = _blend(self.yaw)
        self._apply_expression()

    # -- derived visibility / compression factors ---------------------------
    @property
    def far_eye_visibility(self):
        """Far eye fades as the nose bridge occludes it near profile."""
        return clamp(1.0 - max(0.0, self.yaw - 0.72) / 0.24)

    @property
    def eye_a_halfwidth(self):
        return lerp(0.160, 0.128, self.yaw)

    @property
    def eye_b_halfwidth(self):
        # R2: far eye compresses harder -- at three-quarter it is ~60% of
        # near-eye width, and its iris compresses with it (see head._eye)
        return lerp(lerp(0.160, 0.092, self.yaw / 0.55 if self.yaw < 0.55 else 1.0),
                    0.018, max(0.0, (self.yaw - 0.55) / 0.45))

    @property
    def ear_scale(self):
        """Near ear: sliver from front, full ear in profile.

        v6.1: scaled up (0.42-0.78 -> 0.58-1.02); at full-body size the
        old ear was a dot on an egg-smooth skull and the head read bald.
        """
        return lerp(0.58, 1.02, min(1.0, self.yaw * 1.35))

    def _apply_expression(self):
        e, m = self.expression, self.marks
        # brows: raise, anger (inner down/in), sadness (inner up)
        for side in ("a", "b"):
            inner, outer = f"brow_{side}_in", f"brow_{side}_out"
            dy_raise = -0.055 * e.brow_raise
            m[inner] = (m[inner][0] + (0.028 if side == "a" else -0.028) * e.brow_anger
                        * (1 - self.yaw * 0.5),
                        m[inner][1] + dy_raise + 0.062 * e.brow_anger
                        - 0.058 * e.brow_sad)
            m[outer] = (m[outer][0],
                        m[outer][1] + dy_raise - 0.018 * e.brow_anger
                        + 0.030 * e.brow_sad)
        # mouth corners: smile up+out, frown down; jaw drop lowers chin area
        for side, sign in (("a", -1), ("b", 1)):
            k = f"mouth_{side}"
            m[k] = (m[k][0] + sign * 0.035 * e.smile * (1 - self.yaw * 0.55),
                    m[k][1] - 0.052 * e.smile + 0.02 * e.jaw_drop)
        m["mouth_c"] = (m["mouth_c"][0], m["mouth_c"][1] + 0.03 * e.jaw_drop)
        m["chin"] = (m["chin"][0], m["chin"][1] + 0.075 * e.jaw_drop)
        m["chin_a"] = (m["chin_a"][0], m["chin_a"][1] + 0.05 * e.jaw_drop)
        m["chin_b"] = (m["chin_b"][0], m["chin_b"][1] + 0.05 * e.jaw_drop)
        # nose wrinkle lifts wings / base slightly
        for k in ("wing_a", "wing_b", "nose_base"):
            m[k] = (m[k][0], m[k][1] - 0.022 * e.nose_wrinkle)

    def m(self, name):
        return self.marks[name]

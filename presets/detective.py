"""Character presets: DATA ONLY, no engine code.

A preset is one character expressed through the reusable engine
parameters (character/head3d.py).  The detective from the first
XSX Studio story is preset #1 -- he is a test case for the engine,
not baked into it.  A new story adds a file like this (or a dict
in an episode script) and reuses mesh, rig, renderer and wardrobe
unchanged.  `ALT_GIRL` below exists only to prove that: same code,
different proportions/colours/wardrobe, no hat.
"""
from character.head3d import CharacterParams, WardrobeParams

DETECTIVE = CharacterParams(
    name="detective",
    head_width=0.98,           # v7.1: less narrow, identity kept
    head_length=1.00,          # v7.1: was 1.06, excessively long
    cranium=1.0,
    forehead_slope=0.35,
    brow_ridge=1.15,
    cheek_width=1.08,
    jaw_width=1.06,            # v6: less blocky jaw mass
    chin_width=0.92,           # v7: chin narrower/shorter
    chin_projection=0.98,      # v7: less pointy chin
    eye_spacing=0.305,         # v6: eyes read as a pair, not dots
    eye_size=0.128,            # v6: +14% eyeball (doll-eye fix)
    nose_length=0.68,          # v8: thirds (tip -0.291->-0.267)
    nose_width=1.10,           # v7: broader base, real ratio
    nose_projection=0.84,      # v7: less beak in profile
    mouth_width=0.30,          # v6: mouth ~ nose-width x1.6
    mouth_y=-0.495,            # v8: lower third shortened
    lip_fullness=1.12,
    ear_size=0.95,
    neck_width=1.02,
    hairline=0.66,             # v8: upper third was the short one
    hair_volume=0.94,          # v7: thinner shell, less cap
    brow_thickness=0.9,
    skin=(196, 152, 118),      # v6: desaturated (was orange)
    lip_color=(148, 88, 74),
    hair_color=(34, 25, 21),
    iris_color=(76, 47, 29),   # v7: darker, less amber-doll
    stubble=0.45,
)

DETECTIVE_WARDROBE = WardrobeParams(
    hat=True,
    hat_color=(43, 55, 76),
    hat_band=(140, 28, 42),
    hat_tilt_pitch=-5.0,
    hat_tilt_roll=4.0,
    hat_height=-0.085,
    scarf=True,
    scarf_color=(172, 36, 46),
    coat=True,
    coat_color=(38, 56, 80),
    shirt_color=(134, 128, 116),
)

# Proof-of-reuse alternate: rounder/shorter face, wider eyes, smaller
# nose/jaw, fuller lips, no hat/scarf, different palette.  Rendered
# in one sheet cell; not a story commitment.
ALT_GIRL = CharacterParams(
    name="alt-girl",
    head_width=0.94,
    head_length=0.94,
    cranium=1.05,
    forehead_slope=0.1,
    brow_ridge=0.55,
    cheek_width=1.02,
    jaw_width=0.82,
    chin_width=0.78,
    chin_projection=0.85,
    eye_spacing=0.33,
    eye_size=0.135,
    nose_length=0.82,
    nose_width=0.82,
    nose_projection=0.78,
    mouth_width=0.24,
    lip_fullness=1.25,
    ear_size=0.85,
    neck_width=0.85,
    neck_length=1.1,
    hairline=0.60,
    hair_volume=1.35,
    brow_thickness=0.7,
    skin=(222, 172, 132),
    lip_color=(178, 82, 82),
    hair_color=(52, 32, 26),
    iris_color=(70, 44, 30),
    stubble=0.0,
)

ALT_GIRL_WARDROBE = WardrobeParams(
    hat=False, scarf=False, coat=False,
    coat_color=(72, 44, 66), shirt_color=(150, 92, 120),
)

PRESETS = {
    "detective": (DETECTIVE, DETECTIVE_WARDROBE),
    "alt-girl": (ALT_GIRL, ALT_GIRL_WARDROBE),
}

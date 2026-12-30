"""Production cast: new characters as DATA through the same
CharacterParams/WardrobeParams engine as the detective preset.
No coat/scarf on these four: shirt + trousers + apron/cap read
as different people and skip the coat-skirt cloth sim.
coat_color doubles as the trouser base in build_body.
"""
from __future__ import annotations

from dataclasses import dataclass

from character.head3d import CharacterParams, WardrobeParams


@dataclass
class CharacterSpec:
    name: str
    params: CharacterParams
    wardrobe: WardrobeParams
    scale: float = 1.0
    role: str = ""


MINA = CharacterSpec(
    name="mina", scale=0.97, role="young visitor, Story B",
    params=CharacterParams(
        name="mina", head_width=0.94, head_length=0.96,
        cranium=1.04, forehead_slope=0.12, brow_ridge=0.55,
        cheek_width=1.03, jaw_width=0.84, chin_width=0.80,
        chin_projection=0.86, eye_spacing=0.33, eye_size=0.134,
        nose_length=0.80, nose_width=0.84, nose_projection=0.80,
        mouth_width=0.245, lip_fullness=1.22, ear_size=0.86,
        neck_width=0.86, neck_length=1.08, hairline=0.55,
        hair_volume=1.45, brow_thickness=0.72,
        skin=(216, 164, 124), lip_color=(172, 82, 80),
        hair_color=(46, 30, 24), iris_color=(64, 40, 26),
        stubble=0.0),
    wardrobe=WardrobeParams(
        hat=False, scarf=False, coat=False,
        coat_color=(44, 52, 84),      # indigo trousers
        shirt_color=(34, 108, 106)))  # teal top

OLD_TAM = CharacterSpec(
    name="old-tam", scale=0.93, role="clockmaker, Story B",
    params=CharacterParams(
        name="old-tam", head_width=1.02, head_length=0.98,
        cranium=0.98, forehead_slope=0.42, brow_ridge=1.25,
        cheek_width=1.04, jaw_width=1.02, chin_width=0.95,
        chin_projection=0.92, eye_spacing=0.315, eye_size=0.118,
        nose_length=0.86, nose_width=1.16, nose_projection=0.92,
        mouth_width=0.285, lip_fullness=0.85, ear_size=1.08,
        neck_width=1.0, neck_length=0.92, hairline=0.80,
        hair_volume=0.82, brow_thickness=1.25,
        skin=(198, 148, 112), lip_color=(140, 84, 70),
        hair_color=(172, 168, 160), brow_color=(150, 146, 140),
        iris_color=(70, 52, 36), stubble=0.65),
    wardrobe=WardrobeParams(
        hat=False, scarf=False, coat=False,
        coat_color=(72, 62, 54),       # brown-grey trousers
        shirt_color=(104, 72, 44)))    # leather apron brown

NILA = CharacterSpec(
    name="nila", scale=0.90, role="kite flyer, Story C",
    params=CharacterParams(
        name="nila", head_width=0.95, head_length=0.95,
        cranium=1.05, forehead_slope=0.10, brow_ridge=0.50,
        cheek_width=1.05, jaw_width=0.82, chin_width=0.78,
        chin_projection=0.84, eye_spacing=0.335, eye_size=0.138,
        nose_length=0.76, nose_width=0.86, nose_projection=0.76,
        mouth_width=0.25, lip_fullness=1.18, ear_size=0.84,
        neck_width=0.84, neck_length=1.06, hairline=0.53,
        hair_volume=1.58, brow_thickness=0.70,
        skin=(206, 150, 108), lip_color=(176, 84, 80),
        hair_color=(26, 20, 18), iris_color=(52, 34, 22),
        stubble=0.0),
    wardrobe=WardrobeParams(
        hat=False, scarf=False, coat=False,
        coat_color=(84, 52, 88),       # plum trousers
        shirt_color=(226, 110, 84)))   # coral top

ARUN = CharacterSpec(
    name="arun", scale=0.86, role="kite helper, Story C",
    params=CharacterParams(
        name="arun", head_width=0.99, head_length=0.94,
        cranium=1.06, forehead_slope=0.16, brow_ridge=0.62,
        cheek_width=1.06, jaw_width=0.88, chin_width=0.84,
        chin_projection=0.86, eye_spacing=0.33, eye_size=0.136,
        nose_length=0.74, nose_width=0.94, nose_projection=0.78,
        mouth_width=0.26, lip_fullness=1.05, ear_size=0.92,
        neck_width=0.88, neck_length=0.98, hairline=0.68,
        hair_volume=0.86, brow_thickness=0.85,
        skin=(188, 132, 94), lip_color=(152, 84, 72),
        hair_color=(30, 22, 18), iris_color=(48, 32, 20),
        stubble=0.0),
    wardrobe=WardrobeParams(
        hat=True, hat_color=(196, 52, 44), hat_band=(240, 220, 190),
        hat_tilt_pitch=-2.0, hat_tilt_roll=-3.0, hat_height=0.02,
        scarf=False, coat=False,
        coat_color=(112, 98, 70),      # khaki trousers
        shirt_color=(66, 128, 196)))   # sky blue top

CAST = {c.name: c for c in (MINA, OLD_TAM, NILA, ARUN)}

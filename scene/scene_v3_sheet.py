"""Scene v3 proof sheet: demo framing / wide / ground+shadow /
fog+steam panels, rendered through the same fog+grade+finish
chain as the props demo.  Run: python3 -m scene.scene_v3_sheet
Writes output/final/scene-v3-sheet.png (1800x1200)."""
from __future__ import annotations

import os

from PIL import Image, ImageDraw, ImageFont

from rendering.grade import character_shadow_meshes, final_grade
from rendering.mesh_renderer import painterly_finish, render_meshes
from scene.props import prop_meshes
from scene.street3d import apply_fog, street_meshes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "output", "final", "scene-v3-sheet.png")
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _panel(t, scroll, size, focal_k, center, shadow=(0.0, 0.0)):
    """Render at 1.5x and downscale (renderer has no AA)."""
    big = (int(size[0] * 1.5), int(size[1] * 1.5))
    meshes = street_meshes(time=t, scroll=scroll) \
        + prop_meshes(time=t, scroll=scroll) \
        + character_shadow_meshes(*shadow)
    img, depth = render_meshes(
        meshes, big, focal=big[1] * focal_k, center=center,
        cam_dist=12.5,
        background=Image.new("RGB", big, (13, 18, 30)),
        return_depth=True)
    img = painterly_finish(final_grade(apply_fog(img, depth)),
                           grain=3.0, vignette=0.30)
    return img.resize(size, Image.LANCZOS)


def _label(img, text):
    d = ImageDraw.Draw(img, "RGBA")
    font = ImageFont.truetype(FONT, 21)
    d.rectangle([0, img.height - 38, img.width, img.height],
                fill=(4, 6, 12, 205))
    d.text((14, img.height - 31), text, font=font,
           fill=(225, 233, 245))
    return img


def main():
    sheet = Image.new("RGB", (1800, 1200), (8, 11, 18))
    panels = [
        # (image, xy) -- left: demo vertical framing, train beat
        (_label(_panel(4.3, 5.0, (600, 1200), 1.20,
                       (-0.38, 3.08)),
                "V3 DEMO FRAMING  train + shadow"),
         (0, 0)),
        # right top: wide establishing, building depth both sides
        (_label(_panel(4.3, 5.0, (1200, 600), 1.35, (0, 3.6)),
                "WIDE  side walls / cornices / shopfronts"),
         (600, 0)),
        # right bottom left: ground, shadow follows x=+0.8
        (_label(_panel(3.5, 4.0, (600, 600), 1.55, (0.2, 2.35),
                       shadow=(0.8, 0.2)),
                "GROUND  streaks / puddles / shadow x=+0.8"),
         (600, 600)),
        # right bottom right: fog + steam, shadow x=-0.9
        (_label(_panel(8.8, 6.5, (600, 600), 1.35, (-0.2, 2.7),
                       shadow=(-0.9, -0.3)),
                "FOG + STEAM  cones / shadow x=-0.9"),
         (1200, 600)),
    ]
    for img, xy in panels:
        sheet.paste(img, xy)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    sheet.save(OUT)
    print("wrote", OUT, sheet.size)


if __name__ == "__main__":
    main()

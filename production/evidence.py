"""XSX Studio evidence builders: reusable contact sheets,
phone-size sheets, frame strips, character sheets and
environment sheets for any story.

Nothing here knows about a specific story: frame paths, cast
specs and set-mesh callables are all passed in by the caller.
Every builder returns a PIL Image; the save_* helpers write
one to disk (creating parent folders) and return the path.
"""
from __future__ import annotations

import math
import os

from PIL import Image, ImageDraw, ImageFont

from character.body3d import BodyPose, assemble_character
from character.head3d import compose
from production.kit import gradient_bg, grid_plane, place
from rendering.mesh_renderer import LightRig, render_meshes

_BG = (18, 18, 22)
_LABEL_BG = (10, 10, 14)
_LABEL_FG = (235, 232, 225)


def _font(size=18):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # older Pillow: fixed-size default font
        return ImageFont.load_default()


def _fit_text(draw, text, font, max_w):
    text = str(text)
    if draw.textlength(text, font=font) <= max_w:
        return text
    while text and draw.textlength(text + "...", font=font) > max_w:
        text = text[:-1]
    return text + "..." if text else ""


def _label_bar(width, text, height=30, font_size=18):
    bar = Image.new("RGB", (max(int(width), 1), height), _LABEL_BG)
    draw = ImageDraw.Draw(bar)
    font = _font(font_size)
    draw.text((8, max(0, (height - font_size) // 2)),
              _fit_text(draw, text, font, width - 16),
              fill=_LABEL_FG, font=font)
    return bar


def _load_image(frame):
    """Accept a path or an already-open PIL Image."""
    if isinstance(frame, Image.Image):
        return frame.convert("RGB")
    with Image.open(frame) as img:
        return img.convert("RGB")


def _default_label(frame, index):
    if isinstance(frame, (str, os.PathLike)):
        return os.path.splitext(os.path.basename(str(frame)))[0]
    return f"frame {index + 1}"


def _resolve_labels(frames, labels):
    if labels is None:
        return None
    labels = list(labels)
    return [labels[i] if i < len(labels)
            else _default_label(frame, i)
            for i, frame in enumerate(frames)]


def _thumb(frame, thumb_w):
    img = _load_image(frame)
    thumb_w = max(int(thumb_w), 1)
    thumb_h = max(1, round(img.height * thumb_w / img.width))
    return img.resize((thumb_w, thumb_h), Image.LANCZOS)


def _grid(cells, cols, pad=8, bg=_BG):
    """cells: PIL Images of equal width; rows size to the
    tallest cell in the row."""
    if not cells:
        raise ValueError("no cells to lay out")
    cols = max(1, min(int(cols), len(cells)))
    rows = math.ceil(len(cells) / cols)
    cell_w = max(c.width for c in cells)
    row_h = [max(c.height for c in cells[r * cols:(r + 1) * cols])
             for r in range(rows)]
    sheet = Image.new(
        "RGB",
        (cols * cell_w + (cols + 1) * pad,
         sum(row_h) + (rows + 1) * pad),
        bg)
    y = pad
    for r in range(rows):
        for c in range(cols):
            i = r * cols + c
            if i >= len(cells):
                break
            sheet.paste(cells[i], (pad + c * (cell_w + pad), y))
        y += row_h[r] + pad
    return sheet


def _labelled(img, label, label_h=30):
    if label is None:
        return img
    cell = Image.new("RGB", (img.width, img.height + label_h), _BG)
    cell.paste(img, (0, 0))
    cell.paste(_label_bar(img.width, label, label_h),
               (0, img.height))
    return cell


# ------------------------------------------------------------ frame sheets


def contact_sheet(frame_paths, cols, thumb_w=390, labels=None,
                  pad=8, label_h=30):
    """Grid of thumbnails, each thumb_w px wide.  labels=None
    draws no label bars; pass a list (short lists are padded
    with file stems) to label every cell."""
    frames = list(frame_paths)
    if not frames:
        raise ValueError("contact_sheet needs at least one frame")
    labs = _resolve_labels(frames, labels)
    cells = [_labelled(_thumb(frame, thumb_w),
                        labs[i] if labs else None, label_h)
             for i, frame in enumerate(frames)]
    return _grid(cells, cols, pad=pad)


def phone_sheet(frame_paths, labels=None, cols=2, thumb_w=390,
                pad=8, label_h=30):
    """Phone-size check sheet: every frame at thumb_w (390px
    by default, a real phone width) so readability problems
    show at the size viewers actually see.  Labels default to
    file stems."""
    frames = list(frame_paths)
    if not frames:
        raise ValueError("phone_sheet needs at least one frame")
    labs = _resolve_labels(
        frames,
        labels if labels is not None
        else [_default_label(f, i) for i, f in enumerate(frames)])
    cells = [_labelled(_thumb(frame, thumb_w), labs[i], label_h)
             for i, frame in enumerate(frames)]
    return _grid(cells, cols, pad=pad)


def frame_strip(frame_paths, label=None, thumb_h=320, pad=8,
                label_h=34):
    """One horizontal strip of frames at a uniform height,
    with an optional title bar across the top.  Reads as a
    shot sequence / motion check."""
    frames = list(frame_paths)
    if not frames:
        raise ValueError("frame_strip needs at least one frame")
    thumbs = []
    for frame in frames:
        img = _load_image(frame)
        w = max(1, round(img.width * thumb_h / img.height))
        thumbs.append(img.resize((w, thumb_h), Image.LANCZOS))
    width = sum(t.width for t in thumbs) + (len(thumbs) + 1) * pad
    title_h = label_h if label else 0
    strip = Image.new("RGB",
                      (width, thumb_h + 2 * pad + title_h), _BG)
    if label:
        strip.paste(_label_bar(width, label, label_h, font_size=20),
                    (0, 0))
    x = pad
    for thumb in thumbs:
        strip.paste(thumb, (x, pad + title_h))
        x += thumb.width + pad
    return strip


# ------------------------------------------------------------ 3D sheets


def neutral_warm_rig():
    """Studio rig for evidence renders: warm key, soft cool
    rim, neutral fill/ambient -- faces read honestly instead
    of under one story's night grade."""
    return LightRig(key_col=(1.06, 0.96, 0.84), key_gain=0.85,
                    rim_col=(0.70, 0.76, 0.88), rim_gain=0.45,
                    fill_col=(0.78, 0.72, 0.64), fill_gain=0.30,
                    amb=(0.30, 0.285, 0.26), exposure=1.15)


def _studio_bg(size):
    return gradient_bg(size, top=(92, 84, 78), mid=(62, 56, 53),
                       bottom=(36, 32, 31),
                       sun=(0.5, 0.30, 0.55, (26, 20, 12)))


def _studio_floor():
    def colour(x, z):
        checker = (int(math.floor(x * 2)) + int(math.floor(z * 2))) % 2
        base = 74 if checker else 66
        return (base + 8, base + 2, base - 4)
    return grid_plane(-5.0, 5.0, -7.0, 2.5, 0.0, colour,
                      name="studio-floor", nx=20, nz=19, spec=0.04)


def _as_spec_list(specs):
    if hasattr(specs, "params") and hasattr(specs, "wardrobe"):
        return [specs]
    if isinstance(specs, dict):
        return list(specs.values())
    return list(specs)


def character_sheet(specs, size=(540, 960), yaw=18.0,
                    expression="smile", expr_w=0.5,
                    hand_detail=0.4, rig=None, pad=8, label_h=34):
    """One column per CharacterSpec: front 3/4 full body on
    top, face closeup below, each labelled name + role.
    size is the per-cell render size.  Each character is
    assembled once and rendered twice from the same meshes."""
    specs = _as_spec_list(specs)
    if not specs:
        raise ValueError("character_sheet needs at least one spec")
    rig = rig if rig is not None else neutral_warm_rig()
    w, h = size
    pose = BodyPose(hand_detail=hand_detail)
    face = compose(expression, expr_w=expr_w)
    floor = _studio_floor()
    cells = []
    for spec in specs:
        meshes = assemble_character(spec.params, spec.wardrobe,
                                    face, pose)
        meshes = place(meshes, yaw=yaw, scale=spec.scale)
        scene = [floor] + meshes
        full = render_meshes(
            scene, size, focal=h * 1.65,
            center=(0.0, 3.0 * spec.scale), cam_dist=12.0,
            background=_studio_bg(size), light_rig=rig)
        close = render_meshes(
            scene, size, focal=h * 6.0,
            center=(0.0, 5.32 * spec.scale), cam_dist=12.0,
            background=_studio_bg(size), light_rig=rig)
        role = f" - {spec.role}" if getattr(spec, "role", "") else ""
        cells.append(_labelled(full, f"{spec.name}{role}", label_h))
        cells.append(_labelled(close, f"{spec.name} - face",
                               label_h))
    # column-major cells -> transpose into row-major grid order
    ordered = cells[0::2] + cells[1::2]
    return _grid(ordered, cols=len(specs), pad=pad)


def environment_sheet(mesh_fn_list, size=(540, 960), labels=None,
                      cols=None, rig=None, center=(0.0, 2.6),
                      focal_k=1.35, cam_dist=12.5, pad=8,
                      label_h=34):
    """Render caller-supplied sets, one cell each.  Items may
    be callables returning a mesh list, (label, callable)
    pairs, or plain mesh lists.  No story imports: the caller
    owns the set builders."""
    items = list(mesh_fn_list)
    if not items:
        raise ValueError("environment_sheet needs at least one set")
    rig = rig if rig is not None else neutral_warm_rig()
    w, h = size
    labs = _resolve_labels(items, labels) if labels is not None \
        else None
    cells = []
    for i, item in enumerate(items):
        label = labs[i] if labs else None
        fn = item
        if isinstance(item, (tuple, list)) and len(item) == 2 \
                and callable(item[1]):
            if label is None:
                label = str(item[0])
            fn = item[1]
        meshes = fn() if callable(fn) else fn
        img = render_meshes(
            list(meshes), size, focal=h * focal_k, center=center,
            cam_dist=cam_dist, background=_studio_bg(size),
            light_rig=rig)
        cells.append(_labelled(img, label, label_h))
    return _grid(cells, cols=cols or min(3, len(cells)), pad=pad)


# ------------------------------------------------------------ save helpers


def save_image(img, path):
    """Save a PIL Image, creating parent folders.  Returns
    the path as a string."""
    path = str(path)
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    img.save(path)
    return path


def save_contact_sheet(frame_paths, path, cols, **kwargs):
    return save_image(contact_sheet(frame_paths, cols, **kwargs), path)


def save_phone_sheet(frame_paths, path, labels=None, **kwargs):
    return save_image(phone_sheet(frame_paths, labels, **kwargs), path)


def save_frame_strip(frame_paths, path, label=None, **kwargs):
    return save_image(frame_strip(frame_paths, label, **kwargs), path)


def save_character_sheet(specs, path, **kwargs):
    return save_image(character_sheet(specs, **kwargs), path)


def save_environment_sheet(mesh_fn_list, path, **kwargs):
    return save_image(environment_sheet(mesh_fn_list, **kwargs), path)

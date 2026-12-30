"""XSX Studio production kit: reusable systems shared by every
story (multi-story milestone).  Nothing here knows about Jazz,
the clockmaker or the kite: primitives, timeline tracks, camera
shots, face/pose evaluation, hand anchoring for prop parenting,
backgrounds and grades.  A story is data + a frame-state
function built from these parts.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

import numpy as np
from PIL import Image

from animation.head_motion import blink_at, breath_at
from character.body3d import BodyPose
from character.head3d import FaceState, compose
from rendering.grade import neon_bloom, split_tone
from rendering.mesh_renderer import Mesh, rotation_matrix

# ------------------------------------------------------------ easing


def clamp(x, a=0.0, b=1.0):
    return min(max(x, a), b)


def lerp(a, b, k):
    return a + (b - a) * k


def sstep(a, b, x):
    k = clamp((x - a) / (b - a)) if b > a else float(x >= b)
    return k * k * (3 - 2 * k)


def smoother(a, b, x):
    k = clamp((x - a) / (b - a)) if b > a else float(x >= b)
    return k * k * k * (k * (k * 6 - 15) + 10)


def pulse(t, a, b, c, d):
    """Smooth trapezoid: 0 before a, 1 between b..c, 0 after d."""
    return smoother(a, b, t) * (1 - smoother(c, d, t))


class Track:
    """Scalar keyframe track [(t, value)], smootherstep between
    keys (zero velocity at every key: no joint popping)."""

    def __init__(self, keys):
        self.keys = sorted(keys)

    def __call__(self, t):
        ks = self.keys
        if t <= ks[0][0]:
            return ks[0][1]
        for (t0, v0), (t1, v1) in zip(ks, ks[1:]):
            if t <= t1:
                return lerp(v0, v1, smoother(t0, t1, t))
        return ks[-1][1]


class VecTrack:
    """Tuple keyframe track, component-wise smootherstep."""

    def __init__(self, keys):
        self.keys = sorted(keys)

    def __call__(self, t):
        ks = self.keys
        if t <= ks[0][0]:
            return np.array(ks[0][1], float)
        for (t0, v0), (t1, v1) in zip(ks, ks[1:]):
            if t <= t1:
                k = smoother(t0, t1, t)
                return np.array(v0, float) * (1 - k) \
                    + np.array(v1, float) * k
        return np.array(ks[-1][1], float)


# ------------------------------------------------------------ camera

CAM_KEYS = ("cx", "cy", "focal_k", "cam_dist", "yaw", "pitch")
CAM_DEFAULT = dict(cx=0.0, cy=3.0, focal_k=1.05, cam_dist=12.5,
                   yaw=0.0, pitch=0.0)


@dataclass
class Shot:
    """One cinematic shot: camera glides cam_from -> cam_to over
    the shot (smootherstep, so moves ease in/out); the action
    timeline runs continuously underneath the cuts."""
    t0: float
    t1: float
    cam_from: dict
    cam_to: dict = None
    name: str = ""

    def camera_at(self, t):
        a = {**CAM_DEFAULT, **self.cam_from}
        b = {**CAM_DEFAULT, **(self.cam_to or self.cam_from)}
        k = smoother(self.t0, self.t1, t)
        return {key: lerp(a[key], b[key], k) for key in CAM_KEYS}


def shot_at(shots, t):
    for s in shots:
        if t < s.t1:
            return s
    return shots[-1]


def apply_camera(meshes, cam):
    """Orbit the whole scene about the camera pivot.  The base
    renderer is a fixed-axis perspective camera; rotating the
    world by -yaw/-pitch about (cx, cy, 0) gives true camera
    yaw/pitch shots without touching the rasteriser.  Lighting
    is view-space, so the key stays camera-relative (a stated
    limitation: sun direction does not track the orbit)."""
    yaw, pitch = cam.get("yaw", 0.0), cam.get("pitch", 0.0)
    if abs(yaw) < 1e-6 and abs(pitch) < 1e-6:
        return meshes
    m = rotation_matrix(yaw_deg=yaw, pitch_deg=pitch)
    pivot = np.array([cam["cx"], cam["cy"], 0.0])
    return [Mesh((mesh.verts - pivot) @ m.T + pivot, mesh.faces,
                 mesh.colors, mesh.specular, mesh.shininess,
                 mesh.double_sided, mesh.name, alpha=mesh.alpha)
            for mesh in meshes]


# ------------------------------------------------------------ acting


def face_at(keys, t, blink=True, breath=True):
    """keys: [(t, expression, weight, (gaze_x, gaze_y))].
    Adjacent FaceStates blend with smootherstep; blink and a
    subtle breathing jaw/brow layer ride on top."""
    states = [(kt, compose(expr, expr_w=w, gaze=gaze))
              for kt, expr, w, gaze in keys]
    if t <= states[0][0]:
        st = states[0][1]
    elif t >= states[-1][0]:
        st = states[-1][1]
    else:
        st = states[-1][1]
        for (t0, s0), (t1, s1) in zip(states, states[1:]):
            if t <= t1:
                st = s0.blended(s1, smoother(t0, t1, t))
                break
    st = replace(st)
    if blink:
        st.lid_open *= 1.0 - 0.94 * blink_at(t)
    if breath:
        b = breath_at(t)
        st.brow_raise = clamp(st.brow_raise + 0.03 * b)
    return st


def pose_at(tracks, t, base=None, breath=True):
    """tracks: {BodyPose field: Track}.  Returns a BodyPose."""
    pose = replace(base) if base is not None else BodyPose()
    for name, track in tracks.items():
        setattr(pose, name, track(t))
    pose.time = t
    if breath:
        pose.bob += 0.012 * breath_at(t)
        pose.lean += 0.35 * breath_at(t + 0.7)
    return pose


def hand_anchor(meshes, side):
    """Palm centroid in character-local space (side -1 left,
    +1 right).  Props parent to this point every frame, so hand
    contact is guaranteed by construction, not by FK maths."""
    best = None
    for m in meshes:
        if m.name == "hand-palm":
            c = m.verts.mean(axis=0)
            if (c[0] >= 0) == (side > 0):
                best = c
    if best is None:  # grip hands replace palm meshes
        pts = [m.verts for m in meshes
               if m.name.startswith(("grip-", "finger"))]
        if pts:
            v = np.concatenate(pts)
            v = v[(v[:, 0] >= 0) == (side > 0)]
            if len(v):
                best = v.mean(axis=0)
    if best is None:
        raise ValueError("no hand meshes found")
    return best


def place(meshes, yaw=0.0, offset=(0, 0, 0), scale=1.0):
    """Yaw/scale/translate a mesh list (characters and props)."""
    m = rotation_matrix(yaw_deg=yaw)
    off = np.asarray(offset, float)
    return [Mesh((mesh.verts * scale) @ m.T + off, mesh.faces,
                 mesh.colors, mesh.specular, mesh.shininess,
                 mesh.double_sided, mesh.name, alpha=mesh.alpha)
            for mesh in meshes]


def transform_point(pt, yaw=0.0, offset=(0, 0, 0), scale=1.0):
    m = rotation_matrix(yaw_deg=yaw)
    return np.asarray(pt, float) * scale @ m.T \
        + np.asarray(offset, float)


# ------------------------------------------------------------ primitives


def _mesh(verts, faces, colors, name, spec=0.08, shin=14,
          double=False, alpha=1.0):
    verts = np.asarray(verts, float)
    colors = np.asarray(colors, float)
    if colors.ndim == 1:
        colors = np.tile(colors, (len(verts), 1))
    return Mesh(verts, np.asarray(faces, int),
                np.clip(colors, 0, 255), specular=spec,
                shininess=shin, double_sided=double, name=name,
                alpha=alpha)


def box(center, size, color, name="box", yaw=0.0, pitch=0.0,
        roll=0.0, spec=0.08, shin=14, alpha=1.0, top_color=None):
    cx, cy, cz = center
    dx, dy, dz = (s / 2 for s in size)
    verts = [(cx + sx * dx, cy + sy * dy, cz + sz * dz)
             for sy in (-1, 1) for sz in (-1, 1) for sx in (-1, 1)]
    # index: sy major, then sz, then sx
    faces = [(0, 1, 3), (0, 3, 2),      # bottom
             (4, 6, 7), (4, 7, 5),      # top
             (0, 4, 5), (0, 5, 1),      # back
             (2, 3, 7), (2, 7, 6),      # front
             (0, 2, 6), (0, 6, 4),      # left
             (1, 5, 7), (1, 7, 3)]      # right
    colors = np.tile(np.asarray(color, float), (8, 1))
    if top_color is not None:
        colors[4:] = top_color
    m = _mesh(verts, faces, colors, name, spec, shin, alpha=alpha)
    if yaw or pitch or roll:
        rot = rotation_matrix(yaw, pitch, roll)
        c = np.asarray(center, float)
        m = Mesh((m.verts - c) @ rot.T + c, m.faces, m.colors,
                 m.specular, m.shininess, m.double_sided, m.name,
                 alpha=m.alpha)
    return m


def quad(verts, color, name="quad", spec=0.05, shin=10,
         alpha=1.0, colors=None):
    return _mesh(verts, [(0, 1, 2), (0, 2, 3)],
                 colors if colors is not None else color, name,
                 spec, shin, double=True, alpha=alpha)


def ellipsoid(center, radii, color, name="mass", seg=18, rings=12,
              spec=0.08, shin=16, alpha=1.0):
    verts, faces = [], []
    for r in range(rings + 1):
        phi = math.pi * r / rings
        for s in range(seg):
            th = 2 * math.pi * s / seg
            verts.append((center[0] + radii[0] * math.sin(phi)
                          * math.sin(th),
                          center[1] + radii[1] * math.cos(phi),
                          center[2] + radii[2] * math.sin(phi)
                          * math.cos(th)))
    for r in range(rings):
        for s in range(seg):
            a, b = r * seg + s, r * seg + (s + 1) % seg
            c, d = (r + 1) * seg + s, (r + 1) * seg + (s + 1) % seg
            faces += [(a, c, b), (b, c, d)]
    return _mesh(verts, faces, color, name, spec, shin,
                 alpha=alpha)


def tube(points, radius, color, name="tube", seg=8, spec=0.08,
         shin=14, alpha=1.0, radii=None):
    pts = [np.asarray(p, float) for p in points]
    if radii is None:
        radii = [radius] * len(pts)
    verts, faces = [], []
    up = np.array([0.0, 1.0, 0.0])
    for i, p in enumerate(pts):
        if i == 0:
            tang = pts[1] - pts[0]
        elif i == len(pts) - 1:
            tang = pts[-1] - pts[-2]
        else:
            tang = pts[i + 1] - pts[i - 1]
        tang = tang / max(np.linalg.norm(tang), 1e-9)
        ref = up if abs(tang @ up) < 0.9 else np.array([1., 0, 0])
        side = np.cross(ref, tang)
        side /= max(np.linalg.norm(side), 1e-9)
        norm = np.cross(tang, side)
        for s in range(seg):
            a = 2 * math.pi * s / seg
            verts.append(p + radii[i] * (math.cos(a) * side
                                         + math.sin(a) * norm))
    for i in range(len(pts) - 1):
        for s in range(seg):
            a, b = i * seg + s, i * seg + (s + 1) % seg
            c, d = (i + 1) * seg + s, (i + 1) * seg + (s + 1) % seg
            faces += [(a, c, b), (b, c, d)]
    return _mesh(verts, faces, color, name, spec, shin,
                 alpha=alpha)


def cyl(a, b, radius, color, name="cyl", seg=10, spec=0.08,
        shin=14):
    return tube([a, b], radius, color, name, seg, spec, shin)


def disc(center, radius, color, name="disc", yaw=0.0, pitch=0.0,
         seg=28, spec=0.1, shin=18, alpha=1.0, inner=0.0):
    """Flat disc (or ring if inner>0) facing +z, then rotated."""
    verts, faces = [], []
    if inner <= 0:
        verts.append((0, 0, 0))
        for s in range(seg):
            a = 2 * math.pi * s / seg
            verts.append((radius * math.sin(a),
                          radius * math.cos(a), 0))
        faces = [(0, 1 + (s + 1) % seg, 1 + s) for s in range(seg)]
    else:
        for r in (inner, radius):
            for s in range(seg):
                a = 2 * math.pi * s / seg
                verts.append((r * math.sin(a), r * math.cos(a), 0))
        for s in range(seg):
            a, b = s, (s + 1) % seg
            c, d = seg + s, seg + (s + 1) % seg
            faces += [(a, b, d), (a, d, c)]
    m = _mesh(verts, faces, color, name, spec, shin, double=True,
              alpha=alpha)
    rot = rotation_matrix(yaw, pitch, 0)
    return Mesh(m.verts @ rot.T + np.asarray(center, float),
                m.faces, m.colors, m.specular, m.shininess, True,
                m.name, alpha=m.alpha)


def grid_plane(x0, x1, z0, z1, y, color_fn, name="floor",
               nx=10, nz=10, spec=0.05):
    """Ground plane with per-vertex colour from color_fn(x, z)."""
    verts, colors, faces = [], [], []
    for j in range(nz + 1):
        for i in range(nx + 1):
            x = lerp(x0, x1, i / nx)
            z = lerp(z0, z1, j / nz)
            verts.append((x, y, z))
            colors.append(color_fn(x, z))
    for j in range(nz):
        for i in range(nx):
            a = j * (nx + 1) + i
            b, c, d = a + 1, a + nx + 1, a + nx + 2
            faces += [(a, c, b), (b, c, d)]
    return _mesh(verts, faces, colors, name, spec, 10, double=True)


def wall_plane(x0, x1, y0, y1, z, color_fn, name="wall", nx=8,
               ny=6, spec=0.04):
    verts, colors, faces = [], [], []
    for j in range(ny + 1):
        for i in range(nx + 1):
            x = lerp(x0, x1, i / nx)
            y = lerp(y0, y1, j / ny)
            verts.append((x, y, z))
            colors.append(color_fn(x, y))
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            b, c, d = a + 1, a + nx + 1, a + nx + 2
            faces += [(a, b, d), (a, d, c)]
    return _mesh(verts, faces, colors, name, spec, 8, double=True)


# ------------------------------------------------------------ backdrop/grade


def gradient_bg(size, top, mid, bottom, sun=None):
    """Vertical gradient backdrop; sun=(fx, fy, radius_frac,
    colour) adds a soft glow disc (golden hour / window)."""
    w, h = size
    t = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
    top = np.asarray(top, np.float32)
    mid = np.asarray(mid, np.float32)
    bot = np.asarray(bottom, np.float32)
    upper = top[None, None] * (1 - t * 2) + mid[None, None] * (t * 2)
    lower = mid[None, None] * (1 - (t - 0.5) * 2) \
        + bot[None, None] * ((t - 0.5) * 2)
    img = np.where(t < 0.5, upper, lower)
    img = np.repeat(img, w, axis=1)
    if sun is not None:
        fx, fy, rf, col = sun
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        d = np.sqrt(((xx - fx * w) / (rf * w)) ** 2
                    + ((yy - fy * h) / (rf * w)) ** 2)
        glow = np.clip(1 - d, 0, 1) ** 2.2
        img += glow[:, :, None] * np.asarray(col, np.float32)
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))


def grade_warm(img):
    """Workshop morning: warm shadows, gentle contrast, lamp bloom."""
    return split_tone(neon_bloom(img, threshold=165, radius=9,
                                 strength=0.30),
                      shadow=(1.02, 0.94, 0.86),
                      highlight=(1.10, 1.0, 0.88),
                      saturation=1.10, lift=1.0, contrast=0.34)


def grade_golden(img):
    """Rooftop golden hour: peach highlights, violet shadows."""
    return split_tone(neon_bloom(img, threshold=150, radius=11,
                                 strength=0.42),
                      shadow=(0.94, 0.90, 1.10),
                      highlight=(1.14, 1.0, 0.82),
                      saturation=1.14, lift=1.0, contrast=0.36)


def fade(img, k):
    """k=1 full image, k=0 black (fade in/out, shot dips)."""
    if k >= 0.999:
        return img
    a = np.asarray(img).astype(np.float32) * clamp(k)
    return Image.fromarray(a.astype(np.uint8))

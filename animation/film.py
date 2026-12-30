"""Phase 6 integration film: every system in one 24 s test film.

Timeline (1080x1920, 30 fps, silent, no text intro/outro):
  0.0-5.5   opening: detective walks the neon street holding the
            envelope, train crosses, searchlights sweep, camera
            pushes in slowly while the city parallaxes past
  5.5-8.0   he slows to a stop, head turns three-quarter, expression
            drops to grief as he looks at the letter, push-in begins
  8.0-14.0  waist closeup: envelope into the coat pocket (grip,
            finger adjust, slide, flap settle, pat), gaze down
  14.0-16.0 pull back, look up determined, hand leaves the pocket
  16.0-21.5 walk away into the city, smaller in frame, scarf and
            coat cloth streaming, free arm swinging
  21.5-24.0 stop, turn to camera three-quarter, determined hero hold
            under the lamps (rain/cloth/searchlights stay alive)

The same frame function renders the hero poster (supersampled) and
preview stills for QC, so what is inspected is what ships.
"""
from __future__ import annotations

import math
import os
import subprocess

import numpy as np
from PIL import Image, ImageDraw

from animation.envelope_action import envelope_state
from animation.head_motion import HeadState
from animation.walk_cycle import CYCLE_SECONDS, SCROLL_SPEED, walk_pose
from character.body import WalkCloth, draw_body, draw_shadow
from character.skeleton import Limb, clamp, lerp, smoothstep
from core.renderer import Canvas, Transform
from rendering.city import HORIZON, City
from rendering.compositing import foreground_rain

WIDTH, HEIGHT, FPS, SECONDS = 1080, 1920, 30, 24.0
_RAIN_CACHE = {}

_BLINKS = (1.4, 3.9, 6.25, 9.6, 12.8, 15.4, 18.9, 22.6)


def _blink(t):
    for start in _BLINKS:
        dt = t - start
        if 0.0 <= dt <= 0.22:
            return math.sin(dt / 0.22 * math.pi)
    return 0.0


def _seg(t, t0, t1):
    return smoothstep((t - t0) / (t1 - t0))


def _track(t, keys):
    """Piecewise smoothstep keyframe track: [(time, value), ...]."""
    if t <= keys[0][0]:
        return keys[0][1]
    for (ta, va), (tb, vb) in zip(keys, keys[1:]):
        if t <= tb:
            return lerp(va, vb, _seg(t, ta, tb))
    return keys[-1][1]


class FilmState:
    """Sequential simulation state: walk phase, street scroll and
    cloth must integrate frame by frame (no random access)."""

    def __init__(self):
        self.cloth = WalkCloth()
        self.cloth.warm_up(lambda f: walk_pose(-0.74 * (1 - f)),
                           seconds=1.4)
        self.phase = 0.0
        self.scroll = 0.0
        self.t = 0.0

    # -- timeline curves -------------------------------------------------
    @staticmethod
    def amplitude(t):
        return _track(t, [(0, 1.0), (5.5, 1.0), (7.0, 0.0), (16.0, 0.0),
                          (17.2, 0.92), (20.8, 0.92), (22.2, 0.0),
                          (24.0, 0.0)])

    @staticmethod
    def camera(t):
        """(scale px/head-unit, cx, top) -- push-in, waist closeup,
        pull-back, walk-away shrink, hero push."""
        scale = _track(t, [(0, 192), (5.5, 206), (8.0, 224),
                           (9.5, 262), (14.0, 262), (16.0, 206),
                           (21.5, 186), (23.0, 202), (24.0, 202)])
        cx = _track(t, [(0, 462), (5.5, 486), (9.5, 452), (14.0, 452),
                        (16.0, 500), (21.5, 592), (23.0, 548),
                        (24.0, 548)])
        # top keeps the sole on the street line as scale changes;
        # walk-away lifts the sole slightly (depth), closeup crops legs
        sole = _track(t, [(0, HORIZON + 4), (8.0, HORIZON + 4),
                          (9.5, HORIZON + 210), (14.0, HORIZON + 210),
                          (16.0, HORIZON + 4), (21.5, HORIZON - 42),
                          (24.0, HORIZON - 30)])
        top = sole - 7.25 * scale
        return scale, cx, top

    @staticmethod
    def head(t, phase, amp):
        yaw_walk = 0.71 + 0.06 * math.sin(t * 0.55) \
            + 0.02 * math.sin(phase * math.tau)
        if t < 5.5:
            yaw, expr, gaze, pitch = yaw_walk, "determined", 0.0, 1.0
        elif t < 8.0:
            u = _seg(t, 5.5, 7.2)
            yaw = lerp(yaw_walk, 0.56, u)
            expr = "grief" if t > 6.3 else "determined"
            gaze = _seg(t, 6.4, 7.8)
            pitch = lerp(1.0, 11.0, gaze)
        elif t < 14.0:
            yaw, expr = 0.56, "grief" if t < 11.5 else "determined"
            gaze = 1.0 - _seg(t, 13.2, 14.0)
            pitch = lerp(13.0, 2.0, _seg(t, 13.2, 14.2))
        elif t < 16.0:
            yaw = lerp(0.56, 0.60, _seg(t, 14.0, 15.0))
            expr, gaze, pitch = "determined", 0.0, 0.0
        elif t < 21.5:
            yaw = lerp(0.60, 0.74, _seg(t, 16.0, 17.4)) \
                + 0.04 * math.sin(t * 0.5)
            expr, gaze, pitch = "determined", 0.0, 1.0
        else:
            yaw = lerp(0.74, 0.52, _seg(t, 21.5, 22.8))
            expr, gaze, pitch = "determined", 0.0, -1.5
        w = phase * math.tau
        return HeadState(
            yaw=clamp(yaw, 0.45, 0.86), pitch_deg=pitch,
            bob=-0.030 * math.cos(2 * w + 0.35) * amp,
            sway=0.018 * math.sin(w - 0.5) * amp,
            blink=_blink(t), gaze_down=gaze, expression=expr)

    def step(self, dt):
        t = self.t
        amp = self.amplitude(t)
        scale, _, _ = self.camera(t)
        self.phase += amp / CYCLE_SECONDS * dt
        self.scroll += SCROLL_SPEED * amp * scale * dt
        carrying = t < 8.0
        pose = walk_pose(self.phase, amplitude=amp,
                         envelope=carrying)
        self.cloth.step(dt, pose, speed=max(amp, 0.12))
        self.t += dt
        return pose, amp

    def frame(self, city, pose, amp, ss=1):
        t = self.t
        scale, cx, top = self.camera(t)
        bg = city.composite(WIDTH, HEIGHT, self.scroll, t)
        canvas = Canvas(WIDTH, HEIGHT, ss=ss, bg=(0, 0, 0, 0))
        tr = Transform(cx=cx, top=top, scale=scale, ss=ss)
        if scale < 240:
            # shadow on its own layer: the body layer gets its alpha
            # solidified below, which would turn the soft contact
            # shadow into a hard opaque ellipse
            shadow = Canvas(WIDTH, HEIGHT, ss=ss, bg=(0, 0, 0, 0))
            draw_shadow(shadow, tr, pose)
            if ss > 1:
                bg = bg.resize((WIDTH * ss, HEIGHT * ss), Image.LANCZOS)
                bg.alpha_composite(shadow.img)
                bg = bg.resize((WIDTH, HEIGHT), Image.LANCZOS)
            else:
                bg.alpha_composite(shadow.img)
        head = self.head(t, self.phase, amp)
        if t < 8.0:
            draw_body(canvas, tr, pose, self.cloth, head)
        elif t < 15.0:
            u = clamp((t - 8.0) / 6.0, 0.0, 1.0)
            draw_body(canvas, tr, pose, self.cloth, head,
                      env=envelope_state(u))
        elif t < 16.2:
            # hand leaves the pocket and settles to a free swing:
            # blend the wrist from the pat position to the walk arm
            u = _seg(t, 15.0, 16.2)
            env = envelope_state(1.0)
            free = pose.arm_near
            wrist = (lerp(env.wrist[0] + pose.hip[0], free.end[0], u),
                     lerp(env.wrist[1] + pose.bob, free.end[1], u))
            elbow = (lerp(pose.joints["shoulder_near"][0] - 0.03,
                          free.mid[0], u),
                     lerp(pose.joints["shoulder_near"][1] + 1.16,
                          free.mid[1], u))
            pose.arm_near = Limb(root=pose.joints["shoulder_near"],
                                 mid=elbow, end=wrist)
            draw_body(canvas, tr, pose, self.cloth, head,
                      show_envelope=False)
        else:
            draw_body(canvas, tr, pose, self.cloth, head,
                      show_envelope=False)
        # PIL direct drawing replaces alpha instead of compositing it,
        # so every translucent plane/stroke punches the character's
        # alpha down (interior sits near 65) and bright neon/shopfronts
        # ghost through the coat.  Solidify: authored interior alpha
        # saturates to opaque, true edges keep a short ramp.
        # v6.1: Canvas now alpha-composites translucent strokes, so
        # interior alpha stays opaque and the old mute-darkening hack
        # (which turned the red scarf tail near-black) is gone.  Only
        # the edge alpha ramp remains, for a clean silhouette AA.
        arr = np.asarray(canvas.img).astype(np.float32)
        raw = arr[..., 3]
        a = np.clip((raw - 10) / 55.0, 0.0, 1.0)
        arr[..., 3] = (a * a * (3 - 2 * a) * 255)
        canvas.img = Image.fromarray(arr.astype("uint8"), "RGBA")
        frame = bg
        if ss > 1:
            frame = bg.resize((WIDTH * ss, HEIGHT * ss), Image.LANCZOS)
        frame.alpha_composite(canvas.img)
        if ss > 1:
            frame = frame.resize((WIDTH, HEIGHT), Image.LANCZOS)
        # character reflection: broken red/amber streaks under the sole
        sole_y = int(top + 7.25 * scale)
        if sole_y < HEIGHT - 30:
            refl = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
            d = ImageDraw.Draw(refl)
            rng = np.random.default_rng(int(t * 10) + 3)
            for i in range(15):
                y = sole_y + 10 + i * 8.5 + rng.uniform(-2, 2)
                if y > HEIGHT - 8:
                    break
                wob = math.sin(t * 2.2 + i * 0.9) * 16
                half = (132 - i * 5.5) * (scale / 206) \
                    * rng.uniform(0.55, 1.0)
                col = [(170, 52, 64), (232, 178, 116),
                       (80, 116, 162)][i % 3]
                a = int(30 * (1 - i / 15) * rng.uniform(0.4, 1.0))
                d.line([cx + wob - half, y, cx + wob + half * 0.8, y],
                       fill=col + (a,), width=3)
            frame.alpha_composite(refl)
        # rain layers cycle through 8 cached phases (full-frame blur
        # per frame was the single biggest render cost)
        rain_key = int(t * FPS) % 8
        rain = _RAIN_CACHE.get(rain_key)
        if rain is None:
            rain = foreground_rain(WIDTH, HEIGHT,
                                   phase=rain_key / 8, count=120, seed=7)
            _RAIN_CACHE[rain_key] = rain
        frame.alpha_composite(rain)
        return frame.convert("RGB")


def _finish(img, frame_idx, vignette, grains):
    # split-tone grade + vignette + grain in ONE float pass (the
    # shared grade_image + separate finish cost ~0.25 s/frame)
    a = np.asarray(img).astype(np.float32) / 255.0
    lum = (a @ np.array([0.299, 0.587, 0.114], np.float32))[..., None]
    a = np.clip((a - 0.5) * 1.08 + 0.5, 0, 1)
    a += 0.035 * (1 - a) * (1 - lum)
    sh = np.clip(1 - lum * 2.2, 0, 1) * 0.12
    hi = np.clip((lum - 0.55) / 0.45, 0, 1) * 0.11
    a = a * (1 - sh) + np.array([36, 52, 76], np.float32) / 255.0 * sh
    a = a * (1 - hi) + np.array([255, 196, 128], np.float32) / 255.0 * hi
    lum2 = (a @ np.array([0.299, 0.587, 0.114], np.float32))[..., None]
    redness = np.clip((a[..., 0:1] - a[..., 2:3]) * 2.2, 0, 1)
    a = lum2 + (a - lum2) * (0.98 + 0.16 * redness)
    a = a * 255.0 * vignette + grains[frame_idx % len(grains)]
    return np.clip(a, 0, 255).astype("uint8")


def _overlays():
    yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH]
    dist = np.sqrt(((xx - WIDTH / 2) / (WIDTH * 0.74)) ** 2
                   + ((yy - HEIGHT / 2) / (HEIGHT * 0.74)) ** 2)
    vignette = (1 - 0.30 * np.clip(dist - 0.55, 0, 1) ** 1.6)[..., None] \
        .astype(np.float32)
    rng = np.random.default_rng(7)
    grains = [rng.normal(0, 2.4, (HEIGHT, WIDTH, 1)).astype(np.float32)
              for _ in range(4)]
    return vignette, grains


def render_preview(out_dir, times=(1.2, 3.4, 6.6, 10.5, 12.6, 15.2,
                                   18.6, 23.4)):
    """Simulate the whole timeline, render only the QC stills."""
    os.makedirs(out_dir, exist_ok=True)
    city = City()
    state = FilmState()
    vignette, grains = _overlays()
    wanted = {round(t * FPS): t for t in times}
    paths = []
    for frame_idx in range(int(SECONDS * FPS)):
        pose, amp = state.step(1 / FPS)
        if frame_idx in wanted:
            img = state.frame(city, pose, amp)
            arr = _finish(img, frame_idx, vignette, grains)
            path = os.path.join(
                out_dir, f"film-preview-{wanted[frame_idx]:04.1f}s.png")
            Image.fromarray(arr).save(path)
            paths.append(path)
            print("preview", path)
    return paths


def render_hero(path):
    """Hero poster: opening-walk moment, supersampled character."""
    city = City()
    state = FilmState()
    vignette, grains = _overlays()
    pose = amp = None
    for frame_idx in range(int(3.4 * FPS)):
        pose, amp = state.step(1 / FPS)
    img = state.frame(city, pose, amp, ss=2)
    arr = _finish(img, 0, vignette, grains)
    Image.fromarray(arr).save(path)
    return path


# v6.1 excerpt cuts: walk -> stop/look -> pocket closeup -> hero hold.
# The full 24 s timeline still simulates (cloth/phase continuity);
# only these ranges are encoded, as hard cinematic cuts.
EXCERPT_RANGES = ((0.0, 3.5), (5.5, 8.0), (9.5, 13.0), (22.0, 24.0))


def render_film(path, excerpt=False):
    city = City()
    state = FilmState()
    vignette, grains = _overlays()
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{WIDTH}x{HEIGHT}", "-r", str(FPS), "-i", "-",
         "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
         "-pix_fmt", "yuv420p", "-profile:v", "high",
         "-movflags", "+faststart", "-g", str(FPS * 2), path],
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL)
    try:
        written = 0
        for frame_idx in range(int(SECONDS * FPS)):
            pose, amp = state.step(1 / FPS)
            t = frame_idx / FPS
            if excerpt and not any(a <= t < b
                                   for a, b in EXCERPT_RANGES):
                continue
            img = state.frame(city, pose, amp)
            proc.stdin.write(
                _finish(img, frame_idx, vignette, grains).tobytes())
            written += 1
            if written % 90 == 0:
                print(f"film frame {written} (t={t:.1f}s)", flush=True)
    finally:
        proc.stdin.close()
        proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed rc={proc.returncode}")
    return path

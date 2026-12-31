# Director System

Reusable multi-shot coverage for every XSX Studio story:
`production/director.py`, pure Python (no bpy, no renderer
imports), deterministic. A film's coverage is data — an ordered
`ShotList` that must tile the duration exactly and obey continuity
law before a single frame renders. Bad coverage raises
`ValueError` naming every problem found, so mistakes surface at
the shot-list stage, not in the edit.

## The rules

- **Contiguous coverage** — first shot starts at 0, last ends at
  the duration, cuts are butt-joined. Gaps and overlaps are errors.
- **Minimum shot length** — default 0.75s (`min_shot_length`).
- **180-degree rule** — cameras stay on the established side of
  the axis of action (default: the X axis, so a camera at -Y is
  side -1, matching `cinematography/camera_rig.py`). A shot that
  crosses — at the cut or during a move — must set
  `crosses_axis=True`; it then re-establishes the new side. A
  neutral on-axis camera (head-on POV) is allowed and resets
  nothing.
- **Eyeline / screen side** — `eyeline_deg` is screen direction
  (+ looks right, - looks left, 0 into lens). Framed `left` must
  look right into frame, framed `right` must look left, framed
  `center` must stay near lens. Inserts are exempt.
- **Match-on-action** — `action_phase=(in, out)`, each 0..1. At a
  cut on the same subject, the incoming phase must continue the
  outgoing phase within `phase_tolerance` (default 0.08). A
  flagged insert (`is_insert=True`) between beats is exempt.
- **Shot-scale progression** — scales are ranked widest to
  closest (`extreme_wide` … `extreme_close_up`, names match
  camera_rig `SHOT_TYPES`). Adjacent shots of one subject must
  change scale (same scale = jump cut) and may leap at most
  `max_scale_jump` steps (default 2). Inserts are exempt.

Every shot also states a `subject` and a `purpose` — why the shot
exists. Blank purpose is an error.

## Example: a 3-shot 12s film

Wide establishes, medium carries the action, close-up lands the
beat. One subject, camera always at -Y, phases butt-joined,
scale steps of 2:

```python
from production.director import Shot, ShotList

film = ShotList([
    Shot("s1_wide", 0.0, 5.0, subject="keeper",
         purpose="establish the hut and the walk to the door",
         scale="wide", lens_mm=35.0,
         cam_start=(-2.5, -6.0, 1.8), cam_end=(-2.0, -5.0, 1.7),
         target=(0.0, 0.0, 1.2),
         screen_side="left", eyeline_deg=30.0,
         action_phase=(0.0, 0.4)),
    Shot("s2_medium", 5.0, 9.0, subject="keeper",
         purpose="the key turns; match on the hand action",
         scale="medium", lens_mm=50.0,
         cam_start=(-1.0, -4.0, 1.6), cam_end=(-0.6, -3.4, 1.6),
         target=(0.0, 0.0, 1.2),
         screen_side="left", eyeline_deg=25.0,
         action_phase=(0.42, 0.75)),
    Shot("s3_close", 9.0, 12.0, subject="keeper",
         purpose="reaction: the door is already open",
         scale="close_up", lens_mm=85.0,
         cam_start=(0.4, -2.2, 1.55),
         target=(0.0, 0.0, 1.2),
         screen_side="left", eyeline_deg=15.0,
         action_phase=(0.78, 1.0)),
], duration=12.0)

sample = film.sample(2.5)
sample.shot.id            # "s1_wide"
sample.local_time         # 2.5
sample.camera_position    # (-2.25, -5.5, 1.75) — smooth dolly midpoint
sample.action_phase       # 0.2
sample.time_to_cut        # 2.5
state = sample.camera_state()   # camera_rig.CameraState, ready to render
```

`sample(t)` interpolates camera position, target and lens inside
the active shot (smootherstep by default, `easing="linear"`
available; `cam_end`/`target_end`/`lens_end_mm` default to the
start values for a static shot). A time exactly on a cut belongs
to the incoming shot; `t == duration` is the last frame; times
outside the film raise `ValueError`.

## Review surfaces

- `film.cut_list()` — one dict per cut: time, from/to shot, phase
  delta, scale steps, axis sides, insert/crossing flags.
- `film.continuity_report()` — plain dict: coverage (gaps,
  overlaps, covered seconds), axis state, eyeline violations,
  phase jumps, scale progression, errors, warnings. The module
  function `continuity_report(shots, duration)` never raises, so
  tooling can display a broken list; `ShotList(..., strict=False)`
  builds one for inspection.
- `film.timeline()` — one summary row per shot for logs and
  review sheets.
- `validate_shots(shots, duration, **options)` — the error list
  alone (`[]` means clean).

Options on `ShotList` / the helpers: `min_shot_length`,
`axis_a`/`axis_b` (axis of action endpoints), `phase_tolerance`,
`max_scale_jump`, `eyeline_min_deg`, `center_eyeline_max_deg`.

## Tests

`tests/test_director.py` — 30 tests including negative controls
for every rule (gap, overlap, unflagged axis cross at a cut and
during a shot, eyeline mismatch, phase jump, too-short shot,
jump cut, scale leap):

```
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests.test_director -v
```

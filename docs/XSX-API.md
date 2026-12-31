# XSX Studio Platform Core API

XSX Studio is a general-purpose animation coding studio. There is
no house style lock: each project declares its own idea, dimension
(2D / 3D / hybrid), type(s), art direction, cast, environment,
shots, behaviour, camera, lighting, audio, VFX, physics and
output, and the modular subsystems read those declarations.

The core package is `xsx/` — typed, pure Python, **no Blender
import**. Blender is the main 3D backend, not the only one: a
pure-Python 2D/vector backend samples and renders real SVG/PNG
frames, and third parties can register backends, rig templates and
exporters through the extension API.

```python
from xsx import Project, Scene, Character, Motion, Rig, Timeline
from xsx import Camera, preview, render
```

## Project lifecycle

```python
from xsx import Project, build_sample_project

project = Project.create("My Film", dimension="3d",
                         project_types=("3d_stylized", "human"))
# ... author scenes/characters/motions/timeline ...
project.save("my_film")              # directory + project.xsx.json
project.save_as("my_film_v2")        # new location, assets copied
project = Project.open("my_film")    # or a single *.xsx.json file
project = project.reopen()           # discard in-memory edits
```

- Manifest format `xsx-project`, version 1. Unsupported versions
  and content-hash mismatches fail loudly on open.
- Serialization is deterministic (sorted keys, authored list
  order); `project.content_hash()` identifies the exact document.
  Re-planning an unchanged project reproduces identical job ids
  and cache keys.
- Assets use relative paths. `import_asset(source, id, kind)`
  copies a file into the project and records its sha256.
  `missing_assets()`, `verify_assets()` and
  `relink_assets([search_dirs])` report missing / checksum /
  ambiguous states; ambiguous relinks are reported, never guessed.

## Authoring model

| Area | Types |
|---|---|
| Project | `Project`, `Asset`, `ArtDirection`, `EnvironmentSpec`, `AudioSpec`, `VFXSpec`, `PhysicsSpec`, `BehaviourSpec` |
| Scene | `Scene`, `SceneGraph`, `Node`, `Transform` (hierarchy, cycle-safe reparenting, world matrices) |
| Character/rig | `Character`, `Rig`, `Bone`, `JointLimit`, `IKChain` (pole + IK/FK), `FootControl`, `HandControl`, `FingerSpec`, `FacialChannel`, `DeformerSpec`, `SkinWeights` |
| Rig templates | `humanoid_rig`, `cartoon_rig`, `quadruped_rig`, `bird_rig`, `mechanical_rig`, `facial_morph_rig`, `custom_rig`, `rig_from_bvh`, `build_template` |
| Motion | `Motion` (editable keys: `set_key`/`move_key`/`delete_key`, `retimed`, `reversed`), `Key`, `EventSpec` |
| Timeline | `Timeline`, `TimelineLayer`, `Placement` (speed/retime, reverse, loop/pingpong, repeats, offset, blend envelope, additive/override, mask, time remap), `ProceduralNode` (sine/noise/ramp/step/constant) |
| Behaviour | `AnimationGraph`, `GraphState`, `Transition`, `GraphPlayer` (deterministic, crossfades) |
| Camera/director | `Camera`, `ShotSpec`, `Director` (continuity validation + sampling) |
| Look | `MaterialSpec` (physical family + wetness + overrides), `LightSpec`, `LightingRig` |
| 2D | `Canvas2D`, `Element2D` (vector shapes, pivot/parent rigging, channel bindings), `CelSequence` (frame-by-frame) |
| Render | `RenderSpec`, `ExportSpec`, `FrameRange`, `JobPlan`, `RenderQueue`, `ffmpeg_command`, `ffprobe_command`, `parse_ffprobe` |

Timeline sampling delegates to the existing clip engine, so layers,
additive blending, masks, loop/reverse/retime and events behave
exactly as in the rest of the studio. `Timeline.sample(t, motions)`
returns one blended pose dict; `sample_frame` is the scrub entry
point; `events_between` returns fired events. Stop-motion pose
rates quantize sampling when set on the timeline.

Validation is loud: unknown references (node→asset/character/
material/camera/light, placement→motion, shot→camera/scene,
deformer→node/rig, physics→node, VFX→emitter, 2D element→asset)
raise `ValidationError` listing every problem.

## Preview / render / export

```python
plan = preview(project, frame=12)     # validated JobPlan
plan = render(project)                # full range + ffmpeg argv
plan = render(project, frames="1-48,60")
```

The core produces **validated job plans**, never fake pixels.
Execution paths:

- 2D: `Vector2DBackend().export_frames(project, root)` renders
  real PNG frames (SVG via `render_svg`, `image_format="svg"`)
  through the render queue.
- 3D: the Blender execution layer supplies a frame provider;
  `RenderQueue([plan], state_path=..., root=...).execute(provider)`
  runs it with content-hash cache keys, atomic resume state,
  `max_frames` bounding, and per-frame failure reporting. Cached
  frames are skipped only when cache key **and** file hash match,
  so a changed project re-renders instead of serving stale frames.
- Encode: `plan.ffmpeg` is the exact ffmpeg argv (image sequence +
  optional audio). `parse_ffprobe` parses `ffprobe -of json`.

## Backends and extensions

Backend protocol (`xsx.backends.Backend`): `name`, `dimensions`,
`validate_project(project)`, `plan_preview`, `plan_render`,
`frame_provider(project)` (or `None` when execution is external).

```python
from xsx import get_backend, register_backend, register_rig_template

backend = get_backend(project.backend)   # "blender" | "vector2d"
register_backend(MyBackend())            # duplicates rejected
register_rig_template("dragon", build_dragon_rig)
```

## Samples (built only through the public API)

`xsx.samples.SAMPLE_BUILDERS`:

- `sample_2d_motion_graphics` — 2D vector ident, editable,
  preview/export with real frame rendering.
- `sample_3d_character` — humanoid rig, layered timeline,
  animation graph, director shots, skin deformer.
- `sample_3d_mechanical_product` — mechanical arm rig, product
  materials/lighting, physics body spec.
- `sample_3d_quadruped_creature` — quadruped gait cycle, tail
  secondary, environment + VFX spec.

All four save/reopen, sample, preview-plan and render-plan through
the same API with no core changes.

## Existing-module classification

| Module | Class | How the core uses it |
|---|---|---|
| `animation.clip_engine` | Integrated | Motion/Timeline sampling, layers, additive/masks, loop/reverse/retime, events (`Motion.to_clip`, `Placement.to_instance`) |
| `animation.curves` | Integrated | Easings via clip tracks; deterministic noise for procedural nodes; smootherstep crossfades |
| `animation.ik` | Adapter | `solve_chain_ik` solves rig two-bone chains with joint limits + poles |
| `animation.facial` | Adapter | Facial channel set for rigs; `facial_pose` expression/viseme composition |
| `animation.hand_system` | Adapter | `hand_pose_channels` finger-level grip channels |
| `animation.stop_motion` | Integrated | Pose-rate time quantization in timeline sampling |
| `production.director` | Integrated | `Director`/`ShotSpec` continuity validation, sampling, cut list |
| `cinematography.camera_rig` | Adapter | `Camera.to_camera_state`, lens/FOV math |
| `rendering.material_families` | Adapter | `MaterialSpec.to_family`, wet variants, Principled params, light-response preview |
| `rendering.lighting` | Legacy, not integrated | 2D painter key/rim helper tied to the old canvas renderer; core lighting is a backend-neutral spec (`LightingRig`) |
| `blender/*`, `studio_addon/` | Backend layer (other builder) | Executes 3D job plans; core never imports it |
| proof/demo scripts (`animation/*_proof.py`, film builders) | Legacy/history | Not part of the platform API; samples are rebuilt through the public API instead |

## Capability matrix (Implemented / Partial / Not)

Source of truth in code: `xsx.capabilities.CAPABILITIES` and
`PROJECT_TYPE_COVERAGE` (`capability_report()`,
`project_type_report()`).

| Subsystem | Status | Limitation |
|---|---|---|
| Project lifecycle | Implemented | Single-file manifest; no binary/incremental format |
| Asset management | Partial | No thumbnails/proxies; direct references only |
| 3D scene graph | Implemented | No mesh data model in core (meshes are assets) |
| 2D vector scene | Implemented | PNG path/text basic; no gradients/blur/masks |
| Character rig | Partial | No full-body IK or constraint solver; BVH motion retarget not implemented |
| Deform | Partial | Evaluation in backend; core validates stack/weights |
| Animation timeline | Implemented | No graph-editor UI in core; no blend trees |
| Animation graph | Implemented | No 1D/2D blend trees yet |
| Facial/hand | Partial | No lip-sync from audio in core |
| Camera/director | Implemented | Camera moves are shot start/end, no path curves |
| Materials/lighting | Partial | No shader-graph authoring or texture painting |
| Physics | Partial | Spec only in core; solver in backend |
| VFX | Partial | Spec only in core; simulation in backend |
| Audio | Partial | Track spec + ffmpeg mux; no mixing/editing |
| Render/export | Partial | 3D pixels need the Blender backend layer; 2D renders for real |
| Backends | Partial | Blender execution layer lives outside core |
| Extension API | Partial | In-process registry; no plugin packaging/discovery |
| UI | Not | API is the interface a UI drives |

Project-type coverage: 2D vector/rigged and motion graphics are
Implemented end-to-end including frame export. 2D frame-by-frame,
all 3D types (stylized/anime/realistic/cartoon), creature, human,
fantasy, sci-fi, mechanical, vehicle, product, physics, VFX,
multi-character, scene, stop-motion and mixed media are Partial:
the full project can be authored, saved, sampled and planned
today, with the named execution pieces (3D rendering, simulation,
sculpting, compositing) belonging to backends/external tools as
listed per type in `PROJECT_TYPE_COVERAGE`.

## Tests

```
python3 -m unittest tests.test_xsx_platform_core
python3 -m compileall xsx
```

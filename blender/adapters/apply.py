"""Push contracts into a live Blender scene -- lazily.

Nothing in this module imports bpy at import time.  The apply
functions are duck-typed: they set ``location`` /
``rotation_quaternion`` / ``scale`` (and call ``keyframe_insert``
when asked) on whatever objects the caller hands them, so they
work unchanged on real Blender objects and on test doubles.
Only :func:`require_bpy` and the scene-lookup helpers import bpy,
inside the call, and they fail with a clear message outside
Blender instead of an ImportError at package import.

The adapter never creates or deletes objects unless a function
name says so (``ensure_*``).  A missing named object is reported,
not silently created: a typo'd bone name must surface.
"""
from __future__ import annotations

from .contracts import (
    CameraContract, FacialReplacementContract, HairFrameContract,
    HandGripContract, LightingFrameContract, ParticleFrameContract,
    PointFrameContract, PoseFrame, Transform,
)

__all__ = [
    "bpy_available", "require_bpy",
    "apply_transform", "apply_pose_frame", "apply_hand_grip",
    "apply_facial", "apply_point_frame", "apply_hair_frame",
    "apply_camera", "apply_lighting", "apply_particles",
    "scene_objects", "ensure_empty", "ensure_camera",
    "ensure_light",
]


def bpy_available():
    try:
        import bpy  # noqa: F401
    except ImportError:
        return False
    return True


def require_bpy():
    """Import bpy or raise a message that says what to do."""
    try:
        import bpy
    except ImportError as exc:
        raise RuntimeError(
            "bpy is not available: run inside Blender "
            "(blender -b --python <script>) with the repo root on "
            "sys.path, or use the pure-python contracts without "
            "applying them") from exc
    return bpy


def _keyframe(obj, data_path, frame):
    if frame is None:
        return False
    insert = getattr(obj, "keyframe_insert", None)
    if insert is None:
        return False
    insert(data_path, frame=frame)
    return True


def apply_transform(obj, transform, keyframe=False):
    """Set one object's placement from a Transform.  Rotation mode
    is switched to quaternion first when the object supports it,
    so euler/quaternion fighting cannot corrupt the pose."""
    if not isinstance(transform, Transform):
        raise TypeError("transform must be a Transform")
    if hasattr(obj, "rotation_mode"):
        try:
            obj.rotation_mode = "QUATERNION"
        except Exception:
            pass
    obj.location = transform.location
    obj.rotation_quaternion = transform.rotation_quaternion
    obj.scale = transform.scale
    if keyframe:
        frame = transform.frame
        for path in ("location", "rotation_quaternion", "scale"):
            _keyframe(obj, path, frame)
    return obj


def apply_pose_frame(objects, pose_frame, keyframe=False,
                     strict=True):
    """Apply every transform in a PoseFrame to ``objects``
    ({name: object}).  Returns (applied_names, missing_names);
    with ``strict`` a missing name raises instead -- a shot that
    silently drops the hand empty is worse than a loud failure."""
    if not isinstance(pose_frame, PoseFrame):
        raise TypeError("pose_frame must be a PoseFrame")
    applied, missing = [], []
    for transform in pose_frame.transforms:
        obj = objects.get(transform.name)
        if obj is None:
            missing.append(transform.name)
            continue
        apply_transform(obj, transform, keyframe=keyframe)
        applied.append(transform.name)
    if missing and strict:
        raise KeyError("no scene object for transform(s): %s"
                       % ", ".join(missing))
    return tuple(applied), tuple(missing)


def apply_hand_grip(bones, grip, keyframe=False, frame=None,
                    strict=False):
    """Finger/thumb joint rotations onto pose bones ({name: bone}).
    Bones are rotation-mode XYZ euler per the FingerContract
    convention.  Missing bones are reported, not fatal by default:
    rigs legitimately differ in finger count."""
    if not isinstance(grip, HandGripContract):
        raise TypeError("grip must be a HandGripContract")
    applied, missing = [], []
    for name, euler in sorted(grip.joint_rotations_rad().items()):
        bone = bones.get(name)
        if bone is None:
            missing.append(name)
            continue
        if hasattr(bone, "rotation_mode"):
            try:
                bone.rotation_mode = "XYZ"
            except Exception:
                pass
        bone.rotation_euler = euler
        if keyframe:
            _keyframe(bone, "rotation_euler",
                      frame if frame is not None else grip.frame)
        applied.append(name)
    if missing and strict:
        raise KeyError("no bone for finger joint(s): %s"
                       % ", ".join(missing))
    return tuple(applied), tuple(missing)


def apply_facial(obj, facial, keyframe=False, parts=None,
                 strict=False):
    """Shape keys and/or replacement-part visibility.

    Shape keys: ``obj.data.shape_keys.key_blocks[name].value`` for
    every contract key the mesh actually has (missing keys are
    reported).  Replacement: ``parts`` is {part_name: object} for
    every replacement piece in the scene; exactly the contract's
    visible parts are shown, the rest hidden in viewport+render.
    Either half may be used alone."""
    if not isinstance(facial, FacialReplacementContract):
        raise TypeError("facial must be a FacialReplacementContract")
    applied, missing = [], []
    if obj is not None:
        shape_keys = getattr(getattr(obj, "data", None),
                             "shape_keys", None)
        blocks = getattr(shape_keys, "key_blocks", None)
        if blocks is not None:
            for name, value in sorted(facial.shape_key_dict().items()):
                block = blocks.get(name) \
                    if hasattr(blocks, "get") else None
                if block is None:
                    missing.append(name)
                    continue
                block.value = value
                if keyframe:
                    _keyframe(block, "value", facial.frame)
                applied.append(name)
    shown = ()
    if parts is not None:
        visible = set(facial.visible_parts())
        shown_list = []
        for name, part_obj in sorted(parts.items()):
            hide = name not in visible
            part_obj.hide_viewport = hide
            part_obj.hide_render = hide
            if keyframe:
                _keyframe(part_obj, "hide_viewport", facial.frame)
                _keyframe(part_obj, "hide_render", facial.frame)
            if not hide:
                shown_list.append(name)
        shown = tuple(shown_list)
        absent = visible - set(parts)
        if absent:
            missing.extend(sorted(absent))
    if missing and strict:
        raise KeyError("facial target(s) missing: %s"
                       % ", ".join(missing))
    return tuple(applied), tuple(missing), shown


def apply_point_frame(mesh, point_frame, keyframe=False):
    """Cloth points onto mesh vertices (same count, same order --
    the bake was made from this mesh's point set).  A count
    mismatch raises: writing a scarf bake onto a coat mesh must
    never half-apply."""
    if not isinstance(point_frame, PointFrameContract):
        raise TypeError("point_frame must be a PointFrameContract")
    vertices = mesh.vertices
    if len(vertices) != len(point_frame.points):
        raise ValueError("mesh has %d vertices, bake frame has %d "
                         "points" % (len(vertices),
                                     len(point_frame.points)))
    for vertex, point in zip(vertices, point_frame.points):
        vertex.co = point
    if hasattr(mesh, "update"):
        mesh.update()
    return len(point_frame.points)


def apply_hair_frame(curves, hair_frame):
    """Hair strands onto curve splines.  ``curves`` maps
    ``"<group>_<strand_index>"`` (or just group name for a single
    -strand group) to curve data with ``splines[0].points``."""
    if not isinstance(hair_frame, HairFrameContract):
        raise TypeError("hair_frame must be a HairFrameContract")
    applied, missing = [], []
    for group_name, strands in hair_frame.groups:
        for index, strand in enumerate(strands):
            key = "%s_%d" % (group_name, index)
            curve = curves.get(key) or (
                curves.get(group_name) if len(strands) == 1 else None)
            if curve is None:
                missing.append(key)
                continue
            points = curve.splines[0].points
            if len(points) != len(strand):
                raise ValueError(
                    "curve %s has %d points, strand has %d"
                    % (key, len(points), len(strand)))
            for spline_point, point in zip(points, strand):
                # Blender curve points are (x, y, z, w)
                spline_point.co = (point[0], point[1], point[2], 1.0)
            applied.append(key)
    return tuple(applied), tuple(missing)


def apply_camera(obj, camera, keyframe=False):
    """CameraContract onto a camera object (+ its data block)."""
    if not isinstance(camera, CameraContract):
        raise TypeError("camera must be a CameraContract")
    apply_transform(obj, camera.transform(), keyframe=keyframe)
    data = getattr(obj, "data", None)
    if data is not None:
        data.lens = camera.lens_mm
        data.sensor_width = camera.sensor_width_mm
        data.sensor_height = camera.sensor_height_mm
        data.clip_start = camera.clip_start
        data.clip_end = camera.clip_end
        dof = getattr(data, "dof", None)
        if dof is not None:
            dof.use_dof = True
            dof.aperture_fstop = camera.aperture_fstop
            dof.focus_distance = camera.focus_distance
        if keyframe:
            for path in ("lens", "clip_start", "clip_end"):
                _keyframe(data, path, camera.frame)
    return obj


def apply_lighting(objects, lighting, keyframe=False, strict=False):
    """LightContracts onto light objects ({name: object}).
    Sky/fog/exposure belong to the world/compositor and are left
    to lighting_system; this applies the rig itself."""
    if not isinstance(lighting, LightingFrameContract):
        raise TypeError("lighting must be a LightingFrameContract")
    applied, missing = [], []
    for light in lighting.lights:
        obj = objects.get(light.name)
        if obj is None:
            missing.append(light.name)
            continue
        apply_transform(obj, light.transform(frame=lighting.frame,
                                             time=lighting.time),
                        keyframe=keyframe)
        data = getattr(obj, "data", None)
        if data is not None:
            data.energy = light.energy
            data.color = light.colour
            if hasattr(data, "shape"):
                try:
                    data.shape = "DISK"
                    data.size = light.size
                except Exception:
                    pass
            if keyframe:
                _keyframe(data, "energy", lighting.frame)
                _keyframe(data, "color", lighting.frame)
        applied.append(light.name)
    if missing and strict:
        raise KeyError("no scene object for light(s): %s"
                       % ", ".join(missing))
    return tuple(applied), tuple(missing)


def apply_particles(objects, particle_frame, keyframe=False):
    """Particle contracts onto a pool of instance objects, in
    order: object i shows particle i (location + uniform scale
    from size), surplus objects hide.  The pool is the caller's;
    growing it is a scene decision, so a short pool reports how
    many particles had nowhere to go."""
    if not isinstance(particle_frame, ParticleFrameContract):
        raise TypeError("particle_frame must be a "
                        "ParticleFrameContract")
    pool = list(objects)
    shown = 0
    for obj, particle in zip(pool, particle_frame.particles):
        obj.location = particle.location
        obj.scale = (particle.size,) * 3
        obj.hide_viewport = False
        obj.hide_render = False
        if keyframe:
            _keyframe(obj, "location", particle_frame.frame)
            _keyframe(obj, "scale", particle_frame.frame)
        shown += 1
    for obj in pool[shown:]:
        obj.hide_viewport = True
        obj.hide_render = True
    return shown, len(particle_frame.particles) - shown


# ------------------------------------------------------------ scene lookup
def scene_objects(names=None):
    """{name: object} from the live scene (lazy bpy)."""
    bpy = require_bpy()
    if names is None:
        return {obj.name: obj for obj in bpy.data.objects}
    return {name: bpy.data.objects[name] for name in names
            if name in bpy.data.objects}


def ensure_empty(name, collection=None):
    """Get or create an empty (the one creation helper for
    transform targets: IK empties, registration, prop anchors)."""
    bpy = require_bpy()
    obj = bpy.data.objects.get(name)
    if obj is not None:
        return obj
    obj = bpy.data.objects.new(name, None)
    (collection or bpy.context.scene.collection).objects.link(obj)
    return obj


def ensure_camera(name="Cam", collection=None):
    bpy = require_bpy()
    obj = bpy.data.objects.get(name)
    if obj is not None:
        return obj
    data = bpy.data.cameras.new(name)
    obj = bpy.data.objects.new(name, data)
    (collection or bpy.context.scene.collection).objects.link(obj)
    return obj


def ensure_light(name, kind="AREA", collection=None):
    bpy = require_bpy()
    obj = bpy.data.objects.get(name)
    if obj is not None:
        return obj
    data = bpy.data.lights.new(name, type=kind)
    obj = bpy.data.objects.new(name, data)
    (collection or bpy.context.scene.collection).objects.link(obj)
    return obj

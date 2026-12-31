"""Production orchestration: one ShotSample -> real scene objects.

``apply_shot_sample`` is the missing top level the v3 order asked
for: it binds every system in a ShotSample (pose, IK, hand grip,
facial, cloth, hair, particles, lighting, camera) to explicit
scene bindings and fails loudly on a missing required binding
instead of silently skipping a hand/foot/camera/prop.  Duck-typed
like apply.py: works on real Blender objects and test doubles,
never imports bpy at import time, never creates objects.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .apply import (apply_camera, apply_facial, apply_hair_frame,
                    apply_hand_grip, apply_lighting, apply_particles,
                    apply_point_frame, apply_pose_frame,
                    apply_transform)
from .contracts import Transform

__all__ = ["SceneBindings", "BindingError", "apply_shot_sample",
           "apply_ik_contract"]


class BindingError(KeyError):
    """A required scene binding is missing (named, with context)."""


@dataclass
class SceneBindings:
    """Contract-name -> scene object mapping for one character/shot.

    pose_objects   {transform name: object} for PoseFrame transforms
    finger_bones   {bone name: object} for HandGripContract joints
    ik_joints      {ik name: (root_obj, mid_obj, end_obj)} pivots
                   whose locations are set from the solved chain
    facial_object  mesh object with shape keys (or None)
    facial_parts   {part name: object} replacement pieces (or None)
    cloth_mesh     mesh data for PointFrameContract (or None)
    hair_curves    {group_index: curve data} (or None)
    particle_pool  sequence of instance objects (or None)
    light_objects  {light name: object} (or None)
    camera_object  camera object (or None)
    prop_object    prop empty/object for attachment (or None)
    required       system names that MUST be present in both the
                   sample and the bindings; missing -> BindingError
    """
    pose_objects: dict = field(default_factory=dict)
    finger_bones: dict = field(default_factory=dict)
    ik_joints: dict = field(default_factory=dict)
    facial_object: object = None
    facial_parts: dict = None
    cloth_mesh: object = None
    hair_curves: dict = None
    particle_pool: object = None
    light_objects: dict = None
    camera_object: object = None
    prop_object: object = None
    required: tuple = ("pose", "hand", "camera")

    def validate(self, sample):
        missing = []
        checks = {
            "pose": sample.pose is not None and bool(self.pose_objects),
            "hand": sample.hand is not None and bool(self.finger_bones),
            "ik": bool(sample.ik) and bool(self.ik_joints),
            "facial": sample.facial is not None and (
                self.facial_object is not None
                or self.facial_parts is not None),
            "cloth": sample.cloth is not None
            and self.cloth_mesh is not None,
            "hair": sample.hair is not None
            and self.hair_curves is not None,
            "particles": sample.particles is not None
            and self.particle_pool is not None,
            "lighting": sample.lighting is not None
            and self.light_objects is not None,
            "camera": sample.camera is not None
            and self.camera_object is not None,
            "prop": self.prop_object is not None,
        }
        for name in self.required:
            if not checks.get(name, False):
                missing.append(name)
        if missing:
            raise BindingError(
                "missing required binding/system: %s "
                "(sample systems present: %s)"
                % (", ".join(missing),
                   ", ".join(k for k, v in checks.items() if v)))
        return True


def apply_ik_contract(joints, contract):
    """Set (root, mid, end) pivot locations from a solved chain.

    The pivots are the actual rig empties the limb meshes hang
    from, so moving them moves the rendered limb; the end pivot
    also receives the end-effector pitch/roll/yaw.
    """
    if len(joints) != 3:
        raise BindingError("ik binding %r needs (root, mid, end)"
                           % (contract.name,))
    root_obj, mid_obj, end_obj = joints
    for obj, point in ((root_obj, contract.root),
                       (mid_obj, contract.mid),
                       (end_obj, contract.end)):
        if obj is None:
            raise BindingError("ik binding %r has a None joint"
                               % (contract.name,))
        # Parented Blender pivots: contract points are world space,
        # so set matrix_world (location alone would be local).
        if getattr(obj, "parent", None) is not None:
            try:
                from mathutils import Matrix
                obj.matrix_world = Matrix.Translation(point)
                continue
            except ImportError:
                pass
        obj.location = point
    if hasattr(end_obj, "rotation_euler"):
        import math
        end_obj.rotation_euler = (
            math.radians(contract.pitch_deg),
            math.radians(contract.roll_deg),
            math.radians(contract.yaw_deg))
    return contract.name


def apply_shot_sample(sample, bindings, prop_transform=None,
                      keyframe=False):
    """Apply every system in ``sample`` through ``bindings``.

    Returns a report dict {system: applied-names/count} so tests
    and logs prove data actually flowed.  ``prop_transform`` is an
    optional Transform for the bound prop (attachment state is the
    performance's decision; this only applies it without jumps --
    the caller computes it from the hand target).
    """
    bindings.validate(sample)
    report = {}
    if sample.pose is not None:
        applied, _ = apply_pose_frame(bindings.pose_objects,
                                      sample.pose,
                                      keyframe=keyframe, strict=True)
        report["pose"] = applied
    if sample.ik:
        names = []
        for contract in sample.ik:
            joints = bindings.ik_joints.get(contract.name)
            if joints is None:
                raise BindingError(
                    "no ik_joints binding for %r (bound: %s)"
                    % (contract.name,
                       ", ".join(sorted(bindings.ik_joints))))
            names.append(apply_ik_contract(joints, contract))
        report["ik"] = tuple(names)
    if sample.hand is not None:
        applied, missing = apply_hand_grip(
            bindings.finger_bones, sample.hand, keyframe=keyframe,
            strict=True)
        report["hand"] = applied
    if sample.facial is not None and (
            bindings.facial_object is not None
            or bindings.facial_parts is not None):
        report["facial"] = apply_facial(
            bindings.facial_object, sample.facial,
            keyframe=keyframe, parts=bindings.facial_parts)
    if sample.cloth is not None and bindings.cloth_mesh is not None:
        report["cloth"] = apply_point_frame(bindings.cloth_mesh,
                                            sample.cloth)
    if sample.hair is not None and bindings.hair_curves is not None:
        report["hair"] = apply_hair_frame(bindings.hair_curves,
                                          sample.hair)
    if sample.particles is not None \
            and bindings.particle_pool is not None:
        report["particles"] = apply_particles(
            bindings.particle_pool, sample.particles,
            keyframe=keyframe)
    if sample.lighting is not None \
            and bindings.light_objects is not None:
        report["lighting"] = apply_lighting(
            bindings.light_objects, sample.lighting,
            keyframe=keyframe, strict=True)
    if sample.camera is not None \
            and bindings.camera_object is not None:
        apply_camera(bindings.camera_object, sample.camera,
                     keyframe=keyframe)
        report["camera"] = sample.camera.name
    if prop_transform is not None:
        if bindings.prop_object is None:
            raise BindingError("prop_transform given but no "
                               "prop_object binding")
        if not isinstance(prop_transform, Transform):
            raise TypeError("prop_transform must be a Transform")
        apply_transform(bindings.prop_object, prop_transform,
                        keyframe=keyframe)
        report["prop"] = prop_transform.name
    report["events"] = tuple(e.name for e in sample.events)
    report["frame"] = sample.frame
    report["time"] = sample.time
    return report

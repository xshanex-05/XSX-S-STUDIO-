"""Production-journey templates for XSX Studio.

Eight starting points -- 2D, frame-by-frame, 3D, mechanical,
product, cinematic, motion graphics and hybrid -- each built
through the public project API into a real, editable project:
scenes/canvas, characters and rigs where the journey needs them,
motions on a timeline, director shots, materials/lighting, audio
tracks, render/export specs.  ``create_template`` returns the
exact ``.xsx.json`` manifest dict (format/version/content_hash/
project) that ``Project.open`` reads and ``Project.save`` writes;
nothing is a picture of a project or a locked preset.

The production journey itself (stages, outputs, checks,
deliverables) travels inside ``project.metadata["template"]`` so
it survives save/open and stays editable, alongside an audio
workspace summary and, where relevant, a compositing stack
recipe.  ``delivery_manifest`` / ``delivery_report`` then check
real output files against the template's deliverables.

Honest limits: placeholder assets (cel frames, product mesh) are
registered by path but the files are the user's to supply -- the
delivery manifest reports them missing rather than pretending.
Templates set up the production; they do not make the film.
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Sequence, Union

from .audio_workspace import AudioWorkspace, WorkspaceClip, WorkspaceTrack
from .camera import Camera, Director, ShotSpec
from .compositing import (ColorCorrection, CompLayer, CompStack, Grade,
                          MaskSpec, get_render_profile)
from .errors import ValidationError, content_hash, positive, require_name
from .look import LightSpec, LightingRig, MaterialSpec
from .motion import (EventSpec, Key, Motion, Placement, ProceduralNode,
                     Timeline, TimelineLayer)
from .project import FORMAT, FORMAT_VERSION, Asset, Project
from .render import ExportSpec, RenderSpec
from .samples import sample_2d_motion_graphics, sample_3d_character, \
    sample_3d_mechanical_product
from .scene import Node, Scene, SceneGraph, Transform
from .specs import (ArtDirection, AudioSpec, AudioTrackSpec,
                    EnvironmentSpec, VFXSpec)
from .two_d import Canvas2D, CelSequence, Element2D


def _stage(stage_id: str, title: str, description: str,
           outputs: Sequence[str], checks: Sequence[str]) \
        -> dict[str, Any]:
    return {"id": stage_id, "title": title, "description": description,
            "outputs": list(outputs), "checks": list(checks),
            "status": "todo"}


def _journey(*stages: dict[str, Any]) -> list[dict[str, Any]]:
    return list(stages)


_COMMON_TAIL = (
    _stage("audio", "Audio", "Dialogue/music/effects on the audio "
           "timeline; mixdown and loudness check.",
           ["audio mixdown WAV"],
           ["no clipping", "true-peak approx under ceiling",
            "sync points within half a frame"]),
    _stage("composite_grade", "Composite and grade",
           "Layer passes, masks, colour correction and grade.",
           ["graded frames"],
           ["no black frames", "no duplicate frames"]),
    _stage("render_delivery", "Render and delivery",
           "Final-profile render, encode, ffprobe verification and "
           "delivery manifest.",
           ["master video", "delivery manifest"],
           ["ffprobe matches spec", "all required deliverables present"]),
)


@dataclass(frozen=True)
class TemplateInfo:
    id: str
    title: str
    description: str
    dimension: str
    project_types: tuple[str, ...]
    default_name: str
    journey: tuple[dict[str, Any], ...]
    deliverables: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "title": self.title,
                "description": self.description,
                "dimension": self.dimension,
                "project_types": list(self.project_types),
                "default_name": self.default_name,
                "journey": [dict(s) for s in self.journey],
                "deliverables": [dict(d) for d in self.deliverables]}


def _deliverables(master: str) -> tuple[dict[str, Any], ...]:
    return (
        {"role": "master_video", "path": master, "required": True},
        {"role": "project_file", "path": "project.xsx.json",
         "required": True},
        {"role": "audio_mixdown", "path": "export/mixdown.wav",
         "required": True},
        {"role": "thumbnail", "path": "export/thumbnail.png",
         "required": False},
        {"role": "frame_sequence", "path": "render", "required": False},
    )


TEMPLATES: dict[str, TemplateInfo] = {}


def _register(info: TemplateInfo) -> None:
    TEMPLATES[info.id] = info


_register(TemplateInfo(
    id="2d", title="2D rigged animation",
    description="Vector elements with a parented character rig, "
                "timeline motion and dialogue/music tracks.",
    dimension="2d", project_types=("2d_rigged", "2d_vector"),
    default_name="2D Animation",
    journey=tuple(_journey(
        _stage("idea_script", "Idea and script", "Beat sheet and "
               "dialogue lines with timings.", ["script"],
               ["every line has a timing"]),
        _stage("design_rig", "Design and rig", "Character/background "
               "elements, pivots and parents.", ["canvas elements"],
               ["pivots at joints", "no orphan parents"]),
        _stage("animation", "Animation", "Keyframed motion on the "
               "timeline, secondary procedural motion.",
               ["timeline"], ["sampled pose reads at phone size"]),
        *_COMMON_TAIL)),
    deliverables=_deliverables("export/2d_animation.mp4")))

_register(TemplateInfo(
    id="frame", title="Frame-by-frame animation",
    description="Cel sequences on twos over a painted background, "
                "pose-rate timing and holds.",
    dimension="2d", project_types=("2d_frame_by_frame",),
    default_name="Frame-by-Frame Animation",
    journey=tuple(_journey(
        _stage("idea_script", "Idea and script", "Action beats and "
               "exposure plan (ones/twos/holds).", ["exposure sheet"],
               ["holds planned, not accidental"]),
        _stage("rough_cels", "Rough cels", "Drawn poses registered "
               "as cel assets in sequence order.", ["cel assets"],
               ["every cel asset present", "sequence order checked"]),
        _stage("cleanup_color", "Cleanup and colour", "Clean line, "
               "flat colour, background plate.", ["coloured cels"],
               ["registration does not drift"]),
        *_COMMON_TAIL)),
    deliverables=_deliverables("export/frame_animation.mp4")))

_register(TemplateInfo(
    id="3d", title="3D character animation",
    description="Rigged character, animation graph, layered "
                "timeline, director shots, materials and lighting.",
    dimension="3d", project_types=("3d_stylized", "human", "scene"),
    default_name="3D Character Animation",
    journey=tuple(_journey(
        _stage("idea_script", "Idea and script", "Story beats and "
               "dialogue.", ["script"], ["beats timed"]),
        _stage("asset_rig", "Assets and rig", "Character, rig, "
               "materials, set.", ["scene", "rig"],
               ["rig limits sane", "materials assigned"]),
        _stage("layout_camera", "Layout and camera", "Director "
               "shots, lens and blocking.", ["shot list"],
               ["continuity report clean"]),
        _stage("animation", "Animation", "Performance keys, graph "
               "states, secondary motion.", ["timeline"],
               ["contacts do not slide"]),
        *_COMMON_TAIL)),
    deliverables=_deliverables("export/3d_animation.mp4")))

_register(TemplateInfo(
    id="mechanical", title="Mechanical animation",
    description="Articulated machine rig, product node, physics "
                "body and studio lighting.",
    dimension="3d", project_types=("mechanical", "product", "sci_fi"),
    default_name="Mechanical Animation",
    journey=tuple(_journey(
        _stage("mechanism_design", "Mechanism design", "Joints, "
               "ranges and the motion cycle.", ["rig spec"],
               ["joint limits match the mechanism"]),
        _stage("asset_rig", "Assets and rig", "Machine parts, "
               "mechanical rig, materials.", ["scene", "rig"],
               ["parts parented to the right joints"]),
        _stage("animation", "Animation", "Cycle keys with easing "
               "that respects mass.", ["timeline"],
               ["no interpenetration at extremes"]),
        _stage("physics_check", "Physics check", "Bake manifest for "
               "the product body.", ["bake manifest"],
               ["bake status fresh before final render"]),
        *_COMMON_TAIL)),
    deliverables=_deliverables("export/mechanical.mp4")))

_register(TemplateInfo(
    id="product", title="Product film",
    description="Turntable product presentation: pedestal, hero "
                "product, dolly shots and product lighting.",
    dimension="3d", project_types=("product", "scene"),
    default_name="Product Film",
    journey=tuple(_journey(
        _stage("product_brief", "Product brief", "Hero angles, "
               "features to show, brand constraints.", ["brief"],
               ["every feature has a shot"]),
        _stage("asset_lighting", "Asset and lighting", "Product "
               "mesh, materials, softbox rig.", ["scene"],
               ["no blown highlights on the hero surface"]),
        _stage("turntable_camera", "Turntable and camera",
               "Rotation cycle plus dolly-in detail shot.",
               ["timeline", "shot list"], ["loop point is seamless"]),
        *_COMMON_TAIL)),
    deliverables=_deliverables("export/product.mp4")))

_register(TemplateInfo(
    id="cinematic", title="Cinematic short",
    description="Multi-shot 3D short: exterior set, three-shot "
                "director list, dialogue/ambience/music, film grade.",
    dimension="3d", project_types=("3d_stylized", "scene",
                                   "multi_character"),
    default_name="Cinematic Short",
    journey=tuple(_journey(
        _stage("script_storyboard", "Script and storyboard",
               "Scenes, shots and dialogue timed.", ["storyboard"],
               ["shot list covers the script"]),
        _stage("asset_rig", "Assets and rig", "Cast, set, materials.",
               ["scene", "rig"], ["scale consistent across shots"]),
        _stage("layout_camera", "Layout and camera", "Blocking, "
               "180-degree line, lens choices.", ["shot list"],
               ["continuity report clean"]),
        _stage("animation", "Animation", "Performance per shot.",
               ["timeline"], ["eyelines match between cuts"]),
        *_COMMON_TAIL)),
    deliverables=_deliverables("export/cinematic.mp4")))

_register(TemplateInfo(
    id="motion", title="Motion graphics",
    description="Vector ident/title sequence: animated badge, bar "
                "and type with a music sting track.",
    dimension="2d", project_types=("2d_vector", "motion_graphics"),
    default_name="Motion Graphics",
    journey=tuple(_journey(
        _stage("concept", "Concept", "Message, duration, brand "
               "palette and type.", ["concept note"],
               ["readable at phone size"]),
        _stage("design", "Design", "Elements, layout, hierarchy.",
               ["canvas elements"], ["one focal point"]),
        _stage("animation", "Animation", "Entrances, holds and "
               "exit timed to the sting.", ["timeline"],
               ["final hold is long enough to read"]),
        *_COMMON_TAIL)),
    deliverables=_deliverables("export/motion_graphics.mp4")))

_register(TemplateInfo(
    id="hybrid", title="Hybrid 2D + 3D",
    description="3D character scene with a 2D overlay canvas "
                "(title/lower-third) composited over the render.",
    dimension="hybrid", project_types=("mixed_media", "3d_stylized",
                                       "2d_vector"),
    default_name="Hybrid Production",
    journey=tuple(_journey(
        _stage("idea_script", "Idea and script", "What is 3D, what "
               "is 2D, and why.", ["script"],
               ["2D/3D split decided per shot"]),
        _stage("asset_rig", "Assets and rig", "3D cast/set plus 2D "
               "overlay elements.", ["scene", "canvas"],
               ["overlay safe areas respected"]),
        _stage("animation", "Animation", "3D performance and 2D "
               "overlay timing on one timeline.", ["timeline"],
               ["overlay hits land on the action"]),
        *_COMMON_TAIL)),
    deliverables=_deliverables("export/hybrid.mp4")))

ALIASES = {
    "2d_vector": "2d", "2d_rigged": "2d", "rigged_2d": "2d",
    "frame_by_frame": "frame", "frame-by-frame": "frame",
    "cel": "frame", "3d_character": "3d", "character": "3d",
    "machine": "mechanical", "robot": "mechanical",
    "product_film": "product", "turntable": "product",
    "film": "cinematic", "short_film": "cinematic",
    "motion_graphics": "motion", "ident": "motion",
    "mixed_media": "hybrid", "2d_3d": "hybrid",
}


def resolve_template_id(template: str) -> str:
    key = require_name(template, "template").lower()
    key = ALIASES.get(key, key)
    if key not in TEMPLATES:
        raise ValidationError(
            f"unknown template {template!r}; known: {sorted(TEMPLATES)} "
            f"(aliases: {sorted(ALIASES)})")
    return key


def list_templates() -> list[dict[str, Any]]:
    """Catalog of the eight production journeys."""
    return [TEMPLATES[key].to_dict() for key in
            ("2d", "frame", "3d", "mechanical", "product", "cinematic",
             "motion", "hybrid")]


def get_template_info(template: str) -> TemplateInfo:
    return TEMPLATES[resolve_template_id(template)]


# --------------------------------------------------------------- builders
def _audio_tracks(*kinds: str) -> AudioSpec:
    names = {"music": "music", "dialogue": "dialogue",
             "effects": "effects", "ambience": "ambience"}
    return AudioSpec(tracks=[AudioTrackSpec(id=names[kind], kind=kind)
                             for kind in kinds])


def _build_2d() -> Project:
    canvas = Canvas2D(
        width=1920, height=1080, background=(0.08, 0.10, 0.16),
        elements=[
            Element2D(id="ground", kind="rect", x=0, y=860, width=1920,
                       height=220, fill=(0.12, 0.20, 0.14), z=0),
            Element2D(id="body", kind="rect", x=860, y=520, width=200,
                       height=300, corner_radius=60,
                       fill=(0.20, 0.45, 0.90), z=2,
                       bindings={"y": "body.y"}),
            Element2D(id="head", kind="circle", x=890, y=340, width=140,
                       height=140, fill=(0.95, 0.80, 0.65),
                       parent_id="body", z=3,
                       bindings={"rotation_deg": "head.tilt"}),
            Element2D(id="arm", kind="rect", x=1040, y=560, width=60,
                       height=220, corner_radius=30,
                       fill=(0.20, 0.45, 0.90), parent_id="body", z=1,
                       pivot=(0.5, 0.1),
                       bindings={"rotation_deg": "arm.swing"}),
            Element2D(id="title", kind="text", x=660, y=120, width=600,
                       height=80, text="TITLE", font_size=72,
                       fill=(0.95, 0.95, 0.97), z=4,
                       bindings={"opacity": "title.opacity"}),
        ])
    performance = Motion(
        name="performance", duration=4.0,
        tracks={
            "body.y": [Key(0.0, 520.0), Key(1.0, 500.0, "ease_in_out"),
                       Key(2.0, 520.0), Key(4.0, 520.0)],
            "head.tilt": [Key(0.0, 0.0), Key(1.5, -8.0, "ease_in_out"),
                          Key(3.0, 6.0), Key(4.0, 0.0)],
            "arm.swing": [Key(0.0, 0.0), Key(1.0, -70.0, "ease_out"),
                          Key(1.6, -40.0), Key(2.2, -70.0),
                          Key(3.2, 0.0), Key(4.0, 0.0)],
            "title.opacity": [Key(0.0, 0.0, "linear"), Key(0.8, 1.0),
                              Key(4.0, 1.0)],
        },
        events=[EventSpec(1.0, "wave_peak")])
    timeline = Timeline(duration=4.0, fps=24.0, layers=[
        TimelineLayer(name="base", placements=[
            Placement(id="performance_main", motion="performance",
                      start=0.0)]),
        TimelineLayer(name="secondary", procedural=[
            ProceduralNode(id="body_breathe", channel="body.y",
                           kind="sine", amplitude=2.0, frequency=0.5,
                           mode="additive")]),
    ])
    return Project(
        name="2D Animation", idea="Rigged 2D character greets the viewer",
        dimension="2d", project_types=("2d_rigged", "2d_vector"),
        fps=24.0, duration=4.0,
        art_direction=ArtDirection(style="flat vector character",
                                   tags=("flat_vector", "cartoon")),
        canvas=canvas, motions=[performance], timeline=timeline,
        audio=_audio_tracks("dialogue", "music", "effects"),
        render_spec=RenderSpec(width=1920, height=1080, fps=24.0,
                               engine="vector2d"),
        export_spec=ExportSpec(output_path="export/2d_animation.mp4"),
        backend="vector2d")


def _build_frame() -> Project:
    cel_ids = tuple(f"cel_{i:03d}" for i in range(1, 25))
    assets = [Asset(id=cel_id, kind="image",
                    path=f"assets/cels/{cel_id}.png")
              for cel_id in cel_ids]
    assets.append(Asset(id="background_plate", kind="image",
                        path="assets/background.png"))
    canvas = Canvas2D(
        width=1920, height=1080, background=(0.92, 0.90, 0.84),
        elements=[
            Element2D(id="background", kind="image", x=0, y=0,
                       width=1920, height=1080,
                       asset_id="background_plate", z=0),
        ],
        cels=[CelSequence(id="hero_action", asset_ids=cel_ids,
                          pose_fps=12.0, hold=2, loop=False,
                          x=560, y=140, width=800, height=800)])
    timing = Motion(name="timing", duration=4.0, tracks={
        "camera.push": [Key(0.0, 1.0, "linear"), Key(4.0, 1.08)]},
        events=[EventSpec(0.0, "action_start"),
                EventSpec(2.0, "action_peak")])
    timeline = Timeline(duration=4.0, fps=24.0, layers=[
        TimelineLayer(name="base", placements=[
            Placement(id="timing_main", motion="timing", start=0.0)])])
    return Project(
        name="Frame-by-Frame Animation",
        idea="Hand-drawn action on twos over a painted background",
        dimension="2d", project_types=("2d_frame_by_frame",),
        fps=24.0, duration=4.0,
        art_direction=ArtDirection(style="hand-drawn cel",
                                   tags=("handmade", "cel")),
        assets=assets, canvas=canvas, motions=[timing],
        timeline=timeline,
        audio=_audio_tracks("dialogue", "music", "effects"),
        render_spec=RenderSpec(width=1920, height=1080, fps=24.0,
                               engine="vector2d", stop_motion_pose_fps=12.0),
        export_spec=ExportSpec(output_path="export/frame_animation.mp4"),
        backend="vector2d")


def _build_3d() -> Project:
    project = sample_3d_character()
    project.audio = _audio_tracks("dialogue", "music", "ambience")
    project.export_spec = ExportSpec(output_path="export/3d_animation.mp4")
    return project


def _build_mechanical() -> Project:
    project = sample_3d_mechanical_product()
    project.name = "Mechanical Animation"
    project.audio = _audio_tracks("effects", "music")
    project.export_spec = ExportSpec(output_path="export/mechanical.mp4")
    return project


def _build_product() -> Project:
    turntable = Motion(name="turntable", duration=6.0, tracks={
        "product.yaw": [Key(0.0, 0.0, "linear"), Key(6.0, 360.0)],
        "product.lift": [Key(0.0, 0.0), Key(3.0, 0.06, "ease_in_out"),
                         Key(6.0, 0.0)]},
        events=[EventSpec(3.0, "hero_angle")])
    timeline = Timeline(duration=6.0, fps=24.0, layers=[
        TimelineLayer(name="base", placements=[
            Placement(id="turntable_main", motion="turntable",
                      start=0.0)])])
    scene = Scene(name="showroom", camera_id="cam_product", duration=6.0,
                  graph=SceneGraph([
                      Node(id="set", kind="group"),
                      Node(id="pedestal", kind="mesh", parent_id="set",
                           material_id="pedestal_mat",
                           transform=Transform(location=(0, 0, 0.05))),
                      Node(id="product_node", kind="prop", parent_id="set",
                           material_id="product_mat",
                           asset_id="product_mesh",
                           transform=Transform(location=(0, 0, 0.35))),
                  ]))
    director = Director(duration=6.0, shots=[
        ShotSpec(id="hero", start=0.0, end=3.0, subject="product_node",
                 purpose="establish the product", scale="medium",
                 camera_id="cam_product", scene_id="showroom",
                 cam_start=(2.4, -3.4, 1.5), cam_end=(2.0, -3.0, 1.4),
                 target=(0, 0, 0.5), lens_mm=85.0,
                 action_phase=(0.0, 0.5)),
        ShotSpec(id="detail", start=3.0, end=6.0, subject="product_node",
                 purpose="feature detail", scale="close_up",
                 camera_id="cam_product", scene_id="showroom",
                 cam_start=(1.1, -1.6, 0.9), cam_end=(0.9, -1.3, 0.85),
                 target=(0, 0, 0.45), lens_mm=100.0,
                 action_phase=(0.5, 1.0)),
    ])
    return Project(
        name="Product Film", idea="Turntable product presentation",
        dimension="3d", project_types=("product", "scene"),
        fps=24.0, duration=6.0,
        art_direction=ArtDirection(style="clean product studio",
                                   tags=("photoreal", "graphic")),
        environment=EnvironmentSpec(name="showroom", kind="studio"),
        assets=[Asset(id="product_mesh", kind="mesh",
                      path="assets/product.glb")],
        scenes=[scene], motions=[turntable], timeline=timeline,
        cameras=[Camera(name="cam_product", position=(2.2, -3.2, 1.4),
                        target=(0, 0, 0.5), lens_mm=85.0)],
        director=director,
        materials=[MaterialSpec(name="pedestal_mat", family="stone",
                                overrides={"roughness": 0.35}),
                   MaterialSpec(name="product_mat", family="metal",
                                overrides={"roughness": 0.22})],
        lighting=LightingRig(name="product", lights=[
            LightSpec(name="softbox", kind="area", position=(2, -2, 3),
                      intensity=600.0, radius=0.6),
            LightSpec(name="edge", kind="spot", position=(-2.5, 1.5, 2),
                      intensity=300.0)]),
        audio=_audio_tracks("music", "effects"),
        render_spec=RenderSpec(width=1920, height=1080, fps=24.0,
                               engine="cycles", samples=128),
        export_spec=ExportSpec(output_path="export/product.mp4"),
        backend="blender")


def _build_cinematic() -> Project:
    project = sample_3d_character()
    project.name = "Cinematic Short"
    project.idea = "A short multi-shot scene with dialogue and grade"
    project.duration = 6.0
    project.environment = EnvironmentSpec(
        name="street", kind="exterior", time_of_day="dusk",
        weather="clear", description="Quiet street at dusk")
    project.director = Director(duration=6.0, shots=[
        ShotSpec(id="establishing", start=0.0, end=2.0, subject="hero",
                 purpose="establish place and mood", scale="wide",
                 camera_id="cam_main", scene_id="stage",
                 cam_start=(0.0, -9.0, 2.4), cam_end=(0.0, -8.0, 2.2),
                 target=(0, 0, 1.0), lens_mm=28.0,
                 action_phase=(0.0, 0.33)),
        ShotSpec(id="medium", start=2.0, end=4.5, subject="hero",
                 purpose="the greeting", scale="medium",
                 camera_id="cam_main", scene_id="stage",
                 cam_start=(1.4, -3.6, 1.6), cam_end=(1.1, -3.1, 1.55),
                 target=(0, 0, 1.2), lens_mm=50.0,
                 action_phase=(0.33, 0.75)),
        ShotSpec(id="close", start=4.5, end=6.0, subject="hero",
                 purpose="reaction", scale="close_up",
                 camera_id="cam_main", scene_id="stage",
                 cam_start=(0.6, -1.8, 1.55), cam_end=(0.5, -1.6, 1.5),
                 target=(0, 0, 1.35), lens_mm=85.0,
                 action_phase=(0.75, 1.0)),
    ])
    project.timeline.duration = 6.0
    project.scenes[0].duration = 6.0
    project.audio = _audio_tracks("dialogue", "ambience", "music",
                                  "effects")
    project.vfx = [VFXSpec(id="dust", kind="particles",
                           emitter_node_id="floor", intensity=0.25,
                           seed=5, parameters={"count": 250})]
    project.render_spec = RenderSpec(width=1920, height=1080, fps=24.0,
                                     engine="cycles", samples=128,
                                     motion_blur=0.5)
    project.export_spec = ExportSpec(output_path="export/cinematic.mp4")
    project.art_direction = ArtDirection(
        style="dusk cinematic", tags=("stylized",), mood="quiet, warm")
    project.validate()
    return project


def _build_motion() -> Project:
    project = sample_2d_motion_graphics()
    project.name = "Motion Graphics"
    project.audio = _audio_tracks("music", "effects")
    project.export_spec = ExportSpec(
        output_path="export/motion_graphics.mp4")
    return project


def _build_hybrid() -> Project:
    project = sample_3d_character()
    project.name = "Hybrid Production"
    project.idea = "3D performance with a 2D title overlay"
    project.dimension = "hybrid"
    project.project_types = ("mixed_media", "3d_stylized", "2d_vector")
    project.canvas = Canvas2D(
        width=1080, height=1350, background=None,
        elements=[
            Element2D(id="lower_third", kind="rect", x=60, y=1120,
                       width=620, height=110, corner_radius=18,
                       fill=(0.05, 0.06, 0.10), opacity=0.85, z=1,
                       bindings={"x": "lower_third.x",
                                 "opacity": "lower_third.opacity"}),
            Element2D(id="caption", kind="text", x=95, y=1145,
                       width=560, height=60, text="CAPTION",
                       font_size=44, fill=(0.95, 0.95, 0.97), z=2,
                       bindings={"opacity": "lower_third.opacity"}),
        ])
    overlay = Motion(name="overlay", duration=4.0, tracks={
        "lower_third.x": [Key(0.0, -680.0, "ease_out"), Key(0.7, 60.0),
                          Key(4.0, 60.0)],
        "lower_third.opacity": [Key(0.0, 0.0, "linear"), Key(0.7, 1.0),
                                Key(3.4, 1.0), Key(4.0, 0.0)]})
    project.motions.append(overlay)
    project.timeline.layers.append(TimelineLayer(name="overlay_2d",
        placements=[Placement(id="overlay_main", motion="overlay",
                              start=0.0)]))
    project.audio = _audio_tracks("dialogue", "music", "effects")
    project.export_spec = ExportSpec(output_path="export/hybrid.mp4")
    project.validate()
    return project


_BUILDERS: dict[str, Callable[[], Project]] = {
    "2d": _build_2d, "frame": _build_frame, "3d": _build_3d,
    "mechanical": _build_mechanical, "product": _build_product,
    "cinematic": _build_cinematic, "motion": _build_motion,
    "hybrid": _build_hybrid,
}


def _audio_workspace_summary(project: Project) -> dict[str, Any]:
    """Sample-domain mirror of the template's audio tracks, with a
    placeholder clip per track so the workspace opens ready to
    trim/gain/automate once real sources are imported.  Clip
    sources are the track ids until then -- stated, not hidden."""
    rate = project.audio.sample_rate
    tracks = []
    for track in project.audio.tracks:
        clips = [WorkspaceClip.from_seconds(
            f"{track.id}_placeholder", track.id, rate, start=0.0,
            duration=project.duration,
            fade_in=min(0.05, project.duration / 8.0),
            fade_out=min(0.25, project.duration / 4.0))]
        tracks.append(WorkspaceTrack(id=track.id, kind=track.kind,
                                     clips=clips))
    workspace = AudioWorkspace(
        sample_rate=rate, tracks=tracks,
        duration_samples=int(round(project.duration * rate)),
        fps=project.fps)
    workspace.add_sync_point("first_frame", 0, frame=1,
                             note="picture start")
    summary = workspace.to_dict()
    summary["placeholder_sources"] = True
    return summary


def _comp_summary(project: Project, template_id: str) -> dict[str, Any]:
    width, height = project.render_spec.width, project.render_spec.height
    grade = Grade(
        name=f"{template_id}_grade",
        correction=ColorCorrection(
            contrast=1.05, saturation=1.05,
            temperature=0.15 if template_id == "cinematic" else 0.0),
        bloom_intensity=0.25 if template_id in ("cinematic", "product")
        else 0.0,
        bloom_threshold=0.85, bloom_radius=6,
        vignette_strength=0.3 if template_id == "cinematic" else 0.12)
    layers = [CompLayer(id="render_pass", source="render/frame_%04d.png")]
    if template_id == "hybrid":
        layers.append(CompLayer(
            id="overlay_2d", source="overlay/frame_%04d.png",
            mask_spec=MaskSpec(kind="alpha")))
    if template_id in ("cinematic", "product"):
        layers.append(CompLayer(
            id="glow", source="render/frame_%04d.png",
            blend_mode="screen", opacity=0.25,
            mask_spec=MaskSpec(kind="luminance", threshold=0.7,
                               feather=4)))
    stack = CompStack(width=width, height=height, layers=layers,
                      grade=grade)
    return stack.to_dict()


def _apply_overrides(project: Project, *, name: Optional[str],
                     idea: Optional[str], width: Optional[int],
                     height: Optional[int], fps: Optional[float],
                     duration: Optional[float],
                     style: Optional[str]) -> None:
    if name is not None:
        project.name = require_name(name, "project name")
    if idea is not None:
        project.idea = idea
    if style is not None:
        project.art_direction.style = require_name(style, "style")
    if fps is not None:
        project.fps = positive(fps, "fps")
        project.render_spec.fps = project.fps
        project.timeline.fps = project.fps
    if duration is not None:
        new_duration = positive(duration, "duration")
        scale = new_duration / project.duration
        project.duration = new_duration
        project.timeline.duration = new_duration
        project.motions = [motion.retimed(1.0 / scale)
                           for motion in project.motions]
        for layer in project.timeline.layers:
            for placement in layer.placements:
                placement.start *= scale
                placement.offset *= scale
                placement.blend_in *= scale
                placement.blend_out *= scale
                if placement.end is not None:
                    placement.end *= scale
                if placement.remap is not None:
                    placement.remap = tuple(
                        (a * scale, b * scale)
                        for a, b in placement.remap)
        for scene in project.scenes:
            scene.duration *= scale
        if project.director.shots:
            project.director.duration = new_duration
            for shot in project.director.shots:
                shot.start *= scale
                shot.end *= scale
    if width is not None or height is not None:
        new_width = width if width is not None \
            else project.render_spec.width
        new_height = height if height is not None \
            else project.render_spec.height
        for label, value in (("width", new_width), ("height", new_height)):
            if isinstance(value, bool) or not isinstance(value, int) \
                    or value <= 0:
                raise ValidationError(f"{label} must be a positive int")
        if project.canvas is not None:
            x_scale = new_width / project.canvas.width
            y_scale = new_height / project.canvas.height
            for element in project.canvas.elements:
                element.x *= x_scale
                element.width *= x_scale
                element.y *= y_scale
                element.height *= y_scale
            for cel in project.canvas.cels:
                cel.x *= x_scale
                cel.width *= x_scale
                cel.y *= y_scale
                cel.height *= y_scale
            project.canvas.width = new_width
            project.canvas.height = new_height
        project.render_spec.width = new_width
        project.render_spec.height = new_height
    project.validate()


def create_template_project(template: str = "3d",
                            name: Optional[str] = None,
                            idea: Optional[str] = None,
                            width: Optional[int] = None,
                            height: Optional[int] = None,
                            fps: Optional[float] = None,
                            duration: Optional[float] = None,
                            style: Optional[str] = None) -> Project:
    """Build a template as an editable Project object.

    Overrides rename/retime/resize coherently (director shots and
    scene durations scale with duration; canvas elements scale
    with resolution).  Journey metadata is attached under
    ``project.metadata["template"]``."""
    template_id = resolve_template_id(template)
    info = TEMPLATES[template_id]
    project = _BUILDERS[template_id]()
    _apply_overrides(project, name=name, idea=idea, width=width,
                     height=height, fps=fps, duration=duration,
                     style=style)
    project.metadata["template"] = {
        "id": template_id, "title": info.title,
        "description": info.description,
        "journey": [dict(stage) for stage in info.journey],
        "deliverables": [dict(d) for d in info.deliverables],
        "render_profile": "final",
        "placeholder_assets": [a.id for a in project.assets],
        "notes": "Editable starting point. Placeholder asset files "
                 "are registered by path and must be supplied; "
                 "audio workspace clip sources are placeholders "
                 "until real sources are imported.",
    }
    project.metadata["audio_workspace"] = _audio_workspace_summary(project)
    project.metadata["compositing"] = _comp_summary(project, template_id)
    project.validate()
    return project


def create_template(template: str = "3d", **overrides: Any) \
        -> dict[str, Any]:
    """A template as a real ``.xsx.json`` manifest dict:
    ``{format, version, content_hash, project}`` -- exactly what
    Project.save writes and Project.open verifies.  Edit
    ``manifest["project"]`` freely, then rebuild with
    Project.from_dict (the content hash is recomputed on save)."""
    return create_template_project(template, **overrides).manifest()


def write_template(path: Union[str, Path], template: str = "3d",
                   **overrides: Any) -> Path:
    """Create a template and save it (project directory or
    ``.xsx.json`` file).  Returns the manifest path."""
    project = create_template_project(template, **overrides)
    return project.save(path)


def project_from_template_dict(data: Mapping[str, Any]) -> Project:
    """Rebuild a Project from a template manifest dict (hash
    verified) or a bare project dict."""
    if data.get("format") == FORMAT:
        if data.get("version") != FORMAT_VERSION:
            raise ValidationError(
                f"unsupported project format version "
                f"{data.get('version')!r}")
        project_data = data.get("project")
        if not isinstance(project_data, dict):
            raise ValidationError("manifest has no project object")
        if data.get("content_hash") != content_hash(project_data):
            raise ValidationError(
                "template manifest content hash mismatch; the dict "
                "was edited outside the studio (rebuild the hash by "
                "loading the project dict and saving)")
        return Project.from_dict(project_data)
    return Project.from_dict(dict(data))


# --------------------------------------------------------------- delivery
def _coerce_project(source: Union[Project, Mapping[str, Any],
                                  str, Path]) -> Project:
    if isinstance(source, Project):
        return source
    if isinstance(source, Mapping):
        return project_from_template_dict(source)
    return Project.open(source)


def delivery_manifest(
        source: Union[Project, Mapping[str, Any], str, Path],
        outputs: Optional[Sequence[Union[str, Mapping[str, Any]]]] = None,
        root: Optional[Union[str, Path]] = None,
        profile: str = "final") -> dict[str, Any]:
    """Check deliverable files against the project's template.

    ``outputs`` entries are paths or ``{role, path, required}``
    dicts; with none given, the template's deliverables are used.
    Paths resolve against ``root`` (default: the project root, or
    the current directory for an unsaved project -- stated in the
    manifest).  ``ready`` requires every required output present
    and, when a root is known, no missing registered assets."""
    project = _coerce_project(source)
    tier = get_render_profile(profile)
    template_meta = project.metadata.get("template", {})
    if outputs is None:
        entries = [dict(d) for d in template_meta.get("deliverables", [])]
        if not entries:
            entries = [dict(d) for d in _deliverables(
                project.export_spec.output_path)]
    else:
        entries = []
        for entry in outputs:
            if isinstance(entry, Mapping):
                entries.append({"role": entry.get("role", "output"),
                                "path": require_name(entry.get("path"),
                                                     "output path"),
                                "required": bool(entry.get("required",
                                                           True))})
            else:
                entries.append({"role": "output",
                                "path": require_name(str(entry),
                                                     "output path"),
                                "required": True})
    base = Path(root) if root is not None else project.root
    base_note = ("explicit root" if root is not None else
                 "project root" if base is not None else
                 "current directory (project not saved)")
    base = base if base is not None else Path(".")
    files = []
    for entry in entries:
        path = Path(entry["path"])
        resolved = path if path.is_absolute() else base / path
        exists = resolved.exists()
        record = {"role": entry["role"], "path": entry["path"],
                  "required": entry["required"], "exists": exists,
                  "kind": ("directory" if resolved.is_dir()
                           else "file" if resolved.is_file() else None),
                  "size": None, "sha256": None, "file_count": None}
        if resolved.is_file():
            data = resolved.read_bytes()
            record["size"] = len(data)
            record["sha256"] = hashlib.sha256(data).hexdigest()
        elif resolved.is_dir():
            record["file_count"] = sum(
                1 for child in resolved.rglob("*") if child.is_file())
        files.append(record)
    missing_assets: Optional[list[str]] = None
    if project.root is not None or root is not None:
        missing_assets = [a.id for a in project.missing_assets(base)]
    checks = [
        {"name": "project_valid", "ok": True,
         "detail": "project cross-references validate"},
        {"name": "required_outputs_present",
         "ok": all(f["exists"] for f in files if f["required"]),
         "detail": ", ".join(f["path"] for f in files
                             if f["required"] and not f["exists"])
                   or "all required outputs exist"},
        {"name": "registered_assets_present",
         "ok": missing_assets == [] if missing_assets is not None
               else None,
         "detail": ("not checked (no project root)" if
                    missing_assets is None else
                    ", ".join(missing_assets) or "all assets present")},
        {"name": "audio_tracks", "ok": bool(project.audio.tracks),
         "detail": f"{len(project.audio.tracks)} track(s): "
                   + ", ".join(t.id for t in project.audio.tracks)},
        {"name": "render_profile", "ok": True,
         "detail": f"{tier.name}: scale {tier.scale}, "
                   f"{tier.samples} samples, crf {tier.crf}"},
    ]
    ready = all(check["ok"] for check in checks
                if check["ok"] is not None)
    return {
        "format": "xsx-delivery-manifest", "version": 1,
        "project": project.name,
        "project_content_hash": project.content_hash(),
        "template": template_meta.get("id"),
        "dimension": project.dimension,
        "project_types": list(project.project_types),
        "fps": project.fps, "duration": project.duration,
        "resolution": [project.render_spec.width,
                       project.render_spec.height],
        "render_profile": tier.to_dict(),
        "export_path": project.export_spec.output_path,
        "root": str(base), "root_source": base_note,
        "deliverables": files,
        "missing_assets": missing_assets,
        "journey": template_meta.get("journey", []),
        "checks": checks, "ready": ready,
    }


def delivery_report(
        source: Union[Project, Mapping[str, Any], str, Path],
        outputs: Optional[Sequence[Union[str, Mapping[str, Any]]]] = None,
        root: Optional[Union[str, Path]] = None,
        profile: str = "final") -> str:
    """Human-readable delivery report (Markdown).  Accepts a
    project/template dict/path, or a delivery manifest dict."""
    if isinstance(source, Mapping) and \
            source.get("format") == "xsx-delivery-manifest":
        manifest = dict(source)
    else:
        manifest = delivery_manifest(source, outputs=outputs, root=root,
                                     profile=profile)
    lines = [
        f"# Delivery report: {manifest['project']}",
        "",
        f"- Template: {manifest['template'] or 'none'} "
        f"({manifest['dimension']}, "
        f"{', '.join(manifest['project_types']) or 'no types'})",
        f"- Format: {manifest['resolution'][0]}x"
        f"{manifest['resolution'][1]} at {manifest['fps']} fps, "
        f"{manifest['duration']}s",
        f"- Render profile: {manifest['render_profile']['name']} "
        f"({manifest['render_profile']['samples']} samples, "
        f"crf {manifest['render_profile']['crf']})",
        f"- Export: {manifest['export_path']}",
        f"- Ready: {'YES' if manifest['ready'] else 'NO'}",
        "",
        "## Deliverables",
        "",
    ]
    for entry in manifest["deliverables"]:
        state = "present" if entry["exists"] else "MISSING"
        requirement = "required" if entry["required"] else "optional"
        detail = ""
        if entry["size"] is not None:
            detail = f", {entry['size']} bytes, sha256 {entry['sha256'][:12]}"
        elif entry["file_count"] is not None:
            detail = f", {entry['file_count']} file(s)"
        lines.append(f"- [{state}] {entry['role']}: {entry['path']} "
                     f"({requirement}{detail})")
    lines += ["", "## Checks", ""]
    for check in manifest["checks"]:
        mark = "PASS" if check["ok"] else \
            "UNKNOWN" if check["ok"] is None else "FAIL"
        lines.append(f"- [{mark}] {check['name']}: {check['detail']}")
    if manifest.get("journey"):
        lines += ["", "## Production journey", ""]
        for stage in manifest["journey"]:
            lines.append(f"- {stage['title']} "
                         f"({stage.get('status', 'todo')}): "
                         f"{stage['description']}")
    lines.append("")
    return "\n".join(lines)


def write_delivery_manifest(path: Union[str, Path],
                            source: Union[Project, Mapping[str, Any],
                                          str, Path],
                            **kwargs: Any) -> Path:
    """Write the delivery manifest as deterministic JSON."""
    manifest = delivery_manifest(source, **kwargs)
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    tmp.write_text(json.dumps(manifest, sort_keys=True, indent=2,
                              ensure_ascii=False, allow_nan=False) + "\n",
                   encoding="utf-8")
    os.replace(tmp, out)
    return out


__all__ = [
    "TemplateInfo", "TEMPLATES", "ALIASES", "resolve_template_id",
    "list_templates", "get_template_info", "create_template_project",
    "create_template", "write_template", "project_from_template_dict",
    "delivery_manifest", "delivery_report", "write_delivery_manifest",
]

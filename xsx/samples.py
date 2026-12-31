"""Sample project builders.

Every sample is built exclusively through the public XSX API (the
same classes a user or UI drives) — no hardcoded manifests, no
private shortcuts.  The four samples are materially different
productions proving one studio serves all of them without core
changes: 2D motion graphics, a 3D character performance, a
mechanical/product piece, and a quadruped creature scene.
"""
from __future__ import annotations

from .camera import Camera, Director, ShotSpec
from .deform import DeformerSpec, SkinWeights
from .look import LightSpec, LightingRig, MaterialSpec
from .motion import (AnimationGraph, EventSpec, GraphState, Key, Motion,
                     Placement, ProceduralNode, Timeline, TimelineLayer,
                     Transition)
from .project import Asset, Project
from .render import ExportSpec, RenderSpec
from .rig import Character, humanoid_rig
from .rig_templates import mechanical_rig, quadruped_rig
from .scene import Node, Scene, SceneGraph, Transform
from .specs import (ArtDirection, AudioSpec, AudioTrackSpec,
                    BehaviourSpec, EnvironmentSpec, PhysicsBodySpec,
                    PhysicsSpec, VFXSpec)
from .two_d import Canvas2D, Element2D


def sample_2d_motion_graphics() -> Project:
    """A: editable 2D/motion-graphics ident with preview/export."""
    canvas = Canvas2D(
        width=1080, height=1080, background=(0.05, 0.06, 0.10),
        elements=[
            Element2D(id="badge", kind="circle", x=340, y=300,
                       width=400, height=400, fill=(0.95, 0.55, 0.15),
                       bindings={"scale_x": "badge.scale",
                                 "scale_y": "badge.scale",
                                 "opacity": "badge.opacity"}),
            Element2D(id="bar", kind="rect", x=240, y=760, width=600,
                       height=26, corner_radius=13,
                       fill=(0.15, 0.75, 0.85),
                       bindings={"width": "bar.width"}),
            Element2D(id="title", kind="text", x=300, y=820, width=480,
                       height=70, text="XSX STUDIO", font_size=64,
                       fill=(0.95, 0.95, 0.97),
                       bindings={"y": "title.y", "opacity": "title.opacity"}),
            Element2D(id="spark", kind="polygon", x=790, y=240,
                       width=90, height=90,
                       points=((45, 0), (58, 32), (90, 45), (58, 58),
                               (45, 90), (32, 58), (0, 45), (32, 32)),
                       fill=(1.0, 0.85, 0.25),
                       bindings={"rotation_deg": "spark.rotation"}),
        ])
    intro = Motion(
        name="intro", duration=3.0,
        tracks={
            "badge.scale": [Key(0.0, 0.2, "ease_out_back"),
                            Key(0.8, 1.0), Key(3.0, 1.05)],
            "badge.opacity": [Key(0.0, 0.0, "linear"), Key(0.4, 1.0),
                              Key(3.0, 1.0)],
            "bar.width": [Key(0.5, 0.0, "ease_in_out"), Key(1.6, 600.0),
                          Key(3.0, 600.0)],
            "title.y": [Key(1.0, 880.0, "ease_out"), Key(1.8, 820.0),
                        Key(3.0, 820.0)],
            "title.opacity": [Key(1.0, 0.0, "linear"), Key(1.6, 1.0),
                              Key(3.0, 1.0)],
            "spark.rotation": [Key(0.0, 0.0, "linear"), Key(3.0, 180.0)],
        },
        events=[EventSpec(0.8, "badge_land"), EventSpec(1.6, "title_in")])
    timeline = Timeline(duration=3.0, fps=30.0, layers=[
        TimelineLayer(name="base", placements=[
            Placement(id="intro_main", motion="intro", start=0.0)]),
        TimelineLayer(name="secondary", procedural=[
            ProceduralNode(id="badge_breathe", channel="badge.scale",
                           kind="sine", amplitude=0.01, frequency=0.5,
                           mode="additive")]),
    ])
    return Project(
        name="Motion Graphics Ident", idea="Three-second studio ident",
        dimension="2d", project_types=("2d_vector", "motion_graphics"),
        fps=30.0, duration=3.0,
        art_direction=ArtDirection(style="flat graphic ident",
                                   tags=("flat_vector", "graphic"),
                                   palette=((0.95, 0.55, 0.15),
                                            (0.15, 0.75, 0.85))),
        canvas=canvas, motions=[intro], timeline=timeline,
        audio=AudioSpec(tracks=[AudioTrackSpec(id="sting", kind="music")]),
        render_spec=RenderSpec(width=1080, height=1080, fps=30.0,
                               engine="vector2d", image_format="png",
                               output_dir="render",
                               frame_pattern="frame_%04d.png"),
        export_spec=ExportSpec(output_path="export/ident.mp4"),
        backend="vector2d")


def _director_two_shots(subject: str, duration: float,
                        camera_id: str, scene_id: str) -> Director:
    half = duration / 2.0
    return Director(duration=duration, shots=[
        ShotSpec(id="wide", start=0.0, end=half, subject=subject,
                 purpose="establish the space and the subject",
                 scale="wide", camera_id=camera_id, scene_id=scene_id,
                 cam_start=(0.0, -7.0, 1.8), cam_end=(0.0, -6.0, 1.7),
                 target=(0.0, 0.0, 1.0), lens_mm=35.0,
                 action_phase=(0.0, 0.5)),
        ShotSpec(id="medium", start=half, end=duration, subject=subject,
                 purpose="read the performance up close",
                 scale="medium", camera_id=camera_id, scene_id=scene_id,
                 cam_start=(1.2, -3.4, 1.6), cam_end=(1.0, -3.0, 1.55),
                 target=(0.0, 0.0, 1.2), lens_mm=50.0,
                 action_phase=(0.5, 1.0)),
    ])


def sample_3d_character() -> Project:
    """B: editable 3D character project — rig, animation graph,
    layered timeline, director shots, materials, lighting."""
    hero = Character(name="hero", rig=humanoid_rig("hero_rig"),
                     height_m=1.72, node_id="hero_node")
    idle = Motion(name="idle", duration=2.0, tracks={
        "spine_pitch": [Key(0.0, 0.0), Key(1.0, 2.0), Key(2.0, 0.0)],
        "arm.L.raise": [Key(0.0, 5.0), Key(2.0, 5.0)],
        "face.blink": [Key(0.0, 0.0), Key(2.0, 0.0)]})
    wave = Motion(name="wave", duration=2.0, tracks={
        "spine_pitch": [Key(0.0, 0.0), Key(0.5, -3.0), Key(2.0, 0.0)],
        "arm.L.raise": [Key(0.0, 5.0, "ease_out"), Key(0.5, 140.0),
                        Key(1.0, 120.0), Key(1.5, 140.0),
                        Key(2.0, 5.0)],
        "face.smile": [Key(0.0, 0.1), Key(0.5, 0.8), Key(2.0, 0.2)]},
        events=[EventSpec(0.5, "wave_start")])
    breath = Motion(name="breath", duration=2.0, tracks={
        "chest_expand": [Key(0.0, 0.0), Key(1.0, 1.0), Key(2.0, 0.0)]})
    timeline = Timeline(duration=4.0, fps=24.0, layers=[
        TimelineLayer(name="base", placements=[
            Placement(id="idle_a", motion="idle", start=0.0, loop="loop",
                      repeats=2)]),
        TimelineLayer(name="upper", placements=[
            Placement(id="wave_a", motion="wave", start=1.0,
                      mask="upper", blend_in=0.25, blend_out=0.25)]),
        TimelineLayer(name="secondary", placements=[
            Placement(id="breath_a", motion="breath", start=0.0,
                      loop="loop", repeats=2, mode="additive")]),
    ])
    graph = AnimationGraph(
        states=[GraphState(name="idle", motion="idle"),
                GraphState(name="wave", motion="wave", loop="once")],
        transitions=[
            Transition(source="idle", destination="wave",
                       parameter="greet", value=True, duration=0.3),
            Transition(source="wave", destination="idle",
                       parameter="greet", value=False, duration=0.3)],
        entry="idle")
    scene = Scene(name="stage", camera_id="cam_main", duration=4.0,
                  graph=SceneGraph([
                      Node(id="set", kind="group"),
                      Node(id="floor", kind="mesh", parent_id="set",
                           material_id="floor_mat"),
                      Node(id="hero_node", kind="character",
                           parent_id="set", character_id="hero",
                           transform=Transform(location=(0, 0, 0))),
                      Node(id="key_light_node", kind="light",
                           parent_id="set", light_id="key",
                           transform=Transform(location=(2.5, -2.0, 3.0))),
                  ]))
    return Project(
        name="Character Performance",
        idea="A hero greets the camera", dimension="3d",
        project_types=("3d_stylized", "human", "scene"),
        fps=24.0, duration=4.0,
        art_direction=ArtDirection(style="stylized studio portrait",
                                   tags=("stylized",)),
        environment=EnvironmentSpec(name="studio", kind="studio"),
        scenes=[scene], characters=[hero],
        motions=[idle, wave, breath], timeline=timeline, graph=graph,
        behaviours=[BehaviourSpec(character_id="hero",
                                  graph_entry="idle",
                                  parameters={"greet": False})],
        cameras=[Camera(name="cam_main", position=(0, -6, 1.6),
                        target=(0, 0, 1.2), lens_mm=50.0)],
        director=_director_two_shots("hero", 4.0, "cam_main", "stage"),
        materials=[MaterialSpec(name="floor_mat", family="wood"),
                   MaterialSpec(name="skin_mat", family="skin")],
        lighting=LightingRig(name="portrait", lights=[
            LightSpec(name="key", kind="area", position=(2.5, -2, 3),
                      intensity=400.0),
            LightSpec(name="rim", kind="spot", position=(-2, 2.5, 2.4),
                      color=(0.6, 0.8, 1.0), intensity=250.0)]),
        deformers=[DeformerSpec(
            id="hero_skin", kind="armature_skin",
            target_node_id="hero_node", rig_name="hero_rig",
            skin=SkinWeights.normalized({
                "torso": {"spine": 0.6, "chest": 0.4},
                "arm_L": {"upper_arm.L": 0.7, "forearm.L": 0.3}}))],
        render_spec=RenderSpec(width=1080, height=1350, fps=24.0,
                               engine="cycles", samples=64),
        export_spec=ExportSpec(output_path="export/performance.mp4"),
        backend="blender")


def sample_3d_mechanical_product() -> Project:
    """C: non-humanoid mechanical/product turntable with a robot
    arm rig, physics body spec and product lighting."""
    arm = Character(name="robot_arm", rig=mechanical_rig("arm_rig", joints=4),
                    height_m=1.9, node_id="arm_node")
    articulate = Motion(name="articulate", duration=4.0, tracks={
        "turret_yaw": [Key(0.0, -40.0, "ease_in_out"), Key(2.0, 40.0),
                       Key(4.0, -40.0)],
        "segment_1_pitch": [Key(0.0, 10.0), Key(1.0, 35.0),
                            Key(3.0, 15.0), Key(4.0, 10.0)],
        "gripper_open": [Key(0.0, 1.0), Key(1.5, 0.2), Key(2.5, 0.2),
                         Key(4.0, 1.0)]},
        events=[EventSpec(1.5, "grip_close"), EventSpec(2.5, "grip_open")])
    timeline = Timeline(duration=4.0, fps=24.0, layers=[
        TimelineLayer(name="base", placements=[
            Placement(id="articulate_a", motion="articulate", start=0.0)])])
    scene = Scene(name="showroom", camera_id="cam_product", duration=4.0,
                  graph=SceneGraph([
                      Node(id="set", kind="group"),
                      Node(id="pedestal", kind="mesh", parent_id="set",
                           material_id="pedestal_mat",
                           transform=Transform(location=(0, 0, 0.05))),
                      Node(id="arm_node", kind="character", parent_id="set",
                           character_id="robot_arm",
                           transform=Transform(location=(0, 0, 0.1))),
                      Node(id="product_node", kind="prop", parent_id="set",
                           material_id="product_mat",
                           transform=Transform(location=(0.55, 0.2, 0.35))),
                  ]))
    return Project(
        name="Mechanical Product Film",
        idea="Robot arm presents the product", dimension="3d",
        project_types=("mechanical", "product", "sci_fi"),
        fps=24.0, duration=4.0,
        art_direction=ArtDirection(style="clean product studio",
                                   tags=("photoreal", "graphic")),
        environment=EnvironmentSpec(name="showroom", kind="studio"),
        assets=[Asset(id="product_mesh", kind="mesh",
                      path="assets/product.glb")],
        scenes=[scene], characters=[arm], motions=[articulate],
        timeline=timeline,
        cameras=[Camera(name="cam_product", position=(2.2, -3.2, 1.4),
                        target=(0, 0, 0.8), lens_mm=85.0)],
        director=_director_two_shots("robot_arm", 4.0, "cam_product",
                                     "showroom"),
        materials=[
            MaterialSpec(name="pedestal_mat", family="stone",
                         overrides={"roughness": 0.35}),
            MaterialSpec(name="product_mat", family="metal",
                         overrides={"base_color": (0.75, 0.72, 0.70),
                                    "roughness": 0.22})],
        lighting=LightingRig(name="product", lights=[
            LightSpec(name="softbox", kind="area", position=(2, -2, 3),
                      intensity=600.0, radius=0.6),
            LightSpec(name="edge", kind="spot", position=(-2.5, 1.5, 2),
                      intensity=300.0)]),
        physics=PhysicsSpec(bodies=[
            PhysicsBodySpec(node_id="product_node", kind="rigid",
                            mass_kg=0.8, collision_shape="convex")]),
        render_spec=RenderSpec(width=1920, height=1080, fps=24.0,
                               engine="cycles", samples=128),
        export_spec=ExportSpec(output_path="export/product.mp4"),
        backend="blender")


def sample_3d_quadruped_creature() -> Project:
    """D: quadruped creature scene — gait cycle, tail secondary,
    environment and weather VFX spec."""
    fox = Character(name="fox", rig=quadruped_rig("fox_rig"),
                    height_m=0.85, node_id="fox_node")
    trot = Motion(name="trot", duration=1.0, tracks={
        "leg_front.L.swing": [Key(0.0, 25.0, "linear"), Key(0.5, -25.0),
                              Key(1.0, 25.0)],
        "leg_front.R.swing": [Key(0.0, -25.0, "linear"), Key(0.5, 25.0),
                              Key(1.0, -25.0)],
        "leg_hind.L.swing": [Key(0.0, -25.0, "linear"), Key(0.5, 25.0),
                             Key(1.0, -25.0)],
        "leg_hind.R.swing": [Key(0.0, 25.0, "linear"), Key(0.5, -25.0),
                             Key(1.0, 25.0)],
        "body_bob": [Key(0.0, 0.0), Key(0.25, 0.03), Key(0.5, 0.0),
                     Key(0.75, 0.03), Key(1.0, 0.0)],
        "tail_sway": [Key(0.0, -8.0), Key(0.5, 8.0), Key(1.0, -8.0)]},
        events=[EventSpec(0.0, "footfall", {"pair": "diagonal_a"}),
                EventSpec(0.5, "footfall", {"pair": "diagonal_b"})])
    timeline = Timeline(duration=4.0, fps=24.0, layers=[
        TimelineLayer(name="base", placements=[
            Placement(id="trot_a", motion="trot", start=0.0,
                      loop="loop", repeats=4)]),
        TimelineLayer(name="secondary", procedural=[
            ProceduralNode(id="ear_flick", channel="ear.L.flick",
                           kind="noise", amplitude=0.2, frequency=0.7,
                           seed=7, mode="additive")]),
    ])
    scene = Scene(name="meadow", camera_id="cam_wild", duration=4.0,
                  graph=SceneGraph([
                      Node(id="set", kind="group"),
                      Node(id="ground", kind="mesh", parent_id="set",
                           material_id="grass_mat"),
                      Node(id="fox_node", kind="character", parent_id="set",
                           character_id="fox"),
                      Node(id="tree", kind="prop", parent_id="set",
                           material_id="bark_mat",
                           transform=Transform(location=(-1.8, 1.2, 0))),
                  ]))
    return Project(
        name="Quadruped Creature Scene",
        idea="A fox trots through a meadow", dimension="3d",
        project_types=("creature", "fantasy", "scene",
                       "multi_character"),
        fps=24.0, duration=4.0,
        art_direction=ArtDirection(style="storybook creature scene",
                                   tags=("stylized", "painterly")),
        environment=EnvironmentSpec(name="meadow", kind="exterior",
                                    time_of_day="morning",
                                    weather="light breeze"),
        scenes=[scene], characters=[fox], motions=[trot],
        timeline=timeline,
        cameras=[Camera(name="cam_wild", position=(2.6, -3.4, 1.1),
                        target=(0, 0, 0.55), lens_mm=65.0)],
        director=_director_two_shots("fox", 4.0, "cam_wild", "meadow"),
        materials=[MaterialSpec(name="grass_mat", family="moss"),
                   MaterialSpec(name="bark_mat", family="wood")],
        lighting=LightingRig(name="morning", lights=[
            LightSpec(name="sun", kind="sun", position=(4, -3, 6),
                      color=(1.0, 0.9, 0.75), intensity=3.0,
                      angle_deg=2.0)]),
        vfx=[VFXSpec(id="pollen", kind="particles",
                     emitter_node_id="ground", intensity=0.4, seed=11,
                     parameters={"count": 400, "drift": [0.1, 0.0, 0.02]})],
        render_spec=RenderSpec(width=1920, height=1080, fps=24.0,
                               engine="eevee", samples=32),
        export_spec=ExportSpec(output_path="export/fox.mp4"),
        backend="blender")


SAMPLE_BUILDERS = {
    "2d_motion_graphics": sample_2d_motion_graphics,
    "3d_character": sample_3d_character,
    "3d_mechanical_product": sample_3d_mechanical_product,
    "3d_quadruped_creature": sample_3d_quadruped_creature,
}


def build_sample_project(name: str = "3d_character") -> Project:
    try:
        return SAMPLE_BUILDERS[name]()
    except KeyError:
        raise ValueError(
            f"unknown sample {name!r}; known: {sorted(SAMPLE_BUILDERS)}"
        ) from None

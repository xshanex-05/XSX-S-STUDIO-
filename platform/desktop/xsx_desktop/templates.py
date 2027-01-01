"""Project-home templates: nine starting points, one studio.

Every template builds a real, validated ``xsx.Project`` through the
public API (the same objects the editor then edits), so a template is
never a dead mock-up: it saves, reopens, samples and renders through
the normal paths.  Templates that need artwork the user has not
imported yet (frame-by-frame cels) say so in their description and
register placeholder asset slots instead of pretending frames exist.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from xsx import (Asset, Canvas2D, CelSequence, Element2D, Key, Motion,
                 Placement, Project, Timeline, TimelineLayer,
                 build_sample_project)


def _blank_2d(name):
    canvas = Canvas2D(width=1920, height=1080,
                      background=(0.08, 0.09, 0.13), elements=[
                          Element2D(id="shape_1", kind="rect", x=760,
                                    y=390, width=400, height=300,
                                    corner_radius=24,
                                    fill=(0.20, 0.45, 0.90))])
    motion = Motion(name="main", duration=4.0, tracks={
        "shape_1.x": [Key(0.0, 760.0, "ease_in_out"),
                      Key(2.0, 960.0), Key(4.0, 760.0)]})
    canvas.elements[0].bindings = {"x": "shape_1.x"}
    return Project(
        name=name, dimension="2d", project_types=("2d_vector",),
        fps=30.0, duration=4.0, canvas=canvas, motions=[motion],
        timeline=Timeline(duration=4.0, fps=30.0, layers=[
            TimelineLayer(name="base", placements=[
                Placement(id="main_a", motion="main", start=0.0)])]),
        backend="vector2d")


def _rigged_2d(name):
    # Parent/pivot hierarchy: forearm rotates around the elbow pivot,
    # hand follows because it is parented to the forearm.
    elements = [
        Element2D(id="body", kind="rect", x=860, y=430, width=200,
                  height=420, corner_radius=60, fill=(0.25, 0.55, 0.95),
                  z=1),
        Element2D(id="head", kind="circle", x=880, y=230, width=160,
                  height=160, fill=(0.96, 0.80, 0.62), z=2),
        Element2D(id="upper_arm", kind="rect", x=1040, y=460, width=230,
                  height=64, corner_radius=32, pivot=(0.0, 0.5),
                  parent_id="body", fill=(0.25, 0.55, 0.95), z=3,
                  bindings={"rotation_deg": "upper_arm.rotation"}),
        Element2D(id="forearm", kind="rect", x=1240, y=460, width=210,
                  height=54, corner_radius=27, pivot=(0.0, 0.5),
                  parent_id="upper_arm", fill=(0.96, 0.80, 0.62), z=4,
                  bindings={"rotation_deg": "forearm.rotation"}),
        Element2D(id="hand", kind="circle", x=1420, y=445, width=84,
                  height=84, parent_id="forearm",
                  fill=(0.96, 0.80, 0.62), z=5),
        Element2D(id="label", kind="text", x=760, y=930, width=400,
                  height=56, text="2D RIGGED", font_size=48,
                  fill=(0.95, 0.95, 0.97), z=6),
    ]
    motion = Motion(name="wave", duration=2.0, tracks={
        "upper_arm.rotation": [Key(0.0, 10.0, "ease_in_out"),
                               Key(0.5, -55.0), Key(1.0, -35.0),
                               Key(1.5, -55.0), Key(2.0, 10.0)],
        "forearm.rotation": [Key(0.0, 0.0, "ease_in_out"),
                             Key(0.5, -25.0), Key(1.0, 15.0),
                             Key(1.5, -25.0), Key(2.0, 0.0)]})
    return Project(
        name=name, dimension="2d",
        project_types=("2d_rigged", "2d_vector"),
        fps=30.0, duration=2.0,
        canvas=Canvas2D(width=1920, height=1080,
                        background=(0.08, 0.09, 0.13), elements=elements),
        motions=[motion],
        timeline=Timeline(duration=2.0, fps=30.0, layers=[
            TimelineLayer(name="base", placements=[
                Placement(id="wave_a", motion="wave", start=0.0,
                          loop="loop", repeats=2)])]),
        backend="vector2d")


def _frame_by_frame(name):
    # Cel slots are registered as assets to import into; the guide
    # elements on canvas are editable placeholders, not fake frames.
    assets = [Asset(id=f"cel_{i:02d}", kind="image",
                    path=f"assets/cel_{i:02d}.png") for i in range(1, 9)]
    canvas = Canvas2D(
        width=1920, height=1080, background=(0.10, 0.10, 0.12),
        elements=[
            Element2D(id="guide_frame", kind="rect", x=560, y=140,
                      width=800, height=800, fill=(0.16, 0.17, 0.22),
                      stroke=(0.45, 0.55, 0.75), stroke_width=4, z=0),
            Element2D(id="guide_label", kind="text", x=660, y=500,
                      width=600, height=60, text="IMPORT CEL FRAMES",
                      font_size=52, fill=(0.85, 0.88, 0.95), z=1)],
        cels=[CelSequence(id="main_cels",
                          asset_ids=tuple(a.id for a in assets),
                          pose_fps=12.0, hold=2,
                          x=560, y=140, width=800, height=800)])
    motion = Motion(name="timing", duration=2.0, tracks={
        "guide_label.opacity": [Key(0.0, 1.0, "linear"),
                                Key(2.0, 1.0)]})
    canvas.elements[1].bindings = {"opacity": "guide_label.opacity"}
    return Project(
        name=name, dimension="2d", project_types=("2d_frame_by_frame",),
        fps=24.0, duration=2.0, assets=assets, canvas=canvas,
        motions=[motion],
        timeline=Timeline(duration=2.0, fps=24.0, layers=[
            TimelineLayer(name="base", placements=[
                Placement(id="timing_a", motion="timing", start=0.0)])]),
        backend="vector2d")


def _blank_3d(name):
    return Project.create(name, dimension="3d",
                          project_types=("3d_stylized", "scene"),
                          fps=24.0, duration=4.0, backend="blender")


def _hybrid(name):
    project = build_sample_project("3d_character")
    project.name = name
    project.dimension = "hybrid"
    project.project_types = ("mixed_media", "3d_stylized", "human",
                             "motion_graphics")
    project.canvas = Canvas2D(
        width=1920, height=1080, background=None, elements=[
            Element2D(id="lower_third", kind="rect", x=120, y=880,
                      width=720, height=110, corner_radius=18,
                      fill=(0.10, 0.12, 0.20), opacity=0.85, z=1,
                      bindings={"opacity": "lower_third.opacity"}),
            Element2D(id="caption", kind="text", x=160, y=905,
                      width=640, height=60, text="HYBRID TITLE",
                      font_size=52, fill=(0.95, 0.95, 0.97), z=2)])
    project.motions.append(Motion(
        name="overlay", duration=4.0, tracks={
            "lower_third.opacity": [Key(0.0, 0.0, "linear"),
                                    Key(0.6, 0.85), Key(3.4, 0.85),
                                    Key(4.0, 0.0)]}))
    project.timeline.layers.append(TimelineLayer(
        name="overlay", placements=[
            Placement(id="overlay_a", motion="overlay", start=0.0)]))
    project.validate()
    return project


def _sample(key):
    def build(name):
        project = build_sample_project(key)
        project.name = name
        return project
    return build


# id -> (title, dimension, description, builder)
TEMPLATES = {
    "blank_2d": ("Blank 2D", "2d",
                 "Empty 1920x1080 vector canvas with one animated shape.",
                 _blank_2d),
    "2d_motion_graphics": ("2D Motion Graphics", "2d",
                           "Ident/badge animation with eased keys.",
                           _sample("2d_motion_graphics")),
    "2d_rigged_character": ("2D Rigged Character", "2d",
                            "Parent/pivot arm hierarchy, wave cycle.",
                            _rigged_2d),
    "2d_frame_by_frame": ("2D Frame by Frame", "2d",
                          "Cel sequence on twos; import your frame "
                          "images into the cel asset slots.",
                          _frame_by_frame),
    "blank_3d": ("Blank 3D", "3d",
                 "Empty 3D project; add scenes, rigs and cameras.",
                 _blank_3d),
    "3d_character": ("3D Character", "3d",
                     "Humanoid rig, idle/wave graph, director shots.",
                     _sample("3d_character")),
    "3d_mechanical_product": ("3D Mechanical / Product", "3d",
                              "Robot-arm rig and product turntable.",
                              _sample("3d_mechanical_product")),
    "3d_quadruped_creature": ("3D Creature", "3d",
                              "Quadruped gait cycle in a meadow scene.",
                              _sample("3d_quadruped_creature")),
    "hybrid_mixed_media": ("Hybrid Mixed Media", "hybrid",
                           "3D character plus editable 2D overlay/title.",
                           _hybrid),
}


def template_catalog():
    """Project-home listing: id, title, dimension, description."""
    return [{"id": key, "title": title, "dimension": dimension,
             "description": description}
            for key, (title, dimension, description, _)
            in TEMPLATES.items()]


def build_template(template_id, name="Untitled Animation"):
    try:
        builder = TEMPLATES[template_id][3]
    except KeyError:
        raise ValueError(
            f"unknown template {template_id!r}; known: "
            f"{sorted(TEMPLATES)}") from None
    project = builder(name)
    project.validate()
    return project

"""Integration: canonical Project schema v2, bitmap unification,
SVG escaping, honest capability detection.

Run: python3 -m unittest tests.test_integration_project
"""
import hashlib
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from xsx import Project  # noqa: E402
from xsx.asset_library import (  # noqa: E402
    INTERCHANGE_ADAPTERS, AssetRecord, CapabilityUnavailable,
    SvgDocument, convert_asset, detect_capabilities, read_svg,
    require_capability, write_svg,
)
from xsx.audio_workspace import (  # noqa: E402
    AudioWorkspace, WorkspaceClip, WorkspaceTrack,
)
from xsx.bitmap_editor import BitmapEditor  # noqa: E402
from xsx.character_pipeline import character_template  # noqa: E402
from xsx.compositing import (  # noqa: E402
    ColorCorrection, CompLayer, CompStack, Grade,
)
from xsx.errors import (  # noqa: E402
    ProjectFormatError, ValidationError, content_hash,
)
from xsx.node_graph import NodeGraph  # noqa: E402
from xsx.project import SimVfxConfig  # noqa: E402
from xsx.rig import Character, humanoid_rig  # noqa: E402
from xsx.sim_vfx import SimRequest  # noqa: E402
from xsx.timeline_pro import Clip, TimelinePro  # noqa: E402


def build_multi_system_project() -> Project:
    """One project with real data in every schema-v2 subsystem."""
    graph = NodeGraph(name="hero_graph")
    graph.add_node("animation.constant", "amount", {"value": 0.25})
    graph.add_node("animation.ease", "eased", {"mode": "linear"})
    graph.connect("amount", "value", "eased", "t")

    timeline = TimelinePro(name="hero_timeline", fps=24.0, duration=4.0)
    track = timeline.add_track("hero.opacity")
    track.add_key(0.0, 0.0)
    track.add_key(2.0, 1.0)
    timeline.add_clip(Clip(name="intro", lane="picture", start=0.0,
                           duration=2.0, source="bitmap"))
    timeline.add_marker(1.0, "beat", note="hit")

    bitmap = BitmapEditor(64, 48, name="Hero bitmap", fps=24.0,
                          background=(255, 255, 255, 255))
    bitmap.brush_stroke([(8, 24), (40, 24)], size=8,
                        color=(255, 0, 0, 255))
    bitmap.add_layer("ink")
    bitmap.pencil_stroke([(10, 10), (30, 10)], size=3,
                         color=(0, 0, 255, 255))
    bitmap.add_cel("Cel 2", exposure=3)
    bitmap.brush_stroke([(50, 36)], size=10, color=(0, 200, 0, 255))
    bitmap.set_active_cel(0)
    bitmap.set_onion_skin(prev_count=0, next_count=1,
                          next_opacity=0.5)
    bitmap.set_selection(4, 4, 20, 12)

    audio = AudioWorkspace(sample_rate=48000, fps=24.0,
                           duration_samples=192000, master_gain_db=-2.0)
    audio.add_track(WorkspaceTrack(
        id="music", kind="music", gain_db=-6.0, pan=0.25,
        clips=[WorkspaceClip(id="music_clip", source="theme_wav",
                             start_sample=0, source_out_sample=96000,
                             fade_in_samples=4800)]))
    audio.add_sync_point("first_frame", 0, frame=1, note="start")

    comp = CompStack(
        width=64, height=48, background=(0.0, 0.0, 0.0, 1.0),
        layers=[
            CompLayer(id="render_pass", source="render/frame_%04d.png"),
            CompLayer(id="glow", color=(1.0, 0.5, 0.0, 0.5),
                      blend_mode="screen", opacity=0.4, offset=(2, 3)),
        ],
        grade=Grade(name="hero_grade",
                    correction=ColorCorrection(contrast=1.1,
                                               saturation=1.05),
                    vignette_strength=0.2))

    template = character_template("humanoid", name="hero_template")
    return Project.create(
        "Multi", fps=24.0, duration=4.0,
        characters=[Character(name="Hero", rig=humanoid_rig("hero_rig"))],
        node_graph=graph, timeline_pro=timeline, bitmap=bitmap,
        audio_workspace=audio, comp_stack=comp,
        asset_library=[
            AssetRecord(id="theme_wav", name="Theme", kind="audio",
                        path="assets/theme.wav", tags=["music"]),
            AssetRecord(id="hero_png", name="Hero", kind="image",
                        path="assets/hero.png",
                        dependencies=("theme_wav",)),
        ],
        character_templates=[template],
        sim_vfx=SimVfxConfig(
            backend="custom", quality="preview",
            world={"gravity": -9.8},
            requests=[SimRequest(id="sparks", kind="particles",
                                 seed=7, node_id="eased")]))


class SchemaV2RoundTripTests(unittest.TestCase):
    def test_multi_system_save_reopen_edit_save_preserves_all(self):
        project = build_multi_system_project()
        self.assertEqual(project.schema_version, 2)
        # Real evaluated / displayed values before saving.
        self.assertAlmostEqual(
            project.node_graph.evaluate(
                targets=["eased"]).output("eased", "value"), 0.25)
        self.assertEqual(project.bitmap.composite().getpixel((24, 24)),
                         (255, 0, 0, 255))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "multi"
            manifest_path = project.save(root)
            manifest = json.loads(manifest_path.read_text())
            self.assertEqual(manifest["version"], 2)
            data = manifest["project"]
            self.assertEqual(data["schema_version"], 2)
            for key in ("node_graph", "timeline_pro", "bitmap",
                        "audio_workspace", "comp_stack", "asset_library",
                        "character_templates", "sim_vfx", "characters",
                        "render_spec", "export_spec"):
                self.assertIn(key, data, key)
            self.assertIn("records", data["asset_library"])

            reopened = Project.open(root)
            self.assertEqual(reopened.to_dict(), project.to_dict())
            self.assertEqual(reopened.content_hash(),
                             project.content_hash())
            self.assertIsInstance(reopened.node_graph, NodeGraph)
            self.assertIsInstance(reopened.timeline_pro, TimelinePro)
            self.assertIsInstance(reopened.bitmap, BitmapEditor)
            self.assertIsInstance(reopened.audio_workspace,
                                  AudioWorkspace)
            self.assertIsInstance(reopened.comp_stack, CompStack)
            self.assertEqual(
                reopened.bitmap.composite().getpixel((24, 24)),
                (255, 0, 0, 255))
            self.assertEqual(
                reopened.bitmap.composite(1).getpixel((50, 36)),
                (0, 200, 0, 255))
            self.assertEqual(reopened.bitmap.cels[1].exposure, 3)
            self.assertEqual(reopened.bitmap.selection.width, 20)
            self.assertEqual(
                reopened.timeline_pro.sample(1.0)["hero.opacity"], 0.5)
            self.assertEqual(reopened.audio_workspace.track("music")
                             .clips[0].fade_in_samples, 4800)
            self.assertEqual([layer.id for layer in
                              reopened.comp_stack.layers],
                             ["render_pass", "glow"])
            self.assertEqual([r.id for r in reopened.asset_library],
                             ["theme_wav", "hero_png"])
            self.assertEqual(reopened.character_templates[0].name,
                             "hero_template")
            self.assertTrue(reopened.character_templates[0].rig
                            .bone_names)
            self.assertEqual(reopened.characters[0].rig.name, "hero_rig")
            self.assertEqual(reopened.sim_vfx.requests[0].seed, 7)
            self.assertEqual(reopened.sim_vfx.world, {"gravity": -9.8})

            # Edit every system, save again, reopen: edits persist
            # and nothing else is lost.
            reopened.node_graph.nodes["amount"].params["value"] = 0.75
            reopened.timeline_pro.add_marker(3.0, "outro")
            reopened.bitmap.clear_selection()
            reopened.bitmap.brush_stroke([(24, 40)], size=6,
                                         color=(0, 0, 0, 255))
            reopened.audio_workspace.master_gain_db = -4.0
            reopened.comp_stack.layers[1].opacity = 0.9
            reopened.asset_library.append(AssetRecord(
                id="extra", name="Extra", kind="other",
                path="assets/extra.bin"))
            reopened.sim_vfx.quality = "final"
            reopened.save()
            again = Project.open(root)
            self.assertEqual(again.to_dict(), reopened.to_dict())
            self.assertAlmostEqual(
                again.node_graph.evaluate(
                    targets=["eased"]).output("eased", "value"), 0.75)
            self.assertEqual(again.bitmap.composite().getpixel((24, 40)),
                             (0, 0, 0, 255))
            self.assertEqual(again.audio_workspace.master_gain_db, -4.0)
            self.assertEqual(again.sim_vfx.quality, "final")
            self.assertEqual(len(again.asset_library), 3)

    def test_defaults_always_present_and_deterministic(self):
        a = Project.create("Plain", fps=30.0, duration=2.0)
        b = Project.create("Plain", fps=30.0, duration=2.0)
        for field in ("node_graph", "timeline_pro", "bitmap",
                      "audio_workspace", "comp_stack", "sim_vfx"):
            self.assertIsNotNone(getattr(a, field), field)
        self.assertEqual(a.timeline_pro.fps, 30.0)
        self.assertEqual(a.timeline_pro.duration, 2.0)
        self.assertEqual(a.audio_workspace.duration_samples,
                         2 * a.audio_workspace.sample_rate)
        self.assertEqual((a.comp_stack.width, a.comp_stack.height),
                         (a.render_spec.width, a.render_spec.height))
        self.assertEqual(a.content_hash(), b.content_hash())
        self.assertEqual(Project.from_dict(a.to_dict()).to_dict(),
                         a.to_dict())

    def test_dict_forms_assigned_to_fields_are_coerced(self):
        # Front ends may store a section dict on the canonical
        # field; to_dict()/validate() coerce it to the typed object
        # instead of failing or dropping it.
        project = Project.create("Assign")
        graph = NodeGraph(name="g")
        graph.add_node("animation.constant", "a", {"value": 1.0})
        project.node_graph = graph.to_dict()
        project.sim_vfx = {"requests": [{"id": "r1",
                                         "kind": "particles"}]}
        data = project.to_dict()
        self.assertIsInstance(project.node_graph, NodeGraph)
        self.assertIsInstance(project.sim_vfx, SimVfxConfig)
        self.assertEqual(data["node_graph"]["nodes"][0]["node_id"], "a")
        project.validate()

    def test_dict_forms_coerced_in_constructor(self):
        project = Project.create(
            "Coerced",
            sim_vfx={"backend": "blender", "quality": "preview",
                     "requests": [{"id": "cloth1", "kind": "cloth"}]},
            asset_library=[{"id": "a1", "name": "A", "kind": "image",
                            "path": "a.png"}])
        self.assertEqual(project.sim_vfx.backend, "blender")
        self.assertEqual(project.asset_library[0].id, "a1")


class MigrationAndInvalidTests(unittest.TestCase):
    def test_unversioned_and_v1_dicts_migrate_with_defaults(self):
        for data in ({"name": "Old"},
                     {"name": "Old", "schema_version": 1},
                     {"name": "Old", "version": 1, "fps": 12.0,
                      "duration": 1.5}):
            with self.subTest(data=data):
                project = Project.from_dict(data)
                self.assertEqual(project.schema_version, 2)
                self.assertIsNotNone(project.bitmap)
                self.assertEqual(project.timeline_pro.fps, project.fps)
                self.assertEqual(project.to_dict()["schema_version"], 2)

    def test_legacy_metadata_stashes_migrate_not_drop(self):
        project = Project.from_dict({
            "name": "Legacy", "schema_version": 1,
            "metadata": {
                "template": {"id": "motion"},
                "audio_workspace": {
                    "sample_rate": 44100, "placeholder_sources": True,
                    "tracks": [{"id": "music", "kind": "music",
                                "clips": [{"id": "c1", "source": "music",
                                           "start_sample": 0}]}]},
                "compositing": {
                    "width": 320, "height": 180,
                    "layers": [{"id": "bg", "color": [0, 0, 0, 1]}]},
            }})
        self.assertEqual(project.audio_workspace.sample_rate, 44100)
        self.assertEqual(project.audio_workspace.tracks[0].id, "music")
        self.assertEqual(project.comp_stack.width, 320)
        self.assertNotIn("audio_workspace", project.metadata)
        self.assertNotIn("compositing", project.metadata)
        self.assertTrue(
            project.metadata["audio_workspace_placeholder_sources"])
        self.assertEqual(project.metadata["template"], {"id": "motion"})
        # And the migrated form round-trips.
        self.assertEqual(Project.from_dict(project.to_dict()).to_dict(),
                         project.to_dict())

    def test_v1_and_unversioned_manifests_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            v1_data = {"name": "V1 film", "dimension": "3d"}
            v1 = {"format": "xsx-project", "version": 1,
                  "content_hash": content_hash(v1_data),
                  "project": v1_data}
            (root / "v1.xsx.json").write_text(json.dumps(v1))
            self.assertEqual(Project.open(root / "v1.xsx.json").name,
                             "V1 film")
            unversioned = {"format": "xsx-project", "project": v1_data}
            (root / "bare_env.xsx.json").write_text(
                json.dumps(unversioned))
            self.assertEqual(
                Project.open(root / "bare_env.xsx.json").schema_version, 2)
            (root / "bare.xsx.json").write_text(json.dumps(v1_data))
            self.assertEqual(Project.open(root / "bare.xsx.json").name,
                             "V1 film")
            # Saving a migrated project writes v2.
            project = Project.open(root / "v1.xsx.json")
            project.save(root / "migrated")
            manifest = json.loads(
                (root / "migrated" / "project.xsx.json").read_text())
            self.assertEqual(manifest["version"], 2)

    def test_invalid_data_raises_named_errors(self):
        cases = [
            ({"name": "X", "schema_version": 99}, ProjectFormatError,
             "schema_version"),
            ({"name": "X", "mystery_field": {}}, ProjectFormatError,
             "mystery_field"),
            ({"name": "X", "node_graph": {"schema_version": 99}},
             ValidationError, "node_graph"),
            ({"name": "X", "timeline_pro": {"schema_version": 99}},
             ValidationError, "timeline_pro"),
            ({"name": "X", "bitmap": {"width": 8, "height": 8,
                                      "cels": []}},
             ValidationError, "bitmap"),
            ({"name": "X", "audio_workspace": {"sample_rate": -1}},
             ValidationError, "audio_workspace"),
            ({"name": "X", "comp_stack": {"width": 0, "height": 10}},
             ValidationError, "comp_stack"),
            ({"name": "X", "asset_library": {"records": [{"id": "a"}]}},
             ValidationError, "asset_library"),
            ({"name": "X", "character_templates": [{"name": "t"}]},
             ValidationError, "character_templates"),
            ({"name": "X", "sim_vfx": {"backend": "magic"}},
             ValidationError, "sim_vfx"),
            ({"name": "X", "assets": "not-a-list"},
             ValidationError, "assets"),
            ({"name": "X", "metadata": {"audio_workspace": "junk"}},
             ValidationError, "audio_workspace"),
        ]
        for data, error, needle in cases:
            with self.subTest(needle=needle):
                with self.assertRaises(error) as ctx:
                    Project.from_dict(data)
                self.assertIn(needle, str(ctx.exception))

    def test_tampered_bitmap_pixels_rejected(self):
        project = build_multi_system_project()
        data = project.to_dict()
        layer = data["bitmap"]["cels"][0]["layers"][0]
        layer["sha256"] = hashlib.sha256(b"other").hexdigest()
        with self.assertRaises(ValidationError) as ctx:
            Project.from_dict(data)
        self.assertIn("bitmap", str(ctx.exception))
        self.assertIn("hash", str(ctx.exception))

    def test_conflicting_legacy_and_first_class_rejected(self):
        with self.assertRaises(ValidationError):
            Project.from_dict({
                "name": "X",
                "audio_workspace": {"sample_rate": 48000},
                "metadata": {"audio_workspace": {"sample_rate": 44100}}})


class BitmapUnificationTests(unittest.TestCase):
    def test_stroke_immediately_in_composite_and_project(self):
        project = Project.create("Draw")
        before = project.bitmap.composite().getpixel((100, 100))
        project.bitmap.brush_stroke([(100, 100)], size=12,
                                    color=(255, 0, 0, 255))
        after = project.bitmap.composite().getpixel((100, 100))
        self.assertNotEqual(before, after)
        self.assertEqual(after, (255, 0, 0, 255))
        # The alias is the same engine/state, not a copy.
        self.assertIs(project.bitmap_editor, project.bitmap)
        reopened = Project.from_dict(project.to_dict())
        self.assertEqual(reopened.bitmap.composite().getpixel((100, 100)),
                         (255, 0, 0, 255))

    def test_layers_cels_onion_transform_undo_export(self):
        editor = BitmapEditor(48, 48, background=(255, 255, 255, 255))
        editor.brush_stroke([(12, 12)], size=8, color=(255, 0, 0, 255))
        editor.add_layer("top", opacity=0.5)
        editor.brush_stroke([(12, 12)], size=8, color=(0, 0, 255, 255))
        blended = editor.composite().getpixel((12, 12))
        self.assertGreater(blended[2], 0)  # blue layer shows
        editor.set_layer_visible("top", False)
        self.assertEqual(editor.composite().getpixel((12, 12)),
                         (255, 0, 0, 255))
        editor.set_layer_visible("top", True)
        editor.move_layer("top", 0)
        self.assertEqual(editor.layers[0].name, "top")
        # Onion ghost visible even over an opaque background.
        editor.add_cel("Cel 2")
        editor.brush_stroke([(36, 36)], size=8, color=(0, 200, 0, 255))
        ghost = editor.onion_skin(1).getpixel((12, 12))
        self.assertNotEqual(ghost, (255, 255, 255, 255))
        self.assertEqual(editor.onion_skin(1).getpixel((36, 36)),
                         (0, 200, 0, 255))
        # Transform + undo/redo.
        editor.set_selection(30, 30, 12, 12)
        editor.move_selection(-12, 0)
        self.assertEqual(editor.composite().getpixel((24, 36)),
                         (0, 200, 0, 255))
        self.assertTrue(editor.undo())
        self.assertEqual(editor.composite().getpixel((36, 36)),
                         (0, 200, 0, 255))
        self.assertTrue(editor.redo())
        self.assertEqual(editor.composite().getpixel((24, 36)),
                         (0, 200, 0, 255))
        with tempfile.TemporaryDirectory() as tmp:
            written = editor.export_png_sequence(Path(tmp) / "frames")
            self.assertEqual(len(written),
                             editor.total_frames)
            self.assertTrue(all(p.is_file() for p in written))
        # Dict round-trip preserves pixels exactly.
        clone = BitmapEditor.from_dict(editor.to_dict())
        self.assertEqual(list(clone.composite(1).getdata()),
                         list(editor.composite(1).getdata()))


class SvgSecurityTests(unittest.TestCase):
    def test_escaping_roundtrip_and_no_injection(self):
        nasty_attr = 'x" onload="alert(1) & <tag> \'q\''
        nasty_text = '</text><script>alert("x")</script> & <b> héllo 🎬'
        doc = SvgDocument(width=200, height=100,
                          view_box='0 0 200 100" injected="1', elements=[
                              {"tag": "rect",
                               "attrs": {"x": "1", "data-note": nasty_attr}},
                              {"tag": "text", "attrs": {"x": "5", "y": "9"},
                               "text": nasty_text},
                              {"tag": "g", "attrs": {"id": "a&b"},
                               "children": [
                                   {"tag": "circle",
                                    "attrs": {"cx": "5", "cy": "5",
                                              "r": "2"}}]},
                          ])
        with tempfile.TemporaryDirectory() as tmp:
            path = write_svg(doc, Path(tmp) / "nasty.svg")
            raw = path.read_text(encoding="utf-8")
            self.assertNotIn("<script>", raw)
            self.assertIn("&lt;script&gt;", raw)
            self.assertIn("&quot;", raw)
            self.assertIn("&amp;", raw)
            root = ET.parse(path).getroot()  # well-formed XML
            tags = [node.tag.rsplit("}", 1)[-1] for node in root.iter()]
            self.assertNotIn("script", tags)
            back = read_svg(path)
            self.assertEqual(back.elements[0]["attrs"]["data-note"],
                             nasty_attr)
            self.assertEqual(back.elements[1]["text"], nasty_text)
            self.assertEqual(back.elements[2]["attrs"]["id"], "a&b")
            self.assertEqual(back.view_box, '0 0 200 100" injected="1')

    def test_unsafe_tags_attrs_and_urls_rejected(self):
        bad_docs = [
            SvgDocument(elements=[{"tag": "script", "attrs": {},
                                   "text": "alert(1)"}]),
            SvgDocument(elements=[{"tag": "rect",
                                   "attrs": {"onload": "alert(1)"}}]),
            SvgDocument(elements=[{"tag": "rect",
                                   "attrs": {'x" injected': "1"}}]),
            SvgDocument(elements=[{"tag": "image",
                                   "attrs": {"href": "javascript:alert(1)"}}]),
            SvgDocument(elements=[{"tag": "text", "attrs": {},
                                   "text": "bad\x00char"}]),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for index, doc in enumerate(bad_docs):
                with self.subTest(index=index):
                    with self.assertRaises(ValueError):
                        write_svg(doc, Path(tmp) / f"bad{index}.svg")


class CapabilityHonestyTests(unittest.TestCase):
    def test_implemented_reflects_interchange_adapters(self):
        report = detect_capabilities()
        for ext, adapter in INTERCHANGE_ADAPTERS.items():
            entry = next(e for e in report.values()
                         if ext in e["extensions"])
            self.assertEqual(entry["status"], "implemented", ext)
            self.assertTrue(entry["available"])
            self.assertTrue(entry["import_supported"])
            self.assertTrue(entry["export_supported"])
            self.assertTrue(entry["tested"])
            self.assertIn(adapter["read"].__name__, entry["via"])
        for name in ("PNG", "JPEG", "WebP"):
            self.assertEqual(report[name]["status"], "implemented")

    def test_detected_module_or_cli_is_not_support(self):
        # Simulate pxr + usdcat being present: still not integrated.
        real_find_spec = __import__("importlib.util", fromlist=["x"]) \
            .find_spec

        def fake_find_spec(name, *args, **kwargs):
            if name == "pxr":
                return object()
            return real_find_spec(name, *args, **kwargs)

        with mock.patch("xsx.asset_library.importlib.util.find_spec",
                        side_effect=fake_find_spec), \
                mock.patch("xsx.asset_library.shutil.which",
                           return_value="/usr/bin/usdcat"):
            report = detect_capabilities()
            usd = report["USD"]
            self.assertEqual(usd["status"], "detected_not_integrated")
            self.assertTrue(usd["detected"])
            self.assertFalse(usd["available"])
            self.assertFalse(usd["import_supported"])
            self.assertFalse(usd["export_supported"])
            self.assertFalse(usd["tested"])
            self.assertIn("no USD adapter", usd["fallback"])
            with self.assertRaises(CapabilityUnavailable):
                require_capability("USD")

    def test_unsupported_and_require_and_convert(self):
        report = detect_capabilities()
        for name in ("USD", "Alembic", "OTIO", "OCIO", "EXR"):
            entry = report[name]
            self.assertIn(entry["status"],
                          ("detected_not_integrated", "unsupported"))
            self.assertFalse(entry["available"], name)
            self.assertTrue(entry["fallback"], name)
            with self.assertRaises(CapabilityUnavailable):
                require_capability(name)
        self.assertEqual(require_capability("obj")["status"],
                         "implemented")
        self.assertEqual(require_capability(".svg")["status"],
                         "implemented")
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "a.obj"
            src.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
            with self.assertRaises(CapabilityUnavailable):
                convert_asset(src, Path(tmp) / "a.usd")
            self.assertFalse((Path(tmp) / "a.usd").exists())


if __name__ == "__main__":
    unittest.main()

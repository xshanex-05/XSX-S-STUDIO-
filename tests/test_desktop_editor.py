"""Desktop editor: nine templates, 2D editing, contextual
properties, timeline/graph keyframes, undo/redo persistence, GUI."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
sys.path.insert(0, str(root / "platform/desktop"))
from xsx_desktop.controller import StudioController  # noqa: E402
from xsx.errors import ValidationError  # noqa: E402


def controller(td):
    return StudioController(Path(td) / "recent.json")


class TemplateTests(unittest.TestCase):
    def test_nine_templates_build_save_reopen(self):
        with tempfile.TemporaryDirectory() as td:
            c = controller(td)
            catalog = c.templates()
            self.assertEqual(len(catalog), 9)
            self.assertEqual(len({t["id"] for t in catalog}), 9)
            self.assertEqual({t["dimension"] for t in catalog},
                             {"2d", "3d", "hybrid"})
            for template in catalog:
                project = c.new_project("T " + template["id"],
                                        template=template["id"])
                self.assertEqual(project.dimension,
                                 template["dimension"], template["id"])
                project.validate()
                path = Path(td) / template["id"]
                c.save(path)
                reopened = controller(td)
                reopened.open_project(path)
                self.assertEqual(reopened.project.name,
                                 "T " + template["id"])
                # Sampling works for every template (viewport path).
                self.assertIsInstance(reopened.preview_state(), dict)
                self.assertIsInstance(reopened.viewport_items(), list)

    def test_unknown_template_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                controller(td).new_project("X", template="nope")


class TwoDEditingTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.c = controller(self.td.name)
        self.c.new_project("Edit", template="blank_2d")

    def tearDown(self):
        self.td.cleanup()

    def test_add_all_shape_kinds_and_text(self):
        for kind in ("rect", "circle", "ellipse", "polygon", "line"):
            element = self.c.add_shape(kind)
            self.assertEqual(element.kind, kind)
            self.assertEqual(self.c.selected, ("element2d", element.id))
        text = self.c.add_text("Hello XSX")
        self.assertEqual(text.text, "Hello XSX")
        self.c.set_element_text(text.id, "World", font_size=80)
        element = self.c.project.canvas.element(text.id)
        self.assertEqual((element.text, element.font_size), ("World", 80))
        ids = [e.id for e in self.c.project.canvas.elements]
        self.assertEqual(len(ids), len(set(ids)))

    def test_transform_color_layer_duplicate_delete(self):
        a = self.c.add_shape("rect", fill="#ff0000")
        self.assertEqual(a.fill, (1.0, 0.0, 0.0))
        self.c.set_element_transform(a.id, x=10, y=20, width=300,
                                     rotation_deg=15, opacity=0.5)
        element = self.c.project.canvas.element(a.id)
        self.assertEqual((element.x, element.width, element.opacity),
                         (10, 300, 0.5))
        self.c.set_element_color(a.id, fill="#00ff00", stroke="#0000ff")
        element = self.c.project.canvas.element(a.id)
        self.assertEqual(element.fill, (0.0, 1.0, 0.0))
        self.assertEqual(element.stroke, (0.0, 0.0, 1.0))

        order = [e.id for e in self.c.project.canvas.ordered_elements()]
        self.c.move_element_layer(order[-1], "back")
        self.assertEqual(
            self.c.project.canvas.ordered_elements()[0].id, order[-1])
        self.c.move_element_layer(order[-1], "front")
        self.assertEqual(
            self.c.project.canvas.ordered_elements()[-1].id, order[-1])

        copy = self.c.duplicate_element(a.id)
        self.assertNotEqual(copy.id, a.id)
        self.assertEqual(copy.bindings, {})
        self.c.delete_element(copy.id)
        with self.assertRaises(ValidationError):
            self.c.project.canvas.element(copy.id)

    def test_delete_reparents_children(self):
        self.c.new_project("Rig", template="2d_rigged_character")
        self.c.delete_element("upper_arm")
        forearm = self.c.project.canvas.element("forearm")
        self.assertEqual(forearm.parent_id, "body")
        self.c.project.validate()

    def test_element_at_hit_test_topmost(self):
        top = self.c.add_shape("rect", x=960, y=540, width=400,
                               height=400)
        canvas = self.c.project.canvas
        hit = self.c.element_at(960 / canvas.width, 540 / canvas.height)
        self.assertEqual(hit, top.id)
        self.assertIsNone(self.c.element_at(0.001, 0.001))

    def test_invalid_edits_roll_back(self):
        before = self.c.project.to_dict()
        with self.assertRaises(ValidationError):
            self.c.add_shape("star")
        element = self.c.project.canvas.elements[0]
        with self.assertRaises(Exception):
            self.c.set_element_color(element.id, fill="not-a-color")
        with self.assertRaises(Exception):
            self.c.set_element_transform(element.id, opacity=2.0)
        self.assertEqual(self.c.project.to_dict(), before)
        self.assertFalse(self.c.can_undo)


class PropertyTests(unittest.TestCase):
    def test_contextual_fields_and_coercion(self):
        with tempfile.TemporaryDirectory() as td:
            c = controller(td)
            c.new_project("Props", template="3d_character")
            camera_fields = {f["key"] for f in
                             c.property_fields("camera", "cam_main")}
            self.assertIn("lens_mm", camera_fields)
            self.assertNotIn("fill", camera_fields)
            c.set_property("camera", "cam_main", "lens_mm", "85")
            self.assertEqual(c.project.camera("cam_main").lens_mm, 85)
            c.set_property("camera", "cam_main", "position", "1, -5, 2")
            self.assertEqual(c.project.camera("cam_main").position,
                             (1.0, -5.0, 2.0))
            c.set_property("material", "floor_mat", "roughness", "0.25")
            material = next(m for m in c.project.materials
                            if m.name == "floor_mat")
            self.assertEqual(material.overrides["roughness"], 0.25)
            c.set_property("light", "key", "color", "#ff8800")
            light = next(l for l in c.project.lighting.lights
                         if l.name == "key")
            self.assertAlmostEqual(light.color[1], 0x88 / 255, places=3)
            c.set_property("character", "hero", "height_m", 1.8)
            self.assertEqual(c.project.character("hero").height_m, 1.8)

            c.new_project("Props2D", template="blank_2d")
            text = c.add_text("Hi")
            keys = {f["key"] for f in c.property_fields()}
            self.assertIn("text", keys)
            self.assertIn("fill", keys)
            c.set_property("element2d", text.id, "visible", "false")
            self.assertFalse(
                c.project.canvas.element(text.id).visible)
            c.set_property("element2d", text.id, "z", "7")
            self.assertEqual(c.project.canvas.element(text.id).z, 7)

    def test_readonly_and_unknown_property_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            c = controller(td)
            c.new_project("RO", template="blank_2d")
            element = c.project.canvas.elements[0]
            with self.assertRaises(ValidationError):
                c.set_property("element2d", element.id, "kind", "circle")
            with self.assertRaises(ValidationError):
                c.set_property("element2d", element.id, "nope", 1)


class KeyframeTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.c = controller(self.td.name)
        self.c.new_project("Keys", template="blank_2d")

    def tearDown(self):
        self.td.cleanup()

    def test_add_move_value_interp_delete(self):
        c = self.c
        c.add_keyframe("main", "shape_1.y", 0.0, 100.0, "linear")
        c.add_keyframe("main", "shape_1.y", 2.0, 300.0, "linear")
        curve = c.channel_curve("main", "shape_1.y", samples=5)
        # points are t=0..4; linear midpoint of the keys is t=1.
        self.assertAlmostEqual(curve["points"][1][1], 200.0, places=5)
        c.move_keyframe("main", "shape_1.y", 2.0, 4.0)
        c.set_keyframe_value("main", "shape_1.y", 4.0, 500.0)
        c.set_keyframe_interp("main", "shape_1.y", 0.0, "stepped")
        keys = c.project.motions_by_name["main"].tracks["shape_1.y"]
        self.assertEqual([(k.time, k.value, k.interp) for k in keys],
                         [(0.0, 100.0, "stepped"), (4.0, 500.0, "linear")])
        stepped = c.channel_curve("main", "shape_1.y", samples=5)
        self.assertAlmostEqual(stepped["points"][1][1], 100.0, places=5)
        c.delete_keyframe("main", "shape_1.y", 4.0)
        self.assertEqual(
            len(c.project.motions_by_name["main"].tracks["shape_1.y"]), 1)
        with self.assertRaises(ValidationError):
            c.delete_keyframe("main", "shape_1.y", 0.0)  # last key
        with self.assertRaises(ValidationError):
            c.set_keyframe_interp("main", "shape_1.y", 0.0, "wobbly")

    def test_new_motion_channel_and_timeline_rows(self):
        c = self.c
        c.add_keyframe("extra", "thing.opacity", 1.0, 0.5)
        self.assertIn("extra", c.project.motions_by_name)
        rows = c.timeline_rows()
        self.assertEqual(rows["duration"], c.project.duration)
        self.assertTrue(any(p["motion"] == "extra"
                            for layer in rows["layers"]
                            for p in layer["placements"]))
        self.assertTrue(any(t["channel"] == "thing.opacity"
                            for t in rows["tracks"]))


class UndoRedoTests(unittest.TestCase):
    def test_undo_redo_and_branch(self):
        with tempfile.TemporaryDirectory() as td:
            c = controller(td)
            c.new_project("Undo", template="blank_2d")
            shape = c.add_shape("circle")
            c.set_element_color(shape.id, fill="#ff0000")
            self.assertTrue(c.can_undo)
            c.undo()
            self.assertNotEqual(
                c.project.canvas.element(shape.id).fill, (1.0, 0.0, 0.0))
            c.undo()
            with self.assertRaises(ValidationError):
                c.project.canvas.element(shape.id)
            self.assertTrue(c.can_redo)
            c.redo()
            c.project.canvas.element(shape.id)  # back again
            c.undo()
            c.add_shape("rect")  # new branch clears redo
            self.assertFalse(c.can_redo)

    def test_transaction_groups_drag(self):
        with tempfile.TemporaryDirectory() as td:
            c = controller(td)
            c.new_project("Drag", template="blank_2d")
            element = c.project.canvas.elements[0]
            c.begin_transaction("Move")
            for i in range(5):
                c.move_element(element.id, 100 + i * 10, 100)
            self.assertTrue(c.end_transaction())
            c.undo()  # one undo for the whole drag
            self.assertNotEqual(
                c.project.canvas.element(element.id).x, 140)

    def test_undo_persists_across_save_reopen(self):
        with tempfile.TemporaryDirectory() as td:
            c = controller(td)
            c.new_project("Persist", template="blank_2d")
            shape = c.add_shape("circle")
            path = Path(td) / "proj"
            c.save(path)
            reopened = controller(td)
            reopened.open_project(path)
            self.assertTrue(reopened.can_undo)
            reopened.undo()
            with self.assertRaises(ValidationError):
                reopened.project.canvas.element(shape.id)
            self.assertTrue(reopened.can_redo)
            reopened.redo()
            reopened.project.canvas.element(shape.id)

    def test_run_code_undoable_and_rolls_back(self):
        with tempfile.TemporaryDirectory() as td:
            c = controller(td)
            c.new_project("Code", template="blank_2d")
            self.assertTrue(c.run_code("project.idea = 'from code'")["ok"])
            self.assertEqual(c.project.idea, "from code")
            c.undo()
            self.assertNotEqual(c.project.idea, "from code")
            failed = c.run_code("project.idea = 'partial'\nraise ValueError('x')")
            self.assertFalse(failed["ok"])
            self.assertNotEqual(c.project.idea, "partial")


@unittest.skipUnless(os.environ.get("DISPLAY"),
                     "GUI smoke needs a display (xvfb-run)")
class GuiSmokeTests(unittest.TestCase):
    def test_home_templates_and_editor_actions(self):
        import tkinter as tk
        from xsx_desktop.app import StudioApp
        with tempfile.TemporaryDirectory() as td:
            app = StudioApp(controller=controller(td))
            try:
                app.update_idletasks()
                self.assertEqual(len(app.template_buttons), 9)
                app.open_template("blank_2d", name="GUI Test")
                app.update_idletasks()
                app.add_shape("circle")
                app.update_idletasks()
                self.assertEqual(app.c.selected[0], "element2d")
                app.apply_property("x", "123")
                element = app.c.project.canvas.element(app.c.selected[1])
                self.assertEqual(element.x, 123)
                app.draw_timeline()
                app.draw_graph()
                self.assertTrue(app._timeline_geom["rows"])
                app.add_key_at_playhead()
                app.update_idletasks()
                self.assertIsNotNone(app.selected_key)
                app.delete_selected_key()
                app.undo()
                app.redo()
                app.show_home()
                app.update_idletasks()
            except tk.TclError as exc:
                self.skipTest(f"no usable display: {exc}")
            finally:
                app.destroy()


if __name__ == "__main__":
    unittest.main()

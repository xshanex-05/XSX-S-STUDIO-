"""Desktop V1 integration: panels' controller methods operate on
the active project and persist through save/reopen.

Covers draw stroke -> composite/export, node graph edit/evaluate,
TimelinePro/audio/comp edits affecting output, asset library
import/search/tags/thumbnail/missing/relink, DirectorQC on
generated frames, character/sim, dirty status, background jobs,
and a GUI smoke test (skipped cleanly without a display).
"""
import os
import struct
import sys
import tempfile
import unittest
import wave
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
sys.path.insert(0, str(root / "platform/desktop"))
from xsx_desktop.controller import StudioController  # noqa: E402
from xsx.errors import ValidationError  # noqa: E402


def controller(td):
    return StudioController(Path(td) / "recent.json")


def write_wav(path, seconds=1, rate=48000, value=8000):
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"".join(
            struct.pack("<h", value)
            for _ in range(int(seconds * rate))))
    return path


class IntegrationBase(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.dir = Path(self.td.name)
        self.c = controller(self.dir)
        self.c.new_project("Integration", dimension="2d")
        self.project_dir = self.dir / "proj"

    def tearDown(self):
        self.td.cleanup()

    def reopen(self):
        self.c.save(self.project_dir)
        fresh = controller(self.dir)
        fresh.open_project(self.project_dir)
        return fresh


class DrawIntegrationTests(IntegrationBase):
    def test_stroke_changes_composite_and_export(self):
        result = self.c.draw_stroke_composite(
            [(10, 10), (300, 200), (600, 80)], size=24,
            colour="#ff0000")
        self.assertTrue(result["changed"])
        composite = result["composite"]
        reds = sum(1 for pixel in composite.convert("RGB")
                   .getdata() if pixel[0] > 150 and pixel[1] < 90)
        self.assertGreater(reds, 50)
        exported = self.c.export_draw_png(self.dir / "draw.png")
        from PIL import Image
        with Image.open(exported) as image:
            self.assertEqual(image.size, composite.size)
        # Canonical bitmap mirror shows the same drawing when the
        # field exists; the cel composite is the source of truth.
        state = self.c.bitmap_state()
        if state["canonical_field"]:
            self.assertEqual(state["editor"]["width"],
                             composite.width)
        # One undo removes the stroke.
        self.c.undo()
        after = self.c.composite_cel(result["sequence_id"],
                                     result["cel_index"])
        self.assertNotEqual(after.tobytes(), composite.tobytes())

    def test_draw_persists_save_reopen(self):
        result = self.c.draw_stroke_composite(
            [(20, 20), (400, 300)], size=18, colour="#00ff00")
        fresh = self.reopen()
        composite = fresh.composite_cel(result["sequence_id"],
                                        result["cel_index"])
        greens = sum(1 for pixel in composite.convert("RGB")
                     .getdata()
                     if pixel[1] > 150 and pixel[0] < 90)
        self.assertGreater(greens, 20)


class NodeGraphIntegrationTests(IntegrationBase):
    def test_edit_evaluate_persist(self):
        self.c.add_node("animation.constant", "k")
        self.c.set_node_param("k", "value", "2.5")
        self.c.add_node("animation.ease", "e")
        connected = self.c.connect_first_compatible("k", "e")
        self.assertEqual(connected["to"], "e.t")
        evaluated = self.c.evaluate_node_graph(0.5)
        self.assertTrue(evaluated["ok"], evaluated)
        self.assertIn("k", evaluated["outputs"])
        self.c.move_node("k", 111, 55)
        self.c.disconnect_nodes("k", "value", "e", "t")
        self.assertEqual(self.c.node_graph_state()["connections"],
                         [])
        self.c.connect_nodes("k", "value", "e", "t")
        fresh = self.reopen()
        state = fresh.node_graph_state()
        self.assertEqual({n["id"] for n in state["nodes"]},
                         {"k", "e"})
        node_k = next(n for n in state["nodes"] if n["id"] == "k")
        self.assertEqual(node_k["params"]["value"], 2.5)
        self.assertEqual(node_k["position"], [111.0, 55.0])
        self.assertEqual(len(state["connections"]), 1)
        self.assertTrue(fresh.evaluate_node_graph(0)["ok"])
        # Preview state carries node outputs.
        self.assertIn("node_outputs", fresh.preview_state())
        fresh.delete_node("e")
        self.assertEqual(
            [n["id"] for n in fresh.node_graph_state()["nodes"]],
            ["k"])

    def test_incompatible_connect_reports_error(self):
        self.c.add_node("animation.constant", "a")
        self.c.add_node("animation.constant", "b")
        with self.assertRaises(ValidationError):
            self.c.connect_first_compatible("a", "b")


class TimelineAudioCompTests(IntegrationBase):
    def test_timeline_pro_affects_preview_and_persists(self):
        element = self.c.project.canvas.elements[0].id
        self.c.timeline_pro_add_key(f"{element}.x", 0, 0)
        self.c.timeline_pro_add_key(f"{element}.x", 1, 960)
        self.c.timeline_pro_add_clip("clip1", "main", 0, 2)
        self.c.timeline_pro_move_clip("clip1", 0.5)
        self.c.timeline_pro_add_marker(0.5, "beat")
        self.c.set_time(1)
        item = next(i for i in self.c.viewport_items()
                    if i["id"] == element)
        self.assertAlmostEqual(item["x"], 0.5, places=3)
        self.assertEqual(
            self.c.timeline_pro_sample()["values"][f"{element}.x"],
            960.0)
        fresh = self.reopen()
        state = fresh.timeline_pro_state()
        self.assertEqual(state["clips"][0]["start"], 0.5)
        self.assertEqual(state["markers"][0]["name"], "beat")
        fresh.timeline_pro_delete_key(f"{element}.x", 1)
        fresh.timeline_pro_delete_clip("clip1")
        self.assertEqual(fresh.timeline_pro_state()["clips"], [])

    def test_audio_workspace_syncs_and_mixdown(self):
        self.c.save(self.project_dir)
        wav = write_wav(self.dir / "tone.wav")
        record = self.c.asset_library_import(wav, tags=["music"])
        self.c.audio_ws_add_track("music1")
        self.c.audio_ws_add_clip("music1", "clipA", record["id"],
                                 start=0, duration=1)
        self.c.audio_ws_set_track("music1", gain_db=-6)
        self.c.audio_ws_set_master(-3)
        # Project audio (render/export model) mirrors the workspace.
        self.assertEqual(self.c.project.audio.master_gain_db, -3)
        self.assertEqual(self.c.project.audio.tracks[0].gain_db, -6)
        report = self.c.audio_ws_mixdown(self.dir / "mix.wav")
        self.assertEqual(report["frames"], 48000)
        self.assertTrue((self.dir / "mix.wav").is_file())
        fresh = self.reopen()
        state = fresh.audio_workspace_state()
        self.assertEqual(state["tracks"][0]["gain_db"], -6)
        self.assertEqual(state["master_gain_db"], -3)
        fresh.audio_ws_move_clip("music1", "clipA", 0.5)
        clip = fresh.audio_workspace_state()["tracks"][0]["clips"][0]
        self.assertEqual(clip["start_sample"], 24000)
        fresh.audio_ws_delete_clip("music1", "clipA")
        with self.assertRaises(ValidationError):
            fresh.audio_ws_mixdown(self.dir / "empty.wav")

    def test_comp_edits_affect_render_and_persist(self):
        self.c.draw_stroke_composite([(10, 10), (500, 400)],
                                     size=30, colour="#ff0000")
        self.c.comp_add_solid_layer("bg", "#102040")
        self.c.comp_add_cel_layer("cel")
        full = self.c.render_comp()
        self.c.comp_set_layer("cel", opacity=0.0)
        hidden = self.c.render_comp()
        self.assertNotEqual(full.tobytes(), hidden.tobytes())
        self.assertEqual(hidden.convert("RGB").getpixel((5, 5)),
                         (16, 32, 64))
        self.c.comp_set_layer("cel", opacity=1.0,
                              blend_mode="screen")
        exported = self.c.export_comp_png(self.dir / "comp.png")
        self.assertTrue(Path(exported).is_file())
        fresh = self.reopen()
        layers = fresh.comp_state()["layers"]
        self.assertEqual([layer["id"] for layer in layers],
                         ["bg", "cel"])
        self.assertEqual(layers[1]["blend_mode"], "screen")
        fresh.comp_move_layer("cel", 0)
        self.assertEqual(
            [layer["id"] for layer in
             fresh.comp_state()["layers"]], ["cel", "bg"])
        fresh.comp_delete_layer("bg")
        self.assertEqual(len(fresh.comp_state()["layers"]), 1)


class AssetLibraryTests(IntegrationBase):
    def test_import_search_tags_thumbnail_missing_relink(self):
        self.c.save(self.project_dir)
        from PIL import Image
        source = self.dir / "sprite.png"
        Image.new("RGBA", (64, 64), (200, 30, 30, 255)).save(source)
        record = self.c.asset_library_import(
            source, tags=["hero", "red"])
        self.assertFalse(record["missing"])
        self.assertIn(record["id"],
                      [a.id for a in self.c.project.assets])
        found = self.c.asset_library_state(query="hero")
        self.assertEqual([r["id"] for r in found["records"]],
                         [record["id"]])
        self.c.asset_library_set_tags(record["id"], ["villain"])
        self.assertEqual(
            self.c.asset_library_state(tag="villain")
            ["records"][0]["id"], record["id"])
        thumb = self.c.asset_library_thumbnail(record["id"])
        self.assertTrue(Path(thumb["thumbnail"]).is_file())
        self.assertEqual(thumb["thumbnail_kind"], "image")
        # Delete the imported copy: missing is reported, relink
        # finds the original by name+hash.
        imported = Path(record["resolved_path"])
        imported.unlink()
        state = self.c.asset_library_state(missing_only=True)
        self.assertIn(record["id"],
                      [r["id"] for r in state["records"]])
        report = self.c.asset_library_relink([self.dir])
        self.assertIn(record["id"], report["relinked"])
        self.assertFalse(
            self.c.asset_library_state()["records"][0]["missing"]
            if self.c.asset_library_state()["records"][0]["id"]
            == record["id"] else False)
        fresh = self.reopen()
        records = {r["id"]: r for r in
                   fresh.asset_library_state()["records"]}
        self.assertEqual(records[record["id"]]["tags"], ["villain"])
        fresh.asset_library_remove(record["id"])
        self.assertNotIn(
            record["id"],
            [r["id"] for r in
             fresh.asset_library_state()["records"]])


class QcCharacterSimTests(IntegrationBase):
    def test_qc_on_generated_frames_actionable(self):
        # Blank cel sequence: QC must flag the black frame with an
        # action, not pass silently.
        self.c.ensure_draw_target()
        result = self.c.run_qc()
        self.assertGreaterEqual(result["frames_checked"], 1)
        codes = {issue["code"] for issue in result["issues"]}
        self.assertIn("black_frame", codes)
        for issue in result["issues"]:
            self.assertTrue(issue["action"])
        # Draw bright content: black-frame error clears.
        self.c.draw_stroke_composite(
            [(0, 400), (800, 400)], size=400, colour="#ffffff")
        result = self.c.run_qc()
        self.assertNotIn("black_frame",
                         {i["code"] for i in result["issues"]})

    def test_character_add_validate_persist(self):
        added = self.c.character_add_from_template("Hero",
                                                   "humanoid")
        self.assertGreater(added["bone_count"], 10)
        self.assertTrue(added["validation"]["ok"])
        fresh = self.reopen()
        state = fresh.character_state()
        self.assertEqual([c["name"] for c in state["characters"]],
                         ["Hero"])
        self.assertTrue(fresh.character_validate("Hero")["ok"])
        fresh.character_remove("Hero")
        self.assertEqual(fresh.character_state()["characters"], [])

    def test_sim_config_run_and_honest_labels(self):
        added = self.c.sim_add_request("burst", "particles")
        self.assertTrue(added["runnable"])
        result = self.c.sim_run("burst", quality="preview")
        self.assertTrue(result["executed"])
        self.assertGreater(result["frames"], 0)
        # Unsupported kind: labelled Not, run fails loudly.
        self.c.sim_add_request("glow1", "glow")
        state = {r["id"]: r for r in self.c.sim_state()["requests"]}
        self.assertEqual(state["glow1"]["capability"]["status"],
                         "Not")
        with self.assertRaises(ValidationError):
            self.c.sim_run("glow1", quality="preview")
        fresh = self.reopen()
        self.assertEqual(
            {r["id"] for r in fresh.sim_state()["requests"]},
            {"burst", "glow1"})
        self.assertEqual(
            fresh.sim_state()["last_result"]["request_id"], "burst")


class StatusAndJobTests(IntegrationBase):
    def test_dirty_missing_and_storage_status(self):
        self.assertTrue(self.c.is_dirty)  # new, unsaved
        self.c.save(self.project_dir)
        self.assertFalse(self.c.is_dirty)
        self.c.add_node("animation.constant", "k")
        self.assertTrue(self.c.is_dirty)
        status = self.c.project_status()
        self.assertTrue(status["open"])
        self.assertEqual(status["errors"], [])
        self.assertIn("node_graph", status["storage"])

    def test_background_job_progress_and_cancel(self):
        def work(progress, cancelled):
            for step in range(5):
                progress(step + 1, 5, f"step {step}")
            return "done-value"
        job = self.c.run_background("test job", work)
        self.assertEqual(job.join(timeout=10), "done")
        self.assertEqual(job.result, "done-value")
        self.assertEqual(job.done, 5)

        def cancellable(progress, cancelled):
            import time
            for _ in range(100):
                if cancelled():
                    raise ValidationError("cancelled by test")
                time.sleep(0.01)
            return "finished"
        job = self.c.run_background("slow job", cancellable)
        job.cancel()
        self.assertEqual(job.join(timeout=10), "cancelled")


class GuiSmokeTests(unittest.TestCase):
    def test_panels_bound_to_project(self):
        if not os.environ.get("DISPLAY"):
            self.skipTest("no DISPLAY (run under Xvfb for GUI "
                          "smoke)")
        try:
            import tkinter as tk
            probe = tk.Tk()
            probe.destroy()
        except Exception as exc:
            self.skipTest(f"Tk unavailable: {exc}")
        from xsx_desktop.app import StudioApp
        with tempfile.TemporaryDirectory() as td:
            c = controller(td)
            app = StudioApp(c)
            try:
                app.open_template("blank_2d", name="GUI")
                app.update_idletasks()
                app.update()
                self.assertEqual(
                    set(app.v1_panels),
                    {"Nodes", "Draw", "Timeline Pro", "Audio",
                     "Comp", "Assets", "QC", "Character", "Sim"})
                self.assertIn("unsaved", app.status.cget("text"))
                # Select each tab; panel refreshes against project.
                for index in range(app.tabs.index("end")):
                    app.tabs.select(index)
                    app.update_idletasks()
                    app.update()
                # Draw through the panel: composite updates.
                draw = app.v1_panels["Draw"]
                before = draw._composite.tobytes()

                class Event:
                    x, y = 40, 40
                draw._start(Event())
                Event.x, Event.y = 160, 90
                draw._move(Event())
                draw._end(Event())
                app.update()
                self.assertNotEqual(draw._composite.tobytes(),
                                    before)
                self.assertIn("composite changed",
                              draw.status.cget("text"))
                # Node panel edits the project graph.
                nodes = app.v1_panels["Nodes"]
                nodes.type_var.set("animation.constant")
                nodes.add_node()
                self.assertEqual(
                    len(c.node_graph_state()["nodes"]), 1)
                nodes.evaluate()
                self.assertIn("Evaluated",
                              nodes.status.cget("text"))
                c.save(Path(td) / "proj")
                app.refresh()
                self.assertIn("saved", app.status.cget("text"))
                self.assertNotIn("*", app.title())
            finally:
                app.destroy()


if __name__ == "__main__":
    unittest.main()

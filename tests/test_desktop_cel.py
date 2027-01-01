"""Desktop 2D cel workflow: create/add/duplicate/delete/reorder,
hold + per-cel exposure, onion skin, playback, undo, persistence."""
import json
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


class CelEditingTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.c = controller(self.td.name)
        self.c.new_project("Cels", template="blank_2d")

    def tearDown(self):
        self.td.cleanup()

    def frames(self, seq="walk"):
        return list(self.c.project.canvas.cels[0].asset_ids) \
            if seq is None else \
            list(next(s for s in self.c.project.canvas.cels
                      if s.id == seq).asset_ids)

    def test_create_blank_add_duplicate_delete_reorder(self):
        c = self.c
        seq = c.create_cel_sequence("walk", blank_count=3,
                                    pose_fps=12, hold=2)
        self.assertEqual(len(seq.asset_ids), 3)
        self.assertEqual(c.selected, ("cel", "walk"))
        summary = c.cel_sequences()[0]
        self.assertEqual(summary["blank"], [True, True, True])
        self.assertEqual(summary["hold"], 2)
        # Blank slots are registered placeholder assets.
        for asset_id in seq.asset_ids:
            asset = c.project.asset(asset_id)
            self.assertEqual(asset.kind, "image")
            self.assertTrue(asset.metadata["cel_blank"])
        c.project.validate()

        added = c.add_cel("walk", blank=True, index=1)
        self.assertEqual(len(added.asset_ids), 4)
        c.duplicate_cel("walk", 0)
        frames = self.frames()
        self.assertEqual(frames[0], frames[1])
        removed = c.delete_cel("walk", 1)
        self.assertEqual(removed, frames[1])
        before = self.frames()
        c.move_cel("walk", 0, 2)
        self.assertEqual(self.frames(),
                         [before[1], before[2], before[0], before[3]])
        c.move_cel("walk", 1, 1)  # no-op keeps order
        self.assertEqual(self.frames(),
                         [before[1], before[2], before[0], before[3]])

    def test_create_from_existing_assets_and_replace(self):
        c = self.c
        c.new_project("Tpl", template="2d_frame_by_frame")
        seq = c.create_cel_sequence(
            "reuse", asset_ids=["cel_03", "cel_01", "cel_03"])
        self.assertEqual(seq.asset_ids, ("cel_03", "cel_01", "cel_03"))
        c.replace_cel_asset("reuse", 1, "cel_02")
        self.assertEqual(self.frames("reuse"),
                         ["cel_03", "cel_02", "cel_03"])
        with self.assertRaises(ValidationError):
            c.create_cel_sequence("bad", asset_ids=["missing_asset"])
        with self.assertRaises(ValidationError):
            c.create_cel_sequence("both", asset_ids=["cel_01"],
                                  blank_count=1)
        with self.assertRaises(ValidationError):
            c.create_cel_sequence("reuse", blank_count=1)

    def test_hold_timing_and_per_cel_exposure(self):
        c = self.c
        c.create_cel_sequence("walk", blank_count=3, pose_fps=12)
        c.set_cel_hold("walk", 2)  # on twos
        seq = c.project.canvas.cels[0]
        self.assertEqual((seq.hold, seq.duration), (2, 3 * 2 / 12))
        c.set_cel_timing("walk", pose_fps=24, loop=False)
        seq = c.project.canvas.cels[0]
        self.assertEqual((seq.pose_fps, seq.loop), (24.0, False))
        # Per-cel exposure = repeat run of that cel's asset.
        result = c.set_cel_exposure("walk", 1, 3)
        self.assertEqual(result["frames"], 3)
        self.assertEqual(len(self.frames()), 5)
        self.assertEqual(c.cel_exposure("walk", 2)["frames"], 3)
        self.assertEqual(c.cel_sequences()[0]["exposures"][1],
                         {"asset_id": self.frames()[1], "start": 1,
                          "frames": 3})
        c.set_cel_exposure("walk", 1, 1)
        self.assertEqual(len(self.frames()), 3)
        for bad in (0, -1, 1.5, True):
            with self.assertRaises(ValidationError):
                c.set_cel_exposure("walk", 0, bad)
        with self.assertRaises(ValidationError):
            c.set_cel_hold("walk", 0)

    def test_delete_last_cel_refused_sequence_delete_keeps_assets(self):
        c = self.c
        seq = c.create_cel_sequence("solo")  # default: 1 blank cel
        self.assertEqual(len(seq.asset_ids), 1)
        with self.assertRaises(ValidationError):
            c.delete_cel("solo", 0)
        asset_id = seq.asset_ids[0]
        c.delete_cel_sequence("solo")
        self.assertEqual(c.cel_sequences(), [])
        self.assertIsNone(c.selected)
        c.project.asset(asset_id)  # asset itself survives

    def test_invalid_edits_roll_back(self):
        c = self.c
        c.create_cel_sequence("walk", blank_count=2)
        before = c.project.to_dict()
        for call in (lambda: c.add_cel("walk"),
                     lambda: c.add_cel("walk", asset_id="nope"),
                     lambda: c.add_cel("ghost", blank=True),
                     lambda: c.duplicate_cel("walk", 5),
                     lambda: c.delete_cel("walk", -1),
                     lambda: c.move_cel("walk", 0, 9),
                     lambda: c.set_cel_timing("walk"),
                     lambda: c.onion_skin("walk", opacity=0)):
            with self.assertRaises((ValidationError, RuntimeError)):
                call()
        self.assertEqual(c.project.to_dict(), before)

    def test_3d_project_has_no_cel_canvas(self):
        self.c.new_project("Flat", template="blank_3d")
        with self.assertRaises(ValidationError):
            self.c.create_cel_sequence("walk", blank_count=2)


class OnionPlaybackTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.c = controller(self.td.name)
        self.c.new_project("Play", template="2d_frame_by_frame")
        # main_cels: cel_01..cel_08, pose 12fps, hold 2 (on twos).

    def tearDown(self):
        self.td.cleanup()

    def test_cel_at_and_playback_viewport(self):
        c = self.c
        self.assertEqual(c.cel_at("main_cels", 0.0),
                         {"sequence_id": "main_cels", "time": 0.0,
                          "index": 0, "asset_id": "cel_01"})
        # Each cel shows for hold/pose_fps = 1/6s.
        self.assertEqual(c.cel_at("main_cels", 0.2)["asset_id"],
                         "cel_02")
        self.assertEqual(c.cel_at("main_cels", 0.4)["index"], 2)
        # Loops past the end (8 cels * 1/6s = 1.333s).
        self.assertEqual(c.cel_at("main_cels", 1.4)["asset_id"],
                         "cel_01")
        c.set_time(0.4)
        self.assertEqual(c.preview_state()["cels"]["main_cels"],
                         "cel_03")
        cel_items = [i for i in c.viewport_items()
                     if i["kind"] == "cel"]
        self.assertEqual(len(cel_items), 1)
        self.assertEqual((cel_items[0]["asset_id"],
                          cel_items[0]["cel_index"],
                          cel_items[0]["opacity"]),
                         ("cel_03", 2, 1.0))

    def test_onion_skin_data_and_viewport_ghosts(self):
        c = self.c
        skin = c.onion_skin("main_cels", index=2, previous=2, next=1,
                            opacity=0.4)
        self.assertEqual(skin["current"]["asset_id"], "cel_03")
        self.assertEqual([e["asset_id"] for e in skin["previous"]],
                         ["cel_02", "cel_01"])
        self.assertAlmostEqual(skin["previous"][0]["opacity"], 0.4)
        self.assertAlmostEqual(skin["previous"][1]["opacity"], 0.24)
        self.assertEqual(skin["next"][0]["asset_id"], "cel_04")
        # Looping wraps at the ends.
        wrapped = c.onion_skin("main_cels", index=0)
        self.assertEqual(wrapped["previous"][0]["asset_id"], "cel_08")
        # Non-looping omits out-of-range neighbours.
        c.set_cel_timing("main_cels", loop=False)
        edge = c.onion_skin("main_cels", index=0)
        self.assertEqual(edge["previous"], [])
        self.assertEqual(c.cel_at("main_cels", 99)["asset_id"],
                         "cel_08")
        c.set_time(0.4)
        ghosts = [i for i in c.viewport_items(onion_skin=True)
                  if i["kind"] == "cel_onion"]
        self.assertEqual({(g["role"], g["asset_id"]) for g in ghosts},
                         {("previous", "cel_02"), ("next", "cel_04")})
        self.assertTrue(all(g["opacity"] < 1 for g in ghosts))
        plain = [i for i in c.viewport_items()
                 if i["kind"] == "cel_onion"]
        self.assertEqual(plain, [])


class PersistenceUndoTests(unittest.TestCase):
    def test_undo_redo_and_xsx_json_round_trip(self):
        with tempfile.TemporaryDirectory() as td:
            c = controller(td)
            c.new_project("Persist", template="blank_2d")
            c.create_cel_sequence("walk", blank_count=2, hold=2)
            c.add_cel("walk", blank=True)
            c.set_cel_exposure("walk", 0, 2)
            frames = list(c.project.canvas.cels[0].asset_ids)
            self.assertEqual(len(frames), 4)
            c.undo()  # exposure
            self.assertEqual(len(c.project.canvas.cels[0].asset_ids), 3)
            c.undo()  # add
            self.assertEqual(len(c.project.canvas.cels[0].asset_ids), 2)
            c.redo()
            c.redo()
            self.assertEqual(list(c.project.canvas.cels[0].asset_ids),
                             frames)

            path = Path(td) / "walk.xsx.json"
            c.save(path)
            manifest = json.loads(path.read_text())
            saved_cels = manifest["project"]["canvas"]["cels"]
            self.assertEqual(saved_cels[0]["id"], "walk")
            self.assertEqual(saved_cels[0]["asset_ids"], frames)
            self.assertEqual(saved_cels[0]["hold"], 2)

            reopened = controller(td)
            reopened.open_project(path)
            seq = reopened.project.canvas.cels[0]
            self.assertEqual(list(seq.asset_ids), frames)
            self.assertEqual(reopened.cel_at("walk", 0.0)["asset_id"],
                             frames[0])
            self.assertIn(("cel", "walk"), reopened.hierarchy())
            fields = {f["key"]: f for f in
                      reopened.property_fields("cel", "walk")}
            self.assertEqual(fields["frames"]["value"], 4)
            self.assertFalse(fields["frames"]["editable"])
            reopened.set_property("cel", "walk", "hold", "3")
            self.assertEqual(
                reopened.project.canvas.cels[0].hold, 3)
            reopened.select("cel", "walk")
            self.assertEqual(reopened.selected, ("cel", "walk"))

    def test_import_frame_files_as_sequence(self):
        with tempfile.TemporaryDirectory() as td:
            c = controller(td)
            c.new_project("Import", template="blank_2d")
            sources = []
            for i in range(1, 4):
                src = Path(td) / f"frame {i}.png"
                src.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes([i]))
                sources.append(src)
            with self.assertRaises(RuntimeError):
                c.import_cel_frames(sources)  # unsaved project
            c.save(Path(td) / "proj")
            seq = c.import_cel_frames(sources, sequence_id="run",
                                      hold=2)
            self.assertEqual(len(seq.asset_ids), 3)
            for asset_id in seq.asset_ids:
                asset = c.project.asset(asset_id)
                self.assertEqual(asset.kind, "image")
                self.assertTrue(
                    (Path(td) / "proj" / asset.path).is_file())
            # One undo removes the whole imported sequence.
            c.undo()
            self.assertEqual(c.cel_sequences(), [])
            c.redo()
            self.assertEqual(len(c.cel_sequences()), 1)
            # Append one more imported frame to the sequence.
            extra = Path(td) / "frame 4.png"
            extra.write_bytes(b"\x89PNG\r\n\x1a\n\x04")
            c.add_cel("run", source=extra, index=0)
            self.assertEqual(
                len(c.project.canvas.cels[0].asset_ids), 4)
            with self.assertRaises(ValidationError):
                c.import_cel_frames([Path(td) / "missing.png"])


if __name__ == "__main__":
    unittest.main()

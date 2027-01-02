"""Production 3D workflow: expanded Blender IPC, simulation
usability, asset library.

Run: python3 -m unittest tests.test_production_3d_sim_assets

No Blender binary is required: the IPC tests run a real socket
server (the production protocol code) with a fake-scene handler and
drive it through the production client, so auth, framing,
validation and request/response correlation are the real thing.
The Blender-side handlers in desktop_ipc.py are compile-checked
and asserted to cover every allowlisted command; executing them
needs `blender -b` (tests/test_blender_ipc_addon.py).
"""
import glob
import math
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from xsx import blender_ipc as ipc
from xsx.asset_library import AssetLibrary, detect_kind
from xsx.errors import ValidationError
from xsx.simulation import (
    bake_entry, bake_plan, build_bake_manifest, cache_status,
    invalidate_bake, rebake_entry, run_preview,
    simulation_capabilities, validate_simulation_settings)

ROOT = Path(__file__).resolve().parents[1]


class FakeScene:
    """Minimal scene double behind the real IPC server."""

    def __init__(self):
        self.objects = {}
        self.shots = []
        self.timeline = {"frame_current": 1, "frame_start": 1,
                         "frame_end": 48, "fps": 24.0}
        self.calls = []

    def _info(self, name):
        obj = self.objects[name]
        return {"name": name, "type": obj["type"],
                "location": obj["location"], "scale": obj["scale"],
                "collection": obj.get("collection"),
                "parent": obj.get("parent")}

    def __call__(self, command, params):
        self.calls.append((command, params))
        if command == "object.add":
            name = params.get("name") or "Obj"
            self.objects[name] = {
                "type": "MESH" if params["kind"] not in
                        ("CAMERA", "LIGHT", "EMPTY") else params["kind"],
                "location": params["location"],
                "scale": params.get("scale") or [1, 1, 1],
                "collection": params.get("collection")}
            return self._info(name)
        if command == "object.list":
            return {"objects": [self._info(n) for n in self.objects],
                    "count": len(self.objects),
                    "total": len(self.objects)}
        if command == "object.inspect":
            if params["name"] not in self.objects:
                raise ipc.IPCError("object not found", code="not_found")
            return self._info(params["name"])
        if command == "object.transform":
            obj = self.objects[params["name"]]
            for key in ("location", "scale"):
                if key in params:
                    obj[key] = params[key]
            return self._info(params["name"])
        if command == "object.organize":
            for name in params["names"]:
                if "collection" in params:
                    self.objects[name]["collection"] = \
                        params["collection"]
                if params.get("unparent"):
                    self.objects[name]["parent"] = None
                elif params.get("parent"):
                    self.objects[name]["parent"] = params["parent"]
            return {"objects": [self._info(n) for n in params["names"]],
                    "missing": []}
        if command == "object.delete":
            for name in params["names"]:
                self.objects.pop(name, None)
            return {"deleted": params["names"], "missing": []}
        if command == "character.create":
            name = params.get("name") or "XSX_Character"
            self.objects[name] = {"type": "MESH", "location": [0, 0, 0],
                                  "scale": [1, 1, 1]}
            self.objects[name + "_Rig"] = {
                "type": "ARMATURE", "location": [0, 0, 0],
                "scale": [1, 1, 1]}
            return {"name": name, "kind": params["kind"],
                    "bind": "bound"}
        if command == "rig.create":
            return {"name": params.get("name") or "XSX_Rig",
                    "type": "ARMATURE", "bones": ["root", "hips"]}
        if command == "rig.ik_fk":
            return {"bone": params.get("bone") or "forearm.L",
                    "ik_amount": params["ik_amount"]}
        if command == "rig.attach_prop":
            return {"prop": params["prop"],
                    "attached": not params["detach"]}
        if command in ("shapekey.list", "shapekey.add", "shapekey.set"):
            return {"mesh": params.get("mesh") or "Hero",
                    "shape_keys": [{"name": "Smile",
                                    "value": params.get("value", 0.0)}]}
        if command == "camera.create":
            return {"name": params.get("name") or "XSX_Camera",
                    "type": "CAMERA", "lens": params["lens"]}
        if command == "shot.create":
            self.shots.append({"name": params["name"],
                               "frame_start": params["frame_start"],
                               "frame_end": params["frame_end"]})
            return {"shots": self.shots}
        if command == "shot.list":
            return {"shots": self.shots}
        if command == "shot.activate":
            return {"shot": params["name"], "frame_current": 1}
        if command == "material.apply":
            return {"material": "XSX_" + params["preset"],
                    "applied": params.get("names") or []}
        if command == "lighting.apply":
            return {"preset": params["preset"], "lights": []}
        if command == "light.add":
            return {"name": "XSX_Light", "type": "LIGHT",
                    "energy": params["energy"]}
        if command == "timeline.get":
            return dict(self.timeline)
        if command == "timeline.set":
            self.timeline.update(params)
            return dict(self.timeline)
        if command == "code.execute":
            return {"ok": True, "output": "ran: " + params["source"]}
        if command == "simulation.apply":
            return {"kind": params["kind"],
                    "settings": params["settings"]}
        if command == "simulation.bake":
            return {"action": params["action"], "caches": [],
                    "baked": 0, "cache_count": 0}
        if command == "asset.import":
            return {"kind": "model", "path": params["path"],
                    "objects": []}
        return {"command": command, "params": params}


class IPCWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.scene = FakeScene()
        self.server = ipc.BlenderIPCServer(self.scene).start()
        self.addCleanup(self.server.stop)
        self.client = ipc.BlenderIPCClient(
            "127.0.0.1", self.server.port, self.server.token)
        self.addCleanup(self.client.close)

    def test_object_workflow_round_trip(self):
        c = self.client
        hero = c.add_object("CUBE", name="Hero", location=(0, 0, 1),
                            collection="Characters")
        self.assertEqual(hero["location"], [0.0, 0.0, 1.0])
        c.add_object("SPHERE", name="Ball", location=(2, 0, 0.5))
        self.assertEqual(c.list_objects()["total"], 2)
        moved = c.transform_object("Hero", location=(1, 0, 1),
                                   keyframe=True, frame=12)
        self.assertEqual(moved["location"], [1.0, 0.0, 1.0])
        organized = c.organize_objects(["Ball"], parent="Hero",
                                       collection="Props")
        self.assertEqual(organized["objects"][0]["parent"], "Hero")
        self.assertEqual(c.inspect_object("Ball")["collection"],
                         "Props")
        with self.assertRaises(ipc.IPCRemoteError) as ctx:
            c.inspect_object("Nope")
        self.assertEqual(ctx.exception.code, "not_found")
        self.assertEqual(c.delete_objects(["Ball"], confirm=True)
                         ["deleted"], ["Ball"])

    def test_character_rig_shapekey_camera_shot_look(self):
        c = self.client
        char = c.create_character(name="Hero")
        self.assertEqual(char["bind"], "bound")
        self.assertIn("Hero_Rig", [o["name"]
                                   for o in c.list_objects()["objects"]])
        self.assertEqual(c.create_rig(kind="QUADRUPED")["type"],
                         "ARMATURE")
        self.assertEqual(c.set_ik_fk(0.0, limb="ARM_L")["ik_amount"],
                         0.0)
        self.assertTrue(c.attach_prop("Sword", side="R")["attached"])
        self.assertFalse(c.attach_prop("Sword", detach=True)
                         ["attached"])
        self.assertEqual(c.set_shape_key("Smile", 0.8, mesh="Hero")
                         ["shape_keys"][0]["value"], 0.8)
        self.assertEqual(c.create_camera(lens=35)["lens"], 35.0)
        c.create_shot("Shot_01", frame_start=1, frame_end=24)
        self.assertEqual(c.list_shots()["shots"][0]["name"], "Shot_01")
        self.assertEqual(c.activate_shot("Shot_01")["shot"], "Shot_01")
        self.assertEqual(
            c.apply_material("ANIME_TOON", names=["Hero"],
                             base_color=(0.2, 0.4, 0.9))["applied"],
            ["Hero"])
        self.assertEqual(c.apply_lighting("DAYLIGHT")["preset"],
                         "DAYLIGHT")
        self.assertEqual(c.add_light(energy=900)["energy"], 900.0)

    def test_timeline_code_simulation_asset(self):
        c = self.client
        self.assertEqual(c.set_timeline(frame_current=10, fps=30)
                         ["fps"], 30.0)
        self.assertEqual(c.get_timeline()["frame_current"], 10)
        result = c.execute_code("print('hi')", confirm=True)
        self.assertTrue(result["ok"])
        applied = c.apply_simulation(
            "cloth", object="Hero",
            settings={"quality": 8, "pin_group": "pin"})
        self.assertEqual(applied["settings"]["quality"], 8)
        wind = c.apply_simulation(
            "wind", settings={"strength": 4.0, "direction": [1, 0, 0]})
        self.assertEqual(wind["kind"], "wind")
        self.assertEqual(c.simulation_bake("rebake")["action"],
                         "rebake")
        self.assertEqual(c.import_asset("/tmp/hero.glb")["kind"],
                         "model")

    def test_validation_rejects_dangerous_or_bad_params(self):
        c = self.client
        bad_calls = [
            lambda: c.execute_code("print(1)"),          # no confirm
            lambda: c.delete_objects(["Hero"]),          # no confirm
            lambda: c.transform_object("Hero"),          # nothing to do
            lambda: c.organize_objects(["Hero"]),        # nothing to do
            lambda: c.add_object("PYRAMID"),
            lambda: c.apply_material("CHROME"),
            lambda: c.apply_simulation("cloth", object="Hero",
                                       settings={"evil": 1}),
            lambda: c.apply_simulation(
                "rigid", object="Hero",
                settings={"body_type": "EXPLODE"}),
            lambda: c.import_asset("/tmp/script.py"),
            lambda: c.set_shape_key("Smile", 99),
            lambda: c.create_shot("S", frame_start=10, frame_end=2),
        ]
        for call in bad_calls:
            with self.assertRaises(ipc.IPCValidationError):
                call()
        # Nothing invalid reached the handler.
        self.assertEqual(self.scene.calls, [])

    def test_code_execute_requires_auth(self):
        bad = ipc.BlenderIPCClient(
            "127.0.0.1", self.server.port,
            ipc.generate_session_token())
        self.addCleanup(bad.close)
        with self.assertRaises(ipc.IPCAuthError):
            bad.execute_code("print('pwn')", confirm=True)
        self.assertEqual(self.scene.calls, [])

    def test_every_command_has_blender_handler(self):
        source = (ROOT / "studio_addon" / "xsx_studio"
                  / "desktop_ipc.py").read_text()
        compile(source, "desktop_ipc.py", "exec")  # syntax, no bpy run
        for command in ipc.COMMANDS:
            self.assertIn('"%s"' % command, source,
                          "desktop_ipc does not handle %s" % command)
        for module in ("simulation_ops.py",):
            compile((ROOT / "studio_addon" / "xsx_studio" / module)
                    .read_text(), module, "exec")


class SimulationTests(unittest.TestCase):
    def test_settings_validation(self):
        ok = validate_simulation_settings(
            "wind", {"strength": 3, "direction": [1, 0, 0]})
        self.assertEqual(ok["direction"], [1.0, 0.0, 0.0])
        validate_simulation_settings(
            "rigid", {"mass": 2, "collision_shape": "sphere",
                      "wind": [1, 0, 0]})
        for kind, settings in (
                ("rigid", {"mass": 0}),
                ("cloth", {"quality": 99}),
                ("hair", {"length": -1}),
                ("particles", {"nope": 1}),
                ("bogus", {})):
            with self.assertRaises(ValidationError, msg=(kind, settings)):
                validate_simulation_settings(kind, settings)

    def test_capability_honesty(self):
        caps = simulation_capabilities()
        self.assertTrue(caps["rigid"]["core_solver"])
        self.assertTrue(caps["smoke"]["core_solver"])
        self.assertIn("preview grade", caps["smoke"]["limitation"])
        self.assertIn("SPH-lite", caps["water"]["limitation"])
        self.assertFalse(caps["fire"]["core_solver"])
        self.assertFalse(caps["fire"]["preview"])
        with self.assertRaises(ValidationError):
            run_preview("fire", {}, frames=4)
        proxy = run_preview("fire", {}, frames=4, allow_proxy=True)
        self.assertTrue(proxy["proxy"])

    def test_previews_move_and_wind_pushes(self):
        rigid = run_preview("rigid", {"position": [0, 0, 2]},
                            frames=48)
        final = rigid["summaries"][-1]["bounds"]
        self.assertAlmostEqual(final["max"][2], 0.5, places=3)
        calm = run_preview("particles", {"rate": 30, "seed": 7},
                           frames=48)
        windy = run_preview(
            "wind", {"strength": 6, "direction": [1, 0, 0],
                     "rate": 30, "seed": 7}, frames=48)
        self.assertGreater(
            windy["summaries"][-1]["bounds"]["max"][0],
            calm["summaries"][-1]["bounds"]["max"][0])
        for kind in ("cloth", "hair", "smoke", "water"):
            result = run_preview(kind, {}, frames=12)
            self.assertGreater(result["summaries"][-1]["points"], 0,
                               kind)
        # Deterministic: identical settings, identical summary.
        again = run_preview("cloth", {"wind": [2, 0, 0]}, frames=12)
        twice = run_preview("cloth", {"wind": [2, 0, 0]}, frames=12)
        self.assertEqual(again["summaries"], twice["summaries"])

    def test_bake_invalidate_rebake_cache_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = build_bake_manifest(
                {"gravity": [0, 0, -9.81], "substeps": 4,
                 "time_scale": 1.0, "bake_start_frame": 1,
                 "bodies": [{"node_id": "ball", "kind": "rigid",
                             "mass_kg": 1.0, "parameters": {}}]},
                [{"id": "sparks", "kind": "particles", "start": 0,
                  "parameters": {"rate": 30}}],
                fps=24, duration=1.0)
            plan = bake_plan(manifest, tmp)
            self.assertEqual(sorted(plan["bake_in_core"]),
                             ["physics:ball", "vfx:sparks"])
            self.assertEqual(plan["bake_in_blender"], [])
            baked = bake_entry(manifest, "physics:ball", tmp)
            self.assertEqual(baked["status"], "fresh")
            self.assertTrue(Path(baked["frames_path"]).exists())
            status = cache_status(manifest, tmp)
            self.assertEqual(status["needs_bake"], ["vfx:sparks"])
            invalidated = invalidate_bake(manifest, "physics:ball",
                                          tmp)
            self.assertIn("bake.json", invalidated["removed"])
            self.assertEqual(invalidated["status"], "missing")
            rebaked = rebake_entry(manifest, "physics:ball", tmp)
            self.assertEqual(rebaked["status"], "fresh")
            # Fire entry: plan routes it to Blender, core refuses.
            fire = build_bake_manifest(
                {"bodies": []},
                [{"id": "flame", "kind": "fire", "start": 0,
                  "parameters": {}}], fps=24, duration=1.0)
            self.assertEqual(bake_plan(fire, tmp)["bake_in_blender"],
                             ["vfx:flame"])
            with self.assertRaises(ValidationError):
                bake_entry(fire, "vfx:flame", tmp)


class AssetLibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "project"
        self.incoming = Path(self.tmp.name) / "incoming"
        self.incoming.mkdir(parents=True)
        self.library = AssetLibrary(self.root)

    def _make_files(self):
        from PIL import Image
        image = self.incoming / "hero.png"
        Image.new("RGBA", (64, 48), (200, 40, 40, 255)).save(image)
        audio = self.incoming / "theme.wav"
        with wave.open(str(audio), "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(8000)
            frames = b"".join(
                struct.pack("<h", int(12000 * math.sin(i / 8)))
                for i in range(4000))
            handle.writeframes(frames)
        video = self.incoming / "clip.mp4"
        video.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64)
        model = self.incoming / "hero.obj"
        model.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
        fonts = glob.glob("/usr/share/fonts/**/*.ttf", recursive=True)
        font = Path(fonts[0]) if fonts else None
        return image, audio, video, model, font

    def test_register_search_thumbnail_place_persist(self):
        image, audio, video, model, font = self._make_files()
        img = self.library.import_asset(
            image, category="Characters", tags=["hero", "red"])
        aud = self.library.import_asset(audio, category="Music",
                                        tags="theme,loop")
        vid = self.library.register(video, category="Clips")
        mdl = self.library.register(model, category="Characters",
                                    tags=["hero"])
        self.assertEqual([r.kind for r in (img, aud, vid, mdl)],
                         ["image", "audio", "video", "model"])
        self.assertTrue((self.root / img.path).exists())  # copied in
        self.assertEqual(img.metadata["width"], 64)
        self.assertAlmostEqual(aud.metadata["duration_seconds"], 0.5)
        self.assertEqual(img.metadata["thumbnail_kind"], "image")
        self.assertEqual(aud.metadata["thumbnail_kind"], "waveform")
        self.assertIn(vid.metadata["thumbnail_kind"],
                      ("placeholder", "video_frame"))
        for record in self.library.records:
            thumb = self.root / record.thumbnail
            self.assertTrue(thumb.exists(), record.id)
            from PIL import Image as PILImage
            with PILImage.open(thumb) as opened:
                self.assertEqual(opened.format, "PNG")
        if font is not None:
            fnt = self.library.register(font, category="Fonts")
            self.assertEqual(fnt.kind, "font")
            self.assertEqual(fnt.metadata["thumbnail_kind"],
                             "font_specimen")
            self.assertIn("font_family", fnt.metadata)
        # Search / filter / counts.
        self.assertEqual(
            {r.id for r in self.library.search("hero")},
            {img.id, mdl.id})
        self.assertEqual(
            {r.id for r in self.library.search(tags=["hero"])},
            {img.id, mdl.id})
        self.assertEqual(
            [r.id for r in self.library.search(kind="audio")],
            [aud.id])
        self.assertEqual(self.library.categories()["Characters"], 2)
        self.assertEqual(self.library.tags()["hero"], 2)
        # Placement data.
        scene = {}
        placement = self.library.place_into_scene(
            mdl.id, scene, location=(1, 2, 0), collection="Heroes")
        self.assertEqual(scene["placements"][0], placement)
        timeline = {}
        clip = self.library.place_into_timeline(
            aud.id, timeline, frame_start=25, channel=2)
        self.assertEqual(timeline["clips"][0]["frame_start"], 25)
        with self.assertRaises(ValidationError):
            self.library.place_into_scene(aud.id)
        with self.assertRaises(ValidationError):
            self.library.place_into_timeline(img.id)
        # Persistence + project interchange.
        path = self.library.save()
        loaded = AssetLibrary.load(self.root, path)
        self.assertEqual([r.id for r in loaded.records],
                         [r.id for r in self.library.records])
        project_assets = loaded.to_project_assets()
        self.assertEqual(
            {a["id"]: a["kind"] for a in project_assets}[mdl.id],
            "mesh")
        self.assertTrue(all(a["sha256"] for a in project_assets))

    def test_missing_hash_relink_and_duplicates(self):
        image, audio, _video, _model, _font = self._make_files()
        img = self.library.import_asset(image)
        aud = self.library.register(audio)
        # Duplicate content returns the existing record.
        again = self.library.register(self.root / img.path)
        self.assertEqual(again.id, img.id)
        self.assertEqual(len(self.library.records), 2)
        # Missing + warning + relink by hash-verified name match.
        moved_dir = Path(self.tmp.name) / "moved"
        moved_dir.mkdir()
        moved = moved_dir / audio.name
        audio.rename(moved)
        self.assertEqual(self.library.verify()[aud.id], "missing")
        self.assertTrue(any(w["asset_id"] == aud.id
                            and w["level"] == "error"
                            for w in self.library.warnings()))
        report = self.library.relink([moved_dir])
        self.assertEqual(report["relinked"], [aud.id])
        self.assertEqual(self.library.verify()[aud.id], "ok")
        # Changed file -> hash mismatch warning.
        moved.write_bytes(b"changed")
        self.assertEqual(self.library.verify()[aud.id],
                         "hash_mismatch")
        self.assertEqual(detect_kind("x.glb"), "model")
        self.assertEqual(detect_kind("x.unknown"), "other")


if __name__ == "__main__":
    unittest.main()

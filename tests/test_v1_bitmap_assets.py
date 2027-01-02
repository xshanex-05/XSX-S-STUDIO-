"""V1 bitmap editor + asset library / interchange tests.

Real pixels, real files: strokes must change the composite, saved
projects must reload pixel-identical, exports must exist on disk,
and interchange formats must round-trip.

Run: python3 -m unittest tests.test_v1_bitmap_assets
"""
import json
import math
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image  # noqa: E402

from xsx.asset_library import (  # noqa: E402
    AssetLibrary, CapabilityUnavailable, Mesh, SvgDocument, WavData,
    capability_report, convert_asset, detect_capabilities,
    export_timeline_json, file_sha256, read_gltf, read_obj, read_svg,
    read_wav, require_capability, write_gltf, write_obj, write_svg,
    write_wav)
from xsx.bitmap_editor import (  # noqa: E402
    BitmapEditor, LockedLayerError, Selection, ViewTransform,
    ffmpeg_available)


def px(editor, x, y, cel=None):
    return editor.composite(cel).getpixel((x, y))


class BitmapTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()


class TestStrokes(BitmapTestCase):
    def test_brush_produces_pixels_size_opacity(self):
        ed = BitmapEditor(64, 48)
        touched = ed.brush_stroke([(10, 10), (50, 10)], size=8,
                                  color=(255, 0, 0, 255))
        self.assertGreater(touched, 100)
        self.assertEqual(px(ed, 30, 10), (255, 0, 0, 255))
        self.assertEqual(px(ed, 30, 30), (0, 0, 0, 0))
        dab = BitmapEditor(64, 48)                     # single soft dab
        dab.brush_stroke([(30, 10)], size=8, color=(255, 0, 0, 255))
        self.assertTrue(0 < px(dab, 30, 14)[3] < 255)  # feathered rim
        ed2 = BitmapEditor(32, 32, background=(255, 255, 255, 255))
        ed2.brush_stroke([(16, 16)], size=10, opacity=0.5,
                         color=(0, 0, 0, 255))
        r, g, b, a = px(ed2, 16, 16)
        self.assertTrue(110 < r < 145)
        self.assertEqual(a, 255)

    def test_pencil_hard_and_eraser(self):
        ed = BitmapEditor(64, 48)
        ed.pencil_stroke([(5, 24), (58, 24)], size=3, color="#00ff00")
        self.assertEqual(px(ed, 30, 24), (0, 255, 0, 255))
        self.assertEqual(px(ed, 30, 27)[3], 0)          # no soft halo
        ed.eraser_stroke([(30, 24)], size=10)
        self.assertEqual(px(ed, 30, 24)[3], 0)
        self.assertEqual(px(ed, 10, 24), (0, 255, 0, 255))
        with self.assertRaises(ValueError):
            ed.stroke([(0, 0)], tool="spray")
        with self.assertRaises(ValueError):
            ed.stroke([], tool="brush")


class TestLayers(BitmapTestCase):
    def test_visibility_opacity_lock_blend_order(self):
        ed = BitmapEditor(32, 32, background=(255, 255, 255, 255))
        bottom = ed.active_layer
        ed.fill_layer((255, 0, 0, 255), layer=bottom)
        top = ed.add_layer("blue")
        ed.fill_layer((0, 0, 255, 255), layer=top)
        self.assertEqual(px(ed, 5, 5), (0, 0, 255, 255))   # top wins
        ed.move_layer(top, 0)
        self.assertEqual(px(ed, 5, 5), (255, 0, 0, 255))   # reordered
        ed.move_layer(top, 1)
        ed.set_layer_visible(top, False)
        self.assertEqual(px(ed, 5, 5), (255, 0, 0, 255))
        ed.set_layer_visible(top, True)
        ed.set_layer_opacity(top, 0.5)
        r, g, b, a = px(ed, 5, 5)
        self.assertTrue(r > 100 and b > 100)
        ed.set_layer_opacity(top, 1.0)
        ed.set_layer_blend(top, "multiply")                # blue*red
        self.assertEqual(px(ed, 5, 5)[:3], (0, 0, 0))
        ed.set_layer_blend(top, "screen")
        self.assertEqual(px(ed, 5, 5)[:3], (255, 0, 255))
        with self.assertRaises(ValueError):
            ed.set_layer_blend(top, "vivid")
        ed.set_layer_locked(top, True)
        with self.assertRaises(LockedLayerError):
            ed.brush_stroke([(5, 5)], color=(0, 0, 0, 255))
        self.assertEqual(px(ed, 5, 5)[:3], (255, 0, 255))  # unchanged
        clone = ed.duplicate_layer(bottom)
        self.assertTrue(clone.name.endswith("copy"))
        self.assertFalse(clone.locked)
        ed.remove_layer(clone)
        self.assertEqual(len(ed.layers), 2)


class TestSelectionAndView(BitmapTestCase):
    def test_transform_move_scale_rotate_crop_clip(self):
        ed = BitmapEditor(64, 48)
        ed.pencil_stroke([(20, 20)], size=6, color=(255, 0, 0, 255))
        ed.set_selection(14, 14, 14, 14)
        ed.move_selection(20, 10)
        self.assertEqual(px(ed, 20, 20)[3], 0)             # vacated
        self.assertEqual(px(ed, 40, 30), (255, 0, 0, 255))  # moved
        self.assertEqual((ed.selection.x, ed.selection.y), (34, 24))
        ed.scale_selection(2.0)
        self.assertEqual(ed.selection.width, 28)
        self.assertGreater(px(ed, 40, 30)[3], 200)     # resampled centre
        ed.clear_selection()
        ed.set_selection(10, 10, 30, 10)
        ed.rotate_selection(90)
        self.assertEqual((ed.selection.width, ed.selection.height),
                         (10, 30))
        ed.crop_to_selection()
        self.assertEqual(ed.size, (10, 30))
        self.assertEqual(ed.composite().size, (10, 30))
        ed2 = BitmapEditor(40, 40)
        ed2.set_selection(0, 0, 10, 40)
        ed2.brush_stroke([(5, 20), (35, 20)], size=6,
                         color=(0, 0, 255, 255))
        self.assertEqual(px(ed2, 5, 20)[3], 255)
        self.assertEqual(px(ed2, 35, 20)[3], 0)            # clipped
        with self.assertRaises(ValueError):
            BitmapEditor(10, 10).move_selection(1, 1)

    def test_zoom_pan_fit_math(self):
        view = ViewTransform()
        view.fit(640, 360, 1280, 720)
        self.assertEqual((view.zoom, view.pan_x, view.pan_y), (2.0, 0, 0))
        view.fit(640, 360, 800, 600, margin=20)
        sx, sy = view.canvas_to_screen(320, 180)
        self.assertAlmostEqual(sx, 400)
        self.assertAlmostEqual(sy, 300)
        cx, cy = view.screen_to_canvas(*view.canvas_to_screen(12, 34))
        self.assertAlmostEqual(cx, 12)
        self.assertAlmostEqual(cy, 34)
        anchor = view.screen_to_canvas(400, 300)
        view.zoom_at(400, 300, 2.0)
        self.assertEqual(view.screen_to_canvas(400, 300), anchor)
        view.pan_by(15, -5)
        self.assertEqual(view.screen_to_canvas(415, 295), anchor)
        self.assertEqual(view.set_zoom(1000), view.max_zoom)
        ed = BitmapEditor(100, 50)
        self.assertEqual(ed.fit_to_viewport(200, 200), 2.0)
        self.assertEqual(ed.view.pan_y, 50)


class TestImportCelsOnion(BitmapTestCase):
    def test_import_png_jpeg_webp_and_sequence(self):
        for fmt, ext in (("PNG", "png"), ("JPEG", "jpg"), ("WEBP", "webp")):
            path = self.dir / f"img.{ext}"
            Image.new("RGB", (20, 20), (10, 200, 30)).save(path, fmt)
            ed = BitmapEditor(40, 40)
            layer = ed.import_image(path)
            self.assertEqual(layer.image.size, (40, 40))
            centre = px(ed, 20, 20)
            self.assertTrue(centre[1] > 150 and centre[3] == 255)
        bad = self.dir / "img.bmp"
        Image.new("RGB", (4, 4)).save(bad, "BMP")
        with self.assertRaises(ValueError):
            BitmapEditor(8, 8).import_image(bad)
        seq = self.dir / "seq"
        seq.mkdir()
        for i, colour in enumerate([(255, 0, 0), (0, 255, 0), (0, 0, 255)]):
            Image.new("RGB", (16, 16), colour).save(
                seq / f"frame_{i + 1}.png")
        ed = BitmapEditor(16, 16)
        cels = ed.import_sequence(seq)
        self.assertEqual((len(cels), len(ed.cels)), (3, 3))
        self.assertEqual(px(ed, 8, 8, cel=0)[0], 255)
        self.assertEqual(px(ed, 8, 8, cel=2)[2], 255)

    def test_cels_exposure_onion_skin(self):
        ed = BitmapEditor(48, 48)
        ed.pencil_stroke([(10, 10)], size=6, color=(255, 255, 255, 255))
        ed.add_cel(exposure=3)
        ed.pencil_stroke([(24, 24)], size=6, color=(255, 255, 255, 255))
        ed.add_cel()
        ed.pencil_stroke([(38, 38)], size=6, color=(255, 255, 255, 255))
        self.assertEqual(ed.total_frames, 5)
        self.assertEqual(ed.expanded_cel_indices(), [0, 1, 1, 1, 2])
        self.assertEqual(ed.frame_to_cel_index(3), 1)
        ed.set_exposure(0, 2)
        self.assertEqual(ed.total_frames, 6)
        ed.set_active_cel(1)
        ed.set_onion_skin(prev_count=1, next_count=1, prev_opacity=0.5,
                          next_opacity=0.5, prev_color=(255, 0, 0),
                          next_color=(0, 255, 0))
        onion = ed.onion_skin()
        self.assertTrue(onion.getpixel((10, 10))[0] > 80)   # red prev
        self.assertTrue(onion.getpixel((10, 10))[1] < 60)
        self.assertTrue(onion.getpixel((38, 38))[1] > 80)   # green next
        self.assertEqual(onion.getpixel((24, 24)), (255, 255, 255, 255))
        self.assertEqual(
            {(f["direction"], f["cel_index"]) for f in ed.onion_frames()},
            {("prev", 0), ("next", 2)})
        ed.set_onion_skin(enabled=False)
        self.assertEqual(ed.onion_skin().getpixel((10, 10))[3], 0)
        with self.assertRaises(ValueError):
            ed.set_exposure(0, 0)

    def test_undo_redo(self):
        ed = BitmapEditor(32, 32)
        self.assertFalse(ed.can_undo)
        self.assertFalse(ed.undo())
        ed.brush_stroke([(16, 16)], size=8, color=(255, 0, 0, 255))
        ed.add_layer("extra")
        self.assertTrue(ed.can_undo)
        self.assertEqual(len(ed.layers), 2)
        self.assertTrue(ed.undo())
        self.assertEqual(len(ed.layers), 1)
        self.assertEqual(px(ed, 16, 16)[3], 255)
        self.assertTrue(ed.undo())
        self.assertEqual(px(ed, 16, 16)[3], 0)
        self.assertTrue(ed.redo())
        self.assertEqual(px(ed, 16, 16), (255, 0, 0, 255))
        ed.brush_stroke([(4, 4)], size=4, color=(0, 0, 255, 255))
        self.assertFalse(ed.can_redo)


class TestPersistenceExport(BitmapTestCase):
    def test_save_load_json_plus_png_assets(self):
        ed = BitmapEditor(48, 32, name="shot", fps=12)
        ed.brush_stroke([(8, 8), (40, 8)], size=6, color=(255, 128, 0, 255))
        ed.add_layer("ink", opacity=0.75, blend_mode="multiply")
        ed.pencil_stroke([(24, 16)], size=5, color=(0, 0, 0, 255))
        ed.add_cel(exposure=2)
        ed.pencil_stroke([(10, 24)], size=5, color=(0, 0, 255, 255))
        ed.set_selection(2, 2, 10, 10)
        manifest = ed.save_project(self.dir / "shot.json")
        self.assertTrue(manifest.is_file())
        assets = sorted((self.dir / "shot_assets").glob("*.png"))
        self.assertEqual(len(assets), 3)
        data = json.loads(manifest.read_text())
        self.assertEqual(data["format"], "xsx-bitmap-project")
        self.assertEqual(data["fps"], 12)
        loaded = BitmapEditor.load_project(manifest)
        self.assertEqual(loaded.name, "shot")
        self.assertEqual(loaded.size, (48, 32))
        self.assertEqual(loaded.total_frames, 3)
        self.assertEqual(loaded.cels[0].layers[1].opacity, 0.75)
        self.assertEqual(loaded.cels[0].layers[1].blend_mode, "multiply")
        self.assertEqual(loaded.selection, Selection(2, 2, 10, 10))
        for cel in range(2):
            self.assertEqual(list(loaded.composite(cel).getdata()),
                             list(ed.composite(cel).getdata()))
        ed.save_project(self.dir / "projdir")
        self.assertEqual(
            BitmapEditor.load_project(self.dir / "projdir").name, "shot")
        assets[0].write_bytes(b"corrupt")
        with self.assertRaises(Exception):
            BitmapEditor.load_project(manifest)

    def test_export_png_sequence_and_mp4(self):
        ed = BitmapEditor(64, 48, fps=10)
        ed.fill_layer((255, 0, 0, 255))
        ed.add_cel(exposure=2)
        ed.fill_layer((0, 0, 255, 255))
        frames = ed.export_png_sequence(self.dir / "frames")
        self.assertEqual([f.name for f in frames],
                         ["frame_0000.png", "frame_0001.png",
                          "frame_0002.png"])
        self.assertEqual(Image.open(frames[0]).getpixel((5, 5))[:3],
                         (255, 0, 0))
        self.assertEqual(Image.open(frames[2]).getpixel((5, 5))[:3],
                         (0, 0, 255))
        self.assertEqual(
            len(ed.export_png_sequence(self.dir / "cels",
                                       expand_exposure=False)), 2)
        if ffmpeg_available():
            movie = ed.export_mp4(self.dir / "out.mp4")
            self.assertTrue(movie.is_file())
            self.assertGreater(movie.stat().st_size, 1000)
            if shutil.which("ffprobe"):
                probe = subprocess.run(
                    ["ffprobe", "-v", "error", "-select_streams", "v:0",
                     "-show_entries",
                     "stream=codec_name,width,height",
                     "-of", "json", str(movie)],
                    capture_output=True, text=True)
                stream = json.loads(probe.stdout)["streams"][0]
                self.assertEqual(stream["codec_name"], "h264")
                self.assertEqual((stream["width"], stream["height"]),
                                 (64, 48))
        else:  # pragma: no cover
            with self.assertRaises(RuntimeError):
                ed.export_mp4(self.dir / "out.mp4")
        with self.assertRaises(RuntimeError):   # honest when missing
            ed.export_mp4(self.dir / "x.mp4",
                          ffmpeg="/nonexistent/ffmpeg")


def make_png(path, colour=(200, 40, 40), size=(64, 32)):
    Image.new("RGB", size, colour).save(path)
    return path


class LibraryTestCase(BitmapTestCase):
    def setUp(self):
        super().setUp()
        self.library = AssetLibrary(self.dir / "local",
                                    self.dir / "global")


class TestAssetLibrary(LibraryTestCase):
    def test_import_search_tags_categories_scopes(self):
        lib = self.library
        hero = lib.import_asset(make_png(self.dir / "hero.png"),
                                tags=["character", "red"],
                                category="sprites")
        self.assertEqual((hero.kind, hero.scope), ("image", "local"))
        self.assertEqual(hero.sha256, file_sha256(hero.path))
        self.assertIn("sprites", hero.path)
        lib.import_asset(make_png(self.dir / "bg.png", (0, 0, 200)),
                         name="background", tags=["env"], category="bg",
                         scope="global")
        self.assertEqual([r.name for r in lib.search("hero")], ["hero"])
        self.assertEqual(
            [r.name for r in lib.search("", tags=["character"])], ["hero"])
        self.assertEqual(lib.search("missing"), [])
        self.assertEqual(sorted(lib.categories()), ["bg", "sprites"])
        self.assertEqual(lib.all_tags(), ["character", "env", "red"])
        lib.add_tags(hero.id, ["boss"])
        lib.remove_tags(hero.id, ["red"])
        self.assertEqual(set(lib.get(hero.id).tags), {"character", "boss"})
        lib.set_category(hero.id, "characters")
        self.assertEqual(lib.list_assets(category="characters")[0].id,
                         hero.id)
        promoted = lib.promote_to_global(hero.id)
        self.assertEqual(promoted.scope, "global")
        self.assertEqual(lib.get_by_name("hero").scope, "local")
        self.assertEqual(lib.get_by_name("hero", scope="global").id,
                         promoted.id)
        reopened = AssetLibrary(self.dir / "local", self.dir / "global")
        self.assertEqual(reopened.get(hero.id).name, "hero")
        self.assertEqual(reopened.get(promoted.id).scope, "global")

    def test_thumbnails_image_wav_obj_placeholder(self):
        lib = self.library
        img = lib.import_asset(
            make_png(self.dir / "a.png", size=(200, 100)))
        thumb = lib.thumbnail(img.id, size=(64, 64))
        self.assertTrue(thumb.is_file())
        self.assertEqual(Image.open(thumb).size, (64, 64))
        self.assertEqual(lib.thumbnail(img.id, size=(64, 64)), thumb)
        wav_path = self.dir / "tone.wav"
        write_wav(WavData.from_samples(
            [int(10000 * math.sin(i / 10)) for i in range(4410)],
            sample_rate=44100), wav_path)
        tone = lib.import_asset(wav_path, category="audio")
        self.assertEqual(Image.open(lib.thumbnail(tone.id)).size,
                         (128, 128))
        obj_path = self.dir / "tri.obj"
        write_obj(Mesh(vertices=[(0, 0, 0), (1, 0, 0), (0, 1, 0)],
                       faces=[(0, 1, 2)]), obj_path)
        mesh = lib.import_asset(obj_path, category="meshes")
        self.assertTrue(lib.thumbnail(mesh.id).is_file())
        note = self.dir / "notes.txt"
        note.write_text("hello")
        other = lib.import_asset(note)
        self.assertTrue(lib.thumbnail(other.id).is_file())

    def test_duplicates_missing_relink(self):
        lib = self.library
        a = lib.import_asset(make_png(self.dir / "one.png"), name="one")
        b = lib.import_asset(make_png(self.dir / "two.png"), name="two")
        self.assertEqual(a.sha256, b.sha256)
        groups = lib.find_duplicates()
        self.assertEqual(len(groups), 1)
        self.assertEqual({r.name for r in groups[0]}, {"one", "two"})
        self.assertTrue(lib.verify_hash(a.id))
        moved = self.dir / "elsewhere" / "one.png"
        moved.parent.mkdir()
        shutil.move(a.path, moved)
        self.assertEqual(lib.check_missing()[0].id, a.id)
        with self.assertRaises(FileNotFoundError):
            lib.thumbnail(a.id)
        found = lib.search_relink(a.id, self.dir / "elsewhere")
        self.assertIsNotNone(found)
        self.assertFalse(found.missing)
        self.assertTrue(lib.verify_hash(a.id))
        other = make_png(self.dir / "diff.png", colour=(1, 2, 3))
        with self.assertRaises(ValueError):
            lib.relink(a.id, other, verify_hash=True)

    def test_dependencies_and_versioning(self):
        lib = self.library
        texture = lib.import_asset(make_png(self.dir / "tex.png"),
                                   name="texture")
        material = self.dir / "mat.json"
        material.write_text("{}")
        mat = lib.import_asset(material, name="material",
                               dependencies=[texture.id])
        self.assertEqual([r.id for r in lib.dependencies_of(mat.id)],
                         [texture.id])
        self.assertEqual([r.id for r in lib.dependents_of(texture.id)],
                         [mat.id])
        with self.assertRaises(ValueError):
            lib.add_dependency(texture.id, mat.id)       # cycle
        with self.assertRaises(ValueError):
            lib.remove_asset(texture.id)                 # depended on
        self.assertEqual(lib.missing_dependencies(), [])
        v1_hash = texture.sha256
        lib.update_asset(texture.id,
                         make_png(self.dir / "tex2.png", (0, 200, 0)))
        record = lib.get(texture.id)
        self.assertEqual(record.version, 2)
        self.assertNotEqual(record.sha256, v1_hash)
        self.assertEqual(
            [h["version"] for h in lib.version_history(texture.id)],
            [1, 2])
        lib.rollback(texture.id, 1)
        record = lib.get(texture.id)
        self.assertEqual(record.version, 3)
        self.assertEqual(record.sha256, v1_hash)
        self.assertTrue(lib.verify_hash(texture.id))


def sample_mesh():
    return Mesh(
        name="quad",
        vertices=[(0.0, 0.0, 0.0), (1.0, 0.0, 0.0),
                  (1.0, 1.0, 0.0), (0.0, 1.0, 0.0)],
        faces=[(0, 1, 2, 3)],
        uvs=[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
        normals=[(0.0, 0.0, 1.0)] * 4,
        face_uvs=[(0, 1, 2, 3)], face_normals=[(0, 1, 2, 3)],
        material="paper")


class TestInterchange(BitmapTestCase):
    def test_obj_roundtrip(self):
        mesh = sample_mesh()
        back = read_obj(write_obj(mesh, self.dir / "quad.obj"))
        self.assertEqual(back.vertices, mesh.vertices)
        self.assertEqual(back.faces, mesh.faces)         # quad kept
        self.assertEqual(back.uvs, mesh.uvs)
        self.assertEqual(back.normals, mesh.normals)
        self.assertEqual(back.face_uvs, mesh.face_uvs)
        self.assertEqual(back.material, "paper")

    def test_gltf_roundtrip_and_conversion(self):
        mesh = sample_mesh()
        path = write_gltf(mesh, self.dir / "quad.gltf")
        self.assertEqual(json.loads(path.read_text())["asset"]["version"],
                         "2.0")
        back = read_gltf(path)
        self.assertEqual(set(back.vertices), set(mesh.vertices))
        self.assertEqual(len(back.faces), 2)             # triangulated
        self.assertTrue(back.uvs and back.normals)
        lo, hi = back.bounds()
        self.assertEqual((lo, hi), ((0.0, 0.0, 0.0), (1.0, 1.0, 0.0)))
        converted = convert_asset(path, self.dir / "quad2.obj")
        self.assertEqual(read_obj(converted).faces, back.faces)
        obj_path = write_obj(mesh, self.dir / "quad.obj")
        gltf_path = convert_asset(obj_path, self.dir / "quad2.gltf")
        self.assertEqual(len(read_gltf(gltf_path).faces), 2)

    def test_svg_roundtrip(self):
        doc = SvgDocument(width=200, height=100, elements=[
            {"tag": "rect", "attrs": {"x": "10", "y": "10", "width": "50",
                                      "height": "30", "fill": "#ff0000"}},
            {"tag": "circle", "attrs": {"cx": "100", "cy": "50", "r": "20"}},
            {"tag": "path",
             "attrs": {"d": "M0 0 L10 10 Z", "stroke": "black"}},
            {"tag": "g", "attrs": {"id": "grp"}, "children": [
                {"tag": "line", "attrs": {"x1": "0", "y1": "0",
                                           "x2": "5", "y2": "5"}}]},
            {"tag": "text", "attrs": {"x": "5", "y": "90"},
             "text": "hello"},
        ])
        path = write_svg(doc, self.dir / "scene.svg")
        back = read_svg(path)
        self.assertEqual((back.width, back.height), (200, 100))
        self.assertEqual([e["tag"] for e in back.elements],
                         ["rect", "circle", "path", "g", "text"])
        self.assertEqual(back.elements[0]["attrs"]["fill"], "#ff0000")
        self.assertEqual(back.elements[3]["children"][0]["tag"], "line")
        self.assertEqual(back.elements[4]["text"], "hello")
        again = convert_asset(path, self.dir / "scene2.svg")
        self.assertEqual(read_svg(again).elements, back.elements)

    def test_wav_roundtrip(self):
        samples = [int(12000 * math.sin(i / 8)) for i in range(2205)]
        wav = WavData.from_samples(samples, sample_rate=22050)
        back = read_wav(write_wav(wav, self.dir / "tone.wav"))
        self.assertEqual((back.sample_rate, back.channels), (22050, 1))
        self.assertEqual(back.frames, wav.frames)        # byte-exact
        self.assertEqual(back.samples(), samples)
        self.assertAlmostEqual(back.duration_seconds, 0.1)
        stereo = WavData.from_samples([100, -100, 200, -200], channels=2)
        self.assertEqual(stereo.samples(0), [100, 200])
        self.assertEqual(stereo.samples(1), [-100, -200])

    def test_capability_detection_honest_fallbacks(self):
        report = detect_capabilities()
        # Implemented adapters plus honest probe-only formats; a
        # detected external tool must never read as supported.
        self.assertTrue({"USD", "Alembic", "OTIO", "OCIO", "EXR",
                         "OBJ", "glTF", "SVG", "WAV"} <= set(report))
        for name, entry in report.items():
            if entry["status"] == "implemented":
                self.assertTrue(entry["available"] and entry["tested"])
                self.assertTrue(entry["import_supported"])
            else:
                self.assertIn(entry["status"],
                              ("detected_not_integrated", "unsupported"))
                self.assertFalse(entry["available"])
                self.assertFalse(entry["import_supported"])
                self.assertFalse(entry["export_supported"])
            if entry["available"]:
                self.assertTrue(entry["via"])
                self.assertIsNone(entry["fallback"])
            else:
                self.assertIsNone(entry["via"])
                self.assertTrue(entry["fallback"])
                with self.assertRaises(CapabilityUnavailable) as ctx:
                    require_capability(name)
                self.assertEqual(ctx.exception.fallback, entry["fallback"])
        self.assertEqual(set(capability_report()), set(report))
        src = make_png(self.dir / "a.png")
        if not report["EXR"]["available"]:
            with self.assertRaises(CapabilityUnavailable):
                convert_asset(src, self.dir / "a.exr")
            self.assertFalse((self.dir / "a.exr").exists())
        timeline = export_timeline_json(
            [{"name": "shot1", "duration": 48},
             {"name": "shot2", "duration": 24, "source": "shot2.png"}],
            self.dir / "timeline.json", fps=24)
        data = json.loads(timeline.read_text())
        self.assertEqual(data["clips"][1]["start"], 48)
        self.assertEqual(data["clips"][0]["duration"], 48)
        with self.assertRaises(ValueError):
            convert_asset(src, self.dir / "a.obj")


if __name__ == "__main__":
    unittest.main()

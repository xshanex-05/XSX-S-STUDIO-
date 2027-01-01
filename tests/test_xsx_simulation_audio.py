"""Physics/VFX/cloth/hair spec validation, audio timeline ops,
ffmpeg mux and simulation bake manifest tests."""
import json
import math
import shutil
import struct
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path

from xsx import (Asset, AudioClipSpec, AudioSpec, AudioTrackSpec,
                 ExportSpec, FrameRange, PhysicsBodySpec, PhysicsSpec,
                 Project, RenderSpec, Scene, SceneGraph, Node, VFXSpec,
                 ValidationError, bake_status, build_bake_manifest,
                 diff_bake_manifests, ffmpeg_mux_command,
                 load_bake_manifest, parse_ffprobe, record_bake, render,
                 validate_physics_parameters, validate_vfx_parameters,
                 write_bake_manifest)


def make_audio():
    return AudioSpec(
        tracks=[
            AudioTrackSpec(id="music", kind="music", gain_db=-6.0,
                           pan=-0.5, clips=[
                               AudioClipSpec(
                                   id="theme", asset_id="theme_wav",
                                   start=0.5, source_in=1.0, duration=2.0,
                                   fade_in=0.25, fade_out=0.5)]),
            AudioTrackSpec(id="voice", kind="dialogue", clips=[
                AudioClipSpec(id="line1", asset_id="voice_wav",
                              start=1.0, duration=1.0)]),
        ], master_gain_db=-3.0)


class TestAudioTimeline(unittest.TestCase):
    def test_legacy_track_is_implicit_clip(self):
        track = AudioTrackSpec(id="sting", asset_id="s", start=1.5,
                               loop=True)
        clips = track.effective_clips()
        self.assertEqual(len(clips), 1)
        self.assertEqual((clips[0].id, clips[0].start, clips[0].loop),
                         ("sting_main", 1.5, True))

    def test_add_clip_materializes_legacy_clip(self):
        audio = AudioSpec(tracks=[AudioTrackSpec(
            id="music", asset_id="m", start=1.0)])
        audio.add_clip("music", AudioClipSpec(id="c2", asset_id="x",
                                              start=5.0, duration=2.0))
        self.assertEqual([c.id for c in audio.tracks[0].clips],
                         ["music_main", "c2"])

    def test_move_trim_split_duplicate_remove(self):
        audio = make_audio()
        audio.move_clip("voice", "line1", 2.0)
        self.assertEqual(audio.track("voice").clip("line1").start, 2.0)
        audio.trim_clip("voice", "line1", source_in=0.5, duration=0.75)
        clip = audio.track("voice").clip("line1")
        self.assertEqual((clip.source_in, clip.duration), (0.5, 0.75))
        left, right = audio.split_clip("music", "theme", 1.5)
        self.assertEqual((left.duration, left.fade_in, left.fade_out),
                         (1.0, 0.25, 0.0))
        self.assertEqual((right.id, right.start, right.source_in,
                          right.duration, right.fade_out),
                         ("theme_b", 1.5, 2.0, 1.0, 0.5))
        audio.duplicate_clip("voice", "line1", "line2", 4.0)
        self.assertEqual(audio.track("voice").clip("line2").start, 4.0)
        audio.remove_clip("voice", "line2")
        with self.assertRaises(ValidationError):
            audio.track("voice").clip("line2")

    def test_split_validation(self):
        audio = make_audio()
        with self.assertRaises(ValidationError):  # outside clip
            audio.split_clip("music", "theme", 99.0)
        audio.add_clip("voice", AudioClipSpec(id="open", asset_id="v",
                                              start=10.0))
        with self.assertRaises(ValidationError):  # open-ended
            audio.split_clip("voice", "open", 11.0)

    def test_clip_validation(self):
        with self.assertRaises(ValidationError):  # fades exceed duration
            AudioClipSpec(id="c", duration=1.0, fade_in=0.8, fade_out=0.8)
        with self.assertRaises(ValidationError):  # gain out of range
            AudioClipSpec(id="c", gain_db=40.0)
        with self.assertRaises(ValidationError):  # pan out of range
            AudioTrackSpec(id="t", pan=2.0)
        with self.assertRaises(ValidationError):  # duplicate clip ids
            AudioSpec(tracks=[
                AudioTrackSpec(id="a", clips=[AudioClipSpec(id="c")]),
                AudioTrackSpec(id="b", clips=[AudioClipSpec(id="c")])])

    def test_solo_mute_and_clips_at(self):
        audio = make_audio()
        self.assertEqual(
            [c.id for _t, c in audio.clips_at(1.25)], ["theme", "line1"])
        audio.track("voice").solo = True
        self.assertEqual([t.id for t in audio.audible_tracks()], ["voice"])
        audio.track("voice").muted = True
        self.assertEqual(audio.audible_tracks(), [])
        self.assertEqual(audio.end_time(), 0.0)

    def test_roundtrip(self):
        audio = make_audio()
        again = AudioSpec.from_dict(audio.to_dict())
        self.assertEqual(again.to_dict(), audio.to_dict())
        legacy = AudioTrackSpec.from_dict(
            {"id": "old", "kind": "music", "asset_id": "a", "start": 2.0})
        self.assertEqual(legacy.effective_clips()[0].start, 2.0)


class TestSpecValidation(unittest.TestCase):
    def test_vfx_parameters_normalized(self):
        effect = VFXSpec(id="pollen", kind="particles",
                         parameters={"count": 400,
                                     "drift": (0.1, 0.0, 0.02)})
        self.assertEqual(effect.parameters["drift"], [0.1, 0.0, 0.02])
        cloth = VFXSpec(id="cape", kind="cloth", parameters={
            "quality": 8, "mass": 0.4, "pin_group": "pin",
            "self_collision": True})
        self.assertEqual(cloth.parameters["quality"], 8)
        hair = VFXSpec(id="mane", kind="hair", parameters={
            "count": 2000, "length": 0.3, "dynamics": True})
        self.assertTrue(hair.parameters["dynamics"])

    def test_vfx_parameters_rejected(self):
        for kind, params in (
                ("cloth", {"bogus": 1}),
                ("hair", {"count": 0}),
                ("particles", {"count": 1.5}),
                ("particles", {"emit_from": "edges"}),
                ("glow", {"color": [2.0, 0.0, 0.0]}),
                ("weather", {"wind": [1.0, 2.0]}),
                ("smoke", {"resolution": 4})):
            with self.assertRaises(ValidationError, msg=(kind, params)):
                validate_vfx_parameters(kind, params)

    def test_custom_vfx_must_be_json(self):
        ok = validate_vfx_parameters("custom", {"note": "x", "n": [1, 2]})
        self.assertEqual(ok["note"], "x")
        with self.assertRaises(ValidationError):
            validate_vfx_parameters("custom", {"bad": float("nan")})

    def test_physics_parameters(self):
        body = PhysicsBodySpec(
            node_id="cape_node", kind="cloth", linear_damping=0.2,
            parameters={"quality": 10, "pin_group": "shoulders"})
        self.assertEqual(body.parameters["pin_group"], "shoulders")
        self.assertEqual(
            PhysicsBodySpec.from_dict(body.to_dict()).to_dict(),
            body.to_dict())
        with self.assertRaises(ValidationError):
            validate_physics_parameters("rigid", {"quality": 5})
        with self.assertRaises(ValidationError):
            PhysicsBodySpec(node_id="n", linear_damping=2.0)
        with self.assertRaises(ValidationError):
            PhysicsSpec(cache_dir="../escape")
        spec = PhysicsSpec(time_scale=0.5, cache_dir="cache/sim2")
        self.assertEqual(PhysicsSpec.from_dict(spec.to_dict()).to_dict(),
                         spec.to_dict())


def make_project():
    scene = Scene(name="s", graph=SceneGraph([
        Node(id="ball", kind="prop"), Node(id="cape", kind="mesh")]))
    return Project(
        name="Sim Test", fps=24.0, duration=2.0, scenes=[scene],
        assets=[Asset(id="theme_wav", kind="audio",
                      path="assets/theme.wav", sha256="a" * 64),
                Asset(id="voice_wav", kind="audio",
                      path="assets/voice.wav", sha256="b" * 64)],
        audio=make_audio(),
        physics=PhysicsSpec(bodies=[
            PhysicsBodySpec(node_id="ball", kind="rigid", mass_kg=2.0),
            PhysicsBodySpec(node_id="cape", kind="cloth",
                            parameters={"quality": 8,
                                        "pin_group": "pin"})]),
        vfx=[VFXSpec(id="sparks", kind="particles", emitter_node_id="ball",
                     start=0.5, end=1.5, seed=7,
                     parameters={"count": 500, "velocity": 2.0}),
             VFXSpec(id="mane", kind="hair", emitter_node_id="cape",
                     parameters={"count": 1000, "length": 0.3})])


class TestBakeManifest(unittest.TestCase):
    def test_deterministic_and_entries(self):
        project = make_project()
        first = project.simulation_bake_manifest()
        second = make_project().simulation_bake_manifest()
        self.assertEqual(first, second)
        ids = [e["id"] for e in first["entries"]]
        self.assertEqual(ids, ["physics:ball", "physics:cape",
                               "vfx:mane", "vfx:sparks"])
        sparks = next(e for e in first["entries"]
                      if e["id"] == "vfx:sparks")
        self.assertEqual((sparks["frame_start"], sparks["frame_end"]),
                         (13, 36))
        self.assertTrue(sparks["cache_dir"].startswith(
            "cache/sim/vfx_sparks-"))

    def test_invalidation_diff(self):
        project = make_project()
        before = project.simulation_bake_manifest()
        project.physics.bodies[0].mass_kg = 3.0
        after = project.simulation_bake_manifest()
        diff = diff_bake_manifests(before, after)
        self.assertEqual(diff["changed"], ["physics:ball"])
        self.assertEqual(len(diff["unchanged"]), 3)
        # World gravity invalidates everything.
        project.physics.gravity = (0.0, 0.0, -1.62)
        diff = diff_bake_manifests(after,
                                   project.simulation_bake_manifest())
        self.assertEqual(len(diff["changed"]), 4)

    def test_status_lifecycle(self):
        project = make_project()
        manifest = project.simulation_bake_manifest()
        with tempfile.TemporaryDirectory() as tmp:
            status = bake_status(manifest, tmp)
            self.assertEqual(set(status.values()), {"missing"})
            record_bake(manifest, "physics:ball", tmp)
            record_bake(manifest, "vfx:sparks", tmp, frames=[13, 14])
            status = bake_status(manifest, tmp)
            self.assertEqual(status["physics:ball"], "fresh")
            self.assertEqual(status["vfx:sparks"], "partial")
            # Change an input: the old bake is now stale, not fresh.
            project.physics.bodies[0].friction = 0.9
            status = bake_status(project.simulation_bake_manifest(), tmp)
            self.assertEqual(status["physics:ball"], "stale")

    def test_manifest_file_roundtrip_and_tamper(self):
        manifest = make_project().simulation_bake_manifest()
        with tempfile.TemporaryDirectory() as tmp:
            path = write_bake_manifest(manifest, Path(tmp) / "bake.json")
            self.assertEqual(load_bake_manifest(path), manifest)
            data = json.loads(path.read_text())
            data["entries"][0]["spec_hash"] = "0" * 64
            path.write_text(json.dumps(data))
            with self.assertRaises(ValidationError):
                load_bake_manifest(path)

    def test_build_rejects_bad_cache_dir(self):
        with self.assertRaises(ValidationError):
            build_bake_manifest({}, [], fps=24, duration=1,
                                cache_dir="/abs")


class TestFfmpegMux(unittest.TestCase):
    def test_mux_command_shape(self):
        command = ffmpeg_mux_command(
            RenderSpec(fps=24), ExportSpec(), FrameRange(1, 48),
            make_audio(),
            {"theme_wav": "assets/theme.wav",
             "voice_wav": "assets/voice.wav"})
        joined = " ".join(command)
        self.assertIn("atrim=start=1:end=3", joined)
        self.assertIn("adelay=500|500", joined)
        self.assertIn("volume=-9dB", joined)  # track -6 + master -3
        self.assertIn("afade=t=in:st=0:d=0.25", joined)
        self.assertIn("afade=t=out:st=1.5:d=0.5", joined)
        self.assertIn("stereotools=balance_in=-0.5", joined)
        self.assertIn("amix=inputs=2:duration=longest:normalize=0", joined)
        self.assertIn("-t 2", joined)

    def test_no_clips_falls_back_to_legacy(self):
        command = ffmpeg_mux_command(
            RenderSpec(fps=24), ExportSpec(audio_path="audio/mix.wav"),
            FrameRange(1, 24), AudioSpec(), {})
        self.assertIn("audio/mix.wav", command)
        self.assertNotIn("-filter_complex", command)

    def test_project_render_plan_muxes_timeline(self):
        plan = render(make_project())
        self.assertIn("-filter_complex", plan.ffmpeg)
        self.assertIn("assets/theme.wav", plan.ffmpeg)

    @unittest.skipUnless(shutil.which("ffmpeg")
                         and shutil.which("ffprobe"),
                         "ffmpeg/ffprobe not installed")
    def test_real_mux_produces_audio_stream(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "render").mkdir()
            (root / "assets").mkdir()
            (root / "export").mkdir()
            # 48 tiny PNG frames via ffmpeg lavfi, two sine WAVs.
            subprocess.run(
                ["ffmpeg", "-y", "-f", "lavfi", "-i",
                 "color=c=black:s=64x64:r=24", "-frames:v", "48",
                 str(root / "render" / "frame_%04d.png")],
                check=True, capture_output=True)
            for name, freq in (("theme.wav", 440), ("voice.wav", 880)):
                with wave.open(str(root / "assets" / name), "wb") as wav:
                    wav.setnchannels(1)
                    wav.setsampwidth(2)
                    wav.setframerate(48000)
                    frames = b"".join(
                        struct.pack(
                            "<h",
                            int(8000 * math.sin(
                                2 * math.pi * freq * i / 48000)))
                        for i in range(48000 * 3))
                    wav.writeframes(frames)
            command = ffmpeg_mux_command(
                RenderSpec(width=64, height=64, fps=24), ExportSpec(),
                FrameRange(1, 48), make_audio(),
                {"theme_wav": "assets/theme.wav",
                 "voice_wav": "assets/voice.wav"})
            result = subprocess.run(command, cwd=root,
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr[-2000:])
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-show_format", "-show_streams",
                 "-of", "json", "export/final.mp4"],
                cwd=root, capture_output=True, text=True, check=True)
            parsed = parse_ffprobe(probe.stdout)
            self.assertEqual(parsed.audio_codec, "aac")
            self.assertEqual(parsed.video_codec, "h264")
            self.assertAlmostEqual(parsed.duration, 2.0, delta=0.2)


if __name__ == "__main__":
    unittest.main()

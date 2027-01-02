"""Audio workspace, compositing and production-template tests."""
import hashlib
import json
import math
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from xsx import Project, RenderSpec, ValidationError
from xsx.audio_analysis import read_wav_samples
from xsx.audio_workspace import (
    AudioWorkspace, AutomationLane, WorkspaceClip, WorkspaceTrack,
    clip_waveform_peaks, frame_to_sample, loudness_report,
    loudness_report_wav, mixdown_samples, render_mixdown, sample_to_frame,
    waveform_peaks, waveform_peaks_from_samples, write_wav)
from xsx.compositing import (
    CompLayer, CompStack, ColorCorrection, FrameBuffer, Grade, MaskSpec,
    MediaExpectations, apply_render_profile, blend_pixel, bloom_frame,
    blur_frame, detect_hardware, get_render_profile,
    validate_frame_buffers, validate_frame_sequence, verify_media,
    verify_probe_data, vignette_frame)
from xsx.templates import (
    create_template, create_template_project, delivery_manifest,
    delivery_report, list_templates, project_from_template_dict,
    resolve_template_id, write_delivery_manifest, write_template)

RATE = 1000  # sample-exact maths at a toy rate


def make_workspace(tmp, source_samples=None, channels=1, **clip_kwargs):
    """Workspace with one mono/stereo source file and one clip."""
    if source_samples is None:
        source_samples = [0.5] * 100
    if channels == 1:
        data = [source_samples]
    else:
        data = source_samples
    path = Path(tmp) / "source.wav"
    write_wav(path, data, RATE)
    clip = WorkspaceClip(id="clip", source="src", **clip_kwargs)
    workspace = AudioWorkspace(
        sample_rate=RATE, fps=25.0,
        tracks=[WorkspaceTrack(id="music", kind="music", clips=[clip])])
    return workspace, {"src": path}


class TestWaveformAndAutomation(unittest.TestCase):
    def test_peaks_from_samples_and_range(self):
        peaks = waveform_peaks_from_samples(
            [[0.0, 0.5, -1.0, 0.25]], RATE, buckets=2)
        self.assertEqual(peaks.peaks, [(0.0, 0.5), (-1.0, 0.25)])
        ranged = waveform_peaks_from_samples(
            [[0.0, 0.5, -1.0, 0.25]], RATE, buckets=1,
            start_sample=1, end_sample=3)
        self.assertEqual(ranged.peaks, [(-1.0, 0.5)])
        self.assertEqual((ranged.start_sample, ranged.end_sample), (1, 3))
        with self.assertRaises(ValidationError):
            waveform_peaks_from_samples([[0.0]], RATE, end_sample=5)

    def test_peaks_file_and_clip_trim(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.wav"
            write_wav(path, [[0.0] * 50 + [0.8] * 50], RATE)
            peaks = waveform_peaks(path, buckets=2)
            self.assertAlmostEqual(peaks.peaks[1][1], 0.8, places=3)
            clip = WorkspaceClip(id="c", source="src",
                                 source_in_sample=50,
                                 source_out_sample=100)
            trimmed = clip_waveform_peaks(clip, path, buckets=1)
            self.assertAlmostEqual(trimmed.peaks[0][0], 0.8, places=3)
            bad = WorkspaceClip(id="c", source="src",
                                source_out_sample=101)
            with self.assertRaises(ValidationError):
                clip_waveform_peaks(bad, path)

    def test_automation_curves(self):
        lane = AutomationLane("gain_db")
        lane.add_point(0, 0.0)
        lane.add_point(100, -20.0)
        self.assertEqual(lane.value_at(50, 99.0), -10.0)
        self.assertEqual(lane.value_at(0, 99.0), 0.0)
        self.assertEqual(lane.value_at(500, 99.0), -20.0)  # holds
        hold = AutomationLane("pan")
        hold.add_point(0, -1.0, curve="hold")
        hold.add_point(100, 1.0)
        self.assertEqual(hold.value_at(99, 0.0), -1.0)
        smooth = AutomationLane("gain_db")
        smooth.add_point(0, 0.0, curve="smooth")
        smooth.add_point(100, 10.0)
        self.assertAlmostEqual(smooth.value_at(25, 0.0), 1.5625)
        self.assertEqual(AutomationLane("pan").value_at(10, 0.25), 0.25)

    def test_automation_replace_and_validation(self):
        lane = AutomationLane("pan")
        lane.add_point(10, 0.5)
        lane.add_point(10, -0.5)  # replaces, editor behaviour
        self.assertEqual(len(lane.points), 1)
        self.assertEqual(lane.value_at(10, 0.0), -0.5)
        with self.assertRaises(ValidationError):
            lane.add_point(20, 2.0)  # pan out of range
        with self.assertRaises(ValidationError):
            AutomationLane("volume")
        lane.remove_point(10)
        with self.assertRaises(ValidationError):
            lane.remove_point(10)


class TestWorkspaceEditing(unittest.TestCase):
    def test_trim_source_in_out(self):
        clip = WorkspaceClip(id="c", source="s", start_sample=100,
                             source_in_sample=10, source_out_sample=90)
        self.assertEqual(clip.duration_samples, 80)
        self.assertEqual(clip.end_sample, 180)
        clip.trim(source_in_sample=30, keep_content_position=True)
        self.assertEqual((clip.start_sample, clip.source_in_sample),
                         (120, 30))
        self.assertEqual(clip.end_sample, 180)  # content did not move
        clip.trim(source_out_sample=60)
        self.assertEqual(clip.duration_samples, 30)
        with self.assertRaises(ValidationError):  # out before in
            clip.trim(source_out_sample=30)
        self.assertEqual(clip.source_out_sample, 60)  # unchanged
        with self.assertRaises(ValidationError):  # fades exceed duration
            WorkspaceClip(id="x", source="s", source_out_sample=10,
                          fade_in_samples=8, fade_out_samples=8)

    def test_move_split_duplicate_update(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace, _ = make_workspace(
                tmp, start_sample=0, source_in_sample=0,
                source_out_sample=100, fade_in_samples=10,
                fade_out_samples=10)
            clip = workspace.track("music").clip("clip")
            clip.add_automation_point("gain_db", 0, 0.0)
            clip.add_automation_point("gain_db", 100, -20.0)
            workspace.move_clip("music", "clip", 50)
            left, right = workspace.split_clip("music", "clip", 100)
            self.assertEqual((left.duration_samples, left.fade_out_samples),
                             (50, 0))
            self.assertEqual((right.start_sample, right.source_in_sample,
                              right.fade_in_samples), (100, 50, 0))
            # Automation is continuous across the cut (-10 dB there).
            self.assertEqual(
                left.automation_value("gain_db", 50, 0.0), -10.0)
            self.assertEqual(
                right.automation_value("gain_db", 0, 0.0), -10.0)
            workspace.duplicate_clip("music", "clip_b", "clip_c", 300)
            workspace.update_clip("music", "clip_c", gain_db=-6.0,
                                  pan=0.5)
            copied = workspace.track("music").clip("clip_c")
            self.assertEqual((copied.gain_db, copied.pan), (-6.0, 0.5))
            with self.assertRaises(ValidationError):
                workspace.update_clip("music", "clip_c", bogus=1)
            with self.assertRaises(ValidationError):  # outside clip
                workspace.split_clip("music", "clip", 9999)
            workspace.remove_clip("music", "clip_c")
            with self.assertRaises(ValidationError):
                workspace.track("music").clip("clip_c")

    def test_solo_mute_overlaps_roundtrip(self):
        workspace = AudioWorkspace(sample_rate=RATE, tracks=[
            WorkspaceTrack(id="a", clips=[
                WorkspaceClip(id="a1", source="s", source_out_sample=100),
                WorkspaceClip(id="a2", source="s", start_sample=50,
                              source_out_sample=100)]),
            WorkspaceTrack(id="b", kind="dialogue", solo=True, clips=[
                WorkspaceClip(id="b1", source="s", source_out_sample=10)]),
        ])
        self.assertEqual([t.id for t in workspace.audible_tracks()], ["b"])
        self.assertEqual(workspace.track("a").overlaps(), [("a1", "a2")])
        again = AudioWorkspace.from_dict(workspace.to_dict())
        self.assertEqual(again.to_dict(), workspace.to_dict())

    def test_sync_helpers_and_report(self):
        self.assertEqual(frame_to_sample(1, 25.0, RATE), 0)
        self.assertEqual(frame_to_sample(26, 25.0, RATE), 1000)
        info = sample_to_frame(1040, 25.0, RATE)
        self.assertEqual(info["frame"], 27)
        self.assertAlmostEqual(info["offset_ms"], 0.0)
        info = sample_to_frame(1050, 25.0, RATE)
        self.assertEqual((info["frame"], info["offset_samples"]), (27, 10))
        workspace = AudioWorkspace(
            sample_rate=RATE, fps=25.0, duration_samples=2000,
            tracks=[WorkspaceTrack(id="music", clips=[
                WorkspaceClip(id="late", source="s", start_sample=1900,
                              source_out_sample=200)])])
        workspace.add_sync_point("hit", 1040, frame=27)
        workspace.add_sync_point("drifted", 1200, frame=27)
        report = workspace.sync_report(duration_frames=50)
        self.assertEqual(report["clips_past_picture"], ["late"])
        points = {p["name"]: p for p in report["sync_points"]}
        self.assertTrue(points["hit"]["within_half_frame"])
        self.assertFalse(points["drifted"]["within_half_frame"])
        self.assertAlmostEqual(points["drifted"]["drift_ms"], 160.0)
        self.assertFalse(report["in_sync"])
        workspace.align_clip_to_frame("music", "late", 11)
        self.assertEqual(
            workspace.track("music").clip("late").start_sample, 400)

    def test_audio_spec_conversion(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace, _ = make_workspace(
                tmp, start_sample=500, source_in_sample=100,
                source_out_sample=600, fade_in_samples=50, gain_db=-3.0)
            workspace.track("music").pan = -0.5
            spec = workspace.to_audio_spec(asset_ids={"src": "theme"})
            clip = spec.tracks[0].clips[0]
            self.assertEqual((clip.asset_id, clip.start, clip.source_in,
                              clip.duration, clip.fade_in),
                             ("theme", 0.5, 0.1, 0.5, 0.05))
            self.assertEqual(spec.tracks[0].pan, -0.5)
            back = AudioWorkspace.from_audio_spec(spec)
            restored = back.track("music").clip("clip")
            self.assertEqual((restored.start_sample,
                              restored.source_in_sample,
                              restored.source_out_sample),
                             (500, 100, 600))
            workspace.track("music").clip("clip").pan = 0.5
            with self.assertRaises(ValidationError):  # strict: no loss
                workspace.to_audio_spec(strict=True)


class TestMixdownAndLoudness(unittest.TestCase):
    def test_mixdown_gain_pan_trim(self):
        with tempfile.TemporaryDirectory() as tmp:
            ramp = [i / 100.0 for i in range(100)]
            workspace, sources = make_workspace(
                tmp, ramp, start_sample=10, source_in_sample=20,
                source_out_sample=30, pan=-1.0)
            left, right, info = mixdown_samples(workspace, sources,
                                                duration_samples=50)
            self.assertEqual(len(left), 50)
            self.assertEqual(left[9], 0.0)
            self.assertAlmostEqual(left[10], 0.20, places=3)  # trimmed in
            self.assertAlmostEqual(left[19], 0.29, places=3)
            self.assertEqual(left[20], 0.0)  # trimmed out
            self.assertTrue(all(v == 0.0 for v in right))  # hard left
            self.assertEqual(info["rendered_clips"][0]["end_sample"], 20)

    def test_mixdown_centre_pan_and_gains(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace, sources = make_workspace(
                tmp, [0.5] * 10, source_out_sample=10, gain_db=-6.0)
            workspace.track("music").gain_db = -6.0
            workspace.master_gain_db = 0.0
            left, right, _ = mixdown_samples(workspace, sources)
            expected = 0.5 * 10 ** (-12.0 / 20.0) * math.cos(math.pi / 4)
            self.assertAlmostEqual(left[0], expected, places=6)
            self.assertAlmostEqual(right[0], expected, places=6)

    def test_mixdown_stereo_balance_fade_automation_loop(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace, sources = make_workspace(
                tmp, [[1.0] * 10, [1.0] * 10], channels=2,
                source_out_sample=10, fade_in_samples=10)
            workspace.track("music").pan = 1.0  # balance hard right
            left, right, _ = mixdown_samples(workspace, sources)
            self.assertTrue(all(v == 0.0 for v in left))
            self.assertEqual(right[0], 0.0)       # fade starts at 0
            # Linear fade midpoint (WAV full scale reads 32767/32768).
            self.assertAlmostEqual(right[5], 0.5, places=4)
        with tempfile.TemporaryDirectory() as tmp:
            workspace, sources = make_workspace(
                tmp, [1.0] * 10, source_out_sample=10, pan=-1.0,
                loop=True)
            clip = workspace.track("music").clip("clip")
            clip.add_automation_point("gain_db", 0, 0.0)
            clip.add_automation_point("gain_db", 10, -20.0)
            left, _right, _ = mixdown_samples(
                workspace, sources, duration_samples=25)
            self.assertEqual(len(left), 25)  # looped to duration
            self.assertAlmostEqual(left[5], 10 ** (-10.0 / 20.0),
                                   places=4)
            # Automation spans the clip's rendered length, not the
            # loop cycle: past the last point it holds at -20 dB
            # while the source keeps looping underneath.
            self.assertAlmostEqual(left[15], 0.1, places=4)

    def test_mixdown_mute_solo_and_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace, sources = make_workspace(
                tmp, [0.5] * 10, source_out_sample=10)
            workspace.add_track(WorkspaceTrack(
                id="voice", kind="dialogue", solo=True, clips=[
                    WorkspaceClip(id="v", source="src",
                                  source_out_sample=10, muted=True)]))
            left, _right, info = mixdown_samples(
                workspace, sources, duration_samples=10)
            self.assertTrue(all(v == 0.0 for v in left))
            reasons = {s["clip"]: s["reason"]
                       for s in info["skipped_clips"]}
            self.assertIn("solo", reasons["clip"])
            self.assertEqual(reasons["v"], "clip muted")
            bad_rate = Path(tmp) / "bad.wav"
            write_wav(bad_rate, [[0.5] * 10], 2000)
            workspace.track("voice").solo = False
            with self.assertRaises(ValidationError):
                mixdown_samples(workspace, {"src": bad_rate})
            beyond = AudioWorkspace(sample_rate=RATE, tracks=[
                WorkspaceTrack(id="m", clips=[WorkspaceClip(
                    id="c", source="src", source_out_sample=500)])])
            with self.assertRaises(ValidationError):
                mixdown_samples(beyond, sources)

    def test_render_mixdown_limiter_and_clipping(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace, sources = make_workspace(
                tmp, [0.9] * 100, source_out_sample=100, pan=-1.0,
                gain_db=6.0)
            out = Path(tmp) / "mix.wav"
            report = render_mixdown(workspace, out, sources,
                                    ceiling_dbfs=-1.0)
            self.assertLess(report.limiter_gain_db, 0.0)
            self.assertAlmostEqual(report.loudness_after.peak_dbfs,
                                   -1.0, places=4)
            self.assertGreater(report.loudness_before.clipped_samples, 0)
            rate, channels = read_wav_samples(out)
            self.assertEqual((rate, len(channels)), (RATE, 2))
            self.assertAlmostEqual(max(channels[0]),
                                   10 ** (-1.0 / 20.0), places=3)
            # No ceiling: authored level, hard clip reported.
            hot = render_mixdown(workspace, Path(tmp) / "hot.wav",
                                 sources, ceiling_dbfs=None)
            self.assertEqual(hot.limiter_gain_db, 0.0)
            self.assertTrue(hot.loudness_before.clipping)
            self.assertEqual(hot.loudness_after.clipped_samples, 100)
            # 24-bit round trip.
            report24 = render_mixdown(workspace, Path(tmp) / "m24.wav",
                                      sources, bit_depth=24)
            self.assertEqual(report24.frames, 100)
            from_file = loudness_report_wav(out)
            self.assertAlmostEqual(from_file.peak_dbfs, -1.0, places=2)

    def test_loudness_report(self):
        report = loudness_report([[0.5] * 100, [0.5] * 100], RATE)
        self.assertAlmostEqual(report.rms_dbfs, -6.0206, places=3)
        self.assertAlmostEqual(report.peak_dbfs, -6.0206, places=3)
        self.assertAlmostEqual(report.crest_factor_db, 0.0, places=6)
        self.assertFalse(report.clipping)
        clipped = loudness_report([[0.0, 1.0, 1.0, -1.0, 0.5, -1.0]],
                                  RATE)
        self.assertEqual(clipped.clipped_samples, 4)
        self.assertEqual(clipped.longest_clip_run, 3)
        self.assertEqual(
            [(r["start_sample"], r["end_sample"])
             for r in clipped.clipping_ranges], [(1, 4), (5, 6)])
        # Inter-sample overshoot: true-peak approx exceeds sample peak.
        overshoot = loudness_report([[0.0, 1.0, 1.0, 0.0]], RATE)
        self.assertGreater(overshoot.true_peak_linear, 1.0)
        self.assertGreater(overshoot.true_peak_dbfs,
                           overshoot.peak_dbfs)
        self.assertLess(overshoot.recommended_gain_db, -1.0)
        silent = loudness_report([[0.0] * 10], RATE)
        self.assertEqual(silent.rms_dbfs, -120.0)
        self.assertEqual(silent.recommended_gain_db, 0.0)
        loud_then_quiet = loudness_report(
            [[0.9] * 400 + [0.01] * 400], RATE)
        self.assertGreater(loud_then_quiet.max_short_term_rms_dbfs,
                           loud_then_quiet.rms_dbfs)


class TestCompositing(unittest.TestCase):
    def test_blend_modes(self):
        dst, src = (0.2, 0.2, 0.2, 1.0), (0.8, 0.8, 0.8, 1.0)
        expected = {"normal": 0.8, "multiply": 0.16, "screen": 0.84,
                    "overlay": 0.32, "soft_light": 0.296,
                    "hard_light": 0.68, "add": 1.0, "subtract": 0.0,
                    "difference": 0.6, "darken": 0.2, "lighten": 0.8,
                    "color_dodge": 1.0, "color_burn": 0.0}
        for mode, value in expected.items():
            with self.subTest(mode=mode):
                self.assertAlmostEqual(
                    blend_pixel(dst, src, mode)[0], value, places=6)
        half = blend_pixel((0.0, 0.0, 0.0, 1.0), (1.0, 1.0, 1.0, 1.0),
                           "normal", opacity=0.5)
        self.assertEqual(half, (0.5, 0.5, 0.5, 1.0))
        with self.assertRaises(ValidationError):
            blend_pixel(dst, src, "vivid")

    def test_masks(self):
        rect = MaskSpec(kind="rect", x=0.0, y=0.0, width=0.5,
                        height=1.0).build(4, 2)
        self.assertEqual([rect.value_at(x, 0) for x in range(4)],
                         [1.0, 1.0, 0.0, 0.0])
        inverted = MaskSpec(kind="rect", width=0.5, invert=True).build(4, 2)
        self.assertEqual(inverted.value_at(3, 0), 1.0)
        ellipse = MaskSpec(kind="ellipse").build(5, 5)
        self.assertEqual(ellipse.value_at(2, 2), 1.0)
        self.assertEqual(ellipse.value_at(0, 0), 0.0)
        triangle = MaskSpec(kind="polygon",
                            points=((0, 0), (1, 0), (0, 1))).build(4, 4)
        self.assertEqual(triangle.value_at(0, 0), 1.0)
        self.assertEqual(triangle.value_at(3, 3), 0.0)
        frame = FrameBuffer.from_rows(
            [[(1.0, 0.0, 0.0, 0.5), (0.0, 0.0, 0.0, 1.0)]])
        alpha = MaskSpec(kind="alpha").build(2, 1, frame)
        self.assertEqual(alpha.value_at(0, 0), 0.5)
        lum = MaskSpec(kind="luminance", threshold=0.1).build(2, 1, frame)
        self.assertGreater(lum.value_at(0, 0), 0.0)
        self.assertEqual(lum.value_at(1, 0), 0.0)
        feathered = MaskSpec(kind="rect", width=0.5,
                             feather=1).build(6, 1)
        edge = feathered.value_at(2, 0)
        self.assertTrue(0.0 < edge < 1.0)
        masked = rect.apply(FrameBuffer.solid(4, 2, (1, 1, 1, 1)))
        self.assertEqual(masked.get(3, 0)[3], 0.0)
        with self.assertRaises(ValidationError):
            MaskSpec(kind="polygon", points=((0, 0), (1, 1)))

    def test_stack_layers_offset_opacity_grade(self):
        stack = CompStack(width=4, height=4,
                          background=(0.0, 0.0, 0.0, 1.0))
        stack.add_layer(CompLayer(id="base", color=(0.2, 0.2, 0.2, 1.0)))
        stack.add_layer(CompLayer(
            id="patch", image=FrameBuffer.solid(2, 2, (1, 1, 1, 1)),
            offset=(1, 1), opacity=0.5,
            mask_spec=MaskSpec(kind="rect", width=0.5, height=1.0)))
        stack.add_layer(CompLayer(id="hidden", color=(1, 0, 0, 1),
                                  visible=False))
        out = stack.render()
        self.assertAlmostEqual(out.get(0, 0)[0], 0.2)   # base only
        self.assertAlmostEqual(out.get(1, 1)[0], 0.6)   # masked patch
        self.assertAlmostEqual(out.get(2, 1)[0], 0.2)   # mask cut it
        stack.move_layer("patch", 0)
        self.assertEqual([layer.id for layer in stack.layers],
                         ["patch", "base", "hidden"])
        stack.remove_layer("hidden")
        # Declared pass: serializable, but rendering without pixels
        # is a loud error, never a silent blank.
        stack.add_layer(CompLayer(id="pass", source="render/f.png"))
        with self.assertRaises(ValidationError):
            stack.render()
        data = stack.to_dict()
        rebuilt = CompStack.from_dict(data)
        self.assertEqual(rebuilt.to_dict(), data)
        resolved = CompStack.from_dict(
            data, resolver=lambda source, entry:
            FrameBuffer.solid(4, 4, (0.0, 0.0, 1.0, 0.25)))
        self.assertEqual(resolved.layer("pass").image.width, 4)

    def test_correction_blur_bloom_vignette_grade(self):
        pixel = (0.25, 0.25, 0.25, 1.0)
        self.assertEqual(
            ColorCorrection(exposure_ev=1.0).apply_pixel(pixel)[0], 0.5)
        grey = ColorCorrection(saturation=0.0).apply_pixel((1, 0, 0, 1))
        self.assertAlmostEqual(grey[0], 0.2126)
        self.assertAlmostEqual(grey[0], grey[1])
        self.assertEqual(
            ColorCorrection(contrast=2.0).apply_pixel(
                (0.75, 0.75, 0.75, 1.0))[0], 1.0)
        self.assertAlmostEqual(
            ColorCorrection(gamma=2.0).apply_pixel(pixel)[0], 0.5)
        warm = ColorCorrection(temperature=1.0).apply_pixel(pixel)
        self.assertGreater(warm[0], warm[2])
        impulse = FrameBuffer.solid(5, 5, (0, 0, 0, 1))
        impulse.set(2, 2, (1, 1, 1, 1))
        blurred = blur_frame(impulse, 1)
        self.assertAlmostEqual(blurred.get(2, 2)[0], 1.0 / 9.0)
        self.assertAlmostEqual(blurred.get(1, 1)[0], 1.0 / 9.0)
        self.assertEqual(blurred.get(0, 0)[0], 0.0)
        bloomed = bloom_frame(impulse, threshold=0.5, intensity=1.0,
                              radius=2)
        self.assertGreater(bloomed.get(2, 2)[0], 1.0)
        self.assertGreater(bloomed.get(3, 2)[0], 0.0)
        white = FrameBuffer.solid(9, 9, (1, 1, 1, 1))
        vignetted = vignette_frame(white, strength=0.5)
        self.assertAlmostEqual(vignetted.get(4, 4)[0], 1.0)
        self.assertAlmostEqual(vignetted.get(0, 0)[0], 0.5)
        grade = Grade(name="look",
                      correction=ColorCorrection(contrast=1.1),
                      bloom_intensity=0.3, vignette_strength=0.2)
        graded = grade.apply(white)
        self.assertLess(graded.get(0, 0)[0], graded.get(4, 4)[0])
        self.assertEqual(Grade.from_dict(grade.to_dict()).to_dict(),
                         grade.to_dict())

    def test_render_profiles(self):
        spec = RenderSpec(width=1920, height=1080, samples=64,
                          motion_blur=0.5, denoise=True)
        preview = apply_render_profile(spec, "preview")
        self.assertEqual((preview.width, preview.height,
                          preview.samples, preview.denoise,
                          preview.motion_blur),
                         (480, 270, 4, False, 0.0))
        draft = apply_render_profile(spec, "draft")
        self.assertEqual((draft.width, draft.samples), (960, 16))
        standard = apply_render_profile(spec, "standard")
        self.assertEqual((standard.width, standard.samples,
                          standard.motion_blur), (1920, 64, 0.5))
        final = apply_render_profile(spec, get_render_profile("final"))
        self.assertEqual((final.samples, final.denoise), (256, True))
        self.assertEqual(spec.samples, 64)  # authored spec untouched
        with self.assertRaises(ValidationError):
            get_render_profile("ultra")

    def test_hardware_honest_detection(self):
        meminfo = "MemTotal:       16384000 kB\n" \
                  "MemAvailable:    8192000 kB\n"
        detected = detect_hardware(
            which=lambda name: "/usr/bin/nvidia-smi"
            if name == "nvidia-smi" else None,
            runner=lambda argv: SimpleNamespace(
                returncode=0, stdout="Fake GPU, 8192 MiB\n"),
            meminfo_text=meminfo, dri_entries=[])
        self.assertEqual(detected.gpu_status, "detected")
        self.assertEqual(detected.gpu_devices, ["Fake GPU, 8192 MiB"])
        self.assertEqual(detected.recommended_device, "gpu")
        self.assertEqual(detected.memory_total_bytes, 16384000 * 1024)
        failed = detect_hardware(
            which=lambda name: "/usr/bin/nvidia-smi"
            if name == "nvidia-smi" else None,
            runner=lambda argv: (_ for _ in ()).throw(OSError("boom")),
            meminfo_text=meminfo, dri_entries=[])
        self.assertEqual(failed.gpu_status, "unknown")
        self.assertEqual(failed.recommended_device, "cpu")
        dri = detect_hardware(which=lambda name: None,
                              meminfo_text=meminfo,
                              dri_entries=["card0", "renderD128"])
        self.assertEqual(dri.gpu_status, "detected")
        self.assertIn("renderD128", dri.gpu_devices[0])
        bare = detect_hardware(which=lambda name: None, meminfo_text="",
                               dri_entries=[])
        self.assertEqual(bare.gpu_status, "not_detected")
        self.assertIsNone(bare.memory_total_bytes)
        self.assertTrue(any("unknown" in note
                            for note in bare.limitations))

    def test_frame_validation_buffers(self):
        red = FrameBuffer.solid(4, 4, (1, 0, 0, 1))
        black = FrameBuffer.solid(4, 4, (0, 0, 0, 1))
        report = validate_frame_buffers(
            {1: red, 2: black, 3: red.copy()}, expected_frames=[1, 2, 3, 4],
            expected_size=(4, 4))
        self.assertFalse(report.ok)
        self.assertEqual(report.missing_frames, [4])
        self.assertEqual(report.black_frames, [2])
        self.assertEqual(report.duplicate_groups, [[1, 3]])

    def test_frame_validation_sequence_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            red = FrameBuffer.solid(4, 4, (1, 0, 0, 1))
            red.save(base / "frame_0001.png")
            FrameBuffer.solid(4, 4, (0, 0, 0, 1)).save(
                base / "frame_0002.png")
            shutil.copyfile(base / "frame_0001.png",
                            base / "frame_0003.png")  # byte duplicate
            red.save(base / "frame_0004.bmp")         # pixel duplicate
            (base / "frame_0006.png").write_text("not an image")
            (base / "frame_0007.png").write_bytes(b"")
            FrameBuffer.solid(2, 2, (0, 1, 0, 1)).save(
                base / "frame_0008.png")
            paths = {1: base / "frame_0001.png", 2: base / "frame_0002.png",
                     3: base / "frame_0003.png", 4: base / "frame_0004.bmp",
                     6: base / "frame_0006.png", 7: base / "frame_0007.png",
                     8: base / "frame_0008.png"}
            report = validate_frame_sequence(
                paths=paths, expected_frames=list(range(1, 9)),
                expected_size=(4, 4))
            self.assertFalse(report.ok)
            self.assertEqual(report.missing_frames, [5])
            self.assertEqual(report.black_frames, [2])
            self.assertEqual(report.duplicate_groups, [[1, 3]])
            self.assertEqual(report.pixel_duplicate_groups, [[1, 3, 4]])
            self.assertEqual([u["frame"] for u in report.unreadable], [6])
            self.assertEqual(report.empty_files, [7])
            self.assertEqual([w["frame"] for w in report.wrong_size], [8])
            clean = validate_frame_sequence(
                directory=base, pattern="frame_%04d.png",
                expected_frames=[1], expected_size=(4, 4))
            self.assertTrue(clean.ok)

    def test_ffprobe_verify_pure_and_missing(self):
        data = {"streams": [
                    {"codec_type": "video", "codec_name": "h264",
                     "width": 1920, "height": 1080,
                     "avg_frame_rate": "24/1", "nb_frames": "48"},
                    {"codec_type": "audio", "codec_name": "aac"}],
                "format": {"duration": "2.0", "filename": "out.mp4"}}
        ok = verify_probe_data(data, MediaExpectations(
            width=1920, height=1080, fps=24.0, duration=2.0,
            frame_count=48, video_codec="h264", require_audio=True))
        self.assertTrue(ok.ok)
        bad = verify_probe_data(data, MediaExpectations(width=1280))
        self.assertFalse(bad.ok)
        self.assertEqual(bad.checks[0]["actual"], 1920)
        garbage = verify_probe_data("not json")
        self.assertFalse(garbage.ok)
        self.assertTrue(garbage.errors)
        with tempfile.TemporaryDirectory() as tmp:
            missing = verify_media(Path(tmp) / "nope.mp4")
            self.assertFalse(missing.ok)
            self.assertIn("does not exist", missing.errors[0])
            real = Path(tmp) / "x.mp4"
            real.write_bytes(b"junk")
            no_tool = verify_media(real, ffprobe="ffprobe-does-not-exist")
            self.assertFalse(no_tool.ok)
            self.assertIn("not found", no_tool.errors[0])

    @unittest.skipUnless(shutil.which("ffmpeg")
                         and shutil.which("ffprobe"),
                         "ffmpeg/ffprobe not available")
    def test_ffprobe_verify_real_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "clip.mp4"
            subprocess.run(
                ["ffmpeg", "-y", "-f", "lavfi",
                 "-i", "testsrc=size=64x64:rate=24:duration=1",
                 "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                 "-c:v", "libx264", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-shortest", str(out)],
                capture_output=True, check=True, timeout=60)
            result = verify_media(out, MediaExpectations(
                width=64, height=64, fps=24.0, duration=1.0,
                duration_tolerance=0.25, video_codec="h264",
                require_audio=True))
            self.assertTrue(result.ok, result.to_dict())


class TestTemplates(unittest.TestCase):
    def test_catalog_and_aliases(self):
        catalog = list_templates()
        self.assertEqual([entry["id"] for entry in catalog],
                         ["2d", "frame", "3d", "mechanical", "product",
                          "cinematic", "motion", "hybrid"])
        for entry in catalog:
            self.assertTrue(entry["journey"])
            self.assertTrue(entry["deliverables"])
            stage_ids = [s["id"] for s in entry["journey"]]
            self.assertIn("render_delivery", stage_ids)
        self.assertEqual(resolve_template_id("frame_by_frame"), "frame")
        self.assertEqual(resolve_template_id("motion_graphics"), "motion")
        self.assertEqual(resolve_template_id("mixed_media"), "hybrid")
        with self.assertRaises(ValidationError):
            resolve_template_id("underwater")

    def test_every_template_is_a_real_editable_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            for entry in list_templates():
                with self.subTest(template=entry["id"]):
                    manifest = create_template(entry["id"])
                    self.assertEqual(manifest["format"], "xsx-project")
                    self.assertEqual(manifest["version"], 2)  # schema v2 (2027-01-02 integration)
                    project = project_from_template_dict(manifest)
                    self.assertEqual(project.dimension, entry["dimension"])
                    self.assertEqual(
                        project.metadata["template"]["id"], entry["id"])
                    self.assertTrue(
                        project.metadata["template"]["journey"])
                    # Schema v2: first-class fields, not metadata stashes.
                    self.assertIsNotNone(project.audio_workspace)
                    self.assertIsNotNone(project.comp_stack)
                    self.assertNotIn("audio_workspace", project.metadata)
                    self.assertTrue(project.audio.tracks)
                    self.assertTrue(project.motions)
                    # Editable: rename, save, reopen through the
                    # real .xsx.json lifecycle.
                    project.name = f"My {entry['id']} film"
                    path = Path(tmp) / entry["id"]
                    manifest_path = project.save(path)
                    reopened = Project.open(path)
                    self.assertEqual(reopened.name, project.name)
                    self.assertEqual(
                        reopened.metadata["template"]["id"], entry["id"])
                    self.assertTrue(manifest_path.is_file())

    def test_template_shapes(self):
        frame = create_template_project("frame")
        self.assertEqual(len(frame.canvas.cels), 1)
        self.assertEqual(len(frame.canvas.cels[0].asset_ids), 24)
        self.assertEqual(frame.canvas.cels[0].hold, 2)
        hybrid = create_template_project("hybrid")
        self.assertIsNotNone(hybrid.canvas)
        self.assertTrue(hybrid.scenes)
        self.assertTrue(hybrid.characters)
        cinematic = create_template_project("cinematic")
        self.assertEqual(len(cinematic.director.shots), 3)
        self.assertEqual(
            [t.kind for t in cinematic.audio.tracks],
            ["dialogue", "ambience", "music", "effects"])
        mechanical = create_template_project("mechanical")
        self.assertTrue(mechanical.physics.bodies)
        product = create_template_project("product")
        self.assertEqual(product.director.shots[1].scale, "close_up")
        two_d = create_template_project("2d")
        parents = {e.id: e.parent_id for e in two_d.canvas.elements}
        self.assertEqual(parents["head"], "body")

    def test_overrides_are_coherent(self):
        cinematic = create_template_project(
            "cinematic", name="My Short", duration=12.0, fps=30.0,
            width=960, height=540)
        self.assertEqual(cinematic.name, "My Short")
        self.assertEqual(cinematic.duration, 12.0)
        self.assertEqual(cinematic.timeline.duration, 12.0)
        self.assertEqual(cinematic.director.shots[-1].end, 12.0)
        # Motions and placements retime with the duration.
        self.assertTrue(all(m.duration == 4.0
                            for m in cinematic.motions))
        wave = cinematic.timeline.layers[1].placements[0]
        self.assertEqual(wave.start, 2.0)
        self.assertEqual(cinematic.render_spec.fps, 30.0)
        self.assertEqual((cinematic.render_spec.width,
                          cinematic.render_spec.height), (960, 540))
        two_d = create_template_project("2d", width=960, height=540)
        self.assertEqual((two_d.canvas.width, two_d.canvas.height),
                         (960, 540))
        ground = two_d.canvas.element("ground")
        self.assertEqual(ground.width, 960)
        with self.assertRaises(ValidationError):
            create_template_project("2d", width=0)
        with self.assertRaises(ValidationError):
            create_template_project("2d", duration=-1)

    def test_tampered_manifest_rejected(self):
        manifest = create_template("motion")
        manifest["project"]["name"] = "Sneaky edit"
        with self.assertRaises(ValidationError):
            project_from_template_dict(manifest)
        # The bare project dict is the editable form.
        project = Project.from_dict(manifest["project"])
        self.assertEqual(project.name, "Sneaky edit")

    def test_write_template_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "film.xsx.json"
            written = write_template(path, "product", name="Launch")
            self.assertEqual(written, path)
            self.assertEqual(Project.open(path).name, "Launch")

    def test_delivery_manifest_and_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "project"
            project = create_template_project("motion")
            project.save(root)
            manifest = delivery_manifest(project)
            self.assertFalse(manifest["ready"])
            self.assertEqual(manifest["template"], "motion")
            missing = [f["path"] for f in manifest["deliverables"]
                       if f["required"] and not f["exists"]]
            self.assertIn("export/motion_graphics.mp4", missing)
            (root / "export").mkdir()
            (root / "export" / "motion_graphics.mp4").write_bytes(b"video")
            (root / "export" / "mixdown.wav").write_bytes(b"audio")
            manifest = delivery_manifest(project)
            self.assertTrue(manifest["ready"], manifest["checks"])
            master = next(f for f in manifest["deliverables"]
                          if f["role"] == "master_video")
            self.assertEqual(master["sha256"],
                             hashlib.sha256(b"video").hexdigest())
            report = delivery_report(manifest)
            self.assertIn("Ready: YES", report)
            self.assertIn("master_video", report)
            self.assertIn("Production journey", report)
            out = write_delivery_manifest(root / "delivery.json", project)
            loaded = json.loads(out.read_text("utf-8"))
            self.assertTrue(loaded["ready"])

    def test_delivery_reports_missing_placeholder_assets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "frame_project"
            project = create_template_project("frame")
            project.save(root)
            manifest = delivery_manifest(project)
            self.assertIn("cel_001", manifest["missing_assets"])
            self.assertFalse(manifest["ready"])
            check = next(c for c in manifest["checks"]
                         if c["name"] == "registered_assets_present")
            self.assertFalse(check["ok"])
            # Custom outputs replace the template deliverables.
            custom = delivery_manifest(
                project, outputs=[{"role": "master",
                                   "path": "project.xsx.json",
                                   "required": True}])
            self.assertEqual(len(custom["deliverables"]), 1)
            self.assertTrue(custom["deliverables"][0]["exists"])


if __name__ == "__main__":
    unittest.main()

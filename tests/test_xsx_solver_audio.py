"""Core solver + audio analysis tests.

These prove execution, not declarations: bodies fall, bounce and
settle; cloth hangs and stretches within bounds; hair trails a
moving root; particles emit deterministically; a manifest bake
actually runs and lands fresh; WAV peaks/levels/silence are
measured from real generated audio.
"""
import math
import struct
import tempfile
import unittest
import wave
from pathlib import Path

from xsx import (ClothGrid, HairStrand, HairSystem, ParticleEmitter,
                 PlaneCollider, RigidBody, RigidWorld, SphereCollider,
                 analyze_wav, bake_status, build_bake_manifest,
                 execute_bake, limiter_gain_db, load_bake_file,
                 normalize_gain_db, peaks_from_samples, run_bake,
                 silence_ranges, trim_suggestion)
from xsx.errors import ValidationError
from xsx.specs import PhysicsBodySpec, PhysicsSpec, VFXSpec

GROUND = PlaneCollider((0, 0, 1), 0.0, restitution=0.5, friction=0.5)


def simulate(stepper, seconds, fps=60):
    for _ in range(int(seconds * fps)):
        stepper(1.0 / fps)


class RigidTests(unittest.TestCase):
    def test_ball_falls_bounces_and_settles_on_ground(self):
        body = RigidBody("ball", (0, 0, 2.0), radius=0.5,
                         restitution=0.5)
        world = RigidWorld([body], [GROUND])
        heights = []
        for _ in range(60 * 6):
            world.step(1 / 60)
            heights.append(body.position[2])
            self.assertGreaterEqual(body.position[2], 0.5 - 1e-9)
        self.assertLess(min(heights[:60]), 0.6)       # reached ground
        self.assertAlmostEqual(body.position[2], 0.5, places=6)
        self.assertEqual(body.velocity, (0.0, 0.0, 0.0))  # asleep

    def test_free_fall_matches_gravity(self):
        body = RigidBody("drop", (0, 0, 10.0), radius=0.1,
                         linear_damping=0.0)
        world = RigidWorld([body], substeps=10)
        simulate(world.step, 1.0)
        # z = 10 - 4.905, semi-implicit Euler within a few cm.
        self.assertAlmostEqual(body.position[2], 10 - 4.905, delta=0.1)
        self.assertAlmostEqual(body.velocity[2], -9.81, delta=0.05)

    def test_sphere_collision_transfers_momentum(self):
        a = RigidBody("a", (-1.0, 0, 0), velocity=(2, 0, 0),
                      radius=0.5, restitution=1.0, linear_damping=0.0,
                      use_gravity=False)
        b = RigidBody("b", (1.0, 0, 0), radius=0.5, restitution=1.0,
                      linear_damping=0.0, use_gravity=False)
        world = RigidWorld([a, b])
        simulate(world.step, 1.5)
        # Equal mass elastic hit: a stops, b leaves at a's speed.
        self.assertAlmostEqual(a.velocity[0], 0.0, delta=0.05)
        self.assertAlmostEqual(b.velocity[0], 2.0, delta=0.05)
        self.assertGreaterEqual(
            math.dist(a.position, b.position), 1.0 - 1e-6)

    def test_heavy_body_pushes_light_body_further(self):
        heavy = RigidBody("heavy", (-1.0, 0, 0), velocity=(1, 0, 0),
                          radius=0.5, mass_kg=10.0, restitution=0.0,
                          linear_damping=0.0, use_gravity=False)
        light = RigidBody("light", (0.6, 0, 0), radius=0.5,
                          mass_kg=1.0, restitution=0.0,
                          linear_damping=0.0, use_gravity=False)
        world = RigidWorld([heavy, light])
        simulate(world.step, 1.0)
        self.assertGreater(light.position[0], 0.6)
        self.assertGreater(light.velocity[0], heavy.velocity[0] - 1e-9)

    def test_kinematic_body_is_immovable(self):
        wall = RigidBody("wall", (0, 0, 0), radius=0.5,
                         kinematic=True, use_gravity=False)
        ball = RigidBody("ball", (-2, 0, 0), velocity=(3, 0, 0),
                         radius=0.5, restitution=0.5,
                         linear_damping=0.0, use_gravity=False)
        world = RigidWorld([wall, ball])
        simulate(world.step, 1.0)
        self.assertEqual(wall.position, (0.0, 0.0, 0.0))
        self.assertLess(ball.velocity[0], 0.0)  # bounced back

    def test_sphere_collider_and_validation(self):
        body = RigidBody("b", (0, 0, 3.0), radius=0.5, restitution=0.0)
        world = RigidWorld([body], [SphereCollider((0, 0, 0), 1.0)])
        simulate(world.step, 3.0)
        self.assertAlmostEqual(body.position[2], 1.5, delta=0.02)
        with self.assertRaises(ValidationError):
            RigidBody("x", (0, 0, 0), radius=0)
        with self.assertRaises(ValidationError):
            RigidWorld([body, body])
        with self.assertRaises(ValidationError):
            world.step(0)


class ClothTests(unittest.TestCase):
    def test_pinned_cloth_hangs_and_keeps_shape(self):
        cloth = ClothGrid(8, 8, spacing=0.1, origin=(0, 0, 2.0))
        simulate(cloth.step, 2.0)
        for i in range(8):  # top row pinned exactly
            self.assertEqual(cloth.positions[i][2], 2.0)
        bottom = cloth.positions[-1]
        self.assertLess(bottom[2], 1.45)   # hangs below the pins
        self.assertGreater(bottom[2], 1.1)
        self.assertLess(cloth.max_stretch(), 1.15)

    def test_wind_blows_cloth_sideways(self):
        cloth = ClothGrid(6, 6, spacing=0.1, origin=(0, 0, 2.0),
                          wind=(0, 6.0, 0))
        simulate(cloth.step, 2.0)
        free = cloth.positions[-1]
        self.assertGreater(free[1], 0.15)

    def test_cloth_rests_on_ground_plane(self):
        cloth = ClothGrid(5, 5, spacing=0.2, origin=(0, 0, 0.5),
                          pin_top_row=False, colliders=[GROUND])
        simulate(cloth.step, 2.0)
        for position in cloth.positions:
            self.assertGreaterEqual(position[2], -1e-9)
        self.assertLess(cloth.max_stretch(), 1.2)

    def test_animated_pin_drags_cloth(self):
        cloth = ClothGrid(4, 6, spacing=0.1, origin=(0, 0, 2.0))
        for frame in range(120):
            for i in range(4):
                cloth.set_pin(i, (frame * 0.01 + i * 0.1, 0, 2.0))
            cloth.step(1 / 60)
        self.assertGreater(cloth.positions[-1][0], 0.5)
        with self.assertRaises(ValidationError):
            cloth.set_pin(10, (0, 0, 0))


class HairTests(unittest.TestCase):
    def test_strand_hangs_straight_under_gravity(self):
        strand = HairStrand((0, 0, 2.0), segments=8, length=0.8,
                            direction=(1, 0, 0))
        simulate(strand.step, 3.0)
        tip = strand.positions[-1]
        self.assertAlmostEqual(tip[2], 1.2, delta=0.05)
        self.assertAlmostEqual(tip[0], 0.0, delta=0.05)
        for i in range(1, len(strand.positions)):
            self.assertAlmostEqual(
                math.dist(strand.positions[i - 1],
                          strand.positions[i]), 0.1, delta=0.01)

    def test_moving_root_makes_hair_trail(self):
        strand = HairStrand((0, 0, 2.0), segments=8, length=0.8)
        simulate(strand.step, 1.0)  # settle hanging
        for frame in range(60):
            strand.set_root((frame * 0.03, 0, 2.0))
            strand.step(1 / 60)
        self.assertLess(strand.positions[-1][0],
                        strand.positions[0][0] - 0.1)

    def test_hair_system_anchor_moves_all_roots(self):
        strands = [HairStrand((x * 0.1, 0, 2.0), segments=4,
                              length=0.4) for x in range(3)]
        system = HairSystem(strands)
        system.set_anchor((1.0, 0.5, 2.0))
        self.assertEqual(strands[0].root, (1.0, 0.5, 2.0))
        self.assertAlmostEqual(strands[2].root[0], 1.2)
        simulate(system.step, 0.5)
        self.assertEqual(len(system.snapshot()["strands"]), 3)


class ParticleTests(unittest.TestCase):
    def test_emission_rate_and_lifetime(self):
        emitter = ParticleEmitter(rate=60, lifetime=1.0,
                                  lifetime_random=0.0, speed=1.0)
        simulate(emitter.step, 2.0)
        self.assertEqual(emitter.emitted_total, 120)
        self.assertLessEqual(len(emitter.particles), 61)

    def test_deterministic_per_seed(self):
        def run(seed):
            emitter = ParticleEmitter(rate=120, seed=seed)
            simulate(emitter.step, 1.0)
            return emitter.snapshot()
        self.assertEqual(run(7), run(7))
        self.assertNotEqual(run(7)["particles"],
                            run(8)["particles"])

    def test_cap_and_ground_bounce(self):
        emitter = ParticleEmitter(origin=(0, 0, 0.2), rate=1000,
                                  lifetime=5.0, lifetime_random=0.0,
                                  speed=0.0, max_particles=50,
                                  colliders=[GROUND])
        simulate(emitter.step, 1.0)
        self.assertLessEqual(len(emitter.particles), 50)
        for particle in emitter.particles:
            self.assertGreaterEqual(particle.position[2], -1e-9)


class BakeTests(unittest.TestCase):
    def test_run_bake_is_deterministic_and_hashable(self):
        def make():
            body = RigidBody("ball", (0, 0, 1.0), radius=0.5)
            world = RigidWorld([body], [GROUND])
            return run_bake("drop", "rigid", world.step,
                            world.snapshot, fps=24, frames=25)
        first, second = make(), make()
        self.assertEqual(first, second)
        self.assertEqual(len(first["frames"]), 25)
        self.assertEqual(first["frames"][0]["frame"], 1)
        self.assertLess(first["frames"][-1]["state"]["bodies"][0]
                        ["position"][2], 1.0)

    def test_execute_bake_runs_manifest_entry_to_fresh(self):
        physics = PhysicsSpec(bodies=[PhysicsBodySpec(
            node_id="ball", kind="rigid", collision_shape="sphere")],
            bake_start_frame=1, bake_end_frame=13)
        manifest = build_bake_manifest(
            physics.to_dict(),
            [VFXSpec(id="sparks", kind="particles").to_dict()],
            fps=24, duration=0.5)
        body = RigidBody("ball", (0, 0, 1.0), radius=0.5)
        world = RigidWorld([body], [GROUND])
        with tempfile.TemporaryDirectory() as tmp:
            frames_path = execute_bake(manifest, "physics:ball", tmp,
                                       world.step, world.snapshot)
            document = load_bake_file(frames_path)
            self.assertEqual(len(document["frames"]), 13)
            status = bake_status(manifest, tmp)
            self.assertEqual(status["physics:ball"], "fresh")
            self.assertEqual(status["vfx:sparks"], "missing")
            # Tampering with the frames breaks the hash loudly.
            text = frames_path.read_text("utf-8").replace(
                '"rigid"', '"cloth"', 1)
            frames_path.write_text(text, "utf-8")
            with self.assertRaises(ValidationError):
                load_bake_file(frames_path)

    def test_bake_validation(self):
        with self.assertRaises(ValidationError):
            run_bake("x", "rigid", lambda dt: None, lambda: {},
                     fps=0, frames=10)
        with self.assertRaises(ValidationError):
            run_bake("x", "rigid", lambda dt: None, lambda: {},
                     fps=24, frames=0)


def write_wav(path, channels_samples, sample_rate=8000, width=2):
    channels = len(channels_samples)
    frames = len(channels_samples[0])
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(width)
        handle.setframerate(sample_rate)
        raw = bytearray()
        for i in range(frames):
            for channel in range(channels):
                value = channels_samples[channel][i]
                if width == 2:
                    raw += struct.pack("<h", int(value * 32767))
                elif width == 1:
                    raw += struct.pack("B", int((value + 1) * 127.5))
                elif width == 3:
                    scaled = int(value * 8388607)
                    raw += scaled.to_bytes(3, "little", signed=True)
        handle.writeframes(bytes(raw))


class AudioAnalysisTests(unittest.TestCase):
    def test_peaks_from_samples(self):
        peaks = peaks_from_samples([0.0, 0.5, -0.5, 0.25], 2)
        self.assertEqual(peaks, [(0.0, 0.5), (-0.5, 0.25)])
        self.assertEqual(peaks_from_samples([], 3),
                         [(0.0, 0.0)] * 3)
        with self.assertRaises(ValidationError):
            peaks_from_samples([0.0], 0)

    def test_wav_waveform_levels_and_silence(self):
        # 0.5s silence, 1s sine at 0.5 amplitude, 0.5s silence.
        rate = 8000
        samples = ([0.0] * (rate // 2)
                   + [0.5 * math.sin(2 * math.pi * 440 * i / rate)
                      for i in range(rate)]
                   + [0.0] * (rate // 2))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "take.wav"
            write_wav(path, [samples], sample_rate=rate)
            waveform = analyze_wav(path, buckets=100)
        self.assertAlmostEqual(waveform.duration, 2.0, places=3)
        self.assertAlmostEqual(waveform.peak_dbfs, -6.02, delta=0.1)
        self.assertLess(waveform.rms_dbfs, waveform.peak_dbfs)
        ranges = silence_ranges(waveform, min_duration=0.25)
        self.assertEqual(len(ranges), 2)
        self.assertAlmostEqual(ranges[0][1], 0.5, delta=0.05)
        start, end = trim_suggestion(waveform, padding=0.0)
        self.assertAlmostEqual(start, 0.5, delta=0.05)
        self.assertAlmostEqual(end, 1.5, delta=0.05)

    def test_stereo_and_sample_widths(self):
        left = [0.8] * 800
        right = [-0.4] * 800
        with tempfile.TemporaryDirectory() as tmp:
            for width in (1, 2, 3):
                path = Path(tmp) / f"w{width}.wav"
                write_wav(path, [left, right], width=width)
                waveform = analyze_wav(path, buckets=10)
                self.assertEqual(waveform.channels, 2)
                self.assertAlmostEqual(
                    waveform.channel_peaks[0][0][1], 0.8, delta=0.02)
                self.assertAlmostEqual(
                    waveform.channel_peaks[1][0][0], -0.4, delta=0.02)

    def test_limiter_and_normalize_gain(self):
        self.assertEqual(limiter_gain_db(-0.2, -1.0), -0.8)
        self.assertEqual(limiter_gain_db(-6.0, -1.0), 0.0)
        self.assertAlmostEqual(normalize_gain_db(-13.0, -1.0), 12.0)
        self.assertEqual(normalize_gain_db(-60.0, -1.0), 24.0)
        self.assertEqual(normalize_gain_db(-120.0, -1.0), 0.0)
        with self.assertRaises(ValidationError):
            limiter_gain_db(0.0, 1.0)

    def test_bad_wav_fails_loudly(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "not.wav"
            path.write_bytes(b"not audio at all")
            with self.assertRaises(ValidationError):
                analyze_wav(path)


if __name__ == "__main__":
    unittest.main()

"""Environment layers/procedural/weather + VFX particles.

Run:  python3 -m unittest tests.test_environment_vfx -v
"""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))

from environment import (
    ArtDirection, DepthLayer, LayerStack, WeatherSystem,
    blend_weather, default_stack, forest, generate_scene,
    get_weather_profile, sky_islands, village,
    weather_profile_names)
from environment.procedural import KINDS
from vfx import (
    EmitterConfig, LayeredEmitter, ParticleSystem,
    get_particle_preset, make_particle_system, particle_categories,
    particle_preset_names, waterfall_layers)


class TestLayers(unittest.TestCase):
    def test_bands_parallax_and_draw_order(self):
        stack = default_stack()
        self.assertEqual(stack.band("foreground"), "foreground")
        self.assertEqual(stack.band("character"), "midground")
        self.assertEqual(stack.band("sky"), "background")
        self.assertEqual(stack.names()[0], "sky")
        self.assertEqual(stack.names()[-1], "foreground")
        # foreground sweeps faster than the character, sky slower
        self.assertGreater(stack.parallax_factor("foreground"), 1.0)
        self.assertEqual(stack.parallax_factor("character"), 1.0)
        self.assertLess(stack.parallax_factor("sky"), 1.0)
        ox, _ = stack.parallax_offset("foreground", camera_x=1.0)
        self.assertLess(ox, -1.0)             # drifts against camera
        self.assertGreater(stack.scale_factor("foreground"), 1.0)

    def test_haze_and_dof_grow_with_distance_from_focus(self):
        stack = default_stack()
        self.assertLess(stack.haze_factor("character"),
                        stack.haze_factor("sky"))
        hazed = stack.apply_haze((0, 0, 0), "sky")
        for got, target in zip(hazed, stack.haze_colour):
            self.assertGreater(got, 0)
            self.assertLessEqual(got, target)
        self.assertEqual(stack.dof_factor("character"), 0.0)
        self.assertTrue(stack.is_sharp("character"))
        # blur both ways: foreground and far background
        self.assertGreater(stack.blur_radius("foreground"), 0.0)
        self.assertGreater(stack.blur_radius("sky"),
                           stack.blur_radius("background"))
        # ratio symmetry: half focus blurs like double focus
        stack.add(DepthLayer("near", 5.0))
        stack.add(DepthLayer("far", 20.0))
        self.assertAlmostEqual(stack.dof_factor("near"),
                               stack.dof_factor("far"), places=9)

    def test_occlusion_combines_multiplicatively(self):
        stack = LayerStack([
            DepthLayer("bg", 30.0, coverage=1.0),
            DepthLayer("mid", 15.0, coverage=0.5),
            DepthLayer("fg", 5.0, coverage=0.5, opacity=0.5),
        ])
        self.assertEqual([l.name for l in stack.occluders_of("bg")],
                         ["fg", "mid"])
        # visible = (1-.25)(1-.5) = .375
        self.assertAlmostEqual(stack.visible_fraction("bg"), 0.375)
        self.assertEqual(stack.occlusion_factor("fg"), 0.0)
        treatment = stack.treatment("bg", camera_x=2.0)
        self.assertEqual(treatment["band"], "background")
        self.assertIn("blur_radius", treatment)
        with self.assertRaises(ValueError):
            stack.add(DepthLayer("bg", 1.0))
        with self.assertRaises(ValueError):
            DepthLayer("bad", 0.0)


class TestProcedural(unittest.TestCase):
    def test_seeded_scene_is_deterministic_and_sorted(self):
        a = generate_scene(seed=42)
        b = generate_scene(seed=42)
        self.assertEqual(a, b)
        self.assertNotEqual(a, generate_scene(seed=43))
        depths = [p.depth for p in a]
        self.assertEqual(depths, sorted(depths, reverse=True))
        kinds = {p.kind for p in a}
        self.assertEqual(kinds, set(KINDS))

    def test_counts_density_and_bands(self):
        scene = generate_scene(seed=7, counts={"tree": 10, "cloud": 4})
        self.assertEqual(sum(p.kind == "tree" for p in scene), 10)
        self.assertEqual(sum(p.kind == "cloud" for p in scene), 4)
        dense = generate_scene(seed=7, counts={"tree": 10},
                               art=ArtDirection(density=2.0))
        self.assertEqual(len(dense), 20)
        for p in scene:
            self.assertTrue(0.0 <= p.x <= 1.0)
            self.assertTrue(all(0 <= c <= 255 for c in p.colour))
            if p.kind == "cloud":
                self.assertLess(p.y, 0.35)    # sky band
            if p.kind == "tree":
                self.assertGreater(p.y, 0.4)  # ground band
                self.assertIn("canopy_radius", p.params)
        with self.assertRaises(ValueError):
            generate_scene(counts={"dragon": 3})

    def test_art_direction_moves_look_not_layout_seed(self):
        red = ArtDirection(palette=((220, 40, 40),), colour_jitter=0.0,
                           saturation=1.0)
        scene = generate_scene(seed=3, counts={"tree": 6}, art=red)
        self.assertTrue(all(p.colour == (220, 40, 40) for p in scene))
        big = generate_scene(seed=3, counts={"tree": 6},
                             art=ArtDirection(scale_min=2.0,
                                              scale_max=2.0,
                                              exaggeration=2.0))
        self.assertTrue(all(p.scale == 2.0 for p in big))
        small_canopy = max(p.params["canopy_radius"] for p in
                           generate_scene(seed=3, counts={"tree": 6}))
        self.assertGreater(
            max(p.params["canopy_radius"] for p in big), small_canopy)

    def test_presets_and_variation(self):
        self.assertTrue(any(p.kind == "island"
                            for p in sky_islands(seed=2)))
        self.assertTrue(any(p.kind == "building"
                            for p in village(seed=2)))
        trees = [p for p in forest(seed=2) if p.kind == "tree"]
        self.assertGreater(len({p.variant for p in trees}), 1)
        self.assertGreater(len({p.seed for p in trees}), 1)
        building = next(p for p in village(seed=2)
                        if p.kind == "building")
        self.assertIn("windows_per_floor", building.params)
        water = next(p for p in generate_scene(
            seed=2, counts={"water": 3}) if p.kind == "water")
        self.assertIn("wave_phase", water.params)


class TestWeather(unittest.TestCase):
    def test_all_profiles_present(self):
        self.assertEqual(
            set(weather_profile_names()),
            {"rain", "snow", "fog", "wind", "dust", "storm",
             "lightning", "leaves", "fireflies", "embers", "pollen",
             "magic"})
        self.assertGreater(get_weather_profile("storm").rate,
                           get_weather_profile("rain").rate)
        self.assertGreater(get_weather_profile("fog").fog_density,
                           get_weather_profile("rain").fog_density)
        self.assertLess(get_weather_profile("embers").fall_speed, 0)
        with self.assertRaises(KeyError):
            get_weather_profile("hail")

    def test_sampling_is_deterministic_and_gusty(self):
        a, b = WeatherSystem("storm", seed=8), WeatherSystem(
            "storm", seed=8)
        for t in (0.0, 0.7, 3.25, 10.0):
            self.assertEqual(a.sample(t), b.sample(t))
        intensities = [a.intensity_at(t / 10) for t in range(100)]
        self.assertGreater(max(intensities) - min(intensities), 0.2)
        calm = WeatherSystem("fog", seed=8)
        calm_i = [calm.intensity_at(t / 10) for t in range(100)]
        self.assertLess(max(calm_i) - min(calm_i),
                        max(intensities) - min(intensities))
        wx, wy = a.wind_at(1.0)
        self.assertGreater(math.hypot(wx, wy), 0.0)
        field = a.wind_field()
        self.assertGreater(field.strength, 0.0)
        self.assertNotEqual(field.sample(0, 0, 1.0), (0.0, 0.0))

    def test_lightning_schedule_and_flash(self):
        storm = WeatherSystem("lightning", seed=4)
        events = storm.lightning_events(120.0)
        self.assertGreater(len(events), 3)
        self.assertEqual(events, sorted(events))
        # same seed, same schedule; flash peaks at the strike
        self.assertEqual(events,
                         WeatherSystem("lightning", seed=4)
                         .lightning_events(120.0))
        strike = events[0]
        self.assertGreater(storm.lightning_flash(strike), 0.9)
        self.assertLess(storm.lightning_flash(strike + 2.0), 0.05)
        self.assertEqual(WeatherSystem("rain").lightning_flash(1.0),
                         0.0)

    def test_blend_interpolates(self):
        mid = blend_weather("fog", "pollen", 0.5)
        fog, pollen = (get_weather_profile("fog"),
                       get_weather_profile("pollen"))
        self.assertAlmostEqual(
            mid.fog_density,
            (fog.fog_density + pollen.fog_density) / 2)
        self.assertEqual(blend_weather("fog", "pollen", 0).rate,
                         fog.rate)
        self.assertEqual(blend_weather("fog", "pollen", 5).rate,
                         pollen.rate)          # clamped


class TestParticles(unittest.TestCase):
    def test_emission_rate_lifetime_and_cap(self):
        system = ParticleSystem(EmitterConfig(
            rate=60, lifetime=(0.5, 0.5), max_particles=25), seed=1)
        system.simulate(1.0)
        self.assertLessEqual(system.alive_count, 25)
        self.assertGreater(system.total_spawned, 40)
        # fractional credit: 90/s for 0.1s spawns 9, not 6 or 12
        frac = ParticleSystem(EmitterConfig(
            rate=90, lifetime=(5, 5)), seed=1)
        for _ in range(6):
            frac.step(1.0 / 60.0)
        self.assertEqual(frac.total_spawned, 9)
        # everything dies after its lifetime
        burst = ParticleSystem(get_particle_preset("impact"), seed=1)
        burst.step(1.0 / 60.0)
        self.assertEqual(burst.alive_count, 36)
        burst.simulate(1.0)
        self.assertEqual(burst.alive_count, 0)

    def test_curves_wind_turbulence_and_determinism(self):
        cfg = EmitterConfig(rate=0, burst=1, lifetime=(1.0, 1.0),
                            direction=(1, 0), speed=(0.0, 0.0),
                            spread=0.0, drag=0.0, turbulence=0.0,
                            wind=(1.0, 0.0), size=(0.1, 0.2),
                            opacity=(1.0, 0.0),
                            colour=((0, 0, 0), (255, 255, 255)))
        system = ParticleSystem(cfg, seed=2)
        system.step(0.5)
        snap = system.snapshot()[0]
        self.assertGreater(snap["x"], 0.05)   # wind pushed it
        self.assertAlmostEqual(snap["fraction"], 0.5, delta=0.02)
        self.assertTrue(0.1 < snap["size"] < 0.25)
        self.assertTrue(0.3 < snap["opacity"] < 0.7)
        self.assertTrue(80 < snap["colour"][0] < 175)
        # callable wind (a WindField-shaped sampler) also works
        blown = ParticleSystem(cfg.with_overrides(wind=(0, 0)),
                               seed=2, wind=lambda x, y, t: (0.0, -2.0))
        blown.step(0.5)
        self.assertLess(blown.snapshot()[0]["y"], -0.05)
        a = make_particle_system("smoke", seed=6)
        b = make_particle_system("smoke", seed=6)
        self.assertEqual(a.simulate(1.5), b.simulate(1.5))

    def test_presets_cover_categories(self):
        self.assertEqual(set(particle_categories()),
                         {"water", "smoke", "fire", "atmospheric",
                          "motion"})
        for category in particle_categories():
            self.assertTrue(particle_preset_names(category))
        self.assertIn("spray", particle_preset_names("water"))
        self.assertIn("flame", particle_preset_names("fire"))
        self.assertIn("speed-lines", particle_preset_names("motion"))
        cfg = get_particle_preset("flame", rate=10)
        self.assertEqual(cfg.rate, 10)
        self.assertNotEqual(get_particle_preset("flame").rate, 10)
        with self.assertRaises(KeyError):
            get_particle_preset("confetti")
        with self.assertRaises(ValueError):
            EmitterConfig(shape="torus")

    def test_bake_random_access_cache_and_prewarm(self):
        system = make_particle_system("embers", seed=5)
        bake = system.bake(1.0, fps=24)
        self.assertEqual(len(bake), 25)
        self.assertEqual(bake.frame_at(0.5), bake.frames[12])
        self.assertEqual(bake.frame_at(99), bake.frames[-1])
        self.assertIs(bake, system.bake(1.0, fps=24))
        again = make_particle_system("embers", seed=5).bake(1.0, fps=24)
        self.assertEqual(bake.frames, again.frames)
        # prewarm: smoke is already developed on frame 0
        smoke = make_particle_system("smoke", seed=5,
                                     prewarm=2.0).bake(0.5, fps=24)
        self.assertGreater(len(smoke.frames[0]), 10)


class TestWaterfall(unittest.TestCase):
    def test_layered_params(self):
        layers = waterfall_layers(width=0.6, height=2.0, flow=1.0)
        self.assertEqual(set(layers),
                         {"sheet", "streaks", "foam", "mist", "spray"})
        for cfg in layers.values():
            self.assertEqual(cfg.category, "water")
            self.assertGreater(cfg.rate, 0)
        # sheet spans the width and falls; foam/mist sit at the base
        self.assertEqual(layers["sheet"].shape_size[0], 0.6)
        self.assertGreater(layers["sheet"].gravity, 0)
        self.assertEqual(layers["foam"].origin[1], 2.0)
        self.assertLess(layers["mist"].gravity, 0)   # mist rises
        # flow scales rates; taller falls live longer
        flood = waterfall_layers(flow=2.0)
        self.assertAlmostEqual(flood["sheet"].rate,
                               2 * layers["sheet"].rate)
        tall = waterfall_layers(height=4.0)
        self.assertGreater(tall["sheet"].lifetime[1],
                           layers["sheet"].lifetime[1])

    def test_layered_emitter_runs_and_bakes(self):
        falls = LayeredEmitter.waterfall(seed=9)
        self.assertGreater(falls.alive_count, 0)     # prewarmed
        falls.simulate(1.0)
        by_layer = falls.snapshot_by_layer()
        self.assertEqual(set(by_layer),
                         {"sheet", "streaks", "foam", "mist", "spray"})
        self.assertTrue(all(by_layer[name] for name in by_layer))
        tagged = {p["layer"] for p in falls.snapshot()}
        self.assertEqual(tagged, set(by_layer))
        # sheet particles are between lip and pool
        height = 1.6
        for p in by_layer["sheet"]:
            self.assertTrue(-0.2 < p["y"] < height + 0.35)
        bake = falls.bake(0.5, fps=24)
        self.assertEqual(len(bake), 13)
        self.assertGreater(len(bake.frames[0]), 0)
        twin = LayeredEmitter.waterfall(seed=9).bake(0.5, fps=24)
        self.assertEqual(bake.frames, twin.frames)


if __name__ == "__main__":
    unittest.main()

"""Part 1 parallax scroll continuity (script.js scrollAt).

Regression: the old scroll formula
    t * (beat === 5 ? 74 : 24) + (beat === 6 ? 260 : 0)
jumped +2110px at 42.2s (chase start) and -2330px at 51.8s (chase end),
teleporting every parallax layer. scrollAt is the analytic integral of
the scroll speed (24px/s, 74px/s during 42.2-51.8s), so it must be
continuous at every voice-beat boundary and everywhere else.

Run:  python3 -m unittest tests.test_part1_scroll -v
Requires node on PATH (script.js is require()-able; browser globals are
guarded). Skipped, not failed, when node is absent.
"""
import json
import os
import shutil
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "part1", "code", "script.js")
BOUNDARIES = [5, 13.5, 23.2, 27, 32.3, 42.2, 51.8]
# Analytic values: 24px/s up to 42.2, 74px/s to 51.8, then 24px/s.
EXPECTED = {0: 0.0, 5: 120.0, 13.5: 324.0, 23.2: 556.8, 27: 648.0,
            32.3: 775.2, 42.2: 1012.8, 51.8: 1723.2, 63: 1992.0}

NODE_SNIPPET = """
const m = require(process.env.PART1_SCRIPT);
const eps = 1e-4;
const out = { DURATION: m.DURATION, BEAT_START: m.BEAT_START,
              values: {}, boundaryDeltas: {}, samples: [] };
for (const t of JSON.parse(process.env.PART1_TIMES))
  out.values[t] = m.scrollAt(t);
for (const b of m.BEAT_START)
  out.boundaryDeltas[b] = m.scrollAt(b + eps) - m.scrollAt(b - eps);
for (let t = 0; t <= m.DURATION + 1e-9; t += 0.05)
  out.samples.push([t, m.scrollAt(t)]);
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node not on PATH")
class TestPart1Scroll(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        env = dict(os.environ, PART1_SCRIPT=SCRIPT,
                   PART1_TIMES=json.dumps(list(EXPECTED)))
        proc = subprocess.run(["node", "-e", NODE_SNIPPET], env=env,
                              capture_output=True, text=True, timeout=60)
        if proc.returncode != 0:
            raise AssertionError(
                f"node failed to load script.js:\n{proc.stderr}")
        cls.data = json.loads(proc.stdout)

    def test_duration_single_constant_63(self):
        self.assertEqual(self.data["DURATION"], 63)

    def test_beat_boundaries_unchanged(self):
        self.assertEqual(self.data["BEAT_START"], BOUNDARIES)

    def test_analytic_values(self):
        for t, want in EXPECTED.items():
            self.assertAlmostEqual(self.data["values"][str(t)], want,
                                   places=6, msg=f"scrollAt({t})")

    def test_continuous_at_every_beat_boundary(self):
        # Across a +-1e-4s window the scroll may move at most at the
        # fastest speed (74px/s): 74 * 2e-4 = 0.0148px. The old formula
        # moved ~2110px / ~2330px at 42.2 / 51.8.
        for b in BOUNDARIES:
            delta = self.data["boundaryDeltas"][str(b)]
            self.assertGreaterEqual(delta, 0, f"scroll went backwards at {b}")
            self.assertLessEqual(delta, 74 * 2e-4 + 1e-9,
                                 f"scroll jump at boundary {b}: {delta}px")

    def test_no_jump_anywhere_and_rate_bounds(self):
        # Every 0.05s step: monotonic, and the step size stays within
        # [24, 74] px/s, so there is no teleport between boundaries
        # either and the chase speed really is the fast rate.
        samples = self.data["samples"]
        self.assertGreater(len(samples), 1200)
        for (t0, s0), (t1, s1) in zip(samples, samples[1:]):
            dt = t1 - t0
            self.assertGreaterEqual(s1, s0, f"not monotonic at t={t0}")
            self.assertGreaterEqual(s1 - s0, 24 * dt - 1e-9,
                                    f"scroll too slow at t={t0}")
            self.assertLessEqual(s1 - s0, 74 * dt + 1e-9,
                                 f"scroll jump at t={t0}: {s1 - s0}px")

    def test_chase_is_fast_rest_is_slow(self):
        v = self.data["values"]
        # 32.3 -> 42.2 is all slow; 42.2 -> 51.8 all fast; 51.8 -> 63 slow.
        self.assertAlmostEqual(v["42.2"] - v["32.3"], 24 * 9.9, places=6)
        self.assertAlmostEqual(v["51.8"] - v["42.2"], 74 * 9.6, places=6)
        self.assertAlmostEqual(v["63"] - v["51.8"], 24 * 11.2, places=6)

    def test_old_jump_formula_gone(self):
        with open(SCRIPT, encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn("beat === 5 ? 74", src)
        self.assertNotIn("62s timeline", src)
        self.assertEqual(src.count("const DURATION"), 1,
                         "DURATION must be defined exactly once")


if __name__ == "__main__":
    unittest.main()

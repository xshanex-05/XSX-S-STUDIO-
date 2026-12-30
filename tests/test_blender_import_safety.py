"""Blender import-safety regression tests (plain python, no bpy).

Phase B+E: importing a blender/ library module must never delete or
mutate the scene, create materials, seed the global RNG, or write
files. Destructive ops live in reset_scene(), called only from
build/main entries. One-shot shot scripts are script-only: they raise
ImportError before any destructive op if imported.

Also covers the pure-math cloth solver (handmade_system.cloth_chain_step)
extracted by AST, since handmade_system itself imports bpy.
"""
import ast
import importlib
import math
import os
import sys
import types
import unittest

ROOT = os.path.join(os.path.dirname(__file__), "..")
BLENDER = os.path.join(ROOT, "blender")

LIBRARY_MODULES = [
    "leap_seedkeeper.py", "handmade_system.py", "leap2_firstlight.py",
    "leap3_daycycle.py", "lighting_system.py", "lighting_presets.py",
    "character_v2.py", "character_v3.py", "character_v4.py",
    "character_v5.py", "character_v6.py",
]
SCRIPT_ONLY = [
    "build_noir_shot.py", "hero_batch3.py", "hero_batch4.py",
    "hero_batch5.py", "hero_batch6.py", "hero_batch7.py",
    "hero_shots.py", "bench_hero.py", "face_v3_proof.py",
    "face_v4_proof.py", "face_v5_proof.py", "face_v6_proof.py",
]

DESTRUCTIVE = {
    "bpy.ops.object.delete", "bpy.ops.outliner.orphans_purge",
    "bpy.ops.wm.read_factory_settings", "bpy.ops.wm.open_mainfile",
    "bpy.ops.wm.save_as_mainfile", "bpy.ops.render.render",
}


def dotted(node):
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def parse(name):
    with open(os.path.join(BLENDER, name)) as fh:
        return ast.parse(fh.read())


def is_main_guard(node):
    return (isinstance(node, ast.If)
            and "__main__" in ast.unparse(node.test)
            and "!=" not in ast.unparse(node.test))


def is_script_guard(node):
    return (isinstance(node, ast.If)
            and "__main__" in ast.unparse(node.test)
            and "!=" in ast.unparse(node.test)
            and any(isinstance(n, ast.Raise) for n in ast.walk(node)))


def top_level_calls(tree):
    """(lineno, dotted-name) for calls executed at import time.

    Skips function/class bodies and __main__ blocks. For script-only
    files, everything after the script guard only runs as __main__,
    so the caller decides how to treat it.
    """
    calls = []
    guarded = False
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                             ast.ClassDef, ast.Import, ast.ImportFrom)):
            continue
        if is_script_guard(node):
            guarded = True
            calls.append((node.lineno, "__script_guard__"))
            continue
        if is_main_guard(node):
            continue
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call):
                calls.append((sub.lineno, dotted(sub.func),
                              "guarded" if guarded else "top"))
    return calls


class StaticAuditTest(unittest.TestCase):
    def test_no_unguarded_destructive_top_level_calls(self):
        for name in sorted(os.listdir(BLENDER)):
            if not name.endswith(".py"):
                continue
            for entry in top_level_calls(parse(name)):
                if len(entry) < 3:
                    continue
                lineno, call, where = entry
                if call in DESTRUCTIVE or (
                        call == "bpy.ops.object.select_all"):
                    self.assertEqual(
                        where, "guarded",
                        f"{name}:{lineno} destructive {call} at import "
                        f"time (move into reset_scene()/__main__)")

    def test_library_modules_have_no_import_side_effects(self):
        forbidden_prefixes = ("bpy.ops.", "bpy.data.")
        forbidden = {"os.makedirs", "random.seed", "mat", "reset_scene"}
        for name in LIBRARY_MODULES:
            for entry in top_level_calls(parse(name)):
                if len(entry) < 3:
                    self.fail(f"{name}: library module must not be "
                              f"script-only guarded")
                lineno, call, _where = entry
                self.assertFalse(
                    call.startswith(forbidden_prefixes)
                    or call in forbidden,
                    f"{name}:{lineno} import-time side effect {call}")

    def test_script_only_files_guard_before_any_destructive_op(self):
        for name in SCRIPT_ONLY:
            tree = parse(name)
            guard_lines = [n.lineno for n in tree.body
                           if is_script_guard(n)]
            self.assertTrue(guard_lines, f"{name}: missing script guard")
            for entry in top_level_calls(tree):
                if len(entry) == 3 and entry[1] in DESTRUCTIVE:
                    self.assertGreater(entry[0], guard_lines[0], name)

    def test_reset_scene_called_from_build_entries_only(self):
        # leap_seedkeeper: reset_scene defined, build_all calls it
        tree = parse("leap_seedkeeper.py")
        funcs = {n.name: n for n in tree.body
                 if isinstance(n, ast.FunctionDef)}
        self.assertIn("reset_scene", funcs)
        self.assertIn("init_materials", funcs)
        build_calls = {dotted(c.func) for c in ast.walk(funcs["build_all"])
                       if isinstance(c, ast.Call)}
        self.assertIn("reset_scene", build_calls)
        # leap2/leap3: build_all calls L.reset_scene()
        for name in ("leap2_firstlight.py", "leap3_daycycle.py"):
            funcs = {n.name: n for n in parse(name).body
                     if isinstance(n, ast.FunctionDef)}
            calls = {dotted(c.func) for c in ast.walk(funcs["build_all"])
                     if isinstance(c, ast.Call)}
            self.assertIn("L.reset_scene", calls, name)


class _RecordingStub:
    """bpy/mathutils stand-in that records every call."""

    def __init__(self, log, path=""):
        object.__setattr__(self, "_log", log)
        object.__setattr__(self, "_path", path)

    def __getattr__(self, item):
        return _RecordingStub(self._log, f"{self._path}.{item}")

    def __call__(self, *args, **kwargs):
        self._log.append(self._path)
        return _RecordingStub(self._log, self._path + "()")


class StubImportTest(unittest.TestCase):
    def test_importing_library_modules_touches_nothing(self):
        log = []
        bpy = types.ModuleType("bpy")
        bpy.ops = _RecordingStub(log, "bpy.ops")
        bpy.data = _RecordingStub(log, "bpy.data")
        bpy.context = _RecordingStub(log, "bpy.context")
        mathutils = types.ModuleType("mathutils")
        mathutils.Vector = _RecordingStub(log, "Vector")
        names = ["leap_seedkeeper", "handmade_system", "leap2_firstlight",
                 "leap3_daycycle", "lighting_system", "lighting_presets"]
        saved = {n: sys.modules.get(n) for n in names + ["bpy", "mathutils"]}
        sys.modules["bpy"] = bpy
        sys.modules["mathutils"] = mathutils
        for n in names:
            sys.modules.pop(n, None)
        sys.path.insert(0, BLENDER)
        try:
            for n in names:
                importlib.import_module(n)
        finally:
            sys.path.remove(BLENDER)
            for n, mod in saved.items():
                if mod is None:
                    sys.modules.pop(n, None)
                else:
                    sys.modules[n] = mod
        bad = [c for c in log if c.startswith(("bpy.ops", "bpy.data"))]
        self.assertEqual(bad, [],
                         f"import called into bpy scene/data: {bad}")


def load_cloth_step():
    tree = parse("handmade_system.py")
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
              and n.name == "cloth_chain_step")
    ns = {"math": math}
    exec(compile(ast.Module([fn], []), "cloth_chain_step", "exec"), ns)
    return ns["cloth_chain_step"]


def min_midpoint_distance(state, seg_len=0.062):
    pts, cum_x, cum_z, px, py, pz = [], 0.0, 0.0, 0.0, 0.0, 0.0
    scale = 1.9 / len(state)
    for st in state:
        cum_x += st[0] * scale
        cum_z += st[1] * scale
        dx = math.sin(cum_z)
        dy = math.sin(cum_x) * math.cos(cum_z)
        dz = -math.cos(cum_x) * math.cos(cum_z)
        pts.append((px + dx * seg_len / 2, py + dy * seg_len / 2,
                    pz + dz * seg_len / 2))
        px += dx * seg_len
        py += dy * seg_len
        pz += dz * seg_len
    return min(math.dist(pts[i], pts[j])
               for i in range(len(pts)) for j in range(i + 2, len(pts)))


class ClothSolverTest(unittest.TestCase):
    def test_extreme_drive_stays_bounded(self):
        step = load_cloth_step()
        state = [[0.0, 0.0, 0.0, 0.0] for _ in range(6)]
        for _ in range(500):  # zero damping + absurd targets
            step(state, [(5.0, -5.0)] * 6, 26.0, 0.0, 1 / 12, 0.062)
        for row in state:
            self.assertLessEqual(abs(row[0]), 1.25)
            self.assertLessEqual(abs(row[1]), 1.25)
            self.assertLessEqual(abs(row[2]), 7.0)
            self.assertLessEqual(abs(row[3]), 7.0)

    def test_neighbour_bend_limit(self):
        step = load_cloth_step()
        state = [[1.2, 0.0, 0.0, 0.0], [-1.2, 0.0, 0.0, 0.0],
                 [1.2, 0.0, 0.0, 0.0], [-1.2, 0.0, 0.0, 0.0]]
        step(state, [(s[0], s[1]) for s in state], 0.0, 4.2, 1 / 12, 0.062)
        for i in range(1, len(state)):
            self.assertLessEqual(abs(state[i][0] - state[i - 1][0]),
                                 0.62 + 1e-9)

    def test_min_distance_separates_hard_fold(self):
        step = load_cloth_step()
        state = [[0.0, 1.25, 0.0, 0.0] for _ in range(4)]
        before = min_midpoint_distance(state)
        self.assertLess(before, 1.85 * 0.062)
        for _ in range(60):
            step(state, [(s[0], s[1]) for s in state],
                 0.0, 4.2, 1 / 12, 0.062)
        self.assertGreaterEqual(min_midpoint_distance(state),
                                1.85 * 0.062 - 2e-5)

    def test_normal_motion_converges(self):
        step = load_cloth_step()
        state = [[0.2, 0.1, 0.0, 0.0] for _ in range(6)]
        for _ in range(240):
            step(state, [(0.3, 0.0)] * 6, 26.0, 4.2, 1 / 12, 0.062)
        self.assertAlmostEqual(state[0][0], 0.3, places=3)
        self.assertAlmostEqual(state[0][1], 0.0, places=3)


class VisualRegressionMarkersTest(unittest.TestCase):
    """Guard the Phase E visual fixes from silently reverting."""

    def _src(self, name):
        with open(os.path.join(BLENDER, name)) as fh:
            return fh.read()

    def test_pines_are_branch_tiers_not_blobs(self):
        src = self._src("leap_seedkeeper.py")
        self.assertIn("PineBranch", src)
        self.assertIn("PineTier", src)
        self.assertNotIn("PineTop", src)
        src2 = self._src("leap2_firstlight.py")
        self.assertIn("SPBranch", src2)
        self.assertIn("SPTier", src2)

    def test_fringe_is_sculpted_locks_not_band(self):
        src = self._src("leap_seedkeeper.py")
        self.assertIn("FringeLock", src)
        self.assertIn("FringeUnder", src)
        self.assertNotIn('f"Fringe{i}"', src)

    def test_cradle_is_narrow(self):
        src = self._src("leap_seedkeeper.py")
        self.assertIn("lerp(sh_x, -0.65, cradle)", src)
        self.assertIn("lerp(sh_z, -sgn * 0.50, cradle)", src)
        self.assertIn("cradle_pos", src)


if __name__ == "__main__":
    unittest.main()

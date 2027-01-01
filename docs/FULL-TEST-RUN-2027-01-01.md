# Full test run 2027-01-01

- Curated CI: `python3 scripts/ci_local.py` PASS (compileall,
  curated unittest, node check). Simulation suite added to curated
  list (30 modules).
- Core+sync+simulation: `python3 -m unittest
  tests.test_xsx_platform_core tests.test_xsx_sync
  tests.test_xsx_simulation_audio` — Ran 72 tests OK.
- Blender headless: simulation ops 24/24 PASS, platform 72 checks PASS.
- Full discovery: `timeout 1200 python3 -m unittest discover -s tests`
  — Ran 1030 tests in 835.978s, OK (expected failures=67), exit 0.
  First attempt was interrupted by a VM restart at ~500 tests with
  no failures shown; rerun completed clean. 67 expected failures are
  the classified historical micro-metrics (see triage doc), not passes.
- GitHub Actions still not operational (workflows permission).

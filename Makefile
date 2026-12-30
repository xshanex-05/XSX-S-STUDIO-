# XSX Studio local CI (see docs/CI.md).
PYTHON ?= python3

.PHONY: ci test check

# Full local mirror of .github/workflows/ci.yml gates.
ci:
	$(PYTHON) scripts/ci_local.py

# Curated unittest suite only: same 9 modules as ci.yml / ci_local.py.
test:
	$(PYTHON) -m unittest tests.test_production_engine tests.test_lighting_presets tests.test_blender_import_safety tests.test_part1_scroll tests.test_lipsync tests.test_lipsync_prep tests.test_shorts_hold tests.test_ci_local tests.test_asset_scripts_portable

# Quick gates: curated tests + node check, no compileall.
check:
	$(PYTHON) scripts/ci_local.py --quick

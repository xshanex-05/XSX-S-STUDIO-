# CI — local runner now, GitHub Actions in ~2 minutes

## Why GitHub has no CI yet

`.github/workflows/ci.yml` exists in the local repo (added in commit
`a8d049e`; counts/install updated locally 2026-12-31, not pushed),
but pushes through the GitHub
App/API are rejected with **403** for any
path under `.github/workflows/`: the App token does not have the
**workflows** permission, and GitHub refuses to create or update
workflow files without it. Ordinary files (including this doc) push
fine — only `.github/workflows/*` is blocked. So until the owner does
one of the two fixes below, GitHub runs no CI and the local runner is
the gate.

## Local CI (works today)

`scripts/ci_local.py` (stdlib only) mirrors the `ci.yml` gates:

1. `python -m compileall -q .` — syntax-check every Python file,
   including `blender/*.py` (compileall does not import them, so no
   `bpy` needed).
2. Curated unittest suite: `tests.test_production_engine`,
   `tests.test_lighting_presets`, `tests.test_blender_import_safety`,
   `tests.test_part1_scroll`, `tests.test_lipsync`,
   `tests.test_lipsync_prep`, `tests.test_shorts_hold`,
   `tests.test_ci_local`, `tests.test_asset_scripts_portable`
   (same nine modules, same order, in `ci.yml`, the local runner,
   and `make test`; 120 tests, verified green 2026-12-31).
3. `node --check part1/code/script.js` — skipped with a clear message
   if node is not installed (a skip does not fail the run).

Local is not identical to GitHub: it runs your current Python only
(no 3.11 + 3.12 matrix), does not install dependencies (`ci.yml`
installs the exact `requirements.lock`: Pillow 10.2.0,
numpy 1.26.4; `requirements.txt` holds the supported ranges and
`requirements-dev.txt` pulls those ranges for local development),
and treats a missing Node as a skip where `ci.yml` installs Node 20
and always runs the check. A local PASS is the gate today, not a
guarantee the matrix would pass.

Usage:

```bash
make ci        # all gates above
make check     # quick: skip compileall
make test      # curated suite only: same 9 modules as ci.yml

python3 scripts/ci_local.py           # same as make ci
python3 scripts/ci_local.py --quick   # skip compileall
python3 scripts/ci_local.py --list    # show gates, run nothing
python3 scripts/ci_local.py --full    # full discovery instead of curated
```

`--full` replaces the curated suite with `unittest discover`. Warning:
it is slow (>10 min serial). As of 2026-12-31 the full suite is
62 modules / 588 tests with 67 documented expected failures
(superseded cycle assertions, kept verbatim and still run) and
0 failures; see `docs/FULL-TEST-TRIAGE-2026-12-30.md` (per-module
table plus 2026-12-31 addendum). The curated default is the green
gate. Exit code is nonzero if any non-skipped gate fails; each
gate and the total are timed in the summary. Note
`workflow_dispatch` only re-runs the curated gates; `--full`
exists only in the local runner.

Optional pre-push hook (opt-in, nothing is installed by default):

```bash
sh scripts/install-hooks.sh   # sets core.hooksPath=.githooks
```

That makes `git push` run `ci_local.py --quick` first. Bypass once
with `git push --no-verify`; remove with
`git config --unset core.hooksPath`.

## Enable real GitHub Actions (owner, ~2 minutes, web UI)

The web UI is not subject to the App's missing permission. On
github.com, in this repo (owner account, exact steps):

1. Open the repo's **Code** tab on branch `main`.
2. **Add file → Create new file**.
3. Name it exactly `.github/workflows/ci.yml` (typing the slashes
   creates the folders). If GitHub says the file already exists,
   stop — someone already enabled it; check the **Actions** tab
   instead of overwriting.
4. Paste the full content from the fenced block below, nothing
   before or after it (no markdown fences).
5. **Commit changes** directly to `main`. If branch protection
   blocks a direct commit, choose "Create a new branch and start a
   pull request", open the PR, and merge it — the workflow file
   must land on `main` for push/PR triggers to use it.
6. Open the **Actions** tab: a **CI** run should start on that
   commit with three jobs — `Python 3.11`, `Python 3.12`, and
   `Node syntax check`. All green means GitHub CI is live; every
   later push/PR then runs it automatically.
7. If no run appears: **Settings → Actions → General** and confirm
   Actions are allowed for this repository, then re-check the
   **Actions** tab (a first-time workflow may also wait for you to
   enable workflows there). Do not paste the file a second time.

Important: enabling CI this way does not fix the App permission.
Every later change to `.github/workflows/ci.yml` pushed through
the App/API will still 403, so workflow edits need the same web-UI
route (open the file on github.com, pencil icon, edit, commit) —
and this doc's embedded copy must be updated in the same change.

Alternative fix: grant the GitHub App (or the token used for API
pushes) the **workflows** permission / `workflow` scope, then push the
existing local `.github/workflows/ci.yml` normally. Either route ends
with the same file on GitHub; the web-UI paste needs no permission
changes.

## Exact `ci.yml` content (copy from here)

Byte-for-byte copy of the local `.github/workflows/ci.yml`
(2,173 bytes, SHA-256
`17fd09eb7f84bff6ae7070319b159362ed23ebdd6192148bdc0f32b2f4032103`,
verified identical 2026-12-31). If the local file changes, update
this block to match and re-verify, e.g.:

```bash
python3 - <<'EOF'
import re, pathlib
ci = pathlib.Path(".github/workflows/ci.yml").read_bytes()
doc = pathlib.Path("docs/CI.md").read_text(encoding="utf-8")
emb = re.search(r"```yaml\n(.*?)```", doc, re.S).group(1).encode()
print("identical:", ci == emb, len(ci), len(emb))
EOF
```

```yaml
name: CI

on:
  push:
  pull_request:
  workflow_dispatch:

permissions:
  contents: read

concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: true

jobs:
  python:
    name: Python ${{ matrix.python-version }}
    runs-on: ubuntu-latest
    timeout-minutes: 45
    strategy:
      fail-fast: false
      matrix:
        python-version: ["3.11", "3.12"]
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: ${{ matrix.python-version }}
          cache: pip
          cache-dependency-path: |
            requirements.txt
            requirements-dev.txt
            requirements.lock

      - uses: actions/setup-node@v4
        with:
          node-version: "20"

      - name: Install dependencies
        run: |
          python -m pip install --upgrade pip
          python -m pip install -r requirements.lock

      # Syntax-check every Python file, including blender/*.py (compileall
      # does not import them, so Blender's bpy is not needed here).
      - name: Compile all Python sources
        run: python -m compileall -q .

      # Curated fast suite (9 modules, 120 tests): verified green
      # locally 2026-12-31. The full discover suite (62 files,
      # 588 tests, 67 documented expected failures, 0 failures)
      # is slow (>10 min); run it locally with
      # scripts/ci_local.py --full. workflow_dispatch only
      # re-runs these same curated gates.
      - name: Run unit tests (curated)
        run: >-
          python -m unittest
          tests.test_production_engine
          tests.test_lighting_presets
          tests.test_blender_import_safety
          tests.test_part1_scroll
          tests.test_lipsync
          tests.test_lipsync_prep
          tests.test_shorts_hold
          tests.test_ci_local
          tests.test_asset_scripts_portable

  node:
    name: Node syntax check
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-node@v4
        with:
          node-version: "20"

      - name: Syntax-check part1 script
        run: node --check part1/code/script.js
```

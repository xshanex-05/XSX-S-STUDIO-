# XSX Studio

Original code-animation studio by **xshanex**. Experiment. Study. Execute.

This repo is the project's shared memory: source code, development logs,
and review reports live here so reviewers (GPTWeb) can read the current
state directly instead of receiving handoff packages. Read `MEMORY.md`
first; it is the shared-memory file MuseCold, GPTWeb, and xshanex update
after every big batch or owner decision. Most rendered
videos and large output folders are **not** in git. See "What is and is
not here" below.

**This project is not production ready.** It is demo-only until the owner
approves a specific piece. Nothing in this repo should be read as
published, deployed, or owner-approved unless `docs/STATUS.md` says so
with a date and a name.

## Status labels

Every status claim in this repo uses these labels. They are not
interchangeable.

| Label | Meaning |
| --- | --- |
| `IMPLEMENTED` | Code exists in this repo. Says nothing about quality. |
| `TESTED` | Named automated tests were run and passed. The test command and count must be stated. |
| `VISUALLY VERIFIED` | A named person or the author inspected rendered frames, ideally at phone size (390px). Not approval. |
| `AUDIO VERIFIED` | A named person listened to the final audio. Loudness numbers (LUFS/dBTP) alone do not count. |
| `APPROVED` | The owner (xshanex) explicitly approved that exact version. |
| `PUBLISHED` | Posted publicly on a named platform, with a date. |
| `NOT TESTED` | Not run or not checked in the stated scope. |
| `BLOCKED` | Cannot proceed without a named decision, asset, or fix. |

Current summary (updated 2027-01-02, branch
`feat/xsx-v1-full-integration-hardening`, uncommitted at time of
writing; see `docs/STATUS.md` and REPORT.md §24 for detail). The
31 Dec 2026 rows below remain as dated history where not superseded:

| Piece | Status |
| --- | --- |
| XSX Studio V1 full integration (2027-01-02) | `IMPLEMENTED`, `TESTED` in named scopes. Canonical Project schema v2 (`FORMAT_VERSION=2`, v1 migration) with first-class `node_graph`/`timeline_pro`/`bitmap`/`audio_workspace`/`comp_stack`/`asset_library`/`character_templates`/`sim_vfx`; desktop 9 wired V1 panels (Nodes/Draw/Timeline Pro/Audio/Comp/Assets/QC/Character/Sim) with dirty status + shortcuts; sync externalizes large binaries to content-addressed `assets/<sha256>.bin` (server 422 on missing/corrupt refs, >16 MiB manifest test). Integration tests 40 (project 17 + sync-large 9 + desktop 14); curated local CI 55 modules. Benchmark `scripts/benchmark_integration.py` PASS (MP4 540x540, 12fps, 1.0s, ffprobe-verified, QC passed). Linux Xvfb GUI screenshots inspected (crowded/truncated at 1280x800). Windows launch, Android device run, Blender execution, GitHub Actions, owner/GPTWeb GUI verdict: `NOT TESTED`/`BLOCKED`. Not `APPROVED`, not `PUBLISHED`, no merge/deploy. REPORT.md §24. |
| Code engine v14 to v16 | `IMPLEMENTED`. v14 `VISUALLY VERIFIED` by GPTWeb with partial acceptance only. Not `APPROVED`, not `PUBLISHED`. Audio measured, not `AUDIO VERIFIED`. |
| Multi-story Story B and Story C | `IMPLEMENTED`, `TESTED` (production tests, below). Not `APPROVED`, not `PUBLISHED`, not `AUDIO VERIFIED`. |
| Blender shorts batches 1 to 7 | `IMPLEMENTED`, author-inspected. Not `APPROVED`, not `PUBLISHED`, not `AUDIO VERIFIED`. |
| Leap 1, Leap 2, Leap 3 | `IMPLEMENTED`, author-inspected proof scenes. Leap 3 lighting presets `TESTED`. Not `APPROVED`, not `PUBLISHED`, not `AUDIO VERIFIED`. |
| Part 1 web animation | `IMPLEMENTED` in `part1/`. Not integrated with the engine or Blender work. Not `APPROVED` or `PUBLISHED` per this repo. |
| Clockwork Garden (branch `feature/cinematic-rebuild`) | `IMPLEMENTED`, `TESTED`. New robot-gardener cinematic, clip/IK/cloth/hair/lighting/camera via ShotSampler; 16s stop-on-twos native 480x854; not merged, not `APPROVED`. See REPORT.md §14. |
| Lantern Keeper v3 (branch `feature/animation-engine-v3`) | `IMPLEMENTED`, `TESTED` (pure + real Blender headless integration). Clip-driven performance via ShotSampler + apply_shot_sample; not merged to main, not `APPROVED`, not `PUBLISHED`. See REPORT.md §13. |
| Full test suite | Superseded 2027-01-02: last full discovery (production-expansion run, 2027-01-02) PASS, 0 failures, 67 expected failures, 1 skipped; recount modules/tests from the actual run, do not trust a count written here (the 62 modules / 588 tests figure was 31 Dec 2026). Curated gate: `scripts/ci_local.py` CURATED_TESTS, 55 modules including the 3 integration suites. GitHub Actions `NOT TESTED`/`BLOCKED` (workflow permission; local only, `docs/CI.md`). |
| Exact Laika / Wildwood level | `BLOCKED` on puppet fabrication, sculpt/retopo/rig/hair asset labour, and a GPU or render-farm decision for longer Cycles work. Not claimed. |

## Direction (owner, Dec 2026)

- Short, punchy videos, many of them. No long episodes needed.
- Big leaps, not tiny incremental tweaks. Best effort, heavy studio work.
- Reusable technique systems that carry across future stories.
- Handmade / miniature stop-motion look (Wildwood / Laika as style
  reference, not copied) is the current visual target.
- Judge quality at phone size (390px), not by test counts or metrics.
- Demo-only until owner approval.

## Durations (as recorded in this repo)

Do not mix these up. They are different pieces, not one timeline.

| Piece | Duration | Source in repo |
| --- | ---: | --- |
| Part 1 web animation code timeline | 63s | `part1/code/script.js` (`DUR = 63`), `part1/code/README.md`. Any shorter final cut is a local render, not described by this code. |
| Code engine v14 demo | 14s | `docs/reports/xsx-v14-report.md` |
| Story B "The Last Tick" and Story C "Wind Above the City" | 36s each | ffprobe records in `docs/output-records/final/production/` (36.000s each) |
| Shorts batch variants | 6s each | `shorts/REPORT*.md`. Hero takes inside them vary (1.6s, 2.5s, then 4s), so a 6s short is not 6s of unique hero action. |
| Leap 1, Leap 2, Leap 3 proof scenes | 8s each | `docs/reports/LEAP1-seed-keeper-report.md`, `LEAP2-first-light-report.md`, `LEAP3-day-keeper-report.md` |

## Where things stand (30 Dec 2026)

Two production routes, both in this repo:

1. **Code engine** (pure Python + Pillow/numpy, no AI images)
   - v6 to v13: detective character, face/hands rigs, mesh renderer,
     props/sound demos, reflection, synthesized sound design.
   - v14 to v16: visual quality upgrade. Silhouette, lighting,
     materials, natural motion (envelope pocket insertion, planted-foot
     walk, acting). GPTWeb verdict on v14: partial acceptance.
   - Multi-story production layer (`production/`): reusable cast, sets,
     props, timeline, score. Story B and Story C, 36s each.
2. **Blender pipeline** (`blender/`, Blender 5.2 LTS, Cycles CPU)
   - Noir street proof shot: environment and lighting clearly above
     the code engine; character still the bottleneck.
   - Shorts batches 1 to 7 (`shorts/`): 6s vertical variants from hero
     shots, template-driven (one config dict per variant).
   - **Leap 1 "The Seed Keeper"** and **Leap 2 "The First Light"**:
     handmade clay/felt puppet worlds, stop-motion on twos,
     replacement faces, spring cloth chains, light cascades.
     Reusable system: `blender/handmade_system.py`.
   - **Leap 3 "The Day Keeper"**: heavy lighting and visual background
     system (`blender/lighting_presets.py` 9 mood presets,
     `blender/lighting_system.py`, `blender/grade_post.py`) proven by
     one cliff-top set transforming dawn to golden to dusk to night
     from a preset timeline alone. Report:
     `docs/reports/LEAP3-day-keeper-report.md`.

Full history: `DEVELOPMENT_LOG.md` (through 28 Dec),
`docs/STATUS-2026-12-30.md` (28 to 30 Dec), and `docs/STATUS.md`
(current summary, labels, and known discrepancies). Reports:
`docs/reports/`. File hashes: `docs/ASSET-MANIFEST.md`.

## Layout

| Path | What |
| --- | --- |
| `main.py`, `core/`, `character/`, `rendering/`, `scene/`, `animation/`, `audio/`, `physics/`, `rig/`, `presets/`, `story/` | Code engine. `rendering/_post.c` and `rendering/_zbuffer.c` are C source; the compiled `rendering/.cache/*.so` files are tracked binaries (see below). |
| `production/` | Multi-story production layer (cast, sets, kit, score, stories, render) |
| `blender/` | Blender character versions, hero batches, Leap 1/2/3, `handmade_system.py`, `lighting_system.py`, `lighting_presets.py`, `grade_post.py`, plus `BLENDER_PIPELINE_REPORT.md` and `HERO_BENCH_REPORT.md` |
| `shorts/` | Short-batch templates (`make_batch*.py`; no batch 5 script) and batch reports `REPORT*.md` |
| `tests/` | Recount from a run (historical: 62 files / 588 tests, 31 Dec 2026). Curated gate: 55 modules via `scripts/ci_local.py` CURATED_TESTS (2027-01-02); see Run / test. |
| `scripts/ci_local.py`, `Makefile`, `.githooks/` | Local CI runner mirroring `.github/workflows/ci.yml`, make targets, opt-in pre-push hook. See `docs/CI.md`. |
| `requirements.txt`, `requirements-dev.txt`, `requirements.lock` | Supported ranges, dev install (ranges), and exact lock (Pillow 10.2.0, numpy 1.26.4) that CI installs. |
| `MEMORY.md`, `REPORT.md` | Shared project memory and GPTWeb review report. |
| `legacy/` | Pre-package detective rigs (v1 to v5), reference only |
| `part1/code/` | Part 1 canvas animation (`script.js`, `style.css`, 63s timeline) |
| `part1/assets/` | Profile asset compose scripts and media-generation JSON records |
| `docs/STATUS.md` | Current status, labels, discrepancies, recommendations |
| `docs/CI.md` | Local CI, why GitHub Actions is not enabled yet, owner steps, embedded workflow copy |
| `docs/FULL-TEST-TRIAGE-2026-12-30.md` | Full-suite triage: 67 expected failures explained, per-module table, 31 Dec addendum |
| `docs/STATUS-2026-12-30.md` | Dated status log, 28 to 30 Dec 2026 |
| `docs/ASSET-MANIFEST.md` | SHA256 manifest of tracked text/source files, with the generating command |
| `docs/BINARY-INVENTORY-LOCAL.md` | Inventory of local-only binaries (not in git) |
| `docs/reports/` | Version reports v14 to v16, multi-story, Leap 1/2/3 |
| `docs/images/` | 5 proof poster PNGs that **are** tracked in git |
| `docs/output-records/`, `docs/shorts-records/` | Metrics, ffprobe, verification and report records copied from output folders |
| `docs/handoffs/` | GPTWeb review briefs and handoffs |
| `docs/README-v6-engine.md` | Historical v6 engine readme |
| `DEVELOPMENT_LOG.md` | Main development log (through 28 Dec 2026) |
| `CHANGELOG.md` | Changelog. Historical entries are partial; see its header note. |
| `DEVELOPMENT_DIRECTIVE.md`, `GPTWEB_HANDOFF.md`, `H*_*.md` | Earlier directives, handoffs and evidence notes |

## Clean-clone setup

Dependencies are declared in `requirements.txt` (supported ranges:
Pillow >=10.1,<11 and numpy >=1.26,<2), `requirements-dev.txt`
(local development, pulls the ranges), and `requirements.lock`
(exact verified versions Pillow 10.2.0 / numpy 1.26.4, which CI
installs). There is no `pyproject.toml`, and no clone URL is
recorded in the repo. Use the URL the owner gives you. Do not
guess one. A clean-clone install plus render has not been proven
end to end (`NOT TESTED`); the commands below are the documented
setup, verified only on the audit machine (Python 3.12.3).

```sh
git clone <owner-provided-url> xsx-studio
cd xsx-studio
python3 --version          # audit machine: Python 3.12.3
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.lock
python3 -c "import PIL, numpy; print(PIL.__version__, numpy.__version__)"
# expect: 10.2.0 1.26.4
```

Blender scripts additionally need Blender 5.2 LTS and are run with
Blender's own Python, for example `blender -b -P blender/leap3_daycycle.py`.
Cycles CPU renders are slow (roughly 6 to 15 s/frame at small sizes in
the batch reports, no GPU). Eevee headless and the Blender compositor
abort on the audit VM; see `docs/reports/LEAP3-day-keeper-report.md`.
A clean clone does **not** contain the local renders, `.blend` files,
or evidence ZIPs, so most proof outputs must be re-rendered before
any visual check.

## Run / test

Verified 31 Dec 2026 on Python 3.12.3 / Pillow 10.2.0 /
numpy 1.26.4, from the repo root:

```sh
python3 scripts/ci_local.py   # or: make ci
# compileall + curated suite (see CURATED_TESTS in the script)
# + node --check part1/code/script.js
make test                     # curated suite only
```

Full suite (slow, >10 min serial; sound/demo modules re-render):

```sh
python3 scripts/ci_local.py --full
# = python3 -m unittest discover -s tests
# Recount modules/tests from the actual run. Last full discovery
# (2027-01-02, production-expansion run): PASS, 0 failures,
# 67 expected failures, 1 skipped. The 62 modules / 588 tests
# figure was 31 Dec 2026 and is superseded.
# Integration suites only:
python3 -m unittest tests.test_integration_project \
  tests.test_integration_sync_large tests.test_integration_desktop
# End-to-end benchmark (writes evidence.json + MP4):
python3 scripts/benchmark_integration.py
```

GitHub Actions is not enabled yet: `.github/workflows/ci.yml`
exists locally but cannot be pushed through the GitHub App
(403, no workflows permission). The local runner above is the
gate until the owner enables it; exact steps in `docs/CI.md`.

Not verified, so treat as `NOT TESTED` until run:

```sh
python3 main.py                         # no argument means "all": face, hand, coat renders. Slow, writes output/
python3 main.py hand                    # narrower example; see the header of main.py for all modes
```

Outputs are written to `output/`, `blender/output/`, and similar
folders, which are gitignored. Do not commit them.

## Honest weaknesses (current)

- Faces and hands still stylised. Exact Laika/Wildwood level needs
  puppet fabrication and asset labour, not claimed here.
- Walk/run foot planting approximate; FK arms can read stiff.
- Replacement faces have no phoneme in-betweens; dialogue lip-sync unsolved.
- Cloth is segmented felt chains, not cloth simulation.
- Sound is synthesized and not ear-verified. LUFS numbers are
  measurements, not listening checks.
- Videos render small and upscale; soft at full size, phone-intended.
- Dependencies are locked (`requirements.lock`) and local CI
  passes, but GitHub Actions is not enabled yet (owner web-UI
  step, `docs/CI.md`) and there is no licence file in this repo.

## What is and is not here

Local-only binaries, per `docs/BINARY-INVENTORY-LOCAL.md` (30 Dec 2026):
**11,423 files, 9.82 GB** in total. That includes 96 MP4s, 8,880 JPGs,
2,349 PNGs, 41 WAVs, 27 ZIPs, 14 `.blend` files, 12 `.gz` files,
2 `.webp` files, and 2 `.so` files. They stay on the owner machine and
are not in GitHub. A clean clone cannot reproduce the exact proof
videos without re-rendering or receiving those files separately.

Exceptions that **are** tracked in git, despite being binary:

- 5 proof posters in `docs/images/*.png`
- `rendering/.cache/_post.so` and `rendering/.cache/_zbuffer.so`
  (compiled helpers; their C source is in `rendering/`)

No secrets, credentials, or account data should be in this repo. If
you find any, stop and tell the owner. Do not copy them elsewhere.

### The 71 versus 72 record count

Both numbers are correct under different counting rules. Commit
`cc06aad` ("Add missing records") touched 74 files: 72 added and
2 modified (`README.md`, `docs/STATUS-2026-12-30.md`). Of the 72 added
files, one is `docs/BINARY-INVENTORY-LOCAL.md` itself. Excluding that
inventory, 71 missing text records were added, which is the number in
`docs/STATUS-2026-12-30.md`. Counting the inventory as a record gives
72. There is no missing file implied by the difference.

## Versioning

Version names here are work labels, not releases. Code engine v6 to
v16, Blender character v2 to v6, shorts batches 1 to 7, and Leap 1 to 3
are separate sequences. Do not compare numbers across sequences.

Recommended from now on, until the owner decides otherwise:

- Tag only owner-approved milestones, for example `approved/<piece>-<date>`.
  No tag means not approved.
- Keep demo work on `main` only if the owner wants a single shared
  memory branch. Otherwise use short-lived branches per piece and
  merge after review.
- Record every status change in `docs/STATUS.md` with the label, date,
  and who verified it. Update `CHANGELOG.md` in the same change.
- Regenerate `docs/ASSET-MANIFEST.md` whenever tracked source changes.

## Branch protection recommendation

Not applied by this audit. For the owner to set on GitHub:

- Protect `main`: require a pull request before merging, require at
  least one review (GPTWeb or owner), dismiss stale approvals on new
  pushes, and block force pushes and branch deletion.
- Require status checks once GitHub Actions is enabled
  (`docs/CI.md`). Until then, require `python3 scripts/ci_local.py`
  (curated 55 modules, 2027-01-02) to be reported in the pull request.
- Restrict who can push directly to `main`. Keep an emergency bypass
  for the owner only, and log its use in `docs/STATUS.md`.
- Enable secret scanning and push protection if the plan allows it.
- Decide and record whether the repo is public or private. This
  checkout has no git remote configured, so visibility could not be
  verified from the repo alone.

## Review loop

Owner: xshanex (final approval). Implementation: MuseCold.
Independent review: GPTWeb reads this repo directly.
Next big steps: third handmade world and second puppet family member,
phoneme set for talking shorts, many-shorts batch from Leap 1 and 2
worlds. None of that makes the current work approved or published.

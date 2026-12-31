# XSX Studio cross-platform — sync server + Windows

Scope of this document: the workstation **sync server** and the
**Windows package**. The Android client is documented separately in
`docs/XSX-ANDROID.md`. Shared project model everywhere is the
canonical XSX manifest (`.xsx.json`, `format: "xsx-project"`,
`version: 1`, canonical-JSON `content_hash` — see `xsx/project.py`).
The sync server validates/migrates that envelope (v0 → v1 fills core
defaults; newer versions are rejected, never guessed) and a test
proves a server-accepted manifest opens through the `xsx` core.

Status labels: sync server `IMPLEMENTED`, `TESTED` (Linux);
Windows package `IMPLEMENTED`, structure/checksums `TESTED` on Linux,
Windows launch `NOT TESTED` (no Windows in the build VM);
NSIS `.exe` `NOT TESTED` (no `makensis` in the VM; `.nsi` source
ships in the zip). Nothing `APPROVED`/`PUBLISHED`.

## Sync server (`platform/sync/xsx_sync/`, stdlib only)

Note the package name: the folder is `platform/sync/`, the importable
package is `xsx_sync` — `platform` alone would shadow Python's stdlib
module of that name.

```sh
# Localhost dev mode (plain HTTP, loopback only, labelled):
PYTHONPATH=platform/sync python3 -m xsx_sync \
    --host 127.0.0.1 --port 8765 --root ./xsx-sync-data

# HTTPS on the LAN (recommended for a real phone), with Blender
# render execution enabled:
PYTHONPATH=platform/sync python3 -m xsx_sync \
    --host 0.0.0.0 --port 8765 --root ./xsx-sync-data \
    --tls-cert cert.pem --tls-key key.pem \
    --blender-exe /path/to/blender
```

The server prints a single-use pairing code (8 digits, 10-minute
expiry, lockout after 5 failed attempts). Only a salted PBKDF2 hash
of the code is stored. `POST /v1/pair` exchanges it for a bearer
token; only `sha256(token)` is stored (90-day expiry, revocable via
`POST /v1/auth/revoke`). **Every other endpoint returns 401 without
a valid token — health, projects, assets, renders and exports alike.
There is no unauthenticated render or project access.**

Binding a non-loopback address over plain HTTP is refused unless
`--allow-insecure-lan` is passed explicitly (health then reports
`mode: "insecure-lan-http"`; loopback HTTP reports
`localhost-dev-http`, TLS reports `https`).

### Endpoints (all except `/v1/pair` need `Authorization: Bearer …`)

| Method | Path | Purpose |
|---|---|---|
| POST | `/v1/pair` | pairing code → bearer token |
| GET | `/v1/health` | service/mode/project count (authenticated) |
| POST | `/v1/auth/revoke` | revoke the caller's token |
| GET | `/v1/projects` | list projects (revision, vector, status) |
| POST | `/v1/projects` | create from `{name,…}` or `{id, manifest}` (409 if id exists) |
| GET | `/v1/projects/{id}` | open: manifest + revision + version vector |
| GET | `/v1/projects/{id}/sync?since=N` | pull (or `up_to_date`) |
| PUT | `/v1/projects/{id}/sync` | push `{base_revision, manifest}` |
| POST | `/v1/projects/{id}/patch` | lightweight edits `{base_revision, ops}` |
| GET | `/v1/projects/{id}/assets` | asset registry from the manifest |
| PUT | `/v1/projects/{id}/assets/{path}?asset_id=&kind=` | upload raw bytes, `X-Sha256` header required and verified |
| GET | `/v1/projects/{id}/assets/{path}` | download, `X-Sha256` response header |
| POST | `/v1/projects/{id}/renders` | trigger render job `{kind, frame_start, frame_end, scene?, blend_path?}` → 202 |
| GET | `/v1/projects/{id}/renders[/{job}]` | monitor queue/jobs |
| POST | `/v1/projects/{id}/renders/{job}/cancel` | cancel queued/running job |
| GET | `/v1/projects/{id}/exports` | list exports with size + sha256 |
| GET | `/v1/projects/{id}/exports/{path}` | download export |
| GET | `/v1/projects/{id}/preview/frames` | PNG frames under `exports/` + `renders/` (natural-sorted) with `download_path`, size, sha256 + manifest `fps` |
| GET | `/v1/projects/{id}/preview/file/{exports\|renders}/{path}` | download one preview PNG (the frames' `download_path`) |

### Sync, conflicts, durability

- Each project has a monotonic `revision` and a version vector
  `{client_id: writes}`. Push/patch must send the `base_revision`
  they edited. A stale base returns **409** with both the server and
  client manifests; the client copy is preserved under
  `projects/{id}/conflicts/{conflict_id}.json` and the server
  manifest is untouched. No silent overwrite, ever.
- Patch ops: `keyframe.set` / `keyframe.delete` (motion + channel +
  time), `shot.update` (whitelisted shot fields), `status.set`
  (project or per-shot; stored in `metadata.status` /
  `metadata.shot_status` so the core schema stays valid),
  `timeline.set` (fps/duration), `project.rename`. The patched
  manifest is re-hashed and preserved like any push.
- Asset upload verifies sha256 before storing (mismatch → 422,
  nothing stored) and can register/update the manifest asset entry
  (bumps revision). Paths are traversal- and reserved-name-checked.
- All writes are temp-file + fsync + atomic rename + directory
  fsync, with a per-project `journal.log` intent/done record. On
  startup, leftover temp files are removed and render jobs left
  `running` by a crash/restart are marked `interrupted` (preserved,
  not silently resumed or lost).
- Render execution hooks, in order: an in-process
  `render_executor(job, project_dir, cancel_event)` callback when
  embedding; otherwise `--blender-exe` + an existing `.blend` in the
  project (`scene.blend` or `blend_path`) runs
  `blender -b <blend> --factory-startup --python-expr
  "import bpy; bpy.ops.xsx.run_render_queue()"` (the add-on queue).
  With neither, jobs honestly stay `queued` for the workstation
  operator — never faked as done. Cancel terminates the subprocess /
  sets the callback's cancel event.

A stdlib client for scripts is in `platform/sync/xsx_sync/client.py`.

## Windows package (`platform/windows/`)

```sh
python3 platform/windows/build_windows_package.py            # -> dist/
python3 platform/windows/build_windows_package.py \
    --verify dist/XSX-Studio-0.1.0-windows.zip
python3 platform/windows/build_windows_package.py --nsis     # needs makensis
```

Reproducible zip (sorted entries, fixed timestamps/permissions;
same inputs → byte-identical zip, test-verified), version pinned
(`0.1.0`, matching the add-on `bl_info`), `SHA256SUMS` inside covering
every file, `.sha256` sidecar outside. Contents: Blender add-on
(`xsx_studio/`), `xsx/` core, sync server (`platform/sync/xsx_sync/`),
`install.ps1` / `uninstall.ps1`, `launch-sync-server.bat` / `.ps1`,
`start-xsx-studio.bat`, `xsx-studio.nsi` (NSIS source, always
included; the `.exe` is built only where `makensis` exists),
`README-WINDOWS.md`, `VERSION`.

Exact Windows commands (from the unzipped package root; full detail
in `README-WINDOWS.md` inside the package):

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
# copies add-on+core to %APPDATA%\Blender Foundation\Blender\5.2\scripts\addons\
# and the sync server to %LOCALAPPDATA%\XSXStudio\
start-xsx-studio.bat
launch-sync-server.bat
powershell -ExecutionPolicy Bypass -File .\launch-sync-server.ps1 `
    -HostAddress 0.0.0.0 -TlsCert .\cert.pem -TlsKey .\key.pem
makensis .\xsx-studio.nsi   # optional installer .exe
```

**Honest limit:** the package was built and structure/checksum
verified on Linux; Windows launch, `install.ps1` against a real
Blender install, and the NSIS installer are `NOT TESTED` in this VM.
First run on a real Windows machine is the test.

## Tests

```sh
python3 -m unittest tests.test_xsx_sync -v
```

Covers 401s on every endpoint (no token and bad token), pairing
single-use + hashed storage + revoke, create/list/open/pull, push +
409 conflict preservation, patch (keyframe/shot/status), asset sha256
round-trip/mismatch/traversal, export list/download, render
trigger/monitor/cancel (callback executor and queued-without-
executor), preview-frame listing/download (PNG-only, natural
order, traversal/non-PNG refused), manifest migration + core-open
proof, interrupted-write
recovery, LAN-without-TLS refusal, an HTTPS round-trip with a
self-signed cert, and reproducible Windows package
structure/checksums.

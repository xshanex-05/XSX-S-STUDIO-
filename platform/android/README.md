# XSX Studio — Android companion

Genuine native Android app (Kotlin, single-module Gradle, AndroidX
Views, touch-first). **Not** a website, PWA or WebView wrapper —
there is no WebView anywhere in the code. The Windows workstation
runs the heavy studio (Blender/render); this phone reviews, tweaks
timing/status, imports media, starts/monitors/cancels renders and
downloads exports. See `docs/XSX-ANDROID.md` at repo root for the
user-facing description and heavy-limit disclosure.

## Layout

```text
platform/android/
  settings.gradle.kts  build.gradle.kts  gradle.properties
  gradle/wrapper/gradle-wrapper.properties   (jar: see Build)
  app/build.gradle.kts
  app/src/main/AndroidManifest.xml
  app/src/main/java/com/xshanex/xsxstudio/
    XsxApp.kt
    net/XsxApi.kt        <- the ONLY contract surface (interface)
    net/HttpXsxApi.kt    <- HttpURLConnection implementation
    net/ServerUrl.kt     <- transport gate (https default, LAN
                            cleartext only after explicit opt-in)
    net/Models.kt        <- tolerant wire models
    data/SecureStore.kt  <- Keystore AES-256-GCM token storage,
                            expiry, revocation wipe, opt-in store
    data/CacheStore.kt   <- offline cache + unsaved drafts (atomic)
    data/DraftEditor.kt  <- applies phone edits to draft manifest
    ui/ConnectActivity.kt  pairing code / token sign-in + warning
    ui/MainActivity.kt     Projects (new 2D/3D/Hybrid) | Renders |
                           Exports | More (connection, disconnect)
    ui/ProjectActivity.kt  overview + rename/status/fps-duration,
                           scenes/characters/assets/shots, SAF
                           import + asset download, render range,
                           sync + conflict UI
    ui/PreviewActivity.kt  frame-sequence player (sha-keyed cache,
                           scrub, offline replay)
    ui/TimelineActivity.kt keyframe add/edit/delete (offline draft)
    ui/StoryboardActivity.kt shot add/edit/delete + status (draft)
    ui/LimitsActivity.kt   heavy-limit + transport disclosure
  app/src/main/res/      layouts, theme, menu, icon, backup rules
  scripts/build-apk-manual.py  no-Gradle debug APK build + verify
  preview/               design previews (NOT device screenshots)
```

No networking/JSON library: platform `HttpURLConnection` + `org.json`
keep the client small and the API layer isolated behind `XsxApi`.

## Sync-server contract (client side)

Aligned 2027-01-01 to the real server
(`platform/sync/xsx_sync/server.py` + `tests/test_xsx_sync.py`);
this table is that contract, all endpoints under `/v1`. Base URL
is the workstation address the user pairs with, e.g.
`https://192.168.1.10:8765`. Transport: **https by default** (no
scheme typed becomes https). Cleartext `http://` is allowed only
to a private/loopback/link-local/`.local` host after the explicit
warning opt-in for that exact origin (stored in SecureStore,
removed on disconnect); cleartext to a public host is refused
outright, so the pairing code/token are never sent unencrypted
over the internet. Server-supplied absolute URLs must match the
paired origin and redirects are not followed, so the token cannot
be redirected to another host. The network security config
permits cleartext at OS level only because Android cannot scope
it dynamically per host; `net/ServerUrl.kt` + `HttpXsxApi` are
the default-deny enforcement gate. Self-signed certs are not
trusted. Auth:
`Authorization: Bearer <token>` on **everything except
`POST /v1/pair`** — health included. Errors are `{error: "..."}`.
Timestamps (`updated_at`, `queued_at`, `expires_at`) are epoch
seconds. Renders and exports are **per-project** on the server;
the Renders/Exports tabs aggregate across projects client-side.

| Method & path | Body | Success | Notes |
|---|---|---|---|
| `POST /v1/pair` | `{code, client_id, device_name}` | `{token, client_id, expires_at}` | one-time code; `client_id` is the phone's stable id (SecureStore) |
| `GET /v1/health` | — | `{ok, service, version, mode, manifest_version, client_id, projects}` | authenticated |
| `POST /v1/auth/revoke` | `{}` | `{revoked}` | Disconnect revokes first, then deletes token + Keystore key + opt-in locally; unconfirmed revocation is reported, not hidden |
| `GET /v1/projects` | — | `{projects:[{id,name,dimension,revision,vector,updated_at,content_hash,status}]}` | |
| `POST /v1/projects` | `{name, dimension?, fps?, duration?}` or `{id, manifest}` | `201 {id,revision,vector,updated_at,updated_by,manifest}` | New Project UI: name, dimension 2d/3d/hybrid, fps, duration; needs connection |
| `GET /v1/projects/{id}` | — | `{id,revision,vector,updated_at,updated_by,manifest}` | manifest = xsx-project `{format,version,content_hash,project:{…}}` |
| `GET /v1/projects/{id}/sync?since=N` | — | `{id,revision,vector,up_to_date:true}` or project payload + `up_to_date:false` | pull |
| `PUT /v1/projects/{id}/sync` | `{base_revision, manifest}` | project payload | manifest push: no draft edits, or draft has phone-local shot add/delete; `content_hash` stripped, server recomputes |
| `POST /v1/projects/{id}/patch` | `{base_revision, ops:[…]}` | project payload | draft edits; server applies + re-hashes |
| `GET /v1/projects/{id}/assets` | — | `{assets:[manifest asset entries]}` | |
| `PUT /v1/projects/{id}/assets/{path}?asset_id=&kind=` | raw bytes, `X-Sha256` header (required, verified) | `{path, sha256, size, revision?}` | import uses `assets/{sha8}-{name}` + `asset_id` registry entry (bumps revision) |
| `GET /v1/projects/{id}/assets/{path}` | — | raw bytes + `X-Sha256` header | client re-verifies sha256, deletes on mismatch |
| `POST /v1/projects/{id}/renders` | `{kind:"preview"\|"final", frame_start, frame_end}` | `202` job | whole project: frames 1..ceil(duration×fps) |
| `GET /v1/projects/{id}/renders` / `…/renders/{job}` | — | `{renders:[job]}` / job | job: `{id,project_id,kind,frame_start,frame_end,scene,blend_path,status,queued_at,queued_by,started_at,finished_at,detail}`; status ∈ queued/running/cancelling/done/failed/cancelled/interrupted; **no progress %** |
| `POST /v1/projects/{id}/renders/{job}/cancel` | `{}` | job | |
| `GET /v1/projects/{id}/exports` | — | `{exports:[{path,size,sha256}]}` | |
| `GET /v1/projects/{id}/exports/{path}` | — | raw bytes + `X-Sha256` | saved via SAF create-document |
| `GET /v1/projects/{id}/preview/frames` | — | `{project_id, fps, frames:[{source,path,download_path,size,sha256}]}` | PNGs under `exports/` + `renders/`, natural-sorted |
| `GET /v1/projects/{id}/preview/file/{exports\|renders}/{path}` | — | PNG bytes + `X-Sha256` | the frames' `download_path` |

Both push routes return `409 {error, conflict_id, server_revision,
server_manifest, client_manifest, vector}` on a stale base
revision — client shows Keep-mine / Take-workstation /
Decide-later, never silently overwrites.

Patch ops the phone sends (server names/fields verbatim):
`keyframe.set {motion,channel,time,value,interp}` (add/edit;
moving a key = set-new then delete-old),
`keyframe.delete {motion,channel,time}` (last key of a track is
blocked in UI, server rule), `shot.update {shot_id, fields}`
(start/end/subject/purpose/scale/scene_id/camera_id),
`status.set {status, shot_id?}` with status ∈
draft/in_progress/review/approved/final/blocked/archived (stored
in `metadata.status` / `metadata.shot_status`),
`timeline.set {fps, duration}`, `project.rename {name}`. Shot
add/delete have no server patch op: they are phone-local draft
ops (`shot.add`/`shot.delete`, never sent to `/patch`) and sync
by manifest PUT under the same base-revision conflict rule; the
conflict dialog says Keep-mine then replaces workstation changes
since the draft base. There is no note op on the server;
pre-alignment drafts migrate (`shot.status` → `status.set`,
keyframe index dropped, `note.add` and unknown ops dropped,
never replayed). Export frame preview = the PNG rows of that
project's exports list; project preview = `/preview/frames`.
Downloads (exports, assets, frames) verify sha256 (header and/or
listed value) and discard on mismatch.

Token lifecycle: pairing stores `expires_at`; an expired token
reads as unpaired and its material + Keystore key are wiped
(drafts/cache remain). A pasted token has unknown expiry locally;
server 401 surfaces as re-pair. Backup and device-transfer
extraction are disabled (`allowBackup=false`, backup/data-
extraction rules), so reinstalling means pairing again.

Offline behaviour: last good JSON is cached (`files/cache`,
atomic writes), edits are drafts (`files/drafts`) written on
every change and cleared only after a successful push or an
explicit conflict choice. Preview frames cache under
`cache/frames` keyed by frame sha256 (re-renders never replay
stale) and replay offline with their fps. Creating projects,
renders, imports and uncached downloads need the connection;
the Limits screen says so.

## Build

Requires JDK 17 and Android SDK (platform 34, build-tools 34).

```sh
cd platform/android
# one-time: generate the wrapper jar if it is absent
gradle wrapper --gradle-version 8.7     # or open in Android Studio
echo "sdk.dir=$HOME/Android/Sdk" > local.properties
./gradlew :app:assembleDebug
# APK: app/build/outputs/apk/debug/app-debug.apk
./gradlew :app:installDebug             # device/emulator attached
```

No-Gradle fallback (low-memory / no JDK network): the manual
script resolves dependencies with curl, compiles with
aapt2/kotlinc/d8, zipaligns, debug-signs and verifies with
apksigner + aapt badging:

```sh
python3 scripts/build-apk-manual.py \
  --output app/build/outputs/apk/debug/app-debug.apk
```

minSdk 26, target/compileSdk 34, applicationId
`com.xshanex.xsxstudio`, version 0.1.0. Release signing is not
configured (no store deploy from this repo state).

## Honest status

Source-complete companion. Build/emulator status is recorded in
`docs/XSX-ANDROID.md` — do not claim an APK exists unless that
file says one was produced and verified.

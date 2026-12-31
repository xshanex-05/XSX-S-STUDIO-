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
    net/Models.kt        <- tolerant wire models
    data/SecureStore.kt  <- Keystore AES-256-GCM token storage
    data/CacheStore.kt   <- offline cache + unsaved drafts
    data/DraftEditor.kt  <- applies phone edits to draft manifest
    ui/ConnectActivity.kt  pairing code / token sign-in
    ui/MainActivity.kt     Projects | Renders | Exports | More
    ui/ProjectActivity.kt  inspect, scenes/characters/assets/shots,
                           SAF import, render start, sync + conflict UI
    ui/PreviewActivity.kt  frame-sequence player (cached, scrub)
    ui/TimelineActivity.kt keyframe time/value edit (offline draft)
    ui/StoryboardActivity.kt shots + status edit (offline draft)
    ui/LimitsActivity.kt   heavy-limit disclosure
  app/src/main/res/      layouts, theme, menu, icon
  preview/               design previews (NOT device screenshots)
```

No networking/JSON library: platform `HttpURLConnection` + `org.json`
keep the client small and the API layer isolated behind `XsxApi`.

## Sync-server contract (client side)

Aligned 2027-01-01 to the real server
(`platform/sync/xsx_sync/server.py` + `tests/test_xsx_sync.py`);
this table is that contract, all endpoints under `/v1`. Base URL
is the workstation address the user pairs with, e.g.
`http://192.168.1.10:8765` (https preferred). Auth:
`Authorization: Bearer <token>` on **everything except
`POST /v1/pair`** — health included. Errors are `{error: "..."}`.
Timestamps (`updated_at`, `queued_at`, `expires_at`) are epoch
seconds. Renders and exports are **per-project** on the server;
the Renders/Exports tabs aggregate across projects client-side.

| Method & path | Body | Success | Notes |
|---|---|---|---|
| `POST /v1/pair` | `{code, client_id, device_name}` | `{token, client_id, expires_at}` | one-time code; `client_id` is the phone's stable id (SecureStore) |
| `GET /v1/health` | — | `{ok, service, version, mode, manifest_version, client_id, projects}` | authenticated |
| `POST /v1/auth/revoke` | `{}` | `{revoked}` | called on Disconnect (best-effort) |
| `GET /v1/projects` | — | `{projects:[{id,name,dimension,revision,vector,updated_at,content_hash,status}]}` | |
| `POST /v1/projects` | `{name, dimension?, fps?, duration?}` or `{id, manifest}` | `201 {id,revision,vector,updated_at,updated_by,manifest}` | client method exists; no create UI yet |
| `GET /v1/projects/{id}` | — | `{id,revision,vector,updated_at,updated_by,manifest}` | manifest = xsx-project `{format,version,content_hash,project:{…}}` |
| `GET /v1/projects/{id}/sync?since=N` | — | `{id,revision,vector,up_to_date:true}` or project payload + `up_to_date:false` | pull |
| `PUT /v1/projects/{id}/sync` | `{base_revision, manifest}` | project payload | manifest-only push (no draft edits) |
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
`keyframe.set {motion,channel,time,value,interp}`,
`keyframe.delete {motion,channel,time}` (moving a key =
set-new then delete-old), `status.set {status, shot_id?}` with
status ∈ draft/in_progress/review/approved/final/blocked/archived
(stored in `metadata.status` / `metadata.shot_status`). The
client model also carries `shot.update`, `timeline.set` and
`project.rename` for completeness; no UI emits them yet. There
is no note op on the server, so the old Add-note UI was removed;
pre-alignment drafts migrate (`shot.status` → `status.set`,
keyframe index dropped, `note.add` dropped as unsyncable).
Export frame preview = the PNG rows of that project's exports
list; project preview = `/preview/frames`.

Offline behaviour: last good JSON is cached (`files/cache`), edits
are drafts (`files/drafts`) written on every change and cleared
only after a successful push or an explicit conflict choice.
Preview frames cache under `cache/frames` and replay offline.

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

minSdk 26, target/compileSdk 34, applicationId
`com.xshanex.xsxstudio`, version 0.1.0. Release signing is not
configured (no store deploy from this repo state).

## Honest status

Source-complete companion. Build/emulator status is recorded in
`docs/XSX-ANDROID.md` — do not claim an APK exists unless that
file says one was produced and verified.

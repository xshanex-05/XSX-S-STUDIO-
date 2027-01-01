# XSX Studio Android companion

Native Kotlin Android app at `platform/android/` (single-module
Gradle project). It is a companion to the Windows workstation
studio — not a website, PWA, WebView wrapper, or squeezed desktop.
Touch UI: bottom navigation (Projects / Renders / Exports / More),
large tap targets, card lists, frame-sequence preview player.

## What it does

- **Connect**: pairing code (or pasted device token) + workstation
  address. Token encrypted with an Android Keystore AES-256-GCM
  key; only ciphertext in preferences; backup disabled.
- **Projects**: browse, open, inspect the xsx-project manifest;
  Scenes / Characters / Assets / Shots lists from the manifest.
- **Preview/play**: frame sequences from project preview frames
  (`GET /v1/projects/{id}/preview/frames`, PNGs under the
  project's `exports/` + `renders/`) or the PNG rows of a
  project's exports list; play/pause, frame step, scrub; frames
  cached for offline replay.
- **Lightweight edits**: keyframe time/value, shot status
  (server statuses only). Saved immediately as an on-phone draft
  (survives process death), pushed on Sync as server patch ops
  (`POST /v1/projects/{id}/patch {base_revision, ops}`) with
  base-revision checking. HTTP 409 opens a conflict screen: Keep
  mine / Take workstation / Decide later. Nothing is silently
  overwritten. (No notes: the server has no note op.)
- **Import**: phone images/audio via the system SAF picker,
  uploaded to `PUT /v1/projects/{id}/assets/assets/{sha8}-{name}
  ?asset_id=&kind=` with the required `X-Sha256` header;
  registered in the manifest (bumps revision).
- **Storyboard**: shot list with scene/camera/time and status
  edit (`status.set`, stored in `metadata.shot_status`).
- **Render**: start preview/final render on the workstation
  (`POST /v1/projects/{id}/renders {kind, frame_start,
  frame_end}`), monitor status by polling (the server reports
  status + frame range, no progress %), cancel. Renders/Exports
  tabs aggregate the per-project server lists across projects.
- **Exports**: per-project list aggregated, PNG preview, download
  via SAF.
- **Offline**: cached projects/renders/exports/manifest shown with
  an explicit offline label; drafts preserved.
- **Limits screen** in-app: heavy work (Blender editing, sculpt,
  rigging, simulation, final render) stays on the workstation.
- **Disconnect** revokes the token server-side
  (`POST /v1/auth/revoke`, best-effort) and forgets it locally.

Wire contract: `platform/android/README.md` — aligned
2027-01-01 to the real server (`platform/sync/xsx_sync/server.py`,
all endpoints `/v1/...`, auth on everything except
`POST /v1/pair`, health included). Client API layer is isolated
in `net/XsxApi.kt` + `net/HttpXsxApi.kt`; UI never builds URLs.

## Build

JDK 17 + Android SDK 34 required.

```sh
cd platform/android
gradle wrapper --gradle-version 8.7   # only if wrapper jar absent
echo "sdk.dir=$HOME/Android/Sdk" > local.properties
./gradlew :app:assembleDebug
```

### Manual build (no Gradle) — for the build VM

Gradle cannot run in the build VM (Java egress is blocked and RAM
is scarce; see status below), but curl can reach Google Maven and
Maven Central. `platform/android/scripts/build-apk-manual.py`
builds a debug APK without Gradle/AGP:

```sh
cd platform/android
python3 scripts/build-apk-manual.py            # -> ../../dist/XSX-Studio-0.1.0-android-debug.apk
python3 scripts/build-apk-manual.py --dry-run  # print plan + direct deps
python3 scripts/build-apk-manual.py --resolve-only  # fetch deps only
```

It resolves the dependency graph from `app/build.gradle.kts`
(POM + Gradle `.module` metadata via curl, highest-version
mediation, dependency constraints, KMP `available-at` redirects,
platform/BOM deps as constraints), downloads the AAR/JAR artifacts
into `platform/android/.manual-cache/` (gitignored), merges library
manifest entries, unions duplicate `<declare-styleable>` definitions
(SearchView in appcompat + material, as AGP's resource merger does),
links resources with aapt2, compiles R.java with javac and the
Kotlin sources with the Kotlin 2.0.20 embeddable compiler (fetched
via curl), dexes with d8 from R8 8.5.35 (the build-tools 34.0.0
d8 crashes on appcompat 1.7.0), zipaligns, signs with a generated
debug keystore, and verifies with apksigner + `aapt dump badging`.
Each JVM step runs sequentially with a small heap
(`XSX_MANUAL_JVM_XMX`, default 384m). SDK/JDK are found via
`ANDROID_SDK_ROOT`/`JAVA_HOME`, `local.properties`, or the VM
toolchain under `~/workspace/.tools/android-toolchain/`.
Debug signing only; the Gradle build remains the release path.

## Build / verification status (honest)

Attempted 2027-01-01 on branch `feature/xsx-studio-platform`
in the build VM. **No APK was produced; no emulator or device
run happened; nothing was committed, pushed or deployed.**

What succeeded: Temurin JDK 17.0.21, Android cmdline-tools,
platform android-34, build-tools 34.0.0, platform-tools and
Gradle 8.7 were installed under `~/workspace/.tools/android-toolchain/`
(SDK components fetched as official zips via curl and assembled
manually). The Gradle wrapper jar was extracted from the Gradle
8.7 distribution; `gradlew`/`gradlew.bat` are present. All XML
resources parse; Kotlin sources are complete.

Blockers, with evidence:
1. Memory: VM has 8 GB total and only ~250–530 MB available
   during the attempt (parallel builders). Every Gradle run —
   including `gradle wrapper` in an empty directory and
   `:app:assembleDebug --no-daemon` at `-Xmx320m`/`-Xmx640m` —
   died with "Could not receive a message from the daemon"
   (forked daemon killed under memory pressure).
2. Java-through-proxy: `sdkmanager` and the wrapper downloader
   fail with `NoSuchElementException` in
   `HttpURLConnection.doTunneling` against the VM egress proxy,
   while curl through the same proxy works. Hence manual SDK
   assembly; dependency resolution was never reached.
3. No `/dev/kvm`, so an emulator was not attempted.

Retry 2027-01-01 (contract-alignment pass), still **no APK**:
- `free -m` before the attempt: 212 MB available of 7997 MB
  (fluctuated 167–806 MB during the session; swap ~490 MB free).
- `:app:assembleDebug --no-daemon --max-workers=1` with
  `GRADLE_OPTS=-Xmx320m`, `-Dorg.gradle.jvmargs=-Xmx512m`,
  Kotlin in-process: same "Could not receive a message from the
  daemon" — `--no-daemon` still forks a single-use daemon to
  honour `org.gradle.jvmargs`, and the forked JVM is killed.
- Removing `org.gradle.jvmargs` temporarily (restored after)
  makes Gradle run in the client JVM: `gradle help` then
  executes (51 s) and reaches plugin resolution. That is the
  low-memory route if dependencies ever become available.
- Plugin resolution then fails: `com.android.application`
  8.5.2 not found in Google/MavenRepo/Plugin Portal, with
  proxy system properties set from the environment. Root cause
  pinned down with a minimal Java program: any Java TCP
  connection (even to a loopback CONNECT relay that curl and
  Python use successfully) is intercepted by the VM runtime,
  which returns a plain-text "Other TCP connections is turned
  off for this assistant…" message; the JDK tunneling parser
  dies on it with `NoSuchElementException` in `doTunneling`.
  So Java/Gradle cannot download dependencies in this VM at
  all; only curl (sanctioned egress) can. A curl-prefetch of
  the full AGP/Kotlin/AndroidX graph into a local Maven repo
  plus `--offline` remains theoretically possible but was not
  done: ~180 artifacts with Gradle module-metadata variants
  (incl. the `aapt2` linux classifier), against 167–806 MB
  available RAM for the AGP build itself.
- What was verified instead: the rewritten net layer
  (`Models.kt`, `XsxApi.kt`, `HttpXsxApi.kt`, `DraftEditor.kt`)
  compiles clean with the Kotlin 1.9.22 embeddable compiler
  against `android-34/android.jar`; UI sources were checked by
  grep for stale contract names (no unversioned paths remain)
  but not compiled (AndroidX AARs unavailable offline); the
  sync-server test suite passes (19 tests, incl. new preview
  frames); a raw-HTTP smoke with the exact Android request
  shapes (pair/health/patch/conflict/asset/render/cancel/
  preview/exports/revoke) passes against the real server.

To build on a normal machine: install JDK 17 + Android SDK 34,
then the commands above. `platform/android/preview/*.png` are
labelled design previews rendered from the layout design,
**not** device screenshots.

### Update 2027-01-01: debug APK built via the manual route

The manual script above produced a real, verified debug APK in
the build VM: `dist/XSX-Studio-0.1.0-android-debug.apk`
(5,936,838 bytes, SHA-256
`62f0cdbcbdcc43622f620173dbbddb61f420c97384ea372d8d2f994c97d02789`).
62 artifacts resolved/downloaded via curl; all 15 Kotlin sources
and 48 generated R.java files compiled; 6 dex files.
Verification: `apksigner verify` passes (v2+v3, debug cert
CN=Android Debug), `zipalign -c` passes, `aapt dump badging`
reports `com.xshanex.xsxstudio` versionCode 1 / versionName
0.1.0, minSdk 26, targetSdk 34, launchable
`.ui.ConnectActivity`; merged manifest contains the
androidx.startup InitializationProvider with EmojiCompat /
ProcessLifecycle / ProfileInstaller initializer meta-data and
the ProfileInstallReceiver. The build also caught and fixed a
real resource bug: `android:menu` on BottomNavigationView in
`activity_main.xml` is now `app:menu` (Gradle would have failed
the same way). Still **not** done: no emulator/device install or
run (no `/dev/kvm`), so on-device behaviour is unverified; the
Gradle/AGP build itself remains unrun in this VM for the reasons
above. Nothing was committed, pushed or deployed by this pass.

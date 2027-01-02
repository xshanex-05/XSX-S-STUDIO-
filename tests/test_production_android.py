"""Production Android companion static verification.

No device/emulator is assumed (no KVM in the build VM): these
tests pin the shipped Kotlin/XML contract statically — landscape
layout parity, >=48dp touch targets, connection diagnostics wired
to the real sync-server routes, streamed media import/download
verification, frame-sequence loop/speed, conflict summary,
offline-drafts browsing, render detail/cancel, and the secure
pairing invariants (HTTPS default, Keystore token, no token in
diagnostics). Endpoint paths asserted here are cross-checked
against platform/sync/xsx_sync/server.py routing.
"""

import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ANDROID = REPO / "platform" / "android"
JAVA = ANDROID / "app/src/main/java/com/xshanex/xsxstudio"
RES = ANDROID / "app/src/main/res"
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"


def kt(rel):
    return (JAVA / rel).read_text(encoding="utf-8")


def all_kt():
    return "\n".join(p.read_text(encoding="utf-8")
                     for p in sorted(JAVA.rglob("*.kt")))


def layout_ids(path):
    root = ET.parse(path).getroot()
    ids = set()
    for elem in root.iter():
        value = elem.get(f"{ANDROID_NS}id")
        if value:
            ids.add(value.replace("@+id/", "").replace("@id/", ""))
    return ids


def dp(value):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)dp", value or "")
    return float(match.group(1)) if match else None


class TestLandscapeLayouts(unittest.TestCase):
    SCREENS = ("activity_connect", "activity_main", "activity_project",
               "activity_list", "activity_preview", "activity_limits",
               "activity_diagnostics")

    def test_every_screen_has_landscape_variant_with_same_ids(self):
        for name in self.SCREENS:
            portrait = RES / "layout" / f"{name}.xml"
            landscape = RES / "layout-land" / f"{name}.xml"
            self.assertTrue(portrait.exists(), name)
            self.assertTrue(landscape.exists(),
                            f"missing layout-land/{name}.xml")
            self.assertEqual(layout_ids(portrait), layout_ids(landscape),
                             f"{name}: landscape IDs must match portrait "
                             "so the same Activity code drives both")

    def test_preview_landscape_is_side_by_side(self):
        text = (RES / "layout-land/activity_preview.xml").read_text(
            encoding="utf-8")
        self.assertIn('android:orientation="horizontal"', text)
        self.assertIn("frameImage", text)
        self.assertIn("280dp", text)  # control column, frame keeps rest


class TestTouchTargets(unittest.TestCase):
    def test_no_fixed_height_below_48dp_in_layouts(self):
        offenders = []
        for path in sorted(RES.glob("layout*/*.xml")):
            root = ET.parse(path).getroot()
            for elem in root.iter():
                tag = elem.tag.rsplit("}", 1)[-1]
                if tag in ("TextView", "View", "LinearLayout",
                           "ScrollView", "HorizontalScrollView",
                           "ImageView") or tag.endswith("RecyclerView"):
                    continue  # non-interactive containers/labels
                for attr in ("layout_height", "minHeight"):
                    size = dp(elem.get(f"{ANDROID_NS}{attr}"))
                    if size is not None and size < 48:
                        offenders.append(
                            f"{path.name}:{tag} {attr}={size}dp")
        self.assertEqual(offenders, [])

    def test_theme_and_code_created_controls_are_48dp(self):
        themes = (RES / "values/themes.xml").read_text(encoding="utf-8")
        self.assertIn("android:editTextStyle", themes)
        self.assertIn("android:buttonStyle", themes)
        self.assertGreaterEqual(themes.count('>48dp<'), 4)
        self.assertIn("listPreferredItemHeight", themes)
        ui = kt("ui/Ui.kt")
        self.assertIn("b.minHeight = (48 *", ui)
        self.assertIn("b.minWidth = (48 *", ui)
        row = (RES / "layout/item_row.xml").read_text(encoding="utf-8")
        self.assertIn('android:minHeight="72dp"', row)


class TestDiagnostics(unittest.TestCase):
    def test_diagnostics_activity_registered_and_reachable(self):
        manifest = (ANDROID / "app/src/main/AndroidManifest.xml"
                    ).read_text(encoding="utf-8")
        self.assertIn(".ui.DiagnosticsActivity", manifest)
        self.assertIn('android:exported="false"', manifest)
        main = kt("ui/MainActivity.kt")
        self.assertIn("DiagnosticsActivity::class.java", main)
        self.assertIn('"diagnostics"', main)

    def test_diagnostics_checks_network_transport_health(self):
        src = kt("ui/DiagnosticsActivity.kt")
        for needle in ("ConnectivityManager", "TRANSPORT_WIFI",
                       "TRANSPORT_CELLULAR", "api.health()",
                       "latencyMs", "err.status == 401",
                       "cleartext http on your LAN",
                       "HTTPS (default, encrypted)",
                       "never displayed", "draftProjectIds"):
            self.assertIn(needle, src)
        # Token value must never be rendered.
        self.assertNotIn("token()}\"", src)
        self.assertNotRegex(src, r"\$\{[^}]*\.token\(\)[^}]*\}")

    def test_health_route_exists_on_server_and_requires_auth(self):
        server = (REPO / "platform/sync/xsx_sync/server.py").read_text(
            encoding="utf-8")
        self.assertIn('parts == ["v1", "health"]', server)
        self.assertIn('"/v1/health"', kt("net/HttpXsxApi.kt"))


class TestStreamingMedia(unittest.TestCase):
    def test_import_streams_and_accepts_video(self):
        project = kt("ui/ProjectActivity.kt")
        self.assertIn('"video/*"', project)
        self.assertIn("uploadAssetFile", project)
        self.assertIn("MessageDigest", project)
        # Whole-file readBytes must not come back on import/download.
        self.assertNotIn("readBytes()", all_kt())

    def test_upload_stream_contract_matches_server(self):
        api = kt("net/HttpXsxApi.kt")
        self.assertIn("setFixedLengthStreamingMode(file.length())", api)
        self.assertIn('"X-Sha256", sha256', api)
        self.assertIn("fun sha256Hex(file: File)", api)
        server = (REPO / "platform/sync/xsx_sync/server.py").read_text(
            encoding="utf-8")
        self.assertIn('self.headers.get("X-Sha256")', server)
        self.assertIn('rest[0] == "assets" and method == "PUT"', server)


class TestPlaybackConflictDraftsRenders(unittest.TestCase):
    def test_frame_sequence_loop_and_speed(self):
        src = kt("ui/PreviewActivity.kt")
        for needle in ("loopButton", "speedButton", "Loop off",
                       "0.5× speed", "2× speed", "!loop",
                       "sanitizedFps(fps) * speed"):
            self.assertIn(needle, src)
        for folder in ("layout", "layout-land"):
            text = (RES / folder / "activity_preview.xml").read_text(
                encoding="utf-8")
            self.assertIn("loopButton", text)
            self.assertIn("speedButton", text)

    def test_conflict_shows_side_by_side_summary(self):
        src = kt("ui/ProjectActivity.kt")
        for needle in ("conflictSummary", "Workstation:",
                       "This phone:", "Your edits:",
                       "groupingBy { it.op }",
                       "Keep mine", "Take workstation", "Decide later"):
            self.assertIn(needle, src)

    def test_offline_drafts_browser(self):
        main = kt("ui/MainActivity.kt")
        for needle in ("showDrafts", "Offline drafts",
                       "draftProjectIds", "DraftEditor.editsOf",
                       "base rev"):
            self.assertIn(needle, main)

    def test_render_detail_refresh_and_cancel(self):
        main = kt("ui/MainActivity.kt")
        for needle in ("showRenderDetail", "api.render(job.projectId, job.id)",
                       "Cancel render", "schedulePoll",
                       "api.cancelRender(job.projectId, job.id)"):
            self.assertIn(needle, main)
        server = (REPO / "platform/sync/xsx_sync/server.py").read_text(
            encoding="utf-8")
        self.assertIn('rest[2] == "cancel"', server)


class TestSecurePairingPreserved(unittest.TestCase):
    def test_https_default_and_keystore_token(self):
        server_url = kt("net/ServerUrl.kt")
        self.assertIn('"https" -> null', server_url)
        secure = kt("data/SecureStore.kt")
        self.assertIn("AndroidKeyStore", secure)
        self.assertIn("AES/GCM/NoPadding", secure)
        manifest = (ANDROID / "app/src/main/AndroidManifest.xml"
                    ).read_text(encoding="utf-8")
        self.assertIn('android:allowBackup="false"', manifest)
        # No broad storage permission: SAF only.
        self.assertNotIn("READ_EXTERNAL_STORAGE", manifest)
        self.assertNotIn("WRITE_EXTERNAL_STORAGE", manifest)

    def test_limits_text_is_explicit(self):
        limits = kt("ui/LimitsActivity.kt")
        for needle in ("ON THE WORKSTATION ONLY", "OFFLINE LIMITS",
                       "not video playback", "connection diagnostics",
                       "landscape", "streamed, sha256-verified"):
            self.assertIn(needle, limits)


if __name__ == "__main__":
    unittest.main()

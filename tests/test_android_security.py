"""Android companion transport/token security contract.

Static checks over platform/android sources: HTTPS by default,
cleartext only as an explicit per-origin LAN opt-in, the bearer
token never sent insecure / cross-origin / across redirects,
Keystore storage with expiry + revocation wipe, backup disabled.
The Kotlin compile itself is covered by the manual APK build
(scripts/build-apk-manual.py); these tests pin the policy so a
refactor cannot silently weaken it.
"""

import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ANDROID = REPO / "platform" / "android"
JAVA = ANDROID / "app/src/main/java/com/xshanex/xsxstudio"
NS = "{http://schemas.android.com/apk/res/android}"


def read(rel):
    return (ANDROID / rel).read_text(encoding="utf-8")


def kt(rel):
    return (JAVA / rel).read_text(encoding="utf-8")


class TestHttpsDefaultCleartextOptIn(unittest.TestCase):
    def test_no_scheme_means_https(self):
        src = kt("net/ServerUrl.kt")
        self.assertIn('if (!url.contains("://")) url = "https://$url"', src)
        self.assertNotIn('"http://$url"', src)

    def test_connect_ui_uses_gate_and_warning_dialog(self):
        src = kt("ui/ConnectActivity.kt")
        self.assertIn("ServerUrl.normalize", src)
        self.assertIn("Cleartext connection warning", src)
        self.assertIn("I understand — use http on my LAN", src)
        self.assertIn("isCleartextOptedIn", src)
        # Both pairing and pasted-token flows go through consent.
        self.assertEqual(src.count("withTransportConsent(url, status)"), 2)

    def test_public_cleartext_refused_even_with_optin(self):
        src = kt("net/ServerUrl.kt")
        self.assertIn("!isPrivateHost(uri.host)", src)
        self.assertIn("Refusing cleartext http:// to a public host", src)
        # Private ranges: loopback, RFC1918, link-local, .local, ULA.
        for needle in ("a == 127", "a == 10", "172 && b in 16..31",
                       "192 && b == 168", "169 && b == 254",
                       'endsWith(".local")', '"::1"'):
            self.assertIn(needle, src)

    def test_embedded_credentials_rejected(self):
        self.assertIn("uri.userInfo != null", kt("net/ServerUrl.kt"))

    def test_hints_show_https(self):
        self.assertIn("https://192.168.1.10:8765",
                      read("app/src/main/res/values/strings.xml"))
        self.assertNotIn("e.g. http://",
                         read("app/src/main/res/values/strings.xml"))


class TestTokenNeverSentInsecure(unittest.TestCase):
    def test_api_construction_refuses_insecure_base(self):
        src = kt("net/HttpXsxApi.kt")
        self.assertIn("ServerUrl.refusal(baseUrl, allowCleartext)", src)
        self.assertIn("allowCleartext: Boolean = false", src)

    def test_authorization_gated_on_secure_transport(self):
        src = kt("net/HttpXsxApi.kt")
        self.assertIn("Refusing to send the pairing token over an", src)
        gate = src.index("val secure =")
        header = src.index('setRequestProperty("Authorization"')
        self.assertLess(gate, header)

    def test_cross_origin_and_protocol_relative_refused(self):
        src = kt("net/HttpXsxApi.kt")
        self.assertIn("different origin than the", src)
        self.assertIn('path.startsWith("//")', src)
        self.assertNotIn('if (path.startsWith("http")) path', src)

    def test_redirects_not_followed(self):
        src = kt("net/HttpXsxApi.kt")
        self.assertIn("instanceFollowRedirects = false", src)
        self.assertIn("redirects are not", src)

    def test_pairing_code_also_gated(self):
        # pair() goes through conn(), which re-runs the gate.
        src = kt("net/HttpXsxApi.kt")
        self.assertIn("ServerUrl.refusal(url, allowCleartext)", src)

    def test_no_webview_anywhere(self):
        for path in JAVA.rglob("*.kt"):
            self.assertNotIn("WebView", path.read_text(encoding="utf-8"),
                             str(path))


class TestKeystoreExpiryRevocationBackup(unittest.TestCase):
    def test_keystore_aes_gcm_256(self):
        src = kt("data/SecureStore.kt")
        for needle in ("AndroidKeyStore", "AES/GCM/NoPadding",
                       "setKeySize(256)",
                       "setRandomizedEncryptionRequired(true)"):
            self.assertIn(needle, src)

    def test_expiry_stored_and_enforced(self):
        src = kt("data/SecureStore.kt")
        self.assertIn("expiresAtSeconds", src)
        self.assertIn("fun isExpired", src)
        self.assertIn("wipeTokenMaterial()", src)
        connect = kt("ui/ConnectActivity.kt")
        self.assertIn('result.optDouble("expires_at"', connect)

    def test_clear_deletes_keystore_key_and_optin(self):
        src = kt("data/SecureStore.kt")
        self.assertIn("deleteEntry(ALIAS)", src)
        self.assertIn("KEY_CLEARTEXT_ORIGIN", src)
        # clear() wipes material before clearing prefs.
        clear = src[src.index("fun clear()"):]
        self.assertLess(clear.index("wipeTokenMaterial()"),
                        clear.index("prefs.edit().clear()"))

    def test_disconnect_revokes_before_clear_and_reports_failure(self):
        src = kt("ui/MainActivity.kt")
        self.assertIn("api.revoke()", src)
        self.assertIn("revocation", src)
        self.assertIn("not confirmed", src)
        self.assertLess(src.index("api.revoke()"),
                        src.index("app.secure.clear()"))

    def test_backup_disabled_everywhere(self):
        manifest = ET.parse(ANDROID / "app/src/main/AndroidManifest.xml")
        app = manifest.getroot().find("application")
        self.assertEqual(app.get(NS + "allowBackup"), "false")
        self.assertEqual(app.get(NS + "dataExtractionRules"),
                         "@xml/data_extraction_rules")
        self.assertEqual(app.get(NS + "fullBackupContent"),
                         "@xml/backup_rules")
        for name in ("backup_rules.xml", "data_extraction_rules.xml"):
            text = read(f"app/src/main/res/xml/{name}")
            self.assertIn('domain="sharedpref"', text)
            self.assertIn('domain="file"', text)
        extraction = read("app/src/main/res/xml/data_extraction_rules.xml")
        self.assertIn("<cloud-backup>", extraction)
        self.assertIn("<device-transfer>", extraction)

    def test_nsc_system_trust_only_and_documented_gate(self):
        nsc = read("app/src/main/res/xml/network_security_config.xml")
        self.assertIn('certificates src="system"', nsc)
        self.assertNotIn('src="user"', nsc)
        self.assertIn("explicit", nsc)
        self.assertIn("public host -> refused", nsc)

    def test_token_field_not_autofilled_and_cleared(self):
        layout = read("app/src/main/res/layout/activity_connect.xml")
        self.assertIn('android:importantForAutofill="no"', layout)
        self.assertIn('token.setText("")', kt("ui/ConnectActivity.kt"))


class TestDownloadIntegrity(unittest.TestCase):
    def test_download_verifies_sha_and_discards(self):
        src = kt("net/HttpXsxApi.kt")
        self.assertIn("expectedSha256", src)
        self.assertIn("Download failed sha256 check; file discarded", src)
        self.assertIn("dest.delete()", src)

    def test_callers_pass_expected_sha(self):
        self.assertIn("api.download(item.downloadPath, tmp, item.sha256)",
                      kt("ui/MainActivity.kt"))
        self.assertIn("api.download(ref.path, dest, ref.sha256)",
                      kt("ui/PreviewActivity.kt"))


if __name__ == "__main__":
    unittest.main()

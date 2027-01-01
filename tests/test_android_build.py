"""Android build contract: Gradle project + manual APK script.

The manual script is the no-Gradle path used where JDK networking
or RAM blocks Gradle; it must compile the real sources, sign, and
verify the APK signature (apksigner verify) and badging. These
tests run its --dry-run (no network, no SDK) and pin the verify
steps so they cannot be dropped silently.
"""

import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
ANDROID = REPO / "platform" / "android"
SCRIPT = ANDROID / "scripts" / "build-apk-manual.py"
NS = "{http://schemas.android.com/apk/res/android}"


class TestManualBuildScript(unittest.TestCase):
    def test_dry_run(self):
        proc = subprocess.run(
            [sys.executable, str(SCRIPT), "--dry-run"],
            cwd=str(REPO), capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("dry run", proc.stdout)
        self.assertIn("apksigner (debug) -> verify", proc.stdout)

    def test_script_signs_and_verifies(self):
        src = SCRIPT.read_text(encoding="utf-8")
        for needle in ("zipalign", "apksigner.jar", '"sign"',
                       '"verify"', "--print-certs",
                       "dump\", \"badging\"", "K2JVMCompiler",
                       "com.android.tools.r8.D8", "aapt2"):
            self.assertIn(needle, src)

    def test_script_compiles_all_kotlin_sources(self):
        src = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('rglob("*.kt")', src)


class TestGradleProject(unittest.TestCase):
    def test_app_gradle_identity_and_sdk(self):
        gradle = (ANDROID / "app/build.gradle.kts").read_text(
            encoding="utf-8")
        self.assertIn('applicationId = "com.xshanex.xsxstudio"', gradle)
        self.assertIn("minSdk = 26", gradle)
        self.assertIn("targetSdk = 34", gradle)
        self.assertIn("compileSdk = 34", gradle)

    def test_manifest_activities_exist_as_sources(self):
        manifest = ET.parse(ANDROID / "app/src/main/AndroidManifest.xml")
        java = ANDROID / "app/src/main/java/com/xshanex/xsxstudio"
        activities = manifest.getroot().find("application").findall(
            "activity")
        self.assertGreaterEqual(len(activities), 7)
        for activity in activities:
            name = activity.get(NS + "name")
            self.assertTrue(name.startswith(".ui."), name)
            source = java / "ui" / (name.rsplit(".", 1)[-1] + ".kt")
            self.assertTrue(source.exists(), str(source))
            if name != ".ui.ConnectActivity":
                self.assertEqual(activity.get(NS + "exported"), "false",
                                 name)

    def test_only_internet_permissions(self):
        manifest = ET.parse(ANDROID / "app/src/main/AndroidManifest.xml")
        perms = {p.get(NS + "name") for p in
                 manifest.getroot().findall("uses-permission")}
        self.assertEqual(perms, {
            "android.permission.INTERNET",
            "android.permission.ACCESS_NETWORK_STATE",
        })

    def test_layout_ids_referenced_exist(self):
        # Every R.id / R.layout the Kotlin references must exist in
        # res, or aapt2 link / kotlinc would fail the build.
        import re
        res = ANDROID / "app/src/main/res"
        ids = set()
        for xml in res.rglob("*.xml"):
            ids.update(re.findall(r"@\+id/(\w+)",
                                  xml.read_text(encoding="utf-8")))
        layouts = {p.stem for p in (res / "layout").glob("*.xml")}
        java = ANDROID / "app/src/main/java/com/xshanex/xsxstudio"
        for kt in java.rglob("*.kt"):
            text = kt.read_text(encoding="utf-8")
            for ref in re.findall(r"R\.id\.(\w+)", text):
                self.assertIn(ref, ids, f"{kt.name}: R.id.{ref}")
            for ref in re.findall(r"R\.layout\.(\w+)", text):
                self.assertIn(ref, layouts, f"{kt.name}: R.layout.{ref}")


if __name__ == "__main__":
    unittest.main()

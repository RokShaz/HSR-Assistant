"""離線核對手機正式版與測試版的識別設定。打包後另核對 APK 合併出的 Manifest。"""
from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as XML

APP = Path(__file__).resolve().parents[1] / "android/app"
MAIN = APP / "src/main"
ANDROID = "{http://schemas.android.com/apk/res/android}"


class AndroidVariantTests(unittest.TestCase):
    def test_only_debug_uses_a_distinct_package(self):
        gradle = (APP / "build.gradle.kts").read_text(encoding="utf-8")
        self.assertRegex(gradle, r'\bapplicationId\s*=\s*"tw\.hsr\.dispatch"')
        debug = re.search(r'getByName\("debug"\)\s*\{([^{}]*)\}', gradle)
        self.assertIsNotNone(debug)
        self.assertRegex(debug[1], r'applicationIdSuffix\s*=\s*"\.debug"')
        self.assertEqual(gradle.count("applicationIdSuffix"), 1)

    def test_launcher_and_accessibility_labels_distinguish_the_apps(self):
        def label(variant):
            path = APP / "src" / variant / "res/values/strings.xml"
            self.assertTrue(path.is_file())
            return XML.parse(path).findtext("string[@name='app_name']")
        self.assertEqual(label("main"), "星鐵調度台")
        self.assertIn("測試", label("debug"))
        app = XML.parse(MAIN / "AndroidManifest.xml").find("application")
        for node in (app, app.find("service")):
            self.assertEqual(node.get(ANDROID + "label"), "@string/app_name")

    def test_share_uses_the_installed_package_and_read_only_grant(self):
        providers = {p.get(ANDROID + "name"): p for p in
                     XML.parse(MAIN / "AndroidManifest.xml").findall("application/provider")}
        shizuku = providers["rikka.shizuku.ShizukuProvider"]
        self.assertEqual(shizuku.get(ANDROID + "permission"), "android.permission.INTERACT_ACROSS_USERS_FULL")
        self.assertEqual(shizuku.get(ANDROID + "authorities"), "${applicationId}.shizuku")
        provider = providers[".ReportProvider"]
        self.assertEqual(provider.get(ANDROID + "authorities"), "${applicationId}.report")
        self.assertEqual(provider.get(ANDROID + "exported"), "false")
        bridge = (MAIN / "java/tw/hsr/dispatch/Bridge.kt").read_text(encoding="utf-8")
        self.assertIn('${context.packageName}.report', bridge)
        self.assertNotIn("tw.hsr.dispatch.report", bridge)
        self.assertIn("FLAG_GRANT_READ_URI_PERMISSION", bridge)
        self.assertNotIn("FLAG_GRANT_WRITE_URI_PERMISSION", bridge)

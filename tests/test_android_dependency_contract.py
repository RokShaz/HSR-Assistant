"""Android 手機入口、Gradle 依賴和 APK 內容的同步檢查。"""
import tempfile
import unittest
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from android.check_phone_package import (
    ContractError,
    SOURCE_MODULES,
    check_apk,
    check_sources,
    source_modules,
)

ROOT = Path(__file__).resolve().parents[1]


class AndroidDependencyContractTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "android/app").mkdir(parents=True)
        (self.root / "android/python").mkdir()
        (self.root / "app/bot").mkdir(parents=True)
        (self.root / "android/python/phone.py").write_text(
            "import core\nimport debugtools\n", encoding="utf-8")
        for name in SOURCE_MODULES:
            (self.root / "app" / f"{name}.py").write_text("", encoding="utf-8")
        (self.root / "app/bot/__init__.py").write_text("", encoding="utf-8")
        (self.root / "app/bot/view.py").write_text(
            "import numpy\nimport onnxruntime as ort\n", encoding="utf-8")
        self.gradle("numpy==2.5.4", "onnxruntime==1.32.0")

    def gradle(self, *packages):
        installs = "\n".join(f'            install("{package}")' for package in packages)
        (self.root / "android/app/build.gradle.kts").write_text(
            f"pip {{\n{installs}\n}}\n", encoding="utf-8")

    def apk(self, missing_module=None, versions=None):
        versions = versions or {"numpy": "2.5.4", "onnxruntime": "1.32.0"}
        app_files = {"phone.pyc", *(f"{name}.pyc" for name in SOURCE_MODULES),
                     "bot/__init__.pyc", "bot/view.pyc"}
        app_files.discard(missing_module)
        path = self.root / "app.apk"
        app_zip = self.root / "app.imy"
        requirements_zip = self.root / "requirements.imy"
        with ZipFile(app_zip, "w", ZIP_DEFLATED) as archive:
            for name in app_files:
                archive.writestr(name, b"bytecode")
        with ZipFile(requirements_zip, "w", ZIP_DEFLATED) as archive:
            for name, version in versions.items():
                archive.writestr(f"{name}/__init__.pyc", b"bytecode")
                archive.writestr(f"{name}-{version}.dist-info/METADATA", b"")
        with ZipFile(path, "w", ZIP_DEFLATED) as archive:
            archive.write(app_zip, "assets/chaquopy/app.imy")
            archive.write(requirements_zip, "assets/chaquopy/requirements-common.imy")
        return path

    def test_source_imports_match_gradle_requirements(self):
        self.assertEqual(
            check_sources(self.root),
            {"numpy": "2.5.4", "onnxruntime": "1.32.0"},
        )

    def test_reads_the_module_list_used_by_the_staging_script(self):
        path = self.root / "android/prepare_sources.py"
        path.write_text('MODULES = ("core", "web")\n', encoding="utf-8")
        self.assertEqual(source_modules(self.root), ("core", "web"))

    def test_missing_and_unused_gradle_packages_are_named(self):
        self.gradle("numpy==2.5.4", "unused==1.0")
        with self.assertRaises(ContractError) as caught:
            check_sources(self.root)
        self.assertIn("Gradle 未宣告手機程式使用的套件：onnxruntime", str(caught.exception))
        self.assertIn("Gradle 宣告但手機程式未匯入的套件：unused", str(caught.exception))

    def test_apk_matches_sources_and_declared_versions(self):
        declared = check_sources(self.root)
        check_apk(self.root, self.apk(), declared)

    def test_apk_reports_missing_source_and_wrong_package_version(self):
        declared = check_sources(self.root)
        with self.assertRaises(ContractError) as caught:
            check_apk(
                self.root,
                self.apk("bot/view.pyc", {"numpy": "2.5.3", "onnxruntime": "1.32.0"}),
                declared,
            )
        self.assertIn("APK 缺少手機原始碼：bot/view.pyc", str(caught.exception))
        self.assertIn("APK 套件版本不符：numpy==2.5.4", str(caught.exception))

    def test_current_repository_contract(self):
        if not (ROOT / "app/core.py").is_file():
            self.skipTest("目前工作區只有本輪需要的局部來源")
        check_sources(ROOT)


if __name__ == "__main__":
    unittest.main()

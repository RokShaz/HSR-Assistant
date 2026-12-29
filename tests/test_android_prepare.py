"""不需 SDK 或真實 wheel 的離線建置準備測試。"""
import tempfile
import unittest
from pathlib import Path

from android.prepare_sources import MODULES, stage


class PrepareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.app = self.root / "app"
        self.target = self.root / "android/python"
        self.target.mkdir(parents=True)
        (self.target / "phone.py").write_text("# entry")
        (self.app / "bot").mkdir(parents=True)
        (self.app / "bot/__init__.py").write_text("")
        (self.app / "bot/ocr.py").write_text("# OCR")
        for module in MODULES:
            (self.app / (module + ".py")).write_text(module)

    def test_stage_clean_checkout_and_same_content_rerun(self):
        self.assertEqual(stage(self.root), len(MODULES) + 2)
        self.assertEqual(stage(self.root), len(MODULES) + 2)
        self.assertEqual((self.target / "bot/ocr.py").read_text(), "# OCR")
        self.assertEqual((self.target / "phone.py").read_text(), "# entry")

    def test_stage_conflict_does_not_overwrite_or_copy_other_files(self):
        (self.target / "web.py").write_text("modified")
        with self.assertRaises(ValueError):
            stage(self.root)
        self.assertFalse((self.target / "core.py").exists())
        self.assertEqual((self.target / "web.py").read_text(), "modified")

    def test_stage_rejects_stale_module(self):
        (self.target / "stale.py").write_text("stale")
        with self.assertRaises(ValueError):
            stage(self.root)
        self.assertFalse((self.target / "core.py").exists())

    def test_stage_missing_source_does_not_partially_copy(self):
        (self.app / "web.py").unlink()
        with self.assertRaises(ValueError):
            stage(self.root)
        self.assertFalse((self.target / "core.py").exists())

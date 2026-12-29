"""只在臨時目錄驗證設定儲存。磁碟故障、桌面安裝與重新規劃均由替身模擬。"""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import core
import views


class SettingsSaveTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.user = self.root / "userdata"
        self.user.mkdir()
        guide = {"characters": {"1": {}}, "built_at": "", "game_version": ""}
        (self.user / "guide.json").write_text(json.dumps(guide), encoding="utf-8")
        self.app = core.Base(self.root)
        self.app.save_settings()
        self.path = self.user / "settings.json"
        self.before = self.path.read_bytes()

    def check_unchanged(self):
        self.assertEqual(self.path.read_bytes(), self.before)
        self.assertEqual(self.app.settings, core.DEFAULTS)
        self.assertFalse(self.app._wake.is_set())
        self.assertFalse(list(self.user.glob("*.tmp")))

    def test_no_uncommitted_settings_visible_to_the_control_page(self):
        observed = []

        def fail(*args):
            settings = views.snapshot(self.app, False, None)["settings"]
            observed.append((settings["ai"]["on"], settings["farm"]))
            raise OSError("模擬磁碟寫入失敗")

        with patch("core.os.replace", side_effect=fail):
            with self.assertRaises(core.Problem) as error:
                self.app.update({"ai": {"on": True}, "farm": "target"})
        self.assertNotIn("模擬", str(error.exception))
        self.assertEqual(observed, [(False, "auto")])
        self.check_unchanged()

    def test_failure_before_writing_does_not_apply_or_replan(self):
        self.app.has_roster = Mock(return_value=True)
        self.app.replan = Mock()
        with patch("core.save_json", side_effect=OSError("磁碟已滿")):
            with self.assertRaises(core.Problem):
                self.app.update({"pinned": ["1"]})
        self.app.replan.assert_not_called()
        self.check_unchanged()

    def test_json_encoder_failure_cleans_partial_file(self):
        with self.assertRaises(TypeError):
            core.save_json(self.path, {"partial": "尚未寫完", "invalid": object()})
        self.check_unchanged()

    def test_exhausted_permission_retries_leave_previous_file(self):
        with patch("core.os.replace", side_effect=PermissionError) as replace, patch("core.time.sleep") as wait:
            with self.assertRaises(core.Problem):
                self.app.update({"farm": "target"})
        self.assertEqual(replace.call_count, 6)
        self.assertEqual(wait.call_count, 5)
        self.check_unchanged()

    def test_retry_succeeds_only_then_publish_and_replan(self):
        replace = os.replace
        attempts = []

        def locked_once(source, dest):
            attempts.append(self.app.settings["pinned"][:])
            if len(attempts) == 1:
                raise PermissionError
            return replace(source, dest)

        self.app.has_roster = Mock(return_value=True)
        self.app.replan = Mock()
        with patch("core.os.replace", side_effect=locked_once), patch("core.time.sleep"):
            self.app.update({"pinned": ["1", "unknown"], "read": {"quick": False}})
        self.assertEqual(attempts, [[], []])
        self.app.replan.assert_called_once_with()
        self.assertEqual(self.app.settings["pinned"], ["1"])
        self.assertFalse(self.app.settings["read"]["quick"])
        self.assertTrue(self.app._wake.is_set())
        self.assertEqual(self.app.settings, core.Base(self.root).settings)
        self.assertFalse(list(self.user.glob("*.tmp")))

    def test_desktop_install_keeps_previous_path_on_write_failure(self):
        installer = Mock()
        installer.install.return_value = self.root / "test-install"
        # 不載入桌面版的外部工具、不下載也不安裝任何東西。
        with patch.dict(sys.modules, {"m7a": installer}), patch.object(sys, "path", sys.path.copy()):
            import engine
            with patch.object(engine, "m7a", installer), patch("core.os.replace", side_effect=OSError):
                with self.assertRaises(core.Problem):
                    engine.Engine._do_install(self.app, Mock())
        self.check_unchanged()

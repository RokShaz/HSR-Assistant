"""啟動復原只操作臨時檔，不接觸玩家資料或真實遊戲。"""
import json
import os
from datetime import datetime
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import core
from phone_engine import PhoneEngine


class StartupRecoveryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.user = self.root / "userdata"
        self.user.mkdir()
        self.settings = self.user / "settings.json"
        self.state = self.user / "state.json"
        self.backup = self.user / "backup"
        (self.user / "guide.json").write_bytes(b'{"characters": {"1": {}}}')

    def backups(self, path):
        return sorted(self.backup.glob(path.name + ".*.bak"))

    def test_array_settings_keep_state_and_restore_defaults_once(self):
        self.settings.write_bytes(b"[1]\r\n")
        self.state.write_bytes(b'{"token":"unchanged", "farmed":{"1":{}}}')
        old = self.state.read_bytes()
        app = core.Base(self.root)
        self.assertEqual(app.settings, core.DEFAULTS)
        self.assertEqual(json.loads(self.settings.read_bytes()), core.DEFAULTS)
        self.assertFalse(app.settings["ai"]["on"])
        self.assertFalse(app.settings["phone"])
        self.assertEqual(self.state.read_bytes(), old)
        self.assertIn("設定", "".join(app.log))
        app.settings["modes"]["daily"] = False
        self.assertTrue(core.DEFAULTS["modes"]["daily"])
        again = core.Base(self.root)
        self.assertEqual(again.settings, core.DEFAULTS)
        self.assertFalse(again.log)
        saved, = self.backups(self.settings)
        self.assertEqual(saved.read_bytes(), b"[1]\r\n")
        if os.name == "posix":
            self.assertEqual(saved.stat().st_mode & 0o077, 0)

    def test_array_state_preserves_legacy_settings_and_new_token(self):
        self.state.write_bytes(b"[1]")
        self.settings.write_bytes(b'{"read":{"quick":false},"skins":{"1":"alt"},"old":23}')
        old = self.settings.read_bytes()
        app = core.Base(self.root)
        self.assertTrue(app.state["token"])
        self.assertEqual(app.state, json.loads(self.state.read_bytes()))
        self.assertEqual(app.settings["read"], {"quick": False, "relics": True})
        self.assertEqual(app.settings["skins"], {"1": "alt"})
        self.assertEqual(core.Base(self.root).state, app.state)
        self.assertEqual(self.settings.read_bytes(), old)
        saved, = self.backups(self.state)
        self.assertEqual(saved.read_bytes(), b"[1]")

    def test_invalid_bytes_and_scalar_values_never_replace_an_older_backup(self):
        bad = [b"", b"null", b"false", b"true", b"42", b'"sample"', b"[]",
               b'{"incomplete":', b"\xff", b"[" * 1500 + b"]" * 1500]
        for raw in bad:
            with self.subTest(raw=raw[:16]):
                self.state.write_bytes(raw)
                self.assertTrue(core.Base(self.root).state["token"])
        self.assertCountEqual([p.read_bytes() for p in self.backups(self.state)], bad)

    def test_missing_files_and_normal_objects_need_no_backup(self):
        app = core.Base(self.root)
        self.assertFalse(self.settings.exists())
        self.assertFalse(self.backup.exists())
        self.assertEqual(app.settings, core.DEFAULTS)
        self.assertEqual(core.Base(self.root).state, app.state)
        self.assertFalse(self.backup.exists())
        self.assertEqual(core.load_json(self.user / "missing.json", []), [])

    def test_utf8_bom_is_accepted_without_rewriting_old_files(self):
        raw = b'\xef\xbb\xbf{"read":{"quick":false}}'
        self.settings.write_bytes(raw)
        self.assertFalse(core.Base(self.root).settings["read"]["quick"])
        self.assertEqual(self.settings.read_bytes(), raw)
        self.assertFalse(self.backup.exists())

    def test_unreadable_file_is_not_treated_as_missing(self):
        self.settings.write_bytes(b'{"read":{"quick":false}}')
        self.state.mkdir()
        with self.assertRaises(core.Problem):
            core.Base(self.root)
        self.assertTrue(self.state.is_dir())
        self.assertFalse(self.backup.exists())

    def test_backup_unavailable_leaves_original_untouched(self):
        self.backup.write_bytes(b"occupied")
        self.state.write_bytes(b'["private-marker"]')
        with self.assertRaises(core.Problem) as caught:
            core.Base(self.root)
        self.assertNotIn("private-marker", str(caught.exception))
        self.assertEqual(self.state.read_bytes(), b'["private-marker"]')
        self.assertEqual(self.backup.read_bytes(), b"occupied")

    def test_write_failure_after_backup_keeps_original_and_allows_retry(self):
        self.state.write_bytes(b"[1]")
        with patch("core.save_json", side_effect=OSError("private-marker")):
            with self.assertRaises(core.Problem) as caught:
                core.Base(self.root)
        self.assertNotIn("private-marker", str(caught.exception))
        self.assertEqual(self.state.read_bytes(), b"[1]")
        self.assertTrue(core.Base(self.root).state["token"])
        self.assertTrue(any(p.read_bytes() == b"[1]" for p in self.backups(self.state)))

    def test_failure_flushing_backup_stops_before_any_replacement(self):
        self.settings.write_bytes(b"[1]")
        self.state.write_bytes(b"[2]")
        with patch("core.os.fsync", side_effect=OSError), patch("core.save_json") as write:
            with self.assertRaises(core.Problem):
                core.Base(self.root)
        write.assert_not_called()
        self.assertEqual(self.settings.read_bytes(), b"[1]")
        self.assertEqual(self.state.read_bytes(), b"[2]")
        self.assertFalse(list(self.backup.iterdir()))

    def phone_with_interrupted_job(self, restart=False):
        going = {"task": "plan", "title": "重新規劃", "steps": [{"name": "規劃隊伍與體力", "state": "waiting"}],
                 "beat": time.time(), "tries": 0}
        core.save_json(self.user / "going.json", going)
        bridge = Mock()
        bridge.exits.return_value = "[]"
        bridge.device.return_value = "test"
        with patch("phone_engine.threading.Thread"):
            engine = PhoneEngine(self.root, bridge)
            if restart:  # 剛寫好預設值就被關掉，還沒檢查中斷工作。
                engine = PhoneEngine(self.root, bridge)
        with patch("phone_engine.threading.Thread") as worker:
            engine.recover()
        return engine, worker

    def test_recovery_needs_manual_resume_and_does_not_share_backups(self):
        self.settings.write_bytes(b'["private-marker"]')
        self.state.write_bytes(b'{"private-marker":')
        engine, worker = self.phone_with_interrupted_job()
        worker.assert_not_called()
        self.assertEqual(engine.going["task"], "plan")
        self.assertFalse(engine.fell["auto"])
        self.assertIn("設定", engine.fell["why"])
        self.assertNotIn("private-marker", "".join(engine.log))
        for path in (self.state, self.settings):
            self.assertEqual(len(self.backups(path)), 1)
        with ZipFile(self.root / "reports" / engine.fell["report"]) as report:
            for name in report.namelist():
                self.assertNotIn(b"private-marker", report.read(name))
        with patch.object(engine, "start") as start:
            engine.go_on()
            start.assert_called_once()

    def test_normal_startup_keeps_existing_resume_behavior(self):
        engine, worker = self.phone_with_interrupted_job()
        worker.assert_called_once_with(target=engine._wait_and_go_on, daemon=True)
        worker.return_value.start.assert_called_once()

    def test_restart_before_recover_does_not_resume_with_default_settings(self):
        self.settings.write_bytes(b"[1]")
        engine, worker = self.phone_with_interrupted_job(restart=True)
        worker.assert_not_called()
        self.assertIn("設定", engine.fell["why"])
        self.assertFalse(engine.fell["auto"])
        engine.forget()
        # 下一份全新的工作不受前一次復原影響。
        _, worker = self.phone_with_interrupted_job()
        worker.return_value.start.assert_called_once()

    def test_rebuilt_desktop_state_does_not_repeat_current_schedule(self):
        self.state.write_bytes(b"[1]")
        core.save_json(self.settings, {"schedule": "08:10"})
        with patch.dict(sys.modules, {"m7a": Mock()}), patch.object(sys, "path", sys.path.copy()):
            import engine
            with patch("engine.datetime") as clock, patch.object(engine.Engine, "start") as start:
                clock.now.return_value = datetime(2026, 12, 18, 8, 10, 20)
                engine.Engine(self.root)._tick()
                app = engine.Engine(self.root)
                app._tick()
                start.assert_not_called()
                clock.now.return_value = datetime(2026, 12, 19, 8, 10, 0)
                app._tick()
                app._tick()
                start.assert_called_once_with("all")


if __name__ == "__main__":
    unittest.main()

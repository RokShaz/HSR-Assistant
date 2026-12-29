"""手機版接續資料的防呆測試；只使用臨時檔與假的系統橋接。"""
import json
import math
from pathlib import Path
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
sys.modules.setdefault("guide_builder", types.SimpleNamespace())
sys.modules.setdefault("planner", types.SimpleNamespace())

import core
from phone_engine import PhoneEngine


class PhoneRecoveryRecordTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.user = self.root / "userdata"
        self.user.mkdir()
        (self.user / "guide.json").write_text('{"characters":{"1":{}}}', encoding="utf-8")
        self.bridge = Mock()
        self.bridge.exits.return_value = "[]"
        self.bridge.device.return_value = "test"

    def engine(self):
        with patch("phone_engine.threading.Thread"):
            return PhoneEngine(self.root, self.bridge)

    @staticmethod
    def record(**changes):
        record = {"task": "plan", "title": "不可信任的標題", "steps": [{"name": "規劃隊伍與體力", "state": "waiting"}],
                  "beat": time.time(), "tries": 0, "log": ["保留的紀錄"]}
        record.update(changes)
        return record

    def recover(self, record, raw=False, manual=False):
        path = self.user / "going.json"
        path.write_bytes(record if raw else json.dumps(record, ensure_ascii=False).encode())
        if manual:
            (self.user / "resume-manually").touch()
        engine = self.engine()
        with patch("phone_engine.threading.Thread") as worker:
            engine.recover()
        return engine, worker

    def test_invalid_json_is_removed_without_starting_or_leaking_contents(self):
        engine, worker = self.recover(b'{"private-marker":', raw=True)
        worker.assert_not_called()
        self.assertIsNone(engine.going)
        self.assertIsNone(engine.fell)
        self.assertFalse((self.user / "going.json").exists())
        self.assertNotIn("private-marker", "".join(engine.log))
        self.assertIn("損壞", "".join(engine.log))

    def test_structurally_invalid_records_are_discarded(self):
        cases = [
            [],
            self.record(task="missing"),
            self.record(steps=[]),
            self.record(steps=[{"name": "規劃", "state": "waiting"}, {"name": "多餘", "state": "waiting"}]),
            self.record(steps=[{"name": "規劃隊伍與體力", "state": "unknown"}]),
            self.record(steps=[{"name": "規劃隊伍與體力", "state": []}]),
            self.record(steps=[{"name": "規劃隊伍與體力", "state": {}}]),
            self.record(beat=10 ** 400),
            self.record(beat=math.nan),
            self.record(beat=math.inf),
            self.record(tries=True),
            self.record(tries=-1),
        ]
        for record in cases:
            with self.subTest(record=record):
                engine, worker = self.recover(record)
                worker.assert_not_called()
                self.assertIsNone(engine.going)
                self.assertFalse((self.user / "going.json").exists())

    def test_future_timestamp_is_kept_for_manual_resume_but_never_auto_starts(self):
        engine, worker = self.recover(self.record(beat=time.time() + 60))
        worker.assert_not_called()
        self.assertEqual(engine.going["task"], "plan")
        self.assertEqual(engine.going["title"], "重新規劃")
        self.assertFalse(engine.fell["auto"])

    def test_absurd_optional_times_are_dropped(self):
        engine, worker = self.recover(self.record(began=10 ** 400, since=math.inf))
        worker.assert_called_once()
        self.assertFalse({"began", "since"} & set(engine.going))

    def test_over_nested_record_is_not_started(self):
        engine, worker = self.recover(b"[" * 3000 + b"]" * 3000, raw=True)
        worker.assert_not_called()
        self.assertIsNone(engine.going)
        self.assertFalse((self.user / "going.json").exists())

    def test_io_failure_keeps_progress_and_does_not_start(self):
        engine = self.engine()
        path = self.user / "going.json"
        path.write_text(json.dumps(self.record()), encoding="utf-8")
        with patch("phone_engine.threading.Thread") as worker, patch("builtins.open", side_effect=PermissionError):
            engine.recover()
        worker.assert_not_called()
        self.assertIsNone(engine.going)
        self.assertTrue(path.exists())

    def test_skipped_tower_is_valid_on_manual_resume(self):
        steps = [{"name": "準備遊戲", "state": "success"},
                 {"name": "規劃隊伍與體力", "state": "success"},
                 {"name": "混沌回憶", "state": "skipped"},
                 {"name": "虛構敘事", "state": "waiting"}]
        engine, worker = self.recover(self.record(task="all", steps=steps), manual=True)
        worker.assert_not_called()
        self.assertEqual(engine.going["steps"], steps)

    def test_restored_settings_still_wait_for_the_player(self):

        engine, worker = self.recover(self.record(), manual=True)
        worker.assert_not_called()
        self.assertEqual(engine.going["task"], "plan")
        self.assertIn("手動接著跑", engine.fell["why"])
        self.assertFalse((self.user / "resume-manually").exists())

    def test_damaged_record_also_clears_the_manual_mark(self):
        engine, worker = self.recover(b"{", raw=True, manual=True)
        worker.assert_not_called()
        self.assertIsNone(engine.going)
        self.assertFalse((self.user / "resume-manually").exists())

    def test_valid_recent_record_still_starts_auto_resume_worker(self):
        engine, worker = self.recover(self.record(steps=[{"name": "舊版規劃名稱", "state": "waiting"}]))
        worker.assert_called_once_with(target=engine._wait_and_go_on, daemon=True)
        worker.return_value.start.assert_called_once()
        self.assertEqual(engine.going["title"], "重新規劃")
        self.assertEqual(engine.going["steps"][0]["name"], "規劃隊伍與體力")

    def test_record_is_sanitized_before_it_can_reach_start(self):
        record = self.record(log=[1, "x" * 600, "last"], memory="m" * 200, began="bad", since=time.time())
        engine, _ = self.recover(record)
        self.assertEqual(engine.going["log"], ["x" * 500, "last"])
        self.assertEqual(engine.going["memory"], "m" * 120)
        self.assertNotIn("began", engine.going)
        self.assertIsInstance(engine.going["since"], float)
        with patch.object(engine, "start") as start:
            engine.go_on()
        start.assert_called_once_with("plan", again=engine.going)


if __name__ == "__main__":
    unittest.main()

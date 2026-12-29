"""停止後即使 App 在收尾前被關掉，也不能自行接續剛停止的工作。"""
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from bot.layout import Touch
from core import Job, save_json
from phone_engine import PhoneEngine


class StopRecoveryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.marker = self.root / "userdata" / "going.json"
        self.marker.parent.mkdir()
        (self.marker.parent / "guide.json").write_bytes(b'{"characters": {"1": {}}}')
        self.bridge = Mock()
        self.bridge.exits.return_value = "[]"
        self.hands = Mock(layout=Touch())
        self.engine = self.make_engine()
        self.job = self.engine.job = Job("daily", "每日獎勵", ["準備遊戲", "每日獎勵"])
        self.engine._mark(self.job, True)
        self.assertTrue(self.marker.exists())

    def make_engine(self):
        with patch("phone_engine.threading.Thread"):
            return PhoneEngine(self.root, self.bridge, hands=self.hands, reader=object())

    def assert_no_restart(self):
        # 略過正常收尾，直接用同一個目錄開第二次。
        restarted = self.make_engine()
        with patch("phone_engine.threading.Thread") as worker:
            restarted.recover()
        worker.assert_not_called()
        self.assertIsNone(restarted.going)
        self.assertFalse(self.marker.exists())

    def test_control_stop_prevents_recovery_before_cleanup(self):
        self.engine.control("stop")
        self.assertTrue(self.job.stopping)
        self.assert_no_restart()

    def test_overlay_stop_prevents_recovery_before_cleanup(self):
        self.hands.stopped.return_value = True
        with patch("bot.pilot.Pilot"):
            self.engine._pilot(self.job)
        self.addCleanup(self.engine.run.diary.close)
        self.assertTrue(self.engine.run.stopped())
        self.assert_no_restart()

    def test_late_checkpoint_cannot_restore_a_stopped_job(self):
        self.engine.control("stop")
        self.engine._mark(self.job, True)
        self.assert_no_restart()

    def test_stop_during_write_invalidates_the_result(self):
        writing, resume, stopped = threading.Event(), threading.Event(), threading.Event()

        class ObservedJob(Job):
            def __setattr__(self, key, value):
                super().__setattr__(key, value)
                if key == "stopping" and value:
                    stopped.set()

        def slow_save(*args):
            writing.set()
            if not resume.wait(5):
                raise RuntimeError("測試逾時")
            save_json(*args)

        job = self.engine.job = ObservedJob("daily", "每日獎勵", ["準備遊戲", "每日獎勵"])
        with patch("phone_engine.save_json", slow_save), ThreadPoolExecutor(2) as pool:
            write = pool.submit(self.engine._mark, job, True)
            try:
                self.assertTrue(writing.wait(5))
                stop = pool.submit(self.engine.control, "stop")
                self.assertTrue(stopped.wait(5))
            finally:
                resume.set()
            write.result(5)
            stop.result(5)
        self.assert_no_restart()

    def test_new_game_can_record_a_checkpoint_and_resume(self):
        self.engine.control("stop")
        next_job = self.engine.job = Job("peek", "讀活動清單", ["準備遊戲", "讀清單"])
        self.engine._mark(next_job, True)
        self.engine._mark(self.job, True)    # 前一項晚到的寫入不能取代新工作的進度。
        restarted = self.make_engine()
        with patch("phone_engine.threading.Thread") as worker:
            restarted.recover()
        worker.return_value.start.assert_called_once_with()
        self.assertEqual(restarted.going["task"], "peek")

    def test_old_request_cannot_clear_the_next_checkpoint(self):
        next_job = self.engine.job = Job("peek", "讀活動清單", ["準備遊戲", "讀清單"])
        self.engine._mark(next_job, True)
        before = self.marker.read_bytes()
        self.engine._request_stop(self.job)
        self.assertFalse(next_job.stopping)
        self.assertEqual(self.marker.read_bytes(), before)

    def test_unlink_failure_is_visible_but_does_not_cancel_stop(self):
        with patch.object(Path, "unlink", side_effect=PermissionError):
            self.engine.control("stop")
        self.assertTrue(self.job.stopping)
        self.assertIn("接續", "".join(self.job.hints))


if __name__ == "__main__":
    unittest.main()

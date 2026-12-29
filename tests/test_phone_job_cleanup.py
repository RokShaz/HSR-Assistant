"""手機上一個工作收好手，才讓下一個工作使用觸控。全程用替身，不啟動遊戲。"""
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from core import Job, Problem
from phone_engine import PhoneEngine


class PhoneJobCleanupTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.user = Path(tmp.name) / "userdata"
        self.user.mkdir()
        (self.user / "guide.json").write_bytes(b'{"characters":{"1":{}}}')
        self.hands = Mock(layout=SimpleNamespace(seen=False))
        self.app = PhoneEngine(tmp.name, Mock(), hands=self.hands, reader=object())
        self.app.environment = {"code": "ok"}
        self.app.inspect = Mock()
        self.app._do_single = Mock()
        self.app._do_plan = Mock()

    def run_job(self, task="daily"):
        # 除了重現兩個啟動請求的測試以外，直接跑工作，例外也會傳回測試。
        title, steps, work = self.app.TASKS[task]
        self.app.job = job = Job(task, title, steps)
        self.app._wake.clear()
        self.app._work(job, work, {})
        self.assertTrue(self.app._wake.is_set())
        self.assertIsNotNone(job.ended)
        self.assertFalse(self.app.busy())
        return job

    def test_no_new_start_until_touch_cleanup_returns(self):
        entered, release = threading.Event(), threading.Event()

        def finish():
            entered.set()
            if not release.wait(5):
                raise RuntimeError("測試逾時")

        self.hands.finish.side_effect = finish
        first = self.app.start("daily")
        try:
            self.assertTrue(entered.wait(5))
            with self.assertRaises(Problem):
                self.app.start("plan")
            self.assertIs(self.app.job, first)
            self.assertTrue(self.app.busy())
            self.assertEqual(first.state, "running")
            self.assertIsNone(first.ended)
            self.assertFalse(self.app._wake.is_set())
        finally:
            release.set()
            self.assertTrue(self.app._wake.wait(5))
        self.assertEqual(first.state, "done")
        self.app._wake.clear()
        second = self.app.start("plan")
        self.assertTrue(self.app._wake.wait(5))
        self.assertEqual(second.state, "done")
        self.app._do_plan.assert_called_once_with(second)
        self.hands.finish.assert_called_once_with()

    def test_failure_is_published_after_cleanup(self):
        self.app._do_single.side_effect = Problem("活動入口未開")
        observed = []
        self.hands.finish.side_effect = lambda: observed.append(self.app.job.state)
        job = self.run_job()
        self.assertEqual(observed, ["running"])
        self.assertEqual((job.state, job.error), ("failed", "活動入口未開"))

    def test_stop_still_clears_progress_and_releases_hands(self):
        def stop(job):
            job.step(0)
            self.app.control("stop")
            raise Problem("已停止")

        self.app._do_single.side_effect = stop
        self.app.run = SimpleNamespace(seen_any=False, diary=Mock())
        diary = self.app.run.diary
        (self.user / "census.json").touch()
        job = self.run_job()
        self.assertEqual((job.state, job.error), ("stopped", None))
        self.assertEqual(job.steps[0]["state"], "stopped")
        self.assertIsNone(self.app.run)
        diary.close.assert_called_once_with()
        self.assertFalse((self.user / "going.json").exists())
        self.assertFalse((self.user / "census.json").exists())
        self.hands.finish.assert_called_once_with()

    def test_blocked_before_game_has_a_result_and_no_new_hands(self):
        self.app.environment = {"code": "hands"}
        self.app.made_hands = None
        self.app._hands = Mock(side_effect=AssertionError("不應啟動觸控"))
        job = self.run_job()
        self.assertEqual(job.state, "failed")
        self.assertIn("Shizuku", job.error)
        self.assertEqual(job.steps[0]["state"], "failed")
        self.app._do_single.assert_not_called()
        self.app._hands.assert_not_called()

    def test_inspection_error_cannot_leave_job_running(self):
        self.app.inspect.side_effect = RuntimeError("測試斷線")
        job = self.run_job()
        self.assertEqual(job.state, "failed")
        self.assertIn("測試斷線", job.error)
        self.assertFalse((self.user / "going.json").exists())
        self.hands.finish.assert_called_once_with()

    def test_save_failure_does_not_skip_release_or_hide_game_error(self):
        class Layout:
            seen, w, left, zoom = True, 1280, 0, 1

        self.hands.layout = Layout()
        self.app.save_state = Mock(side_effect=OSError("無空間"))
        self.app._do_single.side_effect = Problem("任務未完成")
        job = self.run_job()
        self.assertEqual((job.state, job.error), ("failed", "任務未完成"))
        self.assertTrue(job.hints)
        self.hands.finish.assert_called_once_with()

    def test_finish_exception_does_not_block_next_job(self):
        self.hands.finish.side_effect = RuntimeError("測試放開失敗")
        job = self.run_job()
        self.assertEqual(job.state, "failed")
        self.assertTrue(job.error)
        self.assertEqual(self.run_job("plan").state, "done")

    def test_finish_exception_does_not_replace_original_error(self):
        self.app._do_single.side_effect = Problem("找不到活動")
        self.hands.finish.side_effect = RuntimeError("無法收起浮窗")
        job = self.run_job()
        self.assertEqual((job.state, job.error), ("failed", "找不到活動"))
        self.assertIn("無法收起浮窗", "".join(job.hints))

    def test_one_bad_marker_does_not_skip_remaining_cleanup(self):
        def make_bad_marker(job):
            marker = self.user / "going.json"
            marker.unlink()
            marker.mkdir()
            (self.user / "census.json").touch()

        self.app._do_single.side_effect = make_bad_marker
        job = self.run_job()
        self.assertIn("going.json", "".join(job.hints))
        self.assertFalse((self.user / "census.json").exists())
        self.hands.finish.assert_called_once_with()

    def test_non_game_jobs_never_touch_the_phone(self):
        self.app.update_guide = Mock()
        for task in ("guide", "plan"):
            self.assertEqual(self.run_job(task).state, "done")
        self.app.inspect.assert_not_called()
        self.hands.finish.assert_not_called()
        self.app.bridge.memory.assert_not_called()


if __name__ == "__main__":
    unittest.main()

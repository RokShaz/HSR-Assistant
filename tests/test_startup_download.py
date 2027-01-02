import unittest
from unittest.mock import Mock, patch

from test_video_recovery import screen
from bot.pilot import Pilot, Stuck, download_progress


def downloading(done, label="檔案下載中。支援後台下載", extra=""):
    return screen((label, 325, 610), (f"3.45 MB/s ({done}MB/2123.24MB)", 1100, 650),
                  (extra, 750, 470))


class DownloadTest(unittest.TestCase):
    def setUp(self):
        self.elapsed = 0
        timer = patch("bot.pilot.clock.now", lambda: self.elapsed)
        timer.start()
        self.addCleanup(timer.stop)
        self.p = Mock(spec=Pilot)
        self.p.hands = Mock()
        self.p.body = Mock()
        self.p.body.sleep.side_effect = self.advance
        self.p.respond = Mock()
        self.p.run = Mock()
        self.p.respond.step.return_value = None

    def advance(self, seconds):
        self.elapsed += seconds

    def test_real_labels(self):
        self.assertEqual(download_progress(downloading(14.02)), (14.02, 2123.24))
        self.assertIsNone(download_progress(downloading(50, "下載失敗")))
        self.assertIsNone(download_progress(downloading(3000)))

    def test_progress_outlasts_entry_timeout(self):
        world = screen()
        self.p.body.look.side_effect = [downloading(i) for i in range(110)] + [world]
        self.assertIs(Pilot.enter(self.p), world)
        self.p.respond.step.assert_called_once_with(world)
        self.p._please.assert_not_called()

    def test_large_package_reports_progress_without_tapping(self):
        def package(done):
            return screen(("檔案下載中。支援後台下載，開啟通知權限可接收下載狀態推播。", 325, 610),
                          ("0.6 %", 1120, 610), (f"2.04 MB/s ({done}MB／26388.10MB)", 1100, 650))
        world = screen()
        self.p.body.look.side_effect = [package(i + 37.26) for i in range(121)] + [world]
        self.assertIs(Pilot.enter(self.p), world)
        self.assertEqual(self.p.run.say.call_count, 2)
        self.assertIn("157.26/26388.10 MB（0.6%）", self.p.run.say.call_args.args[0])
        self.p.respond.step.assert_called_once_with(world)
        self.p.body.back.assert_not_called()

    def test_download_limit_is_distinct_from_stall(self):
        self.p.body.look.side_effect = [downloading(5), downloading(20)]
        self.p.body.sleep.side_effect = lambda _: self.advance(8 * 3600)
        with self.assertRaisesRegex(Stuck, "已達 8 小時"):
            Pilot.enter(self.p, minutes=481)

    def test_speed_changes_do_not_reset_stall(self):
        self.p.body.look.side_effect = [screen(("檔案下載中", 325, 610),
            (f"{i} MB/s (157.26MB/26388.10MB)", 1100, 650)) for i in range(37)]
        with self.assertRaisesRegex(Stuck, "下載停滯.*157.26"):
            Pilot.enter(self.p)
        self.assertEqual(self.elapsed, 180)

    def test_stalled(self):
        self.p.body.look.return_value = downloading(30.56)
        with self.assertRaisesRegex(Stuck, "下載停滯"):
            Pilot.enter(self.p)
        self.assertEqual(self.elapsed, 180)
        self.p.respond.step.assert_not_called()

    def test_metered(self):
        self.p.body.look.side_effect = [downloading(1, extra="行動網路"), screen()]
        Pilot.enter(self.p)
        self.p._please.assert_called_once()

    def test_terms(self):
        self.p.body.look.side_effect = [downloading(1, extra="服務條款"), screen()]
        self.p.respond.step.side_effect = ["terms", None]
        Pilot.enter(self.p)
        self.p._please.assert_called_once()

    def test_after_update_notices(self):
        from bot.body import Body
        from bot.layout import Touch
        from bot.respond import Responder

        body = Body(Mock(layout=Touch(1560)), None, Mock())
        body.tap = Mock()
        body.sleep = Mock()
        responder = Responder(body)
        success = screen(("提示", 780, 230), ("更新成功，遊戲即將重新啟動", 780, 343),
                         ("確認", 780, 468))
        self.assertEqual(responder.step(success), "confirm")
        body.tap.assert_called_once_with(success.texts[-1])
        body.tap.reset_mock()
        terms = screen(("使用者協議和隱私權政策提示", 540, 165), ("全部同意以下協議", 430, 293),
                       ("同意《使用者協議》（必選）", 442, 354), ("同意《隱私權政策》（必選）", 442, 414),
                       ("取消", 530, 509), ("接受", 1020, 509))
        self.assertEqual(responder.step(terms), "terms")
        body.tap.assert_not_called()

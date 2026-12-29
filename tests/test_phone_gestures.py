"""Android 操作邊界的離線回歸。只使用合成像素和假的手機橋接。"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from bot.hands_phone import GAMES, PhoneHands
from core import Job
from phone_engine import PhoneEngine


class Gestures(unittest.TestCase):
    def setUp(self):
        self.bridge = b = Mock()
        b.installed.return_value = b.ready.return_value = True
        b.foreground.return_value = GAMES[0]
        b.takeStop.return_value = False
        b.personAgo.return_value = -1
        b.signBox.return_value = None
        b.touch.return_value = b.copy.return_value = True
        self.frame = f = b.grab.return_value
        f.getWidth.return_value, f.getHeight.return_value = 1280, 720
        f.getRealWidth.return_value, f.getRealHeight.return_value = 1921, 1080
        f.getPixels.return_value = bytes(1280 * 720 * 4)
        self.hands = PhoneHands(b)
        wait = patch("bot.hands_phone.clock.wait")
        self.wait = wait.start()
        self.addCleanup(wait.stop)

    def test_only_after_complete_frame(self):
        self.assertFalse(self.hands.tap(3, 4))
        self.hands.grab()
        self.assertTrue(self.hands.tap(3, 4))
        self.hands.finish()
        self.assertFalse(self.hands.tap(3, 4))
        self.bridge.touch.assert_called_once()

    def test_switch_during_capture(self):
        def switch(height):
            self.bridge.foreground.return_value = "other.app"
            return self.frame
        self.bridge.grab.side_effect = switch
        self.assertEqual(self.hands.grab(), (None, None))
        self.frame.getPixels.assert_not_called()
        self.bridge.foreground.return_value = GAMES[0]
        self.assertFalse(self.hands.tap(3, 4))

    def test_switch_during_retry_requires_new_frame(self):
        self.hands.grab()
        self.bridge.touch.return_value = False
        self.wait.side_effect = lambda _: setattr(self.bridge.foreground, "return_value", "other.app")
        self.assertFalse(self.hands.drag(10, 20, 30, 40))
        self.bridge.touch.assert_called_once()
        self.bridge.foreground.return_value = GAMES[0]
        self.bridge.touch.return_value = True
        self.assertFalse(self.hands.tap(10, 20))
        self.hands.grab()
        self.assertTrue(self.hands.tap(10, 20))

    def test_release_and_no_other_app_actions(self):
        self.hands.grab()
        self.hands.stick(0)
        self.bridge.foreground.return_value = "other.app"
        self.assertFalse(self.hands.stopped())
        self.bridge.letGo.assert_called_once()
        self.hands.stick(90)
        self.bridge.stick.assert_called_once()
        self.assertFalse(self.hands.turn(90))
        self.assertFalse(self.hands.copy("example"))
        self.bridge.copy.assert_not_called()
        self.bridge.touch.assert_not_called()
        self.hands.finish()
        self.bridge.home.assert_not_called()

    def test_broken_frame_releases_stick_and_discards_last_frame(self):
        self.hands.grab()
        self.hands.stick(0)
        for field, value in (("getWidth", 0), ("getRealWidth", 0), ("getRealHeight", -1),
                             ("getHeight", 0), ("getWidth", 400), ("getPixels", b"short"),
                             ("getPixels", None)):
            with self.subTest(field=field, value=value):
                getter = getattr(self.frame, field)
                old, getter.return_value = getter.return_value, value
                try:
                    self.assertEqual(self.hands.grab(), (None, None))
                    self.assertTrue(self.hands.reason)
                    self.assertFalse(self.hands.tap(1, 2))
                finally:
                    getter.return_value = old
        self.bridge.letGo.assert_called_once()
        self.bridge.touch.assert_not_called()

    def test_scales_and_bounds(self):
        self.bridge.signBox.return_value = [0, 0, 1921, 1080]
        image, box = self.hands.grab()
        self.assertEqual(image.shape, (720, 1280, 3))
        self.assertEqual(box, [0, 0, 1280, 720])
        self.assertTrue(self.hands.tap(640, 360))
        self.bridge.touch.assert_called_once_with([960.5, 540.0], 70, 0)
        for x, y in ((-1, 0), (1, 720), (1280, 10), (float("nan"), 20), (3, float("inf"))):
            self.assertFalse(self.hands.drag(1, 1, x, y))
        self.bridge.touch.assert_called_once()

    def test_stop_on_overlay_is_not_consumed_by_retry(self):
        self.hands.grab()
        self.bridge.touch.return_value = False
        self.wait.side_effect = lambda _: setattr(self.bridge.takeStop, "side_effect", iter([True, False, False]))
        self.assertFalse(self.hands.tap(3, 4))
        self.bridge.touch.assert_called_once()
        self.assertTrue(self.hands.stopped())
        self.assertFalse(self.hands.copy("example"))
        self.hands.finish()
        self.assertFalse(self.hands.stopped())

    def test_stop_from_control_page_during_retry(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        user = Path(folder.name) / "userdata"
        user.mkdir()
        (user / "guide.json").write_bytes(b'{"characters":{"1":{}}}')
        engine = PhoneEngine(folder.name, self.bridge, reader=object())
        engine.job = Job("daily", "每日獎勵", ["準備遊戲", "每日獎勵"])
        engine._mark(engine.job, True)
        self.assertTrue((user / "going.json").exists())
        hands = engine._hands()
        hands.grab()
        self.bridge.touch.return_value = False
        self.wait.side_effect = lambda _: engine.control("stop")
        self.assertFalse(hands.tap(3, 4))
        self.bridge.touch.assert_called_once()
        self.assertTrue(engine.job.stopping)
        self.assertFalse((user / "going.json").exists())

    def test_retry_once_on_transient_failure(self):
        self.hands.grab()
        self.bridge.touch.side_effect = [False, True]
        self.assertTrue(self.hands.tap(1, 2))
        self.assertEqual(self.bridge.touch.call_count, 2)
        self.assertEqual(self.bridge.grab.call_count, 2)
        self.wait.assert_called_once()

    def test_change_during_retry_invalidates_coordinates(self):
        for changed in ("pixel", "resolution", "overlay", "incomplete"):
            with self.subTest(changed=changed):
                self.bridge.reset_mock()
                self.frame.getPixels.return_value = bytes(1280 * 720 * 4)
                self.frame.getRealWidth.return_value = 1921
                self.bridge.signBox.return_value = None
                self.hands.grab()
                self.bridge.touch.side_effect = [False, True]
                if changed == "pixel":
                    data = bytearray(self.frame.getPixels.return_value)
                    data[(1280*300 + 120) * 4] = 255
                    self.frame.getPixels.return_value = data
                elif changed == "resolution":
                    self.frame.getRealWidth.return_value = 1920
                elif changed == "overlay":
                    self.bridge.signBox.return_value = [60, 60, 400, 180]
                else:
                    self.frame.getPixels.return_value = b"short"
                self.assertFalse(self.hands.drag(120, 300, 550, 110))
                self.assertFalse(self.hands.tap(120, 300))
                self.bridge.touch.assert_called_once()
                self.assertEqual(self.bridge.grab.call_count, 2)

    def test_player_during_retry_wait(self):
        self.hands.grab()
        self.bridge.touch.side_effect = [False, True]
        self.wait.side_effect = lambda _: setattr(self.bridge.personAgo, "return_value", 70)
        self.assertFalse(self.hands.tap(640, 360))
        self.bridge.touch.assert_called_once()

    def test_player_during_slow_capture(self):
        self.hands.grab()
        now = [100.]
        def grab(height):
            now[0] += 2.5
            self.bridge.personAgo.return_value = 2050
            return self.frame
        self.bridge.grab.side_effect = grab
        self.bridge.touch.side_effect = [False, True]
        with patch("bot.clock.now", lambda: now[0]):
            self.assertFalse(self.hands.turn(18))
        self.bridge.touch.assert_called_once()

    def test_two_failed_touches_need_a_fresh_look(self):
        self.hands.grab()
        self.bridge.touch.side_effect = [False, False, True]
        self.assertFalse(self.hands.tap(300, 300))
        self.assertFalse(self.hands.tap(300, 300))
        self.hands.grab()
        self.assertTrue(self.hands.tap(300, 300))
        self.assertEqual(self.bridge.touch.call_count, 3)

    def test_lost_service_and_no_package(self):
        self.hands.grab()
        self.bridge.ready.return_value = False
        self.assertFalse(self.hands.tap(3, 4))
        self.bridge.installed.return_value = False
        self.bridge.foreground.return_value = None
        self.bridge.ready.return_value = True
        other = PhoneHands(self.bridge)
        self.assertFalse(other.front())
        self.assertFalse(other.launch())
        self.bridge.launch.assert_not_called()

    def test_player_interrupt_cancels_retry(self):
        self.hands.grab()
        self.bridge.touch.return_value = False
        self.bridge.personAgo.return_value = 100
        self.assertFalse(self.hands.tap(10, 10))
        self.bridge.touch.assert_called_once()
        self.wait.assert_not_called()

    def _open_browser(self, touched, person):
        """瀏覽器跑到最前面之後看一次畫面。touched：自己幾秒前出手；person：玩家幾毫秒前碰過螢幕，-1 是沒有。"""
        from bot.body import Body, Stop
        from bot import clock
        body = Body(self.hands, Mock(), Mock(waiting=""))
        body.give_way = lambda: False
        self.bridge.personAgo.return_value = person
        self.bridge.foreground.return_value = "com.android.chrome"
        self.bridge.launch.side_effect = lambda _: setattr(self.bridge.foreground, "return_value", GAMES[0]) or True
        body._did(True)
        body.touched = clock.now() - touched
        with patch.object(body, "sleep", side_effect=Stop), self.assertRaises(Stop):
            body.look()

    def test_own_tap_that_opens_a_page_returns_to_the_game(self):
        self._open_browser(touched=1, person=-1)
        self.bridge.launch.assert_called_once()

    def test_player_switching_to_browser_is_left_alone(self):
        for touched, person in ((1, 300), (30, -1), (30, 2000)):
            with self.subTest(touched=touched, person=person):
                self._open_browser(touched, person)
                self.bridge.launch.assert_not_called()

    def test_no_relaunch_after_stop(self):
        self.bridge.takeStop.return_value = True
        self.assertFalse(self.hands.launch())
        self.bridge.launch.assert_not_called()

    def test_stop_while_capturing_does_not_return_image(self):
        self.bridge.takeStop.side_effect = [False, True]
        self.assertEqual(self.hands.grab(), (None, None))
        self.assertTrue(self.hands.stopped())
        self.frame.getPixels.assert_not_called()

    def test_invalid_gestures_do_not_cross_bridge(self):
        self.hands.grab()
        self.assertFalse(self.hands.turn(float("nan")))
        self.assertFalse(self.hands.tap(1, 2, float("inf")))
        self.hands.stick(float("inf"))
        self.bridge.stick.assert_not_called()
        self.bridge.touch.assert_not_called()

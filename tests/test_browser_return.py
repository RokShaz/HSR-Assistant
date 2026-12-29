"""使用兩種時鐘模擬玩家接手。不能在測試中跳過真正的 give_way。"""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from bot import clock
from bot.body import Body, Stop
from bot.hands_phone import GAMES, PhoneHands


class BrowserReturnTests(unittest.TestCase):
    def setUp(self):
        self.elapsed = 100.0
        self.touched_at = None
        self.bridge = bridge = Mock()
        bridge.ready.return_value = True
        bridge.takeStop.return_value = False
        bridge.foreground.return_value = "com.android.chrome"
        bridge.personAgo.side_effect = lambda: (-1 if self.touched_at is None else
                                                round((self.elapsed - self.touched_at) * 1000))
        self.body = Body(PhoneHands(bridge, GAMES[0]), Mock(), Mock(waiting=""))
        self.enterContext(patch.object(clock, "_held", 0.0))
        self.enterContext(patch.object(clock.time, "monotonic", lambda: self.elapsed))
        self.enterContext(patch.object(clock, "wait", self.wait))

    def wait(self, seconds):
        self.elapsed += seconds
        if self.elapsed > 112:
            self.fail("等待玩家操作超過測試上限")

    def look_once(self):
        with patch.object(self.body, "sleep", side_effect=Stop), self.assertRaises(Stop):
            self.body.look()

    def test_player_switch_during_pause_does_not_reopen_game(self):
        self.body._did(True)
        self.touched_at = self.elapsed + .7
        self.wait(1)
        self.look_once()
        self.assertEqual(self.body.pauses, 1)
        self.assertGreaterEqual(self.elapsed - self.touched_at, 4)
        self.bridge.launch.assert_not_called()

    def test_pause_before_look_blocks_old_tap_but_next_success_can_return(self):
        self.body._did(True)
        self.wait(.5)
        self.touched_at = self.elapsed
        self.assertTrue(self.body.give_way())
        self.look_once()
        self.bridge.launch.assert_not_called()
        self.body._did(True)
        self.wait(.5)
        self.look_once()
        self.bridge.launch.assert_called_once_with(GAMES[0])

    def test_interrupted_gesture_cannot_trigger_return(self):
        self.body._did(False)
        self.look_once()
        self.bridge.launch.assert_not_called()

    def test_one_successful_gesture_can_only_recall_once(self):
        self.body._did(True)
        self.look_once()
        self.look_once()
        self.bridge.launch.assert_called_once_with(GAMES[0])

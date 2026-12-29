"""No ADB or emulator required."""
from pathlib import Path
import sys
import time
from unittest import TestCase, skipUnless
from unittest.mock import Mock
from importlib.util import find_spec

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
if find_spec("PIL"):
    from ld_quest import LDHands, Stop


@skipUnless(find_spec("PIL"), "desktop-only adapter")
class LDTests(TestCase):
    def setUp(self):
        self.hands = LDHands("adb", time.monotonic()+60, Mock(exists=lambda: False))
        self.hands.command = Mock(return_value=b"mCurrentFocus=Window{123 u0 com.HoYoverse.hkrpgoversea/com.mihoyo.combosdk.ComboSDKActivity}")
        self.hands._size = (1280, 720)
        self.hands._scale = (1.5, 1.5)
        self.hands.seen = time.monotonic()

    def test_no_desktop_input(self):
        self.assertTrue(self.hands.tap(200, 300))
        self.hands.command.assert_called_with("shell", "input", "tap", 300, 450)
        self.assertFalse(self.hands.tap(1290, 300))
        self.hands.seen -= 5
        self.assertFalse(self.hands.tap(200, 300))

    def test_block_other_app(self):
        self.hands.command.return_value = b"mCurrentFocus=Window{1 u0 com.HoYoverse.hkrpgoversea.fake/ui}"
        with self.assertRaises(Stop):
            self.hands.tap(100, 100)
        self.assertFalse(any("input" in call.args for call in self.hands.command.call_args_list))

    def test_stop(self):
        self.hands.signal.exists = lambda: True
        self.assertFalse(self.hands.tap(100, 100))
        self.hands.command.assert_not_called()

    def test_embedded_survey(self):
        import numpy as np
        raw = np.full((1080, 1920, 4), 255, np.uint8)
        raw[:130, :, :3] = 35
        window = self.hands.command.return_value
        self.hands.command.side_effect = [window, np.array([1920, 1080, 1, 0], "<u4").tobytes()+raw.tobytes(), window]
        with self.assertRaises(Stop):
            self.hands.grab()
        self.assertIsNone(self.hands._size)

    def test_separate_web_activity(self):
        self.hands.command.return_value = b"mCurrentFocus=Window{1 u0 com.HoYoverse.hkrpgoversea/WebActivity}"
        with self.assertRaises(Stop):
            self.hands.tap(100, 100)

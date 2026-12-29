"""PC integration with mocked transport/CLI only; no actual input or game."""
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "tools")]
import ld_quest
from bot.body import Stop


class LDTransport(unittest.TestCase):
    def test_actual_driver_stops_on_timeout(self):
        hands = ld_quest.LDHands("adb", 1, Path("STOP-LD"), "127.0.0.1:5555")
        hands._size = (1280, 720)
        with patch.object(hands, "stopped", return_value=False), \
             patch.object(ld_quest, "run_adb", side_effect=subprocess.TimeoutExpired("adb", 9)) as send:
            with self.assertRaises(Stop):
                hands.command("shell", "input", "tap", 1, 2)
            self.assertIsNone(hands._size)
            send.assert_called_once_with(["adb", "-s", "127.0.0.1:5555"],
                                         ("shell", "input", "tap", 1, 2))

    def test_truncated_capture_stops(self):
        hands = ld_quest.LDHands("adb", 1, Path("STOP-LD"))
        with patch.object(hands, "front", return_value=True), \
             patch.object(hands, "command", return_value=b""):
            with self.assertRaises(Stop):
                hands.grab()
            self.assertIsNone(hands._size)

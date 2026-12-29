"""Android 重用像素緩衝區時，上一張 Python 影像不能被下一幀覆寫。"""
import sys
import unittest
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from bot.hands_phone import GAMES, PhoneHands


class Frame:
    width, height = 1280, 720

    def __init__(self, pixels):
        self.pixels = pixels

    def getWidth(self):
        return self.width

    def getHeight(self):
        return self.height

    def getRealWidth(self):
        return self.width

    def getRealHeight(self):
        return self.height

    def getPixels(self):
        return self.pixels


class Bridge:
    def __init__(self):
        self.pixels = bytearray(Frame.width * Frame.height * 4)
        self.pixels[:8] = (1, 2, 3, 255, 4, 5, 6, 255)
        self.frame = Frame(self.pixels)

    def installed(self, package):
        return package == GAMES[0]

    def ready(self):
        return True

    def foreground(self):
        return GAMES[0]

    def grab(self, height):
        return self.frame

    def signBox(self):
        return None

    def takeStop(self):
        return False


class PhoneFrameIsolationTests(unittest.TestCase):
    def setUp(self):
        self.bridge = Bridge()
        self.hands = PhoneHands(self.bridge)

    def test_next_frame_does_not_overwrite_the_previous_image(self):
        first, _ = self.hands.grab()
        self.bridge.pixels[:8] = (11, 12, 13, 255, 14, 15, 16, 255)
        second, _ = self.hands.grab()

        np.testing.assert_array_equal(first[0, :2], [[1, 2, 3], [4, 5, 6]])
        np.testing.assert_array_equal(second[0, :2], [[11, 12, 13], [14, 15, 16]])
        self.assertFalse(np.shares_memory(first, second))
        self.assertFalse(np.shares_memory(first, np.frombuffer(self.bridge.pixels, np.uint8)))

    def test_python_owns_a_compact_rgb_copy(self):
        image, _ = self.hands.grab()

        self.assertEqual(image.shape, (Frame.height, Frame.width, 3))
        self.assertEqual(image.strides, (Frame.width * 3, 3, 1))
        self.assertTrue(image.flags.owndata)
        self.assertTrue(image.flags.c_contiguous)


if __name__ == "__main__":
    unittest.main()

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from bot import shapes
from bot.layout import Touch
from bot.view import View


class BattleMinimapTests(unittest.TestCase):
    def setUp(self):
        self.layout = Touch(1560)
        self.layout.fix(63)

    def frame(self, button=None, offset=(0, 0)):
        lay = self.layout
        rgb = np.zeros((lay.height, lay.w, 3), np.uint8)
        x, y = lay.at("map")
        x, y = round(x + offset[0]), round(y + offset[1])
        rgb[y - 5:y + 6, x - 5:x + 6] = (20, 192, 255)
        if button:
            w, h = (13, 16) if button == "pause" else (29, 17)
            icon = shapes.draw(button, w, h)
            x, y = lay.at("pause" if button == "pause" else "speed")
            top, left = round(y) - icon.shape[0] // 2, round(x) - icon.shape[1] // 2
            rgb[top:top + icon.shape[0], left:left + icon.shape[1]] = (icon * 255)[..., None]
        return View(rgb, lay, None)

    def test_combat_badge_does_not_move_calibrated_center(self):
        self.layout.steady(*self.layout.at("map"))
        previous = self.layout.heart
        view = self.frame("pause", (-15, 19))
        self.assertTrue(view.fighting)
        self.assertIsNone(view.map)
        self.assertEqual(self.layout.heart, previous)

    def test_fast_button_alone_rejects_centered_badge(self):
        view = self.frame("fast")
        self.assertIsNone(view.map)
        self.assertTrue(view.fighting)
        self.assertEqual(self.layout.heart[0], 0)

    def test_combat_frame_cannot_train_uncalibrated_layout(self):
        self.layout = Touch(1280)
        view = self.frame("pause")
        self.assertIsNotNone(view._arrow())
        self.assertIsNone(view.map)
        self.assertNotIn("map", self.layout.votes)
        self.assertEqual(self.layout.times, (0, 0.0))

    def test_unknown_margin_does_not_train_from_combat_badge(self):
        for button in ("pause", "fast"):
            for margin in (64, 140):
                with self.subTest(button=button, margin=margin):
                    self.layout.fix(margin)
                    rgb = self.frame(button, (30, 0)).image
                    uncalibrated = Touch(1560)
                    view = View(rgb, uncalibrated, None)
                    self.assertIsNotNone(view._arrow())
                    self.assertIsNone(view.map)
                    self.assertFalse(view.fighting)  # 未校正的按鈕位置不能觸發戰鬥操作
                    self.assertNotIn("map", uncalibrated.votes)
                    self.assertEqual(uncalibrated.times, (0, 0.0))

    def test_calibrated_map_ignores_pause_shape_far_from_button(self):
        rgb = self.frame().image
        icon = shapes.draw("pause", 13, 16)
        rgb[30:30 + icon.shape[0], 1360:1360 + icon.shape[1]] = (icon * 255)[..., None]
        view = View(rgb, self.layout, None)
        self.assertFalse(view.fighting)
        self.assertIsNotNone(view.map)

    def test_overworld_rail_prevents_wide_search_from_hiding_map(self):
        rgb = self.frame().image
        icon = shapes.draw("pause", 13, 16)
        rgb[30:30 + icon.shape[0], 1360:1360 + icon.shape[1]] = (icon * 255)[..., None]
        view = View(rgb, Touch(1560), None)
        view.rail = 63
        self.assertIsNotNone(view.map)
        self.assertTrue(view.layout.sure)

    def test_overworld_returns_after_combat_on_new_frame(self):
        self.assertIsNone(self.frame("pause").map)
        normal = self.frame()
        self.assertIsNotNone(normal.map)
        self.assertFalse(normal.fighting)
        self.assertEqual(self.layout.heart[0], 1)

    def test_blank_frame_skips_battle_matching(self):
        view = View(np.zeros((720, 1560, 3), np.uint8), self.layout, None)
        with patch.object(view, "icon", side_effect=AssertionError("沒有藍色候選")):
            self.assertIsNone(view.map)

    def test_combat_detection_cached_on_same_frame(self):
        view = self.frame("fast")
        with patch.object(view, "icon", wraps=view.icon) as icon:
            self.assertTrue(view.fighting)
            calls = icon.call_count
            self.assertIsNone(view.map)
            self.assertEqual(icon.call_count, calls)

import unittest
from unittest.mock import Mock

import numpy as np

from test_video_recovery import Session, screen
from bot import coach

TEAL, THIN = (70, 240, 205), (60, 190, 160)

FRAMES = ((968, 601, 1474, 703), (595, 101, 958, 610), (1190, 7, 1279, 73), (1258, 438, 1474, 531), (242, 518, 440, 583), (195, 80, 459, 535))


def outline(image, box, thick, color):
    a, b, c, d = box
    image[b:b + thick, a:c] = image[d - thick:d, a:c] = color
    image[b:d, a:a + thick] = image[b:d, c - thick:c] = color


def lesson(box=None, talk=None, dark=40):
    image = np.full((720, 1560, 3), (dark // 2, dark // 2, dark), np.uint8)
    if talk:
        outline(image, talk, 2, THIN)
    if box:
        a, b, c, d = box
        image[b:d, a:c] = (110, 70, 190)
        outline(image, box, 4, TEAL)
        outline(image, (a + 9, b + 9, c - 9, d - 9), 3, TEAL)
    return image


class Detect(unittest.TestCase):
    def test_every_recorded_frame_is_found(self):
        for box in FRAMES:
            found = coach.read(lesson(box, talk=(500, 250, 900, 320)), 1.0)
            self.assertFalse(found.talk, box)
            self.assertAlmostEqual(found.spot[0], (box[0] + box[2]) / 2, delta=8)
            self.assertAlmostEqual(found.spot[1], (box[1] + box[3]) / 2, delta=8)

    def test_explanation_alone_is_only_a_talk(self):
        found = coach.read(lesson(talk=(550, 143, 1089, 212)), 1.0)
        self.assertTrue(found.talk)
        self.assertTrue(abs(found.spot[0] - 819) < 4 and abs(found.spot[1] - 177) < 4)

    def test_bright_page_filled_panel_and_empty_dark_page_are_not_lessons(self):
        self.assertIsNone(coach.read(lesson(FRAMES[0], dark=160), 1.0))          # 選著的裝備、戰鬥特效：畫面沒有變暗
        solid = lesson()
        solid[300:380, 600:760] = TEAL                                            # 整塊青綠色的圖
        self.assertIsNone(coach.read(solid, 1.0))
        self.assertIsNone(coach.read(lesson(), 1.0))


class Follow(Session):
    def view(self, image, *labels):
        v = screen(*labels)
        v.image = image
        return v

    def test_taps_the_lit_button_and_gives_up_after_three(self):
        v = self.view(lesson(FRAMES[3]), ("選擇主角", 1409, 481))
        self.assertEqual([self.respond.coach(v) for _ in range(4)], [True, True, True, False])
        self.assertEqual(self.body.tap.call_count, 3)
        x, y = self.body.tap.call_args.args[0]
        self.assertTrue(abs(x - 1366) < 8 and abs(y - 484) < 8)
        self.assertFalse(self.respond.coach(self.view(np.full((720, 1560, 3), 120, np.uint8))))      # 教學過了，重新算
        self.assertTrue(self.respond.coach(v))

    def test_talk_needs_words_and_costs_are_left_alone(self):
        bubble = lesson(talk=(550, 143, 1089, 212))
        self.assertFalse(self.respond.coach(self.view(bubble)))
        self.assertTrue(self.respond.coach(self.view(bubble, ("頭目節點前新增了環節。", 820, 177))))
        self.body.tap.reset_mock()
        self.assertFalse(self.respond.coach(self.view(lesson(FRAMES[0]), ("消耗星瓊購買", 1220, 650))))
        self.body.tap.assert_not_called()


if __name__ == "__main__":
    unittest.main()

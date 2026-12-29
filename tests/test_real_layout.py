import unittest
from unittest.mock import Mock

import numpy as np

from test_video_recovery import Session, screen
from bot.body import Stuck
from bot.chores import Chores, MAILBOX, PASS
from bot.layout import Touch
from bot.ocr import Text
from bot.quest import Quests
from bot.tower import MEMORY, Tower


class Real(Session):
    def setUp(self):
        super().setUp()
        self.chores = Chores(self.body)
        self.body.hands.kind = "phone"
        self.body.until = lambda test, seconds=0, pause=0: test(self.body.look())
        self.body.aim = Mock(return_value=True)

    def view(self, *labels, map=False):
        v = screen(*labels)
        v.layout.left = v.layout.right = 64           # 這支手機左右各留 64
        v.layout.sure = True
        self.body.layout = v.layout
        v.map = object() if map else None
        return v


class Prompts(Real):
    """互動文字從 x=965～978 開始。程式以前從 980 才算，所以真的遊戲裡交談、開寶箱一次都沒有認到過。"""
    def setUp(self):
        super().setUp()
        self.quests = Quests(self.body)

    def prompts(self, *labels):
        v = self.view(map=True)
        v.texts = [Text(text, x1, y - 13, x1 + 22 * len(text), y + 13) for text, x1, y in labels]
        return [t.text for t in self.quests.prompts(v)]

    def test_every_measured_start_is_recognised(self):
        for x1 in (965, 968, 971, 972, 973, 974, 975, 976, 978, 997):
            self.assertEqual(self.prompts(("真珠", x1, 421)), ["真珠"], x1)
        self.assertEqual(self.prompts(("貨幣戰爭", 973, 421)), ["貨幣戰爭"])

    def test_bubble_icon_read_as_a_letter_does_not_hide_the_name(self):
        for icon in ("日", "月", "V", "…"):
            self.assertEqual(self.prompts((icon, 935, 420), ("真珠", 974, 421)), ["真珠"])
            self.assertEqual(self.prompts(("真珠", 974, 421), (icon, 935, 420)), ["真珠"])

    def test_team_names_and_distances_are_not_prompts(self):
        self.assertEqual(self.prompts(("千冶・刃", 1302, 360), ("2公尺", 1001, 221), ("12", 974, 421)), [])

    def test_used_up_prompt_is_not_returned(self):
        self.quests.used["真珠"] = 3
        self.assertEqual(self.prompts(("真珠", 974, 421), ("調查", 974, 467)), ["調查"])


class Stages(Real):
    """歷戰餘響一列 150 高，「進入」在名稱下面 75；凝滯虛影一列 103 高，只差 16。"""
    BOSSES = [("蛀星的舊魘", 781, 196), ("30", 1235, 212), ("進入", 1251, 271), ("寒潮的落幕", 781, 346), ("進入", 1251, 420), ("毀滅的開端", 781, 496), ("進入", 1250, 572)]
    SHADES = [("殘灰之形", 753, 267), ("進入", 1231, 283), ("嗔怒之形", 754, 370), ("進入", 1232, 385), ("燔灼之形", 753, 472), ("進入", 1232, 486)]

    def entered(self, labels, want, echo=False):
        self.body.tap.reset_mock()
        self.body.look.return_value = self.view(*labels)
        self.body.button = lambda view, words, low=.6: self.body.tap.called and "挑戰"
        self.chores._enter([want], echo=echo)
        hit = self.body.tap.call_args.args[0]
        return hit.x, hit.y

    def test_each_row_opens_its_own_stage(self):
        for name, y in (("蛀星的舊魘", 271), ("寒潮的落幕", 420), ("毀滅的開端", 572)):
            self.assertEqual(self.entered(self.BOSSES, name, echo=True), (1251 if y < 500 else 1250, y))
        for name, spot in (("殘灰之形", (1231, 283)), ("嗔怒之形", (1232, 385)), ("燔灼之形", (1232, 486))):
            self.assertEqual(self.entered(self.SHADES, name), spot)

    def test_name_without_its_own_button_never_uses_the_row_above(self):
        """最下面一列只露出名稱：上一列的「進入」不能按。"""
        labels = self.BOSSES[:3] + [("寒潮的落幕", 781, 346)]
        self.body.look.return_value = self.view(*labels)
        with self.assertRaises(Stuck):
            self.chores._enter(["寒潮的落幕"], echo=True)
        self.body.tap.assert_not_called()

    def test_one_wrong_character_is_accepted_only_when_it_is_the_closest(self):
        self.chores.places = ("蛀星的旧魇", "不死的神实", "冰酿之形", "冰棱之形", "燔灼之形")
        for read in ("蛀星的舊壓", "蛀星的舊魔"):
            self.assertEqual(self.entered([(read, 781, 196), ("進入", 1251, 271)], "蛀星的舊魘", echo=True), (1251, 271))
        self.assertTrue(self.chores._is_place("燔约之形", ["燔灼之形"]))
        self.assertFalse(self.chores._is_place("冰棱之形", ["冰酿之形"]))
        self.assertFalse(self.chores._is_place("冰糖之形", ["冰酿之形"]))           # 兩個一樣像，不猜
        self.chores.places = ()
        self.assertFalse(self.chores._is_place("燔约之形", ["燔灼之形"]))


class Daily(Real):
    NUMBERS = [("100", 536, 223), ("200", 721, 223), ("300", 905, 223), ("400", 1090, 223), ("500", 1273, 223)]

    def test_gift_boxes_are_found_above_their_numbers(self):
        view = self.view(*self.NUMBERS)
        self.assertEqual([self.chores._gift(view, i) for i in range(1, 6)], [(x, 188.0) for _, x, _ in self.NUMBERS])
        two = self.view(self.NUMBERS[1], self.NUMBERS[4], ("300", 905, 490))        # 只認出兩個，其他的用間隔算；卡片上的「+300」不是
        for i, (_, x, _) in enumerate(self.NUMBERS, 1):
            self.assertAlmostEqual(self.chores._gift(two, i)[0], x, delta=3)

    def test_pass_title_in_every_misreading(self):
        for title in ("無名勳禮", "無名動禮", "無名勵禮", "无名勋礼"):
            self.assertTrue(PASS.match(title.replace("無", "无").replace("禮", "礼").replace("動", "动").replace("勵", "励").replace("勳", "勋")), title)
        self.assertFalse(PASS.match("无名客的荣勋"))
        self.assertFalse(MAILBOX.match("无名勋礼"))


class Memory(Real):
    """點了「忘卻之庭」，右邊是「回憶」的清單：每一座有名稱、進度和自己的「傳送」。"""
    ROWS = [("忘卻之庭", 332, 296), ("虛構敘事", 332, 395), ("回憶", 783, 223), ("永屹之城遺秘", 817, 394), ("進度", 812, 436), ("10/15", 1090, 436), ("傅送", 1225, 455),
            ("星數", 813, 468), ("*30/45", 1080, 468), ("天艟求仙迷航錄", 828, 572), ("進度", 814, 614), ("0/6", 1101, 613), ("傳送", 1226, 632), ("星數", 814, 646), ("*0/18", 1085, 645)]

    def open(self, rows, skip=()):
        self.body.tap.reset_mock()
        view = self.view(*rows)
        self.chores.guide = Mock(return_value=view)
        self.body.look.return_value = view
        self.chores._tower_entry = lambda v, mode: (rows and Text("忘卻之庭", 280, 284, 384, 308), False, None)
        return self.chores._open_memory(skip), [(round(c.args[0].x), round(c.args[0].y)) for c in self.body.tap.call_args_list]

    def test_the_fifteen_floors_come_first(self):
        self.assertEqual(self.open(self.ROWS), ("永屹之城遗秘", [(332, 296), (1225, 455)]))
        self.assertEqual(self.open(self.ROWS, ["永屹之城遗秘"]), ("天艟求仙迷航录", [(332, 296), (1226, 632)]))

    def test_finished_ones_are_not_entered(self):
        rows = [("15/15", *t[1:]) if t[0] == "10/15" else t for t in self.ROWS]
        self.assertEqual(self.open(rows)[0], "天艟求仙迷航录")
        rows = [("6/6", *t[1:]) if t[0] == "0/6" else t for t in rows]
        self.assertEqual(self.open(rows), (None, [(332, 296)]))

    def test_empty_team_is_filled_four_in_a_row_for_both_halves(self):
        self.view()
        self.chores._fill()
        spots = [tuple(round(v) for v in c.args[0]) for c in self.body.aim.call_args_list]
        self.assertEqual(spots, [(144, 202), (256, 202), (368, 202), (480, 202), (1116, 561), (144, 334), (256, 334), (368, 334), (480, 334)])

    def test_floors_on_the_curve(self):
        view = self.view(("05", 1412, 257), ("未解鎖", 1411, 293), ("04", 1226, 321), ("02", 827, 336), ("未解鎖", 827, 371), ("01", 704, 448), ("03", 1033, 460))
        view.image = np.zeros((720, 1560, 3), np.uint8)
        self.assertEqual(sorted(n for n, _, _ in Tower._levels(view)), [1, 2, 3, 4, 5])
        self.assertEqual(MEMORY, "回憶")


if __name__ == "__main__":
    unittest.main()

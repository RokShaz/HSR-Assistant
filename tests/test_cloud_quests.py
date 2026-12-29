"""以自製文字框測試任務選取、追蹤與火牆，不含遊戲素材。"""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from bot.body import Stuck, PlayerDecision
from test_video_recovery import Session, screen
from bot.layout import Touch
from bot.ocr import Text
from bot.quest import Blocked, Quests, Tracker
from bot.riddles import riddle
from bot.words import fold


def seen(title, goal):
    return Tracker(fold(title), fold(goal), "", title, (fold(goal),), fold(goal))


class CloudQuests(unittest.TestCase):
    def setUp(self):
        self.q = Quests(Mock())
        self.q.kind = "side"
        self.q.nonmain = True
        self.q.name = "庸人自擾"
        self.frame = Mock(w=1280, layout=Touch())
        self.frame.ink.return_value = (255, 255, 255)

    def rows(self, heading):
        self.frame.texts = [Text(heading, 142, 90, 252, 110),
                            Text("庸人自擾", 180, 182, 280, 208)]
        return [kind for kind, text in self.q._rows(self.frame) if text.text == "庸人自擾"]

    def test_scope(self):
        for heading in ("開拓續聞", "开拓续闻", "冒險任務", "同行任务"):
            self.assertEqual(self.rows(heading), ["side"])
        for heading in ("開拓任務", "开拓任务", "主線", "開拓編聞", "每日任務", "未知"):
            self.assertNotIn("side", self.rows(heading))
        self.q.nonmain = False
        self.assertEqual(self.rows("開拓續聞"), ["main"])

    def test_detail_still_shows_main_or_missing(self):
        self.q.body.button.return_value = Mock(x=950)
        self.q.body.look.return_value = self.frame
        for title in ("行過流雲，身入魔陰", ""):
            self.frame.texts = [Text(title, 550, 104, 900, 140)]
            self.assertIsNone(self.q._pick(Text("庸人自擾", 180, 182, 280, 208)))
            self.assertIn(fold("庸人自擾"), self.q.skipped)
            self.q.skipped.clear()

    def test_stale_detail_even_if_button_is_unchanged(self):
        self.frame.texts = [Text("行過流雲，身入魔陰", 550, 104, 900, 140)]
        with self.assertRaises(Blocked):
            self.q._track_tap(self.frame, Text("開始追蹤", 880, 640, 980, 680))
        self.q.body.tap.assert_not_called()

    def test_never_resume_from_colour_alone(self):
        with self.assertRaises(Stuck):
            self.q._stay("side", "無法開啟")
        self.q.body.hands.release.assert_called_once()

    def test_auto_switch_with_old_marker(self):
        q = self.q
        q.goal, q.spot, q.checked = "前往", (350, 120), float("inf")
        q._tracker = Mock(return_value=seen("行過流雲，身入魔陰", "前往"))
        self.assertTrue(q._world(self.frame))
        self.frame.marker.assert_not_called()
        self.assertTrue(q.pending)
        q.body.hands.release.assert_called()

    def test_second_frame_changed(self):
        q = self.q
        q.goal = "询问"
        q._tracker = Mock(side_effect=[seen(q.name, "前往"), seen("主線", "前往")])
        self.assertTrue(q._read_goal(self.frame))
        self.assertEqual(q.goal, "询问")
        self.assertTrue(q.pending)

    def test_stage_alias_is_scoped(self):
        for goal in ("追蹤逃逸的冥火", "捕捉逃逸的冥火"):
            self.assertTrue(self.q._identity(seen("逃逸冥火", goal)))
        self.assertFalse(self.q._identity(seen("逃逸冥火", "前往")))
        self.assertFalse(self.q._identity(seen(self.q.name, "")))
        self.q.name = "別的任務"
        self.assertFalse(self.q._identity(seen("逃逸冥火", "追蹤逃逸的冥火")))

    def test_fire_wall_rechecks_and_drops_old_route(self):
        q = self.q
        q.title, q.goal = fold("逃逸冥火"), fold("追蹤逃逸的冥火")
        q.spot, q.meters, q.where = (300, 180), 49, ("map", 1)
        q.guide = Mock()
        prompt = Text("觸摸火牆", 812, 400, 910, 425)
        q.body.same.return_value = False
        self.assertTrue(q._open_way([prompt], self.frame))
        q.body.hands.interact.assert_not_called()
        q.body.same.return_value = True
        self.assertTrue(q._open_way([prompt], self.frame))
        self.assertIsNone(q.where)
        self.assertIsNone(q.spot)
        self.assertEqual((q.arrived, q.meters), (0, 0))
        q.guide.forget.assert_called_once()
        self.assertFalse(q._use(prompt, on=self.frame))
        q.body.hands.interact.assert_called_once()

    def test_hints(self):
        for goal, hint in (("追踪逃逸的冥火", "中央柱"), ("捕捉逃逸的冥火", "定錨"),
                           ("裂界征兆", "四隻"), ("大矿区铁道之夜", "道岔"),
                           ("祖輩的鑽頭", "加熱器"), ("宇宙家装指南", "排班表")):
            self.assertIn(hint, riddle(goal))


class NonmainDialogs(Session):
    def setUp(self):
        super().setUp()
        self.respond.nonmain = True

    def popup(self, line):
        return screen(("是否跳過目前段落對話？", 780, 180), ("劇情梗概", 780, 220),
                      (line, 780, 300), ("取消", 605, 549), ("確認", 955, 549))

    def test_choice_warning_has_priority_over_skip(self):
        for warning in ("此對話有對後續劇情產生影響的選擇", "将采用默认选择", "任務將永久消失"):
            with self.assertRaises(PlayerDecision):
                self.respond.step(self.popup(warning))
            self.body.tap.assert_not_called()

    def test_changed_dialog_is_not_confirmed(self):
        self.body.same.return_value = False
        self.respond.step(self.popup("已成功營救"))
        self.body.tap.assert_not_called()
        self.body.same.return_value = True
        self.respond.step(self.popup("已成功營救"))
        self.assertEqual(self.actions(), ["確認"])

    def test_challenge_result_requires_current_exit_button(self):
        view = screen(("挑戰成功", 780, 165), ("退出關卡", 780, 600))
        self.body.same.return_value = False
        self.assertEqual(self.respond.step(view), "loading")
        self.body.tap.assert_not_called()
        self.body.same.return_value = True
        self.assertEqual(self.respond.step(view), "stage")
        self.assertEqual(self.actions(), ["退出關卡"])

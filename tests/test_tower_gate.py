"""合成文字和假觸控。驗證未開放、辨識失敗、已通關是不同結果。"""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import core
from phone_engine import PhoneEngine
from bot.body import Body, Stuck
from bot.chores import Chores
from bot.layout import Touch
from bot.ocr import Text
from bot.view import View
import numpy as np


def screen(*labels):
    v = View(np.zeros((720, 1280, 3), dtype=np.uint8), Touch(1280), None)
    v.texts = [Text(word, x, y, x + 80, y + 24) for word, x, y in labels]
    return v


def lit(*labels):
    """有明有暗的一般頁面：全黑或整片同一個顏色會被當成讀取中。"""
    v = screen(*labels)
    v.image[:, :640], v.image[:, 640:] = 60, 150
    return v


def guide(*labels):
    return screen(("逐光撿金", 110, 31), ("忘卻之庭", 170, 210),
                  ("虛構敘事", 170, 310), ("末日幻影", 170, 410), *labels)


class TowerGateTests(unittest.TestCase):
    def setUp(self):
        self.body = Mock()
        self.body.tap.return_value = True
        self.chores = Chores(self.body)
        self.chores.home = Mock()
        self.chores.guide = Mock(return_value=guide())
        self.chores._list = Mock(return_value=False)

    def test_prerequisite_blocks_transport_even_with_a_matching_banner(self):
        self.chores.guide.return_value = guide(("混沌回憶·新一期", 650, 200),
                                              ("完成指定關卡解鎖混沌回憶", 600, 480), ("傳送", 980, 590))
        self.assertIsNone(self.chores.challenge("moc", []))
        self.body.tap.assert_not_called()
        self.chores._list.assert_not_called()

    def test_only_the_target_row_can_block_the_entry(self):
        page = guide(("尚未解鎖", 170, 349), ("混沌回忆", 690, 236), ("传送", 870, 620))
        self.chores.guide.return_value = self.body.look.return_value = page
        self.assertIsNone(self.chores.challenge("pf", []))
        self.body.tap.assert_not_called()
        self.assertEqual(self.chores.challenge("moc", []), 0)
        self.assertEqual([c.args[0].text for c in self.body.tap.call_args_list], ["忘卻之庭", "传送"])

    def fighting(self, won=True):
        c, left = self.chores, [1, 2, 3]
        c._list, c._launch, c._stage, c._prizes = Mock(return_value=True), Mock(return_value=True), Mock(return_value=won), Mock()
        c._pick = lambda tried, title: next(((n, f"第 {n} 關") for n in left if tried.get(n, 0) < 2), None)
        return c

    def test_a_quest_only_needs_one_stage(self):
        """支線「完成一場末日幻影挑戰」：過一關就回來；平常照樣一直往上打。"""
        c = self.fighting()
        c._open_tower = Mock(return_value=True)
        world = screen()
        world.map = object()
        self.body.look.return_value = world
        self.assertEqual(c.stage("as", [], lambda view: []), 1)
        c._launch.assert_called_once()
        c._prizes.assert_called_once()
        c.home.assert_called_once()
        self.assertEqual(c.challenge("as", []), 3)
        c = self.fighting(False)                                     # 打不過：兩次就停
        self.assertEqual(c.stage("as", [], lambda view: []), 0)
        self.assertEqual(c._launch.call_count, 2)
        c._open_tower.return_value = False
        self.assertIsNone(c.stage("as", [], lambda view: []))

    def test_the_guide_is_still_locked_during_the_quest(self):
        """任務做完才會在指南解鎖：從旁邊的入口進去，或是對話之後已經在那一頁。"""
        c, door = self.fighting(), Text("末日幻影", 978, 200, 1075, 224)
        c._open_tower = Mock(return_value=False)
        world = screen()
        world.map = object()
        self.body.look.return_value = world
        self.assertEqual(c.stage("as", [], lambda view: [Text("神秘的人偶", 978, 160, 1075, 184), door]), 1)
        self.body.hands.interact.assert_called_once_with(door, self.body)
        self.body.look.return_value = screen(("末日幻影", 110, 31))
        self.assertEqual(c.stage("as", [], lambda view: self.fail("不在大世界，沒有東西可以互動")), 1)
        c._open_tower.assert_not_called()

    def test_locked_after_selection_wont_open_a_prerequisite_quest(self):
        self.body.look.return_value = guide(("完成任務解鎖", 610, 350), ("末日幻影", 850, 350), ("前往任務", 810, 510))
        self.assertIsNone(self.chores.challenge("as", []))
        self.assertEqual(self.body.tap.call_count, 1)

    def test_unconfirmed_or_ambiguous_does_not_tap_transport(self):
        for page in (guide(("傳送", 800, 590)),
                     guide(("末日幻影", 695, 205), ("傳送", 800, 590)),
                     guide(("混沌回憶", 695, 205), ("傳送", 800, 590), ("進入", 880, 640)),
                     screen(("忘卻之庭", 170, 210), ("混沌回憶", 690, 220), ("前往", 800, 610))):
            with self.subTest(page=page):
                self.body.reset_mock()
                self.body.look.return_value = page
                with self.assertRaises(Stuck):
                    self.chores.challenge("moc", [])
                self.assertEqual(self.body.tap.call_count, 1)
                self.assertLessEqual(self.body.look.call_count, 6)

    def test_failed_selection_does_not_use_old_detail_panel(self):
        self.body.tap.return_value = False
        with self.assertRaises(Stuck):
            self.chores.challenge("as", [])
        self.body.look.assert_not_called()

    def test_regular_memory_is_not_a_chaos_stage(self):
        self.body.look.return_value = screen(("忘卻之庭", 100, 10), ("回憶", 100, 36), ("01", 380, 305))
        with self.assertRaises(Stuck):
            self.chores._pick({}, "混沌回憶")
        self.body.tap.assert_not_called()
        self.body.drag.assert_not_called()

    def test_locked_level_is_not_picked(self):
        self.body.look.return_value = screen(("混沌回憶", 100, 35), ("01", 380, 305),
                                            ("未解鎖", 380, 344), ("02", 640, 305))
        self.assertEqual(self.chores._pick({}, "混沌回憶")[0], 2)

    def start_level(self, *pages):
        """已經在關卡列表、點了第 1 關之後，依序看到這些頁面。"""
        self.chores._open_tower = Mock(return_value=True)
        self.chores._list.return_value = True
        self.chores._pick = Mock(return_value=(1, "spot"))
        self.chores._lineup = Mock()
        self.body.button.side_effect = lambda view, words, lower=.35: Body.button(None, view, words, lower)
        self.body.look.side_effect = list(pages)

    def test_player_changed_screen_while_arranging_team(self):
        self.start_level(lit(("「混沌回憶」", 1080, 650)), lit(("其他", 200, 300)))
        with self.assertRaisesRegex(Stuck, "編隊畫面已改變"):
            self.chores.challenge("moc", [])
        self.chores._lineup.assert_called_once()
        self.body.tap.assert_called_once_with("spot")

    def test_start_button_carries_the_name_of_the_mode(self):
        """開始按鈕現在寫的是玩法的名字；左上角的標題也一樣，不能去點標題。"""
        for label in ("「混沌回憶」", "「回憶」", "進入故事"):
            with self.subTest(label=label):
                page = lit(("混沌回憶", 100, 36), (label, 1080, 650))
                self.assertEqual(Chores._start_button(page).text, label)
        self.assertIsNone(Chores._start_button(lit(("混沌回憶", 100, 36), ("回憶", 60, 650))))

    def test_apocalyptic_walks_through_boss_page_team_page_and_warning(self):
        pages = [lit(("前往挑戰", 600, 560)), lit(("前往挑戰", 600, 560)), lit(("首領資訊", 60, 30), ("下一步", 1080, 650)),
                 lit(("角色列表", 60, 90), ("確認", 1080, 650)), lit(("將清空當前挑戰隊伍和對應節點積分", 420, 330), ("取消", 420, 540), ("確認", 760, 540)), screen(), lit(("剩餘輪次", 60, 130))]      # 讀取中的黑畫面還不算進去了
        self.start_level(*pages)
        self.chores._stage = Mock(side_effect=Stuck("到這裡就好"))
        self.body.confirm.side_effect = lambda view: None
        with self.assertRaisesRegex(Stuck, "到這裡就好"):
            self.chores.challenge("as", [])
        self.assertEqual([getattr(c.args[0], "text", c.args[0]) for c in self.body.tap.call_args_list], ["spot", "前往挑戰", "下一步", "確認"])
        self.body.confirm.assert_called_once()
        self.chores._lineup.assert_called_once()


    def test_arena_without_a_minimap_is_recognised(self):
        """高難的場地沒有小地圖：看左上角的剩餘輪次，或右邊四個人的名字。編隊頁、說明不算。"""
        team = [(name, 1150, 160 + i * 70) for i, name in enumerate(("流螢", "阮•梅", "加拉赫", "忘歸人"))]
        self.assertTrue(self.chores._afield(lit(("剩餘輪次", 60, 130))))
        self.assertTrue(self.chores._afield(lit(*team)))
        self.assertFalse(self.chores._afield(lit(*team, ("點選空白處關閉", 560, 660))))
        self.assertFalse(self.chores._afield(lit(("節點一", 900, 200), ("「混沌回憶」", 1080, 650))))
        self.assertFalse(self.chores._afield(screen(*team)))


class TowerProgressTests(unittest.TestCase):
    def setUp(self):
        self.e = PhoneEngine.__new__(PhoneEngine)
        self.e.guide = {"characters": {}}
        self.e.state = {}
        self.e.plan = {"ready": {"moc": True, "pf": True, "as": True}}
        self.e.save_state = Mock()
        self.e.say = Mock()
        self.e._report = Mock()
        self.e._hands = Mock()
        self.pilot = Mock()
        self.pilot.chores.memory.return_value = None      # 混沌回憶已經解鎖，「回憶」不用打
        self.e._enter = Mock(return_value=self.pilot)
        self.e.replan = Mock()

    def test_skips_do_not_count_as_clears_or_stop_the_next_task(self):
        job = core.Job("all", "測試", ["準備遊戲", "規劃隊伍與體力", "混沌回憶", "虛構敘事", "末日幻影"])
        self.pilot.chores.challenge.side_effect = [None, 0, 1]
        self.e._do_all(job)
        self.assertEqual([s["state"] for s in job.steps[2:]], ["skipped", "skipped", "success"])
        self.assertEqual(set(self.e.state["tower"]), {"memory", "as"})
        self.assertEqual(self.e.state["tower"]["memory"], {"open": True})
        self.e._report.assert_not_called()
        self.assertIn("尚未解鎖", job.hints[0])
        self.assertIn("沒有新通關", job.hints[1])

    def test_zero_clears_preserve_existing_record_and_allow_retry(self):
        old = {"week": "old", "strength": .1}
        self.e.state = {"tower": {"moc": old, "memory": {"open": True}}}
        job = core.Job("all", "測試", ["混沌回憶"])
        self.pilot.chores.challenge.side_effect = [0, 1]
        self.e._tower(job, self.pilot, "moc")
        self.e.save_state.assert_not_called()
        self.assertIs(self.e.state["tower"]["moc"], old)
        self.e._tower(job, self.pilot, "moc")
        self.assertEqual(self.pilot.chores.challenge.call_count, 2)
        self.e.save_state.assert_called_once()

    def test_single_lock_keeps_reason(self):
        job = core.Job("pf", "測試", ["準備遊戲", "虛構敘事"])
        self.pilot.chores.challenge.return_value = None
        self.e._do_single(job)
        self.assertEqual(job.steps[-1]["state"], "skipped")
        self.e.save_state.assert_not_called()

    def test_resume_preserves_skipped_steps(self):
        import threading
        self.e.lock, self.e.job, self.e.log = threading.RLock(), None, []
        record = {"task": "all", "steps": [{"name": n, "state": s} for n, s in
                  [("準備遊戲", "success"), ("規劃隊伍與體力", "success"), ("混沌回憶", "skipped"), ("虛構敘事", "waiting")]],
                  "beat": 1, "tries": 1}
        if hasattr(self.e, "_resume_record"):
            record = self.e._resume_record(record)
            self.assertIsNotNone(record)
        with patch("core.threading.Thread"):
            job = self.e.start("all", again=record)
        self.pilot.chores.challenge.return_value = 1
        self.e._do_all(job)
        self.pilot.chores.challenge.assert_called_once_with("pf", [])
        self.assertEqual(job.steps[2]["state"], "skipped")


class MemoryTests(TowerProgressTests):
    """混沌回憶還沒解鎖：先打「回憶」。"""

    def run_all(self, cleared, opened=False):
        self.pilot.chores.memory.return_value, self.pilot.chores.opened = cleared, opened
        self.pilot.chores.challenge.side_effect = None
        self.pilot.chores.challenge.return_value = 2
        self.pilot.chores.memory.reset_mock()
        self.pilot.chores.challenge.reset_mock()
        job = core.Job("all", "測試", ["準備遊戲", "規劃隊伍與體力", "混沌回憶"])
        self.e._do_all(job)
        return job

    def test_progress_counts_but_the_locked_mode_is_not_opened(self):
        job = self.run_all(3)
        self.assertEqual(job.steps[-1]["state"], "success")
        self.assertIn("過了 3 關", "".join(job.hints))
        self.pilot.chores.challenge.assert_not_called()
        self.assertNotIn("open", self.e.state["tower"]["memory"])

    def test_clearing_the_last_stage_goes_straight_on(self):
        job = self.run_all(5, opened=True)
        self.assertEqual(job.steps[-1]["state"], "success")
        self.pilot.chores.challenge.assert_called_once()
        self.run_all(0)
        self.pilot.chores.memory.assert_not_called()       # 解鎖過就不用再看

    def test_too_hard_is_not_repeated_until_stronger(self):
        job = self.run_all(0)
        self.assertEqual(job.steps[-1]["state"], "skipped")
        self.assertIn("等隊伍變強", "".join(job.hints))
        self.run_all(0)
        self.pilot.chores.memory.assert_not_called()
        self.e.plan["teams"] = {"moc": [{"members": [], "ready": .5}, {"members": [], "ready": .6}]}
        self.run_all(1)
        self.pilot.chores.memory.assert_called_once()

    def test_weak_teams_do_not_even_look(self):
        self.e.plan["ready"]["moc"] = False
        job = self.run_all(3)
        self.assertEqual(job.steps[-1]["state"], "skipped")
        self.pilot.chores.memory.assert_not_called()


class StageForAQuest(unittest.TestCase):
    def test_uses_the_planned_teams_and_says_why_not(self):
        from bot.quest import Blocked, Later
        engine, pilot = Mock(), Mock()
        engine._teams.return_value = ([["流螢", "阮•梅"], ["黃泉", "椒丘"]], 1)
        pilot.chores.stage.return_value = 1
        self.assertFalse(PhoneEngine._stage(engine, pilot, "as"))
        pilot.chores.stage.assert_called_once_with("as", [["流螢", "阮•梅"], ["黃泉", "椒丘"]], pilot.quests().prompts)
        for done, why in ((None, "還沒解鎖"), (0, "這次沒有打過")):
            pilot.chores.stage.return_value = done
            with self.assertRaises(Blocked) as stop:
                PhoneEngine._stage(engine, pilot, "as")
            self.assertIn(why, str(stop.exception))
            self.assertNotIsInstance(stop.exception, Later)          # 記成卡住，三天內不重打

    def test_teams_without_a_plan_are_empty(self):
        engine = Mock(plan=None, guide={"characters": {"1": {"tw": "流螢"}}})
        self.assertEqual(PhoneEngine._teams(engine, "as"), ([], 0))
        engine.plan = {"teams": {"as": [{"members": ["1"], "ready": 70}]}}
        self.assertEqual(PhoneEngine._teams(engine, "as"), ([["流螢"]], 70))


if __name__ == "__main__":
    unittest.main()

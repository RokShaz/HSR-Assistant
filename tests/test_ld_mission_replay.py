"""純文字盤面與任務清單，不啟動雷電、ADB 或模型。"""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import ld_quest
from bot import boards
from bot.layout import Touch
from bot.ocr import Text
from bot.quest import Quests


class MissionReplay(unittest.TestCase):
    def test_optical_path(self):
        board = dict(rows=["##E##", "...A.", ".....", "A.S.."],
                     walls=[[6, 11], [10, 11], [15, 16]], box=[0, 0, 500, 400])
        self.assertEqual(boards.trail_route(board),
                         (16, 11, 12, 13, 18, 19, 14, 9, 8, 10, 5, 6, 7, 2))
        self.assertEqual(boards.trail(boards.grid(board)), ([150, 350],))

    def test_portal_input_is_entrance(self):
        data = dict(rows=["SA#AE", "#####"], directions={"R": [40, 20]})
        self.assertEqual(boards.trail_route(data), (1, 4))
        self.assertEqual(boards.trail(data), ([40, 20],))
        self.assertIsNone(boards.trail(dict(data, walls=[[4, 3]])))

    def test_invalid_observations(self):
        for rows, walls in [(["SAE", "###"], []), (["SAE", "AA#"], []),
                            (["S.E", "###"], [[2, 3]]), (["S.E", "###"], [[0, 6]])]:
            with self.assertRaises(ValueError):
                boards.trail(dict(rows=rows, walls=walls, box=[0, 0, 60, 40]))

    def test_legacy_grid(self):
        self.assertEqual(boards.trail(boards.grid(dict(rows=["S.E", "###"],
                                                       box=[0, 0, 60, 40]))), ([30, 10],))

    def test_ledger_is_restrictive(self):
        q = Quests(Mock())
        self.assertFalse(q._passed("老礦頭的寶貝"))
        q.allowed_titles = ld_quest.pending_titles([
            "## 未完成", "- [ ] 人非草木·其三（進行中）", "- [ ] 老礦頭的寶貝",
            "- [X] 老礦頭的寶貝（完成）", "- [?] 其他", "- [ ] （備註）"])
        self.assertFalse(q._passed("人非草木 · 其三"))
        for title in ("人非草木·其二", "老礦頭的寶貝", "未完成", "其他", ""):
            self.assertTrue(q._passed(title))
        q.allowed_titles = set()
        self.assertTrue(q._passed("人非草木·其三"))

    def test_ledger_never_promotes_main_or_unknown(self):
        q = Quests(Mock())
        q.nonmain = True
        q.allowed_titles = ld_quest.pending_titles(["- [ ] 祖輩的鑽頭"])
        view = Mock(w=1280, layout=Touch())
        view.ink.return_value = (255, 255, 255)
        for heading, expected in [("開拓任務", []), ("未知", []), ("冒險任務", ["祖輩的鑽頭"])]:
            view.texts = [Text(heading, 142, 90, 252, 110),
                          Text("祖輩的鑽頭", 180, 182, 280, 208)]
            self.assertEqual([t.text for kind, t in q._rows(view)
                              if kind == "side" and not q._passed(t.text)], expected)

    def test_stop_before_initialization(self):
        with patch.object(sys, "argv", ["ld_quest.py", "nonmain"]), \
                patch.object(Path, "exists", return_value=True), \
                patch.object(ld_quest, "LDHands") as hands:
            ld_quest.main()
            hands.assert_not_called()

"""遊戲問「要用掉這些東西嗎」的視窗。句子是官方文字表上的。"""
import unittest
from unittest.mock import Mock

from test_video_recovery import Session, screen
from bot import words as W
from bot.grow import Grow
from bot.words import fold


def ask(text):
    return screen(("提示", 780, 260), (text, 780, 360), ("取消", 605, 549), ("確認", 955, 549))


class ConsumePrompts(Session):
    """升級時「自動置入」可能放進比較好的光錐，遊戲會寫出名字再問一次：不替玩家用掉。"""
    LOSE = "消耗光錐「於夜色中」，是否繼續？", "消耗遺器「過客的逢春木簪」、「過客的遊龍臂鞲」，是否繼續？"

    def test_story_flow_says_no(self):
        for text in self.LOSE:
            self.body.tap.reset_mock()
            self.assertEqual(self.respond.step(ask(text)), "refuse", text)
            self.assertEqual(self.actions(), ["取消"])

    def test_ordinary_questions_are_still_answered(self):
        for text in ("需切換至對應角色視角以繼續，是否切換？", "前情提要結束，是否立即前往指定地點開始任務？", "該角色已被任務佔用，是否取消任務追蹤，解除佔用？"):
            self.body.tap.reset_mock()
            self.assertEqual(self.respond.step(ask(text)), "confirm", text)
            self.assertEqual(self.actions(), ["確認"])

    def test_a_key_choice_is_mentioned_when_it_is_skipped(self):
        said = []
        self.body.run.say = said.append
        text = "目前段落對話中，存在對後續劇情產生影響的關鍵選擇，如跳過對話將採用系統預設的選擇，是否確定跳過？"
        self.assertEqual(self.respond.step(ask(text)), "confirm")
        self.assertEqual(self.actions(), ["確認"])
        self.assertTrue(any("遊戲預設" in line for line in said))

    def test_levelling_stops_and_leaves_it_to_the_player(self):
        grow = Grow.__new__(Grow)
        grow.body, grow._press = self.body, Mock()
        page = screen(("光錐強化", 180, 26), ("強化", 1200, 650))
        page.close = (1448, 38)
        self.body.look = Mock(side_effect=[page] + [ask(self.LOSE[0])] * 4)
        self.assertIn("留給你", grow._raise(W.ENHANCE))
        pressed = [getattr(c.args[0], "text", c.args[0]) for c in grow._press.call_args_list]
        self.assertEqual(pressed, ["強化", "取消"])                          # 沒有按確認，也沒有再按一次強化


if __name__ == "__main__":
    unittest.main()

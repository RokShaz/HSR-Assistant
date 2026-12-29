import unittest

from test_video_recovery import Session, screen
from bot.body import PlayerDecision

ASKS = ("前置任務未完成，是否要提前解鎖內容？", "前置任務條件未徹底完成，是否要提前解鎖內容？", "是否提前解鎖貨幣戰爭？",
        "提前解鎖挑戰歷戰餘響可能會影響劇情體驗，是否繼續？", "是否提前解鎖「智識」命途？")


def window(*lines):
    return screen(("提示", 780, 250), *[(text, 780, 320 + 34 * k) for k, text in enumerate(lines)], ("取消", 600, 480), ("確認", 960, 480))


class EarlyUnlock(Session):
    def test_it_is_cancelled_and_left_to_the_player(self):
        """以前在主線支線和活動裡都照一般的確認按下去。"""
        for event in (False, True):
            for ask in ASKS:
                with self.subTest(event=event, ask=ask):
                    self.setUp()
                    self.respond.event = event
                    with self.assertRaises(PlayerDecision) as stop:
                        self.respond.step(window(ask))
                    self.assertIn("提前解鎖", str(stop.exception))
                    self.assertEqual(self.actions(), ["取消"])

    def test_a_question_read_as_two_lines(self):
        with self.assertRaises(PlayerDecision):
            self.respond.step(window("前置任務未完成，是否要提前", "解鎖內容？"))
        self.assertEqual(self.actions(), ["取消"])

    def test_the_label_on_an_activity_page_is_not_a_question(self):
        """活動頁上寫著「可提前解鎖」、下面有一顆「開始」：沒有在問，不能把頁面關掉或停下來。"""
        for event in (False, True):
            with self.subTest(event=event):
                self.setUp()
                self.respond.event = event
                page = screen(("貨幣戰爭", 180, 26), ("可提前解鎖", 1100, 520), ("完成「雅利洛-Ⅵ」開拓任務後可提前解鎖", 1000, 560), ("開始", 1300, 650))
                page.close = (1448, 38)
                self.respond.step(page)
                self.assertNotIn("取消", self.actions())

    def test_other_questions_are_answered_as_before(self):
        self.assertEqual(self.respond.step(window("是否傳送至任務目標附近？")), "confirm")
        self.assertEqual(self.actions(), ["確認"])

    def test_a_notice_without_a_way_to_refuse_is_not_touched_by_this_rule(self):
        notice = screen(("已提前解鎖", 780, 340), ("確認", 780, 480))
        self.assertEqual(self.respond.step(notice), "confirm")


if __name__ == "__main__":
    unittest.main()

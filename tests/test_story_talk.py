"""支線的台詞會說到付款、儲值、支付密碼：那是劇情，不能停下來。寫著真錢標價的、有「確認／取消」的視窗照樣要擋。"""
import unittest

from test_video_recovery import Session, screen
from bot.body import PlayerDecision
from bot.ocr import Text
from bot.respond import Responder

LINES = [("請問一下，在這買東西能不用信用點付款嗎？", ("可以啊。", "不行。")), ("你的這件貨物是貨到付款的。", ("我知道了。", "可以拒收嗎？")),
         ("為了您的帳戶安全，小勤請你設定支付密碼。", ("好。", "一定要設嗎？")), ("哦，我懂了，是我儲值的錢還不夠？", ("不是這個意思。", "對。"))]


class Talking(Session):
    def setUp(self):
        super().setUp()
        self.quest = Responder(self.body)
        self.quest.event = False

    def talk(self, line, *options):
        v = screen((line, 780, 610))
        v.options = [(Text(text, 960, 388 + 60 * k, 1100, 412 + 60 * k), "talk") for k, text in enumerate(options)]
        v.texts += [text for text, _ in v.options]
        return v

    def test_lines_about_paying_do_not_stop_the_quest(self):
        for line, options in LINES:
            with self.subTest(line=line):
                self.body.tap.reset_mock()
                self.assertIn(self.quest.step(self.talk(line, *options)), ("choose", "confirm"))
                self.assertIn(self.actions()[0], options)

    def test_a_real_price_still_stops(self):
        for price in ("NT$330", "US$4.99", "¥30", "330台幣"):
            with self.subTest(price=price), self.assertRaises(PlayerDecision):
                self.quest.step(self.talk("要付款嗎？" + price, "好。", "再說吧。"))
        self.assertEqual(self.actions(), [])

    def test_a_plain_question_to_pay_now_is_never_answered(self):
        """沒有標價、選項也不是「確認／取消」：只要是在問現在要不要付款，就停下來，不替玩家答。"""
        for line in ("是否立即付款？", "星瓊不足，是否前往充值？", "要現在儲值嗎？現在就付款嗎？", "請確認付款。", "確定要付費嗎？",
                     "請問您願意付款嗎？", "要儲值嗎？", "需要為這個禮包付費嗎？", "現在可以結帳嗎？"):
            with self.subTest(line=line), self.assertRaises(PlayerDecision):
                self.quest.step(self.talk(line, "付吧。", "晚點再說。"))
        self.assertEqual(self.actions(), [])

    def test_the_shop_is_not_the_daily_supply(self):
        shop = screen(("推薦商店", 300, 120), ("常駐商店", 300, 200), ("列車補給憑證", 780, 400))
        self.assertNotEqual(self.quest.step(shop), "supply")
        shop.close = (1448, 37)
        self.assertEqual(self.quest.step(shop), "page")
        self.assertEqual(self.actions(), [])
        self.assertEqual(self.quest.step(screen(("列車補給憑證", 780, 200), ("點選領取今日補給", 780, 640))), "supply")

    def test_a_shop_without_a_visible_close_button_is_never_tapped(self):
        """商店的叉叉沒認到時，連看好幾張都一樣：不當成劇情去點，交給外面關掉。"""
        shop = screen(("推薦商店", 300, 120), ("常駐商店", 300, 200), ("列車補給憑證", 780, 400))
        self.assertEqual([self.quest.step(shop) for _ in range(4)], ["page"] * 4)
        self.assertEqual(self.actions(), [])
        talk = screen(("去商店。", 780, 610))                      # 台詞裡說到商店，還是劇情
        self.assertEqual(self.quest.step(talk), "scene")

    def test_windows_with_confirm_and_cancel_are_cancelled(self):
        v = self.talk("是否立即付款？")
        v.options = []
        v.texts += [Text("取消", 560, 634, 600, 660), Text("確認", 960, 634, 1000, 660)]
        self.assertEqual(self.quest.step(v), "refuse")
        self.assertEqual(self.actions(), ["取消"])

    def window(self, *lines):
        v = screen(*[(line, 780, 300 + 30 * k) for k, line in enumerate(lines)])
        v.texts += [Text("取消", 560, 458, 600, 482), Text("確認", 960, 458, 1000, 482)]
        return v

    def test_never_agrees_to_lose_quests_for_good(self):
        for lines in (("你的選擇會帶來不可逆的結果。任務將永久消失，", "並失去所有獎勵。確定要這樣做嗎？"), ("若繼續前進，以下任務會因故事發展而永久消失。",),
                      ("放棄以上任務", "若選擇放棄，任務獎勵將永久消失，且無法再獲得。"), ("提前解鎖會跳過前置世界的開拓任務，", "可能影響劇情理解")):
            with self.subTest(line=lines[0]):
                self.body.tap.reset_mock()
                with self.assertRaises(PlayerDecision):
                    self.quest.step(self.window(*lines))
                self.assertEqual(self.actions(), ["取消"])

    def test_someone_saying_it_will_vanish_is_only_a_story(self):
        self.assertEqual(self.quest.step(self.talk("如果失敗，這會帶來不可逆的結果。", "我明白。", "再想想。")), "choose")

    def test_does_not_throw_away_progress_but_lets_go_of_the_other_quest(self):
        self.assertEqual(self.quest.step(self.window("退出後將重置目前的任務進展，是否繼續？")), "refuse")
        self.assertEqual(self.actions(), ["取消"])
        self.body.tap.reset_mock()
        self.assertEqual(self.quest.step(self.window("切換追蹤中的任務將會更改任務相關角色的佔用狀態。", "確定要切換追蹤嗎？")), "confirm")
        self.assertEqual(self.actions(), ["確認"])

    def test_events_are_as_strict_as_before(self):
        self.quest.event = True
        with self.assertRaises(PlayerDecision):
            self.quest.step(self.talk(*[LINES[0][0], *LINES[0][1]]))


if __name__ == "__main__":
    unittest.main()

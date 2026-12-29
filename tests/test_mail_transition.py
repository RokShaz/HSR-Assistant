"""信箱入口：清楚區分手機選單、讀取、錯頁、未知確認和真正信箱。"""
import unittest
from unittest.mock import Mock

from test_daily_results import screen, page, gold, receipt
from test_menu_transition import world, menu
from bot.body import PlayerDecision, Stuck
from bot.chores import Chores
from bot.layout import Touch
import numpy as np


class MailTransition(unittest.TestCase):
    def setUp(self):
        self.body = Mock()
        self.body.layout = Touch(1280)
        self.body.tap.return_value = self.body.aim.return_value = True
        self.body.hands.open.return_value = True
        self.chores = Chores(self.body)
        self.chores.home = Mock()
        self.chores.clear = Mock()

    def frames(self, *views):
        it = iter(views)
        self.body.look.side_effect = lambda *a: next(it, views[-1])

        def until(test, seconds):
            for _ in range(5):
                if value := test(self.body.look()):
                    return value
            return None
        self.body.until.side_effect = until

    def test_world_modal_prevents_menu_open_and_mail_icon(self):
        self.frames(world(("確認", 550, 490)), menu(), page("信箱"))
        with self.assertRaises(PlayerDecision):
            self.chores._mail()
        self.body.tap.assert_not_called()
        self.body.aim.assert_not_called()
        self.body.hands.open.assert_not_called()

    def test_wrong_page_after_open_not_used_as_menu(self):
        self.frames(world(), page("商店", "全部領取"))
        with self.assertRaises(Stuck):
            self.chores._mail()
        self.body.tap.assert_called_once_with(world().layout.at("menu"), strict=True, expect=False)
        self.body.aim.assert_not_called()
        self.chores.clear.assert_not_called()

    def test_late_menu_payment_blocks_mail_icon(self):
        self.frames(world(), menu(("NT$330", 600, 380), ("確認", 580, 490)), page("信箱"))
        with self.assertRaises(PlayerDecision):
            self.chores._mail()
        self.assertEqual(self.body.tap.call_count, 1)
        self.body.aim.assert_not_called()

    def test_unsent_mail_icon_never_reaches_claim(self):
        self.body.tap.side_effect = [True, False]
        self.frames(world(), menu(), gold(page("信箱", "全部領取")), receipt())
        with self.assertRaises(Stuck):
            self.chores._mail()
        self.assertEqual(self.body.tap.call_count, 2)
        self.chores.clear.assert_not_called()

    def test_waits_for_new_menu_and_uses_its_wide_layout(self):
        dim = menu()
        dim.dim = True
        fresh = screen(("好友", 960, 310), ("合成", 1120, 310))
        fresh.image = np.zeros((720, 1560, 3), dtype=np.uint8)
        fresh.w = 1560
        fresh.layout = Touch(1560)
        fresh.layout.fix(64)
        self.frames(world(), dim, fresh, page("信箱"))
        self.assertEqual(self.chores._mail(), "未見全部領取按鈕")
        self.assertEqual(self.body.tap.call_count, 2)
        self.body.tap.assert_called_with((fresh.layout._x("R", 1237), 227 * fresh.layout.unit), strict=True, expect=False)
        self.body.aim.assert_not_called()

    def test_mailbox_confirmed_receipt_full_flow(self):
        self.frames(world(), menu(), gold(page("信箱", "全部領取")), receipt())
        self.assertEqual(self.chores._mail(), "領完了")
        self.assertEqual(self.body.tap.call_count, 3)
        self.assertTrue(all(c.kwargs.get("strict") for c in self.body.tap.call_args_list))
        self.chores.clear.assert_called_once()

    def test_unknown_modal_after_opening_mail_stops_claim(self):
        self.frames(world(), menu(), page("信箱", "全部領取", "確認"))
        with self.assertRaises(PlayerDecision):
            self.chores._mail()
        self.assertEqual(self.body.tap.call_count, 2)
        self.chores.clear.assert_not_called()


if __name__ == "__main__":
    unittest.main()

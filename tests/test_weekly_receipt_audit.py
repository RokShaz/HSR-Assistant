from unittest import TestCase
from unittest.mock import Mock
from test_weekly_claim import page, home, prize, TAKE
from bot.body import PlayerDecision
from bot.weekly import Weekly


class ReceiptAudit(TestCase):
    def setUp(self):
        self.body = Mock()
        self.body.tap.return_value = True
        self.weekly = Weekly(Mock(body=self.body), Mock())
        self.weekly.enter = Mock()

    def actions(self):
        return [getattr(c.args[0], "text", c.args[0]) for c in self.body.tap.call_args_list]

    def test_unrelated_overlay_with_receipt_title_never_closes(self):
        overlay = page(("獲得物品", 780, 200), ("點選空白處關閉", 780, 660),
                       ("其他未辨識確認", 780, 320), ("確認", 950, 549), ("取消", 600, 549))
        self.body.look.side_effect = [home(), prize(TAKE)] + [overlay] * 8
        with self.assertRaises(PlayerDecision):
            self.weekly._claim()
        self.assertEqual(self.actions(), ["積分", "一鍵領取"])

    def test_return_from_unknown_page_must_not_act_on_ambiguous_receipt(self):
        overlay = page(("獲得物品", 780, 200), ("任意位置領取獎勵", 780, 660))
        world = page()
        world.map = object()
        world.close = None
        self.body.look.side_effect = [overlay, world]
        with self.assertRaises(PlayerDecision):
            self.weekly._return_from_claim()
        self.body.tap.assert_not_called()

    def test_unknown_receipt_not_proven_by_own_claim(self):
        overlay = page(("獲得物品", 780, 200), ("點選空白處關閉", 780, 660))
        world = page()
        world.map = object()
        world.close = None
        self.body.look.side_effect = [overlay, world]
        with self.assertRaises(PlayerDecision):
            self.weekly._return_from_claim()
        self.body.tap.assert_not_called()

    def test_interrupted_receipt_close_is_rechecked_before_retry(self):
        receipt = page(("獲得物品", 780, 200), ("點選空白處關閉", 780, 660))
        overlay = page(("獲得物品", 780, 200), ("點選空白處關閉", 780, 660),
                       ("要離開嗎", 780, 320), ("確認", 950, 549), ("取消", 600, 549))
        world = page()
        world.map = object()
        world.close = None
        self.weekly.receipt_pending = True
        self.body.look.side_effect = [receipt, receipt, world]
        self.body.tap.side_effect = [False, True]
        self.weekly._return_from_claim()
        self.assertEqual(self.actions(), ["blank", "blank"])

        self.body.tap.reset_mock()
        self.weekly.receipt_pending = True
        self.body.look.side_effect = [receipt, overlay]
        self.body.tap.side_effect = [False, True]
        with self.assertRaises(PlayerDecision):
            self.weekly._return_from_claim()
        self.assertEqual(self.actions(), ["blank"])

    def test_central_question_cannot_use_owned_receipt(self):
        question = ("是否要繼續？", 780, 320)
        receipt = page(("獲得物品", 780, 200), ("點選空白處關閉", 780, 660), question)
        self.body.look.side_effect = [home(), prize(TAKE), receipt, prize()]
        with self.assertRaises(PlayerDecision):
            self.weekly._claim()
        self.assertEqual(self.actions(), ["積分", "一鍵領取"])
        self.assertTrue(self.weekly.receipt_pending)

    def test_return_rejects_central_question_with_no_button(self):
        for kind in ("map", "receipt"):
            with self.subTest(kind=kind):
                question = ("是否要繼續？", 780, 320)
                if kind == "map":
                    blocked = page(question)
                    blocked.map, blocked.close = object(), None
                else:
                    blocked = page(("獲得物品", 780, 200), ("點選空白處關閉", 780, 660), question)
                world = page()
                world.map, world.close = object(), None
                self.body.tap.reset_mock()
                self.weekly.receipt_pending = True
                self.body.look.side_effect = [blocked, world]
                with self.assertRaises(PlayerDecision):
                    self.weekly._return_from_claim()
                self.assertTrue(self.weekly.receipt_pending)
                self.body.tap.assert_not_called()

    def test_world_peripheral_npc_question_is_not_a_central_modal(self):
        world = page(("要交談嗎？", 1390, 320))
        world.map, world.close = object(), None
        self.weekly.receipt_pending = True
        self.body.look.return_value = world
        self.weekly._return_from_claim()
        self.assertFalse(self.weekly.receipt_pending)
        self.body.tap.assert_not_called()

    def test_return_waits_for_clear_world_after_stale_map(self):
        for flag in ("dark", "dim"):
            with self.subTest(flag=flag):
                faded, clear = page(), page()
                faded.map, clear.map = object(), object()
                faded.close = clear.close = None
                setattr(faded, flag, True)
                self.weekly.receipt_pending = True
                self.body.look.reset_mock()
                self.body.look.side_effect = [faded, clear]
                self.weekly._return_from_claim()
                self.assertEqual(self.body.look.call_count, 2)
                self.assertFalse(self.weekly.receipt_pending)
                self.body.tap.assert_not_called()

    def test_return_never_accepts_stale_map_in_combat_or_dialogue(self):
        for flag in ("fighting", "more"):
            with self.subTest(flag=flag):
                blocked = page(("未知畫面", 780, 220))
                blocked.map, blocked.close = object(), None
                setattr(blocked, flag, True)
                self.weekly.receipt_pending = True
                self.body.look.side_effect = [blocked] * 45
                with self.assertRaises(PlayerDecision):
                    self.weekly._return_from_claim()
                self.assertTrue(self.weekly.receipt_pending)
                self.body.tap.assert_not_called()

    def test_return_must_not_report_success_for_persistent_faded_map(self):
        for flag in ("dark", "dim"):
            with self.subTest(flag=flag):
                faded = page()
                faded.map, faded.close = object(), None
                setattr(faded, flag, True)
                self.weekly.receipt_pending = True
                self.body.look.reset_mock()
                self.body.look.side_effect = [faded] * 45
                with self.assertRaises(PlayerDecision):
                    self.weekly._return_from_claim()
                self.assertEqual(self.body.look.call_count, 45)
                self.assertTrue(self.weekly.receipt_pending)
                self.body.tap.assert_not_called()

    def test_return_checks_late_payment_after_faded_map(self):
        for flag in ("dark", "dim"):
            with self.subTest(flag=flag):
                faded = page()
                faded.map, faded.close = object(), None
                setattr(faded, flag, True)
                unsafe = page(("NT$330", 780, 320))
                unsafe.map, unsafe.close = object(), None
                self.weekly.receipt_pending = True
                self.body.look.side_effect = [faded, unsafe]
                with self.assertRaises(PlayerDecision):
                    self.weekly._return_from_claim()
                self.assertTrue(self.weekly.receipt_pending)
                self.body.tap.assert_not_called()

    def test_reward_rows_that_resemble_dialogue_options_do_not_block_claiming(self):
        receipt, done = page(("獲得物品", 780, 200), ("點選空白處關閉", 780, 660)), prize()
        first = prize(TAKE)
        for view in (first, receipt, done):
            view.options = [(Mock(text="累積積分達到2400"), "go")]
        first.close = done.close = (1448, 38)
        self.body.look.side_effect = [home(), first, receipt, done]
        self.weekly._claim()
        self.assertEqual(self.actions(), ["積分", "一鍵領取", "blank"])

    def test_interrupted_claim_is_rechecked_and_tried_once_more(self):
        receipt, done = page(("獲得物品", 780, 200), ("點選空白處關閉", 780, 660)), prize()
        self.body.look.side_effect = [home(), prize(TAKE), prize(TAKE), receipt, done]
        self.body.tap.side_effect = [True, False, True, True]
        self.weekly._claim()
        self.assertEqual(self.actions(), ["積分", "一鍵領取", "一鍵領取", "blank"])

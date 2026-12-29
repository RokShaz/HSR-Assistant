"""領取積分：合成 OCR 畫面，不操作遊戲帳號。"""
import unittest
from unittest.mock import Mock

import numpy as np

from bot.body import PlayerDecision
from bot.layout import Touch
from bot.ocr import Text
from bot.view import View
from bot.weekly import Weekly, WeeklyClaimUnknown


def page(*labels):
    view = View(np.zeros((720, 1560, 3), np.uint8), Touch(1560), None)
    view.texts = [Text(t, x-20, y-10, x+20, y+10) for t, x, y in labels]
    view.map, view.dark, view.dim = None, False, False
    return view


def home(label="積分"):
    return page(("開始貨幣戰爭", 1150, 648), (label, 100, 640))


def prize(*labels):
    return page(("積分獎勵", 150, 36), *labels)


TAKE = ("一鍵領取", 780, 640)


class Claim(unittest.TestCase):
    def setUp(self):
        self.body = Mock()
        self.body.tap.return_value = True
        self.weekly = Weekly(Mock(body=self.body, run=Mock()), Mock())
        self.weekly.enter = Mock()

    def attempt(self, *views):
        self.body.look.side_effect = list(views) + [views[-1]] * 12
        self.weekly._claim()

    def actions(self):
        return [getattr(c.args[0], "text", c.args[0]) for c in self.body.tap.call_args_list]

    def test_wrong_page_never_claims(self):
        with self.assertRaises(PlayerDecision):
            self.attempt(home(), page(("其他獎勵", 150, 36), TAKE))
        self.assertEqual(self.actions(), ["積分"])

    def test_receipt_before_claim_never_closes(self):
        with self.assertRaises(PlayerDecision):
            self.attempt(home(), page(("獲得物品", 780, 140), ("空白處關閉", 780, 650)))
        self.assertEqual(self.actions(), ["積分"])

    def test_score_shop_label_not_entry(self):
        with self.assertRaisesRegex(WeeklyClaimUnknown, "積分入口"):
            self.attempt(home("積分商店"))
        self.assertEqual(self.actions(), [])

    def test_correct_synthetic_page_claims_once(self):
        self.attempt(home(), prize(TAKE), prize(("已領取", 1100, 262)))
        self.assertEqual(self.actions(), ["積分", "一鍵領取"])

    def test_stale_prize_in_combat_or_dialogue_never_claims_or_confirms(self):
        for flag in ("fighting", "more"):
            for label in (TAKE, ("已領取", 1100, 262)):
                with self.subTest(flag=flag, label=label):
                    self.body.tap.reset_mock()
                    blocked = prize(label)
                    setattr(blocked, flag, True)
                    with self.assertRaises(WeeklyClaimUnknown):
                        self.attempt(home(), blocked)
                    self.assertEqual(self.actions(), ["積分"])
                    self.assertFalse(self.weekly.receipt_pending)

    def test_prize_claim_waits_for_clear_frame(self):
        blocked, fresh = prize(TAKE), prize(TAKE)
        blocked.more = True
        self.attempt(home(), blocked, fresh, prize(("已領取", 1100, 262)))
        self.assertEqual(self.actions(), ["積分", "一鍵領取"])
        self.assertIs(self.body.tap.call_args_list[1].args[0], fresh.texts[1])

    def test_title_only_loading_does_not_count_as_already_claimed(self):
        self.attempt(home(), prize(), prize(TAKE), prize(("已領取", 1100, 262)))
        self.assertEqual(self.actions(), ["積分", "一鍵領取"])

    def test_title_only_without_any_result_keeps_the_claim_unverified(self):
        with self.assertRaises(WeeklyClaimUnknown):
            self.attempt(home(), prize())
        self.assertEqual(self.actions(), ["積分"])

    def test_unreadable_result_after_successful_tap_is_not_confirmed(self):
        with self.assertRaises(WeeklyClaimUnknown):
            self.attempt(home(), prize(TAKE), prize())
        self.assertEqual(self.actions(), ["積分", "一鍵領取"])

    def test_visible_claimed_status_with_no_available_button_is_complete(self):
        self.attempt(home(), prize(("已領取", 1100, 262)))
        self.assertEqual(self.actions(), ["積分"])

    def test_interrupted_score_entry_rechecks_home_before_retry(self):
        self.body.tap.side_effect = [False, True, True]
        self.attempt(home(), home(), prize(TAKE), prize(("已領取", 1100, 262)))
        self.assertEqual(self.actions(), ["積分", "積分", "一鍵領取"])

    def test_interrupted_entry_does_not_retry_through_new_modal(self):
        self.body.tap.side_effect = [False]
        blocked = page(("開始貨幣戰爭", 1150, 648), ("積分", 100, 640),
                       ("未知詢問", 780, 320), ("確認", 780, 490))
        with self.assertRaises(PlayerDecision):
            self.attempt(home(), blocked)
        self.assertEqual(self.actions(), ["積分"])

    def test_unowned_reward_overlay_on_home_stops_before_score_entry(self):
        for overlay in ((("獲得物品", 780, 170), ("點選空白處關閉", 780, 650)),
                        (("請選擇獎勵", 780, 100),)):
            with self.subTest(overlay=overlay):
                blocked = page(("開始貨幣戰爭", 1150, 648), ("積分", 100, 640), *overlay)
                self.body.tap.reset_mock()
                with self.assertRaises(PlayerDecision):
                    self.attempt(blocked, prize(TAKE))
                self.assertEqual(self.actions(), [])

    def test_reward_choice_over_prize_never_taps_background_claim(self):
        blocked = prize(TAKE, ("請選擇獎勵", 780, 100))
        with self.assertRaises(PlayerDecision):
            self.attempt(home(), blocked)
        self.assertEqual(self.actions(), ["積分"])

    def test_stale_claim_button_does_not_repeat(self):
        with self.assertRaises(PlayerDecision):
            self.attempt(home(), prize(TAKE))
        self.assertEqual(self.actions(), ["積分", "一鍵領取"])

    def test_cost_overlay_never_claims(self):
        with self.assertRaises(PlayerDecision):
            self.attempt(home(), prize(TAKE, ("消耗活動幣", 780, 300)))
        self.assertEqual(self.actions(), ["積分"])

    def test_explicit_fee_question_without_price_never_claims(self):
        with self.assertRaises(PlayerDecision):
            self.attempt(home(), prize(TAKE, ("需要為這個禮包付費嗎？", 780, 300)))
        self.assertEqual(self.actions(), ["積分"])

    def test_central_question_without_readable_buttons_blocks_home_prize_and_result(self):
        question = ("是否要繼續？", 780, 320)
        for frame, actions in (
            (page(("開始貨幣戰爭", 1150, 648), ("積分", 100, 640), question), []),
            (prize(TAKE, question), ["積分"]),
            (prize(("已領取", 1100, 262), question), ["積分"]),
        ):
            with self.subTest(actions=actions, labels=[t.text for t in frame.texts]):
                self.body.tap.reset_mock()
                views = (home(), frame) if actions else (frame,)
                with self.assertRaises(PlayerDecision):
                    self.attempt(*views)
                self.assertEqual(self.actions(), actions)
                self.assertFalse(self.weekly.receipt_pending)

    def test_duplicate_claim_never_taps(self):
        with self.assertRaises(PlayerDecision):
            self.attempt(home(), prize(TAKE, ("一鍵領取", 980, 640)))
        self.assertEqual(self.actions(), ["積分"])

    def test_verified_receipt_closes_once(self):
        self.attempt(home(), prize(TAKE),
                     page(("獲得物品", 780, 140), ("空白處關閉", 780, 650)),
                     prize())
        self.assertEqual(self.actions(), ["積分", "一鍵領取", "blank"])


if __name__ == "__main__":
    unittest.main()

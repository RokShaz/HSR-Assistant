import unittest
from unittest.mock import Mock

import numpy as np

from board_pieces import badge, stage
from test_video_recovery import Session, screen
from bot import clock
from bot.body import PlayerDecision, Stuck
from bot.deployment import Deployment, battling, finished, hero_choice, settlement
from bot.layout import Desk
from bot.market import Market
from bot.words import Words

NAMES = ["三月七（存護）", "雲璃", "白露", "托帕&帳帳", "鏡流", "景元", "刻律德菈", "知更鳥", "流螢", "大黑塔", "娜塔莎"]
CARDS = (386, 612, 838, 1063, 1287)            # 五張卡的中心；名字在左、價錢在右，高度約 236


def shop(*goods, gold=None, extra=()):
    """goods：(名字, 價錢) 或 None（已經買走的空格）；價錢黏在名字後面的寫成一個字串。"""
    labels = [("備戰階段", 431, 21), ("後台區域", 780, 385), ("出戰", 1430, 480), ("收起", 1333, 655)]
    for x, good in zip(CARDS, goods):
        if isinstance(good, str):
            labels.append((good, x - 40, 236))
        elif good:
            labels += [(good[0], x - 50, 236), (str(good[1]), x + 76, 236)]
    if gold is not None:
        labels.append((str(gold), 1355, 610))
    return screen(*labels, *extra)


class Shopping(Session):
    def setUp(self):
        super().setUp()
        self.market = Market(self.body, NAMES)

    def names(self, *goods, **k):
        return [(o.name, o.cost) for o in self.market.offers(shop(*goods, **k))]

    def test_reads_names_and_prices_from_the_recorded_row(self):
        self.assertEqual(self.names(("雲璃", 2), ("白露", 2), ("托帕&帳帳", 1), ("鏡流", 3), ("景元", 1)),
                         [("云璃", 2), ("白露", 2), ("托帕帐帐", 1), ("镜流", 3), ("景元", 1)])
        self.assertEqual(self.names("刻律德菈 1", "白露2", "知更鳥2", "流望 2", "大黑塔 2"),
                         [("刻律德菈", 1), ("白露", 2), ("知更鸟", 2), ("大黑塔", 2)])

    def test_one_card_left_counts_only_in_the_known_row(self):
        self.assertEqual(self.names(None, ("白露", 2), None, None, None), [])
        self.market.offers(shop(("雲璃", 2), ("白露", 2)))
        self.assertEqual(self.names(None, ("白露", 2), None, None, None), [("白露", 2)])
        lone = screen(("白露", 400, 480))             # 棋盤或羈絆清單上的名字，不在那一排
        self.assertEqual(self.market.offers(lone), [])

    def test_buys_pairs_first_then_fills_the_team_then_saves(self):
        self.market.owned.update({"白露": 2, "镜流": 1})
        goods = shop(("雲璃", 2), ("白露", 2), ("鏡流", 3), ("景元", 5))
        self.body.look.return_value = shop(("雲璃", 2), None, ("鏡流", 3), ("景元", 5))
        self.assertTrue(self.market.shop(goods, 4))
        self.assertEqual(self.actions(), ["白露"])
        self.assertEqual(self.market.owned["白露"], 3)
        self.market.owned.update({"云璃": 5})
        self.body.tap.reset_mock()
        self.assertFalse(self.market.shop(shop(("景元", 5), ("娜塔莎", 1)), 4))       # 人夠了，新面孔不買
        self.body.tap.assert_not_called()

    def test_stops_trying_what_it_cannot_afford(self):
        goods = shop(("景元", 5), ("鏡流", 3), ("白露", 2))
        self.body.look.return_value = goods                                          # 點了都還在：錢不夠，或候補滿了
        steps = 0
        while self.market.shop(goods, 4):
            steps += 1
            self.assertLess(steps, 9)
        self.assertEqual(self.actions(), ["景元", "鏡流", "白露"])
        self.assertFalse(self.market.owned)

    def test_interrupted_tap_is_not_a_purchase(self):
        self.body.tap.return_value = False
        self.assertTrue(self.market.shop(shop(("景元", 5), ("鏡流", 3)), 4))
        self.assertFalse(self.market.owned)
        self.assertEqual(self.market.cap, 99)

    def test_purchase_loading_frame_does_not_count_as_disappearance(self):
        goods = shop(("景元", 5), ("鏡流", 3))
        faded = shop(None, ("鏡流", 3))
        faded.dim = True
        self.body.look.side_effect = [faded, goods, goods]
        self.assertTrue(self.market.shop(goods, 4))
        self.assertEqual(self.actions(), ["景元"])
        self.assertFalse(self.market.owned)
        self.assertEqual(self.market.cap, 4)
        self.assertEqual(self.body.look.call_count, 3)

    def test_purchase_single_clear_ocr_dropout_is_not_a_receipt(self):
        goods = shop(("景元", 5), ("鏡流", 3))
        missed = shop(None, ("鏡流", 3))
        self.body.look.side_effect = [missed, goods, goods]
        self.assertTrue(self.market.shop(goods, 4))
        self.assertFalse(self.market.owned)
        self.assertEqual(self.market.cap, 4)
        self.assertEqual(self.actions(), ["景元"])

    def test_purchase_wrong_page_without_proof_is_handed_back_not_counted(self):
        """看不出結果時不記成買到、也不再按同一張，交回外層重新看現在是哪一頁；不能為了一張卡把整場停掉。"""
        goods = shop(("景元", 5), ("鏡流", 3))
        wrong = screen(("星際和平指南", 180, 26))
        self.body.look.return_value = wrong
        self.assertTrue(self.market.shop(goods, 4))
        self.assertTrue(self.market.purchase_uncertain)
        self.assertLessEqual(self.body.look.call_count, 6)
        self.assertFalse(self.market.shop(goods, 4))                  # 回到商店也不再買，這一輪就收起來
        self.assertEqual(self.actions(), ["景元"])
        self.assertFalse(self.market.owned)
        self.assertEqual(self.market.bought, 0)
        self.market.fresh()
        self.assertFalse(self.market.purchase_uncertain)

    def test_last_coins_are_not_confused_with_the_free_rerolls(self):
        """真畫面：金幣在 (1355, 604)，免費重置的次數在 (1251, 579)。錢花到比次數少的時候，以前會拿成次數，金幣對不上就停住。"""
        left = lambda gold, *goods: shop(*goods, gold=gold, extra=(("2", 1251, 579), ("G0", 1334, 558)))
        goods = left(3, ("鏡流", 3), ("托帕&帳帳", 1))
        self.assertEqual((self.market.gold(goods), self.market.gold(left(0))), (3, 0))
        self.assertIsNone(self.market.gold(shop(extra=(("2", 1251, 579), ("17", 1336, 552)))))
        self.body.look.return_value = left(0, None, ("托帕&帳帳", 1))
        self.assertTrue(self.market.shop(goods, 4))
        self.assertEqual(self.market.owned, {"镜流": 1})
        self.assertEqual(self.body.look.call_count, 2)


    def test_purchase_late_popup_is_never_treated_as_card_bought(self):
        goods = shop(("景元", 5), ("鏡流", 3))
        for label in ("確認", "NT$330", "使用者協議", "獲得物品", "請選擇獎勵"):
            with self.subTest(label=label):
                self.market.fresh()
                self.body.tap.reset_mock()
                faded = shop(None, ("鏡流", 3))
                faded.dim = True
                popup = shop(None, ("鏡流", 3), extra=((label, 780, 90 if label in ("獲得物品", "請選擇獎勵") else 500),))
                self.body.look.side_effect = [faded, popup]
                with self.assertRaises(PlayerDecision):
                    self.market.shop(goods, 4)
                self.assertFalse(self.market.owned)
                self.assertEqual(self.market.bought, 0)
                self.assertEqual(self.actions(), ["景元"])

    def test_purchase_last_card_needs_independent_evidence(self):
        self.market.offers(shop(("景元", 5), ("鏡流", 3)))
        self.body.look.return_value = shop()
        self.assertTrue(self.market.shop(shop(("景元", 5)), 4))
        self.assertFalse(self.market.shop(shop(), 4))
        self.assertFalse(self.market.owned)
        self.assertEqual(self.market.bought, 0)
        self.assertEqual(self.actions(), ["景元"])

    def test_purchase_last_card_with_confirmed_gold_delta_is_counted(self):
        self.market.offers(shop(("景元", 5), ("鏡流", 3)))
        self.body.look.return_value = shop(gold=15)
        self.assertTrue(self.market.shop(shop(("景元", 5), gold=20), 4))
        self.assertEqual(self.market.owned, {"景元": 1})
        self.assertEqual(self.market.bought, 1)
        self.assertEqual(self.body.look.call_count, 2)
        self.assertTrue(self.body.tap.call_args.kwargs["strict"])

    def test_purchase_missing_card_with_unchanged_gold_is_ambiguous(self):
        goods = shop(("景元", 5), ("鏡流", 3), gold=20)
        self.body.look.return_value = shop(None, ("鏡流", 3), gold=20)
        self.assertTrue(self.market.shop(goods, 4))
        self.assertFalse(self.market.shop(goods, 4))
        self.assertFalse(self.market.owned)
        self.assertEqual(self.market.bought, 0)
        self.assertEqual(self.actions(), ["景元"])

    def test_uncertain_purchase_skips_only_remaining_shop_actions(self):
        goods = shop(("景元", 5), ("鏡流", 3), gold=20,
                     extra=(("免費重置", 1337, 400), ("購買經驗", 240, 600)))
        unclear = shop(None, ("鏡流", 3), gold=20)
        self.body.look.return_value = unclear
        self.assertTrue(self.market.shop(goods, 4))  # outer loop must get a fresh view
        self.assertEqual(self.actions(), ["景元"])
        self.assertEqual(self.market.bought, 0)
        self.assertFalse(self.market.owned)
        self.assertFalse(self.market.shop(goods, 4))  # no other purchase, reroll, or lesson
        self.assertEqual(self.actions(), ["景元"])
        self.market.fresh()
        self.body.look.return_value = goods
        self.assertTrue(self.market.shop(goods, 4))  # only next round can try again
        self.assertEqual(self.actions(), ["景元", "景元"])

    def test_uncertain_purchase_does_not_skip_late_unknown_choice(self):
        goods = shop(("景元", 5), ("鏡流", 3), gold=20)
        self.body.look.return_value = shop(None, ("鏡流", 3), gold=20)
        self.assertTrue(self.market.shop(goods, 4))
        overlay = shop(None, ("鏡流", 3), extra=(("請選擇獎勵", 780, 95),))
        with self.assertRaises(PlayerDecision):
            self.market.shop(overlay, 4)
        self.assertEqual(self.actions(), ["景元"])

    def test_uncertain_purchase_deployment_closes_only_fresh_full_shop(self):
        deploy = Deployment(self.body, self.market)
        goods = shop(("景元", 5), ("鏡流", 3), gold=20)
        unclear = shop(None, ("鏡流", 3), gold=20)
        self.body.look.return_value = unclear
        self.assertTrue(deploy.step(goods))
        self.assertEqual(self.actions(), ["景元"])
        self.assertTrue(deploy.step(unclear))
        self.assertEqual(self.actions(), ["景元", "收起"])
        self.assertTrue(self.body.tap.call_args.kwargs.get("strict"))
        self.assertTrue(deploy.shopped)
        late = shop(None, ("鏡流", 3), extra=(("獲得物品", 780, 95),))
        with self.assertRaises(PlayerDecision):
            deploy.step(late)
        self.assertEqual(self.actions(), ["景元", "收起"])

    def test_uncertain_purchase_orphan_control_does_not_authorize_skip(self):
        goods = shop(("景元", 5), ("鏡流", 3), gold=20)
        self.body.look.return_value = orphan = screen(("收起", 1333, 655))
        self.assertTrue(self.market.shop(goods, 4))
        self.assertTrue(self.market.purchase_uncertain)
        Deployment(self.body, self.market).step(orphan)               # 只剩一顆「收起」不能證明是商店，不按
        self.assertEqual(self.actions(), ["景元"])

    def test_uncertain_purchase_without_clear_frames_is_not_counted_either(self):
        goods = shop(("景元", 5), ("鏡流", 3), gold=20)
        unclear = shop(None, ("鏡流", 3), gold=20)
        wrong = screen(("星際和平指南", 180, 26))
        self.body.look.side_effect = [unclear] * 4 + [wrong, unclear]
        self.assertTrue(self.market.shop(goods, 4))
        for _ in range(11):
            self.assertTrue(self.market.shop(wrong, 4))               # 還沒看到清楚的商店：等，不按
        with self.assertRaises(Stuck):                                # 等待有上限
            self.market.shop(wrong, 4)
        self.assertEqual(self.actions(), ["景元"])
        self.assertFalse(self.market.owned)
        self.assertEqual(self.market.bought, 0)
        self.assertTrue(self.market.purchase_uncertain)

    def test_shop_cannot_buy_behind_dim_or_confirm_overlay(self):
        goods = shop(("景元", 5), ("鏡流", 3))
        self.body.look.return_value = goods
        goods.dim = True
        for _ in range(11):
            self.assertTrue(self.market.shop(goods, 4))
            self.body.tap.assert_not_called()
        with self.assertRaises(Stuck):
            self.market.shop(goods, 4)
        goods.dim = False
        goods.texts += screen(("確認", 780, 500)).texts
        with self.assertRaises(PlayerDecision):
            self.market.shop(goods, 4)
        self.body.tap.assert_not_called()

    def test_card_row_and_collapse_without_board_do_not_authorize_purchase(self):
        goods = shop(("景元", 5), ("鏡流", 3), gold=20)
        goods.texts = [t for t in goods.texts if t.text not in ("備戰階段", "出戰")]
        self.body.look.return_value = goods
        self.assertTrue(self.market.shop(goods, 4))
        self.body.tap.assert_not_called()
        self.assertFalse(self.market.owned)

    def test_free_reset_requires_board_in_fresh_frame(self):
        self.market.owned.update({"云璃": 9})
        goods = shop(("景元", 5), ("鏡流", 3),
                     extra=(("免費重置", 1337, 400), ("1", 1337, 425)))
        partial = shop(("景元", 5), ("鏡流", 3),
                       extra=(("免費重置", 1337, 400), ("1", 1337, 425)))
        partial.texts = [t for t in partial.texts if t.text not in ("備戰階段", "出戰")]
        self.body.look.return_value = partial
        self.assertTrue(self.market.shop(goods, 4))
        self.body.tap.assert_not_called()

    def test_card_disappearance_without_board_defers_without_retrying_purchase(self):
        goods = shop(("景元", 5), ("鏡流", 3), gold=20)
        partial = shop(None, ("鏡流", 3), gold=15)
        partial.texts = [t for t in partial.texts if t.text not in ("備戰階段", "出戰")]
        self.body.look.return_value = partial
        self.assertTrue(self.market.shop(goods, 4))                  # 可能是別的畫面蓋上來，由外層照新的畫面處理
        self.assertTrue(self.market.purchase_uncertain)
        for _ in range(11):                                         # 一直看不清：只重讀，不再花金幣，最後停下
            self.assertTrue(self.market.shop(partial, 4))
        with self.assertRaises(Stuck):
            self.market.shop(partial, 4)
        self.assertEqual(self.actions(), ["景元"])
        self.assertFalse(self.market.owned)
        self.assertEqual(self.market.bought, 0)
        self.assertTrue(self.market.purchase_uncertain)
        self.body.tap.reset_mock()
        self.assertFalse(self.market.shop(goods, 4))
        self.body.tap.assert_not_called()

    def test_only_free_rerolls(self):
        self.market.owned.update({"云璃": 9})
        paid = shop(("景元", 5), ("鏡流", 3), extra=(("重置", 1337, 400), ("2", 1337, 425)))
        self.assertFalse(self.market.shop(paid, 4))
        free = shop(("景元", 5), ("鏡流", 3), extra=(("免費重置", 1337, 400), ("1", 1337, 425)))
        self.body.look.return_value = free
        for _ in range(5):
            self.assertTrue(self.market.shop(free, 4))
        self.assertFalse(self.market.shop(free, 4))
        self.assertEqual(self.actions(), ["免費重置"] * 5)

    def test_free_reroll_disappeared_or_expired(self):
        def page(label, count="1", extra=()):
            return shop(("景元", 5), ("鏡流", 3), extra=((label, 1337, 400), (count, 1337, 425), *extra))

        free = page("免費重置")
        for other in (page("免費重置次數已用完"), page("無免費重置"), page("免費重置", "0"),
                      page("免費重置", extra=(("NT$ 170", 780, 310),)), page("重置", "2"), screen()):
            with self.subTest(after=other.joined()):
                self.market.fresh()
                self.body.look.return_value = other
                self.assertFalse(self.market._reroll(other))
                self.market._reroll(free)
                self.body.tap.assert_not_called()

    def test_free_reroll_rejects_stale_buttons_under_other_screens(self):
        free = shop(extra=(("免費重置", 1337, 400),))
        for attr, value in (("dim", True), ("more", True), ("fighting", True), ("map", object())):
            with self.subTest(attr=attr):
                other = shop(extra=(("免費重置", 1337, 400),))
                setattr(other, attr, value)
                self.market.fresh()
                self.body.look.return_value = other
                self.assertFalse(self.market._free_button(other))
                self.assertTrue(self.market._reroll(free))
                self.body.tap.assert_not_called()

    def test_free_reroll_rejects_receipt_choice_and_wrong_shop_geometry(self):
        free = shop(extra=(("免費重置", 1337, 400),))
        for other in (
            shop(extra=(("免費重置", 1337, 400), ("獲得物品", 780, 160))),
            shop(extra=(("免費重置", 1337, 400), ("投資環境", 780, 60))),
            screen(("免費重置", 1337, 400), ("收起", 420, 350)),
        ):
            with self.subTest(after=other.joined()):
                self.market.fresh()
                self.body.look.return_value = other
                self.assertIsNone(self.market._free_button(other))
                self.assertTrue(self.market._reroll(free))
                self.body.tap.assert_not_called()

    def test_still_free_after_recheck_uses_the_new_button(self):
        before = shop(extra=(("免費重置", 1337, 400),))
        after = shop(extra=(("免费重置", 1335, 402),))
        self.body.look.return_value = after
        self.assertTrue(self.market._reroll(before))
        self.body.tap.assert_called_once_with(after.texts[-1], strict=True)

    def test_experience_only_with_spare_gold(self):
        learn = (("購買經驗", 228, 548), ("Lv.5", 228, 590), ("4/16", 228, 630))
        self.market.rounds = 6
        for owned, gold, wanted in ((9, 53, 0), (9, 60, 1), (3, 60, 0), (9, None, 0)):
            with self.subTest(owned=owned, gold=gold):
                self.body.tap.reset_mock()
                self.market.owned.clear()
                self.market.owned.update({"云璃": owned})
                self.market.lessons = 0
                view = shop(gold=gold, extra=learn)
                after = shop(gold=(gold or 0) - 4, extra=learn)
                self.body.look.side_effect = [view, after, after] if wanted else None
                self.assertEqual(self.market.shop(view, 5), bool(wanted))
                self.assertEqual(self.actions(), ["購買經驗"] * wanted)
                self.assertEqual(self.market.lessons, wanted)
        self.body.look.side_effect = None
        self.market.owned.update({"云璃": 9})
        self.body.look.return_value = view = shop(gold=90, extra=learn)                # 按了沒有扣錢：滿級了
        self.market.lessons = 0
        self.assertTrue(self.market.shop(view, 5))
        self.assertFalse(self.market.shop(view, 5))

    LESSON = (("購買經驗", 228, 548), ("Lv.5", 228, 590), ("4/16", 228, 630))

    def lesson(self, gold=60, extra=()):
        return shop(gold=gold, extra=(*self.LESSON, *extra))

    def test_learning_rechecks_shop_and_gold_before_spending_local_coins(self):
        before = self.lesson()
        self.market.owned["云璃"] = 9
        self.market.rounds = 6
        for fresh in (self.lesson(53), self.lesson(60, (("購買經驗", 290, 584),)),
                      self.lesson(60, (("購買經驗", 228, 590),))):
            with self.subTest(fresh=fresh.texts):
                self.market.fresh()
                self.market.rounds = 6
                self.body.tap.reset_mock()
                self.body.look.return_value = fresh
                self.market.shop(before, 5)
                self.body.tap.assert_not_called()
                self.assertEqual(self.market.lessons, 0)

    def test_learning_orphan_shop_controls_never_spend(self):
        self.market.owned["云璃"] = 9
        orphan = screen(("收起", 1333, 655), ("購買經驗", 228, 548),
                        ("Lv.5", 228, 590), ("4/16", 228, 630), ("60", 1355, 610))
        self.body.look.return_value = orphan
        # 只有殘留控制項：不報逛完（否則外層會嘗試收起），有界重讀仍不花費。
        for _ in range(11):
            self.assertTrue(self.market.shop(orphan, 5))
        with self.assertRaises(Stuck):
            self.market.shop(orphan, 5)
        self.body.tap.assert_not_called()
        self.assertEqual(self.market.lessons, 0)

    def test_learning_known_notice_before_touch_defers_without_spending(self):
        self.market.owned["云璃"] = 9
        notice = self.lesson(extra=(("本局奇遇", 780, 240), ("點選空白處繼續", 780, 590)))
        self.body.look.return_value = notice
        self.assertTrue(self.market.shop(self.lesson(), 5))
        self.body.tap.assert_not_called()
        self.assertEqual(self.market.lessons, 0)
        self.assertFalse(self.market.purchase_uncertain)
        deploy = Deployment(self.body, self.market)
        self.assertTrue(deploy.step(notice))
        self.assertEqual(self.actions(), ["點選空白處繼續"])

    def test_learning_known_notice_after_touch_never_repeats_spending(self):
        self.market.owned["云璃"] = 9
        notice = self.lesson(extra=(("本局奇遇", 780, 240), ("點選空白處繼續", 780, 590)))
        self.body.look.side_effect = [self.lesson(), notice]
        self.assertTrue(self.market.shop(self.lesson(), 5))
        self.assertEqual(self.actions(), ["購買經驗"])
        self.assertEqual(self.market.lessons, 0)
        self.assertTrue(self.market.purchase_uncertain)
        deploy = Deployment(self.body, self.market)
        self.assertTrue(deploy.step(notice))
        self.assertTrue(deploy.step(self.lesson()))
        self.assertEqual(self.actions(), ["購買經驗", "點選空白處繼續", "收起"])

    def test_card_purchase_known_notice_marks_uncertain_once(self):
        original = shop(("雲璃", 2), ("白露", 1), gold=20)
        notice = shop(("雲璃", 2), ("白露", 1), gold=20,
                      extra=(("本局奇遇", 780, 240), ("點選空白處繼續", 780, 590)))
        self.body.look.return_value = notice
        self.assertTrue(self.market.shop(original, 5))
        self.assertEqual(len(self.actions()), 1)
        self.assertEqual(self.market.bought, 0)
        self.assertTrue(self.market.purchase_uncertain)
        self.assertFalse(self.market.shop(original, 5))
        self.assertEqual(len(self.actions()), 1)

    def test_known_notice_with_other_prompt_is_not_a_safe_deferral(self):
        self.market.owned["云璃"] = 9
        for label in ("確認", "是否消耗活動幣", "獲得物品"):
            self.market.fresh()
            self.body.tap.reset_mock()
            notice = self.lesson(extra=(("本局奇遇", 780, 240), ("點選空白處繼續", 780, 590),
                                       (label, 780, 95 if label == "獲得物品" else 500)))
            self.body.look.return_value = notice
            with self.assertRaises(PlayerDecision):
                self.market.shop(self.lesson(), 5)
            self.body.tap.assert_not_called()

    def test_learning_late_modal_before_touch_never_spends(self):
        self.market.owned["云璃"] = 9
        for label in ("NT$330", "確認", "獲得物品", "請選擇獎勵", "使用者協議"):
            with self.subTest(label=label):
                self.market.fresh()
                self.body.tap.reset_mock()
                self.body.look.return_value = self.lesson(extra=((label, 780, 95 if label in ("獲得物品", "請選擇獎勵") else 500),))
                with self.assertRaises(PlayerDecision):
                    self.market.shop(self.lesson(), 5)
                self.body.tap.assert_not_called()
                self.assertEqual(self.market.lessons, 0)

    def test_learning_faded_or_wrong_fresh_shop_never_taps(self):
        self.market.owned["云璃"] = 9
        faded = self.lesson()
        faded.dim = True
        for fresh in (faded, screen(("旅情事記", 180, 30))):
            with self.subTest(fresh=fresh.texts):
                self.market.fresh()
                self.body.tap.reset_mock()
                self.body.look.return_value = fresh
                with self.assertRaises(Stuck):
                    self.market.shop(self.lesson(), 5)
                self.body.tap.assert_not_called()
                self.assertEqual(self.market.lessons, 0)

    def test_learning_interrupted_touch_never_counts_as_lesson(self):
        self.market.owned["云璃"] = 9
        self.body.tap.return_value = False
        self.body.look.return_value = fresh = self.lesson()
        self.assertTrue(self.market.shop(self.lesson(), 5))
        self.body.tap.assert_called_once_with(fresh.texts[-3], strict=True)
        self.assertEqual(self.market.lessons, 0)
        self.assertEqual(self.body.look.call_count, 1)

    def test_learning_receipt_or_wrong_page_never_counts_as_lesson(self):
        self.market.owned["云璃"] = 9
        for after in (self.lesson(56, (("獲得物品", 780, 95),)), screen(("旅情事記", 180, 30))):
            with self.subTest(after=after.texts):
                self.market.fresh()
                self.body.tap.reset_mock()
                self.body.look.side_effect = [self.lesson()] + [after] * 6
                if after.has(Words("獲得物品")):
                    with self.assertRaises(PlayerDecision):
                        self.market.shop(self.lesson(), 5)
                else:                                                 # 跳到別的畫面：交回外層看，這一輪不再花錢
                    self.assertTrue(self.market.shop(self.lesson(), 5))
                    self.assertTrue(self.market.purchase_uncertain)
                self.assertEqual(self.actions(), ["購買經驗"])
                self.assertEqual(self.market.lessons, 0)

    def test_learning_orphan_shop_controls_are_not_a_receipt(self):
        self.market.owned["云璃"] = 9
        orphan = screen(("收起", 1333, 655), ("購買經驗", 228, 548),
                        ("Lv.5", 228, 590), ("4/16", 228, 630), ("56", 1355, 610))
        self.body.look.side_effect = [self.lesson()] + [orphan] * 6
        self.assertTrue(self.market.shop(self.lesson(), 5))           # 只剩半張的商店不算收據：交回外層看，這一輪不再花錢
        self.assertEqual(self.actions(), ["購買經驗"])
        self.assertEqual(self.market.lessons, 0)
        self.assertTrue(self.market.purchase_uncertain)

    def test_learning_waits_for_complete_shop_after_orphan_controls(self):
        self.market.owned["云璃"] = 9
        orphan = screen(("收起", 1333, 655), ("購買經驗", 228, 548),
                        ("Lv.5", 228, 590), ("4/16", 228, 630), ("56", 1355, 610))
        after = self.lesson(56)
        self.body.look.side_effect = [self.lesson(), orphan, orphan, after, after]
        self.assertTrue(self.market.shop(self.lesson(), 5))
        self.assertEqual(self.actions(), ["購買經驗"])
        self.assertEqual(self.body.look.call_count, 5)
        self.assertEqual(self.market.lessons, 1)

    def test_learning_unclear_result_on_stable_shop_skips_remaining_spending(self):
        self.market.owned["云璃"] = 9
        after = self.lesson(57)                 # 金幣只少 3：不能冒充已扣 4，也不能再買一次
        self.body.look.side_effect = [self.lesson()] + [after] * 6
        self.assertTrue(self.market.shop(self.lesson(), 5))
        self.assertTrue(self.market.purchase_uncertain)
        self.assertEqual(self.market.lessons, 0)
        self.assertEqual(self.actions(), ["購買經驗"])

        self.body.look.side_effect = None
        self.body.look.return_value = after
        self.body.tap.reset_mock()
        self.assertFalse(self.market.shop(after, 5))
        self.body.tap.assert_not_called()       # 不買卡、不重置，也不再買經驗

        deploy = Deployment(self.body, self.market)
        self.assertTrue(deploy.step(after))
        self.assertEqual(self.actions(), ["收起"])
        self.assertTrue(deploy.shopped)

    def test_learning_without_clear_frames_is_not_counted_and_spends_nothing_more(self):
        self.market.owned["云璃"] = 9
        wrong = screen(("旅情事記", 180, 30))
        self.body.look.side_effect = [self.lesson(), wrong, wrong, wrong, wrong, wrong, self.lesson(57)]
        self.assertTrue(self.market.shop(self.lesson(), 5))
        self.assertTrue(self.market.purchase_uncertain)
        self.assertFalse(self.market.shop(self.lesson(57), 5))
        self.assertEqual(self.market.lessons, 0)
        self.assertEqual(self.actions(), ["購買經驗"])

    def test_learning_faded_or_transient_gold_is_not_a_receipt(self):
        self.market.owned["云璃"] = 9
        dim = self.lesson(56)
        dim.dim = True
        self.body.look.side_effect = [self.lesson(), dim, self.lesson(56), self.lesson(), self.lesson()]
        self.assertTrue(self.market.shop(self.lesson(), 5))
        self.assertEqual(self.market.lessons, 99)
        self.assertEqual(self.actions(), ["購買經驗"])
        self.assertEqual(self.body.look.call_count, 5)


class Choices(Session):
    def setUp(self):
        super().setUp()
        self.market = Market(self.body, NAMES)
        self.respond.event = self.respond.market = True

    STRATEGY = [("請選擇投資策略", 780, 66), ("市場活力", 409, 280), ("加油站", 780, 280), ("立刻獲得8枚金幣", 780, 340), ("消耗金幣時返還", 1153, 340),
                ("重置次數1", 780, 589), ("確認", 780, 661)]

    def test_the_four_recorded_pages(self):
        pages = ((self.STRATEGY, 3, True), ([("投資環境", 780, 66), ("連擊概念股", 780, 300), ("確認", 780, 660)], 1, True),
                 ([("補給階段", 780, 111), ("幸運星", 288, 400), ("已選擇0/1", 1140, 660), ("確認", 1308, 660)], 5, True),
                 ([("備戰階段", 431, 21), ("簡易武裝箱", 700, 31), ("請選擇1個", 860, 31), ("出戰", 1430, 480), ("後台區域", 780, 385)], 4, False))
        for labels, cards, confirm in pages:
            page = self.market.choice(screen(*labels))
            self.assertEqual((len(page.cards), page.sure is not None), (cards, confirm), labels[0])
        together = screen(("備戰階段", 431, 21), ("簡易武裝箱／請選擇1個", 780, 31))
        self.assertEqual(len(self.market.choice(together).cards), 4)

    def test_not_a_choice_page(self):
        for labels in ([("補給階段", 431, 21), ("出戰", 1430, 480), ("確認", 780, 660)],              # 棋盤左上角的標題
                       self.STRATEGY[:-1],                                                            # 確認還沒出來
                       [("活動規則", 780, 66), ("投資策略可以重置", 780, 300), ("確認", 780, 660)]):
            self.assertIsNone(self.market.choice(screen(*labels)), labels[0])
        talking = screen(*self.STRATEGY)
        talking.more = True                                                                            # 有人在說話，按了沒有用
        self.assertIsNone(self.market.choice(talking))

    def test_words_on_the_cards_are_not_a_question_about_the_account(self):
        view = screen(*self.STRATEGY, ("是否消耗道具", 1153, 380))
        self.assertEqual(self.respond.step(view), "deployment")
        self.body.tap.assert_not_called()
        self.respond.market = False
        with self.assertRaises(PlayerDecision):
            self.respond.step(view)

    def test_picks_the_useful_card_then_the_next_ones(self):
        view = self.body.look.return_value = screen(*self.STRATEGY)
        for _ in range(4):
            self.assertTrue(self.market.choose(view))
        self.assertFalse(self.market.choose(view))             # 都按過了還在這一頁
        taps = self.actions()
        self.assertEqual([t[0] if isinstance(t, tuple) else t for t in taps], [780, "確認", 1153, "確認", 409, "確認", 780, "確認"])
        self.market.fresh()
        self.assertTrue(self.market.choose(view))

    def test_interrupted_card_tap_retries_the_same_choice(self):
        view = self.body.look.return_value = screen(*self.STRATEGY)
        self.body.tap.side_effect = [False, True, True]
        self.assertTrue(self.market.choose(view))
        self.assertTrue(self.market.choose(view))
        taps = self.actions()
        self.assertEqual([t[0] if isinstance(t, tuple) else t for t in taps], [780, 780, "確認"])

    def test_interrupted_confirmation_retries_the_same_choice(self):
        view = self.body.look.return_value = screen(*self.STRATEGY)
        self.body.tap.side_effect = [True, False, True, True]
        self.assertTrue(self.market.choose(view))
        self.assertTrue(self.market.choose(view))
        taps = self.actions()
        self.assertEqual([t[0] if isinstance(t, tuple) else t for t in taps], [780, "確認", 780, "確認"])

    def test_faded_initial_choice_waits_without_tapping_or_counting(self):
        for flag in ("dark", "dim"):
            with self.subTest(flag=flag):
                view = screen(*self.STRATEGY)
                setattr(view, flag, True)
                self.body.look.return_value = view
                self.assertIsNone(self.market.choice(view))
                self.assertTrue(self.market.choose(view))
                self.assertFalse(self.market.picked)
                self.body.tap.assert_not_called()

    def test_choice_initial_unknown_modal_is_not_tapped(self):
        for label in ("確認", "獲得物品", "請選擇獎勵", "使用者協議", "NT$330", "是否消耗160星瓊？"):
            with self.subTest(label=label):
                view = screen(*self.STRATEGY, (label, 780, 90 if label in ("獲得物品", "請選擇獎勵") else 500))
                self.body.look.return_value = view
                self.assertIsNone(self.market.choice(view))
                with self.assertRaises(PlayerDecision):
                    self.market.choose(view)
                self.body.tap.assert_not_called()
                self.assertFalse(self.market.picked)

    def test_choice_confirmation_waits_for_fresh_clear_frame(self):
        initial = screen(*self.STRATEGY)
        faded = screen(*self.STRATEGY)
        faded.dim = True
        clear = screen(*self.STRATEGY)
        self.body.look.side_effect = [faded, clear]
        self.assertTrue(self.market.choose(initial))
        self.assertEqual(self.actions(), [(780.0, 332), "確認"])
        self.assertEqual(self.body.look.call_count, 2)
        self.assertIs(self.body.tap.call_args.args[0], clear.texts[-1])

    def test_choice_fresh_foreign_prompt_cannot_confirm_background(self):
        initial = screen(*self.STRATEGY)
        for label in ("確認", "獲得物品", "請選擇獎勵", "使用者協議", "NT$330", "是否消耗160星瓊？"):
            with self.subTest(label=label):
                self.market.fresh()
                self.body.tap.reset_mock()
                self.body.look.return_value = screen(*self.STRATEGY, (label, 780, 90 if label in ("獲得物品", "請選擇獎勵") else 500))
                with self.assertRaises(PlayerDecision):
                    self.market.choose(initial)
                self.assertEqual(self.actions(), [(780.0, 332)])

    def test_choice_waiting_for_confirmation_is_bounded_and_not_confirmed(self):
        initial = screen(*self.STRATEGY)
        faded = screen()
        faded.dim = True
        self.body.look.return_value = faded
        with self.assertRaises(Stuck):
            self.market.choose(initial)
        self.assertEqual(self.actions(), [(780.0, 332)])
        self.assertLessEqual(self.body.look.call_count, 4)
        self.assertFalse(any(self.market.picked.values()))

    def test_partial_choice_wait_has_bound_and_no_generic_tap(self):
        """只是缺「確認」、看不到字幕或對話箭頭：等，不猜著點。"""
        partial = screen(*self.STRATEGY[:-1])
        for _ in range(8):
            self.assertTrue(self.market.choose(partial))
        with self.assertRaises(Stuck):
            for _ in range(12):
                self.market.choose(partial)
        self.body.tap.assert_not_called()
        self.assertFalse(self.market.picked)

    def test_dialogue_arrow_or_teaching_bubble_over_a_choice_page_is_advanced(self):
        """真畫面 k1h/0835：第一次玩時，旁白的泡泡會蓋在投資環境上面，點一下才會繼續。"""
        talking = screen(*self.STRATEGY)
        talking.more = True
        self.assertTrue(self.market.choose(talking))
        self.assertEqual(self.actions(), ["advance"])
        self.body.tap.reset_mock()
        self.market.fresh()
        bubble = screen(*self.STRATEGY[:-1])
        bubble.coach = Mock(talk=True)
        for _ in range(3):
            self.assertTrue(self.market.choose(bubble))
        self.assertEqual(self.actions(), ["advance"])
        self.assertFalse(self.market.picked)

    def test_caption_over_the_first_choice_page_is_dismissed(self):
        """第一次玩：投資環境的頁面上先蓋著一句說明，「確認」被它擋住。點掉之後照常選卡。"""
        covered = screen(("投資環境", 780, 66), ("連擊概念股", 780, 283), ("歡迎來到貨幣戰爭！", 780, 612))
        page = screen(("投資環境", 780, 66), ("連擊概念股", 780, 283), ("確認", 780, 660))
        for _ in range(3):
            self.assertTrue(self.market.choose(covered))
        self.assertEqual(self.actions(), ["advance"])
        self.body.look.return_value = page
        self.body.tap.reset_mock()
        self.assertTrue(self.market.choose(page))
        self.assertEqual([a if isinstance(a, str) else round(a[0]) for a in self.actions()], [780, "確認"])


    def test_welcome_caption_cannot_hide_foreign_reward_or_payment(self):
        for label in ("獲得物品", "NT$330", "請選擇獎勵"):
            with self.subTest(label=label):
                covered = screen(("投資環境", 780, 66), ("連擊概念股", 780, 283),
                                 ("歡迎來到貨幣戰爭！", 780, 612), (label, 780, 110))
                with self.assertRaises(PlayerDecision):
                    self.market.choose(covered)
        self.body.tap.assert_not_called()

    def test_stuck_choice_page_is_left_to_the_player(self):
        deploy = Deployment(self.body, self.market)
        view = self.body.look.return_value = screen(*self.STRATEGY)
        self.market.picked["请选择投资策略"] = 9
        self.assertTrue(deploy.step(view))
        message, done = self.body.run.ask.call_args.args[:2]
        self.assertIn("選一張卡", message)
        self.assertFalse(done())
        loading = stage({("前", 0): (1, 1)}, limit=5)
        loading.dim = True
        self.body.look.return_value = loading
        self.assertFalse(done())
        self.body.look.return_value = stage({("前", 0): (1, 1)}, limit=5)
        self.assertTrue(done())


class RecordedMatch(Session):

    def setUp(self):
        super().setUp()
        self.market = Market(self.body, NAMES)

    def test_boss_page_title_is_on_the_left(self):
        page = screen(("本場對局頭目", 515, 77), ("…共賞喵", 1013, 99), ("本局奇遇", 987, 433), ("陣營", 283, 475), ("繃帶貓", 1027, 481), ("下一步", 1146, 656))
        self.assertTrue(self.market.choose(page))
        self.assertEqual(self.actions(), ["下一步"])

    def test_environment_with_one_card(self):
        page = screen(("圖例", 284, 65), ("投資環境", 780, 63), ("連擊概念股", 780, 254), ("角色", 780, 383), ("裝備", 780, 503), ("確認", 780, 656))
        self.body.look.return_value = page
        self.assertTrue(self.market.choose(page))
        self.assertEqual(self.actions(), [(780.0, 356), "確認"])

    def halo(self, red):
        labels = [("返回備戰介面", 1373, 38), ("選擇一個角色獲得主角光環", 780, 55), ("社交達人", 330, 265), ("輔助", 350, 298), ("戰技菁英", 1229, 265), ("輸出", 1250, 298),
                  ("重置", 377, 552), ("重置", 1290, 552), ("確認", 773, 657)]
        return screen(*labels, *([(red, 772, 608)] if red else []))

    def test_halo_first_then_a_character_from_the_front_row(self):
        """紅字先是「尚未選擇主角角色和光環」，點了光環變成「尚未選擇角色作為主角」，拖了角色才會不見。第一格是空的就換下一格。"""
        state = {"red": "尚未選擇主角角色和光環", "gone": False}
        self.body.look.side_effect = lambda *a: stage(count=3, limit=3) if state["gone"] else self.halo(state["red"])

        def tap(where, *a, **k):
            if getattr(where, "text", "") == "確認":
                state["gone"] = not state["red"]
            elif state["red"] == "尚未選擇主角角色和光環":
                state["red"] = "尚未選擇角色作為主角"
            return True

        def drag(x1, y1, x2, y2, *a, **k):
            if len(self.body.drag.call_args_list) == 2:
                state["red"] = ""
            return True

        self.body.tap.side_effect, self.body.drag.side_effect = tap, drag
        self.assertTrue(self.market.hero(hero_choice))
        self.assertEqual(self.actions(), [(1229.0, 310), "確認"])                # 寫著「輸出」的在右邊
        self.assertEqual([tuple(round(n) for n in c.args[:4]) for c in self.body.drag.call_args_list], [(671, 432, 780, 307), (744, 432, 780, 307)])

    def test_the_marked_halo_and_the_best_seat_come_first(self):
        """套用的攻略在左邊那張光環上有記號：就算「輸出」寫在右邊也選左邊。主角照棋盤上排好的順序試。"""
        view = self.halo("尚未選擇主角角色和光環")
        badge(view, 780 - 577, 104, 2)
        self.assertEqual(self.market._halo(view)[0], -450)
        badge(view, 780 + 338, 128, 2)
        self.assertEqual(self.market._halo(view)[0], 449)
        self.market.order = [("後", 4), ("前", 2)]
        self.body.look.side_effect = None
        self.body.look.return_value = self.halo("尚未選擇角色作為主角")
        self.market.hero(lambda v: True)
        starts = [tuple(round(n) for n in c.args[:2]) for c in self.body.drag.call_args_list]
        self.assertEqual((starts[:3], len(starts)), ([(885, 532), (816, 432), (671, 432)], 10))

    def test_dim_hero_cannot_tap_halo_or_drag_or_confirm(self):
        for red in ("尚未選擇主角角色和光環", "尚未選擇角色作為主角", ""):
            with self.subTest(red=red):
                self.body.tap.reset_mock()
                self.body.drag.reset_mock()
                page = self.halo(red)
                page.dim = True
                self.body.look.return_value = page
                self.assertFalse(self.market.hero(lambda v: True))
                self.body.tap.assert_not_called()
                self.body.drag.assert_not_called()

    def test_dim_missing_hero_title_is_not_success(self):
        page = screen()
        page.dim = True
        self.body.look.return_value = page
        self.assertFalse(self.market.hero(lambda v: bool(v.texts)))
        self.body.tap.assert_not_called()
        self.body.drag.assert_not_called()

    def test_clear_nonhero_without_ready_board_does_not_report_success(self):
        for view in (screen(), screen(("旅情事記", 180, 30)),
                     stage(count=3, limit=3, go="選擇主角"), stage(count=2, limit=3, go="選擇主角")):
            with self.subTest(view=view.texts):
                self.body.tap.reset_mock()
                self.body.drag.reset_mock()
                self.body.look.return_value = view
                self.assertFalse(self.market.hero(hero_choice))
                self.body.tap.assert_not_called()
                self.body.drag.assert_not_called()

    def test_hero_is_set_even_when_the_team_is_short(self):
        """錢不夠的時候場上只有兩三個人，選完主角回到棋盤還是 2/5。右邊從「選擇主角」變成「出戰」就是選好了。"""
        self.body.look.return_value = stage(count=2, limit=5)
        self.assertTrue(self.market.hero(hero_choice))
        self.assertLessEqual(self.body.look.call_count, 2)


    def test_hero_foreign_confirmation_or_reward_blocks_all_steps(self):
        for red in ("尚未選擇主角角色和光環", "尚未選擇角色作為主角", ""):
            for label in ("確認", "獲得物品", "請選擇獎勵", "是否消耗160星瓊？", "同意"):
                with self.subTest(red=red, label=label):
                    self.body.tap.reset_mock()
                    self.body.drag.reset_mock()
                    page = self.halo(red)
                    page.texts += screen((label, 780, 95 if label in ("獲得物品", "請選擇獎勵") else 495)).texts
                    self.body.look.return_value = page
                    self.assertFalse(self.market.hero(hero_choice))
                    self.body.tap.assert_not_called()
                    self.body.drag.assert_not_called()

    def test_hero_incompatible_surface_never_operates(self):
        for flag, value in (("map", object()), ("fighting", True), ("more", True)):
            with self.subTest(flag=flag):
                self.body.tap.reset_mock()
                page = self.halo("尚未選擇主角角色和光環")
                setattr(page, flag, value)
                self.body.look.return_value = page
                self.assertFalse(self.market.hero(hero_choice))
                self.body.tap.assert_not_called()
                self.body.drag.assert_not_called()

    def test_hero_ready_board_still_waits_for_clear_confirmation(self):
        page = stage(count=3, limit=3)
        faded = stage(count=3, limit=3)
        faded.dim = True
        wrong = screen(("旅情事記", 180, 30))
        self.body.look.side_effect = [wrong, faded, page]
        self.assertTrue(self.market.hero(hero_choice))
        self.assertEqual(self.body.look.call_count, 3)
        self.body.tap.assert_not_called()
        self.body.drag.assert_not_called()

    def test_hero_interrupted_drag_retries_same_seat(self):
        page = self.halo("尚未選擇角色作為主角")
        self.body.look.side_effect = [page, page, stage(count=3, limit=3)]
        self.body.drag.side_effect = [False, True]
        self.assertTrue(self.market.hero(hero_choice))
        self.assertEqual(len(self.body.drag.call_args_list), 2)
        self.assertEqual(self.body.drag.call_args_list[0].args[:4],
                         self.body.drag.call_args_list[1].args[:4])

    def test_hero_interrupted_halo_tap_retries_same_choice(self):
        page = self.halo("尚未選擇主角角色和光環")
        self.body.look.side_effect = [page, page, stage(count=3, limit=3)]
        self.body.tap.side_effect = [False, True]
        self.assertTrue(self.market.hero(hero_choice))
        self.assertEqual(len(self.actions()), 2)
        self.assertEqual(self.actions()[0], self.actions()[1])

    def test_never_pays_to_reroll_the_halo(self):
        self.body.look.side_effect = None
        self.body.look.return_value = self.halo("尚未選擇角色作為主角")
        self.assertFalse(self.market.hero(lambda v: True))
        self.assertEqual(self.actions(), [])

    def board(self, balls=(), *labels):
        view = screen(("備戰階段", 431, 21), ("後台區域", 780, 385), ("出戰", 1411, 480), ("商店", 1332, 655), *labels)
        view.image[:] = (66, 44, 182)
        ys, xs = np.mgrid[0:720, 0:1560]
        for x, y, r, color in balls:
            view.image[(xs - x) ** 2 + (ys - y) ** 2 < r * r] = color
        return view

    BLUE, GREY = (45, 125, 250), (165, 165, 172)

    def test_hidden_buttons_during_a_skill_are_still_the_fight(self):

        self.respond.event = True
        for labels in ((("1-70%", 617, 22), ("83", 845, 23)), (("1-7", 590, 21), ("52%", 639, 21), ("83", 849, 22)), (("X1-7 %", 602, 23), ("83", 835, 22)),
                       (("1-912%", 620, 21), ("870", 870, 22)), (("1-7 0%", 615, 21), ("8342", 864, 21), ("X", 553, 32))):
            self.assertEqual(self.respond.step(screen(*labels, ("試用", 190, 590), ("5581", 250, 640))), "fight", labels)
        self.body.tap.assert_not_called()
        for labels in ((("備戰階段", 430, 17), ("1-7", 431, 43), ("100", 1132, 42)), (("本場對局頭目", 515, 77),), (("■45%", 808, 305), ("備戰階段", 219, 39), ("1-9", 219, 72))):
            self.assertFalse(battling(screen(*labels)), labels)

    def test_prefers_cards_that_share_a_bond_with_the_team(self):

        goods = screen(("連擊", 174, 188), ("2/4/6/8", 189, 218), ("幻月遊戲·經驗", 218, 259), ("奇獸花園", 192, 329), ("開拓銀軌", 193, 399),
                       ("治療", 575, 152), ("連擊", 574, 176), ("雲上五驍", 592, 205), ("白露", 543, 236), ("2", 682, 236),
                       ("追擊", 798, 178), ("少女樂團", 815, 205), ("知更鳥", 776, 236), ("2", 906, 237), ("擊破", 1023, 178), ("星核獵手", 1025, 206), ("流螢", 991, 236), ("2", 1143, 234))
        offers = {o.name: self.market.kin(goods, o) for o in self.market.offers(goods)}
        self.assertEqual(offers, {"白露": 1, "知更鸟": 0, "流萤": 0})
        # 原例只測羈絆排序，但購買後的空白畫面不能當收據；補上已辨識的商店與留下的兩張卡。
        goods.texts += screen(("備戰階段", 431, 21), ("收起", 1333, 655)).texts
        after = screen(("備戰階段", 431, 21), ("收起", 1333, 655), ("知更鳥", 776, 236), ("2", 906, 237),
                       ("流螢", 991, 236), ("2", 1143, 234))
        self.body.look.return_value = after
        self.market.shop(goods, 4)
        self.assertEqual(self.actions(), ["白露"])
        self.assertEqual(self.market.owned["白露"], 1)

    def test_finds_every_orb_and_nothing_on_an_empty_board(self):
        balls = [(1036, 252, 22, self.BLUE), (1013, 200, 22, self.BLUE), (1070, 88, 20, self.BLUE), (1186, 218, 13, self.GREY), (1126, 160, 13, self.GREY)]
        found = self.market.orbs(self.board(balls))
        self.assertEqual(len(found), 5)
        for x, y, r, _ in balls:
            self.assertLess(min(abs(x - a) + abs(y - b) for a, b in found), r)
        self.assertEqual(self.market.orbs(self.board()), [])

    def test_gathers_orbs_then_opens_the_box(self):
        balls = [(1036, 252, 22, self.BLUE), (1180, 244, 13, self.GREY)]
        self.body.look.return_value = self.board(balls[1:])
        self.assertTrue(self.market.gather(self.board(balls)))
        self.assertEqual(self.body.tap.call_count, 2)
        self.body.tap.reset_mock()
        self.assertTrue(self.market.gather(self.board((), ("開啟", 345, 631))))
        self.assertEqual(self.actions(), [(345.0, 601.0)])
        self.assertFalse(self.market.gather(self.board()))

    def test_gather_does_not_tap_second_orb_after_overlay(self):
        balls = [(1036, 252, 22, self.BLUE), (1180, 244, 13, self.GREY)]
        first = self.board(balls)
        for label in ("付款 NT$ 170", "獲得物品", "確認"):
            with self.subTest(label=label):
                self.market.fresh()
                self.body.tap.reset_mock()
                self.body.look.return_value = self.board(balls, (label, 780, 180 if label == "獲得物品" else 500))
                with self.assertRaises(PlayerDecision):
                    self.market.gather(first)
                self.assertEqual(self.body.tap.call_count, 1)

    def test_gather_rechecks_orbs_and_does_not_tap_old_position(self):
        balls = [(1036, 252, 22, self.BLUE), (1180, 244, 13, self.GREY)]
        first = self.board(balls)
        # 第一顆送出後第二顆已消失或移位，不可沿用第一張圖上的坐標。
        self.body.look.return_value = self.board(())
        self.assertTrue(self.market.gather(first))
        self.assertEqual(self.body.tap.call_count, 1)

    def test_gather_does_not_tap_behind_dim_board(self):
        page = self.board([(1036, 252, 22, self.BLUE)])
        page.dim = True
        self.assertFalse(self.market.gather(page))
        page.dim = False
        page.texts = [t for t in page.texts if t.text != "商店"]
        self.assertFalse(self.market.gather(page))
        self.body.tap.assert_not_called()

    def test_full_bench_does_not_tap_the_same_orbs_forever(self):
        """候補滿了的話，裝著角色的晶礦收不起來：試過一遍沒有變少，這一輪就不再點。"""
        full = self.board([(1036, 252, 22, self.BLUE), (1013, 200, 22, self.BLUE)])
        self.body.look.return_value = full
        for _ in range(6):
            self.market.gather(full)
        self.assertLessEqual(self.body.tap.call_count, 4)
        self.market.fresh()
        self.assertTrue(self.market.gather(full))


class Rounds(Session):
    def setUp(self):
        super().setUp()
        self.market = Market(self.body, NAMES)
        self.market.shop, self.market.advised = Mock(return_value=False), True
        self.deploy = Deployment(self.body, self.market)
        self.respond.event = self.respond.market = True

    def open_shop(self):
        return stage({("前", 0): (1, 1), ("前", 1): (2, 1), ("後", 0): (3, 1)})

    def test_visits_the_shop_once_every_round(self):
        for _ in range(2):
            self.body.tap.reset_mock()
            self.deploy.step(self.open_shop())                     # 關著：打開
            shown = shop(("景元", 5), ("鏡流", 3))
            self.deploy.step(shown)                                 # 沒有要買的：收起
            self.deploy.step(self.open_shop())                      # 逛過了：出戰
            self.assertEqual(self.actions(), ["商店", "收起", "出戰"])
            self.deploy.step(screen(("挑戰成功", 780, 105), ("金幣收入總覽", 480, 386), ("繼續挑戰", 780, 655)))

    def test_shop_that_never_opens_does_not_stop_the_match(self):
        for _ in range(4):
            self.deploy.step(self.open_shop())
        self.assertEqual(self.actions(), ["商店"] * 3 + ["出戰"])

    def test_lost_round_goes_on(self):
        view = screen(("挑戰失敗", 780, 105), ("金幣收入總覽", 480, 386), ("繼續挑戰", 780, 655))
        self.respond.fight_since = 10
        self.assertEqual(self.respond.step(view), "deployment")
        self.assertEqual((self.respond.losses, self.respond.wins), (0, 0))
        self.deploy.step(view)
        self.assertEqual(self.actions(), ["繼續挑戰"])

    @staticmethod
    def round_result(*extra):
        return screen(("挑戰成功", 780, 105), ("金幣收入總覽", 480, 386),
                      ("繼續挑戰", 780, 655), *extra)

    def test_faded_round_result_waits_without_resetting_state(self):
        for flag in ("dim", "dark"):
            with self.subTest(flag=flag):
                view = self.round_result()
                setattr(view, flag, True)
                self.deploy.shopped, self.deploy.before = True, (3, 3)
                self.deploy.tried.add(2)
                self.assertIsNone(settlement(view))
                self.assertTrue(self.deploy.step(view))
                self.assertTrue(self.deploy.shopped)
                self.assertEqual(self.deploy.before, (3, 3))
                self.assertEqual(self.deploy.tried, {2})
                self.body.tap.assert_not_called()

    def test_team_level_up_on_the_round_result_is_not_a_receipt(self):
        """真畫面 k1h/0927、k1xh/1044：升級的那一輪，結算頁中間偏右會寫「等級提升 Lv.4」。這不是蓋在上面的領獎收據。"""
        result = self.round_result(("等級提升", 965, 186), ("Lv.4", 940, 244), ("小隊生命值100", 618, 329))
        self.assertIsNotNone(settlement(result))
        self.assertTrue(self.deploy.step(result))
        self.assertEqual(self.actions(), ["繼續挑戰"])
        covered = self.round_result(("等級提升", 965, 186), ("獲得物品", 780, 180))
        self.assertIsNone(settlement(covered))
        with self.assertRaises(PlayerDecision):
            self.deploy.step(covered)
        self.assertEqual(self.actions(), ["繼續挑戰"])


    def test_waiting_before_the_fight_does_not_count_at_the_result(self):
        """按完出戰、棋盤淡出時等過一次，打了一分鐘才看到正在淡入的結算：不能把中間那一分鐘算成一直沒有變化。"""
        self.deploy._wait()
        later = clock.now() + 60
        now, clock.now = clock.now, lambda: later
        self.addCleanup(setattr, clock, "now", now)
        result = self.round_result()
        result.dim = True
        self.assertTrue(self.deploy.step(result))
        self.body.tap.assert_not_called()
        result.dim = False
        self.assertTrue(self.deploy.step(result))
        self.assertEqual(self.actions(), ["繼續挑戰"])


    def test_shop_button_that_shows_up_late_is_waited_for(self):
        """真畫面：剛回到備戰時「商店」會晚一點才出現，也有一張讀不到的。不能因此整輪不逛，更不能把整場停掉。"""
        bare = self.open_shop()
        bare.texts = [t for t in bare.texts if t.text != "商店"]
        self.assertTrue(self.deploy.step(bare))
        self.body.tap.assert_not_called()
        self.assertFalse(self.deploy.shopped)
        self.assertTrue(self.deploy.step(self.open_shop()))
        self.assertEqual(self.actions(), ["商店"])


    def test_board_without_any_shop_button_still_fights(self):
        bare = self.open_shop()
        bare.texts = [t for t in bare.texts if t.text != "商店"]
        for _ in range(5):
            self.assertTrue(self.deploy.step(bare))
        self.assertEqual(self.actions()[:1], ["出戰"])


    def test_level_up_without_nearby_right_side_lv_is_still_a_receipt(self):
        for labels in ((("等級提升", 780, 100), ("Lv.4", 940, 244)),
                       (("等級提升", 965, 186),)):
            with self.subTest(labels=labels):
                self.assertIsNone(settlement(self.round_result(*labels)))
                with self.assertRaises(PlayerDecision):
                    self.deploy.step(self.round_result(*labels))
        self.body.tap.assert_not_called()

    def test_round_result_with_foreign_prompt_is_never_tapped(self):
        for label in ("確認", "取消", "獲得物品", "請選擇獎勵", "NT$330",
                      "使用者協議", "同意", "是否消耗160星瓊？", "是否消耗10代幣？"):
            with self.subTest(label=label):
                view = self.round_result((label, 780, 90 if label in ("獲得物品", "請選擇獎勵") else 490))
                self.deploy.shopped, self.deploy.before = True, (3, 3)
                self.assertIsNone(settlement(view))
                with self.assertRaises(PlayerDecision):
                    self.deploy.step(view)
                self.body.tap.assert_not_called()
                self.assertTrue(self.deploy.shopped)
                self.assertEqual(self.deploy.before, (3, 3))

    def test_round_result_with_other_surface_is_not_actionable(self):
        for flag, value in (("map", object()), ("fighting", True), ("more", True)):
            with self.subTest(flag=flag):
                view = self.round_result()
                setattr(view, flag, value)
                self.assertIsNone(settlement(view))
                with self.assertRaises(PlayerDecision):
                    self.deploy.step(view)
                self.body.tap.assert_not_called()

    def test_unsent_round_continue_keeps_state_and_has_retry_limit(self):
        result = self.round_result()
        self.deploy.shopped, self.deploy.before = True, (3, 3)
        self.deploy.tried.add(2)
        self.market.owned["景元"] = 3
        self.body.tap.return_value = False
        for _ in range(2):
            self.assertTrue(self.deploy.step(result))
            self.assertTrue(self.deploy.shopped)
            self.assertEqual(self.deploy.before, (3, 3))
            self.assertEqual(self.deploy.tried, {2})
            self.assertEqual(self.market.owned, {"景元": 3})
        with self.assertRaises(Stuck):
            self.deploy.step(result)
        self.assertEqual(self.actions(), ["繼續挑戰", "繼續挑戰"])

    def test_round_continue_resets_only_after_successful_send(self):
        result = self.round_result()
        self.deploy.shopped, self.deploy.before = True, (3, 3)
        self.deploy.tried.add(2)
        self.market.purchase_uncertain = True
        self.market.fresh = Mock(wraps=self.market.fresh)
        self.body.tap.side_effect = [False, True]
        self.deploy.step(result)
        self.market.fresh.assert_not_called()
        self.assertTrue(self.market.purchase_uncertain)
        self.deploy.step(result)
        self.market.fresh.assert_called_once()
        self.assertFalse(self.market.purchase_uncertain)
        self.assertFalse(self.deploy.shopped)
        self.assertIsNone(self.deploy.before)
        self.assertFalse(self.deploy.tried)
        self.assertTrue(all(c.kwargs.get("strict") is True for c in self.body.tap.call_args_list))

    def test_end_of_the_match_starts_over_clean(self):
        self.market.owned["景元"] = 3
        view = screen(("對局結束", 780, 140), ("返回貨幣戰爭", 780, 655))
        self.assertEqual(self.respond.step(view), "deployment")
        self.deploy.step(view)
        self.assertEqual(self.actions(), ["返回貨幣戰爭"])
        self.assertFalse(self.market.owned)
        self.assertIsNone(finished(screen(("返回貨幣戰爭", 780, 200))))

    def test_unsent_result_return_does_not_reset_match(self):
        self.market.owned["景元"] = 3
        result = screen(("對局結束", 780, 140), ("返回貨幣戰爭", 780, 655))
        self.body.tap.side_effect = [False, True]
        self.deploy.step(result)
        self.assertFalse(self.deploy.over)
        self.assertEqual(self.market.owned["景元"], 3)
        self.deploy.step(result)
        self.assertTrue(self.deploy.over)
        self.assertFalse(self.market.owned)

    def test_faded_or_covered_finish_not_recognized(self):
        for flag in ("dark", "dim"):
            frame = screen(("對局結束", 780, 140), ("返回貨幣戰爭", 780, 655))
            setattr(frame, flag, True)
            self.assertIsNone(finished(frame))
        for title in ("獲得物品", "請選擇獎勵", "確認", "NT$330"):
            frame = screen(("對局結束", 780, 140), ("返回貨幣戰爭", 780, 655), (title, 780, 95))
            self.assertIsNone(finished(frame))

    def test_goes_short_only_after_shopping_and_confirms_only_that_question(self):
        board = stage({("前", 0): (1, 1), ("前", 1): (2, 1), ("後", 0): (3, 1)}, limit=5)
        self.deploy.shopped = True
        asking = screen(("可出戰角色人數未達上限，是否確認出戰？", 780, 300), ("取消", 600, 549), ("確認", 960, 549))
        self.body.until = lambda test, seconds: test(asking)
        self.deploy.step(board)
        self.assertEqual(self.actions(), ["出戰", "確認"])
        self.body.run.ask.assert_not_called()
        self.body.tap.reset_mock()
        opening = iter([screen(("可出戰角色人數未達上限，是否確認出戰？", 779, 340)), asking])      # 先只有問句，按鈕晚一點才出現
        self.body.until = lambda test, seconds: next((v for v in map(test, opening) if v), None)
        self.deploy.last = None
        self.deploy.step(board)
        self.assertEqual(self.actions(), ["出戰", "確認"])
        self.body.tap.reset_mock()
        other = screen(("是否消耗160星瓊？", 780, 300), ("取消", 600, 549), ("確認", 960, 549))
        self.body.until = lambda test, seconds: test(other)
        self.deploy.last = None
        with self.assertRaises(PlayerDecision):
            self.deploy.step(board)
        self.assertEqual(self.actions(), ["出戰"])

    @staticmethod
    def short_prompt(*extra, question="可出戰角色人數未達上限，是否確認出戰？", cancel=True):
        labels = [(question, 780, 330), ("確認", 960, 549)]
        if cancel:
            labels.append(("取消", 600, 549))
        return screen(*labels, *extra)

    def test_the_recorded_short_team_question(self):

        fading = screen(("2/5", 765, 162), ("連擊", 173, 188), ("提示", 780, 260), ("可出戰角色人數未達上限，是否確認出戰？", 779, 340),
                        ("本局不再提示", 801, 419), ("出戰", 1411, 480), ("42", 1355, 603), ("商店", 1332, 655))
        asking = screen(("提示", 780, 256), ("可出戰角色人數未達上限，是否確認出戰？", 778, 336), ("本局不再提示", 800, 413),
                        ("取消", 606, 470), ("確認", 955, 470))
        frames = iter((fading, asking))
        self.body.until = lambda test, seconds: next((v for v in map(test, frames) if v), None)
        self.assertTrue(self.deploy._short("出戰", "缺人"))
        self.assertEqual(self.actions(), ["出戰", "確認"])
        self.assertIs(self.body.tap.call_args.args[0], asking.texts[-1])


    def test_short_team_waits_for_clear_prompt_and_never_confirms_faded_frames(self):
        for attr in ("dark", "dim"):
            with self.subTest(attr=attr):
                self.body.tap.reset_mock()
                self.deploy.last = None
                frame = self.short_prompt()
                setattr(frame, attr, True)
                self.body.until = lambda test, seconds: test(frame)
                with self.assertRaises(Stuck):
                    self.deploy._short("出戰", "缺人")
                self.assertEqual(self.actions(), ["出戰"])
                self.body.tap.reset_mock()
                self.deploy.last = None
                fresh = self.short_prompt(question="可出战角色人数未达上限，是否确认出战？")
                frames = iter((frame, fresh))
                self.body.until = lambda test, seconds: next((v for v in map(test, frames) if v), None)
                self.deploy._short("出戰", "缺人")
                self.assertIs(self.body.tap.call_args.args[0], fresh.texts[1])
                self.assertEqual(self.actions(), ["出戰", "確認"])

    def test_short_team_blocks_foreign_overlays_even_with_old_prompt(self):
        for extra in (
            ("獲得物品", 780, 150), ("請選擇獎勵", 780, 65),
            ("知道了", 800, 654), ("確認", 780, 650),
            ("是否兌換光錐？", 780, 370), ("是否繼續其他選擇？", 780, 374),
        ):
            with self.subTest(extra=extra):
                self.body.tap.reset_mock()
                self.deploy.last = None
                page = self.short_prompt(extra)
                self.body.until = lambda test, seconds: test(page)
                with self.assertRaises(PlayerDecision):
                    self.deploy._short("出戰", "缺人")
                self.assertEqual(self.actions(), ["出戰"])

    def test_short_team_requires_own_paired_buttons_and_full_question(self):
        for page in (
            self.short_prompt(cancel=False),
            self.short_prompt(question="可出戰角色人數未達上限"),
            screen(("可出戰角色人數未達上限，是否確認出戰？", 780, 330),
                   ("取消", 950, 549), ("確認", 615, 549)),
            screen(("可出戰角色人數未達上限，是否確認出戰？", 780, 330),
                   ("取消", 600, 650), ("確認", 960, 650)),
        ):
            with self.subTest(page=page.joined()):
                self.body.tap.reset_mock()
                self.deploy.last = None
                self.body.until = lambda test, seconds: test(page)
                with self.assertRaises((Stuck, PlayerDecision)):
                    self.deploy._short("出戰", "缺人")
                self.assertEqual(self.actions(), ["出戰"])

    def test_short_team_does_not_confirm_when_surface_changed(self):
        for attr, value in (("map", object()), ("fighting", True), ("more", True)):
            with self.subTest(attr=attr):
                self.body.tap.reset_mock()
                self.deploy.last = None
                page = self.short_prompt()
                setattr(page, attr, value)
                self.body.until = lambda test, seconds: test(page)
                with self.assertRaises((Stuck, PlayerDecision)):
                    self.deploy._short("出戰", "缺人")
                self.assertEqual(self.actions(), ["出戰"])

    def test_short_team_interrupted_confirmation_checks_new_prompt(self):
        good = self.short_prompt()
        unexpected = screen(("獲得物品", 780, 150), ("確認", 960, 549))
        frames = iter((good, unexpected))
        self.body.until = lambda test, seconds: test(next(frames))
        self.body.tap.side_effect = [True, False]
        with self.assertRaises(PlayerDecision):
            self.deploy._short("出戰", "缺人")
        self.assertEqual(self.actions(), ["出戰", "確認"])

    def test_short_team_split_question_and_interrupted_second_try(self):
        first = self.short_prompt()
        second = screen(("提示", 780, 260), ("可出战角色人数未达上限，", 780, 330),
                        ("是否确认出战？", 780, 360), ("取消", 600, 549), ("确认", 965, 549))
        frames = iter((first, second))
        self.body.until = lambda test, seconds: test(next(frames))
        self.body.tap.side_effect = [True, False, True]
        self.assertTrue(self.deploy._short("出戰", "缺人"))
        self.assertEqual(self.actions(), ["出戰", "確認", "确认"])
        self.assertIs(self.body.tap.call_args.args[0], second.texts[-1])
        self.assertTrue(all(c.kwargs.get("strict") for c in self.body.tap.call_args_list))

    def test_short_team_direct_battle_and_unsent_entry_are_safe(self):
        battle = screen()
        battle.fighting = True
        self.body.until = lambda test, seconds: test(battle)
        self.assertTrue(self.deploy._short("出戰", "缺人"))
        self.assertEqual(self.actions(), ["出戰"])
        self.body.tap.reset_mock()
        self.body.tap.return_value = False
        self.body.until = Mock()
        self.assertTrue(self.deploy._short("出戰", "缺人"))
        self.body.until.assert_not_called()
        self.assertEqual(self.actions(), ["出戰"])

    def test_desktop_is_untouched(self):
        view = screen(("請選擇投資策略", 780, 66), ("確認", 780, 661), ("返回貨幣戰爭", 780, 655))
        view.layout = Desk(1560)
        self.assertIsNone(self.market.choice(view))
        self.assertIsNone(finished(view))
        self.assertIsNone(settlement(view))


if __name__ == "__main__":
    unittest.main()

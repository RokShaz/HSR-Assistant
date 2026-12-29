from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from bot import clock
from bot.body import Body, PlayerDecision, Stop, Stuck
from bot.chores import Chores
from bot.claims import Claims
from bot.deployment import Deployment
from bot.layout import Touch
from bot.ocr import Text
from bot.play import Play
from bot.respond import Responder
from bot.view import View


def screen(*labels, width=1560):
    v = View(np.zeros((720, width, 3), dtype=np.uint8), Touch(width), None)
    v.texts = [Text(text, x-30, y-12, x+30, y+12) for text, x, y in labels]
    v.dark = v.dim = v.fighting = v.more = False
    v.close = v.map = None
    v.options = []
    return v


def choice(*, cancel=True, title="請選擇獎勵"):
    labels = [(title, 780, 65), ("憶持光匣", 780, 105), ("確認", 1000, 647)]
    if cancel:
        labels.append(("取消", 566, 646))
    return screen(*labels)


def gold(v, x, y):
    v.image[y-17:y+17, x-40:x+40] = (250, 195, 76)
    v.reader = Mock()
    v.reader.line.return_value = "領取", .98


class Session(unittest.TestCase):
    def setUp(self):
        self.body = b = Body(Mock(layout=Touch(1560)), None, Mock())
        b.look, b.sleep, b.tap, b.drag = Mock(), Mock(), Mock(return_value=True), Mock(return_value=True)
        b.same = Mock(return_value=True)
        self.respond = Responder(b)
        self.play = Play(b, Mock(respond=self.respond))
        self.claims = Claims(b, Chores(b), self.play)

    def actions(self):
        return [getattr(c.args[0], "text", c.args[0]) for c in self.body.tap.call_args_list]

    def gone(self, *views):
        """讀這幾張畫面的字的時候，遊戲已經換成別的畫面：點之前再看一眼就會發現，那一下不會點出去。真的點出去的記在 sent。"""
        self.sent, changed = [], lambda on: any(on is v for v in views)

        def tap(where, *args, on=None, **options):
            self.body.gone = changed(on)
            if not self.body.gone:
                self.sent.append(where)
            return not self.body.gone
        self.body.tap.side_effect = tap
        self.body.same.side_effect = lambda on, *spots: not changed(on)


class Rewards(Session):
    def test_choose_one_cancels_then_does_not_reopen(self):
        sign = screen(("循星歸程", 180, 26), ("令領取", 930, 452), ("已領取", 650, 452))
        gold(sign, 930, 452)
        sign.close = (1448, 38)
        self.body.look.side_effect = [sign, choice(), sign, sign]
        self.assertEqual(self.claims.sweep(), 0)
        self.assertEqual(self.actions(), ["令領取", "取消"])
        self.assertTrue(self.claims.deferred)

    def test_golden_button_in_the_guide_is_read_again(self):
        """指南的行動摘要：金色按鈕的小圖示黏在字上，要再讀一次；別的頁面不這樣做。"""
        page = screen(("星際和平指南", 180, 20), ("行動摘要", 180, 48), ("令領取", 1230, 250))
        gold(page, 1230, 250)
        self.body.look.side_effect = [page, screen(("獲得物品", 780, 150)), screen(("獲得物品", 780, 150)), screen(("星際和平指南", 180, 20))]
        self.assertEqual(self.claims.sweep(), 1)
        self.assertEqual(self.actions()[:1], ["令領取"])
        other = screen(("合成", 180, 20), ("令領取", 1230, 250))
        gold(other, 1230, 250)
        self.body.tap.reset_mock()
        self.body.look.side_effect = [other]
        self.assertEqual(self.claims.sweep(), 0)
        self.body.tap.assert_not_called()

    def test_other_days_are_claimed_when_one_day_is_a_choice(self):
        """三日簽到：第二天是自選光錐，玩家還沒選。第三天的照樣要領到，不能每次都停在第二天。"""
        def sign(*days):
            v = screen(("循星歸程", 180, 26), *(("領取", x, 452) for x in days))
            v.close = (1448, 38)
            return v
        prize = screen(("獲得物品", 780, 150))
        for late in (False, True):           # 自選匣可能慢一拍才打開
            self.body.tap.reset_mock()
            self.body.look.side_effect = [sign(930, 1210), *([sign(930, 1210)] if late else []), choice(), sign(930, 1210),
                                          sign(931, 1210), prize, prize, sign(930)]
            self.assertEqual(self.claims.sweep(), 1)
            self.assertEqual([getattr(c.args[0], "x", c.args[0]) for c in self.body.tap.call_args_list], [930, 566, 1210, "blank"])

    def test_recheck_when_overlay_masks_cancel(self):
        v = screen(("循星歸程", 180, 26))
        v.close = (1448, 38)
        self.body.look.side_effect = [choice(title="请选择奖励"), v]
        self.assertEqual(self.respond.step(choice(cancel=False, title="請進擇獎勵")), "deferred")
        self.assertEqual(self.actions(), ["取消"])

    def test_choice_page_without_a_readable_heading_is_not_confirmed(self):
        """標題剛好被擋住：最下面一排同時有取消和確認的是整頁的選擇，不能當成一般詢問按確認。"""
        sign = screen(("循星歸程", 180, 26), ("領取", 930, 452))
        sign.close = (1448, 38)
        hidden = screen(("光錐名稱", 400, 300), ("取消", 566, 646), ("確認", 1000, 647))
        self.body.look.side_effect = [sign, hidden, sign, sign]
        self.assertEqual(self.claims.sweep(), 0)
        self.assertEqual(self.actions(), ["領取", "取消"])
        self.body.tap.reset_mock()
        ask = screen(("要領取這些獎勵嗎", 780, 300), ("取消", 624, 504), ("確認", 967, 504))     # 一般詢問的位置
        self.body.look.side_effect = [sign, ask, screen(("循星歸程", 180, 26))]
        self.claims.sweep()
        self.assertEqual(self.actions(), ["領取", "確認"])

    def test_missing_cancel_is_not_consent(self):
        self.body.look.return_value = choice(cancel=False)
        with self.assertRaises(Stuck):
            self.claims.sweep()
        self.body.tap.assert_not_called()
        self.assertLessEqual(self.body.look.call_count, 4)

    def test_failed_exit_never_taps_a_second_button(self):
        self.body.until = Mock(return_value=None)
        with self.assertRaisesRegex(Stuck, "未確認離開"):
            self.respond.step(choice())
        self.assertEqual(self.actions(), ["取消"])

    def test_player_interruption_during_choice(self):
        """玩家碰了螢幕，這一下就不會點出去。要重新看一次再按，不能整個工作停掉，也不能改按確認。"""
        done = screen(("循星歸程", 180, 26))
        done.close = (1448, 38)
        self.body.tap.side_effect = [False, True]
        self.body.look.side_effect = [choice(), done]
        self.assertEqual(self.respond.step(choice()), "deferred")
        self.assertEqual(self.actions(), ["取消", "取消"])
        self.body.tap.reset_mock()
        self.body.tap.side_effect, self.body.tap.return_value = None, False
        self.body.look.side_effect, self.body.look.return_value = None, choice()
        with self.assertRaises(Stuck):
            self.respond.step(choice())
        self.assertEqual(set(self.actions()), {"取消"})

    def test_report_deferred_instead_of_no_reward(self):
        def wait():
            self.claims.deferred = True
            return "沒有新的"
        self.claims.comeback = wait
        self.respond.home = Mock()
        self.assertEqual(self.claims.all(["comeback"]), [("回歸活動", "自選獎勵留給你決定")])

    def test_activity_tab_waits_for_clear_new_position(self):
        for title in ("旅情事記", "循星歸程"):
            for attr in ("dark", "dim"):
                with self.subTest(title=title, attr=attr):
                    old = screen((title, 180, 26), ("繁花夢境", 150, 220))
                    new = screen((title, 180, 26), ("繁花夢境", 150, 420))
                    setattr(old, attr, True)
                    self.body.view = old
                    self.body.seen_at = clock.now()
                    self.body.look.side_effect = [new]
                    self.body.tap.reset_mock()
                    self.assertTrue(self.claims._tab(self.claims._named("繁花夢境", title)))
                    self.body.tap.assert_called_once()
                    self.assertEqual(self.body.tap.call_args.args, ((150, 420),))
                    self.assertTrue(self.body.tap.call_args.kwargs["strict"])
                    self.assertIs(self.body.tap.call_args.kwargs["on"], new)

    def test_activity_tab_persistent_loading_never_aims(self):
        for title in ("旅情事記", "循星歸程"):
            for attr in ("dark", "dim"):
                with self.subTest(title=title, attr=attr):
                    page = screen((title, 180, 26), ("繁花夢境", 150, 220))
                    setattr(page, attr, True)
                    self.body.view = page
                    self.body.seen_at = clock.now()
                    self.body.look.return_value = page
                    self.body.tap.reset_mock()
                    self.assertFalse(self.claims._tab(self.claims._named("繁花夢境", title)))
                    self.body.tap.assert_not_called()

    def test_activity_tab_wait_still_checks_late_modal(self):
        old = screen(("旅情事記", 180, 26), ("繁花夢境", 150, 220))
        old.dim = True
        late = screen(("旅情事記", 180, 26), ("繁花夢境", 150, 420), ("確認", 780, 490))
        self.body.view = old
        self.body.seen_at = clock.now()
        self.body.look.side_effect = [late]
        self.body.tap.reset_mock()
        with self.assertRaises(PlayerDecision):
            self.claims._tab(self.claims._named("繁花夢境", "旅情事記"))
        self.body.tap.assert_not_called()

    def test_suspected_payment_loading_blocks_activity_tab(self):
        page = screen(("旅情事記", 180, 26), ("繁花夢境", 150, 220), ("NT$330", 780, 320))
        self.respond.fight_since = clock.now()
        self.body.view, self.body.seen_at = page, clock.now()
        self.body.look.return_value = page
        self.body.tap.reset_mock()
        with self.assertRaises(PlayerDecision):
            self.claims._tab(self.claims._named("繁花夢境", "旅情事記"))
        self.body.tap.assert_not_called()

    def test_suspected_payment_loading_does_not_close_receipt(self):
        page = screen(("旅情事記", 180, 26), ("領取", 930, 452))
        suspect = screen(("獲得物品", 780, 150), ("NT$330", 780, 320),
                         ("點選空白處關閉", 780, 648))
        self.respond.fight_since = clock.now()
        self.body.look.side_effect = [page, suspect, suspect, screen(("旅情事記", 180, 26))]
        with self.assertRaises(PlayerDecision):
            self.claims.sweep()
        self.assertEqual(self.actions(), ["領取"])

    def _turning_from(self):
        first = screen(("旅情事記", 175, 28), ("繁花夢境", 1000, 160))
        from bot.ocr import Text
        first.texts[1] = Text("繁花夢境", 920, 140, 1080, 180)
        self.body.view = first
        return first

    def test_event_turn_does_not_return_earlier_picture_after_loading(self):
        for attr in ("dark", "dim", "missing"):
            with self.subTest(attr=attr):
                self._turning_from()
                picture = screen(("旅情事記", 175, 28))
                later = screen() if attr == "missing" else screen(("旅情事記", 175, 28))
                if attr != "missing":
                    setattr(later, attr, True)
                self.body.look.side_effect = [picture] + [later] * 6
                self.assertIsNone(self.claims._turned("夏日慶典"))
                self.body.tap.assert_not_called()

    def test_event_turn_checks_unknown_overlay_on_new_page(self):
        for title in ("開場好禮", "", "其他頁"):
            with self.subTest(title=title):
                self._turning_from()
                late = screen(*([(title, 175, 28)] if title else []), ("確認", 780, 490))
                self.body.look.side_effect = [late] * 7
                with self.assertRaises(PlayerDecision):
                    self.claims._turned("開場好禮")
                self.body.tap.assert_not_called()

    def test_event_turn_refused_last_frame_discards_earlier_picture(self):
        self._turning_from()
        picture = screen(("旅情事記", 175, 28))
        refused = screen(("旅情事記", 175, 28))
        self.body.look.side_effect = [picture] * 6 + [refused]
        self.claims._blocked = Mock(side_effect=[False] * 6 + [True])
        self.assertIsNone(self.claims._turned("夏日慶典"))
        self.body.tap.assert_not_called()

    def test_event_turn_world_with_late_confirmation_waits_for_player(self):
        self._turning_from()
        late = screen(("確認", 780, 490))
        late.map = object()
        self.body.look.side_effect = [late]
        with self.assertRaises(PlayerDecision):
            self.claims._turned("夏日慶典")
        self.body.tap.assert_not_called()

    def test_event_turn_still_accepts_clean_banner_or_latest_picture(self):
        self._turning_from()
        banner = screen(("開場好禮", 175, 28))
        self.body.look.side_effect = [banner]
        self.assertIs(self.claims._turned("開場好禮"), banner)
        self._turning_from()
        frames = [screen(("旅情事記", 175, 28)) for _ in range(7)]
        self.body.look.side_effect = frames
        self.assertIs(self.claims._turned("夏日慶典"), frames[-1])
        self.body.tap.assert_not_called()

    def test_event_scroll_rechecks_payment_after_cancelling(self):
        refused = screen(("旅情事記", 175, 28), ("NT$330", 780, 340), ("取消", 560, 490))
        late = screen(("旅情事記", 175, 28), ("NT$330", 780, 340))
        self.body.look.side_effect = [refused, late]
        with self.assertRaises(PlayerDecision):
            self.claims._scroll_events()
        self.assertEqual(self.actions(), ["取消"])
        self.body.drag.assert_not_called()

    def test_event_scroll_resumes_after_clear_hub(self):
        refused = screen(("旅情事記", 175, 28), ("NT$330", 780, 340), ("取消", 560, 490))
        ready = screen(("旅情事記", 175, 28))
        for attr in ("dark", "dim"):
            with self.subTest(attr=attr):
                loading = screen(("旅情事記", 175, 28))
                setattr(loading, attr, True)
                self.body.tap.reset_mock()
                self.body.drag.reset_mock()
                self.body.look.side_effect = [refused, loading, ready]
                self.assertTrue(self.claims._scroll_events())
                self.assertEqual(self.actions(), ["取消"])
                self.body.drag.assert_called_once()

    def test_event_list_does_not_record_stale_paid_tabs(self):
        ready = screen(("旅情事記", 175, 28))
        self.claims._open_events = Mock()
        self.claims._scroll_events = Mock(return_value=True)
        for attr in ("dark", "dim"):
            with self.subTest(attr=attr):
                loading = screen(("旅情事記", 175, 28), ("重逢簽到禮包", 150, 220))
                setattr(loading, attr, True)
                self.body.look.side_effect = iter([ready, loading] + [ready]*12)
                self.assertNotIn("付費分頁", self.claims.events())
                self.body.tap.assert_not_called()

    def test_event_list_persistent_loading_is_not_empty_list(self):
        ready = screen(("旅情事記", 175, 28))
        loading = screen(("旅情事記", 175, 28))
        loading.dim = True
        self.claims._open_events = Mock()
        self.claims._scroll_events = Mock(return_value=True)
        self.body.look.side_effect = [ready] + [loading]*12
        with self.assertRaises(Stuck):
            self.claims.events()
        self.claims._scroll_events.assert_not_called()
        self.body.tap.assert_not_called()

    def test_event_search_does_not_read_old_tabs_or_ignore_late_payment(self):
        ready = screen(("旅情事記", 175, 28))
        old = screen(("旅情事記", 175, 28), ("夏日慶典", 150, 220))
        old.dark = True
        late = screen(("旅情事記", 175, 28), ("NT$330", 780, 340))
        self.claims._open_events = Mock()
        self.claims._tab = Mock(return_value=False)
        self.claims._scroll_events = Mock(return_value=False)
        self.body.look.side_effect = [ready, old, late]
        with self.assertRaises(PlayerDecision):
            self.claims._enter_event("夏日慶典")
        self.claims._tab.assert_not_called()
        self.claims._scroll_events.assert_not_called()

    def test_open_event_hub_waits_for_clear_frame(self):
        for attr in ("dark", "dim"):
            with self.subTest(attr=attr):
                loading = screen(("旅情事記", 175, 28))
                setattr(loading, attr, True)
                ready = screen(("旅情事記", 175, 28))
                self.respond.home = Mock(return_value=True)
                self.play.open_events = Mock()
                checked = []
                def until(check, seconds):
                    for view in (loading, ready):
                        checked.append(view)
                        if check(view):
                            return True
                self.body.until = Mock(side_effect=until)
                self.claims._open_events()
                self.assertEqual(checked, [loading, ready])
                self.play.open_events.assert_called_once_with()

    def test_open_event_hub_persistent_loading_does_not_recover_blindly(self):
        for attr in ("dark", "dim"):
            with self.subTest(attr=attr):
                page = screen(("旅情事記", 175, 28))
                setattr(page, attr, True)
                self.respond.home = Mock(return_value=True)
                self.play.open_events = Mock()
                self.body.until = Mock(side_effect=lambda check, seconds: check(page))
                with self.assertRaises(Stuck):
                    self.claims._open_events()
                self.respond.home.assert_called_once_with(40)
                self.play.open_events.assert_called_once_with()

    def test_open_event_hub_late_unknown_dialog_on_wrong_page_stops(self):
        late = screen(("正在換頁", 175, 28), ("確認", 780, 490))
        good = screen(("旅情事記", 175, 28))
        self.respond.home = Mock(return_value=True)
        self.play.open_events = Mock()
        frames = iter([late, good])
        self.body.until = Mock(side_effect=lambda check, seconds: check(next(frames)))
        with self.assertRaises(PlayerDecision):
            self.claims._open_events()
        self.respond.home.assert_called_once_with(40)
        self.play.open_events.assert_called_once_with()

    def test_unrelated_close_icon_not_an_event_page(self):
        other = screen(("循星歸程", 175, 28))
        other.close = (1448, 38)
        events = screen(("旅情事記", 175, 28))
        self.respond.home = Mock(return_value=True)
        self.play.open_events = Mock()
        self.body.until = Mock(side_effect=lambda check, seconds: check(events if self.play.open_events.call_count == 2 else other))
        self.claims._open_events()
        self.assertEqual(self.respond.home.call_count, 2)
        self.play.open_events.assert_called_with(menu=True)

    def test_code_outcomes_and_retry(self):
        for message, state in (("兌換碼已被使用", "used"), ("兑换码已过期", "expired"), ("兌換碼無效", "no"),
                               ("網路異常，稍後重試", "net"), ("開拓等級已達上限", None), ("兌換成功", "ok")):
            self.assertEqual(self.claims._result(screen((message, 777, 444))), state)
        self.claims.get = lambda: [{"code": str(i), "server": "global", "expires_at": "2099-01-01"} for i in range(5)]
        self.claims._redeem = Mock(side_effect=["used", "expired", "no", "net"])
        answer = self.claims.codes()
        self.assertIn("成功 0 個，已使用 1 個，已過期 1 個，無效或達上限 1 個", answer)
        self.assertIn("網路異常", answer)
        self.assertEqual(self.claims.memo["codes"], {"0": "no", "1": "no", "2": "no"})

    def test_recheck_gold_only(self):
        v = screen(("每日實訓", 180, 50), ("令页耳取又", 385, 581), ("已領取", 640, 581),
                   ("待領取", 895, 581), ("前往", 1146, 581))
        gold(v, 385, 581)
        self.assertEqual(Chores(self.body)._training_claim(v), v.texts[1])
        v.reader.line.return_value = "前往", .99
        self.assertIsNone(Chores(self.body)._training_claim(v))
        v.image[:] = 215
        v.reader.line.return_value = "領取", .99
        self.assertIsNone(Chores(self.body)._training_claim(v))

    def test_menu_waits_before_scrolling(self):
        c = Chores(self.body)
        c.home = Mock()
        world = screen()
        world.map = object()
        self.body.look.side_effect = [world, screen(("好友", 1230, 340), ("合成", 1100, 340)),
                                      screen(("好友", 1230, 340), ("委托", 1340, 340)),
                                      screen(("委託", 160, 40), ("派遣中", 950, 500))]
        self.assertEqual(c._dispatch(), "派遣中")
        self.body.drag.assert_not_called()

    def test_lower_menu_scrolls_back_to_top(self):
        c = Chores(self.body)
        c.home = Mock()
        world = screen()
        world.map = object()
        self.body.look.side_effect = [world, screen(("版本重點", 1330, 560), ("帳號設定", 1120, 560)),
                                      screen(("委託", 1340, 340), ("好友", 1230, 340)),
                                      screen(("委託", 160, 40), ("派遣中", 950, 500))]
        self.assertEqual(c._dispatch(), "派遣中")
        drag = self.body.drag.call_args.args
        self.assertGreater(drag[3], drag[1])


def lineup(amount="2/5", go="出戰", bench=(3,), width=1560):
    mid = width // 2
    v = screen(("備戰階段", mid-349, 21), ("後台區域", mid, 385), (amount, mid-14, 162),
               (go, width-130, 480), ("商店", width-225, 655), width=width)
    v.image[:] = (37, 36, 105)
    for x in (mid-152, mid-50):
        v.image[236:296, x-30:x] = 195
    for index in bench:
        x = mid - 434 + index * 104
        v.image[566:626, x-30:x] = 180
        v.image[552:580, x+20:x+43] = 18
        v.image[554:564, x+24:x+32] = 230
        v.image[630:635, x-5:x+5] = (250, 210, 120)
    return v


class Preparation(Session):
    def setUp(self):
        super().setUp()
        self.respond.event = True
        self.deploy = Deployment(self.body)

    def test_shop_prices_are_not_dialogue(self):
        v = screen(("備戰階段", 219, 39), ("收起", 1332, 656), ("出戰", 1411, 480), ("3", 1135, 236))
        v.options = [(v.texts[-1], "option")]
        self.assertEqual(self.respond.step(v), "deployment")
        self.deploy.step(v)
        self.assertEqual(self.actions(), ["收起"])

    def test_deploy_one_then_recheck_full_team(self):
        self.deploy.step(lineup("i2/3"))
        self.body.drag.assert_called_once_with(658, 596, 830.5, 266, .65)
        self.body.tap.assert_not_called()
        self.deploy.step(lineup("3/3"))
        self.assertEqual(self.actions(), ["出戰"])

    def test_actual_event_loop_handles_board_before_generic_buttons(self):
        self.body.look.side_effect = [lineup("2/3"), lineup("3/3"), Stop()]
        self.play._page = Mock()
        with self.assertRaises(Stop):
            self.play._loop("貨幣戰爭", "", lambda: True, None, 1)
        self.assertFalse(self.respond.event)
        self.play._page.assert_not_called()
        self.body.drag.assert_called_once()
        self.assertEqual(self.actions(), ["出戰"])

    def test_scaled_horizontally_and_reserve_not_item(self):
        v = lineup(width=1280)
        v.image[565:625, 180:218] = 210
        self.deploy.step(v)
        self.body.drag.assert_called_once_with(518, 596, 690.5, 266, .65)

    def test_check_count_in_separate_crop(self):
        v = lineup("15/5", "選擇主角")
        v.reader = Mock()
        v.reader.line.return_value = "5/5", .99
        self.deploy.step(v)
        self.assertEqual(self.actions(), ["選擇主角"])

    def test_unknown_count_and_unverified_layout_do_not_launch(self):
        self.deploy.step(lineup("15/5"))
        self.deploy.step(lineup("1/5"))
        self.body.tap.assert_not_called()
        self.body.drag.assert_not_called()
        self.body.run.ask.assert_called_once()

    def test_never_sell_or_move_while_dragging(self):
        v = lineup()
        v.texts.append(Text("出售", 1400, 550, 1450, 580))
        self.deploy.step(v)
        self.body.tap.assert_not_called()
        self.body.drag.assert_not_called()

    def test_failed_deployment_is_bounded_without_buying(self):
        now = [100.]
        with patch("bot.clock.now", lambda: now[0]):
            v = lineup()
            self.deploy.step(v)
            now[0] += 2
            self.deploy.step(v)
            self.body.run.ask.assert_not_called()
            self.body.drag.assert_called_once()
            now[0] += 3
            self.deploy.step(v)
            now[0] += 5
            self.deploy.step(v)
            self.assertEqual(self.body.drag.call_count, 2)
            self.body.run.ask.assert_called_once()
            with self.assertRaises(Stuck):
                for _ in range(3):
                    now[0] += 5
                    self.deploy.step(v)
            self.body.run.ask.assert_called_once()
        self.body.tap.assert_not_called()

    def test_late_count_never_moves_second_reserve(self):
        for sent in (False, True):
            with self.subTest(sent=sent):
                self.body.drag.reset_mock()
                self.body.tap.reset_mock()
                self.body.drag.return_value = sent
                self.body.look.side_effect = [lineup("2/3", bench=(3, 4)), screen(("確認", 990, 490)),
                                              lineup("2/3", bench=(3, 4)), lineup("3/3"), Stop()]
                with self.assertRaises(Stop):
                    self.play._loop("貨幣戰爭", "", lambda: True, None, 2)
                self.body.drag.assert_called_once()
                self.assertEqual(self.actions(), ["出戰"])
                self.body.run.ask.assert_not_called()

    def test_reposition_from_current_board_only(self):
        now = [100.]
        with patch("bot.clock.now", lambda: now[0]):
            self.body.drag.return_value = False
            self.deploy.step(lineup("2/5", bench=(3,)))
            now[0] += 5
            self.deploy.step(lineup("2/5", bench=(5,)))
            self.assertEqual([c.args[0] for c in self.body.drag.call_args_list], [658, 866])
            now[0] += 5
            self.deploy.step(lineup("2/5", bench=(6,)))
            self.body.run.ask.assert_called_once()
            self.assertEqual(self.body.drag.call_count, 2)
            self.body.tap.assert_not_called()

    def test_after_drag_does_not_guess_when_board_disappears(self):
        now = [100.]
        self.body.sleep.side_effect = lambda seconds: now.__setitem__(0, now[0] + seconds)
        self.body.look.side_effect = [lineup()] + [screen(("確認", 990, 510))] * 30
        with patch("bot.clock.now", lambda: now[0]), self.assertRaisesRegex(Stuck, "補位"):
            self.play.page("貨幣戰爭", "", lambda: True)
        self.assertLess(now[0], 112)
        self.body.drag.assert_called_once()
        self.body.tap.assert_not_called()

    def test_income_last_letter_requires_position_and_result(self):
        def result(y, title="挑戰結束"):
            return screen((title, 780, 110), ("金幣收入總質", 480, y), ("繼續挑戰", 780, 655))
        self.assertFalse(self.deploy.step(result(90)))
        self.assertFalse(self.deploy.step(result(385, "當前挑戰")))
        self.assertTrue(self.deploy.step(result(385)))
        self.assertEqual(self.actions(), ["繼續挑戰"])

    def test_moving_board_is_waited_by_seconds(self):
        """換頁的動畫裡按鈕還沒出來。辨識快的手機三張畫面才兩秒多，不能就此放棄；一直不動才停。"""
        now = [100.0]
        self.body.sleep.side_effect = lambda seconds: now.__setitem__(0, now[0] + seconds)
        with patch("bot.deployment.clock.now", lambda: now[0]):
            deploy = Deployment(self.body)
            for _ in range(8):
                deploy.step(lineup("5/5", go=""))
            deploy.step(lineup("5/5"))
            self.assertEqual(self.actions(), [(400.0, 345.0), "出戰"])          # 等到一半點一次沒有格子的地方，收起可能蓋著的說明
            stopped = now[0]
            with self.assertRaises(Stuck):
                for _ in range(40):
                    deploy.step(lineup("5/5", go=""))
            self.assertLess(now[0] - stopped, 15)

    def test_same_button_in_every_round_is_not_a_dead_button(self):
        """商店不會每一輪都自己打開，所以可能連著幾輪都只按「出戰」。"""
        now = [100.0]
        with patch("bot.deployment.clock.now", lambda: now[0]):
            deploy = Deployment(self.body)
            for _ in range(4):
                deploy.step(lineup("5/5"))
                now[0] += 60
            self.assertEqual(self.actions(), ["出戰"] * 4)
            with self.assertRaises(Stuck):
                for _ in range(4):
                    deploy.step(lineup("5/5"))
                    now[0] += 2
            self.assertEqual(self.actions(), ["出戰"] * 6)

    def test_short_party_prompt_is_never_confirmed(self):
        for question in ("可出戰角色人數未達上限，是否確認出戰？", "可出战角色人数未达上限，是否确认出战？"):
            v = screen((question, 780, 330), ("取消", 600, 472), ("確認", 955, 472))
            self.assertEqual(self.respond.step(v), "short_team")
        self.assertEqual(self.actions(), ["取消", "取消"])

    def test_no_cancel_on_short_team(self):
        """視窗剛跳出來時只有問句，按鈕晚半秒才出現：多看三次，還是沒有「取消」才停。"""
        half = screen(("提示", 780, 260), ("可出戰角色人數未達上限，是否確認出戰？", 779, 340))
        self.assertEqual([self.respond.step(half) for _ in range(2)], ["short_team"] * 2)
        self.respond.step(screen(("可出戰角色人數未達上限，是否確認出戰？", 780, 336), ("取消", 615, 470), ("確認", 966, 468)))
        self.assertEqual(self.actions(), ["取消"])
        self.body.tap.reset_mock()
        with self.assertRaises(Stuck):
            for _ in range(4):
                self.respond.step(screen(("可出戰角色人數未達上限", 780, 330), ("確認", 955, 472)))
        self.body.tap.assert_not_called()

    def test_result_is_not_an_ordinary_stage(self):
        for title in ("挑戰結束", "挑戰成功"):
            self.respond.fight_since = 10
            v = screen((title, 780, 105), ("金幣收入總覽", 480, 386), ("繼續挑戰", 780, 655))
            self.assertEqual(self.respond.step(v), "deployment")
            self.assertEqual(self.respond.fight_since, 0)
            self.deploy.step(v)
        self.assertEqual(self.respond.wins, 1)
        self.assertEqual(self.actions(), ["繼續挑戰", "繼續挑戰"])
        self.assertFalse(self.deploy.step(screen(("挑戰成功", 780, 105), ("繼續挑戰", 780, 655))))

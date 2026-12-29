"""旅情事記分頁反應慢、點了沒切換、進不去時的重試與記錄。"""
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from test_event_tabs import Phone
from test_video_recovery import Session, screen
from bot import clock
from bot.body import Body, PlayerDecision, Stuck
from bot.claims import Claims
from bot.ocr import Text
from bot.play import Play, load_tips
from bot.run import Run


class EventClaimFlow(unittest.TestCase):
    def setUp(self):
        self.now = 100.
        self.enterContext(patch.object(clock, "now", lambda: self.now))
        self.enterContext(patch.object(clock, "wait", self.wait))
        self.enterContext(patch("bot.view.View.map", None))
        self.enterContext(patch("bot.view.View.close", (1450, 36)))
        self.phone = Phone({"繁花夢境": 220, "星海巡航": 320, "夏日慶典": 420})
        self.body = Body(self.phone, self.phone, Run(lambda text: None))
        self.claims = Claims(self.body, Mock(), Mock(gains=0))
        for used in (self.body, self.body.run, self.claims):
            self.addCleanup(vars(used).clear)      # 整張的畫面不要留到全部測試跑完，幾百個測試會用掉好幾 GB
        self.claims._open_events = lambda: None
        self.swept = []
        self.claims.sweep = lambda limit, **kwargs: self.swept.append(self.phone.shown) or 0

    def wait(self, seconds):
        self.now += seconds
        self.assertLess(self.now, 300.)

    def test_late_tabs_are_still_checked(self):
        self.phone.slow = 3.5
        summary = self.claims.events()
        self.assertEqual(self.swept, list(self.phone.tabs))
        self.assertIn("看了 3 個活動", summary)

    def test_a_paid_pack_is_passed_over_and_the_rest_is_still_claimed(self):
        """活動頁裡夾著賣禮包的那一頁（「重逢簽到禮包」NT$170）：不領、不按，後面的活動照樣領。"""
        read = self.phone.read

        def shop(*args, **kwargs):
            texts = read(*args, **kwargs)
            return texts + [Text("NT$ 170", 900, 300, 980, 326), Text("領取", 1000, 640, 1060, 666)] if self.phone.shown == "星海巡航" else texts

        self.phone.read = shop
        summary = self.claims.events()
        self.assertEqual(self.swept, ["繁花夢境", "夏日慶典"])
        self.assertIn("看了 2 個活動", summary)
        self.assertTrue(all(x < 600 for x, _ in self.phone.taps))          # 只點過左邊的分頁

    def test_paid_pack_tab_is_never_opened_and_other_events_continue(self):
        self.phone.tabs = {"繁花夢境": 220, "重逢簽到禮包": 320, "夏日慶典": 420}
        self.phone.shown = "繁花夢境"
        summary = self.claims.events()
        self.assertEqual(self.swept, ["繁花夢境", "夏日慶典"])
        self.assertNotIn((150, 320), self.phone.taps)
        self.assertIn("付費分頁", summary)

    def test_paid_headline_overrules_unpaid_left_tab_ocr(self):
        self.phone.tabs = {"繁花夢境": 220, "重逢簽到": 320, "夏日慶典": 420}
        read = self.phone.read

        def headline(*args, **kwargs):
            texts = read(*args, **kwargs)
            if self.phone.shown == "重逢簽到":
                return [Text("重逢簽到禮包", 900, 130, 1300, 180)
                        if t.x > 800 else t for t in texts]
            return texts

        self.phone.read = headline
        summary = self.claims.events()
        self.assertEqual(self.swept, ["繁花夢境", "夏日慶典"])
        self.assertIn("付費分頁", summary)

    def test_paid_headline_does_not_match_nearby_free_event(self):
        free = "星際和平盛典每日簽到福利"
        self.phone.shown = free + "儲值"
        self.assertFalse(self.claims._same_event(self.body.look(), free))

    def test_paid_banner_title_overrules_unpaid_left_tab(self):
        self.phone.tabs = {"繁花夢境": 220, "重逢簽到": 320, "夏日慶典": 420}
        tap = self.phone.tap

        def opens_paid(x, y, *args):
            done = tap(x, y, *args)
            if y == 320:
                self.phone.title = "重逢簽到禮包"
            return done

        self.phone.tap = opens_paid
        self.claims._open_events = lambda: setattr(self.phone, "title", "旅情事記")
        self.claims._other_page = Mock(side_effect=lambda name: self.claims._open_events() or 0)
        summary = self.claims.events()
        self.claims._other_page.assert_not_called()
        self.assertEqual(self.swept, ["繁花夢境", "夏日慶典"])
        self.assertIn("付費分頁", summary)

    def test_a_free_pack_tab_is_claimed_instead_of_being_treated_as_paid(self):
        self.phone.tabs = {"繁花夢境": 220, "每日免費禮包": 320, "夏日慶典": 420}
        self.phone.shown = "繁花夢境"
        summary = self.claims.events()
        self.assertEqual(self.swept, ["繁花夢境", "每日免費禮包", "夏日慶典"])
        self.assertIn((150, 320), self.phone.taps)
        self.assertNotIn("每日免費禮包」付費", summary)

    def test_event_list_unknown_confirmation_never_taps_background_tabs(self):
        read = self.phone.read
        self.phone.read = lambda *a, **k: read(*a, **k) + [
            Text("其他未辨識確認", 650, 300, 910, 340),
            Text("確認", 740, 470, 820, 510),
        ]
        with self.assertRaises(PlayerDecision):
            self.claims.events()
        self.assertEqual(self.phone.taps, [])
        self.assertEqual(self.phone.drags, 0)
        self.assertEqual(self.swept, [])

    def test_event_list_unhandled_receipt_never_taps_background_tabs(self):
        read = self.phone.read
        self.phone.read = lambda *a, **k: read(*a, **k) + [
            Text("獲得物品", 680, 170, 880, 210),
            Text("點選空白處關閉", 680, 630, 880, 670),
        ]
        with self.assertRaises(PlayerDecision):
            self.claims.events()
        self.assertEqual(self.phone.taps, [])
        self.assertEqual(self.phone.drags, 0)
        self.assertEqual(self.swept, [])

    def test_other_page_late_receipt_is_not_used_as_the_page_back_button(self):
        self.phone.tabs = {"開場好禮": 220}
        self.phone.shown = "開場好禮"
        read = self.phone.read

        def receipt_after_claim(*args, **kwargs):
            texts = read(*args, **kwargs)
            if self.swept:
                texts += [
                    Text("獲得物品", 680, 170, 880, 210),
                    Text("點選空白處關閉", 680, 630, 880, 670),
                ]
            return texts

        self.phone.read = receipt_after_claim
        self.body.look()
        with self.assertRaises(PlayerDecision):
            self.claims._other_page("開場好禮")
        self.assertEqual(self.swept, ["開場好禮"])
        self.assertNotIn((1450, 36), self.phone.taps)

    def test_a_known_paid_pack_cannot_be_reentered_from_saved_work(self):
        self.phone.tabs = {"繁花夢境": 220, "重逢簽到禮包": 320, "夏日慶典": 420}
        self.phone.shown = "繁花夢境"
        self.assertFalse(self.claims._enter_event("重逢簽到禮包"))
        self.assertEqual(self.phone.taps, [])

    def test_a_paid_pack_is_not_a_fuzzy_substitute_for_free_signin(self):
        self.phone.tabs = {"繁花夢境": 220, "重逢簽到禮包": 320, "夏日慶典": 420}
        self.phone.shown = "繁花夢境"
        self.assertFalse(self.claims._enter_event("重逢簽到"))
        self.assertNotIn((150, 320), self.phone.taps)

    def test_gap_between_headlines_is_not_a_completed_switch(self):
        self.phone.slow = 3.5
        read = self.phone.read

        def loading(*args, **kwargs):
            texts = read(*args, **kwargs)
            if self.phone.next and self.phone.next != self.phone.shown:
                return [t for t in texts if t.x < 600]
            return texts

        self.phone.read = loading
        self.assertTrue(self.claims._enter_event("夏日慶典"))
        self.assertEqual(self.swept, ["夏日慶典"])
        self.assertEqual(self.phone.taps, [(150, 420)])

    def test_title_drawn_as_a_picture_is_still_claimed(self):
        """標題是圖、一直讀不到字的活動：原本的標題已經不見、等夠久了，就算換好頁，不能永遠領不到。"""
        read = self.phone.read

        def art(*args, **kwargs):
            texts = read(*args, **kwargs)
            return [t for t in texts if t.x < 600] if self.phone.shown == "夏日慶典" else texts

        self.phone.read = art
        self.assertIn("看了 3 個活動", self.claims.events())
        self.assertEqual(self.swept, list(self.phone.tabs))
        self.phone.shown, self.swept = "繁花夢境", []
        self.assertTrue(self.claims._enter_event("夏日慶典"))
        self.assertEqual(self.swept, ["夏日慶典"])

    def test_another_known_tab_cannot_replace_the_requested_tab(self):
        self.body.look()
        self.phone.next = "星海巡航"
        self.assertIsNone(self.claims._turned("夏日慶典"))
        self.assertLess(self.now, 106.)

    def test_missing_page_title_during_animation_is_rechecked(self):
        read = self.phone.read

        def loading(*args, **kwargs):
            if self.phone.taps and self.now < 102.5:
                return []
            return read(*args, **kwargs)

        self.phone.read = loading
        self.assertTrue(self.claims._enter_event("夏日慶典"))
        self.assertEqual(self.swept, ["夏日慶典"])
        self.assertEqual(self.phone.taps, [(150, 420)])

    def test_switch_while_claiming_does_not_start_another_activity(self):
        def switch(limit, **kwargs):
            self.phone.shown = "星海巡航"
            return 1

        self.claims.sweep = switch
        self.assertFalse(self.claims._enter_event("夏日慶典"))
        self.assertEqual(self.claims.play.gains, 1)
        self.assertEqual(self.phone.taps, [(150, 420)])

    def test_missed_tab_is_retried_even_after_another_tab(self):
        tap = self.phone.tap
        ignored = []

        def miss_once(x, y, *args):
            if y == 320 and not ignored:
                ignored.append(y)
                return True
            return tap(x, y, *args)

        self.phone.tap = miss_once
        summary = self.claims.events()
        self.assertCountEqual(self.swept, self.phone.tabs)
        self.assertNotIn("點不到", summary)

    def test_unchanged_tabs_are_reported_without_reclaiming_previous_page(self):
        taps = []
        self.phone.tap = lambda x, y, *args: taps.append(y) or True
        summary = self.claims.events()
        self.assertEqual(self.swept, ["繁花夢境"])
        self.assertIn("點不到", summary)
        self.assertLessEqual(taps.count(320), 2)

    def test_unrelated_page_does_not_become_a_gift_banner(self):
        self.phone.tap = lambda *args: setattr(self.phone, "title", "星際和平指南") or True
        self.claims._other_page = Mock(return_value=0)
        with self.assertRaises(Stuck):
            self.claims.events()
        self.claims._other_page.assert_not_called()
        self.assertFalse(self.swept)
        self.assertEqual(self.phone.drags, 0)

    def test_a_tab_that_opens_something_else_does_not_stop_the_others(self):
        """有一個分頁打開了名字對不起來的頁面：那一頁不領，後面的活動照樣領，最後講清楚是哪一個。"""
        tap = self.phone.tap

        def elsewhere(x, y, *args):
            done = tap(x, y, *args)
            if y == 320:
                self.phone.title = "星際和平指南"
            return done

        self.phone.tap = elsewhere
        self.claims._open_events = lambda: setattr(self.phone, "title", "旅情事記")
        self.claims._other_page = Mock(return_value=0)
        summary = self.claims.events()
        self.assertEqual(self.swept, ["繁花夢境", "夏日慶典"])
        self.assertIn("「星海巡航」打開了別的頁面", summary)
        self.claims._other_page.assert_not_called()

    def test_enter_never_scrolls_an_unrelated_page(self):
        def switch(*args):
            self.phone.title = "星際和平指南"
            return True
        self.phone.tap = switch
        self.assertFalse(self.claims._enter_event("夏日慶典"))
        self.assertEqual(self.phone.drags, 0)
        self.assertFalse(self.swept)

    def test_failed_reentry_cannot_start_three_day_cooldown(self):
        read = self.phone.read

        def buttons(*args, **kwargs):
            texts = read(*args, **kwargs)
            if self.phone.shown == "夏日慶典":
                texts.append(Text("前往參與", 1000, 564, 1120, 596))
            return texts

        self.phone.read = buttons
        self.claims.play.page.side_effect = lambda title, how, enter, minutes: enter() and ""
        self.claims._enter_event = Mock(return_value=False)
        result = self.claims.events()
        self.claims._enter_event.assert_called_once_with("夏日慶典")
        self.assertNotIn("夏日慶典", self.claims.memo["events"])
        self.assertIn("玩了 0 個", result)
        self.assertIn("進不去", result)
        self.claims._enter_event.return_value = True
        self.assertIn("玩了 1 個", self.claims.events())
        self.assertTrue(self.claims.memo["events"]["夏日慶典"]["idle"])

    def test_reward_before_leaving_is_counted_even_if_play_cannot_start(self):
        read = self.phone.read
        self.phone.read = lambda *a, **k: read(*a, **k) + [Text("前往參與", 1000, 564, 1120, 596)]
        self.claims.play.page.side_effect = lambda title, how, enter, minutes: enter() and ""

        def leave(title):
            self.claims.play.gains += 1
            return False

        self.claims._enter_event = leave
        self.assertIn("玩了 0 個，領到 3 次獎勵", self.claims.events())
        self.assertEqual(self.claims.memo["events"], {})

    def test_inconclusive_turn_does_not_start_cooldown_for_next_scan(self):
        read = self.phone.read
        self.phone.read = lambda *a, **k: read(*a, **k) + [Text("前往參與", 1000, 564, 1120, 596)]
        self.claims._enter_event = Mock(return_value=True)
        self.claims.play.unverified = True
        self.claims.play.page.side_effect = lambda title, how, enter, minutes: enter() and "無法確認"
        self.claims.events()
        self.assertFalse(self.claims.memo["events"])

    def test_skipped_activity_is_swept_but_not_played(self):
        self.claims = Claims(self.body, Mock(), Mock(gains=0), skip=["夏日庆典！"])
        self.claims._open_events = lambda: None
        self.claims.sweep = lambda limit, **kwargs: self.swept.append(self.phone.shown) or 0
        read = self.phone.read

        def buttons(*args, **kwargs):
            return read(*args, **kwargs) + [Text("前往參與", 1000, 564, 1120, 596)]

        self.phone.read = buttons
        self.claims.events()
        self.assertEqual(self.swept, list(self.phone.tabs))
        self.assertEqual([call.args[0] for call in self.claims.play.page.call_args_list], ["繁花夢境", "星海巡航"])

    def test_reward_scan_never_dispatches_a_long_game(self):
        tips = load_tips(Path(__file__).resolve().parents[1] / "data")
        names = [t["name"] for t in tips if t["type"] == "長期"] + ["評書奇譚"]
        self.phone.tabs = {name: 100 + index * 74 for index, name in enumerate(names)}
        self.phone.shown = names[0]
        read = self.phone.read
        self.phone.read = lambda *a, **k: read(*a, **k) + [Text("前往參與", 1000, 564, 1120, 596)]
        self.claims.play = Play(self.body, Mock(), tips=tips)
        self.claims.play.page = Mock(return_value="")
        self.claims.events()
        self.assertEqual(self.swept, names)
        self.assertEqual([call.args[0] for call in self.claims.play.page.call_args_list], ["評書奇譚"])

    def test_missing_original_never_enters_sequel(self):
        self.phone.tabs = {"繼續擲骰！戰力黨！": 220}
        self.phone.shown = next(iter(self.phone.tabs))
        self.assertFalse(self.claims._enter_event("擲骰吧！戰力黨！"))
        self.assertFalse(self.swept)



class BannerReturn(Session):
    def test_failed_hub_scroll_is_not_success(self):
        hub = screen(("旅情事記", 180, 26))
        self.body.look.return_value = hub
        self.body.drag.return_value = False
        self.assertFalse(self.claims._scroll_events())
        self.assertEqual(self.body.drag.call_count, 3)

    def test_hub_scroll_rechecks_and_resumes_after_interruption(self):
        hub = screen(("旅情事記", 180, 26))
        self.body.look.side_effect = [hub, hub]
        self.body.drag.side_effect = [False, True]
        self.assertTrue(self.claims._scroll_events())
        self.assertEqual(self.body.drag.call_count, 2)

    def test_hub_scroll_retry_does_not_cross_late_popup(self):
        hub = screen(("旅情事記", 180, 26))
        popup = screen(("旅情事記", 180, 26), ("確認", 780, 490))
        self.body.look.side_effect = [hub, popup]
        self.body.drag.return_value = False
        with self.assertRaises(PlayerDecision):
            self.claims._scroll_events()
        self.body.drag.assert_called_once()

    def frames(self):
        child = screen(("開場好禮", 180, 26))
        hub = screen(("旅情事記", 180, 26))
        self.body.view = child
        self.body.seen_at = clock.now()
        self.body.back = Mock()
        self.claims._open_events = Mock()
        return child, hub

    def test_banner_tab_cannot_substitute_paid_page_after_ocr_change(self):
        child = screen(("開場好禮", 180, 26), ("重逢簽到禮包", 150, 220))
        self.assertIsNone(self.claims._named("重逢簽到禮", child.title())(child))

    def test_banner_skips_paid_child_tab_but_collects_free_tab(self):
        _, hub = self.frames()
        child = screen(("開場好禮", 180, 26), ("重逢簽到禮包", 150, 220),
                       ("每日免費禮包", 150, 320))
        self.body.view = child
        self.body.seen_at = clock.now()
        self.body.look.side_effect = [child, child, hub]
        selected = []
        def select(find):
            selected.append(find(child))
            return True
        self.claims._tab = Mock(side_effect=select)
        self.claims._turned = Mock(return_value=child)
        self.claims.sweep = Mock(return_value=1)
        self.assertEqual(self.claims._other_page("開場好禮"), 1)
        self.assertEqual(selected, [(150, 320)])
        self.claims._turned.assert_called_once_with("每日免費禮包")
        self.claims.sweep.assert_called_once()

    def test_banner_child_identity_and_receipt_from_empty_ledger(self):
        """從空白領取紀錄開始，使用真正的 sweep，假畫面交換分頁不能算領到。"""
        for changed, changed_at in (("重逢簽到禮包", 0), ("重逢簽到禮包", 1),
                                    ("不同活動獎勵", 1), ("", 1), (None, 1)):
            with self.subTest(changed=changed, changed_at=changed_at):
                self.body.tap.reset_mock()
                self.body.back = Mock()
                self.claims._open_events = Mock()
                tabs = ("每日免費禮包", "其他免費獎勵")
                ledger, sent = set(), []
                state = {"tab": None, "frame": 0, "receipt": False, "hub": False, "change": changed}

                def look():
                    if state["hub"]:
                        v = screen(("旅情事記", 180, 26))
                    elif state["receipt"]:
                        v = screen(("獲得物品", 780, 150), ("點選空白處關閉", 780, 660))
                    else:
                        tab = state["tab"]
                        head = tab or "選擇分頁"
                        if tab == tabs[0] and state["change"] is not None and state["frame"] >= changed_at:
                            head = state["change"]
                        state["frame"] += 1
                        v = screen(("開場好禮", 180, 26), (tabs[0], 150, 220),
                                   (tabs[1], 150, 320),
                                   ("已領取" if head in ledger else "領取", 1200, 460))
                        v.texts.append(Text(head, 910, 125, 1300, 180))
                        v.close = (1450, 36)
                    self.body.view, self.body.seen_at = v, clock.now()
                    return v

                def tap(spot, **kwargs):
                    if isinstance(spot, tuple):
                        state.update(tab=tabs[0] if spot[1] == 220 else tabs[1], frame=0)
                    elif spot == "blank":
                        state["receipt"] = False
                    elif spot.text == "領取":
                        head = self.claims._headline(self.body.view)
                        sent.append(head)
                        ledger.add(head)
                        state["receipt"] = True
                    return True

                self.body.look.side_effect = look
                self.body.tap.side_effect = tap
                self.body.back.side_effect = lambda v: state.update(hub=True)
                look()
                self.assertEqual(ledger, set())
                self.assertEqual(self.claims._other_page("開場好禮"), 1 if changed is not None else 2)
                expected = {tabs[1]} if changed is not None else set(tabs)
                self.assertEqual(ledger, expected)
                self.assertEqual(set(sent), expected)
                self.assertEqual(len(sent), len(expected))
                self.assertTrue(state["hub"])
                # 另一輪重新打開橫幅，頁面已恢復。未領的補領、已完成的不可再領。
                state.update(tab=None, frame=0, receipt=False, hub=False, change=None)
                look()
                self.assertEqual(self.claims._other_page("開場好禮"), 1 if changed is not None else 0)
                self.assertEqual(ledger, set(tabs))
                self.assertCountEqual(sent, tabs)
                self.assertTrue(state["hub"])

    def test_banner_return_never_uses_a_page_that_changed_while_reading(self):
        for stale_hub in (False, True):
            with self.subTest(stale_hub=stale_hub):
                child, hub = self.frames()
                old = screen(("旅情事記" if stale_hub else "開場好禮", 180, 26))
                actual = screen(("商店", 180, 26)) if stale_hub else hub
                self.body.look.side_effect = [child, old, actual]
                self.gone(old)
                self.assertEqual(self.claims._other_page("開場好禮"), 0)
                self.body.back.assert_not_called()
                self.assertEqual(self.claims._open_events.call_count, int(stale_hub))

    def test_banner_return_that_lands_in_the_open_world_reopens_the_hub(self):
        """返回之後人在大世界：沒有標題可以再認一次，看得到小地圖就夠了，直接重新打開活動頁，不能一直等到放棄。"""
        child, _ = self.frames()
        world = screen()
        world.map = object()
        self.body.look.side_effect = [child, world]
        self.body.same.side_effect = lambda on, *spots: on is not world
        self.assertEqual(self.claims._other_page("開場好禮"), 0)
        self.claims._open_events.assert_called_once_with()
        self.body.back.assert_not_called()

    def test_banner_return_waits_for_clear_child_and_confirmed_hub(self):
        for attr in ("dark", "dim"):
            with self.subTest(attr=attr):
                child, hub = self.frames()
                loading_child = screen(("開場好禮", 180, 26))
                loading_hub = screen(("旅情事記", 180, 26))
                setattr(loading_child, attr, True)
                setattr(loading_hub, attr, True)
                self.body.look.reset_mock()
                self.body.look.side_effect = [child, loading_child, child, loading_hub, hub]
                self.assertEqual(self.claims._other_page("開場好禮"), 0)
                self.body.back.assert_called_once_with(child)
                self.assertEqual(self.body.look.call_count, 5)
                self.claims._open_events.assert_not_called()

    def test_banner_persistent_transition_has_no_back_or_home(self):
        for attr in ("dark", "dim"):
            with self.subTest(attr=attr):
                child, _ = self.frames()
                loading = screen(("開場好禮", 180, 26))
                setattr(loading, attr, True)
                self.body.look.side_effect = None
                self.body.look.return_value = loading
                with self.assertRaises(Stuck):
                    self.claims._other_page("開場好禮")
                self.body.back.assert_not_called()
                self.claims._open_events.assert_not_called()

    def test_banner_never_reports_stale_hub_or_sends_second_back(self):
        for attr, value in (("dark", True), ("dim", True), ("map", object())):
            with self.subTest(attr=attr):
                child, hub = self.frames()
                setattr(hub, attr, value)
                self.body.look.side_effect = [child, child, *[hub]*12]
                if attr == "map":
                    self.assertEqual(self.claims._other_page("開場好禮"), 0)
                    self.claims._open_events.assert_called_once_with()
                else:
                    with self.assertRaises(Stuck):
                        self.claims._other_page("開場好禮")
                    self.claims._open_events.assert_not_called()
                self.body.back.assert_called_once_with(child)

    def test_banner_return_checks_late_modal_even_with_hub_title(self):
        child, _ = self.frames()
        late = screen(("旅情事記", 180, 26), ("確認", 780, 490))
        self.body.look.side_effect = [child, child, late]
        with self.assertRaises(PlayerDecision):
            self.claims._other_page("開場好禮")
        self.body.back.assert_called_once_with(child)
        self.claims._open_events.assert_not_called()

    def test_banner_already_back_to_clear_hub_needs_no_back(self):
        child, hub = self.frames()
        self.body.look.side_effect = [child, hub, hub]
        self.assertEqual(self.claims._other_page("開場好禮"), 0)
        self.body.back.assert_not_called()
        self.claims._open_events.assert_not_called()

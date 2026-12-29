"""活動清單一時讀不到或被玩家捲走，不能直接當成已領完。"""
from dataclasses import replace
from unittest.mock import Mock, patch

from test_video_recovery import Session, screen
from bot import archive, focus
from bot.archive import Card
from bot.body import PlayerDecision, Stuck
from bot.focus import Timed
from bot.pilot import Pilot


class Progress(Session):
    def setUp(self):
        super().setUp()
        self.card = Card("評書奇譚", note="演繹今古傳奇", left=300, x=780, y=420)
        self.play._loop = Mock(side_effect=lambda title, how, enter, left, minutes: enter() and "")

    def test_missing_before_entry_is_not_a_reward(self):
        self.play.find = Mock(return_value=None)
        got, left, why = self.play.event(self.card)
        self.assertEqual((got, left), (0, 300))
        self.assertTrue(why)
        self.body.tap.assert_not_called()

    def test_interrupted_entry_rechecks_card_at_new_position(self):
        moved = replace(self.card, y=210)
        self.play.find = Mock(side_effect=[self.card, moved, replace(moved, left=120)])
        self.body.tap.side_effect = [False, True]
        self.assertEqual(self.play.event(self.card)[:2], (180, 120))
        self.assertEqual(self.actions(), [(780, 420), (780, 210)])

    def test_timed_row_must_show_completed_fraction(self):
        for last in (None, Timed("泡泡大作戰", left=0, full=100), Timed("泡泡大作戰", left=0, full=600, unit="星軌專票")):
            card = Timed("泡泡大作戰", left=600, full=600)
            self.play.find = Mock(side_effect=[card, last, last, last])
            got, left, why = self.play.event(card)
            self.assertEqual((got, left), (0, 600))
            self.assertTrue(why)

    def test_timed_reread_and_confirmed_completion(self):
        card = Timed("限時挑戰", full=600, left=300)
        self.play.find = Mock(side_effect=[card, None, replace(card, left=0)])
        self.assertEqual(self.play.event(card), (300, 0, ""))

    def test_card_without_amount_is_not_empty(self):
        self.play.find = Mock(return_value=replace(self.card, left=0))
        self.assertEqual(self.play.event(self.card)[:2], (0, 300))
        self.body.tap.assert_not_called()

    def test_wait_for_player_is_never_retried(self):
        self.play.find = Mock(side_effect=PlayerDecision("請選擇獎勵"))
        with self.assertRaises(PlayerDecision):
            self.play.event(self.card)
        self.play.find.assert_called_once()

    def test_unsent_list_scroll_is_not_proof_of_top_or_bottom(self):
        for down in (True, False):
            with self.subTest(down=down):
                self.body.drag.reset_mock()
                page = self.covered_list()
                page.scroll = None
                self.body.look.return_value = self.body.view = page
                self.body.drag.return_value = False
                with patch.object(archive, "read", return_value=[self.card]):
                    with self.assertRaises(Stuck):
                        list(self.play._glide(archive.read, down=down))
                self.assertEqual(self.body.drag.call_count, 3)

    def test_failed_list_scroll_retries_only_on_checked_fresh_page(self):
        first = self.covered_list()
        first.scroll = None
        blocked = self.covered_list(False, ("確認", 780, 490))
        self.body.look.side_effect = [first, blocked]
        self.body.view = first
        self.body.drag.return_value = False
        with patch.object(archive, "read", return_value=[self.card]):
            with self.assertRaises(PlayerDecision):
                list(self.play._glide(archive.read))
        self.body.drag.assert_called_once()

    def test_list_scroll_resumes_after_a_failed_gesture(self):
        first = self.covered_list()
        first.scroll = None
        last = self.covered_list()
        last.scroll = (600, 690, 100, 690)
        self.body.look.side_effect = [first, first, last]
        self.body.view = first
        self.body.drag.side_effect = [False, True]
        with patch.object(archive, "read", return_value=[self.card]):
            rows = list(self.play._glide(archive.read))
        self.assertEqual([view for view, _ in rows], [first, last])
        self.assertEqual(self.body.drag.call_count, 2)

    def test_switched_page_cannot_be_scrolled_as_a_list(self):
        self.body.look.return_value = self.body.view = screen(("星際和平指南", 160, 24))
        with self.assertRaises(Stuck), patch.object(archive, "read", return_value=[]):
            list(self.play._glide(archive.read))
        self.body.drag.assert_not_called()

    @staticmethod
    def covered_list(timed=False, *overlay):
        marker = ("本期獎勵進度", 400, 100) if timed else ("版本順序", 435, 664)
        page = screen(marker, ("常時傳略", 150, 250), ("旅程焦點", 150, 160),
                      ("評書奇譚", 1000, 420), *overlay)
        page.close = (1448, 38)
        return page

    def test_overlay_prevents_archive_and_focus_scrolling_or_reading(self):
        for timed, read in ((False, archive.read), (True, focus.read)):
            for overlay in ((("未知詢問", 780, 320), ("確認", 780, 490)),
                            (("需要為這個禮包付費嗎？", 780, 320),),
                            (("獲得物品", 780, 200), ("點選空白處關閉", 780, 650))):
                with self.subTest(timed=timed, overlay=overlay):
                    self.body.look.return_value = self.covered_list(timed, *overlay)
                    with self.assertRaises(PlayerDecision):
                        next(self.play._glide(read))
                    self.body.tap.assert_not_called()
                    self.body.drag.assert_not_called()

    def test_archive_and_focus_check_each_loading_frame_before_reading(self):
        for timed, read in ((False, archive.read), (True, focus.read)):
            for attr in ("dark", "dim"):
                with self.subTest(timed=timed, attr=attr):
                    late = screen(("確認", 780, 490))
                    setattr(late, attr, True)
                    good = self.covered_list(timed)
                    self.body.look.side_effect = [late, good]
                    with self.assertRaises(PlayerDecision):
                        self.play._list_view(read)
                    self.body.drag.assert_not_called()
                    self.body.tap.assert_not_called()

    def test_clean_list_loading_can_still_finish(self):
        for timed, read in ((False, archive.read), (True, focus.read)):
            with self.subTest(timed=timed):
                loading = self.covered_list(timed)
                loading.dim = True
                ready = self.covered_list(timed)
                self.body.look.side_effect = [loading, ready]
                self.assertIs(self.play._list_view(read), ready)

    def test_list_never_skips_a_visible_wrong_page_modal(self):
        for timed, read in ((False, archive.read), (True, focus.read)):
            with self.subTest(timed=timed):
                late = screen(("星際和平指南", 175, 28), ("知道了", 780, 490))
                self.body.look.side_effect = [late, self.covered_list(timed)]
                with self.assertRaises(PlayerDecision):
                    self.play._list_view(read)
                self.body.drag.assert_not_called()

    def test_reach_never_ignores_payment_during_loading(self):
        late = screen(("NT$330", 780, 350))
        late.dim = True
        self.body.look.side_effect = [late, self.covered_list()]
        with self.assertRaises(PlayerDecision):
            self.play.reach()
        self.body.tap.assert_not_called()

    def test_focus_entry_checks_loading_before_tab_action(self):
        self.play.open_list = Mock()
        late = screen(("確認", 780, 490))
        late.dim = True
        self.body.look.side_effect = [self.covered_list(), late, self.covered_list(True)]
        with self.assertRaises(PlayerDecision):
            self.play.open_focus()
        self.body.tap.assert_not_called()

    def test_reach_does_not_accept_archive_behind_unknown_dialog(self):
        self.body.look.return_value = self.covered_list(False, ("確認", 780, 490))
        with self.assertRaises(PlayerDecision):
            self.play.reach()
        self.body.tap.assert_not_called()

    def test_open_focus_does_not_accept_background_or_tap_tab_under_dialog(self):
        covered = self.covered_list(True, ("取消", 600, 490), ("確認", 960, 490))
        self.body.look.return_value = covered
        with self.assertRaises(PlayerDecision):
            self.play.open_focus()
        self.body.tap.assert_not_called()
        self.play.open_list = Mock()
        self.body.look.side_effect = [self.covered_list(False),
                                      self.covered_list(False, ("確認", 780, 490))]
        with self.assertRaises(PlayerDecision):
            self.play.open_focus()
        self.body.tap.assert_not_called()

    def test_reach_guards_tab_and_progress_when_list_marker_missing(self):
        from bot.body import Stop
        for entry in (("常時傳略", 150, 250), ("循星歸程", 150, 250),
                      ("獎勵進度", 1200, 140)):
            for overlay in ((("未知詢問", 780, 320), ("確認", 780, 490)),
                            (("獲得物品", 780, 200), ("點選空白處關閉", 780, 650))):
                with self.subTest(entry=entry, overlay=overlay):
                    page = screen(entry, *overlay)
                    self.assertFalse(self.play.on_list(page) or self.play.on_focus(page))
                    self.body.look.side_effect = [page, Stop()]
                    self.body.tap.reset_mock()
                    with self.assertRaises(PlayerDecision):
                        self.play.reach()
                    self.body.tap.assert_not_called()

    def test_open_focus_guards_fallback_tab_without_list_marker(self):
        from bot.body import Stop
        self.play.open_list = Mock()
        for entries in ((("旅程焦點", 150, 160),), (("常時傳略", 150, 250),)):
            with self.subTest(entries=entries):
                page = screen(*entries, ("確認", 780, 490))
                self.assertFalse(self.play.on_list(page) or self.play.on_focus(page))
                self.body.look.side_effect = [self.covered_list(False), page, Stop()]
                self.body.tap.reset_mock()
                with self.assertRaises(PlayerDecision):
                    self.play.open_focus()
                self.body.tap.assert_not_called()

    def test_event_menu_does_not_tap_background_door(self):
        page = screen(("旅情事記", 400, 210), ("確認", 780, 490))
        self.body.look.return_value = page
        with self.assertRaises(PlayerDecision):
            self.play.open_events(menu=True)
        self.body.tap.assert_not_called()

    def test_clear_progress_and_event_menu_doors_still_work(self):
        from bot.body import Stop
        progress = screen(("獎勵進度", 1200, 140))
        self.body.look.side_effect = [progress, Stop()]
        with self.assertRaises(Stop):
            self.play.reach()
        self.assertEqual(self.actions(), ["獎勵進度"])
        self.body.tap.reset_mock()
        self.body.look.side_effect = None
        self.body.look.return_value = screen(("旅情事記", 400, 210))
        self.play.open_events(menu=True)
        self.assertEqual(self.actions(), ["旅情事記"])

    def test_world_icon_candidates_are_not_used_behind_ocr_modal(self):
        from bot.body import Stop
        for overlay in ((("確認", 780, 490),),
                        (("需要為這個禮包付費嗎？", 780, 320),),
                        (("獲得物品", 780, 200), ("點選空白處關閉", 780, 650))):
            with self.subTest(overlay=overlay):
                page = screen(*overlay)
                page.map = object()
                self.assertFalse(self.respond._popup(page))  # 中央無亮色矩形，但 OCR 已有彈窗證據
                icon = Mock()
                self.play._doors = Mock(return_value=iter([icon]))
                self.body.look.side_effect = [page, Stop()]
                with self.assertRaises(PlayerDecision):
                    self.play.reach()
                icon.assert_not_called()

    def test_world_icon_candidate_rechecks_late_modal(self):
        world = screen()
        world.map = object()
        late = screen(("確認", 780, 490))
        late.map = object()
        self.body.view = world
        self.body.look.return_value = late
        self.play._comeback = Mock(return_value=667)
        with self.assertRaises(PlayerDecision):
            next(self.play._doors())()
        self.body.tap.assert_not_called()
        self.assertIsNone(self.play.entry)

    def test_world_icon_candidate_does_not_tap_after_page_change(self):
        world = screen()
        world.map = object()
        self.body.view = world
        self.body.look.return_value = screen(("旅情事記", 600, 310))
        self.play._comeback = Mock(return_value=667)
        next(self.play._doors())()
        self.body.tap.assert_not_called()
        self.assertIsNone(self.play.entry)

    def test_interrupted_world_icon_candidate_is_not_saved(self):
        world = screen()
        world.map = object()
        self.body.view = world
        self.body.look.return_value = world
        self.play._comeback = Mock(return_value=667)
        self.body.tap.return_value = False
        next(self.play._doors())()
        self.assertIsNone(self.play.entry)
        self.body.tap.return_value = True
        next(self.play._doors())()
        self.assertEqual(self.play.entry, 667)
        self.assertTrue(self.body.tap.call_args.kwargs["strict"])

    def test_open_events_never_opens_hardware_menu_behind_world_modal(self):
        for menu in (False, True):
            with self.subTest(menu=menu):
                page = screen(("確認", 780, 490))
                page.map = object()
                self.body.look.return_value = page
                self.body.hands.open.reset_mock()
                with self.assertRaises(PlayerDecision):
                    self.play.open_events(menu=menu)
                self.body.hands.open.assert_not_called()
                self.body.tap.assert_not_called()

    def test_clean_world_still_checks_icon_candidate(self):
        from bot.body import Stop
        page = screen(("交談", 1180, 420))
        page.map = object()
        icon = Mock()
        self.play._doors = Mock(return_value=iter([icon]))
        self.body.look.side_effect = [page, Stop()]
        with self.assertRaises(Stop):
            self.play.reach()
        icon.assert_called_once()

    def test_world_interaction_options_do_not_block_activity_entry(self):
        from bot.body import Stop
        page = screen(("交談", 1180, 420), ("三月七", 1400, 300))
        page.map = object()
        page.options = [(page.texts[0], "option")]
        icon = Mock()
        self.play._doors = Mock(return_value=iter([icon]))
        self.body.look.side_effect = [page, Stop()]
        with self.assertRaises(Stop):
            self.play.reach()
        icon.assert_called_once()
        self.body.look.side_effect = None
        self.body.look.return_value = page
        self.play.open_events()
        self.body.hands.open.assert_called_once_with("event")

    def test_world_options_do_not_override_explicit_modal_guards(self):
        for overlay in ((("確認", 780, 490), ("取消", 600, 490)),
                        (("需要為這個禮包付費嗎？", 780, 320),),
                        (("獲得物品", 780, 200), ("點選空白處關閉", 780, 650))):
            with self.subTest(overlay=overlay):
                page = screen(("交談", 1180, 420), *overlay)
                page.map = object()
                page.options = [(page.texts[0], "option")]
                self.body.look.return_value = page
                with self.assertRaises(PlayerDecision):
                    self.play.open_events()
                self.body.hands.open.assert_not_called()
                self.body.tap.assert_not_called()

    def test_world_options_on_visible_modal_still_block_shortcut(self):
        page = screen(("未知選擇", 780, 420))
        page.map = object()
        page.options = [(page.texts[0], "option")]
        page.image[216:504, 468:1092] = 255
        self.assertTrue(self.respond._popup(page))
        self.body.look.return_value = page
        with self.assertRaises(PlayerDecision):
            self.play.open_events()
        self.body.hands.open.assert_not_called()

    def test_no_map_unknown_options_remain_blocked(self):
        page = screen(("未知選擇", 1180, 420))
        page.options = [(page.texts[0], "option")]
        self.body.look.return_value = page
        with self.assertRaises(PlayerDecision):
            self.play.open_events()
        self.body.hands.open.assert_not_called()

    def test_ai_entry_never_accepts_or_acts_behind_activity_modal(self):
        for page in (self.covered_list(False, ("確認", 780, 490)),
                     screen(("確認", 780, 490)),
                     screen(("獲得物品", 780, 200), ("點選空白處關閉", 780, 650))):
            with self.subTest(texts=page.joined()):
                self.play.agent = Mock(ready=True)
                self.respond.step = Mock(return_value="page")
                self.body.look.return_value = page
                with self.assertRaises(PlayerDecision):
                    self.play._lead("活動清單", self.play.on_list, turns=1)
                self.respond.step.assert_not_called()
                self.play.agent.turn.assert_not_called()
                self.body.tap.assert_not_called()

    def test_ai_entry_checks_modal_after_agent_reports_done(self):
        self.play.agent = Mock(ready=True)
        self.play.agent.turn.return_value = "done"
        self.respond.step = Mock(return_value="page")
        self.body.look.side_effect = [screen(), self.covered_list(False, ("確認", 780, 490))]
        with self.assertRaises(PlayerDecision):
            self.play._lead("活動清單", self.play.on_list, turns=1)
        self.play.agent.turn.assert_called_once()

    def test_ai_entry_requires_a_visible_list_without_world_map(self):
        self.play.agent = Mock(ready=True)
        for attr, value in (("map", object()), ("dark", True), ("dim", True)):
            with self.subTest(attr=attr):
                page = self.covered_list()
                setattr(page, attr, value)
                self.body.look.return_value = page
                self.assertFalse(self.play._lead("活動清單", self.play.on_list, turns=0))
        self.body.look.return_value = self.covered_list()
        self.assertTrue(self.play._lead("活動清單", self.play.on_list, turns=1))
        self.play.agent.turn.assert_not_called()

    def test_manual_entry_waits_for_clean_list_and_rechecks(self):
        world = screen()
        world.map = object()
        covered = self.covered_list(False, ("確認", 780, 490))
        clean = self.covered_list()
        self.play.reach = Mock(return_value=False)
        self.play._lead = Mock(return_value=False)
        self.body.look.side_effect = [world, covered, clean, clean]

        def ask(text, done, minutes):
            self.assertFalse(done())
            self.assertTrue(done())
            return False

        self.play.run.ask = Mock(side_effect=ask)
        self.play.open_list()
        self.assertEqual(self.body.look.call_count, 4)
        self.body.tap.assert_not_called()

    def test_manual_resume_without_a_clean_list_never_counts_as_arrival(self):
        world = screen()
        world.map = object()
        self.play.reach = Mock(return_value=False)
        self.play._lead = Mock(return_value=False)
        self.play.run.ask = Mock(return_value=True)
        for page, error in ((world, Stuck),
                            (self.covered_list(False, ("確認", 780, 490)), PlayerDecision)):
            with self.subTest(error=error):
                self.body.look.side_effect = [world, page]
                with self.assertRaises(error):
                    self.play.open_list()
                self.assertFalse(self.play.alone)
                self.body.tap.assert_not_called()

    def test_direct_archive_entry_waits_for_coherent_list(self):
        for attr, value in (("map", object()), ("dark", True)):
            with self.subTest(attr=attr):
                bad, good = self.covered_list(), self.covered_list()
                setattr(bad, attr, value)
                icon = Mock()
                self.play._doors = Mock(return_value=iter([icon]))
                self.play._clear = Mock(side_effect=[bad, good])
                self.assertTrue(self.play.reach())
                self.assertEqual(self.play._clear.call_count, 2)
                icon.assert_not_called()
                self.body.tap.assert_not_called()

    def test_direct_archive_entry_never_accepts_persistent_loading(self):
        page = self.covered_list()
        page.dim = True
        self.play._clear = Mock(return_value=page)
        self.body.look.return_value = page
        self.assertFalse(self.play.reach())
        self.body.tap.assert_not_called()

    def test_direct_archive_final_frame_must_be_a_visible_list(self):
        for attr, value in (("map", object()), ("dark", True), ("dim", True)):
            with self.subTest(attr=attr):
                page = self.covered_list()
                setattr(page, attr, value)
                self.play._clear = Mock(return_value=screen())
                self.respond.step = Mock(return_value="loading")
                self.body.look.return_value = page
                self.assertFalse(self.play.reach())
                self.body.tap.assert_not_called()

    def test_focus_entry_never_accepts_transition_or_taps_world_tab(self):
        self.play.open_list = Mock()
        for attr, value in (("map", object()), ("dark", True), ("dim", True)):
            for marker in (True, False):
                with self.subTest(attr=attr, marker=marker):
                    page = self.covered_list(True) if marker else screen(("旅程焦點", 150, 160))
                    setattr(page, attr, value)
                    self.body.look.return_value = page
                    self.play._clear = Mock(return_value=page)
                    self.body.tap.reset_mock()
                    self.assertFalse(self.play.open_focus())
                    self.body.tap.assert_not_called()

    def test_open_events_waits_for_clear_frame_before_hardware_shortcut(self):
        for attr in ("dark", "dim", "fighting", "more"):
            with self.subTest(attr=attr):
                bad, good = screen(), screen()
                setattr(bad, attr, True)
                good.map = object()
                self.body.look.side_effect = [bad, good]
                self.body.look.reset_mock()
                self.body.hands.open.reset_mock()
                self.body.hands.open.side_effect = lambda _: self.assertEqual(self.body.look.call_count, 2)
                self.play.open_events()
                self.assertEqual(self.body.look.call_count, 2)
                self.body.hands.open.assert_called_once_with("event")

    def test_open_events_persistent_transition_sends_no_shortcut(self):
        for menu in (False, True):
            for attr in ("dark", "dim", "fighting", "more"):
                with self.subTest(menu=menu, attr=attr):
                    page = screen()
                    setattr(page, attr, True)
                    self.body.look.return_value = page
                    self.body.hands.open.reset_mock()
                    with self.assertRaises(Stuck):
                        self.play.open_events(menu=menu)
                    self.body.hands.open.assert_not_called()
                    self.body.tap.assert_not_called()

    def test_event_menu_uses_new_clear_frame_not_loading_tab(self):
        world = screen()
        world.map = object()
        loading = screen(("旅情事記", 400, 210))
        loading.dim = True
        menu = screen(("旅情事記", 600, 310))
        self.body.look.side_effect = [world, loading, menu]
        self.play.open_events(menu=True)
        self.body.hands.open.assert_called_once_with("menu")
        self.body.tap.assert_called_once_with(menu.texts[0])

    def test_event_menu_never_taps_world_text(self):
        world = screen(("旅情事記", 400, 210))
        world.map = object()
        self.body.look.return_value = world
        self.respond.home = Mock()
        with self.assertRaises(Stuck):
            self.play.open_events(menu=True)
        self.body.tap.assert_not_called()
        self.respond.home.assert_not_called()

    def test_one_entrance_that_stays_closed_does_not_end_the_search(self):
        """手機選單慢了一點沒有打開：換下一個入口，不能整個活動都不做。付款和不明確認照樣停。"""
        view = screen()
        view.map = object()
        self.body.view = view
        doors = list(self.play._doors())[-2:]                   # 活動圖示、手機選單
        for door in doors:
            self.play.open_events = Mock(side_effect=Stuck("選單尚未打開"))
            door()
            self.play.open_events.assert_called_once()
        self.play.open_events = Mock(side_effect=PlayerDecision("付款"))
        with self.assertRaises(PlayerDecision):
            doors[1]()


    def test_event_menu_never_recovers_through_late_modal(self):
        world = screen()
        world.map = object()
        self.respond.home = Mock()
        late = screen(("確認", 780, 490))
        late.dim = True
        self.body.look.side_effect = [world, late]
        with self.assertRaises(PlayerDecision):
            self.play.open_events(menu=True)
        self.body.tap.assert_not_called()
        self.respond.home.assert_not_called()

    def test_clear_list_with_reward_icon_false_options_still_reads(self):
        for timed, read in ((False, archive.read), (True, focus.read)):
            with self.subTest(timed=timed):
                page = self.covered_list(timed)
                page.options = [(page.texts[-1], "icon")]
                self.body.look.return_value = page
                self.assertIs(self.play._list_view(read), page)

    def test_archive_title_is_not_a_continue_button(self):
        self.play.tried = {}
        title = ("繼續擲骰！戰力黨！", 1009, 422)
        header = ("版本順序", 435, 664)
        for label in (title, ("開始營業的條件", 1008, 420), ("已完成", 1020, 595)):
            self.assertIsNone(self.play._button(screen(header, label), "清單"))
        view = screen(header, title, ("前往參與", 1200, 630))
        self.assertEqual(self.play._button(view, "清單").text, "前往參與")

    def test_disappearance_needs_a_verified_list_even_after_tap(self):
        self.play.find = Mock(side_effect=[self.card, None, None])
        got, left, why = self.play.event(self.card)
        self.assertEqual((got, left), (0, 300))
        self.assertTrue(why)

    def test_finished_card_is_noticed_although_another_is_misread(self):
        """捲到不同位置再讀一次，別的卡片會有一兩張差一個字（玩家的真截圖移幾格重讀，三次都是這樣）。認得出是同一張就算讀到。"""
        trial, full = Card("折紙小鳥對對碰", "試玩版", left=60), Card("折紙小鳥對對碰", "正式版一", left=400)
        others = [Card("黃金嗷嗚大師賽", "組建戰隊成為奇美拉", left=500), trial, full]
        self.play.known[archive] = [self.card, *others]
        self.play.open_home = self.play._top = Mock()
        self.play._list_view = Mock(return_value=screen())
        misread = replace(others[0], title="黃金嗷鳴大師賽")
        for cards, gone in (([misread, trial, full], True), ([misread, full], False), ([trial, full], False)):
            self.play._absent = False
            self.play._glide = lambda read: iter([(screen(), cards)])
            with patch.object(archive, "read", return_value=cards):
                self.assertIsNone(self.play.find(self.card))
            self.assertEqual(self.play._absent, gone)

    def test_one_unconfirmed_event_does_not_spoil_the_later_ones(self):
        """前面有一張沒能確認、其實已經不在清單上了：後面做完的不能每一張都跟著「沒能確認」。清單很長時也容許少數幾張沒有讀到。"""
        names = "晨光 夜航 海潮 星塵 冬雪 夏風 秋葉 春雨 雲海 山嵐 石橋 竹林 湖心 燈塔 鐘樓 花市 棋局 茶會 書齋 琴聲".split()
        others = [Card(name + "奇遇記", name + "的故事", left=100) for name in names]
        self.play.open_home = self.play._top = Mock()
        self.play._list_view = Mock(return_value=screen())

        def absent(known, listed):
            self.play.known[archive], self.play._absent = [self.card, *known], False
            self.play._glide = lambda read: iter([(screen(), listed)])
            with patch.object(archive, "read", return_value=listed):
                self.assertIsNone(self.play.find(self.card))
            return self.play._absent

        self.assertTrue(absent(others, others[2:]))
        self.assertFalse(absent(others, others[3:]))
        self.assertFalse(absent(others[:5], others[1:5]))
        self.play.find, find = Mock(return_value=None), self.play.find
        self.play.event(replace(others[0]))
        self.play.find = find
        self.assertTrue(absent(others[:5], others[1:5]))

    def test_unverified_entry_can_retry_next_run(self):
        pilot = Pilot(Mock(), Mock(), Mock(), {}, {})
        pilot._play = Mock(return_value=self.play)
        pilot._look_list = Mock(return_value=[self.card])
        pilot._look_focus = Mock(return_value=([], {}, ""))
        pilot.ledger["cards"] = [self.card.plain()]
        self.play.find = Mock(return_value=None)
        self.assertEqual(pilot.events()[0], 0)
        self.assertEqual(pilot.order([self.card], self.play), [self.card])

    def test_timed_ledger_only_updates_matching_reward(self):
        pilot = Pilot(Mock(), Mock(), Mock(), {}, {})
        jade = Timed("評書奇譚", left=100, full=300)
        ticket = replace(jade, left=3, full=5, unit="星軌專票")
        pilot._play = Mock(return_value=self.play)
        pilot._look_list = Mock(return_value=[])
        pilot._look_focus = Mock(return_value=([jade, ticket], {}, ""))
        pilot.ledger["timed"] = [jade.plain(), ticket.plain()]
        self.play.find = Mock(side_effect=[jade, replace(jade, left=0)])
        self.assertEqual(pilot.events()[0], 100)
        self.assertEqual([row["left"] for row in pilot.ledger["timed"]], [0, 3])


class LimitedPageProgress(Session):
    def test_stuck_after_entry_is_not_a_verified_no_reward_result(self):
        def error(title, how, enter, left, minutes):
            self.assertTrue(enter())
            raise Stuck("畫面無法確認")

        self.play._loop = Mock(side_effect=error)
        self.assertEqual(self.play.page("夏日慶典", "", lambda: True), "畫面無法確認")
        self.assertTrue(self.play.unverified)

    def test_time_limit_is_not_a_verified_no_reward_result(self):
        self.play._loop = Mock(return_value="這次先玩到這裡（25 分鐘）")
        self.assertTrue(self.play.page("夏日慶典", "", lambda: True))
        self.assertTrue(self.play.unverified)

    def test_success_and_explicit_skip_keep_existing_semantics(self):
        from bot.play import Skip
        self.play._loop = Mock(return_value="")
        self.play.unverified = True
        self.assertEqual(self.play.page("夏日慶典", "", lambda: True), "")
        self.assertFalse(self.play.unverified)
        self.play._loop.side_effect = Skip("連打3場都沒有新獎勵")
        self.assertEqual(self.play.page("夏日慶典", "", lambda: True), "連打3場都沒有新獎勵")
        self.assertFalse(self.play.unverified)


class ListReturn(Session):
    def test_activity_return_never_taps_background_go_under_unknown_dialog(self):
        from bot.body import Stop
        page = Progress.covered_list(False, ("未知詢問", 780, 320), ("確認", 780, 490),
                                     ("前往參與", 1180, 620))
        self.body.look.side_effect = [page, Stop()]
        with self.assertRaises(PlayerDecision):
            self.play._loop("評書奇譚", "", lambda: True, left=lambda: 100, minutes=1)
        self.body.tap.assert_not_called()

    def test_list_return_waits_for_coherent_frame_before_go(self):
        from bot.body import Stop
        for timed in (False, True):
            self.play.home = self.play.on_focus if timed else self.play.on_list
            for attr, value in (("dark", True), ("dim", True), ("fighting", True),
                                ("more", True), ("map", object())):
                with self.subTest(timed=timed, attr=attr):
                    stale = Progress.covered_list(timed, ("前往參與", 1180, 620))
                    setattr(stale, attr, value)
                    clean = Progress.covered_list(timed, ("前往參與", 1120, 580))
                    self.body.tap.reset_mock()
                    self.body.look.side_effect = [stale, clean, Stop()]
                    with self.assertRaises(Stop):
                        self.play._loop("評書奇譚", "", lambda: True, left=lambda: 100, minutes=1)
                    self.body.tap.assert_called_once_with(clean.texts[-1], strict=True)

    def test_persistent_conflicting_return_never_reenters_or_records_departure(self):
        from bot.play import Skip
        stale = Progress.covered_list(False)
        stale.fighting = True
        self.play._left_list = False
        self.body.look.return_value = stale
        entered = Mock(side_effect=[True, False])
        with self.assertRaisesRegex(Skip, "保留進度"):
            self.play._loop("評書奇譚", "", entered, left=lambda: 100, minutes=1)
        entered.assert_called_once()
        self.body.tap.assert_not_called()
        self.assertFalse(self.play._left_list)
        self.assertTrue(self.play.unverified)
        self.assertLessEqual(self.body.look.call_count, 13)

    def test_list_recognition_and_arrival_reject_battle_or_dialogue(self):
        for timed, read in ((False, archive.read), (True, focus.read)):
            check = self.play.on_focus if timed else self.play.on_list
            for attr in ("fighting", "more"):
                with self.subTest(timed=timed, attr=attr):
                    stale = Progress.covered_list(timed)
                    setattr(stale, attr, True)
                    clean = Progress.covered_list(timed)
                    self.assertFalse(self.play._arrived(stale, check))
                    self.body.look.side_effect = [stale, clean]
                    self.assertIs(self.play._list_view(read), clean)
                    self.body.look.side_effect = None
                    self.body.look.return_value = stale
                    with self.assertRaises(Stuck):
                        self.play._list_view(read)
                    self.body.tap.assert_not_called()
                    self.body.drag.assert_not_called()

    def test_reach_and_focus_entry_wait_for_battle_or_dialogue_to_clear(self):
        for attr in ("fighting", "more"):
            with self.subTest(attr=attr):
                stale, clean = Progress.covered_list(False), Progress.covered_list(False)
                setattr(stale, attr, True)
                self.play._clear = Mock(side_effect=[stale, clean])
                self.assertTrue(self.play.reach())
                self.assertEqual(self.play._clear.call_count, 2)
                self.body.tap.assert_not_called()
                self.play.open_list = Mock()
                self.body.look.return_value = stale
                self.play._clear = Mock(side_effect=[stale, Progress.covered_list(True)])
                self.assertTrue(self.play.open_focus())
                self.assertEqual(self.play._clear.call_count, 2)
                self.body.tap.assert_not_called()

    def test_manual_touch_after_list_go_requires_fresh_position(self):
        from bot.body import Body, Stop
        stale = Progress.covered_list(False, ("前往參與", 1180, 620))
        clean = Progress.covered_list(False, ("前往參與", 1120, 580))
        self.body.view = stale
        self.body.give_way = Mock(side_effect=[True, False])
        self.body._disturbed = Mock(return_value=False)
        self.body.tap = Mock(wraps=Body.tap.__get__(self.body))
        self.body.hands.tap.return_value = True
        self.body.look.side_effect = [stale, clean, Stop()]
        with self.assertRaises(Stop):
            self.play._loop("評書奇譚", "", lambda: True, left=lambda: 100, minutes=1)
        self.body.hands.tap.assert_called_once_with(1120, 580)
        self.body._disturbed.assert_not_called()


class CardTouch(Session):
    def test_manual_touch_after_card_read_rechecks_card_before_entry(self):
        from bot.body import Body
        for card in (Card("評書奇譚", "故事", left=300, x=780, y=420),
                     Timed("泡泡大作戰", full=300, left=300, x=1180, y=420)):
            with self.subTest(title=card.title):
                moved = replace(card, y=210)
                self.play.find = Mock(side_effect=[card, moved, replace(moved, left=120)])
                self.play._loop = Mock(side_effect=lambda title, how, enter, left, minutes: enter() and "")
                self.body.view = Progress.covered_list(isinstance(card, Timed))
                self.body.give_way = Mock(side_effect=[True, False])
                self.body._disturbed = Mock(return_value=False)
                self.body.tap = Mock(wraps=Body.tap.__get__(self.body))
                self.body.hands.tap.reset_mock()
                self.body.hands.tap.return_value = True
                self.assertEqual(self.play.event(card)[:2], (180, 120))
                self.body.hands.tap.assert_called_once_with(moved.x, moved.y)
                self.body._disturbed.assert_not_called()

    def test_two_manual_touches_never_send_card_or_record_entry(self):
        from bot.body import Body
        card = Card("評書奇譚", "故事", left=300, x=780, y=420)
        self.play.find = Mock(return_value=card)
        self.play._loop = Mock(side_effect=lambda title, how, enter, left, minutes: enter() and "")
        self.body.view = Progress.covered_list()
        self.body.give_way = Mock(return_value=True)
        self.body._disturbed = Mock(return_value=False)
        self.body.tap = Mock(wraps=Body.tap.__get__(self.body))
        self.body.hands.tap.return_value = True
        got, left, why = self.play.event(card)
        self.assertEqual((got, left), (0, 300))
        self.assertIn("沒有點進活動", why)
        self.body.hands.tap.assert_not_called()
        self.assertTrue(self.play.unverified)
        self.assertEqual(self.play.find.call_count, 2)

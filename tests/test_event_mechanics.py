"""活動內頁使用合成文字及假觸控。驗證每一個動作和不能前進的情境。"""
from unittest.mock import Mock

from test_video_recovery import Session, screen
from bot.body import Body, PlayerDecision, Stuck
from bot.play import Skip
from bot import archive, event_steps
from bot.ocr import Text


class ChallengeRows(Session):
    def setUp(self):
        super().setUp()
        self.body.hands.kind = "phone"
        self.play.agent.start("餘暉殘卷", "")
        self.play.tried, self.play.pokes = {}, {}
        self.play.same, self.play.sign, self.play.limited = 0, "", False

    def test_unfinished_stage_precedes_cleared_or_locked_stage(self):
        page = screen(("未通關", 760, 306), ("挑戰", 1100, 310),
                      ("已通關", 760, 432), ("挑戰", 1100, 430),
                      ("尚未解锁", 760, 551), ("挑戰", 1100, 550))
        self.assertIs(self.play._button(page, "章節"), page.texts[1])

    def test_spent_claims_and_unavailable_stages_are_not_buttons(self):
        for marker, label in [("已領取", "領取"), ("已领取", "领取"), ("未達成", "領取"),
                              ("未解鎖", "開始挑戰"), ("已完成", "挑戰"), ("尚未開放", "前往")]:
            with self.subTest(marker=marker):
                page = screen((marker, 810, 460), (label, 1080, 460))
                self.assertIsNone(self.play._button(page, marker))

    def test_completed_stage_can_still_claim_and_other_columns_stay_independent(self):
        page = screen(("已完成", 805, 555), ("領取", 1100, 555))
        self.assertEqual(self.play._button(page, "獎勵").text, "領取")
        page = screen(("已領取", 320, 560), ("領取", 1070, 560))
        self.assertEqual(self.play._button(page, "獎勵").text, "領取")

    def test_clock_does_not_allow_repeated_taps_on_dead_action(self):
        for timer in ("10:03", "10:02", "10:01", "10:00"):
            view = screen((timer, 710, 100), ("開始挑戰", 1110, 552))
            self.play._ask_player = Mock()
            self.body.look.return_value = view
            self.play._page(view, "餘暉殘卷")
        self.assertEqual(self.actions(), ["開始挑戰", "開始挑戰"])

    def test_failed_touch_is_not_counted_as_a_failed_button(self):
        page = screen(("開始挑戰", 1110, 552))
        self.body.look.return_value = page
        self.play._ask_player = Mock()
        self.body.tap.side_effect = [False, False, True]
        for _ in range(3):
            self.play._page(page, "餘暉殘卷")
        self.assertEqual(self.body.tap.call_count, 3)

    def test_clock_change_does_not_hide_new_round(self):
        for stage in ("第一關", "第一關", "第二關"):
            self.play._page(screen((stage, 600, 154), ("開始挑戰", 1110, 552)), "餘暉殘卷")
        self.assertEqual(self.body.tap.call_count, 3)

    def test_focus_countdown_cannot_become_an_archive_card(self):
        view = screen(("本期獎勵進度", 660, 112), ("常時傳略", 147, 251))
        view.texts.extend([Text("2天21小時", 566, 484, 692, 511),
                           Text("週期積分獎勵", 562, 604, 781, 638),
                           Text("進度說明", 555, 633, 770, 668)])
        view.reader = Mock()
        view.reader.line.return_value = "", 0.
        self.assertTrue(archive.read(view))
        self.assertTrue(self.play.on_focus(view))
        self.assertFalse(self.play.on_list(view))

    def test_interrupted_list_gestures_stop_with_no_cooldown(self):
        self.body.tap.return_value = False
        target = screen(("前往", 1000, 590)).texts[0]
        with self.assertRaises(Skip):
            for _ in range(3):
                self.play._press_button(target, "清單")
        self.assertTrue(self.play.unverified)
        self.assertFalse(self.play.tried)


class EventDecisions(Session):
    def test_event_choices_must_not_use_the_story_fallback(self):
        self.respond.event = True
        for action in ("支持選手", "交換幻寵", "投入材料"):
            view = screen((action, 964, 457))
            view.options = [(view.texts[0], "talk")]
            with self.subTest(action=action), self.assertRaises(PlayerDecision):
                self.respond.step(view)
        self.body.tap.assert_not_called()

    def test_support_title_and_confirmation_in_different_ocr_blocks(self):
        self.respond.event = True
        view = screen(("支持選手", 766, 260), ("取消", 484, 500), ("確認", 960, 500))
        self.assertEqual(self.respond.step(view), "refuse")
        self.assertEqual(self.actions(), ["取消"])

    def test_event_cost_question_with_choices_accepts_only_explicit_refusal(self):
        self.respond.event = True
        view = screen(("是否使用列車基金", 600, 286), ("參加", 936, 397), ("拒絕", 950, 524))
        view.options = [(t, "talk") for t in view.texts[1:]]
        self.respond.step(view)
        self.assertEqual(self.actions(), ["拒絕"])

    def test_event_specific_payments_cannot_be_confirmed(self):
        self.respond.event = True
        for note in ("是否花費10點心支持選手", "确认支持这名选手吗", "是否使用列車基金",
                     "是否使用潮玩禮券抽取", "是否花费5愿力结晶", "消耗2張入場券", "是否消耗食材"):
            with self.subTest(note=note):
                view = screen((note, 750, 280), ("取消", 450, 501), ("確認", 930, 501))
                self.body.tap.reset_mock()
                self.assertEqual(self.respond.step(view), "refuse")
                self.assertEqual(self.actions(), ["取消"])

    def test_direct_event_actions_never_start_a_spend_or_match(self):
        self.play.agent.start("點心糕餅向前衝", "")
        self.play.tried = {}
        for action in ("立即支持", "支持", "開始抽取", "加注", "開始匹配", "前往抽獎",
                       "开始重掷", "投入材料", "開始下注", "交換幻寵"):
            with self.subTest(action=action):
                page = screen((action, 1000, 580))
                self.assertTrue(self.play.agent.costly(page, 1000, 580))
                self.assertIsNone(self.play._button(page, "活動"))

    def test_free_observation_and_rewards_stay_available(self):
        self.play.agent.start("點心糕餅向前衝", "")
        self.play.tried = {}
        page = screen(("支持選手可獲得觀賽積分", 425, 310), ("領取觀賽積分", 380, 490),
                      ("前往觀賽", 1100, 580))
        self.assertEqual(self.play._button(page, "活動").text, "前往觀賽")
        view = screen(("獲得列車基金", 780, 320), ("確認", 780, 500))
        self.assertEqual(self.respond.step(view), "confirm")


class Tournament(Session):
    @staticmethod
    def battle():
        v = screen()
        v.fighting = True
        v.switch_on = Mock(return_value=True)
        return v

    def test_four_fights_reach_league_receipt(self):
        end = screen(("戰鬥勝利", 780, 212), ("退出關卡", 968, 595))
        receipt = screen(("獲得物品", 780, 134), ("點擊空白處關閉", 780, 662))
        self.body.look.side_effect = [self.battle(), end] * 4 + [receipt, Stuck("結算後")]
        self.assertEqual(self.play.page("磐岩鎮超級聯賽", "", lambda: True), "結算後")
        self.assertEqual(self.respond.fights, 4)
        self.assertEqual(self.play.gains, 1)

    def test_loading_during_a_fight_is_not_another_battle(self):
        loading = screen()
        loading.dark = True
        self.body.look.side_effect = [self.battle(), loading] * 5 + [Stuck("結束")]
        self.assertEqual(self.play.page("評書奇譚", "", lambda: True), "結束")
        self.assertEqual(self.respond.fights, 0)

    def test_endless_replays_stop_before_starting_another_round(self):
        end = screen(("戰鬥勝利", 780, 212), ("退出關卡", 968, 595))
        start = screen(("開始挑戰", 980, 581))
        start.close = (1438, 43)
        for name, limit in (("磐岩鎮超級聯賽", 4), ("評書奇譚", 3)):
            with self.subTest(name=name):
                self.body.tap.reset_mock()
                self.body.look.side_effect = [self.battle(), end] * limit + [start, Stuck("結束")]
                self.assertIn("沒有新獎勵", self.play.page(name, "", lambda: True))
                self.assertNotIn("開始挑戰", self.actions())

    def test_league_season_title_still_reaches_the_fourth_fight(self):
        """清單標題可能帶賽季或常駐後綴，不能因此套用一般活動的三場上限。"""
        end = screen(("戰鬥勝利", 780, 212), ("退出關卡", 968, 595))
        start = screen(("開始挑戰", 980, 581))
        start.close = (1438, 43)
        self.body.look.side_effect = [self.battle(), end] * 3 + [start, Stuck("第四場已開始")]
        self.assertEqual(self.play.page("磐岩鎮超級聯賽・常駐挑戰", "", lambda: True), "第四場已開始")
        self.assertIn("開始挑戰", self.actions())


class BirdTurns(Session):
    title = "摺紙小鳥對對碰"

    @staticmethod
    def board(*extra, steps="剩餘步數 12", x=452, grid=None):
        from test_birds import board_view
        view = board_view(grid, x=x)
        view.texts = screen((steps, 196, 130), *extra).texts
        return view

    def play_frames(self, frames, title=None):
        self.body.hands.kind = "phone"
        self.body.look.side_effect = [*frames, Stuck("讀完")]
        return self.play.page(title or self.title, "", lambda: True)

    def test_stable_board_is_played_once_without_scene_tap(self):
        self.assertEqual(self.play_frames([self.board(), self.board(), self.board(), self.board()],
                                          "折纸小鸟对对碰"), "讀完")
        self.body.drag.assert_called_once_with(644, 246, 644, 310, .28, hold=False)
        self.body.tap.assert_not_called()

    def test_season_suffix_keeps_the_bird_board_guard(self):
        self.assertEqual(self.play_frames([self.board(), self.board(), self.board(), self.board()],
                                          "摺紙小鳥對對碰・復刻挑戰"), "讀完")
        self.body.drag.assert_called_once_with(644, 246, 644, 310, .28, hold=False)
        self.body.tap.assert_not_called()

    def test_new_turn_is_confirmed_again(self):
        from test_birds import tiles
        next_board = self.board(steps="剩余步数11", grid=tiles().T)
        self.play_frames([self.board(), self.board(), next_board, next_board])
        self.assertEqual(self.body.drag.call_count, 2)
        self.body.tap.assert_not_called()

    def test_changing_board_without_exact_step_progress_never_drags_again(self):
        from test_birds import tiles
        for steps, grid in (("剩餘步數12", tiles().T), ("剩餘步數13", tiles().T),
                            ("剩餘步數10", tiles().T), ("剩餘步數11", tiles())):
            with self.subTest(steps=steps):
                self.body.drag.reset_mock()
                self.body.tap.reset_mock()
                changed = self.board(steps=steps, x=430, grid=grid)
                self.play_frames([self.board(), self.board(), changed, changed])
                self.body.drag.assert_called_once()
                self.body.tap.assert_not_called()

    def test_unreadable_board_after_drag_does_not_trigger_story_advance(self):
        for frame in (screen(), screen(("動畫", 780, 300)), screen(("點選空白處繼續", 780, 590))):
            with self.subTest(text=frame.joined()):
                self.body.drag.reset_mock()
                self.body.tap.reset_mock()
                self.play_frames([self.board(), self.board(), frame, frame])
                self.body.drag.assert_called_once()
                self.body.tap.assert_not_called()

    def test_late_unknown_confirmation_stops_after_drag(self):
        prompt = screen(("確認", 780, 500))
        with self.assertRaises(PlayerDecision):
            self.play_frames([self.board(), self.board(), prompt])
        self.body.drag.assert_called_once()
        self.body.tap.assert_not_called()

    def test_clear_new_board_after_missing_step_counter_recovers(self):
        from test_birds import tiles
        next_board = self.board(steps="剩余步数11", grid=tiles().T)
        self.play_frames([self.board(), self.board(), screen(), screen(), next_board, next_board])
        self.assertEqual(self.body.drag.call_count, 2)
        self.body.tap.assert_not_called()

    def test_pending_bird_move_waits_with_bound(self):
        self.assertIn("棋盤", self.play_frames([self.board(), self.board()] + [screen()] * 14))
        self.body.drag.assert_called_once()
        self.body.tap.assert_not_called()
        self.assertTrue(self.play.unverified)

    def test_bird_failed_drag_does_not_lock_the_same_board(self):
        self.body.drag.side_effect = [False, True]
        self.play_frames([self.board()] * 4)
        self.assertEqual(self.body.drag.call_count, 2)
        self.body.tap.assert_not_called()

    def test_clear_bird_result_opens_next_game(self):
        won = screen(("挑戰成功", 780, 138), ("退出關卡", 968, 595))
        self.play_frames([self.board(), self.board(), won, self.board(), self.board()])
        self.assertEqual(self.body.drag.call_count, 2)
        self.assertEqual(self.actions(), ["退出關卡"])

    def test_bird_receipt_preserved_but_payment_overlay_stops(self):
        earned = screen(("獲得物品", 780, 134), ("點擊空白處關閉", 780, 662))
        self.play_frames([self.board(), self.board(), earned])
        self.assertEqual(self.actions(), ["blank"])
        self.body.tap.reset_mock()
        self.body.drag.reset_mock()
        blocked = screen(("獲得物品", 780, 134), ("點擊空白處關閉", 780, 662),
                         ("是否消耗星瓊？", 730, 320), ("確認", 974, 490))
        with self.assertRaises(PlayerDecision):
            self.play_frames([self.board(), self.board(), blocked])
        self.body.drag.assert_called_once()
        self.body.tap.assert_not_called()

    def test_never_drag_into_overlay_or_changed_frame(self):
        for fresh in [self.board(("同意", 780, 560)), self.board(("取消", 700, 556)),
                      self.board(("確認", 700, 560)), self.board(("消耗點心", 750, 526)),
                      self.board(("請選擇獎勵", 780, 96)), self.board(("對手回合", 778, 85)),
                      self.board(steps="剩餘步數0"), self.board(steps="剩餘步數11"),
                      self.board(x=432), screen()]:
            with self.subTest(label=fresh.joined()):
                self.play_frames([self.board(), fresh])
                self.body.drag.assert_not_called()
                self.body.tap.assert_not_called()

    def test_wrong_game_and_ambiguous_board_do_not_drag(self):
        self.play_frames([self.board()], "地宮迷蹤")
        self.play_frames([self.board(steps="步數"), self.board(steps="步數")])
        self.body.drag.assert_not_called()

    def test_unverified_board_stops_instead_of_using_story_taps(self):
        blank = screen(("剩餘步數12", 196, 130))
        self.assertIn("棋盤", self.play_frames([blank] * 10))
        self.body.tap.assert_not_called()
        self.body.drag.assert_not_called()
        self.assertTrue(self.play.unverified)

    def test_unverified_state_does_not_leak_into_next_activity(self):
        self.play.unverified = True
        # Stuck 表示新活動也無法確認。用明確的停止原因結束測試，單獨檢查狀態重置。
        self.body.look.side_effect = [screen(), Skip("測試結束")]
        self.assertEqual(self.play.page("地宮迷蹤", "", lambda: True), "測試結束")
        self.assertFalse(self.play.unverified)


class ActivityTurns(Session):
    def run_frames(self, title, frames):
        self.body.hands.kind = "phone"
        self.body.look.side_effect = [*frames, Stuck("讀完")]
        return self.play.page(title, "", lambda: True)

    def test_specific_actions_beat_exit_or_scene_tap(self):
        for title, mark, action in [
            ("星際和平盛典：成名之路", "預熱階段完成", "進入決賽"),
            ("磐岩鎮超級聯賽", "第2場", "下一場挑戰"),
            ("磐岩鎮超級聯賽", "第1場", "抽選對手"),
            ("上骰了！战力党！", "我方回合", "掷骰"),
            ("繼續擲骰！戰力黨！", "你的回合", "擲骰"),
            ("黃金迷境大飯店", "農田", "收成"),
            ("杯中逸事", "調酒", "接待客人"),
        ]:
            with self.subTest(title=title, action=action):
                self.body.tap.reset_mock()
                v = screen((mark, 280, 128), (action, 1130, 590))
                if action in ("進入決賽", "下一場挑戰"):
                    v.texts += screen(("戰鬥勝利", 780, 170), ("退出關卡", 400, 590)).texts
                self.run_frames(title, [v, v])
                self.assertEqual(self.actions(), [action])

    def test_paid_or_stale_action_is_not_sent(self):
        action = ("擲骰", 1180, 550)
        turn = ("我方回合", 330, 166)
        for changed in [screen(("對方回合", 330, 166), action), screen(turn, action, ("消耗代幣", 620, 450)),
                        screen(turn, ("擲骰", 972, 488)), screen(turn, action, ("取消", 560, 531)),
                        screen(turn, action, ("確認", 788, 518))]:
            self.body.tap.reset_mock()
            self.run_frames("擲骰吧！戰力黨！", [screen(turn, action), changed])
            self.body.tap.assert_not_called()

    def test_player_touch_after_second_frame_requires_new_turn_check(self):
        """第二張畫面後玩家接手，即使肉眼看起來沒變，也不能送出剛核對的階段動作。"""
        cases = (
            ("擲骰吧！戰力黨！", "我方回合", "擲骰"),
            ("杯中逸事", "調酒", "接待客人"),
            ("黃金迷境大飯店", "農田", "收成"),
            ("磐岩鎮超級聯賽", "第1場", "抽選對手"),
            ("星際和平盛典：成名之路", "預熱階段完成", "進入決賽"),
        )
        for title, marker, action in cases:
            with self.subTest(title=title):
                page = screen((marker, 280, 128), (action, 1130, 590))
                self.body.view = page
                self.body.give_way = Mock(return_value=True)
                self.body._disturbed = Mock(return_value=False)
                self.body.tap = Mock(wraps=Body.tap.__get__(self.body))
                self.body.hands.tap.reset_mock()
                self.body.hands.tap.return_value = True
                self.run_frames(title, [page, page])
                self.body.hands.tap.assert_not_called()
                self.assertEqual(self.play.tried, {})
                self.assertEqual(self.play.interruptions, 1)

    def test_interrupted_turn_recovers_only_after_rechecking_two_frames(self):
        page = screen(("我方回合", 345, 120), ("擲骰", 1110, 575))
        self.body.view = page
        self.body.give_way = Mock(side_effect=[True, False])
        self.body._disturbed = Mock(return_value=False)
        self.body.tap = Mock(wraps=Body.tap.__get__(self.body))
        self.body.hands.tap.return_value = True
        self.run_frames("擲骰吧！戰力黨！", [page, page, page, page])
        self.assertEqual(self.body.give_way.call_count, 2)
        self.body.hands.tap.assert_called_once_with(1110, 575)
        self.assertTrue(self.play.dice_sent)
        self.assertEqual(self.play.interruptions, 0)

    def test_three_turn_interruptions_stop_without_sending_a_gesture(self):
        page = screen(("我方回合", 345, 120), ("擲骰", 1110, 575))
        self.body.view = page
        self.body.give_way = Mock(return_value=True)
        self.body._disturbed = Mock(return_value=False)
        self.body.tap = Mock(wraps=Body.tap.__get__(self.body))
        self.body.hands.tap.return_value = True
        why = self.run_frames("擲骰吧！戰力黨！", [page] * 12)
        self.assertIn("下次再試", why)
        self.assertTrue(self.play.unverified)
        self.assertEqual(self.body.give_way.call_count, 3)
        self.body.hands.tap.assert_not_called()

    def test_dice_turn_does_not_repeat_or_apply_to_another_game(self):
        page = screen(("我方回合", 345, 120), ("擲骰", 1110, 575))
        self.run_frames("地宮迷蹤", [page])
        self.body.tap.assert_not_called()
        self.run_frames("擲骰吧！戰力黨！", [page] * 10)
        self.assertEqual(self.actions(), ["擲骰"])

    def test_dice_ocr_jitter_is_not_a_new_turn(self):
        a = screen(("我方回合", 345, 120), ("擲骰", 1110, 575), ("活動說明", 300, 48))
        b = screen(("我方回合", 345, 120), ("擲骰", 1110, 575), ("活動說眀", 300, 48))
        self.run_frames("擲骰吧！戰力黨！", [a, a, b, b])
        self.assertEqual(self.actions(), ["擲骰"])

    def test_dice_can_resume_after_confirmed_opponent_phase(self):
        own = screen(("我方回合", 345, 120), ("擲骰", 1110, 575))
        other = screen(("對手回合", 345, 120))
        self.run_frames("擲骰吧！戰力黨！", [own, own, other, other, own, own])
        self.assertEqual(self.actions(), ["擲骰", "擲骰"])

    def test_dice_one_opponent_frame_or_ambiguous_phase_cannot_rearm(self):
        own = screen(("我方回合", 345, 120), ("擲骰", 1110, 575))
        other = screen(("對手回合", 345, 120))
        both = screen(("對手回合", 345, 120), ("我方回合", 450, 120))
        dim = screen(("對手回合", 345, 120))
        dim.dim = True
        waiting = screen(("等待對手", 345, 120))
        for sequence in ([other], [other, both], [dim, dim], [waiting, waiting],
                         [screen(), screen()]):
            with self.subTest(sequence=sequence):
                self.body.tap.reset_mock()
                self.run_frames("擲骰吧！戰力黨！", [own, own, *sequence, own, own])
                self.assertEqual(self.actions(), ["擲骰"])

    def test_dice_opponent_phase_never_taps_or_hides_late_choice(self):
        own = screen(("我方回合", 345, 120), ("擲骰", 1110, 575))
        other = screen(("對手回合", 345, 120))
        late = screen(("對手回合", 345, 120), ("確認", 780, 520), ("消耗代幣", 650, 430))
        with self.assertRaises(PlayerDecision):
            self.run_frames("擲骰吧！戰力黨！", [own, own, other, late])
        self.assertEqual(self.actions(), ["擲骰"])

    def test_dice_unknown_phase_wait_is_bounded_without_generic_taps(self):
        own = screen(("我方回合", 345, 120), ("擲骰", 1110, 575))
        why = self.run_frames("擲骰吧！戰力黨！", [own, own] + [screen()] * 13)
        self.assertIn("尚未確認下一回合", why)
        self.assertEqual(self.actions(), ["擲骰"])

    def test_dice_after_confirmed_opponent_waits_for_our_next_turn(self):
        own = screen(("我方回合", 345, 120), ("擲骰", 1110, 575))
        other = screen(("對手回合", 345, 120))
        unknown = screen()
        unknown.more = True
        self.run_frames("擲骰吧！戰力黨！",
                        [own, own, other, other, unknown, unknown, own, own])
        self.assertEqual(self.actions(), ["擲骰", "擲骰"])

    def test_dice_after_opponent_unknown_wait_has_bound(self):
        own = screen(("我方回合", 345, 120), ("擲骰", 1110, 575))
        other = screen(("對手回合", 345, 120))
        why = self.run_frames("擲骰吧！戰力黨！", [own, own, other, other] + [screen()] * 14)
        self.assertIn("尚未確認下一回合", why)
        self.assertEqual(self.actions(), ["擲骰"])

    def test_dice_unknown_confirmation_cannot_bypass_active_turn_guard(self):
        own = screen(("我方回合", 345, 120), ("擲骰", 1110, 575))
        other = screen(("對手回合", 345, 120))
        for prior in ([], [other, other]):
            for modal in (screen(("確認", 780, 520)),
                          screen(("我方回合", 345, 120), ("擲骰", 1110, 575), ("確認", 780, 520)),
                          screen(("獲得物品", 780, 135), ("確認", 780, 520)),
                          screen(("獲得物品", 780, 135), ("點擊空白處關閉", 780, 662), ("確認", 780, 520))):
                with self.subTest(prior=bool(prior), own_marker=len(modal.texts) > 1):
                    self.body.tap.reset_mock()
                    with self.assertRaises(PlayerDecision):
                        self.run_frames("擲骰吧！戰力黨！", [own, own, *prior, modal])
                    self.assertEqual(self.actions(), ["擲骰"])

    def test_dice_first_seen_opponent_also_protects_transition(self):
        other = screen(("對手回合", 345, 120))
        unknown = screen()
        unknown.more = True
        own = screen(("我方回合", 345, 120), ("擲骰", 1110, 575))
        self.run_frames("擲骰吧！戰力黨！", [other, other, unknown, own, own])
        self.assertEqual(self.actions(), ["擲骰"])

    def test_dice_after_confirmed_opponent_preserves_explicit_receipt(self):
        own = screen(("我方回合", 345, 120), ("擲骰", 1110, 575))
        other = screen(("對手回合", 345, 120))
        receipt = screen(("獲得物品", 780, 135), ("點擊空白處關閉", 780, 662))
        self.run_frames("擲骰吧！戰力黨！", [own, own, other, other, receipt])
        self.assertEqual(self.actions(), ["擲骰", "blank"])
        self.assertEqual(self.play.gains, 1)

    def test_dice_result_overlay_keeps_active_game_guard(self):
        rule = event_steps.turn_rule("擲骰吧！戰力黨！")
        cases = (
            screen(("挑戰成功", 780, 212)),
            screen(("挑戰成功", 780, 212), ("點擊空白處關閉", 780, 662)),
            screen(("挑戰成功", 780, 212), ("挑戰失敗", 790, 300)),
            screen(("獲得物品", 780, 135), ("點擊空白處關閉", 780, 662)),
        )
        cases[0].more = True
        cases[-1].more = True
        for page in cases:
            with self.subTest(texts=[t.text for t in page.texts], more=page.more):
                self.play.dice_active = self.play.dice_sent = True
                self.play.dice_other = self.play.dice_wait = self.play.turn_wait = 0
                self.assertTrue(self.play._activity_turn(page, rule))
                self.assertTrue(self.play.dice_active)

    def test_dice_result_cannot_hide_unknown_confirmation(self):
        rule = event_steps.turn_rule("擲骰吧！戰力黨！")
        for result in ("挑戰成功", "挑戰失敗"):
            with self.subTest(result=result):
                self.play.dice_active = self.play.dice_sent = True
                self.play.dice_other = self.play.dice_wait = self.play.turn_wait = 0
                modal = screen((result, 780, 212), ("確認", 780, 520))
                with self.assertRaises(PlayerDecision):
                    self.play._activity_turn(modal, rule)

    def test_dice_clear_result_still_releases_existing_flow(self):
        rule = event_steps.turn_rule("擲骰吧！戰力黨！")
        for result in ("挑戰成功", "挑戰失敗"):
            with self.subTest(result=result):
                self.play.dice_active = self.play.dice_sent = True
                self.play.dice_other = self.play.dice_wait = self.play.turn_wait = 0
                self.assertFalse(self.play._activity_turn(screen((result, 780, 212)), rule))

    def test_bar_customer_ocr_jitter_does_not_repeat_reception(self):
        a = screen(("調酒", 280, 128), ("接待客人", 1130, 590), ("活動說明", 300, 48))
        b = screen(("調酒", 280, 128), ("接待客人", 1130, 590), ("活動說眀", 300, 48))
        self.run_frames("杯中逸事", [a, a, b, b])
        self.assertEqual(self.actions(), ["接待客人"])

    def test_bar_customer_can_resume_only_after_two_clear_absent_frames(self):
        customer = screen(("調酒", 280, 128), ("接待客人", 1130, 590))
        between = screen(("驚夢酒吧", 280, 128), ("今日委託", 780, 330))
        self.run_frames("杯中逸事", [customer, customer, between, between, customer, customer])
        self.assertEqual(self.actions(), ["接待客人", "接待客人"])

    def test_bar_one_or_unclear_absent_frame_cannot_rearm_customer(self):
        customer = screen(("調酒", 280, 128), ("接待客人", 1130, 590))
        clear = screen(("驚夢酒吧", 280, 128), ("今日委託", 780, 330))
        dim = screen(("驚夢酒吧", 280, 128))
        dim.dim = True
        for sequence in ([clear], [dim, dim], [screen(), screen()]):
            with self.subTest(sequence=sequence):
                self.body.tap.reset_mock()
                self.run_frames("杯中逸事", [customer, customer, *sequence, customer, customer])
                self.assertEqual(self.actions(), ["接待客人"])

    def test_bar_customer_latch_is_bounded_and_keeps_late_cost_blocked(self):
        customer = screen(("調酒", 280, 128), ("接待客人", 1130, 590))
        why = self.run_frames("杯中逸事", [customer] * 16)
        self.assertIn("活動動作後一直看不到明確進展", why)
        self.assertEqual(self.actions(), ["接待客人"])

        self.body.tap.reset_mock()
        late = screen(("調酒", 280, 128), ("接待客人", 1130, 590),
                      ("確認", 780, 520), ("消耗代幣", 650, 430))
        with self.assertRaises(PlayerDecision):
            self.run_frames("杯中逸事", [customer, customer, late])
        self.assertEqual(self.actions(), ["接待客人"])

    def test_latched_action_receipt_title_cannot_hide_unknown_confirmation(self):
        for title, marker, action in (
            ("杯中逸事", "調酒", "接待客人"),
            ("黃金迷境大飯店", "農田", "收成"),
        ):
            sent = screen((marker, 280, 128), (action, 1130, 590))
            for modal in (
                screen(("獲得物品", 780, 135), ("確認", 780, 520)),
                screen(("獲得物品", 780, 135), ("點擊空白處關閉", 780, 662),
                       ("確認", 780, 520)),
            ):
                with self.subTest(title=title, blank=len(modal.texts) > 2):
                    self.body.tap.reset_mock()
                    with self.assertRaises(PlayerDecision):
                        self.run_frames(title, [sent, sent, modal])
                    self.assertEqual(self.actions(), [action])

    def test_latched_action_preserves_explicit_safe_receipt(self):
        for title, marker, action in (
            ("杯中逸事", "調酒", "接待客人"),
            ("黃金迷境大飯店", "農田", "收成"),
        ):
            with self.subTest(title=title):
                self.body.tap.reset_mock()
                sent = screen((marker, 280, 128), (action, 1130, 590))
                receipt = screen(("獲得物品", 780, 135), ("點擊空白處關閉", 780, 662))
                self.run_frames(title, [sent, sent, receipt])
                self.assertEqual(self.actions(), [action, "blank"])

    def test_latched_action_result_overlay_stays_latched(self):
        rule = event_steps.turn_rule("杯中逸事")
        for attr in ("dark", "dim", "more"):
            stale = screen(("挑戰成功", 780, 212))
            setattr(stale, attr, True)
            with self.subTest(attr=attr):
                self.play.action_sent = True
                self.play.action_clear = self.play.action_wait = 0
                self.assertTrue(self.play._activity_turn(stale, rule))
                self.assertTrue(self.play.action_sent)

    def test_latched_action_result_cannot_hide_unknown_confirmation(self):
        rule = event_steps.turn_rule("黃金迷境大飯店")
        for result in ("挑戰成功", "挑戰失敗"):
            with self.subTest(result=result):
                self.play.action_sent = True
                self.play.action_clear = self.play.action_wait = 0
                modal = screen((result, 780, 212), ("確認", 780, 520))
                with self.assertRaises(PlayerDecision):
                    self.play._activity_turn(modal, rule)
                self.assertTrue(self.play.action_sent)

    def test_latched_action_conflicting_result_and_residual_receipt_wait(self):
        rule = event_steps.turn_rule("杯中逸事")
        cases = (
            screen(("挑戰成功", 780, 212), ("挑戰失敗", 790, 300)),
            screen(("挑戰成功", 780, 212), ("點擊空白處關閉", 780, 662)),
            screen(("獲得物品", 780, 135), ("點擊空白處關閉", 780, 662)),
        )
        cases[-1].more = True
        for page in cases:
            with self.subTest(texts=[t.text for t in page.texts], more=page.more):
                self.play.action_sent = True
                self.play.action_clear = self.play.action_wait = 0
                self.assertTrue(self.play._activity_turn(page, rule))
                self.assertTrue(self.play.action_sent)

    def test_latched_action_clear_result_still_releases_existing_flow(self):
        rule = event_steps.turn_rule("杯中逸事")
        for result in ("挑戰成功", "挑戰失敗"):
            with self.subTest(result=result):
                self.play.action_sent = True
                self.play.action_clear = self.play.action_wait = 0
                self.assertFalse(self.play._activity_turn(screen((result, 780, 212)), rule))
                self.assertFalse(self.play.action_sent)

    def test_farm_ocr_jitter_does_not_repeat_harvest(self):
        a = screen(("農田", 280, 128), ("收成", 1130, 590), ("活動說明", 300, 48))
        b = screen(("農田", 280, 128), ("收成", 1130, 590), ("活動說眀", 300, 48))
        self.run_frames("黃金迷境大飯店", [a, a, b, b])
        self.assertEqual(self.actions(), ["收成"])

    def test_farm_can_harvest_again_after_two_clear_farm_frames(self):
        harvest = screen(("農田", 280, 128), ("收成", 1130, 590))
        growing = screen(("農田", 280, 128), ("作物生長中", 780, 330))
        self.run_frames("黃金迷境大飯店", [harvest, harvest, growing, growing, harvest, harvest])
        self.assertEqual(self.actions(), ["收成", "收成"])

    def test_farm_one_or_unknown_frame_cannot_rearm_harvest(self):
        harvest = screen(("農田", 280, 128), ("收成", 1130, 590))
        growing = screen(("農田", 280, 128), ("作物生長中", 780, 330))
        for sequence in ([growing], [screen(), screen()]):
            with self.subTest(sequence=sequence):
                self.body.tap.reset_mock()
                self.run_frames("黃金迷境大飯店", [harvest, harvest, *sequence, harvest, harvest])
                self.assertEqual(self.actions(), ["收成"])

    def test_league_ocr_jitter_does_not_repeat_the_same_round_action(self):
        a = screen(("第1場", 280, 128), ("抽選對手", 1130, 590), ("活動說明", 300, 48))
        b = screen(("第一場", 280, 128), ("抽選對手", 1130, 590), ("活動說眀", 300, 48))
        self.run_frames("磐岩鎮超級聯賽", [a, a, b, b])
        self.assertEqual(self.actions(), ["抽選對手"])

    def test_league_rearms_only_for_two_matching_frames_of_a_new_round(self):
        first = screen(("第1場", 280, 128), ("抽選對手", 1130, 590))
        second = screen(("第2場", 280, 128), ("下一場挑戰", 1130, 590))
        self.run_frames("磐岩鎮超級聯賽", [first, first, second, second])
        self.assertEqual(self.actions(), ["抽選對手", "下一場挑戰"])

    def test_league_cannot_move_backwards_or_skip_a_round(self):
        second = screen(("第2場", 280, 128), ("下一場挑戰", 1130, 590))
        for changed in (
            screen(("第1場", 280, 128), ("抽選對手", 1130, 590)),
            screen(("第4場", 280, 128), ("抽選對手", 1130, 590)),
        ):
            with self.subTest(round=changed.texts[0].text):
                self.body.tap.reset_mock()
                self.run_frames("磐岩鎮超級聯賽", [second, second, changed, changed])
                self.assertEqual(self.actions(), ["下一場挑戰"])

    def test_league_next_round_marker_without_action_stays_latched(self):
        rule = event_steps.turn_rule("磐岩鎮超級聯賽")
        self.play.league_sent, self.play.league_wait = 2, 4
        half = screen(("第3場", 280, 128), ("活動說明", 300, 48))
        self.assertTrue(self.play._activity_turn(half, rule))
        self.assertEqual(self.play.league_sent, 2)
        self.assertEqual(self.play.league_wait, 5)
        self.body.tap.assert_not_called()

    def test_league_unknown_or_single_round_frame_cannot_rearm(self):
        first = screen(("第1場", 280, 128), ("抽選對手", 1130, 590))
        second = screen(("第2場", 280, 128), ("下一場挑戰", 1130, 590))
        for sequence in ([second], [screen(), screen()]):
            with self.subTest(sequence=sequence):
                self.body.tap.reset_mock()
                self.run_frames("磐岩鎮超級聯賽", [first, first, *sequence, first, first])
                self.assertEqual(self.actions(), ["抽選對手"])

    def test_league_unknown_wait_is_bounded_and_keeps_late_cost_blocked(self):
        first = screen(("第1場", 280, 128), ("抽選對手", 1130, 590))
        why = self.run_frames("磐岩鎮超級聯賽", [first, first] + [screen()] * 13)
        self.assertIn("看不到明確的新場次", why)
        self.assertEqual(self.actions(), ["抽選對手"])

        self.body.tap.reset_mock()
        late = screen(("第1場", 280, 128), ("抽選對手", 1130, 590),
                      ("確認", 780, 520), ("消耗入場券", 650, 430))
        with self.assertRaises(PlayerDecision):
            self.run_frames("磐岩鎮超級聯賽", [first, first, late])
        self.assertEqual(self.actions(), ["抽選對手"])

    def test_league_stale_result_in_loading_stays_latched(self):
        rule = event_steps.turn_rule("磐岩鎮超級聯賽")
        for attr in ("dark", "dim", "more"):
            stale = screen(("挑戰失敗", 780, 212), ("退出關卡", 968, 595))
            setattr(stale, attr, True)
            with self.subTest(attr=attr):
                self.play.league_sent, self.play.league_wait = 1, 0
                self.assertTrue(self.play._activity_turn(stale, rule))
                self.assertEqual(self.play.league_sent, 1)
                self.assertEqual(self.play.league_wait, 1)
        self.body.tap.assert_not_called()

    def test_league_result_does_not_authorize_unknown_confirmation(self):
        first = screen(("第1場", 280, 128), ("抽選對手", 1130, 590))
        for result in ("挑戰失敗", "挑戰成功"):
            modal = screen((result, 780, 212), ("退出關卡", 968, 595), ("確認", 780, 520))
            with self.subTest(result=result):
                self.body.tap.reset_mock()
                with self.assertRaises(PlayerDecision):
                    self.run_frames("磐岩鎮超級聯賽", [first, first, modal])
                self.assertEqual(self.actions(), ["抽選對手"])

    def test_league_partial_or_conflicting_result_stays_latched(self):
        rule = event_steps.turn_rule("磐岩鎮超級聯賽")
        for result in (
            screen(("挑戰失敗", 780, 212)),
            screen(("挑戰失敗", 780, 212), ("退出關卡", 968, 110)),
            screen(("挑戰失敗", 780, 212), ("挑戰成功", 790, 300),
                   ("退出關卡", 968, 595)),
            screen(("挑戰失敗", 780, 212), ("點擊空白處關閉", 780, 662),
                   ("退出關卡", 968, 595)),
        ):
            with self.subTest(texts=[t.text for t in result.texts]):
                self.play.league_sent, self.play.league_wait = 1, 0
                self.assertTrue(self.play._activity_turn(result, rule))
                self.assertEqual(self.play.league_sent, 1)
                self.assertEqual(self.play.league_wait, 1)
        self.body.tap.assert_not_called()

    def test_league_clear_result_still_leaves_through_existing_flow(self):
        first = screen(("第1場", 280, 128), ("抽選對手", 1130, 590))
        for result in ("挑戰失敗", "挑戰成功"):
            with self.subTest(result=result):
                self.body.tap.reset_mock()
                clear = screen((result, 780, 212), ("退出關卡", 968, 595))
                self.run_frames("磐岩鎮超級聯賽", [first, first, clear])
                self.assertEqual(self.actions(), ["抽選對手", "退出關卡"])

    def test_final_ocr_jitter_does_not_repeat_entry(self):
        a = screen(("預熱階段完成", 280, 128), ("進入決賽", 1130, 590),
                   ("活動說明", 300, 48))
        b = screen(("預熱階段完成", 280, 128), ("進入決賽", 1130, 590),
                   ("活動說眀", 300, 48))
        self.run_frames("星際和平盛典：成名之路", [a, a, b, b])
        self.assertEqual(self.actions(), ["進入決賽"])

    def test_final_unknown_transition_is_bounded_without_generic_taps(self):
        final = screen(("預熱階段完成", 280, 128), ("進入決賽", 1130, 590))
        why = self.run_frames("星際和平盛典：成名之路", [final, final] + [screen()] * 13)
        self.assertIn("尚未確認進入決賽", why)
        self.assertEqual(self.actions(), ["進入決賽"])

        self.body.tap.reset_mock()
        late = screen(("預熱階段完成", 280, 128), ("進入決賽", 1130, 590),
                      ("確認", 780, 520), ("消耗入場券", 650, 430))
        with self.assertRaises(PlayerDecision):
            self.run_frames("星際和平盛典：成名之路", [final, final, late])
        self.assertEqual(self.actions(), ["進入決賽"])

    def test_final_entry_rearms_only_after_explicit_loss(self):
        final = screen(("預熱階段完成", 280, 128), ("進入決賽", 1130, 590))
        lost = screen(("挑戰失敗", 780, 212), ("退出關卡", 968, 595))
        self.run_frames("星際和平盛典：成名之路",
                        [final, final, lost, final, final])
        self.assertEqual(self.actions(), ["進入決賽", "退出關卡", "進入決賽"])

    def test_final_stale_loss_in_loading_cannot_rearm_entry(self):
        final = screen(("預熱階段完成", 280, 128), ("進入決賽", 1130, 590))
        for attr in ("dark", "dim", "more"):
            stale = screen(("挑戰失敗", 780, 212), ("退出關卡", 968, 595))
            setattr(stale, attr, True)
            with self.subTest(attr=attr):
                self.body.tap.reset_mock()
                self.run_frames("星際和平盛典：成名之路", [final, final, stale, final, final])
                self.assertEqual(self.actions(), ["進入決賽"])

    def test_final_loss_text_does_not_authorize_unknown_confirmation(self):
        final = screen(("預熱階段完成", 280, 128), ("進入決賽", 1130, 590))
        modal = screen(("挑戰失敗", 780, 212), ("確認", 780, 520))
        with self.assertRaises(PlayerDecision):
            self.run_frames("星際和平盛典：成名之路", [final, final, modal])
        self.assertEqual(self.actions(), ["進入決賽"])

    def test_final_partial_or_conflicting_loss_cannot_rearm_entry(self):
        final = screen(("預熱階段完成", 280, 128), ("進入決賽", 1130, 590))
        for lost in (
            screen(("挑戰失敗", 780, 212)),
            screen(("挑戰失敗", 780, 212), ("退出關卡", 968, 110)),
            screen(("挑戰失敗", 780, 212), ("退出關卡", 968, 595), ("返回", 660, 595)),
            screen(("挑戰失敗", 780, 212), ("挑戰成功", 790, 300), ("退出關卡", 968, 595)),
            screen(("挑戰失敗", 780, 212), ("點擊空白處關閉", 780, 662), ("退出關卡", 968, 595)),
        ):
            with self.subTest(texts=[t.text for t in lost.texts]):
                self.body.tap.reset_mock()
                self.run_frames("星際和平盛典：成名之路", [final, final, lost, final, final])
                self.assertEqual(self.actions(), ["進入決賽"])

    def test_phase_latch_receipt_title_cannot_hide_unknown_confirmation(self):
        for title, marker, action in (
            ("磐岩鎮超級聯賽", "第1場", "抽選對手"),
            ("星際和平盛典：成名之路", "預熱階段完成", "進入決賽"),
        ):
            sent = screen((marker, 280, 128), (action, 1130, 590))
            for modal in (
                screen(("獲得物品", 780, 135), ("確認", 780, 520)),
                screen(("獲得物品", 780, 135), ("點擊空白處關閉", 780, 662),
                       ("確認", 780, 520)),
            ):
                with self.subTest(title=title, blank=len(modal.texts) > 2):
                    self.body.tap.reset_mock()
                    with self.assertRaises(PlayerDecision):
                        self.run_frames(title, [sent, sent, modal])
                    self.assertEqual(self.actions(), [action])

    def test_phase_latch_preserves_explicit_safe_receipt(self):
        for title, marker, action in (
            ("磐岩鎮超級聯賽", "第1場", "抽選對手"),
            ("星際和平盛典：成名之路", "預熱階段完成", "進入決賽"),
        ):
            with self.subTest(title=title):
                self.body.tap.reset_mock()
                sent = screen((marker, 280, 128), (action, 1130, 590))
                receipt = screen(("獲得物品", 780, 135), ("點擊空白處關閉", 780, 662))
                self.run_frames(title, [sent, sent, receipt])
                self.assertEqual(self.actions(), [action, "blank"])

    def test_season_suffix_keeps_the_event_specific_turn_guard(self):
        page = screen(("我方回合", 345, 120), ("擲骰", 1110, 575))
        self.run_frames("擲骰吧！戰力黨！·新賽季", [page] * 10)
        self.assertEqual(self.actions(), ["擲骰"])

    def test_regional_alias_with_season_suffix_keeps_the_turn_guard(self):
        page = screen(("我方回合", 345, 120), ("掷骰", 1110, 575))
        self.run_frames("上骰了！战力党！·新赛季", [page] * 10)
        self.assertEqual(self.actions(), ["掷骰"])

    def test_phase_guard_cannot_be_bypassed_by_generic_start_or_scene(self):
        for hint in ("預熱階段中", "消耗10點心", "對手回合"):
            with self.subTest(hint=hint):
                self.body.tap.reset_mock()
                v = screen((hint, 370, 140), ("進入決賽", 1030, 511))
                v.close = (1444, 42)
                self.run_frames("星際和平盛典：成名之路", [v] * 4)
                self.body.tap.assert_not_called()

    def test_turn_and_reward_on_one_page_claims_first(self):
        v = screen(("我方回合", 350, 120), ("擲骰", 1120, 570), ("領取", 1070, 320))
        v.close = (1440, 46)
        self.run_frames("擲骰吧！戰力黨！", [v])
        self.assertEqual(self.actions(), ["領取"])

    def test_list_icon_false_positive_does_not_block_exact_turn_action(self):
        page = screen(("我方回合", 345, 120), ("擲骰", 1110, 575), ("獎勵預覽", 960, 388))
        page.close = (1440, 46)
        page.options = [(page.texts[-1], "go")]
        self.run_frames("擲骰吧！戰力黨！", [page, page])
        self.assertEqual(self.actions(), ["擲骰"])

    def test_real_option_without_close_still_blocks_exact_turn_action(self):
        page = screen(("我方回合", 345, 120), ("擲骰", 1110, 575), ("投入材料", 960, 388))
        page.options = [(page.texts[-1], "talk")]
        self.run_frames("擲骰吧！戰力黨！", [page, page])
        self.body.tap.assert_not_called()

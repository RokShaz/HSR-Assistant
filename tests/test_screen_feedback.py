"""用合成畫面和模擬時間檢查手機的持續回看，不需要真機或網路。"""
import unittest
from unittest.mock import Mock, patch

import numpy as np

from test_video_recovery import Session, screen
from bot import clock
from bot.body import Body, Stop, Stuck
from bot.layout import Touch
from bot.ocr import Text
from bot.run import Run


class Feedback(unittest.TestCase):
    def setUp(self):
        self.now, self.said, self.requests = 100., [], []
        self.enterContext(patch.object(clock, "now", lambda: self.now))
        self.enterContext(patch.object(clock, "wait", self.wait))
        self.hands = Mock(kind="phone", layout=Touch(1280), sticking=False)
        self.hands.person.return_value = None
        self.run = Run(say=self.said.append, on_wait=self.requests.append)
        self.body = Body(self.hands, None, self.run)
        self.old = np.full((720, 1280, 3), 70, np.uint8)
        self.old[:120] = 200
        self.new = self.old.copy()
        self.new[330:390, 580:700] = 230    # 只換掉按鈕，整體改變小於百分之一
        self.hands.grab.return_value = self.old, None
        self.body.look()

    def wait(self, seconds):
        self.now += seconds
        if self.now > 240:
            self.fail("超過等待上限")

    def twice(self):
        self.body.tap((640, 360))
        self.body.look()
        self.body.tap((644, 362))

    def dead(self):
        """第一輪連按兩次沒反應，交回原流程之後又連按兩次。"""
        self.twice()
        self.body.look()
        self.twice()

    def test_first_tap_rereads_after_small_delay(self):
        self.body.tap(Text("開始挑戰", 600, 335, 680, 385))
        self.hands.grab.side_effect = [(self.old, None), (self.new, None)]
        self.assertIs(self.body.look().image, self.new)
        self.hands.tap.assert_called_once()
        self.assertFalse(self.requests)

    def test_reading_by_position_is_not_slowed_down(self):
        """讀角色是點一下、馬上讀上一張。每一下都多等一張圖的話，讀完全部角色會慢四分之一。"""
        before = self.hands.grab.call_count
        for x in (200, 400, 600, 800, 1000):
            self.body.tap((x, 100))
            self.body.look()
        self.assertEqual(self.hands.grab.call_count - before, 5)
        self.hands.release.assert_not_called()

    def test_tapping_the_chosen_portrait_again_is_not_a_dead_button(self):
        """「黑塔」和「大黑塔」認成同一個人時，讀角色會把選著的頭像再點幾次，畫面本來就不會變。不能當成按鈕壞了，把整次讀角色停掉。"""
        before, began = self.hands.grab.call_count, self.now
        for _ in range(6):
            self.body.tap((124, 595), expect=False)
            self.body.look(.35)
        self.assertEqual(self.hands.tap.call_count, 6)
        self.assertEqual(self.hands.grab.call_count - before, 6)
        self.assertLess(self.now - began, 3)
        self.assertFalse(self.requests)
        self.hands.release.assert_not_called()

    def test_delayed_transition_ignores_flicker_and_rechecks_button(self):
        self.twice()
        flash = np.zeros_like(self.old)
        self.hands.grab.side_effect = [(i, None) for i in
                                       (self.old, flash, self.new, self.old, self.new, self.new)]
        self.assertIs(self.body.look().image, self.new)
        self.assertEqual(self.hands.tap.call_count, 2)
        self.hands.release.assert_called_once()
        self.assertFalse(self.requests)
        self.assertTrue(any("重新判斷" in s for s in self.said))
        self.assertLess(self.now, 106)

    def test_first_time_goes_back_to_the_caller(self):
        """原流程多半自己會換別的按鈕或跳過。第一次只多等 5 秒，不問玩家，也不停掉工作。"""
        self.twice()
        before = self.now
        self.assertIs(self.body.look().image.base if self.body.view.image.base is not None else self.body.view.image, self.old)
        self.assertFalse(self.requests)
        self.assertLess(self.now - before, 8)

    def test_nobody_there_only_gives_up_this_item(self):
        """沒有人在旁邊：等兩分鐘，這一項做不下去；之後別的按鈕再壞，就不再每次等兩分鐘。"""
        self.dead()
        with self.assertRaises(Stuck):
            self.body.look()
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(self.hands.tap.call_count, 4)
        self.now = began = 100.
        self.body.look()
        for _ in range(2):
            for _ in range(2):
                self.body.tap((900, 600))
                try:
                    self.body.look()
                except Stuck:
                    break
        self.assertEqual(len(self.requests), 2)
        self.assertLess(self.now - began, 20)

    def test_same_button_on_a_different_page_starts_over(self):
        self.twice()
        self.body.look()
        self.old[200:600] = 120
        self.body.look()
        self.twice()
        self.body.look()
        self.assertFalse(self.requests)

    def test_moving_overlay_and_small_animation_do_not_release_hold(self):
        self.dead()
        flicker = self.old.copy()
        flicker[30:60, 245:275] = 0
        def grab():
            x = 100 if self.hands.grab.call_count % 2 else 750
            return flicker, (x, 530, x+490, 710)
        self.hands.grab.side_effect = grab
        with self.assertRaises(Stuck):
            self.body.look()
        self.assertEqual(self.hands.tap.call_count, 4)
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(self.requests[-1], "")
        self.assertLess(self.now, 239)

    def test_manual_move_rechecks_after_overlay_closes(self):
        self.dead()
        final = self.new.copy()
        final[60:165] = 160
        def grab():
            if self.run.waiting:
                return self.new, None
            return (final if self.requests else self.old), None
        self.hands.grab.side_effect = grab
        self.assertIs(self.body.look().image, final)
        self.assertEqual(self.body.pauses, 1)
        self.assertEqual(self.requests[-1], "")
        self.assertEqual(self.hands.tap.call_count, 4)
        self.assertLess(self.now, 125)

    def test_early_continue_is_not_another_tap(self):
        self.dead()
        def answer(text):
            self.run.resume = bool(text)
        self.run.on_wait = answer
        with self.assertRaises(Stuck):
            self.body.look()
        self.assertEqual(self.hands.tap.call_count, 4)
        self.assertLess(self.now, 120)

    def test_can_stop_during_recovery(self):
        self.twice()
        self.run.stopped = lambda: self.now > 102
        with self.assertRaises(Stop):
            self.body.look()
        self.assertFalse(self.requests)
        self.assertEqual(self.hands.tap.call_count, 2)

    def test_different_buttons_or_dialogue_do_not_trigger_hold(self):
        for key in ((640, 350), (900, 550), "advance", "advance", "auto", "auto"):
            self.body.tap(key)
            self.body.look()
        self.hands.release.assert_not_called()
        self.assertEqual(self.hands.tap.call_count, 6)

    def test_same_spot_different_labels_and_tutorial_pages(self):
        for word in ("開始挑戰", "開始戰鬥"):
            self.body.tap(Text(word, 600, 335, 680, 385))
            self.body.look()
        for n in range(4):
            self.body.view.texts = [Text(f"第{n+1}頁", 740, 500, 820, 530)]
            self.body.tap("page_next")
            self.body.look()
        self.hands.release.assert_not_called()

    def test_count_increases_away_from_button(self):
        self.twice()
        self.body.view.texts = [Text("挑戰次數 5", 900, 530, 1020, 560)]
        self.body.reader = Mock()
        self.body.reader.read.return_value = [Text("挑战次数 6", 900, 530, 1020, 560)]
        self.body.look()
        self.hands.release.assert_not_called()

    def test_timer_does_not_count_as_a_wave_change(self):
        self.twice()
        self.body.view.texts = [Text("倒數 5", 900, 530, 1020, 560)]
        self.body.reader = Mock()
        self.body.reader.read.return_value = [Text("倒數 4", 900, 530, 1020, 560)]
        self.run.stopped = lambda: self.now > 102
        with self.assertRaises(Stop):
            self.body.look()
        self.hands.release.assert_called_once()

    def test_separate_attempts_after_long_wait_are_not_double_taps(self):
        for _ in range(3):
            self.body.tap((640, 360))
            self.body.look()
            self.wait(12)
        self.hands.release.assert_not_called()

    def test_real_progress_between_taps_clears_history(self):
        for _ in range(2):
            self.hands.grab.return_value = self.old, None
            self.body.look()
            self.body.tap((640, 360))
            self.body.look()
            self.hands.grab.return_value = self.new, None
            self.body.look()
        self.hands.release.assert_not_called()

    def test_desktop_keeps_its_original_capture_rate(self):
        self.hands.kind = "desk"
        self.twice()
        self.body.look()
        self.assertEqual(self.hands.grab.call_count, 3)
        self.hands.release.assert_not_called()


class Unreadable(Session):
    def setUp(self):
        super().setUp()
        self.body.hands.kind = "phone"
        self.play.tried, self.play.pokes = {}, {}
        self.play.same, self.play.sign, self.play.limited = 0, "", False
        self.play._poke = Mock()
        self.page = screen(("常時傳略", 175, 26), ("未知活動", 250, 48))
        self.page.close = (1450, 36)

    def test_heading_is_not_a_tab(self):
        self.play._clear = Mock(side_effect=[self.page, Stop()])
        self.body.back = Mock()
        with self.assertRaises(Stop):
            self.play.reach()
        self.body.tap.assert_not_called()
        self.body.back.assert_called_once_with(self.page)

    def test_real_tab_still_opens(self):
        tab = screen(("常時傳略", 175, 26), ("常時傳略", 174, 209))
        self.play._clear = Mock(side_effect=[tab, Stop()])
        with self.assertRaises(Stop):
            self.play.reach()
        self.body.tap.assert_called_once_with(tab.texts[1])

    def test_unknown_game_waits_without_guessing(self):
        self.body.look.return_value = self.page
        self.body.run.ask.side_effect = Stop()
        with self.assertRaises(Stop):
            self.play._page(self.page, "未知活動")
        self.assertEqual(self.body.look.call_count, 3)
        self.play._poke.assert_not_called()
        self.body.tap.assert_not_called()

    def test_animated_unknown_page_still_asks_then_resumes_on_a_stable_change(self):
        flashes = [screen(("未知活動", 250, 48)) for _ in range(2)]
        flashes[0].image[:] = 70
        flashes[1].image[:] = 180
        self.body.look.side_effect = [flashes[0]] * 3 + flashes + [flashes[1]] * 2
        self.body.run.resume = False
        def help_player(note, done, minutes):
            self.assertEqual(minutes, 2)
            self.assertFalse(done())    # 兩張都不同，背景仍在動
            self.assertTrue(done())     # 連續兩張已經換到新畫面
        self.body.run.ask.side_effect = help_player
        for _ in range(4):
            self.play._page(self.page, "未知活動")
        self.body.run.ask.assert_called_once()
        self.play._poke.assert_not_called()
        self.body.tap.assert_not_called()

    def handover(self, press, frames):
        """用真正的 Run.ask 和模擬時間。press(第幾個提示) 回傳玩家要不要按「繼續」。回傳出現過的提示。"""
        now, prompts = [100.], []

        def on_wait(text):
            if text:
                prompts.append(text)
                run.resume = press(len(prompts))
        run = Run(say=lambda text: None, on_wait=on_wait)
        self.body.run = self.play.run = run
        self.body.look.side_effect, self.body.look.return_value = None, frames
        from bot.body import Screen
        with patch("bot.clock.now", lambda: now[0]), patch("bot.clock.wait", lambda t: now.__setitem__(0, now[0] + t)):
            self.play._ask_player("未知活動", Screen(self.page))
        return prompts

    def test_pressing_continue_really_hands_over(self):

        prompts = self.handover(lambda n: True, self.page)
        self.assertEqual(len(prompts), 2)
        self.assertIn("換你玩", prompts[1])

    def test_screen_changing_by_itself_is_not_a_handover(self):
        changed = screen(("開始挑戰", 1210, 620))
        changed.image[:] = 180
        self.assertEqual(len(self.handover(lambda n: False, changed)), 1)

    def test_late_label_returns_to_outer_classifier(self):
        ready = screen(("開始挑戰", 1210, 620))
        self.body.look.side_effect = [self.page, ready]
        self.play._page(self.page, "未知活動")
        self.play._poke.assert_not_called()
        self.body.run.ask.assert_not_called()
        self.body.tap.assert_not_called()
        self.play._page(ready, "未知活動")
        self.body.tap.assert_called_once_with(ready.texts[0])

    def test_empty_lineup_is_corrected_before_start(self):
        for marker in ("尚未選擇角色", "尚未选择角色"):
            empty = screen((marker, 800, 302), ("快速編隊", 1120, 657), ("開始戰鬥", 1361, 657))
            self.play._page(empty, "編隊")
        ready = screen(("角色甲 角色乙", 800, 302), ("快速編隊", 1120, 657), ("開始戰鬥", 1361, 657))
        self.play._page(ready, "編隊")
        self.assertEqual(self.actions(), ["快速編隊", "快速編隊", "開始戰鬥"])

    def test_empty_team_without_lineup_never_starts(self):
        empty = screen(("尚未選擇角色", 800, 302), ("開始戰鬥", 1361, 657))
        self.body.look.return_value = empty
        self.body.run.ask.side_effect = Stop()
        with self.assertRaises(Stop):
            self.play._page(empty, "編隊")
        self.body.tap.assert_not_called()

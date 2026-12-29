"""貨幣戰爭的主角選擇與補位。只用合成畫面，手勢全由替身記錄。"""
from types import SimpleNamespace
from unittest.mock import Mock, patch

from test_video_recovery import Session, lineup, screen
from bot.archive import Card
from bot.body import PlayerDecision, Stop, Stuck
from bot.deployment import Deployment, leave
from bot import words as W
from bot.layout import Desk
from bot.ocr import Text
from bot.run import Run


def hero():
    return screen(("返回備戰介面", 1373, 38), ("選擇一個角色獲得主角光環", 780, 55),
                  ("適配角色", 330, 458), ("重置", 370, 554), ("重置", 1277, 556),
                  ("尚未選擇主角角色和光環", 773, 608), ("確認", 780, 658))


def armory(title="簡易武裝箱", prompt="請選擇1個"):

    return screen(("備戰階段", 410, 38), ("後台區域", 780, 385),
                  (title, 780, 34), (prompt, 780, 66),
                  ("生命之花", 465, 260), ("查看詳情", 465, 330),
                  ("幸運星", 675, 260), ("查看詳情", 675, 330),
                  ("光能電池", 885, 260), ("查看詳情", 885, 330),
                  ("乙太鐵頭", 1095, 260), ("查看詳情", 1095, 330))


def door():
    """按左上角的門會問的：左邊直接結束，右邊存著進度。"""
    return screen(("是否中斷挑戰並保存當前進度？", 780, 280), ("放棄並結算", 600, 495), ("暫時離開", 955, 495))


def world():
    v = screen()
    v.map = object()
    return v


class Handoff(Session):
    def setUp(self):
        super().setUp()
        self.respond.event = True
        self.play._page = Mock()
        self.play.agent.turn = Mock()

    def loop(self, *frames):
        self.body.look.side_effect = [*frames, Stop()]
        with self.assertRaises(Stop):
            self.play._loop("貨幣戰爭", "", lambda: True, None, 2)
        self.play._page.assert_not_called()
        self.play.agent.turn.assert_not_called()
        self.body.hands.release.assert_called_once()
        self.assertFalse(self.respond.event)

    def test_choice_precedes_tutorial_and_confirmation(self):
        for lesson in (True, False):
            v = hero()
            v.lesson = lesson
            self.assertEqual(self.respond.step(v), "deployment")
        self.body.tap.assert_not_called()

    def test_split_heading_or_missing_heading(self):
        for v in (screen(("选择一个", 660, 55), ("角色获得主角光环", 810, 55), ("确认", 780, 658)),
                  screen(("返回备战界面", 1370, 37), ("适配角色", 1220, 458), ("确认", 780, 658)),
                  screen(("尚未選擇角色作為主角", 772, 608), ("確認", 780, 658))):
            self.assertEqual(self.respond.step(v), "deployment")
        self.body.tap.assert_not_called()

    def test_recorded_free_armory_reward_is_taken_without_ai(self):
        """局內免費獎勵不是永久自選，也不花代幣；選第一張就能繼續下一輪。"""
        now = self.timed()
        view = armory()
        self.assertEqual(self.respond.step(view), "deployment")
        self.body.tap.assert_not_called()       # Responder 只分流，由 Deployment 核對後操作
        deploy = Deployment(self.body)
        deploy.step(view)
        deploy.step(view)                       # 動畫尚未收起，不可連點
        self.assertEqual(self.actions(), [(465, view.h * .28)])
        self.assertLess(now[0], 102)
        deploy.step(lineup("5/5"))
        self.assertEqual(self.actions(), [(465, view.h * .28), "出戰"])

    def test_armory_ignores_detail_outside_center_panel(self):
        view = armory()
        view.texts += screen(("查看詳情", 112, 330), ("查看詳情", 416, 455)).texts
        Deployment(self.body).step(view)
        self.assertEqual(self.actions(), [(465, view.h * .28)])

    def test_shop_or_paid_armory_is_not_auto_selected(self):

        for view in (armory("購買武裝箱"), armory(prompt="消耗10代幣，請選擇1個")):
            Deployment(self.body).step(view)
        self.body.tap.assert_not_called()

    def test_other_page_and_desktop_keep_notice(self):
        notice = screen(("主角光環效果介紹", 235, 328), ("確認", 780, 468))
        desktop = hero()
        desktop.layout = Desk()
        self.assertEqual(self.respond.step(notice), "confirm")
        self.assertEqual(self.respond.step(desktop), "confirm")
        self.assertEqual(self.actions(), ["確認", "確認"])

    def test_outside_event_never_confirms_on_the_way_home(self):
        self.respond.event = False
        with self.assertRaisesRegex(Stuck, "主角"):
            self.respond.step(hero())
        self.body.tap.assert_not_called()

    def test_wait_through_animation_then_check_fresh_board_before_start(self):
        def wait(message, done, minutes):
            self.assertIn("光環", message)
            self.assertEqual(minutes, 2)
            for frame in (hero(), screen(), lineup("5/5", "選擇主角"), lineup("2/5"), lineup("15/5")):
                with patch.object(self.body, "look", return_value=frame):
                    self.assertFalse(done())
            with patch.object(self.body, "look", return_value=lineup("5/5")):
                self.assertTrue(done())

        self.body.run.ask.side_effect = wait
        self.loop(lineup("5/5", "選擇主角"), screen(("確認", 780, 658)), hero(),
                  lineup("5/5"), lineup("2/5"), lineup("5/5"))
        self.assertEqual(self.actions(), ["選擇主角", "出戰"])
        self.body.run.ask.assert_called_once()
        self.body.drag.assert_called_once()

    def test_no_touch_if_stopped_inside_player_prompt(self):
        self.body.run.ask.side_effect = Stop()
        self.loop(hero())
        self.body.run.ask.assert_called_once()
        self.body.tap.assert_not_called()
        self.body.drag.assert_not_called()

    def test_early_continue_does_not_select_a_card(self):
        self.body.until = Mock(return_value=None)
        self.body.look.return_value = hero()
        with self.assertRaisesRegex(Stuck, "備戰"):
            Deployment(self.body).step(hero())
        self.body.run.ask.assert_called_once()
        self.body.tap.assert_not_called()
        self.body.drag.assert_not_called()

    def test_early_continue_during_fill_does_not_confirm_a_transition(self):
        """玩家補位按繼續後，換頁只剩「確認」時，等讀到滿員棋盤才能接回操作。"""
        self.timed()
        self.body.run.ask.return_value = True
        self.loop(lineup("2/5", bench=()), screen(("確認", 780, 658)),
                  lineup("2/5", bench=()), lineup("5/5"), lineup("5/5"))
        self.assertEqual(self.actions(), ["出戰"])
        self.body.drag.assert_not_called()

    def test_early_continue_during_fill_without_ready_board_is_bounded(self):
        now = self.timed()
        self.body.run.ask.return_value = True
        self.body.look.return_value = lineup("2/5")
        with self.assertRaisesRegex(PlayerDecision, "滿員"):
            Deployment(self.body).step(lineup("2/5", bench=()))
        self.assertLess(now[0], 112)
        self.body.tap.assert_not_called()
        self.body.drag.assert_not_called()

    def test_nobody_there_leaves_and_keeps_the_progress(self):
        """沒有人在旁邊：等完兩分鐘就「暫時離開」，不選、不確認、不放棄，後面的活動照樣玩。"""
        card = Card("貨幣戰爭", left=100, x=900, y=470)
        self.play.find = Mock(return_value=card)
        self.play._escape = Mock()
        self.body.look.side_effect = [hero(), hero(), hero(), lineup("5/5", "選擇主角"), door(), world()]
        self.body.run.ask.side_effect = Stuck("等了 2 分鐘")
        got, left, why = self.play.event(card)
        self.assertEqual((got, left), (0, 100))
        self.assertIn("主角和光環要你選", why)
        self.play._escape.assert_not_called()
        self.assertEqual(self.actions(), [(900, 470), "返回備戰介面", (46.0, 37.0), "暫時離開"])

    def test_does_not_ask_twice_when_nobody_answered(self):
        self.play.alone = True
        self.body.look.side_effect = [hero(), hero(), hero(), lineup("5/5", "選擇主角"), door(), world()]
        self.assertIn("主角和光環要你選", self.play.page("貨幣戰爭", "", lambda: True))
        self.body.run.ask.assert_not_called()

    def test_stays_put_when_the_way_out_is_not_found(self):
        """找不到「暫時離開」就停下來，不試別的按鈕，也不當成領到了。"""
        card = Card("貨幣戰爭", left=100, x=900, y=470)
        self.play.find = Mock(return_value=card)
        self.play._escape = Mock()
        self.body.look.side_effect, self.body.look.return_value = None, hero()
        self.body.run.ask.side_effect = Stuck("等了 2 分鐘")
        with self.assertRaisesRegex(Stuck, "等了 2 分鐘"):
            self.play.event(card)
        self.play.find.assert_called_once()
        self.play._escape.assert_not_called()
        self.assertEqual(card.left, 100)
        self.assertEqual(set(self.actions()), {(900, 470), "返回備戰介面"})
        self.assertLess(len(self.actions()), 12)

    def test_give_up_is_never_pressed(self):
        only = screen(("是否中斷挑戰並保存當前進度？", 780, 280), ("放棄並結算", 600, 495))
        self.body.look.side_effect, self.body.look.return_value = None, only
        self.respond.home(1)
        self.assertNotIn("放棄並結算", self.actions())

    def timed(self):
        now = [100.]
        self.body.sleep.side_effect = lambda seconds: now.__setitem__(0, now[0] + seconds)
        self.enterContext(patch("bot.clock.now", lambda: now[0]))
        return now

    def test_loading_screen_is_not_proof_of_leaving(self):

        loading, strange, black = screen(), screen(("載入中", 780, 360)), screen()
        loading.dim, black.dark = True, True
        for stuck in (loading, strange, black):
            self.body.tap.reset_mock()
            self.body.run.say.reset_mock()
            now = self.timed()
            self.body.look.side_effect, self.body.look.return_value = [door()], stuck
            frames = iter([door()])
            self.body.look.side_effect = lambda *a: next(frames, stuck)
            self.assertFalse(leave(self.body))
            self.assertEqual(self.actions(), ["暫時離開"])           # 看不出在哪一頁的時候一下都不按
            self.body.run.say.assert_not_called()
            self.assertGreater(now[0], 119)                         # 讀取可能比較久，等過才放棄

    def test_slow_loading_then_out(self):
        loading, page = screen(), screen(("貨幣戰爭", 180, 26))
        loading.dim, page.close = True, (1448, 38)
        for out in (world(), page):
            self.timed()
            frames = iter([door()] + [loading] * 12)
            self.body.look.side_effect = lambda *a: next(frames, out)
            self.assertTrue(leave(self.body))

    def test_leave_waits_for_the_exact_save_button_on_the_right(self):
        self.timed()
        for label, x in (("不暫時離開", 955), ("暫時離開嗎", 955), ("暫時離開", 600)):
            with self.subTest(label=label, x=x):
                self.body.tap.reset_mock()
                unclear = screen(("是否中斷挑戰並保存當前進度？", 780, 280), (label, x, 495))
                clear = screen(("放弃并结算", 600, 495), ("暂时离开", 955, 495))
                self.body.look.side_effect = [unclear, clear, world()]
                self.assertTrue(leave(self.body))
                self.assertEqual(self.actions(), ["暂时离开"])

    def test_one_misread_word_does_not_trap_us_in_the_match(self):
        """同一張畫面每次都會認錯同一個字。只能一字不差的話，就永遠離不開、後面的工作全部停掉。"""
        self.timed()
        for label in ("暫时離井", "暂時离开", "智時離開"):
            with self.subTest(label=label):
                self.body.tap.reset_mock()
                asking = screen(("是否中斷挑戰並保存當前進度？", 780, 280), ("放棄並結算", 600, 495), (label, 955, 495))
                self.body.look.side_effect = lambda *a: world() if self.body.tap.called else asking
                self.assertTrue(leave(self.body))
                self.assertEqual(self.actions(), [label])

    def test_leave_waits_for_hero_return_without_using_the_board_door(self):
        self.timed()
        missing = hero()
        missing.texts.pop(0)
        caption = hero()
        caption.texts[0] = Text("返回備戰介面", 590, 345, 810, 375)
        self.body.look.side_effect = [missing, caption, hero(), lineup("5/5"), door(), world()]
        self.assertTrue(leave(self.body))
        self.assertEqual(self.actions(), ["返回備戰介面", (46.0, 37.0), "暫時離開"])

    def test_leave_does_not_use_the_board_door_behind_an_overlay(self):
        self.timed()
        frames = []
        for label in ("收起", "出售", "確認"):
            view = lineup("5/5")
            view.texts.append(Text(label, 1290, 540, 1350, 565))
            frames.append(view)
        self.body.look.side_effect = [*frames, lineup("5/5"), door(), world()]
        self.assertTrue(leave(self.body))
        self.assertEqual(self.actions(), [(46.0, 37.0), "暫時離開"])

    def test_home_stops_when_the_match_cannot_be_left(self):
        """出不去就停下來講清楚，不能接著在那一頁試返回、空白處這些一般的按鈕。"""
        self.respond.event = False
        self.timed()
        self.body.look.side_effect, self.body.look.return_value = None, lineup("3/5")
        with self.assertRaisesRegex(Stuck, "貨幣戰爭"):
            self.respond.home(40)
        self.assertEqual({a[1] for a in self.actions()}, {37.0})
        self.body.hands.back.assert_not_called()

    def test_going_home_leaves_the_match_first(self):
        """時間到了或玩家自己停在備戰：下一項工作要回得了大世界，不能整排都失敗。"""
        for start in (lineup("3/5"), lineup("5/5", "選擇主角"), hero()):
            self.body.tap.reset_mock()
            self.respond.event = False
            middle = [lineup("5/5")] if start.has(W.Words("返回備戰介面")) else []
            self.body.look.side_effect = [start, start, *middle, door(), world(), world()]
            self.assertIsNotNone(self.respond.home(20))
            self.assertEqual(self.actions()[-2:], [(46.0, 37.0), "暫時離開"])

    def test_leave_never_taps_behind_payment_or_terms(self):
        self.timed()
        for label in ("NT$330", "使用者協議", "確認消耗10代幣"):
            for page in (door(), screen(("備戰階段", 431, 21), ("後台區域", 780, 385), ("收起", 1332, 656))):
                with self.subTest(label=label, inside=page.has(W.Words("收起"))):
                    self.body.tap.reset_mock()
                    page.texts += screen((label, 780, 340)).texts
                    self.body.look.side_effect = [page, world()]
                    with self.assertRaises(PlayerDecision):
                        leave(self.body)
                    self.body.tap.assert_not_called()

    def test_leave_can_close_shop_with_normal_in_round_cost_labels(self):
        self.timed()
        shop = screen(("備戰階段", 431, 21), ("後台區域", 780, 385), ("收起", 1332, 656),
                      ("重擲", 1200, 460), ("消耗金幣", 1080, 240))
        self.body.look.side_effect = [shop, lineup("3/5"), door(), world()]
        self.assertTrue(leave(self.body))
        self.assertEqual(self.actions(), ["收起", (46.0, 37.0), "暫時離開"])

    def test_leave_waits_for_unknown_shop_overlay(self):
        self.timed()
        clean = screen(("備戰階段", 431, 21), ("後台區域", 780, 385), ("收起", 1332, 656))
        covered = screen(("備戰階段", 431, 21), ("後台區域", 780, 385), ("收起", 1332, 656), ("確認", 780, 500))
        self.body.look.side_effect = [covered, clean, lineup("3/5"), door(), world()]
        self.assertTrue(leave(self.body))
        self.assertEqual(self.actions(), ["收起", (46.0, 37.0), "暫時離開"])

    def test_leave_waits_for_bright_save_dialog(self):
        self.timed()
        for flag in ("dim", "dark"):
            with self.subTest(flag=flag):
                self.body.tap.reset_mock()
                covered = door()
                setattr(covered, flag, True)
                self.body.look.side_effect = [covered, door(), world()]
                self.assertTrue(leave(self.body))
                self.assertEqual(self.actions(), ["暫時離開"])

    def test_leave_checks_for_payments_even_while_waiting(self):
        self.timed()
        loading = screen()
        loading.dim = True
        self.body.look.side_effect = [loading, screen(("NT$330", 780, 340)), world()]
        with self.assertRaises(PlayerDecision):
            leave(self.body)
        self.body.tap.assert_not_called()

    def test_leave_does_not_treat_an_unknown_dialog_as_outside(self):
        self.timed()
        page = screen(("貨幣戰爭", 180, 26), ("確認", 780, 490))
        page.close = (1448, 38)
        self.body.look.side_effect = [page, world()]
        with self.assertRaises(PlayerDecision):
            leave(self.body)
        self.body.tap.assert_not_called()

    def test_leave_stops_for_reward_receipt_or_choice_over_background(self):
        self.timed()
        for title in ("獲得物品", "請選擇獎勵"):
            for backdrop in ("board", "shop", "door", "world", "close"):
                with self.subTest(title=title, backdrop=backdrop):
                    self.body.tap.reset_mock()
                    self.body.run.say.reset_mock()
                    if backdrop == "board":
                        frame = lineup("3/5")
                    elif backdrop == "shop":
                        frame = screen(("備戰階段", 431, 21), ("後台區域", 780, 385), ("收起", 1332, 656))
                    elif backdrop == "door":
                        frame = door()
                    elif backdrop == "world":
                        frame = world()
                    else:
                        frame = screen(("貨幣戰爭", 180, 26))
                        frame.close = (1448, 38)
                    frame.texts += screen((title, 780, 90)).texts
                    self.body.look.side_effect = [frame, world()]
                    with self.assertRaises(PlayerDecision):
                        leave(self.body)
                    self.body.tap.assert_not_called()
                    self.body.run.say.assert_not_called()

    def test_leave_waiting_for_saved_progress_checks_late_receipt(self):
        self.timed()
        fading = screen()
        fading.dim = True
        receipt = world()
        receipt.texts += screen(("獲得獎勵", 780, 90)).texts
        self.body.look.side_effect = [door(), fading, receipt, world()]
        with self.assertRaises(PlayerDecision):
            leave(self.body)
        self.assertEqual(self.actions(), ["暫時離開"])
        self.body.run.say.assert_not_called()

    def test_leave_catches_reward_choice_buttons_with_obscured_title(self):
        self.timed()
        frame = world()
        frame.texts += screen(("取消", 565, 650), ("確認", 990, 650)).texts
        self.body.look.side_effect = [frame, world()]
        with self.assertRaises(PlayerDecision):
            leave(self.body)
        self.body.tap.assert_not_called()

    def test_active_match_notice_holds_partial_frames_before_generic_dispatch(self):
        notice = lineup("5/5")
        notice.texts += screen(("本局奇遇", 780, 240), ("點選空白處繼續", 780, 590)).texts
        partial = screen(("點選空白處繼續", 780, 590))
        self.timed()
        self.loop(notice, partial, screen(), notice, lineup("5/5"))
        self.assertEqual(self.actions(), ["點選空白處繼續", "點選空白處繼續", "出戰"])

    def test_a_battle_that_starts_right_after_the_notice_is_not_waited_out(self):
        """說明關掉以後人數一直沒讀到就打起來了：不能當成還在等棋盤，打到一半說「備戰畫面沒有變化」。"""
        notice = lineup("5/5")
        notice.texts += screen(("本局奇遇", 780, 240), ("點選空白處繼續", 780, 590)).texts
        result = screen(("對局結束", 780, 140), ("返回貨幣戰爭", 780, 655))
        self.timed()
        self.play.names = ["景元"]
        self.body.look.side_effect = ([notice] + [screen(("1-7 52%", 780, 20))] * 40
                                      + [result, screen(("開始貨幣戰爭", 1150, 648))])
        self.assertEqual(self.play.match("貨幣戰爭", "", 2, lambda: True), (True, ""))
        self.assertEqual(self.actions(), ["點選空白處繼續", "返回貨幣戰爭"])

    def test_the_tutorial_that_follows_the_notice_is_followed(self):
        """第一次玩：說明關掉後換成教學，黑幕蓋住人數，教學自己也寫「點選空白處繼續」。交給看教學的流程，不能等棋盤等到停掉。"""
        notice = lineup("5/5")
        notice.texts += screen(("本局奇遇", 780, 240), ("點選空白處繼續", 780, 590)).texts
        lesson = screen(("備戰階段", 431, 21), ("點選空白處繼續", 780, 198), ("商店", 1333, 655))
        lesson.coach, lesson.dim = SimpleNamespace(spot=(800, 176), box=(530, 142, 1070, 211), talk=True), True
        self.timed()
        self.respond.coach = Mock(side_effect=lambda view: bool(view.coach) and self.body.tap(view.coach.spot))
        self.loop(notice, *[lesson] * 3, lineup("5/5"))
        self.assertEqual(self.actions(), ["點選空白處繼續"] + [(800, 176)] * 3 + ["出戰"])

    def test_the_notice_itself_is_never_taken_for_a_tutorial(self):
        notice = lineup("5/5")
        notice.texts += screen(("本局奇遇", 780, 240), ("點選空白處繼續", 780, 590)).texts
        notice.coach = SimpleNamespace(spot=(800, 176), box=(530, 142, 1070, 211), talk=True)
        self.assertFalse(Deployment.past_notice(notice))

    def test_a_dark_battlefield_is_still_a_battle(self):
        """戰場很暗，但看得到暫停鈕或最上面那一條：照樣打，不算過場動畫，不會等十幾秒就放棄整場。"""
        for marks, fighting in (((("1-7 52%", 780, 20),), False), ((), True)):
            with self.subTest(fighting=fighting):
                battle = screen(*marks)
                battle.dim, battle.fighting = True, fighting
                self.assertFalse(self.play._match_transition(battle))
        dark = screen()
        dark.dim = True
        self.assertTrue(self.play._match_transition(dark))
    def test_battle_starting_right_after_notice_is_not_waited_out(self):
        self.timed()
        self.play.names = ["景元"]
        notice = lineup("5/5")
        notice.texts += screen(("本局奇遇", 780, 240), ("點選空白處繼續", 780, 590)).texts
        battle = screen(("1-7 52%", 780, 20))
        result = screen(("對局結束", 780, 140), ("返回貨幣戰爭", 780, 655))
        home = screen(("開始貨幣戰爭", 1150, 648))
        self.body.look.side_effect = [notice] + [battle] * 20 + [result, home]
        self.assertEqual(self.play.match("貨幣戰爭", "", 2, lambda: True), (True, ""))
        self.assertEqual(self.actions(), ["點選空白處繼續", "返回貨幣戰爭"])
        self.play._page.assert_not_called()

    def test_the_tutorial_that_follows_the_notice_is_followed(self):
        """第一場教學的黑幕不能被當成仍在等待奇遇結束。"""
        notice = lineup("5/5")
        notice.texts += screen(("本局奇遇", 780, 240), ("點選空白處繼續", 780, 590)).texts
        lesson = screen(("備戰階段", 431, 21), ("點選空白處繼續", 780, 198), ("商店", 1333, 655))
        lesson.coach, lesson.dim = SimpleNamespace(spot=(800, 176), box=(530, 142, 1070, 211), talk=True), True
        self.timed()
        self.respond.coach = Mock(side_effect=lambda view: bool(view.coach) and self.body.tap(view.coach.spot))
        self.loop(notice, *[lesson] * 3, lineup("5/5"))
        self.assertEqual(self.actions(), ["點選空白處繼續"] + [(800, 176)] * 3 + ["出戰"])

    def test_the_notice_itself_is_never_taken_for_a_tutorial(self):
        notice = lineup("5/5")
        notice.texts += screen(("本局奇遇", 780, 240), ("點選空白處繼續", 780, 590)).texts
        notice.coach = SimpleNamespace(spot=(800, 176), box=(530, 142, 1070, 211), talk=True)
        self.assertFalse(Deployment.past_notice(notice))

    def test_a_dark_battlefield_is_still_a_battle(self):
        for marks, fighting in (((("1-7 52%", 780, 20),), False), ((), True)):
            with self.subTest(fighting=fighting):
                battle = screen(*marks)
                battle.dim, battle.fighting = True, fighting
                self.assertFalse(self.play._match_transition(battle))
        dark = screen()
        dark.dim = True
        self.assertTrue(self.play._match_transition(dark))

    def test_pending_shop_notice_never_reaches_generic_page_or_guess(self):
        from bot.market import Market
        self.timed()
        self.play.names = ["景元"]
        market = Market(self.body, self.play.names)
        market.notice_pending = market.purchase_uncertain = True
        unknown = screen(("未知畫面", 780, 300))
        self.body.look.return_value = unknown
        with patch("bot.play.Market", return_value=market):
            ok, why = self.play.match("貨幣戰爭", "", 2, lambda: True)
        self.assertFalse(ok)
        self.assertIn("備戰畫面", why)
        self.assertLess(self.body.look.call_count, 16)
        self.body.tap.assert_not_called()
        self.play._page.assert_not_called()

    def test_pending_shop_notice_late_confirmation_stays_with_player(self):
        from bot.market import Market
        self.timed()
        self.play.names = ["景元"]
        market = Market(self.body, self.play.names)
        market.notice_pending = market.purchase_uncertain = True
        prompt = screen(("確認", 780, 500))
        self.body.look.side_effect = [screen(), prompt, Stop()]
        with patch("bot.play.Market", return_value=market):
            with self.assertRaises(PlayerDecision):
                self.play.match("貨幣戰爭", "", 2, lambda: True)
        self.body.tap.assert_not_called()
        self.play._page.assert_not_called()

    def test_match_not_entered_is_not_completed(self):
        self.assertEqual(self.play.match("貨幣戰爭", "", 2, lambda: False)[0], False)
        self.body.tap.assert_not_called()

    def test_match_waits_for_sent_return_then_confirmed_home(self):
        self.timed()
        self.play.names = ["景元"]
        result = screen(("對局結束", 780, 140), ("返回貨幣戰爭", 780, 655))
        home = screen(("開始貨幣戰爭", 1150, 648))
        self.body.look.side_effect = [result, result, home]
        self.body.tap.side_effect = [False, True]
        self.assertEqual(self.play.match("貨幣戰爭", "", 2, lambda: True), (True, ""))
        self.assertEqual(self.actions(), ["返回貨幣戰爭", "返回貨幣戰爭"])
        self.assertEqual(self.body.look.call_count, 3)

    def test_match_waits_through_eight_unreadable_battle_animation_frames(self):
        self.timed()
        self.play.names = ["景元"]
        battle = screen(("1-7 52%", 780, 20))
        unknown = screen()
        result = screen(("對局結束", 780, 140), ("返回貨幣戰爭", 780, 655))
        home = screen(("開始貨幣戰爭", 1150, 648))
        self.body.look.side_effect = [battle] + [unknown]*8 + [result, home]
        self.assertEqual(self.play.match("貨幣戰爭", "", 2, lambda: True), (True, ""))
        self.assertEqual(self.actions(), ["返回貨幣戰爭"])
        self.play._page.assert_not_called()
        self.play.agent.turn.assert_not_called()

    def test_match_unknown_animation_wait_is_bounded_without_blind_actions(self):
        self.timed()
        self.play.names = ["景元"]
        battle = screen(("1-7 52%", 780, 20))
        residual = screen(("開始挑戰", 1200, 650))
        self.body.look.side_effect = [battle] + [residual]*20
        ok, why = self.play.match("貨幣戰爭", "", 2, lambda: True)
        self.assertFalse(ok)
        self.assertIn("戰鬥", why)
        self.assertLessEqual(self.body.look.call_count, 14)
        self.body.tap.assert_not_called()
        self.play._page.assert_not_called()
        self.play.agent.turn.assert_not_called()

    def test_match_animation_new_unknown_confirmation_or_payment_stops(self):
        self.timed()
        self.play.names = ["景元"]
        for label in ("確認", "是否消耗活動幣", "儲值"):
            with self.subTest(label=label):
                self.body.tap.reset_mock()
                self.play._page.reset_mock()
                battle = screen(("1-7 52%", 780, 20))
                prompt = screen((label, 780, 500))
                self.body.look.side_effect = [battle, prompt, Stop()]
                with self.assertRaises(PlayerDecision):
                    self.play.match("貨幣戰爭", "", 2, lambda: True)
                self.body.tap.assert_not_called()
                self.play._page.assert_not_called()

    def test_match_clear_blank_acceleration_still_works_after_animation(self):
        self.timed()
        self.play.names = ["景元"]
        battle = screen(("1-7 52%", 780, 20))
        speed = screen(("點選空白加速", 780, 640))
        result = screen(("對局結束", 780, 140), ("返回貨幣戰爭", 780, 655))
        home = screen(("開始貨幣戰爭", 1150, 648))
        self.body.look.side_effect = [battle, screen(), speed, screen(), screen(), result, home]
        self.assertEqual(self.play.match("貨幣戰爭", "", 2, lambda: True), (True, ""))
        self.assertEqual(self.actions(), ["blank", "返回貨幣戰爭"])

    def test_match_animation_wait_not_enabled_without_observed_battle(self):
        self.timed()
        self.play.names = ["景元"]
        page = screen(*[(f"一般頁面文字{n}", 780, 80+n*50) for n in range(8)])
        self.body.look.side_effect = [page, Stop()]
        with self.assertRaises(Stop):
            self.play._loop("貨幣戰爭", "", lambda: True, None, 2, once=True)
        self.play._page.assert_called_once_with(page, "貨幣戰爭")

    def test_match_return_sent_but_home_not_confirmed_is_not_completed(self):
        self.timed()
        self.play.names = ["景元"]
        result = screen(("對局結束", 780, 140), ("返回貨幣戰爭", 780, 655))
        self.body.look.return_value = result
        ok, reason = self.play.match("貨幣戰爭", "", 2, lambda: True)
        self.assertFalse(ok)
        self.assertIn("首頁", reason)
        self.assertEqual(self.actions(), ["返回貨幣戰爭"])

    def test_match_late_receipt_before_home_is_not_completed(self):
        self.timed()
        self.play.names = ["景元"]
        result = screen(("對局結束", 780, 140), ("返回貨幣戰爭", 780, 655))
        receipt = screen(("開始貨幣戰爭", 1150, 648), ("獲得物品", 780, 150))
        self.body.look.side_effect = [result, receipt]
        with self.assertRaises(PlayerDecision):
            self.play.match("貨幣戰爭", "", 2, lambda: True)
        self.assertEqual(self.actions(), ["返回貨幣戰爭"])

    def test_market_partial_and_faded_choice_are_not_generic_pages(self):
        self.play.names = ["景元"]
        partial = screen(("選擇投資策略", 780, 66), ("市場活力", 409, 280))
        # 與已辨識的正式標題一致，但按鈕還未淡入。
        partial.texts[0] = Text("請選擇投資策略", 620, 54, 940, 78)
        faded = screen(("請選擇投資策略", 780, 66), ("市場活力", 409, 280), ("確認", 780, 661))
        faded.dim = True
        clear = screen(("請選擇投資策略", 780, 66), ("市場活力", 409, 280), ("確認", 780, 661))
        self.loop(partial, faded, clear, clear)
        self.assertEqual(self.actions(), [(409.0, 332), "確認"])

    def test_match_faded_round_waits_for_clear_and_continues_once(self):
        self.timed()
        faded = screen(("挑戰成功", 780, 105), ("金幣收入總覽", 480, 386), ("繼續挑戰", 780, 655))
        faded.dim = True
        clear = screen(("挑戰成功", 780, 105), ("金幣收入總覽", 480, 386), ("繼續挑戰", 780, 655))
        result = screen(("對局結束", 780, 140), ("返回貨幣戰爭", 780, 655))
        home = screen(("開始貨幣戰爭", 1150, 648))
        self.body.look.side_effect = [faded, clear, result, home]
        self.assertEqual(self.play.match("貨幣戰爭", "", 2, lambda: True), (True, ""))
        self.assertEqual(self.actions(), ["繼續挑戰", "返回貨幣戰爭"])

    def test_round_overlay_never_falls_back_to_generic_action(self):
        for once in (False, True):
            for label in ("確認", "獲得物品", "請選擇獎勵"):
                with self.subTest(once=once, label=label):
                    self.body.tap.reset_mock()
                    self.body.hands.release.reset_mock()
                    covered = screen(("挑戰成功", 780, 105), ("金幣收入總覽", 480, 386),
                                     ("繼續挑戰", 780, 655), (label, 780, 90 if label != "確認" else 490))
                    self.body.look.side_effect = [covered, Stop()]
                    with self.assertRaises(PlayerDecision):
                        self.play._loop("貨幣戰爭", "", lambda: True, None, 2, once=once)
                    self.body.tap.assert_not_called()
                    self.play._page.assert_not_called()
                    self.play.agent.turn.assert_not_called()
                    self.body.hands.release.assert_called_once()

    def test_match_faded_result_waits_and_receipt_over_result_stops(self):
        self.timed()
        self.play.names = ["景元"]
        result = screen(("對局結束", 780, 140), ("返回貨幣戰爭", 780, 655))
        faded = screen(("對局結束", 780, 140), ("返回貨幣戰爭", 780, 655))
        faded.dim = True
        home = screen(("開始貨幣戰爭", 1150, 648))
        self.body.look.side_effect = [faded, result, home]
        self.assertEqual(self.play.match("貨幣戰爭", "", 2, lambda: True), (True, ""))
        self.assertEqual(self.actions(), ["返回貨幣戰爭"])
        self.body.tap.reset_mock()
        covered = screen(("對局結束", 780, 140), ("返回貨幣戰爭", 780, 655), ("請選擇獎勵", 780, 90))
        self.body.look.side_effect = [covered, home]
        with self.assertRaises(PlayerDecision):
            self.play.match("貨幣戰爭", "", 2, lambda: True)
        self.body.tap.assert_not_called()

    def test_open_shop_is_closed_before_leaving(self):
        shop = screen(("備戰階段", 431, 21), ("後台區域", 780, 385), ("收起", 1332, 656))
        self.body.look.side_effect = [shop, lineup("3/5"), door(), world()]
        self.assertTrue(leave(self.body))
        self.assertEqual(self.actions(), ["收起", (46.0, 37.0), "暫時離開"])

    def test_shop_still_moving_does_not_launch_or_drag_behind_it(self):
        """移動中的「收起」還沒落在右下角，等按鈕就位再關店。"""
        self.timed()
        deploy = Deployment(self.body)
        for count in ("5/5", "2/5"):
            view = lineup(count)
            view.texts[-1] = Text("收起", 1290, 540, 1350, 565)
            deploy.step(view)
        self.body.tap.assert_not_called()
        self.body.drag.assert_not_called()
        view.texts[-1] = Text("收起", 1290, 640, 1350, 665)
        deploy.step(view)
        deploy.step(lineup("5/5"))
        self.assertEqual(self.actions(), ["收起", "出戰"])

    def test_flickering_board_cannot_restart_wait_forever(self):
        """數字讀不到、偶爾跳出出售字樣，都還是在等同一輪備戰。"""
        now = self.timed()
        deploy = Deployment(self.body)
        obscured, unreadable = lineup(), lineup("15/5")
        obscured.texts.append(Text("出售", 1400, 550, 1450, 580))
        with self.assertRaisesRegex(Stuck, "備戰"):
            for frame in [obscured, unreadable] * 20:
                deploy.step(frame)
        self.assertGreaterEqual(now[0], 110)
        self.assertLess(now[0], 112)
        self.assertEqual([tuple(round(v) for v in c.args[0]) for c in self.body.tap.call_args_list], [(400, 345)])      # 等到一半點一次沒有格子的地方，收起可能蓋著的說明
        self.body.drag.assert_not_called()

    def test_door_is_searched_until_the_margin_is_known(self):
        self.body.look.side_effect, self.body.look.return_value = None, lineup("3/5")
        self.assertFalse(leave(self.body))
        self.assertEqual(self.actions()[:3], [(46.0, 37.0), (110.0, 37.0), (78.0, 37.0)])
        self.assertEqual(len(self.actions()), 8)

    def test_missed_tap_on_choose_is_tried_again(self):
        """「選擇主角」那一下沒有反應：還在備戰就再按一次，不用整個停掉。"""
        now = [100.]
        self.body.sleep.side_effect = lambda seconds: now.__setitem__(0, now[0] + seconds)
        with patch("bot.clock.now", lambda: now[0]):
            deploy = Deployment(self.body)
            for _ in range(14):
                deploy.step(lineup("5/5", "選擇主角"))
                if len(self.actions()) == 2:
                    break
        self.assertEqual(self.actions(), ["選擇主角", "選擇主角"])
        self.assertLess(now[0], 112)

    def test_failed_open_rechecks_without_waiting_on_wrong_page(self):
        self.body.tap.side_effect = [False, True]
        self.loop(lineup("5/5", "選擇主角"), lineup("5/5"))
        self.body.run.ask.assert_not_called()
        self.assertEqual(self.actions(), ["選擇主角", "出戰"])

    def test_unreadable_transition_cannot_fall_through_to_confirm(self):
        now = [100.]
        self.body.sleep.side_effect = lambda seconds: now.__setitem__(0, now[0] + seconds)
        self.body.look.side_effect = [lineup("5/5", "選擇主角")] + [screen(("確認", 780, 658))] * 30
        with patch("bot.clock.now", lambda: now[0]), self.assertRaisesRegex(Stuck, "主角"):
            self.play._loop("貨幣戰爭", "", lambda: True, None, 2)
        self.assertLess(now[0], 115)
        self.assertEqual(self.actions(), ["選擇主角"])

    def test_no_prompt_or_click_past_event_deadline(self):
        now = [100.]
        self.body.sleep.side_effect = lambda seconds: now.__setitem__(0, now[0] + seconds)
        self.body.look.side_effect = [lineup("5/5", "選擇主角"), hero(), Stop()]
        with patch("bot.clock.now", lambda: now[0]), self.assertRaisesRegex(Stuck, "主角"):
            self.play._loop("貨幣戰爭", "", lambda: True, None, .01)
        self.body.run.ask.assert_not_called()
        self.assertEqual(self.actions(), ["選擇主角"])

    def test_ambiguous_count_cannot_launch_or_resume(self):
        conflict = lineup("2/5")
        conflict.reader = Mock()
        conflict.reader.line.return_value = "5/5", .99
        weak = lineup("5/5")
        weak.texts[2] = Text("5/5", 736, 150, 796, 174, .61)
        for frame in (conflict, weak):
            Deployment(self.body).step(frame)
        self.body.tap.assert_not_called()
        self.body.drag.assert_not_called()
        def wait(message, done, minutes):
            for frame in (conflict, weak):
                self.body.look.return_value = frame
                self.assertFalse(done())
            raise Stop()
        self.body.run.ask.side_effect = wait
        with self.assertRaises(Stop):
            Deployment(self.body).step(hero())

    def test_timeout_also_stops_claims_before_the_next_event(self):
        self.body.run.ask.side_effect = Stuck("等了 2 分鐘")
        self.body.look.side_effect = [hero(), Stop()]
        self.respond.home = Mock()
        self.claims.events = lambda: self.play.page("貨幣戰爭", "", lambda: True)
        with patch("bot.play.leave", return_value=False), self.assertRaisesRegex(Stuck, "等了 2 分鐘"):
            self.body.look.side_effect = [hero(), hero()]
            self.claims.all(["events"])
        self.respond.home.assert_not_called()
        self.body.tap.assert_not_called()

    def test_full_team_after_manual_fill_resumes_with_no_extra_press(self):
        # 用真正的 Run.ask 和模擬時間，測浮窗出現、接手及收回。
        now, prompts = [100.], []
        with patch("bot.clock.now", lambda: now[0]), patch("bot.clock.wait", lambda t: now.__setitem__(0, now[0] + t)):
            self.body.run = Run(say=lambda text: None, on_wait=prompts.append)
            self.body.look.side_effect = [lineup("2/5", bench=()), lineup("5/5")]
            Deployment(self.body).step(lineup("2/5", bench=()))
        self.assertTrue(prompts[0])
        self.assertEqual(prompts[1:], [""])
        self.assertLess(now[0], 110)
        self.body.tap.assert_not_called()
        self.body.drag.assert_not_called()

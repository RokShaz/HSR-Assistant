"""兌換碼是免費的，但不能在不明選單、錯誤表單或未送出的手勢上貼資料。"""
from unittest.mock import Mock, patch

from test_video_recovery import Session, screen
from bot.body import PlayerDecision, Stuck
from bot import clock


def world(*labels):
    view = screen(*labels)
    view.map = object()
    return view


def menu(*extra):
    return screen(("好友", 1100, 330), ("合成", 1230, 330), *extra)


def dropdown():
    return menu(("個人資訊", 1320, 140), ("兌換碼", 1320, 190))


def form(text="請輸入兌換碼", title="兌換碼"):
    return screen((title, 780, 260), (text, 610, 351), ("取消", 605, 485), ("確認", 955, 485))


def success():
    return screen(("提示", 780, 260), ("兌換成功，請前往信箱領取獎勵", 780, 360), ("確認", 780, 549))


class RedeemEntry(Session):
    code = "TESTREDEEM"

    def setUp(self):
        super().setUp()
        self.claims.chores.home = Mock()
        self.respond.home = Mock(return_value=True)
        self.body.hands.copy.return_value = True
        self.body.hands.open.return_value = True
        self.body.aim = Mock(return_value=True)
        self.body.hit = Mock(return_value=True)
        self.body.until = Mock(side_effect=self.until)
        self.claims._answer = Mock(return_value="ok")

    def until(self, test, seconds):
        for _ in range(4):
            if value := test(self.body.look()):
                return value
        return None

    def frames(self, *views):
        it = iter(views)
        self.body.look.side_effect = lambda: next(it, views[-1])

    def test_menu_entry_that_changed_while_reading_is_not_tapped(self):
        old = dropdown()
        self.frames(world(), menu(), old, screen(("其他頁面", 180, 35)))
        self.gone(old)
        with self.assertRaises(Stuck):
            self.claims._redeem(self.code)
        self.assertEqual(len(self.sent), 2)
        self.body.hands.copy.assert_not_called()

    def test_form_that_closed_during_clipboard_copy_is_not_pasted_into(self):
        old = form()
        self.frames(world(), menu(), dropdown(), old, screen(("其他頁面", 180, 35)))
        self.gone(old)
        with self.assertRaises(Stuck):
            self.claims._redeem(self.code)
        self.assertEqual(len(self.sent), 3)
        self.body.hands.copy.assert_called_once_with(self.code)
        self.claims._answer.assert_not_called()

    def test_clipboard_permission_that_changed_is_not_tapped(self):
        allowed = screen(("允許", 780, 490), ("是否允許讀取剪貼簿", 780, 350))
        self.frames(world(), menu(), dropdown(), form(), allowed, form(self.code), success())
        self.gone(allowed)
        with self.assertRaises(Stuck):
            self.claims._redeem(self.code)
        self.assertEqual(len(self.sent), 4)
        self.claims._answer.assert_not_called()

    def test_slow_reading_alone_never_stops_the_redeem_flow(self):
        """真手機讀完一頁字要 2～4 秒。畫面沒有換掉的話，讀得再慢也要兌換得成。"""
        now = [100.]
        self.enterContext(patch.object(clock, "now", lambda: now[0]))
        it = iter((world(), menu(), dropdown(), form(), form(self.code), success()))
        def look():
            self.body.view, self.body.seen_at = next(it), now[0]
            now[0] += 3.5
            return self.body.view
        self.body.look.side_effect = look
        self.assertEqual(self.claims._redeem(self.code), "ok")

    def test_world_modal_never_opens_menu(self):
        self.frames(world(("確認", 780, 490)), menu(), dropdown(), form(self.code), success())
        with self.assertRaises(PlayerDecision):
            self.claims._redeem(self.code)
        self.body.tap.assert_not_called()
        self.body.hands.copy.assert_not_called()

    def test_wrong_page_after_menu_open_never_touches_ellipsis(self):
        self.frames(world(), screen(("商店", 180, 35)))
        with self.assertRaises(Stuck):
            self.claims._redeem(self.code)
        self.body.tap.assert_called_once()
        self.body.hands.copy.assert_not_called()
        self.body.aim.assert_not_called()

    def test_wrong_form_never_copies_or_pastes(self):
        self.frames(world(), menu(), dropdown(), form(title="其他頁面"))
        with self.assertRaises(Stuck):
            self.claims._redeem(self.code)
        self.assertEqual(self.body.tap.call_count, 3)
        self.body.hands.copy.assert_not_called()
        self.claims._answer.assert_not_called()

    def test_unsent_entry_touches_do_not_copy(self):
        for sends, count in (([True, False], 2), ([True, True, False], 3)):
            with self.subTest(sends=sends):
                self.body.tap.reset_mock()
                self.body.tap.side_effect = sends
                self.frames(world(), menu(), dropdown(), form(self.code), success())
                with self.assertRaises(Stuck):
                    self.claims._redeem(self.code)
                self.assertEqual(self.body.tap.call_count, count)
                self.body.hands.copy.assert_not_called()

    def test_unknown_modal_over_menu_does_not_open_code(self):
        self.frames(world(), menu(), menu(("兌換碼", 1320, 190), ("確認", 780, 490)))
        with self.assertRaises(PlayerDecision):
            self.claims._redeem(self.code)
        self.assertEqual(self.body.tap.call_count, 2)
        self.body.hands.copy.assert_not_called()

    def test_full_verified_entry_waits_for_form_and_submits(self):
        faded = form()
        faded.dim = True
        self.frames(world(), menu(), dropdown(), faded, form(), form(self.code), success())
        self.assertEqual(self.claims._redeem(self.code), "ok")
        self.body.hands.copy.assert_called_once_with(self.code)
        self.claims._answer.assert_called_once()
        self.assertEqual(self.body.tap.call_count, 6)
        self.assertTrue(all(c.kwargs.get("strict") for c in self.body.tap.call_args_list))
        self.body.aim.assert_not_called()
        self.body.hit.assert_not_called()

    def test_filled_form_during_fade_is_not_submitted(self):
        faded = form(self.code)
        faded.dim = True
        self.frames(world(), menu(), dropdown(), form(), faded, form(self.code), success())
        self.assertEqual(self.claims._redeem(self.code), "ok")
        self.assertEqual(self.body.tap.call_count, 6)
        self.claims._answer.assert_called_once()

    def test_bare_allow_is_not_a_clipboard_permission(self):
        self.frames(world(), menu(), dropdown(), form(), screen(("允許", 780, 490)))
        with self.assertRaises(PlayerDecision):
            self.claims._redeem(self.code)
        self.assertEqual(self.body.tap.call_count, 4)
        self.claims._answer.assert_not_called()

"""只用合成頁面和假觸控驗證日常回報。"""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from core import Problem
from phone_engine import PhoneEngine
from bot.body import PlayerDecision, Stop, Stuck
from bot.chores import Chores, MAILBOX, PASS
from bot.layout import Touch
from bot.ocr import Text
from bot.view import View
import numpy as np


def screen(*labels):
    v = View(np.zeros((720, 1280, 3), dtype=np.uint8), Touch(1280), None)
    v.texts = [Text(word, x, y, x + 80, y + 24) for word, x, y in labels]
    v.dark = v.dim = False
    return v


def page(title, *buttons):
    return screen((title, 110, 24), *((s, 330 + i * 160, 600) for i, s in enumerate(buttons)))


def gold(view):
    """有東西可以領的「全部領取」是金色的。"""
    view.image[580:645, 320:560] = (222, 184, 116)
    return view


def receipt(*buttons):
    return screen(("獲得物品", 590, 137), *((s, 780, 578) for s in buttons))


class DailyTests(unittest.TestCase):
    def setUp(self):
        self.body = Mock()
        self.body.layout = Touch(1280)
        self.body.aim.return_value = self.body.tap.return_value = True
        self.body.until.side_effect = lambda test, seconds: test(self.body.look())
        self.chores = Chores(self.body)
        self.chores.home = Mock()
        self.chores.guide = Mock()
        # 這組測試專注信箱領取及結果；入口另由 test_mail_transition 實際驗證。
        self.chores._open_mailbox = Mock()
        self.chores.clear = Mock()

    def test_last_scroll_gets_checked(self):
        world = screen()
        world.map = object()
        low = screen(("版本重點", 1000, 500), ("帳號設定", 840, 500))
        target = screen(("好友", 800, 320), ("合成", 950, 320), ("委託", 1000, 450))
        self.body.look.side_effect = [world, *([low] * 3), target, page("委託", "派遣中")]
        self.assertEqual(self.chores._dispatch(), "派遣中")
        self.assertEqual(self.body.drag.call_count, 3)
        self.assertEqual(self.body.tap.call_count, 2)  # 大世界入口與已確認的選單格子

    def test_dispatch_missing_is_not_running(self):
        world = screen()
        world.map = object()
        low = screen(("版本重點", 1000, 500), ("帳號設定", 840, 500))
        self.body.look.side_effect = [world, *([low] * 4)]
        with self.assertRaisesRegex(Stuck, "找不到委託"):
            self.chores._dispatch()
        self.body.tap.assert_called_once()  # 只有開選單
        self.assertEqual(self.body.drag.call_count, 3)

    def test_dispatch_requires_page_and_confirmation(self):
        self.chores.menu = Mock(return_value=True)
        for view in (page("商店", "領取"), page("委託"), receipt("再次派遣")):
            with self.subTest(title=view.title()), self.assertRaises(Stuck):
                self.body.look.return_value = view
                self.chores._dispatch()
        self.body.tap.assert_not_called()
        self.body.look.side_effect = [page("委託", "領取獎勵"), receipt("再次派遣"), receipt("再次派遣"), page("委託", "委託正在進行中")]
        self.assertEqual(self.chores._dispatch(), "重新派了 1 個")

    def test_dispatch_that_keeps_running_only_needs_the_receipt_closed(self):
        """現在的委託會一直派著，領完沒有「再次派遣」：關掉領獎畫面就好，不能當成沒領到。"""
        self.chores.menu = Mock(return_value=True)
        running = page("委託", "委託派遣中，每小時可持續獲得獎勵帕！")
        self.body.look.side_effect = [page("委託", "領取獎勵"), receipt(), receipt(), running]
        self.assertEqual(self.chores._dispatch(), "領了 1 次")
        self.body.tap.assert_called_once()
        self.chores.clear.assert_called_once()
        self.body.look.side_effect = [running]
        self.assertEqual(self.chores._dispatch(), "派遣中")

    def test_dispatch_never_repeats_unchanged_claim(self):
        self.chores.menu = Mock(return_value=True)
        self.body.look.return_value = page("委託", "領取獎勵")
        with self.assertRaisesRegex(Stuck, "停止重試"):
            self.chores._dispatch()
        self.body.tap.assert_called_once()

    def test_dispatch_rejects_faded_and_unknown_background_claim(self):
        self.chores.menu = Mock(return_value=True)
        faded = page("委託", "領取獎勵")
        faded.dim = True
        for view in (faded, screen(("委託", 110, 24), ("領取獎勵", 330, 600), ("確認", 605, 490)),
                     screen(("委託", 110, 24), ("領取獎勵", 330, 600), ("請選擇獎勵", 605, 95))):
            with self.subTest(view=view.texts):
                self.body.look.return_value = view
                self.body.tap.reset_mock()
                with self.assertRaises(Stuck):
                    self.chores._dispatch()
                self.body.tap.assert_not_called()

    def test_dispatch_late_choice_does_not_close_or_redispatch(self):
        self.chores.menu = Mock(return_value=True)
        blocked = screen(("獲得物品", 590, 137), ("請選擇獎勵", 605, 95), ("再次派遣", 780, 578))
        self.body.look.side_effect = [page("委託", "領取獎勵"), blocked, blocked, page("委託", "派遣中")]
        with self.assertRaises(PlayerDecision):
            self.chores._dispatch()
        self.body.tap.assert_called_once()
        self.chores.clear.assert_not_called()

    def test_dispatch_receipt_self_closed_on_clear_original_page(self):
        self.chores.menu = Mock(return_value=True)
        self.body.look.side_effect = [page("委託", "領取獎勵"), receipt(), page("委託", "派遣中")]
        self.assertEqual(self.chores._dispatch(), "領了 1 次")
        self.body.tap.assert_called_once()
        self.chores.clear.assert_not_called()

    def test_dispatch_existing_receipt_not_owned(self):
        self.chores.menu = Mock(return_value=True)
        self.body.look.return_value = receipt("再次派遣")
        with self.assertRaises(PlayerDecision):
            self.chores._dispatch()
        self.body.tap.assert_not_called()
        self.chores.clear.assert_not_called()

    def letter(self, *labels, shine=True):
        """信箱打開一封信：右下角是這一封的「領取」。真畫面上左下角的「全部領取」被自己的小牌子蓋住。"""
        view = screen(("信箱", 110, 24), *labels)
        if shine:
            view.image[630:685, 870:1150] = (245, 200, 90)
        return view

    def test_mail_is_claimed_one_by_one_when_the_sign_hides_claim_all(self):

        one = ("領取", 970, 645)
        pages = iter([self.letter(one), self.letter(one), self.letter(one), self.letter(one), receipt(), self.letter(("已領取", 970, 645), shine=False),
                      self.letter(one), receipt()] + [self.letter(shine=False)] * 9)
        self.body.look.side_effect = lambda *a: next(pages)
        self.assertEqual(self.chores._mail(), "一封一封領了 2 封")
        self.assertEqual(self.body.tap.call_count, 2)
        self.body.run.say.assert_called_with("收信")

    def test_hidden_claim_all_scans_other_mail_when_selected_has_no_attachment(self):
        # 「全部領取」被小牌子蓋住，先前選中的信件沒有附件；其他兩封仍可能有。
        self.body.look.return_value = self.letter(
            ("第一封信件", 80, 122), ("第二封信件", 80, 226), ("已讀", 970, 645), shine=False)
        self.chores._letters = Mock(return_value=2)
        self.assertEqual(self.chores._mail(), "一封一封領了 2 封")
        self.chores._letters.assert_called_once()
        self.body.tap.assert_not_called()

    def test_missing_claim_with_only_one_list_band_does_not_assume_mail_rows(self):
        # 同一封信的兩行文字不能當作兩封，沒有足夠證據時保持「未見」。
        self.body.look.return_value = self.letter(
            ("郵件標題", 80, 100), ("寄件人", 80, 128), shine=False)
        self.chores._letters = Mock()
        self.assertEqual(self.chores._mail(), "未見全部領取按鈕")
        self.chores._letters.assert_not_called()
        self.body.tap.assert_not_called()

    def test_mail_scrolls_past_five_visible_letters_and_stops_on_the_last_page(self):
        """信箱一頁五封；開啟時可能仍選第 4 封，第一封和第二頁都有附件。"""
        state = {"page": 0, "row": 3, "receipt": False}
        attachments = {(0, 0), (0, 4), (1, 0), (1, 2), (1, 4)}

        def look(*_args, **_kwargs):
            if state["receipt"]:
                return receipt()
            labels = [(f"信件 {state['page'] * 5 + row + 1}", 70, 130 + row * 104) for row in range(5)]
            claim = (("領取", 970, 645),) if (state["page"], state["row"]) in attachments else ()
            view = self.letter(*labels, *claim, shine=bool(claim))
            # 每頁的左側列表不同，實作需要用畫面證明滑動真的換了頁。
            view.image[90:620, 40:470] = 35 + state["page"] * 70
            return view

        def tap(_button, **_kwargs):
            state["receipt"] = True
            return True

        def aim(spot):
            state["row"] = max(0, min(4, round((spot[1] / self.body.layout.unit - 130) / 104)))
            return True

        def drag(*_args, **_kwargs):
            if state["page"] == 0:
                state["page"], state["row"] = 1, 0
            return True

        self.body.look.side_effect = look
        self.body.tap.side_effect = tap
        self.body.aim.side_effect = aim
        self.body.drag.side_effect = drag
        self.chores.clear.side_effect = lambda *_args, **_kwargs: state.update(receipt=False)

        self.assertEqual(self.chores._mail(), "一封一封領了 5 封")
        self.assertEqual(self.body.tap.call_count, 5)
        self.assertGreaterEqual(self.body.drag.call_count, 2)  # 第二次滑不動，才知道到底了

    def test_mail_slow_scroll_waits_for_new_list_before_deciding_it_is_finished(self):
        state = {"page": 0, "row": 0, "delay": 0, "receipt": False}
        self.body.pauses = 0

        def look(*_args):
            if state["receipt"]:
                return receipt()
            if state["delay"]:
                state["delay"] -= 1
                if not state["delay"]:
                    state.update(page=1, row=0)
            claim = (state["page"], state["row"]) == (1, 2)
            v = self.letter(*((("領取", 970, 645),) if claim else ()), shine=claim)
            v.image[90:620, 40:470] = 35 + state["page"] * 70
            return v

        def aim(spot):
            state["row"] = round((spot[1] - 130) / 104)
            return True

        def drag(*_args):
            if not state["page"]:
                state["delay"] = 2  # 第一張仍是舊列表；下一張才真正換頁
            return True

        def tap(*_args, **_kwargs):
            state["receipt"] = True
            return True

        self.body.look.side_effect = look
        self.body.aim.side_effect = aim
        self.body.drag.side_effect = drag
        self.body.tap.side_effect = tap
        self.chores.clear.side_effect = lambda **_kwargs: state.update(receipt=False)
        self.assertEqual(self.chores._letters(), 1)
        self.body.tap.assert_called_once()
        self.assertEqual(self.body.drag.call_count, 2)

    def test_mail_late_scroll_modal_is_not_reported_as_end(self):
        before = self.letter(shine=False)
        late = self.letter(("確認", 605, 490), shine=False)
        self.body.look.side_effect = [before] * 7 + [late]
        self.body.pauses = 0
        with self.assertRaises(PlayerDecision):
            self.chores._letters()
        self.body.tap.assert_not_called()
        self.assertEqual(self.body.aim.call_count, 5)
        self.body.drag.assert_called_once()

    def test_mail_scroll_layout_change_is_not_list_progress(self):
        before = self.letter(shine=False)
        resized = self.letter(shine=False)
        resized.layout = Touch(1280)
        resized.layout.fix(0, .8)
        it = iter([before] * 6 + [resized])
        self.body.look.side_effect = lambda *a: next(it, resized)
        self.body.pauses = 0
        with self.assertRaisesRegex(Stuck, "版面"):
            self.chores._letters()
        self.body.tap.assert_not_called()
        self.assertEqual(self.body.aim.call_count, 5)
        self.body.drag.assert_called_once()

    def test_mail_scroll_moving_list_never_selects_a_row_until_stable(self):
        before = self.letter(shine=False)
        state = {"moving": False, "frame": 0}
        self.body.pauses = 0

        def look(*_args):
            if not state["moving"]:
                return before
            state["frame"] += 1
            v = self.letter(shine=False)
            v.image[90:620, 40:470] = 80 if state["frame"] % 2 else 160
            return v

        def drag(*_args):
            state["moving"] = True
            return True

        self.body.look.side_effect = look
        self.body.drag.side_effect = drag
        with self.assertRaisesRegex(Stuck, "尚未穩定"):
            self.chores._letters()
        self.assertEqual(self.body.aim.call_count, 5)
        self.body.tap.assert_not_called()
        self.body.drag.assert_called_once()

    def test_mail_scroll_player_takeover_cannot_confirm_end(self):
        before = self.letter(shine=False)
        self.body.look.return_value = before
        self.body.pauses = 0

        def drag(*_args):
            self.body.pauses += 1
            return True

        self.body.drag.side_effect = drag
        with self.assertRaisesRegex(Stuck, "接手"):
            self.chores._letters()
        self.body.tap.assert_not_called()
        self.body.drag.assert_called_once()

    def test_mail_last_row_claim_uses_post_receipt_list_as_scroll_baseline(self):
        # 領最後一封後左欄徽章變了，不代表捲動真的到了下一頁。
        state = {"row": 0, "receipt": False, "claimed": False}
        self.body.pauses = 0

        def look(*_args):
            if state["receipt"]:
                return receipt()
            claim = state["row"] == 4 and not state["claimed"]
            v = self.letter(*((("領取", 970, 645),) if claim else ()), shine=claim)
            v.image[90:620, 40:470] = 105 if state["claimed"] else 35
            return v

        def aim(spot):
            state["row"] = round((spot[1] - 130) / 104)
            return True

        def tap(*_args, **_kwargs):
            state["receipt"] = True
            return True

        self.body.look.side_effect = look
        self.body.aim.side_effect = aim
        self.body.tap.side_effect = tap
        self.body.drag.return_value = True
        self.chores.clear.side_effect = lambda **_kwargs: state.update(receipt=False, claimed=True)
        self.assertEqual(self.chores._letters(), 1)
        self.body.drag.assert_called_once()
        self.assertEqual(self.body.aim.call_count, 5)

    def test_mail_return_from_receipt_after_player_takeover_stops_scan(self):
        first = self.letter(("領取", 970, 645))
        self.body.look.side_effect = [first, first, receipt(), self.letter(shine=False)]
        self.body.pauses = 0
        self.chores.clear.side_effect = lambda **_kwargs: setattr(self.body, "pauses", 1)
        with self.assertRaisesRegex(Stuck, "接手"):
            self.chores._letters()
        self.body.tap.assert_called_once()
        self.body.aim.assert_called_once()
        self.body.drag.assert_not_called()

    def test_mail_rechecks_return_from_receipt_before_selecting_next_row(self):
        first = self.letter(("領取", 970, 645))
        late = self.letter(("確認", 605, 490), shine=False)
        self.body.look.side_effect = [first, first, receipt(), late]
        with self.assertRaises(PlayerDecision):
            self.chores._letters()
        self.body.tap.assert_called_once()
        self.body.aim.assert_called_once()  # 第一封以後不能用收據前的版面再點列
        self.body.drag.assert_not_called()

    def test_greyed_letter_is_not_pressed(self):
        self.body.look.return_value = self.letter(("領取", 970, 645), shine=False)
        self.assertEqual(self.chores._mail(), "沒有附件可以領")
        self.body.tap.assert_not_called()

    def test_mail_initial_row_touch_interruption_never_claims(self):
        self.body.look.return_value = self.letter(("領取", 970, 645))
        self.body.aim.return_value = False
        with self.assertRaisesRegex(Stuck, "第一封"):
            self.chores._letters()
        self.body.tap.assert_not_called()
        self.body.drag.assert_not_called()

    def test_single_mail_claim_does_not_depend_on_ocr_order(self):
        # 左下「全部領取」被遮到只剩「領取」，和右下單封的文字相同。
        for reverse in (True, False):
            with self.subTest(reverse=reverse):
                buttons = [("領取", 970, 645), ("領取", 338, 645)]
                mail = self.letter(*(buttons[::-1] if reverse else buttons))
                mail.image[630:685, 310:470] = (245, 200, 90)
                self.body.tap.reset_mock()
                self.body.look.side_effect = [mail, mail, mail, mail, receipt(), *[self.letter(shine=False)] * 10]
                self.assertEqual(self.chores._mail(), "一封一封領了 1 封")
                self.body.tap.assert_called_once()
                self.assertGreater(self.body.tap.call_args.args[0].x, mail.w * .6)

    def test_single_mail_body_cannot_report_an_attachment_or_move_to_another_letter(self):
        self.body.look.return_value = self.letter(("領取", 970, 645), ("獲得物品", 560, 150))
        with self.assertRaisesRegex(Stuck, "沒有看到領獎結果"):
            self.chores._mail()
        self.body.tap.assert_called_once()
        self.chores.clear.assert_not_called()
        self.chores._open_mailbox.assert_called_once()
        self.body.aim.assert_called_once()  # 只選第一封，不選下一封

    def test_single_mail_receipt_with_title_still_visible_needs_dismiss_hint(self):
        mail = self.letter(("領取", 970, 645))
        overlay = self.letter(("獲得物品", 560, 150), ("點選空白處關閉", 560, 570))
        self.body.look.side_effect = [mail, mail, mail, mail, overlay, *[self.letter(shine=False)] * 10]
        self.assertEqual(self.chores._mail(), "一封一封領了 1 封")
        self.body.tap.assert_called_once()
        self.chores.clear.assert_called_once()

    def test_payment_overlay_cannot_reuse_the_mailbox_controls(self):
        for label in ("領取", "全部領取"):
            with self.subTest(label=label):
                self.body.tap.reset_mock()
                self.body.look.return_value = self.letter((label, 970, 645), ("付款 NT$ 170", 603, 310),
                                                          ("取消", 490, 510), ("確認", 765, 510))
                with self.assertRaisesRegex(Stuck, "付款"):
                    self.chores._mail()
                self.body.tap.assert_not_called()

    def test_claim_all_waits_on_faded_background_controls(self):
        for flag in ("dark", "dim"):
            with self.subTest(flag=flag):
                view = gold(page("信箱", "全部領取"))
                setattr(view, flag, True)
                self.body.look.return_value = view
                self.body.tap.reset_mock()
                with self.assertRaises(Stuck):
                    self.chores._claim_all(MAILBOX, faded=True)
                self.body.tap.assert_not_called()

    def test_mail_and_pass_unknown_modal_cannot_use_background_claim(self):
        for title, key in (("信箱", MAILBOX), ("無名勳禮", PASS)):
            for marker, x, y in (("確認", 605, 490), ("取消", 605, 490),
                                  ("請選擇獎勵", 605, 95)):
                with self.subTest(title=title, marker=marker):
                    self.body.look.return_value = gold(screen((title, 110, 24), ("全部領取", 330, 600), (marker, x, y)))
                    self.body.tap.reset_mock()
                    with self.assertRaises(PlayerDecision):
                        self.chores._claim_all(key, faded=True)
                    self.body.tap.assert_not_called()

    def test_mail_unknown_late_choice_with_receipt_text_stops(self):
        before = gold(page("信箱", "全部領取"))
        late = screen(("獲得物品", 590, 137), ("請選擇獎勵", 590, 95))
        self.body.look.side_effect = [before, late]
        with self.assertRaises(PlayerDecision):
            self.chores._claim_all(MAILBOX, faded=True)
        self.body.tap.assert_called_once()
        self.chores.clear.assert_not_called()

    def test_mail_failed_grey_claim_on_wrong_page_not_reported_empty(self):
        self.body.look.side_effect = [page("信箱", "全部領取"), page("其他")]
        with self.assertRaises(Stuck):
            self.chores._claim_all(MAILBOX, faded=True)
        self.body.tap.assert_called_once()

    def test_mail_sweep_wrong_or_covered_page_is_not_complete(self):
        for view in (page("其他"), self.letter(("領取", 970, 645), ("確認", 605, 490))):
            with self.subTest(view=view.texts):
                self.body.look.return_value = view
                self.body.tap.reset_mock()
                with self.assertRaises(Stuck):
                    self.chores._letters()
                self.body.tap.assert_not_called()
                self.body.aim.assert_not_called()

    def test_mail_dismiss_rechecks_late_unknown_confirmation(self):
        before = gold(page("信箱", "全部領取"))
        late = screen(("獲得物品", 590, 137), ("點選空白處關閉", 590, 650), ("確認", 605, 490))
        self.chores.clear = Chores.clear.__get__(self.chores)
        self.body.look.side_effect = [before, receipt(), late, page("信箱")]
        with self.assertRaises(PlayerDecision):
            self.chores._claim_all(MAILBOX, faded=True)
        self.assertEqual(self.body.tap.call_count, 1)

    def test_existing_receipt_is_not_owned_by_the_mail_claim(self):
        self.body.look.return_value = receipt()
        with self.assertRaises(PlayerDecision):
            self.chores._claim_all(MAILBOX, faded=True)
        self.body.tap.assert_not_called()
        self.chores.clear.assert_not_called()

    def test_mail_dismiss_only_fresh_confirmed_receipt_and_back_to_mail(self):
        before = gold(page("信箱", "全部領取"))
        loading = screen()
        loading.dark = True
        self.chores.clear = Chores.clear.__get__(self.chores)
        self.body.look.side_effect = [before, receipt(), loading, receipt(), page("信箱")]
        self.assertTrue(self.chores._claim_all(MAILBOX, faded=True))
        self.assertEqual(self.body.tap.call_count, 2)
        self.body.tap.assert_called_with("blank", strict=True)

    def test_mail_receipt_over_other_page_does_not_close(self):
        before = gold(page("信箱", "全部領取"))
        covered = receipt()
        covered.map = object()
        self.body.look.side_effect = [before, covered]
        with self.assertRaises(Stuck):
            self.chores._claim_all(MAILBOX, faded=True)
        self.body.tap.assert_called_once()
        self.chores.clear.assert_not_called()

    def test_wrong_page_never_claims(self):
        self.body.look.return_value = page("其他", "全部領取")
        with self.assertRaisesRegex(Stuck, "標題"):
            self.chores._mail()
        self.body.tap.assert_not_called()

    def test_no_claim_button_gives_no_promise(self):
        self.body.look.return_value = page("郵箱", "已讀")
        self.assertEqual(self.chores._mail(), "未見全部領取按鈕")
        self.body.tap.assert_not_called()

    def test_empty_mailbox_keeps_a_grey_button(self):
        """沒有附件的時候「全部領取」還在，只是變灰，按了沒有反應：不是領獎失敗。"""
        self.body.look.return_value = page("信箱", "全部領取")
        self.assertEqual(self.chores._mail(), "沒有附件可以領")
        self.body.tap.assert_called_once()
        self.chores.clear.assert_not_called()

    def test_slow_network_gets_more_than_three_seconds(self):
        waits = []
        self.body.until.side_effect = lambda test, seconds: waits.append(seconds) or test(self.body.look())
        self.body.look.side_effect = [gold(page("信箱", "全部領取")), receipt()]
        self.chores._mail()
        self.assertGreaterEqual(waits[-1], 10)

    def test_mail_tap_alone_is_not_a_receipt(self):
        self.body.look.return_value = gold(page("信箱", "全部領取", "獲得物品"))
        with self.assertRaisesRegex(Stuck, "未看到"):
            self.chores._mail()
        self.body.tap.assert_called_once()
        self.chores.clear.assert_not_called()

    def test_interrupted_touch_is_not_success(self):
        self.body.look.return_value = page("郵箱", "全部領取")
        self.body.tap.return_value = False
        with self.assertRaisesRegex(Stuck, "中斷"):
            self.chores._mail()
        self.chores.clear.assert_not_called()

    def test_collect_all_with_confirmed_popup(self):
        self.body.look.side_effect = [page("邮箱", "全部领取"), receipt()]
        self.assertEqual(self.chores._mail(), "領完了")
        self.chores.clear.assert_called_once()

    def test_mail_text_about_a_reward_does_not_hide_the_claim_button(self):
        mail = gold(screen(("信箱", 110, 24), ("完成任務後獲得獎勵", 560, 150), ("全部領取", 330, 600)))
        self.body.look.side_effect = [mail, receipt()]
        self.assertEqual(self.chores._mail(), "領完了")
        self.body.tap.assert_called_once_with(mail.texts[-1], strict=True)

    def test_a_confirmation_word_high_in_a_message_is_not_a_checkout_button(self):
        mail = gold(screen(("信箱", 110, 24), ("儲值通知", 650, 150), ("確認", 690, 186), ("全部領取", 330, 600)))
        self.body.look.side_effect = [mail, receipt()]
        self.assertEqual(self.chores._mail(), "領完了")
        self.body.tap.assert_called_once_with(mail.texts[-1], strict=True)

    def test_exact_reward_words_in_mail_body_are_not_a_receipt(self):
        """正文若剛好單獨讀成「獲得物品」，仍要先按全部領取，未換成彈窗也不能報成功。"""
        mail = gold(screen(("信箱", 110, 24), ("獲得物品", 560, 150), ("全部領取", 330, 600)))
        self.body.look.return_value = mail
        with self.assertRaisesRegex(Stuck, "未看到"):
            self.chores._mail()
        self.body.tap.assert_called_once_with(mail.texts[-1], strict=True)
        self.chores.clear.assert_not_called()

    def test_mail_text_is_neither_a_receipt_nor_a_dismiss_button(self):
        mail = screen(("信箱", 110, 24), ("通關後獲得物品", 560, 150))
        self.body.look.side_effect = [gold(page("信箱", "全部領取")), mail]
        with self.assertRaisesRegex(Stuck, "未看到"):
            self.chores._mail()
        self.body.look.side_effect = None
        self.body.look.return_value = mail
        Chores.clear(self.chores)
        self.body.tap.assert_called_once()

    def test_pass_does_not_press_on_other_page(self):
        self.chores.menu = Mock(return_value=True)
        self.body.look.side_effect = [page("無名勳禮"), page("其他", "開啟無名勳禮")]
        with self.assertRaises(Stuck):
            self.chores._pass()
        self.body.aim.assert_not_called()
        self.body.tap.assert_not_called()

    def test_pass_opening_requires_clear_uncovered_page(self):
        self.chores.menu = Mock(return_value=True)
        for flag in ("dark", "dim"):
            with self.subTest(flag=flag):
                view = page("無名勳禮", "開啟無名勳禮")
                setattr(view, flag, True)
                self.body.look.return_value = view
                self.body.tap.reset_mock()
                self.body.aim.reset_mock()
                with self.assertRaises(Stuck):
                    self.chores._pass()
                self.body.tap.assert_not_called()
                self.body.aim.assert_not_called()
        for label, x, y in (("確認", 605, 490), ("請選擇獎勵", 590, 95), ("付款 NT$ 170", 605, 310)):
            with self.subTest(label=label):
                self.body.look.return_value = screen(("無名勳禮", 110, 24), ("開啟無名勳禮", 330, 600), (label, x, y))
                self.body.tap.reset_mock()
                self.body.aim.reset_mock()
                with self.assertRaises(PlayerDecision):
                    self.chores._pass()
                self.body.tap.assert_not_called()
                self.body.aim.assert_not_called()

    def test_pass_does_not_switch_tabs_on_late_receipt_or_prompt(self):
        self.chores.menu = Mock(return_value=True)
        self.chores._claim_all = Mock(return_value=False)
        before = page("無名勳禮")
        for late in (receipt(), screen(("無名勳禮", 110, 24), ("確認", 605, 490)),
                     screen(("無名勳禮", 110, 24), ("獲得物品", 590, 137), ("點選空白處關閉", 590, 650))):
            with self.subTest(late=late.texts):
                self.body.look.side_effect = [before, late, before]
                self.body.tap.reset_mock()
                self.body.aim.reset_mock()
                with self.assertRaises(PlayerDecision):
                    self.chores._pass()
                self.body.tap.assert_not_called()
                self.body.aim.assert_not_called()

    def test_pass_unconfirmed_opening_does_not_switch_tabs(self):
        self.chores.menu = Mock(return_value=True)
        self.chores._claim_all = Mock(return_value=False)
        self.body.look.return_value = page("無名勳禮", "開啟無名勳禮")
        with self.assertRaises(Stuck):
            self.chores._pass()
        self.body.tap.assert_called_once()
        self.assertTrue(self.body.tap.call_args.kwargs.get("strict"))
        self.body.aim.assert_not_called()
        self.chores._claim_all.assert_not_called()

    def test_pass_interrupted_tab_does_not_claim_background(self):
        self.chores.menu = Mock(return_value=True)
        self.chores._claim_all = Mock(return_value=False)
        self.body.look.return_value = page("無名勳禮")
        self.body.tap.return_value = False
        with self.assertRaisesRegex(Stuck, "中斷"):
            self.chores._pass()
        self.body.tap.assert_called_once()
        self.assertTrue(self.body.tap.call_args.kwargs.get("strict"))
        self.chores._claim_all.assert_not_called()

    def test_pass_opened_then_switches_two_tabs_with_strict_touches(self):
        self.chores.menu = Mock(return_value=True)
        self.chores._claim_all = Mock(side_effect=[True, False])
        unopened = page("無名勳禮", "開啟無名勳禮")
        opened = page("無名勳禮")
        self.body.look.side_effect = [unopened, opened, opened]
        self.assertEqual(self.chores._pass(), "確認領獎 1 次")
        self.assertEqual(self.body.tap.call_count, 3)
        self.assertTrue(all(call.kwargs.get("strict") for call in self.body.tap.call_args_list))
        self.assertEqual(self.chores._claim_all.call_count, 2)
        self.body.aim.assert_not_called()

    def test_pass_late_second_tab_selection_is_left_to_player(self):
        self.chores.menu = Mock(return_value=True)
        self.chores._claim_all = Mock(return_value=True)
        opened = page("無名勳禮")
        blocked = screen(("無名勳禮", 110, 24), ("請選擇獎勵", 590, 95))
        self.body.look.side_effect = [opened, opened, blocked]
        with self.assertRaises(PlayerDecision):
            self.chores._pass()
        self.body.tap.assert_called_once()
        self.chores._claim_all.assert_called_once()

    def test_title_only_or_wrong_page_cannot_open_chests(self):
        for view in (page("每日實訓"), page("生存索引", "前往")):
            with self.subTest(title=view.title()), self.assertRaisesRegex(Stuck, "未載入"):
                self.body.look.return_value = view
                self.chores._training()
        self.body.tap.assert_not_called()
        self.body.aim.assert_not_called()

    def test_page_change_interrupts_chest_sequence(self):
        ready = page("每日實訓", "前往")
        self.body.look.side_effect = [ready, ready, page("其他"), page("其他", "領取")]
        with self.assertRaises(Stuck):
            self.chores._training()
        self.body.tap.assert_called_once()
        self.assertTrue(self.body.tap.call_args.kwargs["strict"])
        self.body.aim.assert_not_called()

    def test_unchanged_button_with_ocr_jitter_is_not_retried(self):
        first = page("每日實訓", "領取")
        shifted = screen(("每日實訓", 110, 24), ("領取", 332, 604))
        self.body.look.side_effect = [first, first, shifted]
        with self.assertRaisesRegex(Stuck, "停止重試"):
            self.chores._training()
        self.body.tap.assert_called_once()
        self.body.aim.assert_not_called()

    def test_count_only_visible_receipts(self):
        ready = page("每日實訓", "已領取")
        self.body.look.side_effect = [page("每日實訓", "領取"), receipt(), ready] + [ready, receipt()] + [ready] * 9
        self.assertEqual(self.chores._training(), "確認領獎 2 次")
        self.assertEqual(self.body.tap.call_count, 6)
        self.assertTrue(all(call.kwargs.get("strict") for call in self.body.tap.call_args_list))
        self.body.aim.assert_not_called()

    def test_training_recognizes_reported_title_alias_not_other_page(self):
        self.assertTrue(self.chores._training_ready(page("每日賓訓", "前往")))
        self.assertFalse(self.chores._training_ready(page("每日挑戰", "前往")))
        overlay = screen(("每日賓訓", 110, 24), ("前往", 330, 600), ("確認", 590, 490))
        with self.assertRaises(PlayerDecision):
            self.chores._training_receipt(overlay)

    def test_training_rejects_covered_background_before_any_touch(self):
        for flag in ("dark", "dim"):
            with self.subTest(flag=flag):
                ready = page("每日實訓", "領取")
                setattr(ready, flag, True)
                self.body.look.return_value = ready
                self.body.tap.reset_mock()
                self.body.aim.reset_mock()
                with self.assertRaises(Stuck):
                    self.chores._training()
                self.body.tap.assert_not_called()
                self.body.aim.assert_not_called()
        for label, x, y in (("確認", 590, 490), ("請選擇獎勵", 590, 95)):
            with self.subTest(label=label):
                self.body.look.return_value = screen(("每日實訓", 110, 24), ("前往", 330, 600), (label, x, y))
                self.body.tap.reset_mock()
                self.body.aim.reset_mock()
                with self.assertRaises(PlayerDecision):
                    self.chores._training()
                self.body.tap.assert_not_called()
                self.body.aim.assert_not_called()

    def test_training_existing_receipt_is_not_owned(self):
        self.body.look.return_value = receipt()
        with self.assertRaises(PlayerDecision):
            self.chores._training()
        self.body.tap.assert_not_called()
        self.chores.clear.assert_not_called()

    def test_training_late_choice_cannot_close_as_receipt(self):
        late = screen(("獲得物品", 590, 137), ("請選擇獎勵", 590, 95))
        for before, frames in ((page("每日實訓", "領取"), 1), (page("每日實訓", "前往"), 2)):
            with self.subTest(before=before.texts):
                self.body.look.side_effect = [before] * frames + [late, page("其他")]
                self.body.tap.reset_mock()
                self.body.aim.reset_mock()
                with self.assertRaises(PlayerDecision):
                    self.chores._training()
                self.chores.clear.assert_not_called()
                self.assertLessEqual(self.body.tap.call_count + self.body.aim.call_count, 1)

    def test_training_gift_requires_strict_sent_touch(self):
        self.body.look.return_value = page("每日實訓", "前往")
        self.body.tap.return_value = False
        with self.assertRaisesRegex(Stuck, "中斷"):
            self.chores._training()
        self.body.tap.assert_called_once()
        self.assertTrue(self.body.tap.call_args.kwargs["strict"])
        self.chores.clear.assert_not_called()

    def test_training_receipt_close_rechecks_late_confirmation(self):
        before = page("每日實訓", "領取")
        late = screen(("獲得物品", 590, 137), ("確認", 605, 490))
        self.chores.clear = Chores.clear.__get__(self.chores)
        self.body.look.side_effect = [before, receipt(), late, page("其他")]
        with self.assertRaises(PlayerDecision):
            self.chores._training()
        self.body.tap.assert_called_once()

    def test_training_waits_through_dim_result_without_extra_touch(self):
        dim = page("每日實訓", "前往")
        dim.dim = True
        self.body.look.side_effect = [dim, receipt()]
        def until(test, seconds):
            for _ in range(2):
                if outcome := test(self.body.look()):
                    return outcome
        self.body.until.side_effect = until
        self.assertTrue(self.chores._training_result()[0])
        self.chores.clear.assert_called_once()
        self.body.tap.assert_not_called()

    def test_training_owned_receipt_uses_strict_dismiss_and_clear_return(self):
        ready = page("每日實訓", "前往")
        self.chores.clear = Chores.clear.__get__(self.chores)
        self.body.look.side_effect = [receipt(), receipt(), ready]
        self.assertTrue(self.chores._training_result()[0])
        self.body.tap.assert_called_once_with("blank", strict=True)

    def test_independent_tasks_continue_and_pending_reaches_engine(self):
        self.chores._dispatch = Mock(side_effect=Stuck("未找到"))
        self.chores._mail = Mock(return_value="領完了")
        self.chores._pass = Mock(side_effect=Stuck("換頁"))
        self.chores._training = Mock(return_value="確認領獎 1 次")
        engine = PhoneEngine.__new__(PhoneEngine)
        engine._hands = Mock()
        with self.assertRaisesRegex(Problem, "委託待確認.*無名勳禮待確認"):
            engine._piece(Mock(), Mock(chores=self.chores), "daily")
        engine._hands.return_value.release.assert_called_once()
        self.chores._mail.assert_called_once()
        self.chores._training.assert_called_once()
        self.chores.home.assert_called_once()

    def test_stop_still_exits_immediately(self):
        self.chores._dispatch = Mock(side_effect=Stop())
        self.chores._mail = Mock()
        with self.assertRaises(Stop):
            self.chores.rewards()
        self.chores._mail.assert_not_called()

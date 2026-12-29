"""手機版單跑領星瓊。用自製畫面區分按了領取、真的領到和還要玩家選擇。"""
from unittest.mock import Mock

from test_video_recovery import Session, choice, gold, screen
from bot import words as W
from bot.body import PlayerDecision, Stop, Stuck
from bot.layout import Desk
from bot.ocr import Text


def calendar(label="領取", title="活動好禮", day="第2天"):
    view = screen((title, 175, 34), ("第1天", 410, 435), (day, 570, 435), ("第3天", 730, 435),
                  ("已領取", 410, 615), (label, 565, 615), ("待簽到", 730, 615))
    view.close = (1450, 37)
    return view


def prize():
    return screen(("獲得物品", 780, 160), ("點選空白處關閉", 780, 660))


class MailInClaims(Session):
    def setUp(self):
        super().setUp()
        self.claims.get = Mock(return_value=[])
        self.claims.chores._mail = Mock(return_value="領完了")
        self.respond.home = Mock()
        for task in ("achievements", "summary", "journey", "comeback", "events"):
            setattr(self.claims, task, Mock(return_value="沒有新的"))

    def test_no_code_and_failed_download_do_not_skip_mail(self):
        for result in ([], OSError("offline")):
            with self.subTest(result=result):
                self.claims.get.side_effect = [result]
                self.claims.chores._mail.reset_mock()
                self.assertEqual(dict(self.claims.all())["信箱"], "領完了")
                self.claims.chores._mail.assert_called_once_with()

    def test_used_or_successful_codes_check_mail_once(self):
        for outcome in ("used", "ok"):
            with self.subTest(outcome=outcome):
                self.claims.memo.clear()
                self.claims.get.return_value = [dict(code="test", server="global", expires_at="2099-01-01")]
                self.claims._redeem = Mock(return_value=outcome)
                self.claims.chores._mail.reset_mock()
                result = dict(self.claims.all())
                self.assertEqual(result["信箱"], "領完了")
                self.claims.chores._mail.assert_called_once_with()

    def test_failed_mail_is_independent_of_checkin(self):
        self.claims.chores._mail.side_effect = Stuck("未確認信箱")
        result = dict(self.claims.all())
        self.assertEqual(result["信箱"], "未確認信箱")
        self.claims.comeback.assert_called_once_with()

    def test_mail_does_not_bypass_player_decisions(self):
        self.claims.chores._mail.side_effect = PlayerDecision("需要你決定")
        with self.assertRaises(PlayerDecision):
            self.claims.all()
        self.claims.comeback.assert_not_called()

    def test_manual_filter_and_desktop(self):
        self.assertNotIn("信箱", dict(self.claims.all(["comeback"])))
        self.body.layout = Desk()
        self.assertNotIn("信箱", dict(self.claims.all()))
        self.claims.chores._mail.assert_not_called()


class RedemptionSafety(Session):
    code = "TESTREDEEM"

    def setUp(self):
        super().setUp()
        self.respond.home = Mock(return_value=True)
        self.body.aim = Mock()
        self.body.hit = Mock(return_value=True)
        self.body.hands.copy.return_value = True
        # 本組專注提交／結果清理；入口和貼上由 test_redeem_entry 另驗。
        self.claims._prepare_code = Mock(side_effect=lambda code: self.body.look())

    def form(self, *extra, title="兌換碼"):
        return screen((title, 780, 260), (self.code, 610, 351),
                      ("取消", 605, 485), ("確認", 955, 485), *extra)

    def success(self):
        return screen(("提示", 780, 260), ("兌換成功，請前往信箱領取獎勵", 780, 360), ("確認", 780, 549))

    def test_success_does_not_acknowledge_a_different_popup(self):
        for text in ("是否消耗30活動幣？", "消耗光錐「於夜色中」，是否繼續？", "未辨識確認"):
            with self.subTest(text=text):
                self.body.tap.reset_mock()
                self.claims._answer = Mock(return_value="ok")
                self.body.look.side_effect = [self.form(), screen((text, 780, 360), ("確認", 780, 549))]
                with self.assertRaises(PlayerDecision):
                    self.claims._redeem(self.code)
                self.assertEqual(self.actions(), ["確認"])

    def test_code_text_alone_does_not_prove_the_redeem_form(self):
        cases = ((self.form(title="其他頁面"), Stuck),
                 (self.form(("是否消耗30活動幣？", 780, 410)), PlayerDecision),
                 (self.form(("消耗光錐「於夜色中」，是否繼續？", 780, 410)), PlayerDecision))
        for form, stopped in cases:
            with self.subTest(form=form.joined()):
                self.body.tap.reset_mock()
                self.claims._answer = Mock(return_value="ok")
                self.body.look.side_effect = [form] * 6
                with self.assertRaises(stopped) as caught:
                    self.claims._redeem(self.code)
                self.assertIs(type(caught.exception), stopped)
                self.body.tap.assert_not_called()
                self.claims._answer.assert_not_called()

    def test_success_only_closes_the_actual_notice(self):
        self.claims._answer = Mock(return_value="ok")
        self.body.look.side_effect = [self.form(), self.success()]
        self.assertEqual(self.claims._redeem(self.code), "ok")
        self.assertEqual(self.actions(), ["確認", "確認"])

    def test_success_notice_waits_for_its_delayed_confirm_button(self):
        early = screen(("兌換提示", 780, 260), ("兌換成功", 780, 340),
                       ("請前往信箱領取獎勵", 780, 370))
        self.claims._answer = Mock(return_value="ok")
        self.body.look.side_effect = [self.form(), early, early, self.success()]
        self.assertEqual(self.claims._redeem(self.code), "ok")
        self.assertEqual(self.actions(), ["確認", "確認"])

        self.body.tap.reset_mock()
        self.body.look.side_effect = [self.form()] + [early] * 8
        with self.assertRaises(Stuck) as caught:
            self.claims._redeem(self.code)
        self.assertIs(type(caught.exception), Stuck)
        self.assertEqual(self.actions(), ["確認"])

    def test_rejection_only_cancels_the_original_form(self):
        error = self.form(("兌換碼已被使用", 780, 405))
        self.claims._answer = Mock(return_value="used")
        self.body.look.side_effect = [self.form(), error]
        self.assertEqual(self.claims._redeem(self.code), "used")
        self.assertEqual(self.actions(), ["確認", "取消"])
        self.body.tap.reset_mock()
        self.body.look.side_effect = [self.form(), screen(("不明選擇", 780, 350), ("取消", 605, 485))]
        with self.assertRaises(PlayerDecision):
            self.claims._redeem(self.code)
        self.assertEqual(self.actions(), ["確認"])

    def test_late_success_after_network_error_does_not_resubmit(self):
        self.claims._answer = Mock(return_value="net")
        self.body.look.side_effect = [self.form(), self.form(("網路異常，稍後重試", 780, 405)),
                                     self.success(), self.success()]
        self.assertEqual(self.claims._redeem(self.code), "ok")
        self.assertEqual(self.actions(), ["確認", "確認"])
        self.claims._answer.assert_called_once_with()

    def test_danger_while_waiting_for_answer_does_not_close_it(self):
        self.body.look.side_effect = [self.form(), screen(("是否消耗30活動幣？", 780, 360),
                                                          ("確認", 780, 549))]
        with self.assertRaises(PlayerDecision):
            self.claims._redeem(self.code)
        self.assertEqual(self.actions(), ["確認"])

    def test_redeem_form_that_changed_while_reading_is_not_submitted(self):
        self.claims._answer = Mock(return_value="ok")
        old = self.form()
        unknown = screen(("不明選擇", 780, 350), ("確認", 955, 485))
        self.body.look.side_effect = [old] + [unknown] * 6
        self.gone(old)
        with self.assertRaises(Stuck):
            self.claims._redeem(self.code)
        self.assertEqual(self.sent, [])
        self.claims._answer.assert_not_called()

    def test_redeem_notice_that_changed_while_reading_is_not_closed_at_old_position(self):
        for outcome in ("ok", "used"):
            with self.subTest(outcome=outcome):
                old = self.success() if outcome == "ok" else self.form(("兌換碼已被使用", 780, 405))
                unknown = screen(("不明選擇", 780, 350), ("確認", 780, 549))
                self.body.look.side_effect = [self.form(), old, unknown]
                self.claims._answer = Mock(return_value=outcome)
                self.gone(old)
                with self.assertRaises(PlayerDecision):
                    self.claims._redeem(self.code)
                self.assertEqual([t.text for t in self.sent], ["確認"])

    def test_redeem_notice_that_moved_while_reading_is_closed_at_the_new_position(self):
        self.claims._answer = Mock(return_value="ok")
        old = self.success()
        moved = screen(("提示", 780, 260), ("兌換成功，請前往信箱領取獎勵", 780, 360), ("確認", 850, 549))
        self.body.look.side_effect = [self.form(), old, moved]
        self.gone(old)
        self.assertEqual(self.claims._redeem(self.code), "ok")
        self.assertEqual([t.x for t in self.sent], [955, 850])

    def test_interrupted_submit_is_rechecked_and_never_sent_twice(self):
        self.claims._answer = Mock(return_value="ok")
        self.body.tap.side_effect = [False, True, True]
        self.body.look.side_effect = [self.form(), self.form(), self.success()]
        self.assertEqual(self.claims._redeem(self.code), "ok")
        self.assertEqual(self.actions(), ["確認", "確認", "確認"])
        self.claims._answer.assert_called_once_with()

        self.body.tap.reset_mock()
        self.claims._answer.reset_mock()
        self.body.tap.side_effect = [False] * 4
        self.body.look.side_effect = [self.form()] * 5
        with self.assertRaises(Stuck):
            self.claims._redeem(self.code)
        self.claims._answer.assert_not_called()



class ActivityReceipts(Session):
    def count(self, *frames):
        self.body.look.side_effect = [*frames, Stuck("結束")]
        self.respond.step = Mock(side_effect=["blank" for _ in frames])
        self.play.page("夏日慶典", "", lambda: True)
        return self.play.gains

    def test_description_and_side_label_are_not_progress(self):
        self.assertEqual(self.count(screen(("完成後獲得獎勵", 780, 165)), screen(("獲得物品", 220, 165))), 0)

    def test_repeated_frames_count_once_per_receipt(self):
        popup = prize()
        self.assertEqual(self.count(popup, popup, screen(("說明", 780, 140)), prize()), 2)


class Checkins(Session):
    def comeback_frames(self):
        name = W.fold("歸程福利")
        def frame(*extras):
            v = screen(("循星歸程", 165, 28), ("歸程福利", 170, 232), *extras)
            v.close = (1450, 37)
            return v
        selected, hiding = frame(), frame(("領取", 990, 520))
        self.play.reach = Mock(return_value=True)
        self.claims._tab = Mock(return_value=True)
        self.claims._comeback_view = Mock(return_value=selected)
        self.claims._comeback_switch = Mock(return_value=(selected, True))
        self.claims._comeback_lit = Mock(side_effect=lambda v: [name] if v is selected else [])
        return selected, hiding

    def test_comeback_waits_for_missing_identity_before_any_claim(self):
        selected, hiding = self.comeback_frames()
        self.body.look.side_effect = [hiding, selected]
        self.assertEqual(self.claims.comeback(), "沒有新的")
        self.assertEqual(self.body.look.call_count, 2)
        self.body.tap.assert_not_called()

    def test_comeback_claims_only_after_identity_returns(self):
        selected, hiding = self.comeback_frames()
        ready = screen(("循星歸程", 165, 28), ("歸程福利", 170, 232), ("領取", 1150, 520))
        ready.close = (1450, 37)
        name = W.fold("歸程福利")
        self.claims._comeback_lit = Mock(side_effect=lambda v: [name] if v is selected or v is ready else [])
        self.body.look.side_effect = [hiding, ready, prize(), prize(), selected]
        self.assertEqual(self.claims.comeback(), "領了 1 次")
        self.assertEqual(self.actions(), ["領取", "blank"])
        self.assertEqual(self.body.tap.call_args_list[0].args[0].x, 1150)

    def test_comeback_wait_checks_late_confirmation(self):
        _, hiding = self.comeback_frames()
        late = screen(("循星歸程", 165, 28), ("確認", 925, 490), ("取消", 620, 490))
        self.body.look.side_effect = [hiding, late]
        with self.assertRaises(PlayerDecision):
            self.claims.comeback()
        self.body.tap.assert_not_called()

    def test_comeback_persistently_missing_identity_is_not_complete(self):
        _, hiding = self.comeback_frames()
        self.body.look.return_value = hiding
        self.assertIn("尚未確認", self.claims.comeback())
        self.assertEqual(self.body.look.call_count, 4)
        self.body.tap.assert_not_called()

    def test_comeback_contradictory_identity_stops_without_claim(self):
        _, hiding = self.comeback_frames()
        self.claims._comeback_heads = Mock(return_value={W.fold("星瓊加倍")})
        self.body.look.return_value = hiding
        self.assertIn("尚未確認", self.claims.comeback())
        self.assertEqual(self.body.look.call_count, 1)
        self.body.tap.assert_not_called()

    def test_switch_after_comeback_tab_before_first_claim(self):
        page = screen(("循星歸程", 165, 28), ("三日簽到", 170, 232))
        other = screen(("備戰", 165, 28), ("領取", 990, 520))
        self.play.reach = Mock(return_value=True)
        self.claims._tab = Mock(return_value=True)
        self.body.look.side_effect = [page, page] + [other] * 12
        with self.assertRaises(Stuck):
            self.claims.comeback()
        self.body.tap.assert_not_called()
        self.body.drag.assert_not_called()

    def test_normal_claim_does_not_confirm_an_unrelated_choice(self):
        prompt = screen(("確認選擇這個獎勵嗎？", 780, 310), ("取消", 600, 490), ("確認", 960, 490))
        self.body.look.side_effect = [screen(("領取", 790, 430)), prompt, screen()]
        self.assertEqual(self.claims.sweep(), 0)
        self.assertEqual(self.actions(), ["領取", "取消"])

    def test_real_confirmation_has_a_title_and_the_uid_around_it(self):

        around = (("提示", 747, 255), ("取消", 600, 469), ("確認", 950, 470), ("UID:100000000", 115, 698), ("86ms", 1431, 79))
        for question, ends in (("是否領取全部獎勵？", "確認"), ("確認選擇這個獎勵嗎？", "取消")):
            with self.subTest(question=question):
                self.body.tap.reset_mock()
                ask = screen((question, 780, 348), *around)
                ask.close = None
                self.body.look.side_effect = [screen(("領取", 790, 430)), ask, screen()]
                self.claims.sweep()
                self.assertEqual(self.actions(), ["領取", ends])

    def test_page_still_brightening_after_a_receipt_keeps_claiming(self):
        """關掉領獎視窗的瞬間畫面還沒有完全亮回來，不是換頁。"""
        page = screen(("領取", 790, 430), ("領取", 990, 430))
        rest, fading = screen(("領取", 990, 430)), screen(("領取", 990, 430))
        fading.dim = True
        self.body.look.side_effect = [page, screen(), prize(), fading, rest, screen(), prize(), screen()]
        self.assertEqual(self.claims.sweep(on_page=lambda v: not v.dim), 2)

    def test_page_that_stays_dim_is_left_alone(self):
        fading = screen(("領取", 990, 430))
        fading.dim = True
        self.body.look.side_effect = None
        self.body.look.return_value = fading
        self.assertEqual(self.claims.sweep(on_page=lambda v: not v.dim), 0)
        self.body.tap.assert_not_called()

    def test_instructions_are_not_receipts(self):
        for caption in ("將角色等級提升至60級", "通關後獲得角色", "完成任務後獲得獎勵"):
            self.body.look.return_value = screen((caption, 780, 160))
            self.assertEqual(self.claims.sweep(), 0)
        self.body.tap.assert_not_called()

    def test_same_day_without_popup(self):
        self.body.look.side_effect = [calendar(), calendar("已领取"), calendar("已領取")]
        self.assertEqual(self.claims.sweep(), 1)
        self.assertEqual(self.actions(), ["領取"])
        self.assertIn("第2天", str(self.body.run.say.call_args_list))

    def test_missing_day_cannot_prove_checkin_or_authorize_retry(self):
        """只有座標相同不是同一天的證據，OCR 沒讀到天數時不補點。"""
        def without_day(label):
            page = screen(("活動好禮", 175, 34), (label, 565, 615))
            page.close = (1450, 37)
            return page
        for label in ("已領取", "領取"):
            with self.subTest(label=label):
                self.body.tap.reset_mock()
                self.claims.checkins.clear()
                self.body.look.side_effect = [without_day("領取")] + [without_day(label)] * 5
                self.assertEqual(self.claims.sweep(1, sign_in=True), 0)
                self.assertEqual(self.actions(), ["領取"])
                self.assertTrue(any("未確認" in note for note in self.claims.checkins))

    def test_checkin_needs_same_subpage_before_status_or_retry(self):
        """同名回歸活動的其他分頁可能也有對齊的天數，不是本次簽到。"""
        for label in ("已領取", "領取"):
            with self.subTest(label=label):
                self.body.tap.reset_mock()
                self.claims.checkins.clear()
                page, different = calendar(), calendar(label)
                self.body.look.side_effect = [page] + [different] * 5
                self.assertEqual(self.claims.sweep(1, sign_in=True, on_page=lambda v: v is page), 0)
                self.assertEqual(self.actions(), ["領取"])
                self.assertTrue(any("未確認" in note for note in self.claims.checkins))

    def test_checkin_waits_for_subpage_identity_then_verifies(self):
        page, hiding, verified = calendar(), calendar("已領取"), calendar("已領取")
        self.body.look.side_effect = [page, hiding, verified]
        checked = []
        def same(view):
            checked.append(view)
            return None if view is hiding else True
        self.assertEqual(self.claims.sweep(1, sign_in=True, on_page=same), 1)
        self.assertEqual(checked, [page, hiding, verified])
        self.assertEqual(self.actions(), ["領取"])

    def test_choice_that_closed_while_reading_is_not_dismissed_by_old_cancel(self):
        """讀自選獎勵的時候它已經關掉了：原來那個位置可能是其他畫面的按鈕，不能照舊座標按「取消」。"""
        for start in (screen(("領取", 790, 430)), calendar()):
            with self.subTest(title=start.title()):
                self.claims.unattended = True
                old = choice()
                done = screen(("其他頁面", 170, 34))
                done.close = (1450, 37)
                self.body.look.side_effect = [start, old] + [done] * 6
                self.gone(old)
                self.assertEqual(self.claims.sweep(3), 0)
                self.assertEqual([t.text for t in self.sent], ["領取"])

    def test_single_unknown_confirm_or_cancel_cannot_verify_a_checkin(self):
        """背景的同一天已領取不是未辨識彈窗已處理的證據。"""
        for action in ("確認", "取消"):
            with self.subTest(action=action):
                self.body.tap.reset_mock()
                self.claims.checkins.clear()
                overlay = calendar("已領取")
                overlay.texts.extend(screen(("其他未辨識詢問", 780, 310),
                                            (action, 780, 490)).texts)
                self.body.look.side_effect = [calendar(), overlay]
                with self.assertRaises(PlayerDecision):
                    self.claims.sweep(limit=1)
                self.assertEqual(self.actions(), ["領取"])
                self.assertFalse(self.claims.checkins)

    def test_dark_background_with_clear_receipt(self):
        popup = prize()
        popup.dim = True
        self.body.look.side_effect = [calendar(), popup, calendar("已領取")]
        self.assertEqual(self.claims.sweep(), 1)
        self.assertEqual(self.actions(), ["領取", "blank"])

    def test_blank_is_not_proof_and_other_days_do_not_count(self):
        self.body.look.side_effect = [calendar(), screen(("點選空白處關閉", 780, 660))] + [calendar("待簽到")] * 10
        self.assertEqual(self.claims.sweep(), 0)
        self.assertIn("未確認", str(self.body.run.say.call_args_list))
        self.assertEqual(self.actions(), ["領取", "blank"])

    def test_retry_identifies_the_new_button_and_counts_once(self):
        second = calendar("领取")
        self.body.look.side_effect = [calendar(), second, second, prize(), calendar("已領取"), calendar("已領取")]
        self.assertEqual(self.claims.sweep(), 1)
        self.assertEqual(self.actions(), ["領取", "领取", "blank"])
        self.assertIs(self.body.tap.call_args_list[1].args[0], second.texts[5])

    def test_signin_initial_claim_and_retry_use_strict_player_handoff(self):
        second = calendar("领取")
        self.body.look.side_effect = [calendar(), second, second, prize(), calendar("已領取"), calendar("已領取")]
        self.assertEqual(self.claims.sweep(), 1)
        self.assertEqual(self.actions(), ["領取", "领取", "blank"])
        self.assertTrue(self.body.tap.call_args_list[0].kwargs.get("strict"))
        self.assertTrue(self.body.tap.call_args_list[1].kwargs.get("strict"))

    def test_sign_retry_checks_the_button_is_still_there(self):
        first, again, page, other = calendar(), calendar(), calendar(), calendar(title="其他頁面")
        self.body.look.side_effect = [first, again, page, other, other, other, other]
        self.gone(page)
        self.assertEqual(self.claims.sweep(limit=1), 0)
        self.assertEqual([t.text for t in self.sent], ["領取"])

    def test_sign_confirmation_checks_the_question_is_still_there(self):
        page = calendar()
        prompt = screen(("是否領取獎勵？", 780, 350), ("取消", 605, 485), ("確認", 955, 485))
        other = calendar(title="其他頁面")
        self.body.look.side_effect = [page, prompt, other, other, other, other]
        self.gone(prompt)
        self.assertEqual(self.claims.sweep(limit=1), 0)
        self.assertEqual([t.text for t in self.sent], ["領取"])

    def test_claim_confirmation_names_the_question_it_answers(self):
        """按「確認」之前，問的那句話也要還在：換成別的問句（例如要花東西的）時按鈕常常在同一個位置。"""
        prompt = screen(("是否領取全部獎勵？", 780, 350), ("取消", 605, 485), ("確認", 955, 485))
        self.body.look.side_effect = [screen(("領取", 790, 430)), prompt, prize(), screen()]
        self.assertEqual(self.claims.sweep(), 1)
        call = next(c for c in self.body.tap.call_args_list if getattr(c.args[0], "text", "") == "確認")
        self.assertIs(call.kwargs["on"], prompt)
        self.assertEqual({t.text for t in call.kwargs["keep"]}, {"取消", "是否領取全部獎勵？"})

    def test_unknown_sign_confirmation_that_changed_does_not_cancel_or_continue(self):
        page = calendar()
        prompt = screen(("其他未辨識詢問", 780, 350), ("取消", 605, 485), ("確認", 955, 485))
        self.body.look.side_effect = [page, prompt, page, page]
        self.gone(prompt)
        with self.assertRaises(PlayerDecision):
            self.claims.sweep(limit=1)
        self.assertEqual([t.text for t in self.sent], ["領取"])

    def test_still_pending_only_retries_once(self):
        self.body.look.return_value = calendar()
        self.assertEqual(self.claims.sweep(), 0)
        self.assertEqual(self.actions(), ["領取", "領取"])
        self.assertIn("未確認", str(self.body.run.say.call_args_list))

    def test_different_page_or_day_cannot_verify_or_retry(self):
        for new in (calendar("已領取", title="另一個頁面"), calendar("已領取", day="第4天"), calendar(day="第4天")):
            self.body.tap.reset_mock()
            self.body.look.side_effect = [calendar()] + [new] * 10
            self.assertEqual(self.claims.sweep(), 0)
            self.assertEqual(self.actions(), ["領取"])

    def test_checkin_gold_ocr_and_choice(self):
        page = calendar("令領取")
        gold(page, 565, 615)
        self.body.look.side_effect = [page, choice(), choice(), page, page]
        self.assertEqual(self.claims.sweep(), 0)
        self.assertTrue(self.claims.deferred)
        self.assertEqual(self.actions(), ["令領取", "取消"])

    def test_comeback_keeps_choice_and_collects_other_day(self):
        page = screen(("循星歸程", 160, 24), ("三日簽到", 190, 110), ("領取", 915, 450), ("領取", 1200, 450))
        page.close = (1450, 37)
        self.body.run.ask.side_effect = Stuck("已逾時")
        self.body.look.side_effect = [page, choice(), choice(), page, page, prize(), page, page]
        self.assertEqual(self.claims.sweep(6, sign_in=True), 1)
        self.assertEqual(self.actions(), ["領取", "取消", "領取", "blank"])
        self.assertEqual(self.body.run.ask.call_args.kwargs["minutes"], .5)
        self.assertIn("三日簽到", str(self.body.run.say.call_args_list))
        self.assertIn("自選", str(self.body.run.say.call_args_list))

    def test_player_can_finish_checkin_before_cancel(self):
        def select(message, done, minutes):
            self.assertFalse(done())
            self.assertTrue(done())
        self.body.run.ask.side_effect = select
        self.body.look.side_effect = [calendar(), choice(), choice(), prize(), prize(), calendar("已領取")]
        self.assertEqual(self.claims.sweep(), 1)
        self.assertEqual(self.actions(), ["領取", "blank"])
        self.assertFalse(self.claims.deferred)

    def test_resume_does_not_cancel_after_a_screen_change(self):
        self.body.run.ask.return_value = True
        self.body.look.side_effect = [calendar(), choice(), calendar("已領取"), calendar("已領取")]
        self.assertEqual(self.claims.sweep(), 1)
        self.assertEqual(self.actions(), ["領取"])

    def test_stop_while_choosing_is_immediate(self):
        self.body.run.ask.side_effect = Stop("已停止")
        self.body.look.side_effect = [calendar(), choice()]
        with self.assertRaises(Stop):
            self.claims.sweep()
        self.assertEqual(self.actions(), ["領取"])

    def test_leaving_the_calendar_does_not_claim_a_different_page(self):
        other = screen(("商店", 180, 24), ("領取", 1200, 560))
        other.close = (1450, 37)
        self.body.look.side_effect = [calendar(), choice()] + [other] * 9
        self.assertEqual(self.claims.sweep(), 0)
        self.assertEqual(self.actions(), ["領取"])

    def test_ordinary_confirmation_is_checked_once_then_waits_for_receipt(self):
        prompt = screen(("確定要領取簽到獎勵嗎？", 780, 310), ("取消", 600, 490), ("確認", 960, 490))
        self.body.look.side_effect = [calendar(), prompt, prompt, prize(), calendar("已領取")]
        self.assertEqual(self.claims.sweep(), 1)
        self.assertEqual(self.actions(), ["領取", "確認", "blank"])

    def test_unclear_confirmation_is_never_accepted(self):
        """玩家正在選的時候跳出來的留給他；沒有人在選的就取消，後面的照樣領。"""
        prompt = screen(("確認選擇這個獎勵嗎？", 780, 310), ("取消", 600, 490), ("確認", 960, 490))
        self.body.look.side_effect = [calendar(), choice(), prompt]
        with self.assertRaises(PlayerDecision):
            self.claims.sweep()
        self.assertEqual(self.actions(), ["領取"])
        self.body.tap.reset_mock()
        self.body.look.side_effect = [calendar(), prompt, calendar()]
        self.assertEqual(self.claims.sweep(), 0)
        self.assertEqual(self.actions(), ["領取", "取消"])
        self.assertIn("已取消", str(self.body.run.say.call_args_list))

    def test_many_receipts_in_a_row_are_all_closed(self):
        self.body.look.side_effect = [screen(("領取", 790, 430)), *[prize()] * 5, screen(("領取", 790, 530)), prize(), prize(), screen(), screen()]
        self.assertEqual(self.claims.sweep(), 2)

    def test_receipt_that_never_closes_only_skips_this_page(self):
        self.body.look.side_effect = [screen(("領取", 790, 430)), *[prize()] * 20]
        self.assertEqual(self.claims.sweep(), 1)
        self.assertLess(len(self.actions()), 8)

    def test_signin_cost_is_never_confirmed(self):
        prompt = screen(("是否消耗160星瓊領取獎勵？", 780, 310), ("取消", 600, 490), ("確認", 960, 490))
        self.body.look.side_effect = [calendar(), prompt, calendar()]
        self.assertEqual(self.claims.sweep(), 0)
        self.assertEqual(self.actions(), ["領取", "取消"])

    def test_terms_after_player_intervention_are_not_dismissed(self):
        terms = screen(("使用者協議", 770, 290), ("同意", 900, 530), ("取消", 535, 530))
        self.body.look.side_effect = [calendar(), choice(), terms]
        with self.assertRaises(PlayerDecision):
            self.claims.sweep()
        self.assertEqual(self.actions(), ["領取"])

    def test_duplicate_receipt_and_unrelated_blank(self):
        self.body.look.side_effect = [screen(("領取", 790, 430)), prize(), prize(), prize(), screen()]
        self.assertEqual(self.claims.sweep(), 1)
        self.body.tap.reset_mock()
        self.body.look.side_effect = [screen(("點選空白處關閉", 780, 660)), screen()]
        self.assertEqual(self.claims.sweep(), 0)
        self.body.tap.assert_not_called()

    def test_delayed_receipt_with_unknown_confirmation_is_not_closed(self):
        overlay = screen(("獲得物品", 780, 160), ("點選空白處關閉", 780, 660),
                         ("其他未辨識確認", 780, 330), ("取消", 600, 490), ("確認", 960, 490))
        self.body.look.side_effect = [screen(("領取", 790, 430)), screen(), overlay, screen()]
        with self.assertRaises(PlayerDecision):
            self.claims.sweep()
        self.assertEqual(self.actions(), ["領取"])

    def test_interrupted_receipt_close_is_rechecked_before_retry(self):
        self.body.look.side_effect = [screen(("領取", 790, 430)), screen(), prize(), prize(), screen()]
        self.body.tap.side_effect = [True, False, True]
        self.assertEqual(self.claims.sweep(), 1)
        self.assertEqual(self.actions(), ["領取", "blank", "blank"])

        overlay = screen(("獲得物品", 780, 160), ("點選空白處關閉", 780, 660),
                         ("其他未辨識確認", 780, 330), ("取消", 600, 490), ("確認", 960, 490))
        self.body.tap.reset_mock()
        self.body.look.side_effect = [screen(("領取", 790, 430)), screen(), prize(), overlay]
        self.body.tap.side_effect = [True, False, True]
        with self.assertRaises(PlayerDecision):
            self.claims.sweep()
        self.assertEqual(self.actions(), ["領取", "blank"])

    def test_signin_receipt_with_unknown_confirmation_is_not_closed(self):
        overlay = screen(("獲得物品", 780, 160), ("點選空白處關閉", 780, 660),
                         ("其他未辨識確認", 780, 330), ("取消", 600, 490), ("確認", 960, 490))
        self.body.look.side_effect = [calendar(), overlay, screen()]
        with self.assertRaises(PlayerDecision):
            self.claims.sweep(6, sign_in=True)
        self.assertEqual(self.actions(), ["領取"])

    def test_signin_interrupted_receipt_close_is_rechecked_before_retry(self):
        self.body.look.side_effect = [calendar(), prize(), prize(), screen()]
        self.body.tap.side_effect = [True, False, True]
        self.assertEqual(self.claims.sweep(6, sign_in=True), 1)
        self.assertEqual(self.actions(), ["領取", "blank", "blank"])
        self.assertEqual(len(self.claims.checkins), 1)

    def test_rows_that_look_like_options_do_not_stop_the_rewards(self):
        """旅情事記有幾個分頁，真畫面上會把一列一列的圖示認成對話選項（263 張有 7 張，「獎勵預覽」「45天7小時」）。有叉叉就是一般頁面，照樣領。"""
        page, after, receipt = screen(("領取", 790, 430)), screen(), prize()
        for view in (page, after):
            view.close, view.options = (1448, 38), [(Text("獎勵預覽", 960, 388, 1100, 412), "go")]
        receipt.options = [(Text("星瓊x20", 960, 388, 1100, 412), "go")]
        self.body.look.side_effect = [page, after, receipt, after]
        self.assertEqual(self.claims.sweep(), 1)
        self.assertEqual(self.actions(), ["領取", "blank"])
        talk = screen(("要把這個給他嗎？", 780, 610))                       # 沒有叉叉、真的有選項：還是停下來
        talk.options = [(Text("給他", 960, 388, 1100, 412), "go")]
        self.body.look.side_effect = [page, talk, talk]
        with self.assertRaises(PlayerDecision):
            self.claims.sweep()

    def test_teal_event_page_is_not_a_tutorial(self):
        page = screen(("旅情事記", 175, 22), ("活動札記", 175, 46), ("獎勵進度", 455, 34), ("前往裝備", 1140, 512))
        page.image[36:70, 757:803] = (0, 240, 220)
        page.close = (1450, 37)
        self.assertTrue(page.lesson)
        self.assertEqual(self.respond.step(page), "page")
        self.body.tap.assert_not_called()
        self.assertFalse(W.starts(W.fold("前往裝備")))
        self.assertFalse(W.starts(W.fold("前往装备")))
        self.assertTrue(W.starts(W.fold("前往試用")))
        lesson = screen(("教學", 780, 200))
        lesson.image[36:70, 757:803] = (0, 240, 220)
        self.assertEqual(self.respond.step(lesson), "tutorial")
        self.assertEqual(self.actions(), ["page_next"])


class ClaimTransitionSafety(Session):
    @staticmethod
    def page(x=990):
        v = screen(("開場好禮", 180, 26), ("領取", x, 520))
        v.close = (1450, 36)
        return v

    def test_background_claim_waits_for_new_clear_position(self):
        for attr in ("dark", "dim", "fighting", "more"):
            for guarded in (True, False):
                with self.subTest(attr=attr, guarded=guarded):
                    old, new = self.page(), self.page(1150)
                    setattr(old, attr, True)
                    self.body.tap.reset_mock()
                    self.body.look.side_effect = [old, new, prize(), prize(), screen()]
                    match = (lambda v: v.title() == new.title()) if guarded else None
                    self.assertEqual(self.claims.sweep(6, on_page=match), 1)
                    self.assertEqual(self.actions(), ["領取", "blank"])
                    self.assertEqual(self.body.tap.call_args_list[0].args[0].x, 1150)

    def test_persistent_transition_never_claims_even_with_matching_page(self):
        for attr in ("dark", "dim", "fighting", "more"):
            for guarded in (True, False):
                with self.subTest(attr=attr, guarded=guarded):
                    old = self.page()
                    setattr(old, attr, True)
                    self.body.tap.reset_mock()
                    self.body.look.reset_mock()
                    self.body.look.side_effect = None
                    self.body.look.return_value = old
                    match = (lambda v: True) if guarded else None
                    if attr in ("fighting", "more"):
                        with self.assertRaisesRegex(Stuck, "尚未確認"):
                            self.claims.sweep(8, on_page=match)
                    else:
                        self.assertEqual(self.claims.sweep(8, on_page=match), 0)
                    self.body.tap.assert_not_called()
                    self.assertEqual(self.body.look.call_count, 4)

    def test_conflicting_frame_at_last_attempt_is_not_no_new_rewards(self):
        old = self.page()
        old.more = True
        self.body.look.return_value = old
        with self.assertRaisesRegex(Stuck, "尚未確認"):
            self.claims.sweep(1)
        self.body.tap.assert_not_called()

    def test_transition_still_checks_late_unknown_confirmation(self):
        old = self.page()
        old.dim = True
        late = screen(("開場好禮", 180, 26), ("取消", 600, 490), ("確認", 960, 490))
        self.body.look.side_effect = [old, late]
        with self.assertRaises(PlayerDecision):
            self.claims.sweep(6, on_page=lambda v: True)
        self.body.tap.assert_not_called()

    def test_stale_receipt_after_claim_is_not_closed_or_counted(self):
        for attr in ("fighting", "more"):
            with self.subTest(attr=attr):
                receipt = prize()
                setattr(receipt, attr, True)
                self.body.tap.reset_mock()
                self.body.look.side_effect = [self.page(), receipt, receipt, screen()]
                with self.assertRaisesRegex(Stuck, "尚未確認"):
                    self.claims.sweep(6)
                self.assertEqual(self.actions(), ["領取"])

    def test_stale_sign_receipt_is_not_counted(self):
        for attr in ("fighting", "more"):
            with self.subTest(attr=attr):
                receipt = prize()
                setattr(receipt, attr, True)
                self.body.tap.reset_mock()
                self.claims.checkins.clear()
                self.body.look.side_effect = [calendar(), receipt]
                self.assertEqual(self.claims.sweep(1, sign_in=True), 0)
                self.assertEqual(self.actions(), ["領取"])
                self.assertTrue(any("未確認" in note for note in self.claims.checkins))

    def test_dim_receipt_from_this_claim_still_closes(self):
        for attr in ("dark", "dim"):
            with self.subTest(attr=attr):
                receipt = prize()
                setattr(receipt, attr, True)
                self.body.tap.reset_mock()
                self.body.look.side_effect = [self.page(), receipt, receipt, screen()]
                self.assertEqual(self.claims.sweep(6), 1)
                self.assertEqual(self.actions(), ["領取", "blank"])


class ClaimModalSafety(Session):
    def popup(self, question="另一個未辨識確認", *extra):
        return screen((question, 780, 310), ("取消", 600, 490), ("確認", 960, 490), *extra)

    def test_existing_modal_does_not_tap_background_claim(self):
        covered = self.popup("其他確認", ("領取", 790, 430))
        self.body.look.side_effect = [covered, screen(), screen()]
        with self.assertRaises(PlayerDecision):
            self.claims.sweep()
        self.body.tap.assert_not_called()

    def test_delayed_modal_does_not_tap_background_claim(self):
        covered = self.popup("其他確認", ("領取", 990, 430))
        self.body.look.side_effect = [screen(("領取", 790, 430)), screen(), covered, screen(), screen()]
        with self.assertRaises(PlayerDecision):
            self.claims.sweep()
        self.assertEqual(self.actions(), ["領取"])

    def test_immediate_receipt_with_confirmation_is_not_answered(self):
        covered = self.popup("是否領取全部獎勵？", ("獲得物品", 780, 160),
                             ("點選空白處關閉", 780, 660))
        self.body.look.side_effect = [screen(("領取", 790, 430)), covered, screen()]
        with self.assertRaises(PlayerDecision):
            self.claims.sweep()
        self.assertEqual(self.actions(), ["領取"])

    def test_interrupted_claim_confirmation_stops(self):
        self.body.look.side_effect = [screen(("領取", 790, 430)), self.popup("是否領取全部獎勵？"), prize(), screen()]
        self.body.tap.side_effect = [True, False, True]
        with self.assertRaises(PlayerDecision):
            self.claims.sweep()
        self.assertEqual(self.actions(), ["領取", "確認"])
        self.assertTrue(self.body.tap.call_args.kwargs.get("strict"))

    def test_interrupted_sign_confirmation_stops(self):
        self.body.look.side_effect = [calendar(), self.popup("確定要領取簽到獎勵嗎？"), prize(), calendar("已領取")]
        self.body.tap.side_effect = [True, False, True]
        with self.assertRaises(PlayerDecision):
            self.claims.sweep()
        self.assertEqual(self.actions(), ["領取", "確認"])
        self.assertTrue(self.body.tap.call_args.kwargs.get("strict"))

    def test_sign_confirmation_followed_by_different_modal_stops(self):
        self.body.look.side_effect = [calendar(), self.popup("確定要領取簽到獎勵嗎？"),
                                     self.popup("其他未辨識確認"), prize(), calendar("已領取")]
        with self.assertRaises(PlayerDecision):
            self.claims.sweep()
        self.assertEqual(self.actions(), ["領取", "確認"])

    def test_delayed_known_claim_prompt_only_confirms_once(self):
        prompt = self.popup("是否領取全部獎勵？")
        self.body.look.side_effect = [screen(("領取", 790, 430)), screen(), prompt, prompt, prize(), screen()]
        self.assertEqual(self.claims.sweep(), 1)
        self.assertEqual(self.actions(), ["領取", "確認", "blank"])
        self.assertTrue(self.body.tap.call_args_list[1].kwargs.get("strict"))

    def test_failed_sign_cancellation_does_not_report_cancelled(self):
        self.body.look.side_effect = [calendar(), self.popup(), prize(), calendar("已領取")]
        self.body.tap.side_effect = [True, False, True]
        with self.assertRaises(PlayerDecision):
            self.claims.sweep()
        self.assertEqual(self.actions(), ["領取", "取消"])

    def test_player_takeover_invalidates_claim_confirmation(self):
        for start, question in ((screen(("領取", 790, 430)), "是否領取全部獎勵？"),
                                (calendar(), "確定要領取簽到獎勵嗎？")):
            with self.subTest(question=question):
                self.body.tap.reset_mock()
                self.body.look.side_effect = None
                frames = iter([start, self.popup(question), prize(), screen()])
                def look():
                    frame = next(frames)
                    if frame is not start:
                        self.body.pauses += 1
                    return frame
                self.body.look.side_effect = look
                with self.assertRaises(PlayerDecision):
                    self.claims.sweep()
                self.assertEqual(self.actions(), ["領取"])

    def test_receipt_after_player_takeover_is_put_away_but_not_counted(self):
        """玩家剛碰過螢幕，這張收據可能是他自己領的：清楚的領獎收據收起來接著領別的，但不算進次數，也不能整個停掉。
        沒有領獎標題、只寫「點選空白處」的提示可能是他打開的，留著不碰。"""
        for start in (screen(("領取", 790, 430)), calendar()):
            for late, taps in ((prize(), ["領取", "blank"]), (screen(("點選空白處關閉", 780, 660)), ["領取"])):
                with self.subTest(title=start.title(), receipt=late.title()):
                    self.body.tap.reset_mock()
                    self.claims.checkins.clear()
                    self.body.pauses = 0
                    frames = iter([start, late, late, screen()] + [screen()] * 5)

                    def look():
                        v = next(frames)
                        if v is late:
                            self.body.pauses = 1
                        return v

                    self.body.look.side_effect = look
                    self.assertEqual(self.claims.sweep(), 0)
                    self.assertEqual(self.actions(), taps)
                    self.assertFalse(any("已領取" in note for note in self.claims.checkins))

    def test_receipt_chain_is_closed_once_the_player_lets_go(self):
        for start in (screen(("領取", 790, 430)), calendar()):
            with self.subTest(title=start.title()):
                self.body.tap.reset_mock()
                self.body.pauses = 0
                self.body.look.side_effect = [start, prize(), prize(), prize()] + [screen()] * 8

                def send(what, **kwargs):
                    if what == "blank" and self.body.pauses == 0:
                        self.body.pauses += 1
                        return False
                    return True

                self.body.tap.side_effect = send
                self.assertLessEqual(self.claims.sweep(), 1)
                self.assertEqual(self.actions()[:3], ["領取", "blank", "blank"])          # 玩家碰了，這一下沒點出去：放開以後重看，再收一次

    def test_signin_receipt_with_row_icon_can_be_closed(self):
        receipt = prize()
        receipt.options = [(Text("星瓊x20", 960, 388, 1100, 412), "go")]
        self.body.look.side_effect = [calendar(), receipt, screen()]
        self.assertEqual(self.claims.sweep(6, sign_in=True), 1)
        self.assertEqual(self.actions(), ["領取", "blank"])

    def test_single_unknown_button_never_allows_background_claim(self):
        for label in ("確認", "取消", "知道了"):
            with self.subTest(label=label):
                overlay = screen(("旅情事記", 180, 26), ("領取", 1120, 610), (label, 780, 490))
                overlay.close = (1448, 38)
                self.body.tap.reset_mock()
                self.body.look.return_value = overlay
                self.body.look.side_effect = None
                with self.assertRaises(PlayerDecision):
                    self.claims.sweep(4, on_page=lambda v: True)
                self.body.tap.assert_not_called()

    def test_late_single_unknown_button_after_claim_leaves_to_player(self):
        for label in ("確認", "取消"):
            with self.subTest(label=label):
                start = screen(("領取", 790, 430))
                late = screen(("領取", 790, 430), (label, 780, 490))
                late.close = (1448, 38)
                self.body.tap.reset_mock()
                self.body.look.side_effect = [start, late, late, late, late, late]
                with self.assertRaises(PlayerDecision):
                    self.claims.sweep(4)
                self.assertEqual(self.actions(), ["領取"])

    def test_normal_start_action_is_not_a_single_confirmation(self):
        start = screen(("開始", 780, 490), ("領取", 1100, 610))
        self.body.look.side_effect = [start, prize(), prize(), screen()]
        self.assertEqual(self.claims.sweep(6), 1)
        self.assertEqual(self.actions(), ["領取", "blank"])

    def test_row_icon_never_overrides_unknown_modal_with_close(self):
        overlay = self.popup("其他未辨識確認", ("領取", 790, 430))
        overlay.close = (1448, 38)
        overlay.options = [(Text("獎勵預覽", 960, 388, 1100, 412), "go")]
        self.body.look.side_effect = [overlay]
        with self.assertRaises(PlayerDecision):
            self.claims.sweep()
        self.body.tap.assert_not_called()

    def test_ambiguous_blank_with_real_choice_is_not_dismissed(self):
        for labels in ((("任意位置領取獎勵", 780, 660),),
                       (("獲得物品", 780, 160), ("任意位置領取獎勵", 780, 660))):
            with self.subTest(labels=labels):
                overlay = screen(*labels)
                overlay.options = [(Text("給他", 960, 388, 1100, 412), "go")]
                self.body.tap.reset_mock()
                self.body.look.side_effect = [screen(("領取", 790, 430)), overlay, overlay]
                with self.assertRaises(PlayerDecision):
                    self.claims.sweep()
                self.assertEqual(self.actions(), ["領取"])

    def test_known_confirmation_with_page_icon_is_still_exact(self):
        prompt = self.popup("是否領取全部獎勵？")
        prompt.close = (1448, 38)
        prompt.options = [(Text("獎勵預覽", 960, 388, 1100, 412), "go")]
        self.body.look.side_effect = [screen(("領取", 790, 430)), prompt, prize(), screen()]
        self.assertEqual(self.claims.sweep(), 1)
        self.assertEqual(self.actions(), ["領取", "確認", "blank"])

    def test_real_choice_without_close_does_not_confirm_or_cancel(self):
        for start, question in ((screen(("領取", 790, 430)), "是否領取全部獎勵？"),
                                (calendar(), "確定要領取簽到獎勵嗎？")):
            with self.subTest(question=question):
                prompt = self.popup(question)
                prompt.options = [(Text("給他", 960, 388, 1100, 412), "go")]
                self.body.tap.reset_mock()
                self.body.look.side_effect = [start, prompt, prize(), screen()]
                with self.assertRaises(PlayerDecision):
                    self.claims.sweep()
                self.assertEqual(self.actions(), ["領取"])

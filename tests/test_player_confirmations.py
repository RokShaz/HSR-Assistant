"""只用自製文字彈窗驗證活動、領獎及重連時的決定權。"""
from unittest.mock import Mock

from test_video_recovery import Session, screen
from bot import words as W
from bot.body import PlayerDecision, Stop, Stuck


def popup(text, yes="確認", cancel=True):
    labels = [(text, 780, 330), (yes, 950, 475)]
    if cancel:
        labels.append(("取消", 600, 475))
    return screen(*labels)


class PlayerConfirmations(Session):
    def test_missing_cancel_does_not_turn_a_cost_into_a_notice(self):
        for event in (True, False):
            self.respond.event = event
            for question in ("是否消耗160星瓊兌換星軌專票？", "是否使用1个燃料恢复开拓力？",
                             "是否扣除古老夢華？", "確認重擲？", "确定要销毁该道具？", "要卸下裝備嗎？"):
                with self.subTest(event=event, text=question), self.assertRaises(Stuck):
                    self.respond.step(popup(question, cancel=False))
        self.body.tap.assert_not_called()

    def test_network_or_lots_of_text_is_no_exception(self):
        for v in (popup("網路連線中斷，是否消耗160星瓊？"), popup("是否銷毀？"), popup("是否卸下裝備？")):
            self.respond.event = True
            self.assertEqual(self.respond.step(v), "refuse")
        v = popup("是否使用燃料？", cancel=False)
        v.texts += screen(*[("說明", 230, 50 + i*28) for i in range(14)]).texts
        with self.assertRaises(Stuck):
            self.respond.step(v)
        self.assertEqual(self.actions(), ["取消"] * 3)

    def test_no_cancel_no_back_or_other_event_after_handover(self):
        self.body.look.side_effect = [popup("確認重擲嗎？", cancel=False)]
        with self.assertRaises(Stuck):
            self.play.page("測試活動", "", lambda: True)
        self.body.tap.assert_not_called()
        self.body.hands.back.assert_not_called()
        self.body.hands.release.assert_called_once()

    def test_terms_and_download_prompt_precede_reconnect(self):
        for name in ("下載前請閱讀使用者協議，網路連線中斷", "隐私政策", "行動網路下載", "協議更新"):
            self.assertEqual(self.respond.step(popup(name, "同意")), "terms")
        self.body.tap.assert_not_called()

    def test_policy_link_on_the_title_screen_is_not_a_question(self):
        title = screen(("點擊進入", 780, 620), ("隱私政策", 700, 700), ("使用者協議", 860, 700))
        self.assertEqual(self.respond.step(title), "enter")
        self.assertEqual(self.actions(), ["點擊進入"])
        asking = screen(("點擊進入", 780, 620), ("請閱讀使用者協議", 780, 330), ("同意", 950, 475))
        self.assertEqual(self.respond.step(asking), "terms")

    def test_polling_for_player_is_read_only(self):
        self.body.look.side_effect = [popup("服務條款", "同意"), popup("兌換成功", cancel=False)]
        def wait(message, done, minutes):
            self.assertFalse(done())
            self.assertTrue(done())
        self.body.run.ask.side_effect = wait
        self.respond.leave_to_player()
        self.body.tap.assert_not_called()

    def test_interrupted_cancel_never_falls_back_to_confirm(self):
        """玩家剛好碰了螢幕，「取消」沒有點出去：下一輪重新看過再按，不停掉工作，也不改按確認。"""
        self.body.tap.side_effect = [False, True]
        for _ in range(2):
            self.assertEqual(self.respond.step(popup("是否消耗160星瓊？")), "refuse")
        self.assertEqual(self.actions(), ["取消", "取消"])
        self.assertEqual(self.body.run.say.call_count, 1)

    def test_other_ways_to_say_no_and_pages_with_a_cross(self):
        for label in ("拒絕", "稍後再說", "暫不"):
            self.body.tap.reset_mock()
            v = popup("是否消耗160星瓊？", cancel=False)
            v.texts += screen((label, 600, 475)).texts
            self.assertEqual(self.respond.step(v), "refuse")
            self.assertEqual(self.actions(), [label])
        self.body.tap.reset_mock()
        v = popup("是否分解這些遺器？", cancel=False)
        v.close = (1448, 38)
        self.assertEqual(self.respond.step(v), "refuse")
        self.assertEqual(self.actions(), [(1448, 38)])

    def test_story_about_destroying_things_is_not_a_prompt(self):
        """劇情會問「是否銷毀」，選項是對話不是彈窗。停下來等玩家的話，主線和支線就卡住了。"""
        v = screen(("我們是否該銷毀這份檔案？", 780, 610), ("把它留著", 1300, 500), ("照你說的做", 1300, 560))
        v.options = [(v.texts[1], "option"), (v.texts[2], "option")]
        self.assertEqual(self.respond.step(v), "choose")
        self.assertEqual(self.actions(), ["把它留著"])
        v.image[:] = 236                     # 中間一大塊亮底的是彈窗，按鈕被擋住也不能當成對話
        with self.assertRaises(PlayerDecision):
            self.respond.step(v)
        page = screen(("規則說明", 180, 30), ("重複的光錐是否疊影由你決定", 780, 400))
        page.close = (1448, 38)
        self.assertEqual(self.respond.step(page), "page")

    def choices(self, question, *labels):
        v = screen((question, 780, 610), *((label, 1300, 500 + 60 * i) for i, label in enumerate(labels)))
        v.options = [(t, "option") for t in v.texts[1:]]
        return v

    def test_choices_that_use_things_up_are_never_picked(self):

        for question, labels, wanted in (("是否銷毀這些遺器？", ("銷毀", "取消"), "取消"), ("是否銷毀這些遺器？", ("是", "再想想"), "再想想"),
                                         ("是否消耗160星瓊？", ("是的", "算了"), "算了"), ("需要什麼嗎？", ("購買補給", "分解遺器", "沒事"), "沒事")):
            self.body.tap.reset_mock()
            for _ in range(3):                # 問幾次都一樣，不會因為選過就換成另一個
                self.assertEqual(self.respond.step(self.choices(question, *labels)), "choose")
            self.assertEqual(self.actions(), [wanted] * 3)

    def test_only_costly_choices_are_left_to_the_player(self):
        for question, labels in (("是否銷毀這些遺器？", ("銷毀", "全部銷毀")), ("是否使用燃料？", ("是", "確定")), ("要換什麼？", ("購買", "兌換")),
                                 ("是否卸下裝備？", ("好的", "不要"))):          # 「好的」也可能是彈窗的按鈕，分不出來就不選
            with self.assertRaises(PlayerDecision):
                self.respond.step(self.choices(question, *labels))
        self.body.tap.assert_not_called()

    def test_only_thing_to_say_in_a_story_is_not_a_decision(self):
        """劇情剛好講到「分解」「銷毀」，而且只有一句「好的」可以回：停下來的話主線就卡住了。有問「是否」的還是留給玩家。"""
        for said, label in (("這台機器會把星核分解成能量。", "好的"), ("證據已經銷毀了。", "知道了"), ("他們把研究資料都銷毀了。", "繼續")):
            self.body.tap.reset_mock()
            self.assertIn(self.respond.step(self.choices(said, label)), ("choose", "confirm"))
            self.assertEqual(self.actions(), [label])
        self.body.tap.reset_mock()
        for label in ("好的", "是", "銷毀"):
            with self.assertRaises(PlayerDecision):
                self.respond.step(self.choices("是否銷毀這些遺器？", label))
        self.body.tap.assert_not_called()

    def test_ordinary_story_choices_still_go_on(self):
        for labels in (("是", "不是"), ("好的", "我再想想"), ("確定", "等一下"), ("繼續", "休息一下")):
            self.body.tap.reset_mock()
            self.assertIn(self.respond.step(self.choices("你準備好了嗎？", *labels)), ("choose", "confirm"))
            self.assertEqual(self.actions(), [labels[0]])

    def test_single_cost_question_never_confirms_without_whether(self):
        for question, reply in (("要銷毀這些遺器嗎？", "好的"), ("确定要销毁这个道具吗？", "确定"),
                                ("確認支付160星瓊？", "確認"), ("确定消耗160星琼吗？", "好的"),
                                ("要使用1份燃料嗎？", "好的"), ("要使用燃料吗？", "是"),
                                ("以160星瓊購入？", "好的"), ("分解遺器？", "繼續")):
            with self.subTest(question=question), self.assertRaises(PlayerDecision):
                self.respond.step(self.choices(question, reply))
        self.body.tap.assert_not_called()

    def test_resource_question_only_allows_an_explicit_refusal(self):
        for question, accept, decline in (("是否使用燃料？", "使用", "取消"),
                                          ("是否消耗160星琼？", "好吧", "不要"),
                                          ("是否消耗160星瓊？", "是的，我確定", "我再想想"),
                                          ("是否要用160星瓊換取星軌專票？", "是", "否"),
                                          ("是否要购买这个礼包？", "是", "否"),
                                          ("是否花費1000信用點？", "是", "否"),
                                          ("是否消耗40開拓力？", "是", "否"),
                                          ("是否使用1個沉浸器？", "是", "否"),
                                          ("是否丟棄這個道具？", "是", "否"),
                                          ("是否删除这个道具？", "是", "否"),
                                          ("需要什麼嗎？", "用燃料", "不用了"),
                                          ("當前要做什麼？", "用160星瓊換取星軌專票", "取消")):
            with self.subTest(question=question):
                self.body.tap.reset_mock()
                self.respond.step(self.choices(question, accept, decline))
                self.assertEqual(self.actions(), [decline])

    def test_story_questions_do_not_stop_the_main_quest(self):
        """劇情也會問要不要刪掉、買下什麼，沒有寫出是哪種資源或道具。停下來等人的話，沒有人在旁邊主線就到這裡為止了。"""
        for question, labels, wanted in (("你真的要刪除這段記憶嗎？", ("當然", "我還沒想好"), "我還沒想好"),
                                         ("你真的要刪除這段記憶嗎？", ("是的", "沒問題"), "是的"),
                                         ("要不要購買門票？", ("購買", "下次吧"), "下次吧"),
                                         ("列車的燃料還夠嗎？", ("應該夠", "得問問帕姆"), "應該夠"),
                                         ("能借我一點信用點嗎？", ("拿去吧", "我也沒有"), "拿去吧"),
                                         ("我們把硬碟銷毀了。", ("銷毀得好",), "銷毀得好")):
            with self.subTest(question=question, labels=labels):
                self.body.tap.reset_mock()
                self.respond.chosen.clear()
                self.assertIn(self.respond.step(self.choices(question, *labels)), ("choose", "confirm"))
                self.assertEqual(self.actions(), [wanted])

    def test_popup_in_front_of_a_dialogue_is_still_answered(self):
        """彈窗後面看得到對話選項：按的是彈窗的按鈕，不能去選後面的對話。"""
        v = self.choices("你準備好了嗎？", "再等等", "出發")
        v.texts += screen(("是否跳過這段劇情？", 780, 300), ("取消", 600, 475), ("確認", 950, 475)).texts
        self.respond.skip_story = True
        self.assertEqual(self.respond.step(v), "confirm")
        self.assertEqual(self.actions(), ["確認"])

    def test_strengthening_page_may_mention_credits(self):
        """強化的彈窗後面本來就寫著「信用點」，不能因為這樣就按取消。"""
        self.assertFalse(W.COSTLY.match(W.fold("是否將行跡升級？消耗信用點40000")))
        self.assertFalse(W.RESTRICTED.match(W.fold("刪除已讀全部領取獲得物品確認")))          # 信箱

    def test_ambiguous_refusal_or_unknown_answer_is_not_a_safe_choice(self):
        for options in (("照你說的做", "再來一次"), ("好吧", "不要取消"), ("算了吧，買下", "立即使用")):
            with self.subTest(options=options), self.assertRaises(PlayerDecision):
                self.respond.step(self.choices("要花費160星瓊嗎？", *options))
        self.body.tap.assert_not_called()

    def test_covered_buttons_or_cancel_text_elsewhere_are_not_consent(self):
        for v in (screen(("是否使用燃料？", 720, 320)),
                  screen(("取消", 150, 45), ("確認購買", 780, 320), ("確定", 940, 466))):
            with self.assertRaises(PlayerDecision):
                self.respond.step(v)
        self.body.tap.assert_not_called()

    def test_list_behind_popup_does_not_offer_an_alternate_path(self):
        self.play.home = Mock(return_value=True)
        self.play._button = Mock()
        self.body.look.side_effect = [popup("確認消耗燃料？"), Stop()]
        with self.assertRaises(Stop):
            self.play._loop("測試活動", "", lambda: True, lambda: 100, 1)
        self.play._button.assert_not_called()
        self.assertEqual(self.actions(), ["取消"])

    def test_interrupted_claim_does_not_use_the_next_screen(self):
        """沒有點出去的那一下，後面跳出來的視窗不是它造成的，不能順手確認。"""
        self.body.tap.return_value = False
        self.body.look.side_effect = [screen(("領取", 770, 430)), popup("是否繼續？")]
        with self.assertRaises(PlayerDecision):
            self.claims.sweep()
        self.assertEqual(self.actions(), ["領取"])

    def test_touching_the_screen_once_does_not_end_the_claims(self):
        page, prize = screen(("領取", 770, 430)), screen(("獲得物品", 780, 150))
        self.body.tap.side_effect = [False, True, True]
        self.body.look.side_effect = [page, page, prize, prize, screen()]
        self.assertEqual(self.claims.sweep(), 1)
        self.assertEqual(self.actions(), ["領取", "領取", "blank"])

    def test_one_refused_prompt_does_not_hide_the_other_claims(self):
        page, prize = screen(("領取", 770, 430), ("領取", 770, 530)), screen(("獲得物品", 780, 150))
        self.body.look.side_effect = [page, popup("是否消耗60星瓊？"), page, prize, prize, screen()]
        self.assertEqual(self.claims.sweep(), 1)
        self.assertEqual(self.actions(), ["領取", "取消", "領取", "blank"])
        self.assertEqual([c.args[0].y for c in self.body.tap.call_args_list[:3]], [430, 475, 530])

    def test_claim_cannot_accept_terms_or_metered_download(self):
        for name in ("服務條款", "請用行動網路下載", "請閱讀隱私權政策"):
            self.body.tap.reset_mock()
            self.body.look.side_effect = [screen(("領取", 770, 430)), popup(name), screen()]
            with self.assertRaises(Stuck):
                self.claims.sweep()
            self.assertEqual(self.actions(), ["領取"])

    def test_claim_does_not_advance_to_the_next_page_when_player_is_needed(self):
        self.claims.achievements = self.claims.sweep
        self.claims.journey, self.respond.home = Mock(), Mock()
        self.body.look.side_effect = [screen(("領取", 770, 430)), popup("確認支付60星瓊？", cancel=False)]
        with self.assertRaises(Stuck):
            self.claims.all(["achieve", "journey"])
        self.claims.journey.assert_not_called()
        self.respond.home.assert_not_called()
        self.assertEqual(self.actions(), ["領取"])

    def test_claim_cancels_reroll_and_regular_claim_can_still_confirm(self):
        self.body.look.side_effect = [screen(("領取", 770, 430)), popup("要重擲嗎？"), screen()]
        self.assertEqual(self.claims.sweep(), 0)
        self.body.look.side_effect = [screen(("領取", 770, 430)), popup("是否領取全部獎勵？"), screen()]
        self.assertEqual(self.claims.sweep(), 0)
        self.assertEqual(self.actions(), ["領取", "取消", "領取", "確認"])

    def test_explicit_confirm_cannot_bypass_check(self):
        for text in ("確認消耗星瓊？", "請閱讀用戶協議", "是否卸下光錐？"):
            with self.assertRaises(Stuck):
                self.body.confirm(popup(text))
        self.body.tap.assert_not_called()

    def test_event_cost_is_held_even_when_it_buys_a_reward(self):
        self.respond.event = True
        for text in ("消耗活動代幣換取星瓊x20", "是否花費1000信用點？", "是否消耗40開拓力？",
                     "是否使用3個道具？", "是否支付20枚金幣？", "确认消耗活动代币？"):
            with self.subTest(text=text):
                self.assertEqual(self.respond.step(popup(text)), "refuse")
                self.assertEqual(self.actions()[-1], "取消")
                with self.assertRaises(PlayerDecision):
                    self.respond.step(popup(text, cancel=False))

    def test_ordinary_notices_reconnect_and_rewards(self):
        self.assertEqual(self.respond.step(popup("兌換成功，請前往信箱領取獎勵", cancel=False)), "confirm")
        self.assertEqual(self.respond.step(popup("網路異常，是否重試？", "重試")), "reconnect")
        self.respond.event = True
        for text in ("免費領取活動代幣", "完成後可獲得星瓊，是否開始挑戰？"):
            self.assertEqual(self.respond.step(popup(text)), "confirm")
        self.assertEqual(self.actions(), ["確認", "重試", "確認", "確認"])

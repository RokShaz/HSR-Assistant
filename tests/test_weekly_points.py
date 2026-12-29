import unittest
from unittest.mock import Mock, call, patch

from test_video_recovery import Session, screen
from bot.body import PlayerDecision, Stuck
from bot import shapes
from bot.weekly import Weekly
from core import Job, Problem
from phone_engine import PhoneEngine


def worlds(points="0/18000", locked=False):
    labels = [("星際和平指南", 199, 24), ("曠宇紛爭", 191, 47), ("貨幣戰爭", 331, 211), ("44天23小時", 1220, 228), ("入畫奇航", 1244, 259), ("差分宇宙", 330, 312),
              ("獎勵預覽", 936, 465), ("剩餘時間", 299, 602), ("2天21小時", 478, 603), ("前往參與", 1182, 618), ("週期積分", 299, 631)]
    if points:
        labels.append((points, 499, 631))
    return screen(*labels, *([("未解鎖", 734, 386)] if locked else []))


class Guide(Session):
    def setUp(self):
        super().setUp()
        self.weekly = Weekly(self.claims.chores, self.play)
        self.claims.chores.guide = Mock(side_effect=lambda tab: self.body.look())
        self.body.until = lambda test, seconds=0, pause=0: test(self.body.look())

    def test_reads_the_points_on_the_guide_page(self):
        for text, want in (("0/18000", (0, 18000)), ("12000/18000", (12000, 18000)), ("18000/18000", (18000, 18000))):
            self.body.look.side_effect = None
            self.body.look.return_value = worlds(text)
            self.weekly.look()
            self.assertEqual(self.weekly.points, want)
        self.assertTrue(self.weekly.full)
        self.assertEqual(self.actions(), ["貨幣戰爭"] * 3)

    def test_a_quest_enters_from_the_person_not_from_the_locked_guide(self):
        """支線「真珠的委託」的「試用貨幣戰爭新系統」：指南那裡還鎖著，要從真珠旁邊的「貨幣戰爭」進去。"""
        from bot.ocr import Text
        place, home = screen(), screen(("貨幣戰爭", 152, 67), ("開始「貨幣戰爭」", 1218, 648))
        place.map = object()
        door = Text("貨幣戰爭", 978, 200, 1075, 224)
        self.play.quests.prompts = Mock(return_value=[Text("真珠", 978, 160, 1020, 184), door])
        entered = []

        def match(title, how, minutes, enter):
            self.body.look.side_effect = [place, home]
            entered.append((minutes, enter()))
            self.play.quests.untrack()                             # 打的時候不能把任務取消追蹤
            return self.result
        self.play.match, self.claims.chores.home, self.claims.chores.guide = match, Mock(), Mock()
        untrack = self.play.quests.untrack
        for self.result, want in (((True, ""), ""), ((False, "這次先玩到這裡（30 分鐘）"), "這次先玩到這裡（30 分鐘）"), ((False, ""), "這次沒有打完，進度存著")):
            self.assertEqual(self.weekly.visit(30), want)
        self.assertEqual(entered, [(30, True)] * 3)
        self.body.hands.interact.assert_called_with(door, self.body)
        self.claims.chores.guide.assert_not_called()
        self.assertEqual(self.claims.chores.home.call_count, 3)    # 打完沒打完都回大世界
        untrack.assert_not_called()

    def test_season_notes_over_the_home_page_are_closed_first(self):

        notes = screen(("「貨幣戰爭·入畫奇航」賽季更新說明", 580, 136), ("詳情", 1085, 137), ("還有全新裝備、投資環境與策略等待你選擇", 699, 329))
        home = screen(("貨幣戰爭", 152, 67), ("開始「貨幣戰爭」", 1218, 648))
        with patch.object(Weekly, "_season_close", staticmethod(lambda view: (1196, 139) if view is notes else None)):
            for enter in (self.weekly.enter, lambda: self.weekly._arrive(20), lambda: self.weekly._arrive(20, Weekly._home)):
                self.body.look.side_effect = [worlds()] * 3 * (enter == self.weekly.enter) + [notes, home]
                self.body.tap.reset_mock()
                self.assertTrue(enter())
                self.assertEqual(self.actions()[-1], (1196, 139))
            self.body.look.side_effect = [notes] * 3                               # 關不掉：不會一直按
            self.assertIsNone(self.weekly._arrive(20))

    def test_a_quest_without_an_entrance_beside_us_goes_through_the_guide(self):
        place = screen()
        place.map = object()
        self.play.quests.prompts = Mock(return_value=[])
        self.weekly.enter, self.claims.chores.home = Mock(return_value=True), Mock()
        self.play.match = lambda title, how, minutes, enter: (enter(), "")
        self.body.look.return_value = place
        self.assertEqual(self.weekly.visit(30), "")
        self.weekly.enter.assert_called_once_with()

    def test_reported_worlds_title_aliases_preserve_mode_evidence(self):
        for label in ("喷宇紛爭", "喷宇紛事"):
            page = worlds()
            page.texts[1:2] = screen((label, 191, 47)).texts
            self.assertIsNotNone(Weekly._door(page))
            self.assertEqual(Weekly._points(page), (0, 18000))
            page.texts += screen(("差分宇宙", 1244, 259)).texts
            self.assertIsNone(Weekly._door(page))
            self.assertIsNone(Weekly._points(page))

    def test_locked_mode_names_the_quest(self):
        self.body.look.return_value = worlds(locked=True)
        with self.assertRaisesRegex(Stuck, "真珠的委託"):
            self.weekly.look()
        self.assertEqual(self.actions(), ["貨幣戰爭"])

    def test_unreadable_points_are_not_full(self):
        self.weekly.points = (18000, 18000)
        self.body.look.return_value = worlds(points="")
        self.weekly.look()
        self.assertIsNone(self.weekly.points)
        self.assertFalse(self.weekly.full)

    def test_lock_belongs_to_the_selected_mode(self):
        page = worlds()
        page.texts += screen(("未解鎖", 450, 312)).texts
        self.body.look.return_value = page
        self.assertIs(self.weekly.look(), page)
        self.assertEqual(self.weekly.points, (0, 18000))

    def test_only_the_period_score_counts(self):
        for value in ("4000/4000", "0/0000", "018000/180000"):
            with self.subTest(value=value):
                page = worlds()
                page.texts[:0] = screen((value, 499, 445)).texts
                self.assertEqual(Weekly._points(page), (0, 18000))
        for value in ("0/0000", "018000/180000", "19000/18000", "0/180001"):
            with self.subTest(value=value):
                self.assertIsNone(Weekly._points(worlds(value)))
        page = worlds("0/18000")
        page.texts += screen(("18000/18000", 540, 631)).texts
        self.assertIsNone(Weekly._points(page))

    def test_joined_score_and_home_points(self):
        page = worlds("")
        page.texts[-1:] = screen(("周期积分 12000/18000", 405, 631)).texts
        self.assertEqual(Weekly._points(page), (12000, 18000))
        home = screen(("開始貨幣戰爭", 1150, 648), ("積分", 100, 640), ("80/18000", 150, 665))
        self.assertEqual(Weekly._points(home), (80, 18000))

    def test_fading_guide_tab_cannot_supply_card_door_or_points(self):
        # 影片 1124.5、1299.1 秒，頁名已換，內容還沒消失。
        page = worlds(locked=True)
        page.texts[1:2] = screen(("逐光撿金", 191, 49)).texts
        self.assertIsNone(Weekly._card(page))
        self.assertIsNone(Weekly._door(page))
        self.assertIsNone(Weekly._points(page))
        self.assertIsNone(Weekly._door(screen(("行動摘要", 191, 49), ("前往", 1237, 230))))

    def test_stale_guide_in_combat_or_dialogue_never_supplies_action_or_score(self):
        for flag in ("fighting", "more"):
            page = worlds("18000/18000")
            setattr(page, flag, True)
            for classify in (Weekly._card, Weekly._door, Weekly._points):
                with self.subTest(flag=flag, classify=classify.__name__):
                    self.assertIsNone(classify(page))

    def test_stale_guide_cannot_tap_or_replace_confirmed_points(self):
        for flag in ("fighting", "more"):
            with self.subTest(flag=flag):
                clean, stale = worlds("12000/18000"), worlds("18000/18000")
                setattr(stale, flag, True)
                self.body.tap.reset_mock()
                self.body.look.side_effect = [clean, clean, stale, stale]
                self.weekly.points = (12000, 18000)
                with self.assertRaises(Stuck):
                    self.weekly.enter()
                self.assertEqual(self.actions(), ["貨幣戰爭"])
                self.assertIsNone(self.weekly.points)

    def test_wrong_mode_card_stays_visible_but_cannot_supply_door_or_score(self):
        for title in (None, "差分宇宙"):
            with self.subTest(title=title):
                page = worlds("18000/18000")
                page.texts = [t for t in page.texts if t.text != "入畫奇航"]
                if title:
                    page.texts += screen((title, 1244, 259)).texts
                self.assertIsNotNone(Weekly._card(page))
                self.assertIsNone(Weekly._door(page))
                self.assertIsNone(Weekly._points(page))
                self.body.tap.reset_mock()
                self.body.look.return_value = page
                with self.assertRaises(Stuck):
                    self.weekly.enter()
                self.assertEqual(self.actions(), ["貨幣戰爭"])
                self.assertIsNone(self.weekly.points)

    def test_delayed_correct_mode_supplies_only_the_fresh_door(self):
        wrong = worlds("18000/18000")
        wrong.texts = [t for t in wrong.texts if t.text != "入畫奇航"]
        wrong.texts += screen(("差分宇宙", 1244, 259)).texts
        correct = worlds("12000/18000")
        home = screen(("開始貨幣戰爭", 1150, 648))
        self.body.look.side_effect = [wrong, wrong, wrong, correct, home]
        self.assertTrue(self.weekly.enter())
        self.body.tap.assert_called_with(Weekly._door(correct), strict=True)
        self.assertEqual(self.weekly.points, (12000, 18000))

    def test_known_season_or_mode_title_and_no_competing_content(self):
        page = worlds()
        page.texts = [t for t in page.texts if t.text != "入畫奇航"]
        page.texts += screen(("貨幣戰爭", 1244, 259)).texts
        self.assertIsNotNone(Weekly._door(page))
        page.texts += screen(("差分宇宙", 1050, 200)).texts
        self.assertIsNone(Weekly._door(page))
        self.assertIsNone(Weekly._points(page))

    def test_ambiguous_entry_action_does_not_supply_a_door(self):
        page = worlds()
        page.texts += screen(("前往參與", 1300, 640)).texts
        self.assertIsNone(Weekly._door(page))

    def test_generic_continuation_and_results_are_not_war_home(self):
        for labels in ((("繼續進度", 1150, 648),),
                       (("差分宇宙", 160, 36), ("繼續挑戰", 1150, 648)),
                       (("貨幣戰爭", 160, 36), ("挑戰成功", 780, 105),
                        ("金幣收入總覽", 480, 386), ("繼續挑戰", 780, 655))):
            with self.subTest(labels=labels):
                page = screen(*labels, ("積分18000/18000", 100, 640))
                self.assertFalse(Weekly._home(page))
                self.assertIsNone(Weekly._points(page))

    def test_resume_home_with_matching_title_still_reads_points(self):
        page = screen(("貨幣戰爭", 160, 36), ("繼續進度", 1150, 648),
                      ("積分12000/18000", 100, 640))
        self.assertTrue(Weekly._home(page))
        self.assertEqual(Weekly._points(page), (12000, 18000))

    def test_the_recorded_home_page_resumes_a_saved_match(self):

        top = (("更新內容", 1343, 35), ("貨幣戰爭", 152, 67), ("入畫奇航", 193, 99), ("下次擴充時間44天23小時", 228, 137))
        for go in ("開始「貨幣戰爭」", "繼續進度"):
            with self.subTest(go=go):
                self.assertEqual(Weekly._home(screen(*top, (go, 1218, 648))).text, go)


    def test_no_wrong_row_or_payment_overlay(self):
        page = worlds()
        page.texts[:0] = screen(("前往", 1195, 250)).texts
        self.assertEqual(Weekly._door(page).text, "前往參與")
        page.texts += screen(("儲值", 760, 300)).texts
        self.assertIsNone(Weekly._card(page))
        self.assertIsNone(Weekly._door(page))

    def test_guarded_guide_does_not_accept_background_card_door_or_score(self):
        for label in ("需要為這個禮包付費嗎？", "是否消耗活動幣", "使用160星瓊", "是否同意？", "要花160星瓊嗎？"):
            with self.subTest(label=label):
                page = worlds("18000/18000")
                page.texts += screen((label, 780, 330)).texts
                self.body.look.return_value = page
                self.assertIsNone(Weekly._card(page))
                self.assertIsNone(Weekly._door(page))
                self.assertIsNone(Weekly._points(page))
                with self.assertRaises(PlayerDecision):
                    self.weekly.look()
                self.assertIsNone(self.weekly.points)
                self.body.tap.assert_not_called()

    def test_new_prompt_after_selecting_card_stops_before_door(self):
        guide = worlds("18000/18000")
        covered = worlds("18000/18000")
        covered.texts += screen(("是否消耗活動幣", 780, 330)).texts
        self.body.look.side_effect = [guide, guide, covered]
        with self.assertRaises(PlayerDecision):
            self.weekly.enter()
        self.assertEqual(self.actions(), ["貨幣戰爭"])
        self.assertIsNone(self.weekly.points)

    def test_new_prompt_while_entering_home_cannot_supply_score(self):
        guide = worlds("0/18000")
        covered = screen(("開始貨幣戰爭", 1150, 648), ("積分18000/18000", 100, 640), ("是否同意？", 780, 330))
        self.assertFalse(Weekly._home(covered))
        self.assertIsNone(Weekly._points(covered))
        self.body.look.side_effect = [guide, guide, guide, covered]
        with self.assertRaises(PlayerDecision):
            self.weekly.enter()
        self.assertEqual(self.actions(), ["貨幣戰爭", "前往參與"])
        self.assertEqual(self.weekly.points, (0, 18000))

    def test_unknown_modal_blocks_background_guide_card_and_score(self):
        for labels in ((("確認", 780, 490),),
                       (("取消", 600, 490), ("確認", 960, 490))):
            with self.subTest(labels=labels):
                covered = worlds("18000/18000")
                covered.texts += screen(("未知問句", 780, 320), *labels).texts
                self.body.look.return_value = covered
                self.body.tap.reset_mock()
                self.assertIsNone(Weekly._card(covered))
                self.assertIsNone(Weekly._door(covered))
                self.assertIsNone(Weekly._points(covered))
                with self.assertRaises(PlayerDecision):
                    self.weekly.look()
                self.assertIsNone(self.weekly.points)
                self.body.tap.assert_not_called()

    def test_central_question_without_buttons_blocks_guide_action_or_score(self):
        page = worlds("18000/18000")
        page.texts += screen(("是否要繼續？", 780, 320)).texts
        for classify in (Weekly._card, Weekly._door, Weekly._points):
            with self.subTest(classify=classify.__name__):
                self.assertIsNone(classify(page))
        self.body.look.return_value = page
        with self.assertRaises(PlayerDecision):
            self.weekly.look()
        self.body.tap.assert_not_called()
        self.assertIsNone(self.weekly.points)

    def test_unknown_modal_after_card_never_taps_door(self):
        guide, covered = worlds(), worlds("18000/18000")
        covered.texts += screen(("未知問句", 780, 320), ("取消", 600, 490), ("確認", 960, 490)).texts
        self.body.look.side_effect = [guide, guide, covered]
        with self.assertRaises(PlayerDecision):
            self.weekly.enter()
        self.assertEqual(self.actions(), ["貨幣戰爭"])
        self.assertIsNone(self.weekly.points)

    def test_unknown_modal_on_home_cannot_replace_confirmed_points(self):
        guide = worlds("0/18000")
        covered = screen(("開始貨幣戰爭", 1150, 648), ("積分18000/18000", 100, 640),
                         ("未知問句", 780, 320), ("取消", 600, 490), ("確認", 960, 490))
        self.assertFalse(Weekly._home(covered))
        self.assertIsNone(Weekly._points(covered))
        self.body.look.side_effect = [guide, guide, guide, covered]
        with self.assertRaises(PlayerDecision):
            self.weekly.enter()
        self.assertEqual(self.actions(), ["貨幣戰爭", "前往參與"])
        self.assertEqual(self.weekly.points, (0, 18000))

    @staticmethod
    def season(label="「貨幣戰爭·入畫奇航」賽季更新說明", widths=(416,), width=1560):
        middle = width // 2
        page = screen((label, middle-200, 137), ("開始貨幣戰爭", width-410, 648),
                      ("積分18000/18000", 100, 640), width=width)
        page.layout.zoom = 1
        # 數學形狀，不使用真遊戲圖片。
        cross = (shapes.draw("close", 30, 30) * 230 + 20).astype("uint8")
        for offset in widths:
            x = middle + offset
            page.image[122:156, x-17:x+17] = cross[:, :, None]
        return page

    def test_season_notes_close_then_confirm_home_from_fresh_frame(self):
        for width, label in ((1560, "「貨幣戰爭·入畫奇航」賽季更新說明"),
                             (1280, "赛季更新说明")):
            with self.subTest(width=width):
                guide, covered = worlds(), self.season(label, width=width)
                home = screen(("開始貨幣戰爭", 1150, 648), ("積分80/18000", 100, 640))
                self.body.tap.reset_mock()
                self.body.look.side_effect = [guide, guide, guide, covered, home]
                self.assertIsNone(Weekly._home(covered))
                self.assertIsNone(Weekly._points(covered))
                self.assertTrue(self.weekly.enter())
                self.assertEqual(self.actions(), ["貨幣戰爭", "前往參與", (width//2+416, 139)])
                self.assertEqual(self.weekly.points, (80, 18000))
                self.assertTrue(self.body.tap.call_args.kwargs["strict"])

    def test_season_notes_missing_or_ambiguous_cross_never_uses_background(self):
        for offsets in ((), (370, 432)):
            guide, covered = worlds(), self.season(widths=offsets)
            self.body.tap.reset_mock()
            self.body.look.side_effect = [guide, guide, guide, covered]
            with self.assertRaises(Stuck):
                self.weekly.enter()
            self.assertEqual(self.actions(), ["貨幣戰爭", "前往參與"])
            self.assertEqual(self.weekly.points, (0, 18000))

    def test_season_notes_payment_or_unknown_confirmation_stops_before_close(self):
        for label in ("是否消耗活動幣", "確認", "獲得物品"):
            guide, covered = worlds(), self.season()
            covered.texts += screen((label, 780, 200 if label == "獲得物品" else 400)).texts
            self.body.tap.reset_mock()
            self.body.look.side_effect = [guide, guide, guide, covered]
            with self.assertRaises(PlayerDecision):
                self.weekly.enter()
            self.assertEqual(self.actions(), ["貨幣戰爭", "前往參與"])

    def test_season_notes_wrong_place_loading_or_other_window_has_no_close(self):
        for covered in (self.season(widths=(205,)), self.season("其他更新說明"),
                        self.season()):
            if covered.texts[0].text == "「貨幣戰爭·入畫奇航」賽季更新說明" and covered.image[:, 1100:].any():
                covered.dim = True
            self.assertIsNone(Weekly._season_close(covered))
        # 未知視窗不得因一般叉叉被自動關掉。
        known = self.season()
        known.close = (1512, 38)
        self.assertIsNone(Weekly._season_close(known))

    def test_season_notes_repeated_frames_are_bounded_and_recheck_new_prompt(self):
        guide, covered = worlds(), self.season()
        self.body.look.side_effect = [guide, guide, guide, covered, covered, covered]
        with self.assertRaises(Stuck):
            self.weekly.enter()
        self.assertEqual(self.actions(), ["貨幣戰爭", "前往參與", (1196, 139), (1196, 139)])
        unknown = screen(("未知問句", 780, 320), ("確認", 780, 500))
        self.body.tap.reset_mock()
        self.body.look.side_effect = [guide, guide, guide, covered, unknown]
        with self.assertRaises(PlayerDecision):
            self.weekly.enter()
        self.assertEqual(self.actions(), ["貨幣戰爭", "前往參與", (1196, 139)])

    def test_unknown_modal_on_home_never_taps_points(self):
        self.weekly.enter = Mock(return_value=True)
        covered = screen(("開始貨幣戰爭", 1150, 648), ("積分", 100, 640),
                         ("未知問句", 780, 320), ("確認", 780, 490))
        self.body.look.return_value = covered
        with self.assertRaises(PlayerDecision):
            self.weekly._claim()
        self.body.tap.assert_not_called()


    def test_return_does_not_accept_world_behind_unknown_modal(self):
        covered = screen(("未知問句", 780, 320), ("取消", 600, 490), ("確認", 960, 490))
        covered.map = object()
        self.body.look.return_value = covered
        with self.assertRaises(PlayerDecision):
            self.weekly._return_from_claim()
        self.body.tap.assert_not_called()

    def test_reward_overlay_never_supplies_guide_or_home_score(self):
        for overlay in ((("獲得物品", 780, 170), ("點選空白處關閉", 780, 650)),
                        (("請選擇獎勵", 780, 100),)):
            with self.subTest(overlay=overlay):
                guide = worlds("18000/18000")
                guide.texts += screen(*overlay).texts
                home = screen(("開始貨幣戰爭", 1150, 648), ("積分18000/18000", 100, 640), *overlay)
                self.body.look.return_value = guide
                self.body.tap.reset_mock()
                self.assertIsNone(Weekly._card(guide))
                self.assertIsNone(Weekly._door(guide))
                self.assertIsNone(Weekly._points(guide))
                self.assertFalse(Weekly._home(home))
                self.assertIsNone(Weekly._points(home))
                with self.assertRaises(PlayerDecision):
                    self.weekly.look()
                self.assertIsNone(self.weekly.points)
                self.body.tap.assert_not_called()

    def test_return_never_accepts_map_under_reward_overlay(self):
        for overlay in ((("獲得物品", 780, 170), ("點選空白處關閉", 780, 650)),
                        (("請選擇獎勵", 780, 100),)):
            with self.subTest(overlay=overlay):
                covered = screen(*overlay)
                covered.map = object()
                self.body.look.return_value = covered
                self.weekly.receipt_pending = False
                with self.assertRaises(PlayerDecision):
                    self.weekly._return_from_claim()
                self.body.tap.assert_not_called()


class Week(unittest.TestCase):
    def setUp(self):
        self.engine = e = PhoneEngine.__new__(PhoneEngine)
        e.state, e.save_state, e._week = {}, Mock(), lambda: "2026-51"
        e._guard = lambda job, work, *about: work()
        self.pilot = Mock()

    def war(self, outcome=None, task="all"):
        self.pilot.wars = Mock(return_value=outcome)
        job = Job(task, "", ["準備遊戲", "貨幣戰爭"])
        return self.engine._war(job, self.pilot), job

    def test_full_week_is_not_played_again_until_the_next_one(self):
        skipped, job = self.war((1, True, ""))
        self.assertIsNone(skipped)
        self.assertIn("滿了", job.hints[-1])
        self.assertIn("已經滿了", self.war()[0])
        self.pilot.wars.assert_not_called()
        self.assertIsNone(self.war((0, True, ""), task="currencywars")[0])          # 自己按的照樣去看
        self.engine._week = lambda: "2026-52"
        self.assertIsNone(self.war((1, False, "時間到了"))[0])

    def test_changed_score_cap_or_decrease_never_starts_another_match(self):
        # 一場後上限突然改變或分數倒退，不能信任下一個週期積分值。
        for before, after in (((12000, 18000), (2000, 18000)),
                              ((12000, 18000), (14000, 20000)),
                              ((12000, 18000), (12000, 12000))):
            with self.subTest(before=before, after=after):
                weekly = Weekly(Mock(body=Mock()), Mock())
                values = iter([before, after, after, after])
                weekly.look = Mock(side_effect=lambda: setattr(weekly, "points", next(values)))
                weekly.play.match.return_value = (True, "")
                weekly._claim, weekly._return_from_claim = Mock(), Mock()
                done, full, why = weekly.play_out(90)
                self.assertEqual((done, full), (1, False))
                self.assertIn("看不到積分", why)
                weekly.play.match.assert_called_once()
                weekly._claim.assert_not_called()
                weekly._return_from_claim.assert_called_once()
                self.assertIsNone(weekly.points)
                self.engine.state.clear()
                self.war((done, full, why))
                self.assertFalse(self.engine.state["war"]["full"])
                self.assertIn("明天再打", self.war()[0])
                self.pilot.wars.assert_not_called()

    def test_consistent_increased_score_still_finishes_and_claims(self):
        weekly = Weekly(Mock(body=Mock()), Mock())
        values = iter([(12000, 18000), (15000, 18000), (18000, 18000)])
        weekly.look = Mock(side_effect=lambda: setattr(weekly, "points", next(values)))
        weekly.play.match.return_value = (True, "")
        weekly._claim, weekly._return_from_claim = Mock(), Mock()
        self.assertEqual(weekly.play_out(90), (2, True, ""))
        self.assertEqual(weekly.play.match.call_count, 2)
        weekly._claim.assert_called_once()
        weekly._return_from_claim.assert_called_once()

    def test_inconsistent_score_unsafe_exit_keeps_finished_match_unconfirmed(self):
        from bot.weekly import WeeklyClaimDecision, WeeklyScreenDecision
        weekly = Weekly(Mock(body=Mock()), Mock())
        values = iter([(12000, 18000), (12000, 12000)])
        weekly.look = Mock(side_effect=lambda: setattr(weekly, "points", next(values)))
        weekly.play.match.return_value = (True, "")
        weekly._claim = Mock()
        weekly._return_from_claim = Mock(side_effect=WeeklyScreenDecision("不明確認"))
        with self.assertRaises(WeeklyClaimDecision) as raised:
            weekly.play_out(90)
        self.assertEqual((raised.exception.done, raised.exception.full), (1, False))
        self.assertIn("看不到積分", raised.exception.why)
        self.assertIn("不明確認", str(raised.exception))
        weekly._claim.assert_not_called()

    def test_post_match_score_read_failure_keeps_finished_match_and_stops(self):
        from bot.weekly import WeeklyClaimDecision, WeeklyScreenDecision
        for problem in (WeeklyScreenDecision("不明確認"), PlayerDecision("需要玩家"),
                        Stuck("指南右側尚未確認是貨幣戰爭")):
            with self.subTest(problem=problem):
                weekly = Weekly(Mock(body=Mock()), Mock())
                def observe():
                    if weekly.look.call_count == 1:
                        weekly.points = (12000, 18000)
                    else:
                        raise problem
                weekly.look = Mock(side_effect=observe)
                weekly.play.match.return_value = (True, "")
                weekly._claim, weekly._return_from_claim = Mock(), Mock()
                with self.assertRaises(WeeklyClaimDecision) as raised:
                    weekly.play_out(90)
                self.assertEqual((raised.exception.done, raised.exception.full), (1, False))
                self.assertIn("看不到積分", raised.exception.why)
                self.assertIn(str(problem), str(raised.exception))
                self.assertIsNone(weekly.points)
                weekly.play.match.assert_called_once()
                weekly._claim.assert_not_called()
                weekly._return_from_claim.assert_not_called()

    def test_all_post_match_score_read_failure_saves_progress_without_generic_return(self):
        from bot.weekly import WeeklyScreenDecision
        e, pilot = self.engine, self.pilot
        e._guard = PhoneEngine._guard.__get__(e)
        e._report, e._hands, e._enter, e.replan, e.say = Mock(), Mock(), Mock(return_value=pilot), Mock(), Mock()
        e._let_go = Mock()
        weekly = Weekly(Mock(body=Mock()), Mock())
        def observe():
            if weekly.look.call_count == 1:
                weekly.points = (12000, 18000)
            else:
                raise WeeklyScreenDecision("不明確認")
        weekly.look = Mock(side_effect=observe)
        weekly.play.match.return_value = (True, "")
        weekly._claim = Mock()
        pilot.wars = Mock(side_effect=lambda: weekly.play_out(90))
        job = Job("all", "", ["準備遊戲", "規劃隊伍與體力", "貨幣戰爭", "支線", "主線"])
        with self.assertRaisesRegex(Problem, "不明確認"):
            e._do_all(job)
        self.assertFalse(e.state["war"]["full"])
        self.assertIn("看不到積分", job.hints[-1])
        self.assertIn("打完 1 場", job.hints[-1])
        e.save_state.assert_called_once()
        e._let_go.assert_not_called()
        pilot.quest.assert_not_called()
        weekly._claim.assert_not_called()
        self.assertIn("明天再打", self.war()[0])
        self.pilot.wars.assert_not_called()

    def test_initial_score_failure_and_user_stop_keep_original_semantics(self):
        from bot.body import Stop
        from bot.weekly import WeeklyScreenDecision
        weekly = Weekly(Mock(body=Mock()), Mock())
        problem = WeeklyScreenDecision("不明確認")
        weekly.look = Mock(side_effect=problem)
        with self.assertRaises(WeeklyScreenDecision) as raised:
            weekly.play_out(90)
        self.assertIs(raised.exception, problem)
        weekly.play.match.assert_not_called()
        weekly.look = Mock(side_effect=[None, Stop()])
        weekly.points = (12000, 18000)
        weekly.play.match.return_value = (True, "")
        with self.assertRaises(Stop):
            weekly.play_out(90)
        weekly.play.match.assert_called_once()

    def run_all_claim(self, reward, after=(), *, stop=False, reason="無法確認積分獎勵頁"):
        e, pilot = self.engine, self.pilot
        e._guard = PhoneEngine._guard.__get__(e)
        e._report, e._hands, e._enter, e.replan, e.say = Mock(), Mock(), Mock(return_value=pilot), Mock(), Mock()
        e._let_go = Mock()
        body = Mock()
        body.tap.return_value = True
        weekly = Weekly(Mock(body=body), Mock())
        weekly.look = Mock(side_effect=lambda: setattr(weekly, "points", (18000, 18000)))
        weekly.enter = Mock(side_effect=lambda: setattr(weekly, "points", None))
        home = screen(("開始貨幣戰爭", 1150, 648), ("積分", 100, 640))
        body.look.side_effect = [home] + [reward] * (6 if "獎勵頁" in reason else 1) + list(after) + [*after][-1:] * 45      # 最後一張一直停在那裡
        pilot.wars.side_effect = lambda: weekly.play_out(5)
        job = Job("all", "", ["準備遊戲", "規劃隊伍與體力", "貨幣戰爭", "支線", "主線"])
        if stop:
            with self.assertRaisesRegex(Problem, reason):
                e._do_all(job)
            pilot.quest.assert_not_called()
        else:
            e._do_all(job)
            self.assertEqual([c.args[0] for c in pilot.quest.call_args_list], ["side", "main"])
        self.assertTrue(e.state["war"]["full"])
        e.save_state.assert_called_once()
        e._let_go.assert_not_called()
        weekly.chores.home.assert_not_called()
        self.assertIn("積分滿了", job.hints[-1])
        self.assertIn(reason, job.hints[-1])
        self.assertIn("已經滿了", self.war()[0])
        self.pilot.wars.assert_not_called()
        return [getattr(c.args[0], "text", c.args[0]) for c in body.tap.call_args_list]

    def test_all_continues_after_unknown_reward_with_verified_safe_exit(self):
        reward = screen(("其他獎勵", 150, 36), ("一鍵領取", 780, 640))
        reward.close = (1448, 38)
        world = screen()
        world.map = object()
        self.assertEqual(self.run_all_claim(reward, [reward, reward, world]), ["積分", reward.close])

    def claim(self, *seen):
        """從首頁點進積分獎勵，依序看到這些畫面。回傳點了什麼。"""
        body = Mock()
        body.tap.return_value = True
        weekly = Weekly(Mock(body=body), Mock())
        weekly.enter = Mock()
        home = screen(("開始貨幣戰爭", 1150, 648), ("積分", 100, 640))
        body.look.side_effect = [home, *seen]
        weekly._claim()
        return [getattr(c.args[0], "text", c.args[0]) for c in body.tap.call_args_list]

    def test_receipt_is_closed_however_dark_or_misread(self):

        prize, empty = screen(("積分獎勵", 160, 36), ("一鍵領取", 780, 640)), screen(("積分獎勵", 160, 36), ("已領取", 780, 640))
        prize.close = empty.close = (1448, 38)
        for words, dim in (("點選空白處關閉", False), ("點選空白處關閉", True), ("點選空白處開閉", False)):
            receipt = screen(("獲得物品", 780, 200), (words, 780, 569))
            receipt.dim = dim
            self.assertEqual(self.claim(prize, receipt, empty), ["積分", "一鍵領取", "blank"], (words, dim))
            self.assertEqual(self.claim(prize, receipt, receipt, empty), ["積分", "一鍵領取", "blank", "blank"])      # 剛跳出來的那一下沒點到

    def test_rows_with_their_own_claim_words_do_not_confuse_it(self):
        """每一列自己寫著「可領取」：照樣只按最下面那顆「一鍵領取」，按一次。"""
        rows = [("累積積分達到2400", 500, 170), ("可領取", 1110, 170), ("可領取", 1110, 262)]
        prize, receipt = screen(("積分獎勵", 160, 36), *rows, ("一鍵領取", 780, 640)), screen(("獲得物品", 780, 200), ("點選空白處關閉", 780, 660))
        done = screen(("積分獎勵", 160, 36), ("已領取", 1110, 170), ("可領取", 1110, 262))      # 最後一列還沒達成也好、字讀錯也好，大的那顆不見了就是領完了
        prize.close = done.close = (1448, 38)
        self.assertEqual(self.claim(prize, receipt, done), ["積分", "一鍵領取", "blank"])
        lonely = screen(("積分獎勵", 160, 36), *rows)
        lonely.close = (1448, 38)
        with self.assertRaisesRegex(Stuck, "一鍵領取"):
            self.claim(lonely)

    def test_receipt_left_open_is_closed_on_the_way_back(self):
        weekly, receipt, page, world = Weekly(Mock(body=Mock()), Mock()), screen(("獲得物品", 780, 200), ("點選空白處關閉", 780, 660)), screen(("貨幣戰爭", 160, 36)), screen()
        page.close, world.map = (1448, 38), object()
        weekly.body.look.side_effect, weekly.body.tap.return_value = [receipt, page, world], True
        weekly.receipt_pending = True  # 本輪已成功送出一鍵領取
        weekly._return_from_claim()
        self.assertEqual([c.args[0] for c in weekly.body.tap.call_args_list], ["blank", page.close])
        priced = screen(("獲得物品", 780, 200), ("NT$170", 780, 400), ("點選空白處關閉", 780, 660))
        weekly.body.look.side_effect = [priced]
        weekly.body.tap.reset_mock()
        with self.assertRaises(PlayerDecision):                           # 寫著標價的不算收據
            weekly._return_from_claim()
        weekly.body.tap.assert_not_called()

    def test_a_page_that_is_simply_dark_is_closed_after_a_while(self):
        weekly, page, world = Weekly(Mock(body=Mock()), Mock()), screen(("積分獎勵", 160, 36)), screen()
        page.close, page.dim, world.map = (1448, 38), True, object()
        weekly.body.look.side_effect, weekly.body.tap.return_value = [page] * 7 + [world], True
        weekly._return_from_claim()
        weekly.body.tap.assert_called_once_with(page.close, strict=True)
        weekly.body.look.side_effect = [page] * 3 + [world]               # 三四秒就過去的是讀取：不用點
        weekly.body.tap.reset_mock()
        weekly._return_from_claim()
        weekly.body.tap.assert_not_called()

    def test_return_rechecks_the_same_safe_page_after_an_interrupted_close(self):
        """玩家碰到螢幕讓第一次關閉手勢失效時，重新辨識同一安全頁面後再試一次。"""
        weekly, page, world = Weekly(Mock(body=Mock()), Mock()), screen(("積分獎勵", 160, 36)), screen()
        page.close, world.map = (1448, 38), object()
        weekly.body.look.side_effect = [page, page, world]
        weekly.body.tap.side_effect = [False, True]
        weekly._return_from_claim()
        self.assertEqual(weekly.body.tap.call_args_list,
                         [call(page.close, strict=True), call(page.close, strict=True)])

    def test_interrupted_close_rechecks_payment_or_unknown_modal_before_retry(self):
        for text in ("需要為這個禮包付費嗎？", "確認"):
            with self.subTest(text=text):
                weekly, page = Weekly(Mock(body=Mock()), Mock()), screen(("積分獎勵", 160, 36))
                blocked = screen(("積分獎勵", 160, 36), (text, 780, 490))
                page.close = blocked.close = (1448, 38)
                weekly.body.look.side_effect = [page, blocked]
                weekly.body.tap.return_value = False
                with self.assertRaises(PlayerDecision):
                    weekly._return_from_claim()
                weekly.body.tap.assert_called_once_with(page.close, strict=True)

    def test_return_waits_through_loading_and_accepts_a_world_with_someone_to_talk_to(self):

        reward, dim, empty, black, world = screen(("其他獎勵", 150, 36), ("一鍵領取", 780, 640)), screen(), screen(), screen(), screen(("真珠", 996, 429))
        reward.close, dim.dim, black.dark, world.map = (1448, 38), True, True, object()
        world.options = [(world.texts[0], "talk")]
        self.assertEqual(self.run_all_claim(reward, [reward, dim, empty, black, black, world]), ["積分", reward.close])

    def test_cannot_open_the_mode_after_a_full_score_is_not_a_failure(self):
        weekly, page, world = Weekly(Mock(body=Mock()), Mock()), screen(("星際和平指南", 199, 24)), screen()
        page.close, world.map = (1448, 38), object()
        weekly.body.look.side_effect, weekly.body.tap.return_value = [page, world], True
        weekly.look = Mock(side_effect=lambda: setattr(weekly, "points", (18000, 18000)))
        weekly.enter = Mock(side_effect=Stuck("進不去貨幣戰爭"))
        done, full, why = weekly.play_out(5)
        self.assertEqual((done, full), (0, True))
        self.assertIn("進不去貨幣戰爭", why)

    def test_all_stops_at_unsafe_reward_but_saves_full_score(self):
        reward = screen(("其他獎勵", 150, 36), ("是否消耗活動幣", 780, 330))
        reward.close = (1448, 38)
        self.assertEqual(self.run_all_claim(reward, stop=True, reason="付款、條款或資源支出"), ["積分"])

    def test_all_stops_when_unknown_reward_has_no_safe_exit(self):
        reward = screen(("其他獎勵", 150, 36), ("一鍵領取", 780, 640))
        self.assertEqual(self.run_all_claim(reward, [reward], stop=True), ["積分"])

    def test_all_stops_when_return_page_has_no_readable_text(self):
        reward = screen(("其他獎勵", 150, 36), ("一鍵領取", 780, 640))
        blank = screen()
        blank.close = (1448, 38)
        self.assertEqual(self.run_all_claim(reward, [blank], stop=True), ["積分"])

    def test_return_rechecks_new_payment_after_first_close(self):
        reward = screen(("其他獎勵", 150, 36), ("一鍵領取", 780, 640))
        reward.close = (1448, 38)
        blocked = screen(("需要為這個禮包付費嗎？", 780, 330))
        blocked.close = (1448, 38)
        self.assertEqual(self.run_all_claim(reward, [reward, blocked], stop=True), ["積分", reward.close])

    def test_unseen_points_play_one_match_a_day(self):
        self.war((1, False, "看不到積分，先打一場"))
        self.assertIn("明天再打", self.war()[0])

    def test_no_finished_match_is_a_failure_with_its_reason(self):
        with self.assertRaisesRegex(Problem, "貨幣戰爭沒有打完一場：上場的人不夠"):
            self.war((0, False, "上場的人不夠"))
        self.assertIsNone(self.war((1, False, ""))[0])


if __name__ == "__main__":
    unittest.main()

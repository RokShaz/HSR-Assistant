"""手機活動的多步建議。只用本機合成畫面，沒有連線或真正的觸控。"""
import itertools
import json
from unittest.mock import Mock

import numpy as np

from test_video_recovery import Session, screen
from bot.agent import Agent


def puzzle():
    return screen(("紅色", 300, 300), ("綠色", 960, 480))


class EventAgentSafety(Session):
    def setUp(self):
        super().setUp()
        self.body.hands.kind = "phone"
        self.helper = Mock(ready=True)
        self.helper.shrink.return_value = (780, 360)  # 回覆使用縮小一半的圖
        self.view = puzzle()
        self.body.look.return_value = self.view
        self.moves = [{"a": "tap", "id": 1}, {"a": "tap", "id": 2}]

    def turn(self, moves):
        self.helper.ask.return_value = json.dumps({"do": moves})
        Agent(self.body, self.helper).turn(self.view)

    def test_invalid_label_number_never_selects_a_different_label(self):
        for number in (0, -1, False, True, 1.7, 3):
            with self.subTest(number=number):
                self.body.tap.reset_mock()
                self.turn([{"a": "tap", "id": number}])
                self.body.tap.assert_not_called()

    def test_drag_requires_both_endpoints_inside_the_image(self):
        drag = dict(a="drag", x=150, y=150, x2=480, y2=240)
        for key, value in (("x", -1), ("y", 360), ("x2", 780), ("y2", -1),
                           ("x", None), ("y", None), ("x2", None), ("y2", None)):
            with self.subTest(key=key, value=value):
                self.body.drag.reset_mock()
                move = drag.copy()
                if value is None:
                    del move[key]
                else:
                    move[key] = value
                self.turn([move])
                self.body.drag.assert_not_called()
                self.body.hands.drag.assert_not_called()

    def test_drag_cannot_land_on_purchase_or_start_there(self):
        for x in (300, 960):
            with self.subTest(x=x):
                self.body.drag.reset_mock()
                self.view = screen(("立即購買", x, 360))
                self.body.look.return_value = self.view
                self.turn([dict(a="drag", x=150, y=180, x2=480, y2=180)])
                self.body.drag.assert_not_called()
                self.body.hands.drag.assert_not_called()

    def test_first_tap_is_dropped_if_page_changed_while_waiting_for_advice(self):
        self.body.look.return_value = screen(("活動結束", 300, 300), ("返回", 960, 480))
        self.turn(self.moves)
        self.body.tap.assert_not_called()

    def test_changed_image_with_identical_text_stops_second_tap(self):
        changed = puzzle()
        changed.image[100:600, 400:1200] = 200
        self.body.look.side_effect = lambda: changed if self.body.tap.called else self.view
        self.turn(self.moves)
        self.assertEqual(self.actions(), [(300, 300)])

    def test_highlight_only_on_the_first_tile_can_continue(self):
        changed = puzzle()
        changed.image[230:370, 230:370] = 200
        self.body.look.side_effect = lambda: changed if self.body.tap.called else self.view
        self.turn(self.moves)
        self.assertEqual(self.actions(), [(300, 300), (960, 480)])

    def test_tiny_change_at_the_next_target_still_stops(self):
        changed = puzzle()
        changed.image[460:500, 930:990] = 200
        self.body.look.side_effect = lambda: changed if self.body.tap.called else self.view
        self.turn(self.moves)
        self.assertEqual(self.actions(), [(300, 300)])

    def test_stable_dark_minigame_requires_a_visible_target(self):
        self.view.image[265:335, 265:335, 0] = 225
        self.view.dim = True
        self.turn(self.moves)
        self.assertEqual(self.actions(), [(300, 300)])

    def test_new_loading_veil_cannot_be_tapped(self):
        self.body.look.return_value = puzzle()
        self.body.look.return_value.dim = True
        self.turn(self.moves)
        self.body.tap.assert_not_called()

    def test_payment_popup_in_place_of_second_target_stops_the_plan(self):
        prompt = screen(("是否消耗160星瓊？", 780, 300), ("取消", 600, 480), ("確認", 960, 480))
        self.body.look.side_effect = lambda: prompt if self.body.tap.called else self.view
        self.turn(self.moves)
        self.assertEqual(self.actions(), [(300, 300)])

    def test_interrupted_tap_cancels_the_remaining_moves(self):
        self.body.tap.return_value = False
        self.turn(self.moves)
        self.assertEqual(self.actions(), [(300, 300)])

    def test_same_words_at_a_new_position_invalidate_targets(self):
        self.body.look.return_value = screen(("紅色", 600, 300), ("綠色", 960, 480))
        self.turn(self.moves)
        self.body.tap.assert_not_called()

    def test_original_prompt_never_authorizes_a_cost_or_terms(self):
        for label in ("是否消耗燃料？", "確認使用星軌專票", "使用者協議", "確認銷毀", "是否消耗信用點？"):
            with self.subTest(label=label):
                self.body.tap.reset_mock()
                self.view = self.body.look.return_value = screen((label, 780, 310), ("確認", 960, 480))
                self.turn([{"a": "tap", "id": 2}])
                self.body.tap.assert_not_called()
                self.body.hands.drag.assert_not_called()

    def test_invalid_gesture_does_not_advance_to_confirmation(self):
        self.turn([{"a": "tap", "id": 900}, self.moves[1]])
        self.body.tap.assert_not_called()

    def test_coordinate_only_consent_and_resource_spend_are_blocked(self):
        for label in ("同意", "消耗活動代幣", "購買", "兌換", "支付"):
            with self.subTest(label=label):
                self.body.tap.reset_mock()
                self.view = self.body.look.return_value = screen((label, 960, 480))
                self.turn([{"a": "tap", "x": 480, "y": 240}])
                self.body.tap.assert_not_called()

    def lively(self, *labels, seed=0):
        """背景一直在動的活動頁：每次看都有兩成的地方不一樣，字也會認錯一個（照真畫面量的）。"""
        view = screen(*labels)
        spots = np.random.default_rng(seed).random((12, 26)) < .22
        view.image[np.repeat(np.repeat(spots, 60, 0), 60, 1)] = 170
        return view

    LABELS = [("紅色方塊", 300, 300), ("綠色方塊", 960, 480), ("活動規則", 780, 60), ("返回大廳", 120, 60), ("剩餘步數", 1400, 60), ("23", 1400, 100)]

    def moving(self):
        """每次看都是不同的一張。"""
        seeds = itertools.count(1)

        def look(*args):
            seed = next(seeds)
            labels = list(self.LABELS)
            labels[4] = ("剩餘步敷", 1402, 61) if seed % 2 else labels[4]
            labels[5] = (str(23 - seed), 1400, 100)
            return self.lively(*labels, seed=seed)
        return look

    def test_moving_background_is_still_the_same_page(self):

        self.view = self.lively(*self.LABELS)
        self.body.look.side_effect = self.moving()
        self.turn(self.moves + [dict(a="tap", x=500, y=150), dict(a="drag", x=150, y=150, x2=480, y2=240)])
        self.assertEqual(self.actions(), [(300, 300), (960, 480), (1000, 300)])
        self.body.drag.assert_called_once()

    def test_moving_background_does_not_hide_a_new_page_or_question(self):
        self.view = self.lively(*self.LABELS)
        question = self.lively(*self.LABELS, ("要重新開始嗎", 780, 300), ("取消", 600, 480), ("確認", 960, 480), seed=5)
        question.texts = [t for t in question.texts if t.text != "綠色方塊"]
        other = self.lively(("挑戰結束", 300, 300), ("再來一次", 960, 480), ("本次得分", 780, 60), seed=6)
        for after in (question, other):
            self.body.tap.reset_mock()
            moving = self.moving()
            self.body.look.side_effect = lambda *a: after if self.body.tap.called else moving()
            self.turn(self.moves)
            self.assertEqual(self.actions(), [(300, 300)])

    def test_target_that_left_or_got_covered_is_not_tapped(self):
        self.view = self.lively(*self.LABELS)
        gone = [t for t in self.LABELS if t[0] != "紅色方塊"]
        self.body.look.side_effect = lambda *a: self.lively(*gone, seed=3)
        self.turn(self.moves)
        self.body.tap.assert_not_called()
        self.body.look.side_effect = lambda *a: self.lively(*self.LABELS, ("獲得新道具", 1000, 300), seed=3)
        self.turn([dict(a="tap", x=500, y=150)])
        self.body.tap.assert_not_called()

    def test_a_label_that_shifted_a_little_is_tapped_where_it_is_now(self):
        self.view = self.lively(*self.LABELS)
        self.body.look.side_effect = lambda *a: self.lively(("紅色方塊", 309, 306), *self.LABELS[1:], seed=3)
        self.turn(self.moves[:1])
        self.assertEqual(self.actions(), [(309, 306)])

    def test_stops_asking_when_it_never_gets_to_act(self):
        """每問一次都要花玩家的錢。一直輪不到動手就停下來，不能問到上限。"""
        self.body.look.return_value = screen(("活動結束", 300, 300), ("返回", 960, 480))
        self.helper.ask.return_value = json.dumps({"do": self.moves})
        agent = Agent(self.body, self.helper)
        results = [agent.turn(self.view) for _ in range(5)]
        self.assertEqual(results, [None] * 4 + ["tired"])
        self.assertEqual(self.helper.ask.call_count, 4)
        self.body.tap.assert_not_called()

    def test_moving_background_is_not_mistaken_for_progress(self):
        """背景自己在動，不是點了有用：七次都沒有別的變化就換人。字或畫面真的變了才算有用。"""
        self.helper.ask.return_value = json.dumps({"do": self.moves[:1]})
        moving = self.moving()
        self.body.look.side_effect = moving
        agent = Agent(self.body, self.helper)
        results = [agent.turn(moving()) for _ in range(8)]
        self.assertEqual(results, [None] * 7 + ["tired"])
        self.assertIn("畫面沒變", agent.past[-1])
        agent = Agent(self.body, self.helper)
        agent.turn(moving())
        agent.turn(self.lively(*self.LABELS[:4], ("第二關", 780, 120), ("目標分數", 780, 160), ("開始挑戰", 1300, 660), ("敵人弱點", 400, 660), seed=9))
        self.assertIn("畫面變了", agent.past[0])

    def test_walking_does_not_need_a_still_picture(self):
        """走路會讓整個畫面移動，接著再走一段不用重新問；要按畫面上的位置才要重新看過。"""
        scene = screen(("前往控制台", 120, 200), ("任務", 120, 160))
        after = screen(("前往控制台", 120, 200), ("任務", 120, 160))
        after.image[:] = 90
        self.view = scene
        self.body.look.side_effect = lambda *a: after if self.body.hands.stick.called else scene
        walk = dict(a="walk", angle=0, s=1)
        self.turn([walk, walk, dict(a="tap", x=500, y=150)])
        self.assertEqual(self.body.hands.stick.call_count, 2)
        self.body.tap.assert_not_called()

    def test_rules_that_mention_a_cost_do_not_block_the_whole_page(self):
        """說明寫著「消耗道具」「卸下」的小遊戲很多。畫面沒有在問要不要，就只擋那顆要花東西的鈕。"""
        self.view = self.body.look.return_value = screen(("每回合消耗1個道具", 780, 100), ("卸下", 1400, 100), ("開始回合", 960, 480), ("消耗金幣升級", 300, 600))
        self.turn([{"a": "tap", "id": 3}])
        self.assertEqual(self.actions(), [(960, 480)])
        for number in (2, 4):
            self.body.tap.reset_mock()
            self.turn([{"a": "tap", "id": number}])
            self.body.tap.assert_not_called()

    def test_stable_screen_still_allows_numbered_taps_and_scaled_drag(self):
        self.body.look.side_effect = puzzle
        self.turn(self.moves + [dict(a="drag", x=150, y=150, x2=480, y2=240)])
        self.assertEqual(self.actions(), [(300, 300), (960, 480)])
        self.body.drag.assert_called_once()
        self.assertEqual(self.body.drag.call_args.args[:4], (300, 300, 960, 480))

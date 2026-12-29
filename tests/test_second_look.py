"""點之前再看一眼：真手機讀完一頁字要兩三秒，這段時間畫面可能已經換掉。
只比標題、要點的地方和指定要一起在的字；背景在動、讀得慢都不算換掉。要按「確認」的時候，問的那句話旁邊也不能多出別的字。"""
import unittest
from unittest.mock import patch

import numpy as np

from test_video_recovery import screen        # 順便把 app 加進路徑
from bot import clock
from bot.body import Body, PlayerDecision, Stop
from bot.feedback import same_line, same_place
from bot.layout import Touch
from bot.ocr import Text
from bot.run import Run
from bot.view import View

TITLE, BUTTON = Text("旅情事記", 120, 14, 240, 38), Text("確認", 900, 470, 980, 500)
ASK, NO = Text("是否領取全部獎勵？", 640, 340, 920, 370), Text("取消", 560, 470, 640, 500)


class Phone:
    """一張會動的畫面：背景每次都不一樣，字的地方照 words 畫；換了字，那一塊就會變。"""
    kind, reason, sticking = "phone", "", False

    def __init__(self, *words):
        self.layout, self.words, self.shots, self.fade, self.cover = Touch(1560), list(words), 0, {}, None
        self.taps, self.drags, self.touched, self.reads, self.lines = [], 0, None, 0, 0
        self.still = False                     # 背景不動（一般的確認視窗）

    def grab(self):
        self.shots += 1
        image = np.random.default_rng(0 if self.still else self.shots).integers(0, 255, (720, 1560, 3), dtype=np.uint8)
        for word in self.words:
            image[int(word.y1) - 8:int(word.y2) + 8, int(word.x1) - 8:int(word.x2) + 8] = self.drawn(word) * self.fade.get(word.text, 1.0)
        return image, self.cover

    @staticmethod
    def drawn(word):
        size = int(word.y2) - int(word.y1) + 16, int(word.x2) - int(word.x1) + 16
        return np.random.default_rng(sum(map(ord, word.text))).integers(0, 255, (*size, 3), dtype=np.uint8)

    def read(self, image, area=None, least=.5, shrink=1.0):
        self.reads += 1
        clock.wait(3.5)                        # 真手機讀一頁的時間
        return [t for t in self.words if area is None or area[0] <= t.x <= area[2] and area[1] <= t.y <= area[3]]

    def line(self, crop):
        """把那一行重認一次：現在畫在那裡的是哪幾個字。"""
        self.lines += 1
        return next(((w.text, .9) for w in self.words if np.array_equal(self.drawn(w)[8:-8, 8:-8], crop)), ("", 0.0))

    def person(self):
        return None if self.touched is None else clock.now() - self.touched

    def tap(self, x, y, seconds=.07):
        self.taps.append((round(x), round(y)))
        return True

    def drag(self, *args):
        self.drags += 1
        return True

    def release(self): pass


class SecondLook(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.enterContext(patch.object(clock, "now", lambda: self.now))
        self.enterContext(patch.object(clock, "wait", lambda seconds: setattr(self, "now", self.now + seconds)))
        self.phone = Phone(TITLE, ASK, NO, BUTTON)
        self.body = Body(self.phone, self.phone, Run(lambda text: None))

    def look(self):
        view = self.body.look()
        view.texts
        return view

    def test_slow_reading_and_a_moving_background_do_not_lose_the_tap(self):
        view = self.look()
        self.assertTrue(self.body.tap(BUTTON, strict=True, on=view, keep=(ASK, NO)))
        self.assertEqual(self.phone.taps, [(940, 485)])
        self.assertFalse(self.body.gone)
        self.assertIs(self.body.view, view)                # 讀好的那一張接著用，不用把一樣的畫面再讀一遍
        self.assertEqual(self.phone.reads, 2)              # 視窗的底也在動：分不出有沒有多出字，把那一塊再讀一次

    def test_a_window_that_stands_still_is_not_read_twice(self):
        self.phone.still = True
        view = self.look()
        self.assertTrue(self.body.tap(BUTTON, strict=True, on=view, keep=(ASK, NO)))
        self.assertEqual((self.phone.reads, self.phone.lines), (1, 0))

    def test_a_button_that_was_replaced_is_not_tapped(self):
        view = self.look()
        self.phone.words[-1] = Text("購買", 900, 470, 980, 500)
        self.assertFalse(self.body.tap(BUTTON, strict=True, on=view))
        self.assertTrue(self.body.gone)
        self.assertEqual(self.phone.taps, [])
        self.assertIsNot(self.body.view, view)             # 之後要從新的畫面判斷

    def test_another_question_behind_the_same_button_is_not_answered(self):
        """按鈕一樣、位置一樣，問的事情不一樣：只看按鈕會按下去，所以問句也要還在。"""
        view = self.look()
        self.phone.words[1] = Text("是否消耗300星瓊？", 640, 340, 920, 370)
        self.assertFalse(self.body.tap(BUTTON, strict=True, on=view, keep=(ASK, NO)))
        self.assertEqual(self.phone.taps, [])

    def test_a_similar_question_about_paying_is_not_answered(self):

        self.phone.still = True
        view = self.look()
        for changed in ("是否付費領取全部獎勵？", "是否消耗星瓊領取全部獎勵？", "是否領取全部獎勵？需付費", "是否購買全部獎勵？"):
            for keep in ((ASK, NO), (ASK,)):
                with self.subTest(changed=changed, keep=len(keep)):
                    self.phone.words[1] = Text(changed, 640, 340, 920, 370)
                    self.assertFalse(self.body.tap(BUTTON, strict=True, on=view, keep=keep))
        self.assertEqual(self.phone.taps, [])

    def test_a_price_that_appears_later_is_not_agreed_to(self):

        self.phone.still = True
        view = self.look()
        for late in (Text("消耗星瓊", 1120, 395, 1220, 423), Text("購買", 690, 210, 760, 235),
                     Text("需付費", 640, 395, 920, 420), Text("100", 820, 396, 862, 416), Text("此操作無法復原", 640, 425, 830, 447)):
            with self.subTest(late=late.text):
                self.phone.words[4:] = [late]
                self.assertFalse(self.body.tap(BUTTON, strict=True, on=view, keep=(ASK, NO)))
        self.assertEqual(self.phone.taps, [])
        self.assertTrue(self.body.tap(NO, strict=True, on=view, keep=(ASK, BUTTON)))         # 取消不會花掉東西，不用擋
        self.assertEqual(self.phone.taps, [(600, 485)])

    def test_a_changed_amount_is_not_agreed_to(self):
        price = Text("消耗100星瓊", 640, 395, 920, 420)
        self.phone.words.append(price)
        view = self.look()
        self.phone.words[-1] = Text("消耗900星瓊", 640, 395, 920, 420)
        for keep in ((ASK, NO, price), (ASK, NO)):
            self.assertFalse(self.body.tap(BUTTON, strict=True, on=view, keep=keep))
        self.assertEqual(self.phone.taps, [])

    def test_a_window_under_the_own_badge_is_not_agreed_to(self):

        view = self.look()
        self.phone.cover = (620, 392, 925, 422)
        self.assertFalse(self.body.tap(BUTTON, strict=True, on=view, keep=(ASK, NO)))
        self.phone.cover = (34, 660, 560, 716)
        self.assertTrue(self.body.tap(BUTTON, strict=True, on=view, keep=(ASK, NO)))

    def test_words_that_may_and_may_not_differ(self):
        def same(old, new, before=.95, after=.95):
            return same_line(Text(old, 0, 0, 10, 10, before), Text(new, 0, 0, 10, 10, after))

        for old, new in (("獎勵進度：3%", "獎际進度：3%"), ("「重逢簽到」禮包", "「重逢贫到」禮包"), ("主控段", "主控舱段"), ("HSR2026GIFT", "HSR2O26GIFT"),
                         ("消耗100星瓊", "消耗100星瓊")):
            self.assertTrue(same(old, new), (old, new))
        for old, new in (("免費領取", "付費領取"), ("累計登入3天", "累計登入5天"), ("消耗100星瓊", "消耗900星瓊"), ("確認", "確認購買"), ("領取", ""), ("", "")):
            self.assertFalse(same(old, new), (old, new))
        self.assertFalse(same("領取", "領取", .95, .6))

    def test_stop_while_looking_again_sends_nothing(self):

        for action, anchor in (("tap", BUTTON), ("drag", TITLE)):
            with self.subTest(action=action):
                self.phone.fade, self.body.run.stopped = {}, lambda: False
                view = self.look()
                self.phone.fade = {anchor.text: .5}

                def line(crop):
                    self.body.run.stopped = lambda: True
                    return anchor.text, .9

                with patch.object(self.phone, "line", side_effect=line), self.assertRaises(Stop):
                    if action == "tap":
                        self.body.tap(BUTTON, strict=True, on=view)
                    else:
                        self.body.drag(100, 560, 100, 260, on=view)
        self.assertEqual((self.phone.taps, self.phone.drags), ([], 0))

    # ---- 共用的確認（Body.confirm）：離開和進入高難、結算頁返回、飾品提取進出場地都用它 ----

    def test_confirm_does_not_answer_a_question_that_changed(self):

        self.phone.still = True
        for changed in ("是否付費領取全部獎勵？", "是否消耗星瓊領取全部獎勵？", "是否購買全部獎勵？", "是否放棄挑戰？"):
            with self.subTest(changed=changed):
                self.phone.words[1] = ASK
                view = self.look()
                self.phone.words[1] = Text(changed, 640, 340, 920, 370)
                self.assertIsNone(self.body.confirm(view))
                self.assertTrue(self.body.gone)
        self.assertEqual(self.phone.taps, [])

    def test_confirm_does_not_agree_to_a_price_that_appears_later(self):
        self.phone.still = True
        view = self.look()
        for late in (Text("消耗星瓊", 1120, 395, 1220, 423), Text("購買", 690, 210, 760, 235),
                     Text("需付費", 640, 395, 920, 420), Text("100", 820, 396, 862, 416), Text("此操作無法復原", 640, 425, 830, 447)):
            with self.subTest(late=late.text):
                self.phone.words[4:] = [late]
                self.assertIsNone(self.body.confirm(view))
        self.assertEqual(self.phone.taps, [])

    def test_confirm_still_answers_the_question_it_read(self):
        """沒有換掉的照樣按得出去：背景不動的視窗、背景一直在動的頁面、只有一顆「確認」的通知，和視窗外面在跳的秒數。"""
        clock_text = Text("剩餘12秒", 1300, 60, 1400, 84)
        for still, words in ((True, (TITLE, ASK, NO, BUTTON)), (False, (TITLE, ASK, NO, BUTTON)), (True, (TITLE, ASK, BUTTON)),
                             (True, (TITLE, ASK, NO, BUTTON, clock_text))):
            with self.subTest(still=still, words=len(words)):
                self.phone.still, self.phone.words, self.phone.taps = still, list(words), []
                view = self.look()
                if clock_text in words:
                    self.phone.words[-1] = Text("剩餘9秒", 1300, 60, 1400, 84)
                self.assertIs(self.body.confirm(view), BUTTON)
                self.assertFalse(self.body.gone)
                self.assertEqual(self.phone.taps, [(940, 485)])

    def test_confirm_reads_only_the_window(self):
        far = Text("剩餘12秒", 1300, 60, 1400, 84)
        self.phone.words += [far, Text("提示", 730, 250, 790, 280), Text("UID", 60, 680, 120, 700)]
        view = self.look()
        self.assertEqual(self.body.asked(view, BUTTON), (NO, ASK))
        self.phone.words.remove(NO)
        view = self.look()
        self.assertEqual(self.body.asked(view, BUTTON), (ASK,))

    def test_confirm_leaves_a_cost_that_was_already_there_to_the_player(self):
        self.phone.words[1] = Text("是否消耗星瓊領取全部獎勵？", 640, 340, 920, 370)
        view = self.look()
        with self.assertRaises(PlayerDecision):
            self.body.confirm(view)
        self.assertEqual(self.phone.taps, [])

    def test_confirm_sends_nothing_after_stop(self):
        self.body.run.stopped = lambda: False
        view = self.look()
        self.phone.fade = {ASK.text: .5}

        def line(crop):
            self.body.run.stopped = lambda: True
            return ASK.text, .9

        with patch.object(self.phone, "line", side_effect=line), self.assertRaises(Stop):
            self.body.confirm(view)
        self.assertEqual(self.phone.taps, [])

    def test_the_same_button_on_another_page_is_not_tapped(self):
        view = self.look()
        self.phone.words[0] = Text("背包道具", 120, 14, 240, 38)
        self.assertFalse(self.body.tap(BUTTON, on=view))
        self.assertEqual(self.phone.taps, [])

    def test_a_fading_button_is_read_again_before_giving_up(self):
        """視窗淡入到一半截的圖，點之前已經亮起來：圖不一樣，字還是同一行，照樣點。"""
        self.phone.fade = {"確認": .5, "是否領取全部獎勵？": .5}
        view = self.look()
        self.phone.fade = {}
        self.assertTrue(self.body.tap(BUTTON, on=view, keep=(ASK,)))
        self.assertEqual(self.phone.lines, 2)

    def test_an_empty_place_is_judged_by_the_words_that_must_stay(self):
        """點空白處關收據：要點的地方是會動的背景，看收據上的字還在不在。沒有字可以認的位置才比那一小塊圖。"""
        view = self.look()
        self.assertTrue(self.body.tap("blank", on=view, keep=(ASK,)))
        self.assertFalse(self.body.tap("blank", on=view))
        self.phone.words.remove(ASK)
        self.assertFalse(self.body.tap("blank", on=view, keep=(ASK,)))
        self.assertEqual(len(self.phone.taps), 1)

    def test_player_touching_meanwhile_means_look_again(self):
        view = self.look()
        self.phone.touched = self.now
        self.assertFalse(self.body.tap(BUTTON, on=view))
        self.assertEqual(self.phone.taps, [])
        self.assertEqual(self.body.pauses, 1)

    def test_scrolling_needs_the_same_page(self):
        view = self.look()
        self.assertTrue(self.body.drag(100, 560, 100, 260, on=view))
        self.phone.words[0] = Text("背包道具", 120, 14, 240, 38)
        self.assertFalse(self.body.drag(100, 560, 100, 260, on=view))
        self.assertEqual(self.phone.drags, 1)

    def test_nothing_to_recognise_is_never_the_same_page(self):

        self.phone.words.remove(TITLE)
        view = self.look()
        self.phone.words.clear()
        self.assertFalse(self.body.drag(100, 560, 100, 260, on=view))
        self.assertEqual(self.phone.drags, 0)

    def test_a_title_that_was_read_alone_also_counts(self):

        view = self.body.look()
        self.assertIn(TITLE, view.read("title"))
        self.assertNotIn("texts", vars(view))
        self.assertTrue(self.body.drag(100, 560, 100, 260, on=view))
        self.phone.words[0] = Text("背包道具", 120, 14, 240, 38)
        self.assertFalse(self.body.drag(100, 560, 100, 260, on=view))
        self.assertEqual(self.phone.drags, 1)

    def test_a_guess_is_not_the_same_word(self):

        view = self.look()
        self.phone.words[-1] = Text("購買", 900, 470, 980, 500)
        for score, same in ((.01, False), (.55, False), (.9, True)):
            with self.subTest(score=score), patch.object(self.phone, "line", return_value=("確認", score)):
                self.assertEqual(self.body.same(view, BUTTON), same)
                self.assertFalse(self.body.tap(BUTTON, strict=True, on=view))        # 就算那一行猜得很有把握，整塊再讀一次也會發現

    def test_small_print_is_compared_with_its_own_score(self):
        """活動頁左欄的小字壓在圖上，本來就只有五成多的把握度：背景動一下不能就當成換掉了。"""
        tab = Text("貨幣戰爭·入畫奇航", 100, 270, 280, 296, .56)
        self.phone.words.append(tab)
        view = self.look()
        self.phone.fade = {tab.text: .6}
        with patch.object(self.phone, "line", return_value=("賀幣戰爭·入畫奇航", .53)):
            self.assertTrue(self.body.tap(tab, strict=True, on=view))

    def test_own_badge_over_part_of_the_button_is_not_a_change(self):
        layout, image = Touch(1560), np.full((720, 1560, 3), 90, np.uint8)
        before, part = View(image, layout, None), View(image, layout, None, (860, 450, 925, 520))
        self.assertTrue(same_place(before, part, BUTTON))
        self.assertTrue(same_place(part, before, BUTTON))
        for cover in ((860, 450, 1000, 520), (900, 470, 980, 500)):      # 整個蓋住，或只剩字旁邊的空白看得到：看不到字就不能說沒變
            self.assertFalse(same_place(before, View(image, layout, None, cover), BUTTON))
            self.assertFalse(same_place(View(image, layout, None, cover), before, BUTTON))
        self.assertFalse(same_place(before, View(image, layout, None, (900, 440, 980, 530)), (940, 485)))        # 沒有字的位置：正中間被蓋住
        self.assertTrue(same_place(before, View(image, layout, None, (970, 440, 1100, 530)), (940, 485)))
        other = View(np.full((720, 1500, 3), 90, np.uint8), layout, None)
        self.assertFalse(same_place(before, other, BUTTON))             # 畫面大小變了，座標一定不對


if __name__ == "__main__":
    unittest.main()

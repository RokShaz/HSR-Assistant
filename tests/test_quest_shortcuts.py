"""主線支線的捷徑：拍照、官方給的跳過解謎、機關的解法、主線卡住先做下一條。拍照頁只量過快門的大小和位置，還沒有真畫面。"""
import unittest
from unittest.mock import Mock, patch

import numpy as np

from test_quest_signs import TEAL, scene, view
from test_video_recovery import Session, screen
from bot import clock, shapes
from bot import words as W
from bot.body import PlayerDecision, Stuck
from bot.layout import Touch
from bot.ocr import Text
from bot.quest import ROLL, Blocked, Later, Quests, Tracker
from bot.respond import Responder
from bot.riddles import PHOTO, RIDDLES, riddle
from bot.view import View
from bot.words import fold


def camera(button=True, icon=True, at=(1356, 359)):
    """拍照的畫面：右邊中間一顆白色圓鈕，裡面灰色的相機。"""
    image = np.random.default_rng(3).integers(60, 150, (720, 1560, 3)).astype(np.uint8)
    ys, xs = np.mgrid[:720, :1560]
    if button:
        image[np.hypot(xs - at[0], ys - at[1]) < 40] = 242
    if icon:
        mask = shapes.draw("shutter", 40, 31, 0)
        x, y = at[0] - 20, at[1] - 15
        part = image[y:y + 31, x:x + 40].astype(np.float32)
        image[y:y + 31, x:x + 40] = (part + (150 - part) * mask[..., None]).astype(np.uint8)
    lay = Touch(1560)
    lay.left = lay.right, lay.sure = 64, True
    return View(image, lay, Mock(**{"read.return_value": []}))


class Shutter(unittest.TestCase):
    def test_found_where_the_button_is(self):
        for at in ((1356, 359), (1361, 355)):
            x, y = camera(at=at).shutter
            self.assertLess(abs(x - at[0]) + abs(y - at[1]), 4)

    def test_both_the_white_button_and_the_camera_are_needed(self):
        self.assertIsNone(camera(button=False).shutter)
        self.assertIsNone(camera(icon=False).shutter)
        self.assertIsNone(view(scene(TEAL)).shutter)


class PhotoSteps(unittest.TestCase):
    """官方任務步驟的寫法。"""
    def test_steps_that_need_a_photo(self):
        for text in ("與開拓者和丹恆合影留念", "拍攝藿藿的照片", "替三月七拍照留念", "拍下可疑人員的行動", "前往永冬銘碑拍紀念照", "給藿藿拍一張照",
                     "使用相機拍攝，尋找可疑線索", "根據照片尋找並拍攝目標", "在黃金的時刻拍攝飯店大樓的照片。"):
            self.assertTrue(W.photo(fold(text)), text)

    def test_steps_that_only_mention_one(self):
        for text in ("前往《狼之道》拍攝地點", "將照片交給查威", "給佩拉和虎克看看照片", "進入拍攝片場", "與姬子交談，獲得為她拍照的許可", "前往機鎧合影區",
                     "讓白露拍攝「你與機巧鳥」照片", "與淨硯對話，查看機巧鳥拍攝的影像", "前往私人拍賣會", "協助銀狼駭入攝影機", "向阿格萊雅覆命"):
            self.assertFalse(W.photo(fold(text)), text)


class TakingPhotos(unittest.TestCase):
    def setUp(self):
        self.q = q = Quests(Mock())
        q.body.layout, q.run.say, q.respond.home = Touch(1560), Mock(), Mock()
        self.page, self.world = camera(), Mock(map=object(), shutter=None)
        self.shot = screen(("編輯", 620, 640), ("儲存", 940, 640))
        q.body.until.return_value = self.shot

    def test_keep_the_target_in_frame_after_a_missed_shot(self):
        for label in ("發現目標對象", "发现目标对象"):
            self.q.shots = 1
            self.page.texts = [Text(label, 600, 70, 940, 110)]
            self.q._photo(self.page)
            self.q.body.hands.turn.assert_not_called()
        self.assertEqual(self.q.body.tap.call_count, 2)

    def test_negative_photo_hint_still_turns(self):
        self.q.shots = 1
        self.page.texts = [Text("未發現目標對象", 600, 70, 940, 110)]
        self.q._photo(self.page)
        self.q.body.hands.turn.assert_called_once()

    def test_delayed_travel_stops_after_two_taps(self):
        q = self.q
        page = Mock(**{"has.return_value": False})
        q.body.look.return_value = page
        q.respond.step = Mock(side_effect=["page"] * 3 + [None])
        q._aim, q._shut = Mock(), Mock()
        q._travel(10)
        self.assertEqual(q.body.tap.call_count, 2)
        q._shut.assert_called_once_with(page)

    def test_one_shot_then_close_the_picture(self):
        self.assertTrue(self.q._photo(self.page))
        self.assertEqual(self.q.body.tap.call_args.args[0], self.page.shutter)
        self.q.body.back.assert_called_once_with(self.shot)               # 不按儲存、不按分享
        self.q.body.hands.turn.assert_not_called()

    def test_a_hint_from_the_camera_is_enough_when_the_button_looks_different(self):
        q = self.q
        page = screen(("請在前方拍攝目標對象", 780, 90), *((f"濾鏡{k}", 300 + 90 * k, 660) for k in range(8)))
        page.shutter = None
        q.body.look.return_value, q.respond.step = page, Mock(return_value="unknown")
        self.assertTrue(q._turn())
        self.assertEqual(q.body.tap.call_args.args[0], "shutter")

    def test_turns_all_the_way_round_then_leaves_to_check_the_quest(self):
        for _ in range(ROLL):
            self.q._photo(self.page)
        self.assertEqual(self.q.body.hands.turn.call_count, ROLL - 1)
        self.q.body.back.reset_mock()
        self.q._photo(self.page)
        self.q.body.back.assert_called_once_with(self.page)                # 離開相機
        self.assertEqual(self.q.shots, ROLL)

    def test_gives_up_after_three_rounds(self):
        self.q._help = Mock(return_value=True)
        for _ in range(3 * (ROLL + 1) + 1):
            self.q._photo(self.page)
        self.q._help.assert_called_once()

    def test_opens_the_camera_three_times_at_most_and_only_for_photo_steps(self):
        q = self.q
        q.body.look.return_value = q.body.view = screen(("商店", 900, 340))
        q.must = fold("向阿格萊雅覆命")
        self.assertFalse(q._camera())
        q.must = fold("拍攝雕像的照片")
        self.assertEqual([q._camera() for _ in range(5)], [True, True, True, False, False])
        self.assertEqual([c.args for c in q.body.hands.open.call_args_list], [("menu",)] * 3)

    def test_optional_photo_lines_do_not_count(self):
        v = view(scene(TEAL))
        v.ink = lambda t: (240, 240, 240)
        v.reader.read.return_value = [Text(t, 127, y - 13, 400, y + 13) for t, y in (("熱砂假日", 246), ("與流螢交談", 277), ("（非必要）拜託流螢拍照留念", 306))]
        self.assertEqual(self.q._tracker(v).must, fold("與流螢交談"))
        self.assertEqual(self.q.must, "")                                  # 只是讀，不會直接換上去


class Puzzles(unittest.TestCase):
    def test_known_puzzles_come_with_a_way(self):
        for text, piece in (("完成第一次「雅努斯迷津」", "石球"), ("利用「預言算碑」打開大門", "左邊的圖案"), ("設法為緹里西庇俄絲開闢道路", "第二本書"),
                            ("用扎格列斯之手擊碎路障", "衝拳"), ("利用歐洛尼斯奇跡通過冥河", "黎明和永夜"), ("利用「二次元JUMP！」離開塔頂", "快速開拓"), ("對嚴苛的評審使用「鐘錶把戲」", "情緒")):
            self.assertIn(piece, riddle(text), text)
        self.assertEqual(riddle("替三月七拍照留念"), PHOTO)

    def test_ordinary_steps_have_none(self):
        for text in ("向阿格萊雅覆命", "前往黎明雲崖", "坐上椅子開始回溯記憶", "把照片交給三月七", "", None):
            self.assertEqual(riddle(text), "", text)

    def test_short_enough_for_the_sign(self):
        self.assertLessEqual(max(len(text) for _, text in RIDDLES), 48)

    def test_the_way_reaches_only_local_solver_and_player(self):
        q = Quests(Mock())
        q.kind, q.name, q.goal, q._moved = "main", "來路啊", fold("完成第一次「雅努斯迷津」"), Mock(return_value=False)
        q.helper = Mock(ready=True)
        q.helper.solve.return_value = False
        with patch("bot.offline.solve", return_value=False) as solve:
            q._help(screen(("解開謎題", 180, 26)), "這裡打開了要解的機關")
        self.assertIn("石球", solve.call_args.args[-1])
        q.helper.solve.assert_not_called()
        self.assertIn("石球", q.run.ask.call_args.args[0])
        self.assertIn("來路啊", q.run.ask.call_args.args[0])

    def test_asks_the_people_nearby_before_solving(self):
        """同一個機關打開兩次：先記著不要再打開，去旁邊找人；找不到才回來解。"""
        q, page = Quests(Mock()), screen(("解開謎題", 180, 26))
        q._help, q.run.say = Mock(), Mock()
        with patch("bot.quest.clock.now", return_value=100.0):
            for _ in range(2):
                q.last, q.opened = "机关", 99.0
                q._odd(page)
            self.assertEqual(q.puzzle, "机关")
            self.assertTrue(q._worn("机关"))
            self.assertFalse(q._worn("格奈乌斯"))
            q._help.assert_not_called()
            q.tour.end = -1
            q.walker.atlas.follow = Mock()
            self.assertTrue(q._wander(Mock()))
            self.assertFalse(q._worn("机关"))
            q.last, q.opened = "机关", 99.0
            q._odd(page)
        q._help.assert_called_once()


class OfficialShortcuts(Session):
    def setUp(self):
        super().setUp()
        self.quest = Responder(self.body)

    def talk(self, *options):
        v = screen(("這扇門有點麻煩。", 780, 610))
        v.options = [(Text(text, 960, 388 + 60 * k, 1100, 412 + 60 * k), "go") for k, text in enumerate(options)]
        v.texts += [text for text, _ in v.options]
        return v

    def test_skipping_the_puzzle_is_chosen_first(self):
        page = self.talk("讓我再試試。", "用更懸鋒的方式前進！（跳過解謎）")
        self.assertEqual(self.quest.step(page), "choose")
        self.assertIn("跳過解謎", self.actions()[0])

    def test_also_when_the_coloured_part_is_read_as_a_separate_text(self):
        page = self.talk("讓我再試試。", "沒有頭緒，該怎麼辦？")
        page.texts.append(Text("（跳過解謎）", 1110, 436, 1210, 460))
        self.quest.step(page)
        self.assertEqual(self.actions(), ["沒有頭緒，該怎麼辦？"])

    def test_the_shortcut_button_is_used_and_confirmed(self):
        self.assertEqual(self.quest.step(screen(("抵達終點", 180, 40), ("快速開拓", 1340, 120))), "confirm")
        ask = screen(("提示", 780, 260), ("您將跳過部分玩法體驗，直接傳送到目標點。是否繼續？", 780, 360), ("取消", 605, 549), ("確認", 955, 549))
        self.assertEqual(self.quest.step(ask), "confirm")
        self.assertEqual(self.actions(), ["快速開拓", "確認"])

    def test_the_lesson_about_it_is_not_the_button(self):
        page = screen(("快速開拓", 780, 120), ("一段時間未能完成「二次元JUMP！」會出現「快速開拓」按鈕。", 780, 560), ("關閉", 780, 651))
        self.quest.step(page)
        self.assertEqual(self.actions(), ["關閉"])

    def test_a_jump_stage_is_not_closed_while_waiting(self):
        q, stage = Quests(self.body), screen(("抵達終點", 180, 40), *((f"金幣{k}", 300 + 90 * k, 60) for k in range(8)))
        stage.close = (1448, 38)
        self.body.look.return_value, self.body.back = stage, Mock()
        q.last, q.opened = fold("二次元JUMP！"), 0.0
        with patch("bot.quest.clock.now", return_value=60.0):
            self.assertTrue(q._turn())
        self.body.back.assert_not_called()
        with patch("bot.quest.clock.now", return_value=900.0):              # 等太久了：當成一般的頁面處理
            q._turn()
        self.body.back.assert_called_once()


class SkippingTheStory(Session):
    """「是否跳過目前段落對話？」下面會附劇情梗概。梗概是故事，不能當成在問要不要花東西。"""
    def setUp(self):
        super().setUp()
        self.quest = Responder(self.body)

    def ask(self, *lines, question="是否跳過目前段落對話？"):
        return screen(("提示", 780, 260), (question, 780, 330), *((text, 780, 380 + 30 * k) for k, text in enumerate(lines)), ("取消", 605, 549), ("確認", 955, 549))

    def test_the_recap_is_only_a_story(self):
        for line in ("這也令希兒和布洛妮婭卸下了對彼此的心防。", "你打開郵包，看到裡面靜靜地躺著一張星際和平公司的儲值卡。", "大禽會按被淘汰的粉絲數來支付獎金，每人500信用點。",
                     "殲滅已經失敗，基於邏輯，你們會銷毀我。", "目前段落對話存在對後續劇情產生影響的選擇，如跳過對話，將自動採用系統預設的選擇"):
            with self.subTest(line=line):
                self.body.tap.reset_mock()
                self.assertEqual(self.quest.step(self.ask("劇情梗概", line)), "confirm")
                self.assertEqual(self.actions(), ["確認"])

    def test_a_player_who_wants_to_watch_is_not_skipped(self):
        self.quest.skip_story = False
        self.quest.step(self.ask("劇情梗概"))
        self.assertEqual(self.actions(), ["取消"])

    def test_other_questions_are_still_guarded(self):
        self.assertFalse(self.quest._skipping(self.ask(question="是否銷毀選中的遺器？")))
        self.assertFalse(self.quest._skipping(self.ask("NT$170")))
        self.assertFalse(self.quest._skipping(screen(("是否跳過目前段落對話？", 780, 330), ("確認", 955, 549))))
        self.assertEqual(self.quest.step(self.ask("銷毀後無法復原", question="是否銷毀選中的遺器？")), "refuse")
        self.assertEqual(self.actions(), ["取消"])


class NotPayment(unittest.TestCase):
    def test_the_hunt_icon_is_not_a_currency(self):
        """命途「巡獵」的圖示常認成「￥」。角色頁因此被當成付款畫面，一鍵全自動會整個停住。"""
        for name in ("￥巡獵/托帕&帳帳", "￥巡猫", "￥ 巡獵/貊澤"):
            page = screen(("角色詳情", 180, 26), (name, 180, 50))
            self.assertFalse(W.payment(page.texts) or W.priced(page.texts), name)

    def test_real_prices_still_count(self):
        for price in ("￥30", "¥ 170", "￥儲值", "￥", "NT$170", "€4.99"):
            page = screen(("旅情事記", 180, 26), (price, 900, 560), ("30", 960, 560))
            self.assertTrue(W.payment(page.texts) and W.priced(page.texts), price)


class DamageNumbers(Session):

    def battle(self, text="£1", fighting=True):
        v = screen((text, 900, 300), ("58.3萬", 860, 260), ("我方行動中", 1300, 650))
        v.fighting = fighting
        return v

    def test_clear_battle_screens_are_not_checked(self):
        for event in (True, False):
            self.respond.event = event
            for text in ("£1", "71$r", "$5345"):
                self.assertEqual(self.respond.step(self.battle(text)), "fight")
        self.body.tap.assert_not_called()

    def test_one_odd_frame_during_a_skill_is_looked_at_again(self):
        for event in (True, False):
            self.respond.event = event
            self.respond.step(self.battle("1/1"))
            for _ in range(5):                                             # 每次中間都看得到正常的戰鬥
                self.assertEqual(self.respond.step(self.battle(fighting=False)), "loading")
                self.assertEqual(self.respond.step(self.battle("1/1")), "fight")
        self.body.tap.assert_not_called()

    def test_a_payment_page_that_stays_still_stops_everything(self):
        self.respond.step(self.battle("1/1"))
        page = screen(("重逢簽到禮包", 780, 200), ("NT$ 170", 780, 330))
        self.assertEqual([self.respond.step(page) for _ in range(3)], ["loading"] * 3)
        with self.assertRaises(PlayerDecision):
            self.respond.step(page)
        self.body.tap.assert_not_called()

    def test_outside_a_battle_it_stops_at_once(self):
        with self.assertRaises(PlayerDecision):
            self.respond.step(screen(("重逢簽到禮包", 780, 200), ("NT$ 170", 780, 330)))


class HandsInTheStory(Session):
    """劇情演到一半要玩家動手的畫面。字是官方文字表上的，按鈕在哪裡還沒有真畫面，所以字的四周和正中間輪流試。"""
    def prompt(self, text="長按交付火種，完成你的使命。"):
        return screen((text, 780, 600))

    def test_official_wording(self):
        for text in ("長按交付火種，完成你的使命。", "長按點亮星空", "長按完成認證", "長按尋回記憶", "長按啟動感應儀", "長按連線"):
            self.assertTrue(W.HOLD.search(fold(text)), text)
        for text in ("長按素材查看詳情", "長按可連續升級", "長按開啟輪盤", "長按取消收藏", "長按切換自動使用", "長按拖拽交換位置", "長按衝刺試試！",
                     "長按進入瞄準模式，鬆手後將向瞄準方向衝刺", "長按鍵盤上的左Alt鍵可以叫出滑鼠游標，以點選介面上的功能按鈕。", "還是為列車長按摩吧"):
            self.assertFalse(W.HOLD.search(fold(text)), text)
        for text in ("點選書頁繼續", "點選這裡繼續", "點選這裡確認。", "觸碰螢幕"):
            self.assertTrue(W.TOUCH.search(fold(text)), text)
        for text in ("點選此處查看詳情", "點選這裡，可以加速迎接遊客。", "點選任意位置旋轉", "滑動控制磚塊"):
            self.assertFalse(W.TOUCH.search(fold(text)) or W.SLIDE.search(fold(text)), text)

    def test_presses_long_enough_at_one_place_after_another(self):
        page, places = self.prompt(), []
        for _ in range(10):
            self.assertEqual(self.respond.step(page), "gesture")
            x, y, _, _, seconds = self.body.drag.call_args.args
            self.assertGreaterEqual(seconds, 3)
            places.append((x, y))
        self.assertEqual(places[:3], [(780, 600), (780, 525), (780, 360)])
        self.assertEqual(len(set(places)), 5)
        self.assertNotEqual(self.respond.step(page), "gesture")            # 兩輪都沒有用：不再一直按
        self.body.tap.assert_not_called()

    def test_swipes_every_way_or_the_way_it_says(self):
        for _ in range(4):
            self.assertEqual(self.respond.step(self.prompt("滑動撕開封條")), "gesture")
        moves = {(np.sign(round(c.args[2] - c.args[0])), np.sign(round(c.args[3] - c.args[1]))) for c in self.body.drag.call_args_list}
        self.assertEqual(moves, {(1, 0), (-1, 0), (0, 1), (0, -1)})
        self.body.drag.reset_mock()
        self.respond.step(self.prompt("向上滑動打開匣子"))
        x1, y1, x2, y2, _ = self.body.drag.call_args.args
        self.assertTrue(x1 == x2 and y2 < y1)

    def test_not_on_pages_choices_or_in_events(self):
        page = self.prompt()
        page.close = (1448, 38)
        self.assertEqual(self.respond.step(page), "page")
        talk = self.prompt("長按完成認證")
        talk.options = [(Text("長按完成認證", 960, 388, 1100, 412), "go")]
        self.assertEqual(self.respond.step(talk), "choose")
        self.respond.event = True
        self.assertNotEqual(self.respond.step(self.prompt()), "gesture")
        self.body.drag.assert_not_called()


class StoryStops(unittest.TestCase):
    """劇情一直停在同一個畫面：以前會一直點下去，現在會求助。"""
    def watch(self, *seen):
        q, flags = Quests(Mock()), []
        for at, kind, text in seen:
            with patch("bot.quest.clock.now", return_value=float(at)):
                flags.append(q._stalled(kind, screen(*([(text, 780, 300)] if text else []))))
        return flags

    def test_the_same_words_for_more_than_a_minute(self):
        self.assertEqual(self.watch(*((t, "scene", "選擇你要相信的人") for t in range(0, 91, 15))), [False] * 5 + [True, False])

    def test_a_story_that_goes_on_is_left_alone(self):
        lines = "你來得正好。", "車站的系統出了狀況。", "有敵人闖進來了。", "拜託你去看看。", "謝謝你。", "我們走吧。", "就在前面。"
        self.assertNotIn(True, self.watch(*((15 * k, "talk", text) for k, text in enumerate(lines * 3))))

    def test_silent_films_and_loading_get_more_time(self):
        self.assertNotIn(True, self.watch(*((t, "scene", "") for t in range(0, 590, 15))))
        self.assertIn(True, self.watch(*((t, "scene", "") for t in range(0, 640, 15))))
        self.assertNotIn(True, self.watch(*((t, "loading", "讀取中，請稍候片刻") for t in range(0, 590, 15))))

    def test_a_battle_in_between_starts_the_clock_again(self):
        seen = [(t, "fight" if t == 60 else "scene", "選擇你要相信的人") for t in range(0, 130, 15)]
        self.assertNotIn(True, self.watch(*seen))

    def test_asks_until_the_screen_changes(self):
        q, page = Quests(Mock()), screen(("選擇你要相信的人", 780, 120))
        page.shutter, q.name, q.run.say = None, "見證結局", Mock()
        q.body.look.return_value, q.respond.step, q._stalled, q.run.ask = page, Mock(return_value="scene"), Mock(return_value=True), Mock()
        q._turn()
        text, done = q.run.ask.call_args.args
        self.assertIn("劇情停在", text)
        self.assertFalse(done())
        moved = screen(("你做出了選擇，故事繼續往下走。", 780, 610))
        q.body.look.return_value = moved
        self.assertTrue(done())
        page.more = True                                                   # 停在一句對話：同一句還在就還沒過，換一句才算
        q.body.look.return_value = page
        q._turn()
        _, done = q.run.ask.call_args.args
        self.assertFalse(done())
        q.body.look.return_value = moved
        self.assertTrue(done())


class StoppedRightAfterOpening(unittest.TestCase):
    """剛點開的東西停著不動、沒有叉叉：離得開的是機關，先問旁邊的人；離不開的是劇情，馬上求助。"""
    def stop(self, closes, opened=-80.0):
        q, page, world = Quests(Mock()), screen(("選擇你要相信的人", 780, 120)), screen()
        page.shutter, world.map, q.name, q.run.say = None, object(), "來路啊", Mock()
        q.body.look.side_effect = [page] + [world if closes else page] * 4
        q.respond.step, q._stalled, q._help = Mock(return_value="scene"), Mock(return_value=True), Mock(return_value=True)
        q.last, q.opened = fold("雅努斯迷津"), opened
        with patch("bot.quest.clock.now", return_value=0.0):
            q._turn()
        return q

    def test_a_device_is_left_and_people_are_asked(self):
        q = self.stop(closes=True)
        self.assertEqual(q.puzzle, fold("雅努斯迷津"))
        self.assertTrue(q.tour)
        q._help.assert_not_called()

    def test_a_story_asks_the_player_at_once(self):
        for q in (self.stop(closes=False), self.stop(closes=True, opened=-900.0)):
            q._help.assert_called_once()
            self.assertIn("劇情停在", q._help.call_args.args[1])
            self.assertFalse(q.puzzle)


class StepsThatNeverEnd(unittest.TestCase):
    """同一步一直走、一直打，任務都沒有往前：不能做到天亮都不說。"""
    def world(self, kind="side"):
        q = Quests(Mock())
        q.kind, q.spot, q._read_goal, q._help = kind, None, Mock(return_value=None), Mock(return_value=True)
        q.prompts, q._search = Mock(return_value=[]), Mock(return_value=True)
        self.page = Mock(**{"marker.return_value": None})
        return q

    def test_asks_after_a_quarter_of_an_hour(self):
        for kind, asked in (("side", True), ("main", True), ("event", False)):
            q = self.world(kind)
            q.since = 100.0
            with patch("bot.quest.clock.now", return_value=900.0):
                q._world(self.page)
            q._help.assert_not_called()
            with patch("bot.quest.clock.now", return_value=1001.0):
                q._world(self.page)
                q._world(self.page)                                        # 問過一次就重新算，不會一直問
            self.assertEqual(q._help.call_count, int(asked))

    def test_asks_after_a_dozen_battles(self):
        q = self.world()
        q.respond.fights = 12
        q._world(self.page)
        q._help.assert_not_called()
        q.respond.fights = 13
        q._world(self.page)
        q._help.assert_called_once()

    def test_story_and_battles_count_as_progress(self):
        for kind in ("talk", "fight"):
            q = self.world()
            q.since, q.respond.step, q._stalled = 0.0, Mock(return_value=kind), Mock(return_value=False)
            q.body.look.return_value = Mock(map=None, shutter=None)
            with patch("bot.quest.clock.now", return_value=2000.0):
                q._turn()
            self.assertEqual(q.since, 2000.0)


class LockedInTheMiddle(unittest.TestCase):
    """劇情做到一半，遊戲會把任務頁、換任務、傳送鎖起來。提示的字是官方文字表上的。"""
    def test_official_wording(self):
        for text in ("目前狀態無法傳送", "目前不可傳送", "暫時無法離開本場景，需要完成開拓任務「星間流浪」"):
            self.assertTrue(W.NO_TRAVEL.match(fold(text)), text)
        self.assertTrue(W.NO_SWITCH.match(fold("現在不能切換追蹤中的任務")))
        for text in ("停止追蹤", "前往", "傳送", "追蹤任務", "現在不能切換角色"):
            self.assertFalse(W.NO_TRAVEL.match(fold(text)) or W.NO_SWITCH.match(fold(text)), text)

    def test_stops_pressing_when_it_cannot_teleport(self):
        q, go = Quests(Mock()), Text("前往", 1290, 646, 1340, 670)
        q.run.say, q.kind, page, locked, world = Mock(), "main", screen(("導航", 180, 24), ("停止追蹤", 1090, 660)), screen(("目前狀態無法傳送", 780, 360)), screen()
        for v in (page, locked):
            v.texts.append(go)
            v.close = (1448, 38)
        q.body.look.side_effect = [page, locked, world]
        q.respond.step = Mock(side_effect=["page", "page", None])
        q.body.button = lambda v, words, *a: next((t for t in v.texts if words.match(fold(t.text))), None)
        self.assertFalse(q._travel(10))
        q.body.tap.assert_called_once_with(go)                             # 只按了一次
        q.body.back.assert_called_once()
        self.assertGreaterEqual(q.trips, 2)                                # 這一步不再試著傳送

    def stay(self, colour="main", title="不存在的鐵騎"):
        q, world = Quests(Mock()), Mock(badge=Mock(kind=colour))
        q.run.say, q.respond.home = Mock(), Mock(return_value=world)
        goal = fold("前往銀狼所說的房間") if title else ""
        q._tracker = Mock(return_value=Tracker(fold(title), goal, "", title + "　前往銀狼所說的房間", (goal,), goal))
        return q

    def test_goes_on_with_the_tracked_one_of_the_same_kind(self):
        q = self.stay()
        self.assertTrue(q._stay("main", "現在打不開任務頁"))
        self.assertEqual(q.name, "不存在的鐵騎")
        for kind, title, colour in (("side", "不存在的鐵騎", "main"), ("main", "", "main"), ("event", "不存在的鐵騎", "main")):
            with self.assertRaises(Stuck):
                self.stay(colour, title)._stay(kind, "現在打不開任務頁")
        q = self.stay()
        q.skipped.add(fold("不存在的鐵騎"))                                  # 已經試過、做不下去的：不要又回去做它
        with self.assertRaises(Stuck) as stop:
            q._stay("main", "現在打不開任務頁")
        self.assertIn("不存在的鐵騎", str(stop.exception))

    def opening(self, *seen):
        """按了任務圖示之後依序看到的畫面，None 是等了六秒都沒有打開。"""
        q = Quests(Mock())
        q.respond.home, q._stay, q._list_top = Mock(return_value=object()), Mock(return_value="留著"), Mock(side_effect=InterruptedError)
        q.body.until = Mock(side_effect=lambda test, seconds: next((v for v in [pages.pop(0)] if v is not None and test(v)), None))
        pages = list(seen)
        return q

    def test_opens_the_page_again_before_giving_up(self):
        page, toast = screen(("任務", 170, 27), ("全部任務", 180, 50)), screen(("在目前的狀態下無法開啟", 780, 360))
        q = self.opening(None, page)
        with self.assertRaises(InterruptedError):                          # 第二次打開了：接著看清單
            q.track("main")
        self.assertEqual(q.body.hands.open.call_count, 2)
        q = self.opening(None, None)
        self.assertEqual(q.track("main"), "留著")
        self.assertEqual(q.body.hands.open.call_count, 2)
        q = self.opening(toast, page)
        self.assertEqual(q.track("main"), "留著")                           # 遊戲說打不開：不用再試
        self.assertEqual(q.body.hands.open.call_count, 1)

    def test_colour_of_the_icon(self):
        from test_quest_signs import GOLD
        self.assertEqual(view(scene(GOLD)).badge.kind, "main")
        self.assertEqual(view(scene(TEAL)).badge.kind, "side")


class BlockedWay(unittest.TestCase):
    """走不到標記：在附近找電梯、升降台和門，碰過一個就往標記再走走看。"""
    def setUp(self):
        self.q = q = Quests(Mock())
        q.run.say, q.kind, q._help = Mock(), "side", Mock(return_value="求助")
        q._read_goal, q.prompts, q.walker = Mock(return_value=None), Mock(return_value=[]), Mock()
        q.walker.atlas.x = q.walker.atlas.y = q.walker.atlas.age = 0
        q.walker.fails, q.walker.jam, q.walker.flee = 0, None, None
        self.now = 1000.0
        clock = patch("bot.quest.clock.now", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)
        q.since = q.checked = self.now

    def world(self, meters):
        return self.q._world(Mock(**{"marker.return_value": (700, 300, meters)}))

    def test_looks_for_a_lift_only_after_travelling_again(self):
        self.q.walker.step.return_value = "stuck"
        self.assertEqual(self.world(40), "求助")                             # 第一次：重新傳送（在 _help 裡）
        self.q.retried = True
        self.assertIs(self.world(40), True)
        self.assertTrue(self.q.tour.reason.startswith("走不到"))

    def test_opens_the_door_as_soon_as_it_is_in_the_way(self):
        q = self.q
        guard, door = Text("守衛", 1106, 354, 1180, 378), Text("打開青銅門", 1106, 400, 1210, 424)
        q.prompts.return_value, q.walker.step.return_value = [guard, door], "moving"
        self.world(40)
        q.body.hands.interact.assert_not_called()                          # 走得好好的：路過的門和人都不理
        q.walker.fails = 1
        self.assertIs(self.world(40), True)
        self.assertEqual(q.body.hands.interact.call_args.args[0], door)
        q.walker.atlas.forget.assert_called_once()                         # 撞出來的記號要擦掉
        q.walker.aim.assert_called_once()
        self.assertEqual(q.arrived, 0)

    def test_people_and_shops_on_the_way_are_left_alone(self):
        q = self.q
        q.walker.fails, q.walker.step.return_value = 3, "moving"
        q.prompts.return_value = [Text(text, 1106, 400, 1210, 424) for text in ("交談", "打開商店", "路過的旅客", "進入", "開啟寶箱")]
        self.world(40)
        q.body.hands.interact.assert_not_called()

    def test_hits_what_is_in_the_way_once(self):
        q = self.q
        q.walker.fails, q.walker.jam, q.walker.step.return_value = 2, ((280, 280), 2), "moving"
        for _ in range(3):
            self.world(40)
        q.body.hands.press.assert_called_once_with("attack")

    def test_tries_the_marker_again_after_the_lift(self):
        q, lift = self.q, Text("啟動升降梯", 1106, 400, 1210, 424)
        q._look_around(False, reason="走不到任務標記的位置")
        q.prompts.return_value = [lift]
        self.world(40)
        q.body.hands.interact.assert_called_once()
        self.assertTrue(q.tour.trial)
        q.walker.step.return_value = "moving"
        self.world(40)                                                     # 人在樓上，升降梯還在旁邊：不要又搭下去
        self.assertEqual(q.body.hands.interact.call_count, 1)
        self.now += 10
        self.world(33)
        self.assertIsNone(q.tour)                                          # 近了七公尺：走得通了

    def test_goes_on_looking_when_it_did_not_help(self):
        q, chat = self.q, Text("路過的旅客", 1106, 400, 1210, 424)
        q._look_around(False, reason="走不到任務標記的位置")
        q.prompts.return_value, q._wander = [chat], Mock(return_value=True)
        self.world(40)
        q.prompts.return_value, q.walker.step.return_value = [], "moving"
        self.world(40)
        self.now += 41
        self.world(39)
        self.assertIsNone(q.tour.trial)
        self.world(39)
        q._wander.assert_called_once()
        for _ in range(9):                                                 # 一直有東西可以碰，也不能一直找下去
            q._use(chat)
        self.assertLessEqual(q.tour.end, 1000 + 100 + 120)


class WaitingAndShopping(unittest.TestCase):
    def test_which_steps_need_real_time(self):
        for text in ("等待青鏃的進一步聯絡", "等待放生幫的進一步消息", "或許明天陶德就會聯絡我吧，誰知道呢……"):
            self.assertTrue(W.LATER.search(fold(text)), text)
        for text in ("在廠房外等候", "等待審判開始", "在廣場等待帕西提亞出現", "向買家打聽同行夥伴的消息"):
            self.assertFalse(W.LATER.search(fold(text)), text)

    def test_looks_around_before_calling_it_a_wait(self):
        for goal, empty, toured, blocked in (("在廠房外等候", 5, False, False), ("在廠房外等候", 6, True, True), ("等待青鏃的進一步聯絡", 5, False, True)):
            q = Quests(Mock())
            q.run.say, q.kind, q.goal, q.empty, q.toured, q.trips = Mock(), "side", fold(goal), empty - 1, toured, 2
            if blocked:
                with self.assertRaises(Blocked):
                    q._no_mark(Mock())
            else:
                self.assertTrue(q._no_mark(Mock()))
                self.assertTrue(q.tour.blind)

    def test_buying_is_left_to_the_player(self):
        shop = screen(("杜氏茶莊商店", 180, 26), ("蘇打豆汁", 500, 300), ("購買", 1300, 650))
        for goal, stops in (("前往星槎海，幫帕姆買蘇打豆汁", True), ("購買聯動繪本", True), ("尋找買家，與老婆婆交談", False), ("與帕姆交談", False)):
            q = Quests(Mock())
            q.run.say, q.goal = Mock(), fold(goal)
            if stops:
                with self.assertRaises(Blocked):
                    q._odd(shop)
                q.body.tap.assert_not_called()
            else:
                q._odd(shop)                                               # 一般的頁面：關掉
                q.body.back.assert_called_once()


class AfterTheStory(Session):
    """劇情說完跳出來的頁面（開始挑戰、交付）：沒有先點東西也要會按。"""
    def test_the_fight_page_after_a_long_talk(self):
        q = Quests(self.body)
        page = screen(("挑戰", 180, 30), ("開始挑戰", 1300, 650))
        with patch("bot.quest.clock.now", return_value=500.0):
            self.assertFalse(q._forward(page))                             # 不知道哪裡來的頁面：不按
            q.told = 490.0
            self.assertTrue(q._forward(page))
        self.assertEqual(self.actions(), ["開始挑戰"])


class LockedChapter(unittest.TestCase):
    """清單上「完成「…」後解鎖」的任務：做完別的之後再回頭看一次，沒有做完別的就不用重看。"""

    def setUp(self):
        self.q = q = Quests(Mock())
        q.kind, q.skipped, q.shut = "main", {"鎖著的", "卡住的"}, {"鎖著的"}

    def test_after_finishing_another_one_it_is_looked_at_again(self):
        q = self.q
        q.track = Mock(side_effect=[False, True])
        q._finished()
        self.assertTrue(q._another())
        self.assertEqual(q.skipped, {"卡住的"})                  # 卡住的不重試，只重看鎖著的
        self.assertEqual(q.track.call_count, 2)

    def test_nothing_finished_means_nothing_changed(self):
        q = self.q
        q.track = Mock(return_value=False)
        self.assertFalse(q._another())
        q.track.assert_called_once_with("main", again=False)
        self.assertIn("鎖著的", q.skipped)

    def test_still_locked_is_not_asked_forever(self):
        q = self.q
        def track(kind, again=False):
            if "鎖著的" not in q.skipped:                        # 又點開看了一次，還是鎖著
                q.skipped.add("鎖著的")
                q.shut.add("鎖著的")
            return False
        q.track = Mock(side_effect=track)
        q._finished()
        self.assertFalse(q._another())
        self.assertFalse(q._another())
        self.assertEqual(q.track.call_count, 3)


class NextQuest(unittest.TestCase):
    """一個任務做不下去，就先做下一個；主線也一樣。"""
    def quests(self, *turns):
        q = Quests(Mock())
        q.run.say, q._turn, q.name = Mock(), Mock(side_effect=turns), "仇寇啊"
        q.respond.home = Mock(return_value=object())
        return q

    def test_main_story_tries_the_next_one_and_still_says_why(self):
        q = self.quests(Blocked("要交出去的東西很珍貴"), True, False)
        q.goal, q.track = "交付信物", Mock(return_value=True)
        with self.assertRaises(Blocked) as stop:
            q.play("main")
        self.assertIn("珍貴", str(stop.exception))
        self.assertEqual(q._turn.call_count, 3)
        self.assertEqual(q.memo, {})                                       # 主線每次都要重新試，不記三天

    def test_main_story_waits_where_the_player_has_to_choose(self):
        q = self.quests(PlayerDecision("這裡的選項可能消耗資源，請你選"))
        q.track = Mock(return_value=True)
        with self.assertRaises(PlayerDecision):
            q.play("main")
        q.respond.home.assert_not_called()                                 # 畫面留在那裡

    def test_the_first_reason_is_kept_when_everything_fails_after_it(self):
        q = self.quests(Blocked("同一場戰鬥連輸 4 次"))
        q.track = Mock(side_effect=[True, Stuck("回不到大世界，沒辦法打開任務頁")])
        with self.assertRaises(Stuck) as stop:
            q.play("main")
        self.assertIn("連輸", str(stop.exception))

    def test_a_step_in_another_mode_is_passed_on_the_list(self):
        q = Quests(Mock())
        q.kind, q.run.say = "side", Mock()
        page = view(scene(None))
        page.texts = [Text("貨幣戰爭·入畫奇航", 613, 106, 850, 138), Text("• 試用貨幣戰爭新系統", 622, 169, 850, 195), Text("停止追蹤", 1040, 646, 1140, 670), Text("前往", 1290, 646, 1340, 670)]
        q.body.look.return_value, q.body.button = page, lambda v, words: next((t for t in v.texts if words.match(fold(t.text))), None)
        self.assertIsNone(q._pick(Text("貨幣戰爭·入畫奇航", 207, 537, 400, 569)))
        self.assertEqual(q.modes, ["貨幣戰爭·入畫奇航"])
        page.texts[1] = Text("• 真珠的委託", 622, 169, 850, 195)
        q.skipped.clear()
        self.assertIsNotNone(q._pick(Text("貨幣戰爭·入畫奇航", 207, 537, 400, 569)))

    def test_a_step_in_a_mode_we_can_play_is_not_passed(self):
        q = Quests(Mock())
        q.kind, q.run.say, q.games = "side", Mock(), {fold("貨幣戰爭"): Mock()}
        page = view(scene(None))
        page.texts = [Text("貨幣戰爭·入畫奇航", 613, 106, 850, 138), Text("• 試用貨幣戰爭新系統", 622, 169, 850, 195), Text("停止追蹤", 1040, 646, 1140, 670), Text("前往", 1290, 646, 1340, 670)]
        q.body.look.return_value, q.body.button = page, lambda v, words: next((t for t in v.texts if words.match(fold(t.text))), None)
        self.assertIsNotNone(q._pick(Text("貨幣戰爭·入畫奇航", 207, 537, 400, 569)))
        self.assertEqual(q.modes, [])
        page.texts[1] = Text("• 完成1次模擬宇宙", 622, 169, 850, 195)             # 這個還是不會
        self.assertIsNone(q._pick(Text("貨幣戰爭·入畫奇航", 207, 537, 400, 569)))


class AnotherMode(unittest.TestCase):


    def quests(self, *results):
        q = Quests(Mock())
        q.run.say, q.run.moment = Mock(), Mock()
        q.kind, q.name, q.words, q.goal = "side", "貨幣戰爭·入畫奇航", "貨幣戰爭·入畫奇航　試用貨幣戰爭新系統", fold("試用貨幣戰爭新系統")
        q.respond.home = Mock(return_value=True)
        self.game = Mock(side_effect=list(results))
        q.games = {fold("貨幣戰爭"): self.game}
        return q

    def test_plays_it_and_goes_on_with_the_quest(self):
        q = self.quests("", "", "")
        q.empty = q.arrived = 5
        self.assertTrue(q._play_game("貨幣戰爭"))
        self.assertEqual((q.empty, q.arrived, q.goal), (0, 0, fold("試用貨幣戰爭新系統")))
        q.respond.home.assert_called()
        for _ in range(2):                                           # 官方的步驟裡同一句話連著兩步：還是一樣就再打一場
            self.assertTrue(q._play_game("貨幣戰爭"))
        with self.assertRaises(Blocked) as stop:
            q._play_game("貨幣戰爭")
        self.assertNotIsInstance(stop.exception, Later)
        self.assertEqual(self.game.call_count, 3)

    def test_unfinished_match_is_not_remembered_as_stuck(self):
        q = self.quests("這次先玩到這裡（90 分鐘）")
        with self.assertRaises(Later) as stop:
            q._play_game("貨幣戰爭")
        q._pass_over(stop.exception)
        self.assertEqual(q.memo, {})                                  # 下次直接接著打，不用等三天
        self.assertEqual((q.left, q.halfway), ([], ["貨幣戰爭·入畫奇航"]))    # 不是要玩家處理的，這一項不算失敗
        q.track, q.body.hands = Mock(side_effect=[True, False]), Mock()
        q._turn, q.halfway = Mock(side_effect=Later("這一步要玩「貨幣戰爭」，這次先玩到這裡")), []
        self.assertTrue(q.play("side"))
        self.assertIn("下次接著做", q.run.say.call_args.args[0])

    def test_modes_we_cannot_play_are_still_passed(self):
        q = self.quests("")
        q.goal = fold("完成1次模擬宇宙")
        with self.assertRaises(Blocked):
            q._play_game("模擬宇宙")
        self.game.assert_not_called()

    def test_a_step_without_a_marker_is_played_from_the_guide(self):
        """「完成一場末日幻影挑戰」：大世界不一定有標記。點過兩次任務名稱還是沒有，就直接去打。"""
        q = self.quests("")
        q._play_game, q.walker, place = Mock(return_value=True), Mock(), Mock()
        q._camera = Mock(return_value=False)
        for _ in range(3):
            self.assertTrue(q._no_mark(place))
        self.assertEqual(q.body.hands.open.call_count, 2)
        q._play_game.assert_called_once_with("試用貨幣戰爭新系統")
        q._play_game.reset_mock()
        q.empty, q.blank = 2, clock.now()                              # 打完回來左上角還空著：看清楚是不是換下一步了再說
        self.assertTrue(q._no_mark(place))
        q.empty, q.blank, q.goal = 2, None, fold("與神秘的人偶對話")      # 一般的步驟照舊：轉一轉再找
        self.assertTrue(q._no_mark(place))
        q._play_game.assert_not_called()
        self.assertEqual(q.body.hands.turn.call_count, 2)

    def test_the_prompt_beside_the_person_starts_the_match(self):
        q = self.quests("")
        q._play_game = Mock(return_value=True)
        q._read_goal, q.checked = Mock(return_value=None), clock.now()
        place = Mock()
        place.marker.return_value = (900, 300, 2.0)
        q.prompts = Mock(return_value=[Text("貨幣戰爭", 978, 200, 1075, 224)])
        self.assertTrue(q._world(place))
        q._play_game.assert_called_once_with("貨幣戰爭")


class SideQuestOrder(unittest.TestCase):
    """虛構敘事、末日幻影還鎖著：先做會打開它們的支線（指南上寫「完成任務「遊辭巧飾」解鎖虛構敘事」），
    從頭到尾都在解謎的放最後，其他的照清單順序。"""

    def setUp(self):
        self.pages, self.at, self.stuck = [["外包工", "尋找失落的懷錶"], ["百變帕姆", "迷城追贓"], ["終末鼻菸膠捲", "遊辭巧飾"]], 0, set()
        self.q = q = Quests(Mock())
        q.run.say, q.respond.home = Mock(), Mock(return_value=True)
        q.body.layout.name, q.body.until = "pc", Mock(return_value=screen(("任務", 170, 27), ("全部任務", 180, 50)))
        q.body.look.side_effect = lambda *a: Mock(w=1560, layout=Mock(unit=1), page=self.at)
        q.body.drag.side_effect = lambda *a: setattr(self, "at", min(self.at + 1, len(self.pages) - 1))
        q._list_top = lambda: setattr(self, "at", 0)
        q._same_list = lambda old, new: old.page == new.page
        q._rows = lambda view: [("side", Text(name, 207, 100, 400, 130)) for name in self.pages[view.page]]
        q._pick = lambda row: q.skipped.add(fold(row.text)) if row.text in self.stuck else row
        q._follow = lambda row, again: row.text

    def test_the_quests_that_open_a_mode_go_first(self):
        q, done = self.q, []
        for _ in range(6):
            done.append(q.track("side"))
            q.skipped.add(fold(done[-1]))
        self.assertEqual(done, ["終末鼻菸膠捲", "遊辭巧飾", "尋找失落的懷錶", "百變帕姆", "外包工", "迷城追贓"])
        self.assertFalse(q.track("side"))

    def test_the_whole_list_is_only_searched_once(self):
        self.pages.pop()
        self.assertEqual(self.q.track("side"), "尋找失落的懷錶")
        drags = self.q.body.drag.call_count
        self.assertGreater(drags, 0)
        self.assertEqual(self.q.track("side"), "尋找失落的懷錶")             # 走到一半重新打開任務頁：還是同一個，不再整份找一遍
        self.assertEqual(self.q.body.drag.call_count, drags)

    def test_one_that_cannot_be_done_now_is_passed(self):
        self.stuck = {"終末鼻菸膠捲", "遊辭巧飾", "尋找失落的懷錶", "百變帕姆"}
        self.assertEqual(self.q.track("side"), "外包工")                    # 只剩解謎的也會做，不是不做

    def test_main_story_keeps_its_own_order(self):
        self.q._rows = lambda view: [("main", Text(name, 207, 100, 400, 130)) for name in self.pages[view.page]]
        self.assertEqual(self.q.track("main"), "外包工")
        self.q.body.drag.assert_not_called()

    def test_names_the_way_the_phone_reads_them(self):
        for name in ("遊辭巧飾", "遊辞巧飾", "遊辭巧飭", "終末鼻菸膠捲", "終末鼻菸膠卷", "終末鼻膠捲", "流光憶彩", "差分宇宙：方程式載入", "貨幣戰爭·入畫奇航"):
            self.assertTrue(W.UNLOCKS.match(fold(name)), name)
        for name in ("外包工", "零片酬導演", "差分宇宙", "終末", "貨幣戰爭", "熱砂假日"):
            self.assertFalse(W.UNLOCKS.match(fold(name)), name)
        for name in ("外包工", "迷城追贓", "迷城追腻", "熱砂假日", "熟砂假日", "零片酬導演•續", "鐘錶把戲：莫里斯", "「摺紙小鳥對對碰：正式版」", "庸人的容器•其二"):
            self.assertTrue(W.PUZZLES.match(fold(name)), name)
        for name in ("百變帕姆", "遊辭巧飾", "終末鼻菸膠捲", "貨幣戰爭·入畫奇航", "尋找走失的貓", "星海拾遺"):
            self.assertFalse(W.PUZZLES.match(fold(name)), name)

    def test_a_mode_opened_by_the_talk_is_played(self):
        """「聽遊辭跟你講一段刺激的故事」：步驟上沒有寫玩法的名字，對話完直接打開它的頁面。"""
        q = Quests(Mock())
        q.run.say, q.kind, q.goal, q._play_game = Mock(), "side", fold("聽遊辭跟你講一段刺激的故事"), Mock()
        page = screen(("虛構敘事", 180, 30), ("開啟故事", 1280, 650))
        q._odd(page)
        q._play_game.assert_not_called()                                   # 不會玩的照舊關掉
        q.body.back.assert_called_once_with(page)
        q.games = {fold("虛構敘事"): Mock()}
        q._odd(page)
        q._play_game.assert_called_once()
        q.kind = "event"
        q._odd(page)
        q._play_game.assert_called_once()


class WhereTheTargetIs(unittest.TestCase):
    """任務的地區名稱認得出來，才會照官方地圖走。"""

    def follow(self, *texts):
        q = Quests(Mock())
        q.run.say, q.kind, q._travel, q.link = Mock(), "main", Mock(return_value=False), "请前往翁法罗斯-永恒圣城奥赫玛"
        page = screen(*texts)
        page.texts.append(Text("開始追蹤", 1040, 646, 1140, 670))
        q.body.button = lambda v, words, *a: next((t for t in v.texts if words.match(fold(t.text))), None)
        q.body.look.return_value = page
        q._follow(page, False)
        return q

    def test_indoor_side_retry_keeps_the_tracked_quest(self):
        q = self.follow()
        q.kind = "side"
        q.body.tap.reset_mock()
        q._travel.reset_mock()
        page = screen(("尋人記・冷暖歲月", 710, 120), ("停止追蹤", 1060, 658), ("前往", 1300, 658))
        self.assertTrue(q._follow(page, True))
        q.body.tap.assert_called_once_with(page.texts[-1])
        q._travel.assert_called_once_with(10, pressed=1)

    def test_side_retry_without_travel_retracks(self):
        q = self.follow()
        q.kind = "side"
        q.body.tap.reset_mock()
        page = screen(("停止追蹤", 1060, 658))
        q._follow(page, True)
        self.assertEqual([c.args[0].text for c in q.body.tap.call_args_list], ["停止追蹤", "開始追蹤"])

    def test_a_place_cut_in_pieces_is_joined(self):
        """「翁法羅斯-「」「半神議院」黎明雲崖」分成兩段讀到：只拿前半段就查不到官方地圖。"""
        u = [Text("翁法羅斯-「", 613, 82, 705, 102), Text("半神議院」黎明雲崖", 712, 82, 880, 102), Text("200", 1100, 82, 1130, 102), Text("• 跟隨來古士", 622, 169, 850, 195)]
        q = self.follow()
        page = screen()
        page.texts = [*reversed(u), Text("開始追蹤", 1040, 646, 1140, 670)]
        q._follow(page, False)
        self.assertEqual(q.place, "翁法羅斯-「半神議院」黎明雲崖")
        self.assertEqual(q.link, "")                                   # 左上角寫的是前一步的地點，不能再用
        self.assertEqual(q._line([], 1), "")

    def test_a_name_cut_in_pieces_is_joined(self):
        q = Quests(Mock())
        q.run.say, q.kind = Mock(), "main"
        page = view(scene(None))
        page.texts = [Text("仇寇啊，", 613, 106, 720, 138), Text("且領受金血燒灼", 724, 107, 930, 139), Text("停止追蹤", 1040, 646, 1140, 670)]
        q.body.look.return_value, q.body.button = page, lambda v, words: next((t for t in v.texts if words.match(fold(t.text))), None)
        self.assertIsNotNone(q._pick(Text("仇寇啊，且領受", 207, 137, 400, 169)))
        self.assertEqual(q.name, "仇寇啊，且領受金血燒灼")

    def test_the_place_on_the_tracker_is_newer_than_the_quest_page(self):
        """換了一步、目標在別的地區：左上角寫「請前往翁法羅斯-「半神議院」黎明雲崖」，任務頁上次寫的還是奧赫瑪。"""
        q = Quests(Mock())
        q.guide, q.place = Mock(goal=None), "翁法羅斯-「永恆聖城」奧赫瑪"
        for link, places in (("請前往翁法羅斯-「半神議院」黎明雲崖", ("請前往翁法羅斯-「半神議院」黎明雲崖", q.place)), ("前往任務目標", ("", q.place)), ("", ("", q.place))):
            q.link = fold(link)
            with patch("bot.quest.Chart.here", return_value=True):
                q._aim(Mock())
            self.assertEqual(q.guide.mark.call_args.args, tuple(fold(p) if k == 0 else p for k, p in enumerate(places)))

    def test_tries_every_place_until_the_map_fits(self):
        from bot.trail import Guide
        guide = Guide.__new__(Guide)
        guide.forget, guide.body, guide._mark = Mock(), Mock(), Mock(side_effect=[False, True])
        self.assertTrue(guide.mark("請前往翁法羅斯-黎明雲崖", "", "翁法羅斯-奧赫瑪"))
        self.assertEqual([c.args[1] for c in guide._mark.call_args_list], ["請前往翁法羅斯-黎明雲崖", "翁法羅斯-奧赫瑪"])
        guide.forget.assert_called_once()
        guide._mark = Mock(return_value=False)
        self.assertFalse(guide.mark("", ""))
        guide._mark.assert_not_called()


class HowFar(unittest.TestCase):
    """標記上的公尺數偶爾會認錯（「94公尺」讀成「4公尺」）：連兩次差不多才相信。"""

    def walk(self, *meters, left=6):
        """照官方地圖走的時候，標記依序寫這些公尺數，路還剩 left 公尺。回傳每一次之後還有沒有照官方地圖走。"""
        q, seen, on = Quests(Mock()), list(meters), []
        q.kind, q.name, q.goal, q.run.trace = "side", "尋找失物", fold("調查第一個地點"), Mock()
        q._read_goal, q.prompts, q.track = Mock(return_value=None), Mock(return_value=[]), Mock(return_value=True)
        q.walker.step, q.walker.reset = Mock(return_value="moving"), Mock()
        q.guide = Mock(on=True, goal=None, left=left)
        q.guide.step.return_value = "go"
        q.guide.forget.side_effect = lambda: setattr(q.guide, "on", False)
        for far in seen:
            view = Mock()
            view.marker.return_value = (900, 300, far)
            q._world(view)
            on.append(q.guide.on)
        return q, on

    def test_one_wrong_number_does_not_throw_the_route_away(self):
        q, on = self.walk(94, 93, 4, 92, 91)
        self.assertEqual(on, [True] * 5)
        q.track.assert_not_called()                                    # 也不會以為突然變遠了，又傳送回原點
        self.assertEqual(q.meters, 91)
        self.assertEqual(self.walk(4, 94, 93)[1], [True] * 3)          # 第一次就認錯也一樣
        self.assertEqual(self.walk(94, 940, 93, 92)[1], [True] * 4)

    def test_arriving_still_hands_over_to_the_marker(self):
        q, on = self.walk(12, 8, 5, 3)
        self.assertEqual(on, [True, True, False, False])

    def test_behind_a_wall_it_keeps_following_the_map(self):
        """標記直線只有 4 公尺，可是隔著一面牆，照地圖還要繞 30 公尺。"""
        q, on = self.walk(12, 6, 4, 4, left=30)
        self.assertEqual(on, [True] * 4)
        q.walker.step.assert_not_called()

    def test_how_much_is_left(self):
        from bot.trail import Guide
        guide = Guide.__new__(Guide)
        guide.trail = None
        self.assertEqual(guide.left, 0)
        guide.trail = Mock(path=[(0, 0)] * 100, at=75)
        self.assertEqual(guide.left, 30)
        guide.trail.path = None
        self.assertEqual(guide.left, 0)

    def test_a_target_that_really_moved_is_looked_up_again(self):
        """有些任務每一步寫的字都一樣，做完一個標記就跳到很遠的下一個。"""
        q, on = self.walk(20, 18, 160, 159)
        self.assertEqual(on, [True, True, True, False])
        q.track.assert_called_once_with("side")
        self.assertEqual(self.walk(160, 159, 30, 29)[1], [True, True, True, False])      # 換成比較近的：原本那條路也不能再走

    def test_it_does_not_teleport_forever(self):
        q, _ = self.walk(160, 159)
        q.guide.on = False
        for _ in range(8):
            q.looked, view = False, Mock()
            view.marker.return_value = (900, 300, 160)
            q._world(view)
        self.assertLessEqual(q.track.call_count, 3)


class AnotherDoor(unittest.TestCase):
    """遊戲傳送到直線最近的傳送點，中間可能隔著牆：換一個真的走得到的。"""

    def setUp(self):
        from bot.trail import Guide
        free = np.zeros((40, 80), bool)
        free[5:35, 3:38] = free[5:35, 42:77] = True                    # 中間一道牆，左右兩塊不通
        from bot.tour import STEP
        sheet = Mock(x0=0, y0=0, number=350, anchors=[dict(x=36 * STEP, y=20 * STEP), dict(x=74 * STEP, y=20 * STEP), dict(x=60 * STEP, y=8 * STEP)])
        sheet.name, big = "2層", np.kron(free, np.ones((STEP, STEP), bool))
        sheet.walk = sheet.floor = big
        sheet.line = ~big & False
        self.sheet, self.guide = sheet, Guide.__new__(Guide)
        g = self.guide
        g.run, g.body, g.walker, g.chart, g.respond, g.tour = Mock(), Mock(), Mock(), Mock(), Mock(), Mock()
        g.goal, g.trail, g.again, g.moved, g.levels = (sheet, 45 * STEP, 20 * STEP), None, False, False, 2
        g.tour.start.return_value = g.tour.ride.return_value = True
        self.routes = [False, True]
        g._route = Mock(side_effect=lambda: self.routes.pop(0))

    def test_rides_to_the_door_with_a_way_through(self):
        self.assertTrue(self.guide.begin())
        sheet, door = self.guide.tour.ride.call_args.args
        self.assertIs(door, self.sheet.anchors[2])                     # 直線最近的是左邊那個，可是走不過去；右邊兩個挑路比較短的
        self.guide.chart.storey.assert_called_once_with("2層")
        self.assertEqual(self.guide.tour.start.call_args.args, (self.sheet, [(door["x"], door["y"])]))

    def test_does_not_move_when_the_first_one_works(self):
        self.routes = [True]
        self.assertTrue(self.guide.begin())
        self.guide.tour.ride.assert_not_called()

    def test_only_tries_once_and_gives_up_when_it_cannot_teleport(self):
        self.guide.tour.ride.return_value = False
        self.assertFalse(self.guide.begin())
        self.guide.respond.home.assert_called_once()
        self.assertIsNone(self.guide.goal)                             # 照原本的走法，跟著畫面上的標記
        self.guide.goal, self.guide.moved, self.routes = (self.sheet, 135, 60), True, [False]
        self.guide.forget = Mock()
        self.assertFalse(self.guide.begin())
        self.assertEqual(self.guide.tour.ride.call_count, 1)


def floors(chosen, *names):

    v = view(scene(None))
    v.image[:] = 180
    v.reader.read.return_value = texts = []
    for k, name in enumerate(names):
        x, y = 118, 570 + 74 * k
        v.image[y - 36:y + 37, x - 23:x + 24] = 238 if name == chosen else 117
        for dx in range(-12, 13, 4):
            v.image[y - 9:y + 10, x + dx:x + dx + 2] = 40 if name == chosen else 235
        texts.append(Text(name, x - 18, y - 12, x + 18, y + 12))
    return v


class WhichFloor(unittest.TestCase):
    """樓上樓下常有一模一樣的大廳，光看圖分不出來：看遊戲的地圖選的是哪一層。"""

    def test_reads_the_chosen_button(self):
        from bot.explore import Chart
        self.assertEqual(Chart.level(floors("1層", "2層", "1層")), 1)
        self.assertEqual(Chart.level(floors("2層", "2層", "1層")), 2)
        self.assertEqual(Chart.level(floors("-1層", "2層", "1層", "-1層")), -1)
        dim = floors("1層", "2層", "1層")
        dim.image[:] = dim.image // 2                                  # 換頁時整張變暗，一樣分得出來
        self.assertEqual(Chart.level(dim), 1)
        for v in (floors("", "2層", "1層"), floors(""), floors("1層", "說明", "星軌")):
            self.assertIsNone(Chart.level(v))

    def guide(self, level):
        from bot.trail import Guide
        g = Guide.__new__(Guide)
        g.run, g.body, g.chart, g.tour, g.maps, g.trail = Mock(), Mock(), Mock(), Mock(), Mock(), None
        g.chart.world.return_value, g.chart.level.return_value = "翁法羅斯", level
        g.body.still.return_value.layout.unit = 1
        g.sheets = {n: Mock(number=n) for n in (343, 342)}
        for n, name in ((343, "3層"), (342, "2層")):
            g.sheets[n].name = name
        g._floors = Mock(return_value=[(343, "3層"), (342, "2層")])
        g.maps.sheet = lambda number, name: g.sheets[number]
        g.tour.fit.return_value = .97, 1.5, 0, 0                       # 兩層這一塊畫得一樣，分數也一樣
        g._icon = Mock(return_value=(617, 356))
        return g

    def test_the_target_is_on_the_floor_the_map_shows(self):
        g = self.guide(2)
        self.assertTrue(g.mark("翁法羅斯-「浴血戰端」懸鋒城"))
        self.assertIs(g.goal[0], g.sheets[342])
        self.assertEqual(g.levels, 2)
        self.assertTrue(self.guide(None).mark("翁法羅斯-「浴血戰端」懸鋒城"))          # 看不到按鈕：照舊挑最像的
        self.assertTrue(self.guide(7).mark("翁法羅斯-「浴血戰端」懸鋒城"))             # 讀錯樓層：不能因此放棄

    def test_we_are_not_on_the_floor_of_the_target(self):
        """只拿目標那一層來對，人卻在別的樓層：以前兩層畫得像就會對錯，整段路都走偏。"""
        from bot.tour import Tour
        tour = Tour.__new__(Tour)
        tour.chart, tour.run, tour.respond, tour.body, tour.fit = Mock(), Mock(), Mock(), Mock(), Mock(return_value=(.97, 1.5, 0, 0))
        tour.chart.here.return_value, tour.chart.me.return_value, tour._remember = False, [(617, 356)], Mock()
        tour.chart.list.return_value.layout.unit = 1
        sheet = Mock(number=342)
        sheet.name = "2層"
        tour.chart.level.return_value = 3
        self.assertIsNone(tour.find_me([sheet]))
        tour.fit.assert_not_called()
        for level in (2, None):
            tour.chart.level.return_value = level
            self.assertIs(tour.find_me([sheet])[0], sheet)


if __name__ == "__main__":
    unittest.main()

class OldDaysRoute(unittest.TestCase):
    def setUp(self):
        q = self.q = Quests(Mock())
        q.title, q.name = "尋人記・舊日重現", "尋人記・冷暖歲月"
        q.goal, q.place, q.meters = "尋找尤利安", "磐岩鎮", 28

    def test_container(self):
        self.assertIn("藍色貨櫃", self.q._route_note())
        self.q.meters = 64
        self.assertFalse(self.q._route_note())

    def test_after_battle(self):
        for goal in ("瞭解被忘卻的往事", "了解被忘却的往事"):
            self.q.goal = goal
            self.assertIn("戰後", self.q._route_note())
            self.assertNotIn("貨櫃", self.q._route_note())

    def test_uncertain_or_wrong_location(self):
        for key, val in (("place", "行政區"), ("pending", ["重讀", 5]), ("blank", 0), ("title", "冒險鼴鼠隊")):
            with patch.object(self.q, key, val):
                self.assertFalse(self.q._route_note())


class GuardMemory(unittest.TestCase):
    def setUp(self):
        q = self.q = Quests(Mock())
        q.kind, q.title, q.goal = "side", "尋人記・舊日重現", fold("瞭解被忘卻的往事")
        q.walker = Mock()
        q._camera = Mock(return_value=False)

    def test_officer_is_the_objective(self):
        for name in ("銀鬃尉官", "银鬃尉官"):
            self.assertTrue(self.q._about(Text(name, 850, 420, 940, 440)))
        self.assertFalse(self.q._about(Text("尤利安", 850, 420, 940, 440)))

    def test_no_attack_before_dialogue_prompt(self):
        self.q.arrived = 0
        for _ in range(3):
            self.q._near(Mock())
        self.q.walker.nudge.assert_any_call(2)
        self.q.body.hands.press.assert_not_called()

    def test_other_objectives_do_not_inherit_the_exception(self):
        self.q.title = "尋人記・得閒飲茶"
        self.assertFalse(self.q._guard_memory())
        self.q.title, self.q.goal = "寻人记旧日重现", fold("擊敗敵人")
        self.assertFalse(self.q._guard_memory())


class TeaTable(unittest.TestCase):
    def setUp(self):
        self.q = Quests(Mock())
        self.q.kind, self.q.title, self.q.goal = "side", "尋人記・得閒飲茶", fold("品嚐杜老闆的新茶")
        self.owner = Text("杜老闆", 974, 408, 1050, 434)
        self.table = Text("調查", 974, 345, 1018, 371)

    def read(self, *items):
        v = view(scene(TEAL))
        v.reader.read.return_value = list(items)
        return self.q.prompts(v)

    def test_distance_and_lost_marker(self):
        self.q.meters = 0
        self.assertFalse(self.q._at_tea_table(None))
        self.assertTrue(self.q._at_tea_table((500, 300, 2)))
        self.q.meters = 2
        self.assertTrue(self.q._at_tea_table(None))
        self.assertFalse(self.q._at_tea_table((500, 300, 10)))

    def test_resume_with_only_minimap(self):
        self.q._fresh()
        v = Mock(target=(3, 4))
        self.assertTrue(self.q._at_tea_table(None, v))
        self.assertFalse(self.q._at_tea_table((500, 300, 10), v))
        v.target = None
        self.assertFalse(self.q._at_tea_table(None, v))

    def test_far_minimap_overrides_previous_distance(self):
        self.q.meters = 2
        self.assertFalse(self.q._at_tea_table(None, Mock(target=(50, 0))))

    def test_recheck_after_running_past_table(self):
        self.q.walker = Mock()
        self.q.meters = 2
        stopped = self.q.body.look.return_value
        stopped.marker.return_value = (500, 300, 11)
        self.q.prompts = Mock(return_value=[self.table])
        self.assertIsNone(self.q._stand_by(Mock(), self.table, True))
        stopped.marker.return_value = (500, 300, 2)
        self.assertIs(self.q._stand_by(Mock(), self.table, True), self.table)

    def test_missing_investigation_prompt(self):
        self.q.walker = Mock()
        self.q.arrived = 0
        for _ in range(3):
            self.q._near(Mock())
        self.q.walker.nudge.assert_any_call(2)
        self.q.body.hands.press.assert_not_called()

    def test_taste_not_shop(self):
        self.assertEqual(self.read(self.owner, self.table), [self.table])
        self.assertEqual(self.read(self.owner), [])
        self.assertFalse(self.q._about(self.owner))

    def test_find_owner_before_tasting(self):
        self.q.goal = fold("在金人巷尋找杜老闆")
        self.assertTrue(self.q._about(self.owner))
        self.assertIn(self.owner, self.read(self.owner, self.table))

    def test_other_chapters_unaffected(self):
        self.q.title = "尋人記・舊日重現"
        self.assertIn(self.owner, self.read(self.owner))


class InterruptedInteraction(unittest.TestCase):
    def setUp(self):
        self.q = q = Quests(Mock())
        q.respond = Mock()
        q._stalled = Mock(return_value=False)
        q.body.look.return_value = Mock(map=None, shutter=False, dark=True, fighting=False)
        q.last, q.opened = fold("調查"), clock.now()
        q.used[q.last] = 2
        q.meters = q.heard = 2
        q.spot = (450, 300)

    def turn(self, kind):
        self.q.respond.step.return_value = kind
        self.q._turn()

    def test_loading_then_dialogue(self):
        self.turn("loading")
        self.assertEqual(self.q.used[fold("調查")], 2)
        self.assertFalse(self.q.proof)
        self.turn("talk")
        self.assertEqual(self.q.used[fold("調查")], 0)

    def test_reconnect_drops_old_target(self):
        self.turn("reconnect")
        self.assertFalse(self.q.proof)
        self.assertIsNone(self.q.spot)
        self.assertEqual((self.q.meters, self.q.heard), (0, 0))
        self.turn("talk")
        self.assertEqual(self.q.used[fold("調查")], 2)

    def test_login_does_not_verify_previous_tap(self):
        self.turn("enter")
        self.assertFalse(self.q.last)
        self.assertFalse(self.q.proof)
        self.assertEqual(self.q.used[fold("調查")], 2)


class ReconnectBackoff(Session):
    def setUp(self):
        super().setUp()
        self.dialog = screen(("連線中斷", 780, 310), ("重新連線", 780, 540))

    def test_recheck_before_third_attempt(self):
        with patch.object(clock, "now", return_value=100) as now:
            for t in (100, 106, 112):
                now.return_value = t
                self.assertEqual(self.respond.step(self.dialog), "reconnect")
            self.assertEqual(self.actions(), ["重新連線"] * 2)
            now.return_value = 137
            self.respond.step(self.dialog)
            self.assertEqual(len(self.actions()), 3)

    def test_recovery_resets_backoff(self):
        with patch.object(clock, "now", return_value=100):
            self.respond.step(self.dialog)
            self.respond.step(self.dialog)
            world = screen()
            world.map = Mock()
            self.assertIsNone(self.respond.step(world))
            self.respond.step(self.dialog)
            self.assertEqual(len(self.actions()), 3)

    def test_disappearing_prompt_does_not_consume_attempt(self):
        self.gone(self.dialog)
        self.respond.step(self.dialog)
        self.assertFalse(self.sent)
        self.assertEqual(self.respond.reconnect_count, 0)

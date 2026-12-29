import math
import unittest
from pathlib import Path
import sys
from unittest.mock import Mock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from bot.badge import MAYBE, ON_MAP, ON_SCREEN, Badge
from bot.hands_phone import PhoneHands
from bot.layout import Touch
from bot.minimap import MiniMap, turn
from bot.body import PlayerDecision, Stuck
from bot.ocr import Text
from bot.quest import NOTHING, Blocked, Quests, Tracker
from bot.view import View, distance
from bot.walk import Walker
from bot.words import fold

GOLD = (250, 252, 215), (58, 42, 0), (217, 189, 83)
TEAL = (180, 240, 245), (5, 50, 55), (125, 178, 180)


def emblem(image, x, y, scale, look):
    """三層菱形：亮芯、暗圈、彩色圈。"""
    n = int(13 * scale) + 1
    left, top = int(round(x)) - n, int(round(y)) - n
    ys, xs = np.mgrid[top:top + 2 * n + 1, left:left + 2 * n + 1]
    r = (np.abs(xs - x) + np.abs(ys - y)) / scale
    part = image[top:top + 2 * n + 1, left:left + 2 * n + 1]
    for edge, color in ((11.5, look[1]), (10.5, look[2]), (5.6, look[1]), (2.9, look[0])):
        part[r < edge] = color


def scene(look=TEAL, seed=1):
    """有雜點的背景，左上角是追蹤中的任務圖示。"""
    rng = np.random.default_rng(seed)
    image = np.clip(rng.normal((70, 84, 96), 16, (720, 1560, 3)), 0, 255).astype(np.uint8)
    if look:
        emblem(image, 111.4, 247, 1, look)
    return image


def view(image, text="", score=.9):
    lay = Touch(1560)
    lay.left = lay.right = 64
    lay.sure = True
    reader = Mock()
    reader.line.return_value = text, score
    reader.read.return_value = []
    return View(image, lay, reader)


def arrow(image, x, y, way, size=3):
    """畫面外的指示旁邊那個淡黃色小箭頭：離圖示中心 23。"""
    cx, cy = x + 23 * math.sin(math.radians(way)), y - 23 * math.cos(math.radians(way))
    image[int(cy) - size:int(cy) + size + 1, int(cx) - size:int(cx) + size + 1] = (250, 235, 190)


class Distances(unittest.TestCase):
    def test_the_traditional_chinese_game_writes_the_unit_in_full(self):
        for text, want in (("17公尺", 17), ("2公尺", 2), ("128公尺", 128), ("17公R", 17), ("17公RX", 17), ("一17公尺", 17), ("-17公尺", 17), ("4尺", 4), ("4R", 4), ("17m", 17), ("17米", 17), ("1千公尺", 1000), ("1.2千公尺", 1200)):
            self.assertEqual(distance(text), want, text)

    def test_unsure_readings_are_not_guessed(self):
        """「4公尺」的公會認成 2，變成「42尺」；前面的數字沒認到就只剩「公尺」。"""
        for text in ("42尺", "32尺", "公尺", "行公尺", "", "BNRY", "任務"):
            self.assertIsNone(distance(text), text)

    def test_old_way_of_reading_also_knows_the_unit(self):
        v = view(scene(None))
        for text, want in (("17公尺", 17), ("2公尺", 2), ("35m", 35)):
            v.texts = [Text(text, 800, 250, 850, 268)]
            self.assertEqual(v.marker(), (825, 259, want))
        v.texts = [Text("103ms", 1412, 70, 1466, 88), Text("前往任務目標", 127, 295, 240, 317)]
        self.assertIsNone(v.marker())


class Icons(unittest.TestCase):
    def test_learned_from_the_tracker_and_found_elsewhere(self):
        for look in (GOLD, TEAL):
            image = scene(look)
            emblem(image, 706, 258, ON_SCREEN, look)
            badge = Badge.learn(image, 111.4, 247.4, 1)
            self.assertLess(math.hypot(badge.at[0] - 111.4, badge.at[1] - 247), 1.2)
            found = [f for f in badge.find(image, (0, 40, 1560, 690), ON_SCREEN) if f[1] > 200]
            self.assertEqual(len(found), 1)
            self.assertGreater(found[0][0], .8)
            self.assertLess(math.hypot(found[0][1] - 706, found[0][2] - 258), 2)

    def test_margin_measured_a_few_pixels_off(self):
        """手機的邊界是照小地圖的箭頭量的：箭頭朝右時會多量五個像素，以前整個圖示就認不到了。"""
        for off in (-6, -5, -3, 3, 5, 6):
            v = view(scene())
            v.layout.left = v.layout.right = 64 + off
            self.assertIsNotNone(v.badge, off)
            self.assertLess(math.hypot(v.badge.at[0] - 111.4, v.badge.at[1] - 247), 1.2, off)

    def test_nothing_tracked(self):
        self.assertIsNone(Badge.learn(scene(None), 111.4, 247.4, 1))
        self.assertIsNone(view(scene(None)).signs())
        white = scene(None)
        white[236:259, 100:123] = 240                       # 白色的字或圖示，不是彩色的
        self.assertIsNone(Badge.learn(white, 111.4, 247.4, 1))
        self.assertIsNone(Badge.learn(scene()[:200], 111.4, 247.4, 1))

    def test_marker_with_its_distance_below(self):
        image = scene(GOLD)
        emblem(image, 706, 258, ON_SCREEN, GOLD)
        v = view(image, "17公尺")
        x, y, meters = v.marker()
        self.assertEqual((round(x / 2), round(y / 2), meters), (353, 129, 17))
        self.assertIsNone(v.signs()[0].way)
        self.assertEqual(len(v.signs()), 1)                 # 左上角自己那個不算

    def test_unreadable_distance_is_still_a_place_to_walk_to(self):
        image = scene()
        emblem(image, 747, 251, ON_SCREEN, TEAL)
        v = view(image, "42尺", .6)
        self.assertIsNone(v.marker())
        self.assertEqual((v.signs()[0].meters, v.signs()[0].way), (None, None))

    def test_pointer_to_a_target_behind_has_an_arrow_and_no_distance(self):
        for way in (198, 90, 271, 350):
            image = scene()
            emblem(image, 555, 611, ON_SCREEN, TEAL)
            arrow(image, 555, 611, way)
            v = view(image, "17公尺")                        # 就算下面的景色認成了距離，也不能當成在視野裡
            self.assertIsNone(v.marker())
            self.assertLess(abs(turn(v.signs()[0].way, way)), 6)

    def test_last_spot_is_searched_first(self):
        image = scene()
        emblem(image, 747, 251, ON_SCREEN, TEAL)
        v = view(image, "4公尺")
        with patch.object(Badge, "find", autospec=True, side_effect=Badge.find) as find:
            self.assertEqual(v.marker((760, 260))[2], 4)
        self.assertEqual(find.call_count, 1)
        v = view(image, "4公尺")
        self.assertEqual(v.marker((1400, 600))[2], 4)       # 不在那附近就看整張


class OnTheMap(unittest.TestCase):
    """小地圖：圓心 (181, 126)、半徑 78。17 公尺外的目標畫在右上方 (39, -32)。"""
    def small(self, spot=(39, -32), look=GOLD, wall=None):
        image = scene(look)
        ys, xs = np.mgrid[:720, :1560]
        image[np.hypot(xs - 181, ys - 126) < 78] = (50, 50, 52)
        if wall is not None:
            image[60:195, 181 + wall:183 + wall] = (232, 232, 232)
        if spot:
            emblem(image, 181 + spot[0], 126 + spot[1], ON_MAP, look)
        tip = (np.abs(xs - 181) < 6) & (ys > 118) & (ys < 133)
        image[tip] = (2, 199, 255)
        return view(image)

    def test_target_is_where_the_icon_is(self):
        v = self.small()
        x, y = v.target
        self.assertLess(math.hypot(x - 39 * 60 / 78, y + 32 * 60 / 78), 1.5)
        self.assertEqual(v.signs(), [])                     # 小地圖上的不會被當成畫面上的標記

    def test_no_icon_no_target(self):
        self.assertIsNone(self.small(None).target)
        v = self.small()
        v.__dict__["badge"] = None
        self.assertIsNone(v.target)

    def test_icon_is_not_a_wall_but_the_wall_under_it_still_is(self):
        open_floor = self.small((30, 0), TEAL).map
        self.assertTrue(open_floor.floor()[60, 60 + 23])    # 圖示底下是路
        shut = self.small((30, 0), TEAL, wall=30).map
        reach = shut.floor()
        self.assertTrue(reach[60, 60 + 12])
        self.assertFalse(reach[60, 60 + 32:60 + 40].any())  # 牆從圖示底下穿過去，不能以為走得過去


class Turning(unittest.TestCase):
    def hands(self):
        b = Mock()
        b.installed.return_value = b.ready.return_value = b.touch.return_value = True
        b.foreground.return_value = "com.HoYoverse.hkrpgoversea"
        b.takeStop.return_value = False
        b.personAgo.return_value = -1
        hands = PhoneHands(b)
        hands.layout = Touch(1560)
        hands.layout.left = hands.layout.right = 64
        hands.layout.sure = True
        hands._size, hands._scale = (1560, 720), (1.0, 1.0)
        return hands, b

    def swiped(self, b):
        return [c.args[0][-2] - c.args[0][0] for c in b.touch.call_args_list]

    def test_finger_goes_the_way_you_want_to_look(self):

        hands, b = self.hands()
        self.assertTrue(hands.turn(-44))
        self.assertAlmostEqual(sum(self.swiped(b)), -564, delta=4)
        b.touch.reset_mock()
        self.assertTrue(hands.turn(44))
        self.assertAlmostEqual(sum(self.swiped(b)), 564, delta=4)

    def test_big_turns_take_several_swipes_inside_the_free_area(self):
        hands, b = self.hands()
        hands.turn(170)
        self.assertGreater(b.touch.call_count, 2)
        self.assertAlmostEqual(sum(self.swiped(b)), 170 / .078, delta=8)
        for call in b.touch.call_args_list:
            self.assertTrue(all(600 < x < 1250 for x in call.args[0][::2]), call.args[0])

    def test_stops_when_a_swipe_is_interrupted(self):
        hands, b = self.hands()
        b.touch.return_value = False
        with patch("bot.hands_phone.clock.wait"), patch.object(hands, "grab", return_value=(None, None)):
            hands._frame = (np.zeros((1, 1, 3)), None, (1.0, 1.0))
            self.assertFalse(hands.turn(170))
        self.assertFalse(hands.turn(float("nan")))

    def test_sensitivity_is_learned_from_the_minimap(self):
        hands, _ = self.hands()
        for _ in range(8):
            asked = 60.0
            hands.turned(asked, asked / hands.rate * .05)   # 這台手機一個像素只轉 .05 度
        self.assertAlmostEqual(hands.rate, .05, delta=.003)
        hands.turned(60, 900)                               # 離譜的不算
        hands.turned(5, 1)
        self.assertAlmostEqual(hands.rate, .05, delta=.003)

    def test_opposite_direction_is_noticed_after_two_turns(self):
        hands, _ = self.hands()
        hands.turned(60, -58)
        self.assertGreater(hands.rate, 0)                   # 一次可能是看錯
        hands.turned(60, -58)
        self.assertLess(hands.rate, 0)

    def test_walker_faces_the_target(self):
        body = Mock()
        yaw = [200.0]
        body.hands.turn.side_effect = lambda d: yaw.__setitem__(0, (yaw[0] + d) % 360)
        see = lambda: Mock(map=Mock(camera=lambda: yaw[0]))
        body.look.side_effect = see
        walker = Walker(body)
        left = walker.face(see(), 350)
        self.assertAlmostEqual(left, 75)                    # 一次最多轉 75 度
        body.hands.turned.assert_called_with(75, 75)
        walker.face(see(), 350)
        self.assertAlmostEqual(yaw[0], 350)
        body.hands.turn.reset_mock()
        walker.face(see(), 352)
        body.hands.turn.assert_not_called()


class VeryCloseAtTheEdge(unittest.TestCase):
    """標記在畫面兩邊時，公尺數常被隊伍清單蓋住一截（「323公尺」剩下「3公尺」）：先轉到正面再看一次，不是真的到了。"""

    def setUp(self):
        self.walker = Walker(Mock())
        self.walker.face, self.walker._go, self.walker._target = Mock(), Mock(return_value="moving"), Mock(return_value=(0, 0))
        self.walker.atlas = Mock()
        self.view = Mock(w=1560, h=720)
        self.view.map.camera.return_value = 10.0

    def test_faces_it_before_believing_it_has_arrived(self):
        step = lambda x, meters: self.walker.step(self.view, (x, 219, meters))
        self.assertEqual(step(1358, 3), "moving")
        way = self.walker.face.call_args.args[1]
        self.assertAlmostEqual(way, 44.7, delta=1)                   # 朝標記那邊轉
        self.assertEqual(step(790, 323), "moving")                   # 轉過去才看清楚，接著走
        self.walker._go.assert_called_once()
        self.assertEqual(step(790, 3), "near")                       # 在正面的就是真的到了
        self.assertEqual(self.walker.face.call_count, 1)

    def test_does_not_keep_turning_around(self):
        self.assertEqual([self.walker.step(self.view, (200, 219, 2)) for _ in range(4)], ["moving", "moving", "near", "near"])


class Steps(unittest.TestCase):
    """左上角三行字：任務名稱、這一步、連結。"""
    def setUp(self):
        self.quests = Quests(Mock())
        self.quests.body.hands.kind = "phone"

    def read(self, *lines):
        v = view(scene(GOLD))
        v.ink = lambda t: (240, 220, 180) if t.text.startswith(("請", "前往任", "前往售")) else (240, 240, 240)
        v.reader.read.return_value = [Text(text, x1, y - 13, x1 + 20 * len(text), y + 13) for text, x1, y in lines]
        self.seen = self.quests._tracker(v)
        return self.quests._tracked(v)

    def test_name_step_and_link(self):
        self.assertEqual(self.read(("仇寇啊，且領受金血燒灼", 127, 246), ("向阿格萊雅覆命", 129, 277), ("前往任務目標", 126, 306)),
                         (fold("仇寇啊且領受金血燒灼"), fold("向阿格萊雅覆命"), fold("前往任務目標")))
        self.assertEqual(self.read(("貨幣戰爭·入畫奇航", 127, 246), ("真珠的委託", 129, 277), ("前往售務目標", 125, 306))[1], fold("真珠的委託"))
        self.assertIn(fold("奧赫瑪"), self.read(("仇寇啊", 127, 246), ("向阿格萊雅覆命", 129, 277), ("請前往翁法羅斯-「永恆聖城」奧赫瑪", 128, 305))[2])

    def test_npc_name_plates_over_the_tracker_are_ignored(self):
        self.assertEqual(self.read(("仇寇啊", 126, 247), ("辛克爾", 312, 264), ("向阿格萊雅覆命", 129, 279), ("界種科室長", 303, 285), ("請前往翁法羅斯", 128, 307))[1], fold("向阿格萊雅覆命"))

    def test_lines_cut_in_pieces_are_joined(self):
        """真畫面：「貨幣戰爭·」「入畫奇航」、「請前往翁法羅斯-「永恆聖城」」「奧赫瑪」分成兩段，兩段的框還疊在一起。後半段沒接上就不知道是哪一區。"""
        title, goal, link = self.read(("貨幣戰爭·", 127, 246), ("入畫奇航", 217, 247), ("真珠的委託", 129, 277), ("請前往翁法羅斯-「", 128, 305), ("永恆聖城」奧赫瑪", 300, 306))
        self.assertEqual((title, goal), (fold("貨幣戰爭·入畫奇航"), fold("真珠的委託")))
        self.assertIn(fold("永恆聖城奧赫瑪"), link)
        self.assertEqual(self.seen.words, "貨幣戰爭·入畫奇航　真珠的委託")
        self.assertEqual(self.quests.words, "")                            # 只是讀，不會把字換上去（要 _read_goal 認定才換）

    def test_the_icon_read_as_a_letter_is_not_the_name(self):
        """名稱前面的圖示有時讀成「今1」：拿它當名稱的話，下面幾行都對不齊，會以為沒有任務。"""
        self.assertEqual(self.read(("今1", 99, 247), ("貨幣戰爭·入畫奇航", 124, 244), ("真珠的委託", 129, 277), ("前往任務目標", 126, 306))[:2],
                         (fold("貨幣戰爭·入畫奇航"), fold("真珠的委託")))
        self.assertEqual(self.read(("黎明啊", 127, 246), ("下山", 129, 277))[1], fold("下山"))      # 官方真的有這麼短的步驟

    def test_a_step_that_is_itself_called_going_somewhere(self):
        self.assertEqual(self.read(("尋找失物", 127, 246), ("前往控制室", 129, 277))[1:], (fold("前往控制室"), ""))
        self.assertEqual(self.read(("尋找失物", 127, 246), ("前往控制室", 129, 277), ("前往任務目標", 126, 306))[1], fold("前往控制室"))

    def test_small_misreadings_are_the_same_step_but_counts_are_not(self):
        same = self.quests._same_step
        for a, b in (("向阿格莱雅覆命", "向阿格莱雅花命"), ("向阿格莱雅覆命", "向阿格莱雅命"), ("试用货币战争新系统", "试用货币战事新系统")):
            self.assertTrue(same(a, b), (a, b))
        for a, b in (("寻找线索1/3", "寻找线索2/3"), ("调查第一个地点", "调查第二个地点"), ("前往大厅左侧", "前往大厅右侧"), ("与三月七交谈", "击败入侵的敌人")):
            self.assertFalse(same(a, b), (a, b))


class QuestList(unittest.TestCase):

    WHITE, CREAM, YELLOW, BLACK = (232, 228, 227), (238, 226, 207), (194, 181, 160), (28, 27, 28)

    def rows(self, *lines):
        v = view(scene(None))
        v.texts = [Text(text, x1, y - h / 2, x1 + 18 * len(text), y + h / 2) for text, x1, y, h, _ in lines]
        colors = {text: color for text, *_, color in lines}
        v.ink = lambda t: colors[t.text]
        quests = Quests(Mock())
        return [(kind, t.text) for kind, t in quests._rows(v)]

    def test_main_quests(self):
        self.assertEqual(self.rows(("開拓任務", 179, 97, 26, (220, 182, 93)), ("第四幕·第二節", 201, 137, 23, (202, 172, 100)), ("門扉之啟，王座之終", 201, 162, 31, self.CREAM),
                                   ("仇寇啊，且領受金血燒灼", 241, 217, 31, self.BLACK), ("翁法羅斯-「永恆聖城」奧赫瑪", 239, 247, 27, (153, 146, 128)), ("記憶是夢的開場白", 199, 323, 31, self.CREAM),
                                   ("不存在的鐵騎", 227, 379, 30, self.WHITE), ("流螢：萬火歸一", 226, 407, 23, self.YELLOW)), [("main", "仇寇啊，且領受金血燒灼"), ("main", "不存在的鐵騎")])

    def test_side_quests_start_almost_where_chapters_do(self):
        self.assertEqual(self.rows(("冒險任務", 179, 97, 26, (220, 182, 93)), ("外包工", 204, 152, 32, self.WHITE), ("匹諾康尼-朝露公館", 206, 180, 23, self.YELLOW), ("零片酬導演", 206, 231, 30, self.WHITE),
                                   ("匹諾康尼-克勞克影視樂園", 208, 260, 23, self.YELLOW), ("貨幣戰爭·入畫奇航", 207, 553, 31, self.BLACK), ("匹諾康尼-朝露公館", 205, 581, 27, (152, 141, 124))),
                         [("side", "外包工"), ("side", "零片酬導演"), ("side", "貨幣戰爭·入畫奇航")])


class AskingTheAI(unittest.TestCase):
    """請 AI 幫忙時，說清楚程式停在哪裡。"""
    def test_every_reason_comes_with_something_to_try(self):
        import re
        source = (Path(__file__).resolve().parents[1] / "app/bot/quest.py").read_text(encoding="utf-8")
        reasons = set(re.findall(r'self\._help\(view, "([^"]+)"', source))
        self.assertEqual(len(reasons), 8)
        for reason in reasons:
            q = Quests(Mock())
            q.helper, q.goal, q._moved = Mock(ready=True), "x", Mock(return_value=False)
            self.assertTrue(q._help(Mock(), reason))
            if any(label in reason for label in ("機關", "解謎", "不認得")):
                q.helper.solve.assert_not_called()
                q.run.ask.assert_called_once()
            else:
                self.assertGreater(len(q.helper.solve.call_args.kwargs["hint"]), 20, reason)


class Picking(unittest.TestCase):
    """清單上的名稱可能只露出一半，點開看到右邊的名稱才算數。"""
    def test_a_skipped_quest_is_recognised_even_when_its_row_is_cut_off(self):
        q = Quests(Mock())
        page = view(scene(None))
        page.texts = [Text("匹諾康尼-黃金的時刻", 620, 76, 800, 98), Text("屠宰場", 617, 108, 700, 138), Text("開始追蹤", 1260, 646, 1360, 670)]
        q.body.look.return_value, q.body.button = page, lambda v, words: next((t for t in v.texts if words.match(fold(t.text))), None)
        row = Text("盾干物", 204, 60, 260, 92)
        self.assertIs(q._pick(row), page)
        self.assertEqual(q.name, "屠宰場")
        q.skipped.add(fold("屠宰場"))
        self.assertIsNone(q._pick(row))
        self.assertTrue(q._passed("盾干物"))


class StillStuck(unittest.TestCase):
    """上次卡住的支線，還在同一步就先不做；玩家自己過了那一步，下次就接著做。"""
    def setUp(self):
        self.q = q = Quests(Mock())
        q.kind, q.name, q.goal, q.save = "side", "外包工", fold("解開房間裡的謎題"), Mock()
        q.run.say = self.say = Mock()
        with patch("bot.quest.clock.today", return_value=100):
            q._pass_over(Blocked("這裡打開了要解的機關，等了 6 分鐘沒有人處理"))
        self.fresh = Quests(Mock())
        self.fresh.kind, self.fresh.memo, self.fresh.save = "side", q.memo, Mock()

    def page(self, step):
        v = view(scene(None))
        v.texts = [Text("匹諾康尼-朝露公館", 611, 80, 760, 102), Text("外包工", 613, 106, 700, 138), Text("• " + step, 622, 169, 800, 195), Text("任務的說明文字", 617, 217, 900, 245), Text("開始追蹤", 1260, 646, 1360, 670)]
        self.fresh.body.look.return_value, self.fresh.body.button = v, lambda v, words: next((t for t in v.texts if words.match(fold(t.text))), None)
        return Text("外包工", 204, 136, 260, 168)

    def test_same_step_waits_for_the_player(self):
        row = self.page("解開房間裡的謎題")
        with patch("bot.quest.clock.today", return_value=101):
            self.assertIsNone(self.fresh._pick(row))
        self.assertEqual(self.fresh.later, ["外包工"])
        self.assertTrue(self.fresh._passed("外包工"))

    def test_goes_on_once_the_step_has_changed(self):
        row = self.page("向老闆回報")
        with patch("bot.quest.clock.today", return_value=101):
            self.assertIsNotNone(self.fresh._pick(row))
        self.assertEqual(self.fresh.memo, {})

    def test_tries_again_after_a_few_days(self):
        row = self.page("解開房間裡的謎題")
        with patch("bot.quest.clock.today", return_value=103):
            self.assertIsNotNone(self.fresh._pick(row))

    def test_our_own_trouble_is_not_remembered(self):
        self.q.memo.clear()
        self.q._pass_over(Stuck("按鈕一直沒有反應"))
        self.assertEqual(self.q.memo, {})


class Trips(unittest.TestCase):
    """同一步最多傳送兩次：官方地圖對不上位置時，再傳送也是到同一個地方。"""
    def test_two_trips_per_step(self):
        q = Quests(Mock())
        q._travel, q.guide = Mock(return_value=True), Mock(goal=None)
        q.guide.begin.return_value = False
        q._aim = Mock(return_value=False)
        self.assertEqual([q._go_there(Mock()) for _ in range(4)], [True, True, False, False])
        self.assertEqual(q._travel.call_count, 2)
        q._fresh()                                             # 換了一步才重新算
        self.assertTrue(q._go_there(Mock()))


class Finished(unittest.TestCase):
    """做完一個任務，左上角會整個空掉（名稱前面的圖示也不見）：過幾秒就去選下一個，不用等到「看不到標記」。
    字讀不到但圖示還在的另外測（test_step_kinds.py 的 Tally）。"""
    def test_an_empty_tracker_for_a_few_seconds_means_next(self):
        q, now = Quests(Mock()), [100.0]
        q.kind, q.goal, q._next = "side", "在广场寻找线索", Mock(return_value=True)
        with patch("bot.quest.clock.now", lambda: now[0]):
            q._tracker = Mock(return_value=NOTHING)
            for t in (100, 101, 103):
                now[0] = t
                self.assertIsNone(q._read_goal(Mock(badge=None)))
            q._tracker.return_value = Tracker("寻找失物", "在广场寻找线索", "", "尋找失物　在廣場尋找線索", ("在广场寻找线索",), "在广场寻找线索")       # 只是剛換場景，字還沒出來
            now[0] = 103.5
            self.assertIsNone(q._read_goal(Mock(badge=None)))
            q._tracker.return_value = NOTHING
            for t, calls in ((104, 0), (107, 0), (108.2, 1)):
                now[0] = t
                q._read_goal(Mock(badge=None))
                self.assertEqual(q._next.call_count, calls, t)
        self.assertEqual(q.goal, "")


class LookingAround(unittest.TestCase):
    """在附近找東西：只走是路的地方，走過的不再去，時間到就算了。"""
    def setUp(self):
        self.q = q = Quests(Mock())
        q.run.say, q._help = Mock(), Mock(return_value="求助")
        self.atlas = q.walker.atlas
        self.atlas.follow = Mock()
        self.atlas.seen[:], self.atlas.floor[:, 250:300] = 1, 1          # 一條從上到下的走道
        self.went = []

        def toward(view, spot):
            self.went.append(spot)
            self.atlas.put(*spot)
            return "near"
        q.walker.toward = Mock(side_effect=toward)

    def test_visits_the_floor_only_and_gives_up_after_one_round(self):
        self.q._look_around(False)
        self.assertEqual(self.q._wander(Mock()), "求助")
        self.assertGreater(len(self.went), 12)
        self.assertTrue(all(249 <= x <= 300 for x, y in self.went))
        self.assertIsNone(self.q.tour)
        self.assertTrue(self.q.toured)

    def test_without_a_marker_it_goes_on_to_track_again(self):
        self.q._look_around(True)
        self.assertIs(self.q._wander(Mock()), True)

    def test_stops_when_time_is_up(self):
        self.q._look_around(False)
        self.q.tour.end = -1
        self.q._wander(Mock())
        self.assertEqual(self.went, [])


class SkipIcon(unittest.TestCase):

    def test_found_further_to_the_side_in_a_film(self):
        v = self.frame(fast=False)
        image = np.roll(v.image, 170, 1)
        x, y = view(image).skip
        self.assertLess(math.hypot(x - 1344, y - 50), 4)

    def frame(self, skip=True, fast=True):
        """照真畫面量的線條自己畫一張（雲端測試的環境沒有 Pillow，用 NumPy 畫）。"""
        k, w, ink = 4, 6, (205, 200, 198)
        big = np.full((100 * k, 460 * k, 3), (96, 88, 92), np.uint8)
        ys, xs = np.mgrid[:100 * k, :460 * k]

        def line(*points):
            for (x1, y1), (x2, y2) in zip(points, points[1:]):
                dx, dy = x2 - x1, y2 - y1
                t = np.clip(((xs - x1) * dx + (ys - y1) * dy) / (dx * dx + dy * dy), 0, 1)
                big[(xs - x1 - t * dx) ** 2 + (ys - y1 - t * dy) ** 2 <= (w / 2) ** 2] = ink

        def filled(*points):
            inside = np.zeros(xs.shape, bool)
            for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
                if y2 != y1:
                    inside ^= (ys >= min(y1, y2)) & (ys < max(y1, y2)) & (xs < (x2 - x1) * (ys - y1) / (y2 - y1) + x1)
            big[inside] = ink

        if skip:
            x, y = 60 * k, 50 * k
            line((x - 10 * k, y - 8 * k), (x - 10 * k, y + 8 * k), (x + 5 * k, y), (x - 10 * k, y - 8 * k))
            filled((x - 4 * k, y - 4 * k), (x + 5 * k, y), (x - 4 * k, y + 4 * k), (x - 2 * k, y))
            line((x + 10 * k, y - 8 * k), (x + 10 * k, y + 8 * k))
        if fast:
            for x in (153 * k, 166 * k):
                line((x - 6 * k, 42 * k), (x - 6 * k, 58 * k), (x + 7 * k, 50 * k), (x - 6 * k, 42 * k))
        image = np.full((720, 1560, 3), (70, 66, 70), np.uint8)
        image[:100, 1114:1559] = big.reshape(100, k, 460, k, 3).mean((1, 3)).astype(np.uint8)[:, :445]
        return view(image)

    def test_found_where_the_real_one_is(self):
        x, y = self.frame().skip
        self.assertLess(math.hypot(x - 1174, y - 50), 4)

    def test_fast_forward_alone_is_not_skip(self):
        self.assertIsNone(self.frame(skip=False).skip)
        self.assertIsNone(self.frame(skip=False, fast=False).skip)


class OneAfterAnother(unittest.TestCase):
    """一個卡住就做下一個；主線在等玩家選、或連續好幾個都是程式的問題就停下來。"""
    def setUp(self):
        self.q = q = Quests(Mock())
        self.names = iter("甲乙丙丁戊己")
        q.respond.home = Mock(return_value=True)

        def track(kind, again=False):
            q.name = next(self.names, "")
            return bool(q.name)
        q.track = Mock(side_effect=track)

    def test_a_quest_that_needs_the_player_does_not_stop_the_others(self):
        self.q._turn = Mock(side_effect=[True, PlayerDecision("要你決定"), True, Stuck("按鈕沒有反應"), True, Blocked("打不贏"), False])
        with self.assertRaisesRegex(Stuck, "甲、乙、丙"):
            self.q.play("side")
        self.assertEqual(self.q.track.call_count, 4)

    def test_stays_where_it_is_when_the_dialogue_cannot_be_left(self):
        self.q._turn, self.q.respond.home = Mock(side_effect=PlayerDecision("要你選")), Mock(return_value=None)
        with self.assertRaises(PlayerDecision):
            self.q.play("side")
        self.assertEqual(self.q.track.call_count, 1)

    def test_three_failures_of_our_own_in_a_row_stop_everything(self):
        self.q._turn = Mock(side_effect=Stuck("按鈕沒有反應"))
        with self.assertRaisesRegex(Stuck, "按鈕沒有反應"):
            self.q.play("side")
        self.assertEqual(self.q.track.call_count, 3)

    def test_the_main_story_stops_for_the_player_and_for_our_own_failures(self):
        for trouble in (PlayerDecision("要你決定"), Stuck("按鈕沒有反應")):
            self.q._turn = Mock(side_effect=trouble)
            with self.subTest(trouble=trouble), self.assertRaises(type(trouble)):
                self.q.play("main")
        self.assertEqual(self.q.left, [])

    def test_every_blocked_main_quest_is_listed_with_the_first_reason(self):
        self.q._turn = Mock(side_effect=[Blocked("打不贏"), True, Blocked("走不到"), False])
        with self.assertRaisesRegex(Blocked, "「甲」打不贏.*乙"):
            self.q.play("main")
        self.assertEqual((self.q.left, self.q.memo), (["甲", "乙"], {}))


class Trying(unittest.TestCase):
    """互動：點了有反應的可以再點，沒反應的三次就算了，走遠了看到的同名互動是另一個。"""
    def setUp(self):
        self.q = Quests(Mock())
        self.prompt = Text("調查", 974, 408, 1018, 434)

    def seen(self):
        v = view(scene())
        v.reader.read.return_value = [self.prompt]
        return [t.text for t in self.q.prompts(v)]

    def test_three_useless_tries_then_give_up_until_we_move_away(self):
        for _ in range(3):
            self.assertEqual(self.seen(), ["調查"])
            self.q._use(self.prompt)
        self.assertEqual(self.seen(), [])
        self.q.walker.atlas.put(self.q.walker.atlas.x + 30, self.q.walker.atlas.y)
        self.assertEqual(self.seen(), ["調查"])

    def test_dialogue_after_the_tap_means_it_worked(self):
        q = self.q
        for _ in range(3):
            q._use(self.prompt)
        q.respond.step = Mock(return_value="talk")
        q.body.look.return_value = Mock(map=None, shutter=None)
        self.assertTrue(q._turn())
        self.assertEqual(self.seen(), ["調查"])

    def test_sits_down_only_when_the_quest_says_so(self):
        self.prompt = Text("坐下", 974, 408, 1018, 434)
        self.q.kind = "main"
        for goal, want in (("落座休息一下", True), ("坐到沙發上，等待躍遷開始", True), ("坐下，開始會談", True), ("前往預定餐桌就座", True),
                           ("與阿格萊雅交談", False), ("乘坐電梯，前往秘密艙段", False), ("返回休息室", False), ("前往基座艙段", False)):
            self.q.goal = fold(goal)
            self.assertEqual(self.seen(), ["坐下"] if want else [], goal)

    def test_never_more_than_twelve_times_in_one_step(self):
        for _ in range(12):
            self.q._use(self.prompt)
            self.q.used.clear()
        self.assertEqual(self.seen(), [])
        self.q._fresh()
        self.assertEqual(self.seen(), ["調查"])


class Pages(unittest.TestCase):
    """自己點開的頁面：交東西、開打。"""
    def setUp(self):
        self.q = Quests(Mock())
        self.q.body.button.side_effect = lambda v, words, low=.35: next((t for t in v.texts if words.match(fold(t.text))), None)
        self.q.name = "尋找失物"

    def page(self, *labels):
        v = view(scene(None))
        v.texts = [Text(t, 700, 600, 760, 626) for t in labels]
        return v

    def use(self):
        self.q._use(Text("艾絲妲", 974, 408, 1018, 434))

    def tapped(self):
        return [getattr(c.args[0], "text", c.args[0]) for c in self.q.body.tap.call_args_list]

    def test_hands_in_what_the_quest_asks_for(self):
        self.use()
        self.assertTrue(self.q._forward(self.page("交付道具", "機巧零件", "交付")))
        self.assertEqual(self.tapped(), ["交付"])

    def test_precious_things_are_left_to_the_player(self):
        self.use()
        page = self.page("交付道具", "星軌專票", "交付")
        with self.assertRaises(Blocked):                     # 這個支線先跳過，後面的照樣做
            self.q._forward(page)
        self.assertEqual(self.tapped(), [])
        self.q.body.back.assert_called_once_with(page)

    def test_only_pages_we_opened_ourselves(self):
        self.assertFalse(self.q._forward(self.page("開始挑戰")))
        self.assertEqual(self.tapped(), [])

    def test_stages_that_cost_stamina_are_not_started(self):
        self.use()
        self.assertFalse(self.q._forward(self.page("消耗開拓力 30", "開始挑戰")))
        self.assertTrue(self.q._forward(self.page("開始挑戰")))
        self.assertEqual(self.tapped(), ["開始挑戰"])


if __name__ == "__main__":
    unittest.main()

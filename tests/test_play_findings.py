import unittest
from unittest.mock import Mock, patch

import numpy as np

from test_video_recovery import screen       # 順便把 app 加進路徑
from bot import words as W
from bot.body import PlayerDecision
from bot.ocr import Text
from bot.minimap import RADIUS, MiniMap
from bot.quest import APART, MOVED, RECENT, SENT, STEADY, Blocked, Quests
from test_video_recovery import Session
from bot.words import fold


HERE = (25, 30, 95, 30), (95, 30, 95, 92), (30, 60, 30, 100)          # 原來那個地方的小地圖：三條邊界
THERE = (22, 95, 60, 22), (60, 22, 100, 80), (20, 45, 45, 45)         # 被送過去的地方
ELSEWHERE = (20, 20, 100, 100), (100, 20, 80, 40), (40, 80, 20, 100)  # 第三個地方


def minimap(*lines):
    """自己畫的小地圖：深色的地板、幾條白色邊界（x1, y1, x2, y2）、正中間一個藍色箭頭。"""
    n = 2 * RADIUS + 1
    patch = np.full((n, n, 3), (40, 42, 46), np.uint8)
    for x1, y1, x2, y2 in lines:
        for t in np.linspace(0, 1, 240):
            x, y = int(round(x1 + (x2 - x1) * t)), int(round(y1 + (y2 - y1) * t))
            patch[y - 1:y + 1, x - 1:x + 1] = 232
    patch[RADIUS - 4:RADIUS + 5, RADIUS - 4:RADIUS + 5] = (20, 190, 255)
    return MiniMap(patch)


class SamePlace(unittest.TestCase):

    def test_the_same_map_matches_and_another_does_not(self):
        here, again, there = minimap(*HERE), minimap(*HERE), minimap(*THERE)
        self.assertGreaterEqual(here.same_place(again), .99)
        self.assertLess(here.same_place(there), MOVED)
        self.assertLess(there.same_place(here), MOVED)

    def test_one_pixel_of_jitter_is_still_the_same_place(self):
        moved = minimap(*[(x1 + 1, y1 + 1, x2 + 1, y2 + 1) for x1, y1, x2, y2 in HERE])
        self.assertGreaterEqual(minimap(*HERE).same_place(moved), STEADY)

    def test_a_half_drawn_map_is_not_the_same_as_the_whole_one(self):
        """畫面淡入到一半時線比較少：和完整的那一張對不起來，所以要連兩張一樣才算數。"""
        self.assertLess(minimap(*THERE[:1]).same_place(minimap(*THERE)), STEADY)

    def test_a_part_hidden_by_an_icon_is_left_out_on_both_sides(self):

        whole, hidden = minimap(*HERE), minimap(*HERE)
        hidden._hide(np.fromfunction(lambda y, x: x > 75, (hidden.n, hidden.n)))          # 右邊一條被蓋住
        for a, b in ((whole, hidden), (hidden, whole)):
            self.assertGreaterEqual(min(a.overlap(b)), .99)                               # 只比兩張都看得到的地方

    def test_lines_missing_from_one_side_only_is_not_another_place(self):
        """線被別的東西擋掉（或還沒畫完）而不在圖示的範圍裡：一個方向對得上、一個對不上。兩個方向都對不上才是換了地方。"""
        whole, part = minimap(*HERE), minimap(*HERE[:1])
        found = whole.overlap(part)
        self.assertLess(min(found), MOVED)
        self.assertGreaterEqual(max(found), .99)
        self.assertLess(max(minimap(*HERE).overlap(minimap(*THERE))), MOVED)              # 真的不同的地方：兩邊都低

    def test_too_little_in_common_cannot_be_compared(self):
        hidden = minimap(*HERE)
        hidden._hide(np.fromfunction(lambda y, x: x > 30, (hidden.n, hidden.n)))          # 大半張都被蓋住
        self.assertIsNone(minimap(*HERE).overlap(hidden))
        self.assertIsNone(minimap(*HERE).same_place(hidden))

    def test_too_few_lines_cannot_be_compared(self):
        self.assertIsNone(minimap().same_place(minimap(*HERE)))
        self.assertIsNone(minimap(*HERE).same_place(minimap()))


def quests(kind="side"):
    q = Quests(Mock())
    q.run.say, q.kind, q._help = Mock(), kind, Mock(return_value="求助")
    q._read_goal, q.prompts, q.walker = Mock(return_value=None), Mock(return_value=[]), Mock()
    q.walker.atlas.x = q.walker.atlas.y = q.walker.atlas.age = 0
    q.walker.fails, q.walker.jam, q.walker.flee = 0, None, None
    q.body.hands.sticking = False
    return q


class Timed(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        clock = patch("bot.quest.clock.now", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)


class NoAnchorNearby(Timed):

    def test_official_wording(self):
        for text in ("傳送功能未開啟", "本劇情無法使用傳送", "目前狀態無法傳送"):
            self.assertTrue(W.NO_TRAVEL.match(fold(text)), text)
        self.assertTrue(W.NO_ANCHOR.match(fold("附近沒有可用傳送錨點")))
        for text in ("啟動界域定錨", "傳送", "前往", "傳送錨點", "界域定錨已啟動", "停止追蹤"):
            self.assertFalse(W.NO_TRAVEL.match(fold(text)) or W.NO_ANCHOR.match(fold(text)), text)

    def travel(self, words):
        q, go = Quests(Mock()), Text("前往", 1290, 646, 1340, 670)
        q.run.say, q.kind = Mock(), "side"
        page, told, world = screen(("導航", 180, 24), ("停止追蹤", 1090, 660)), screen((words, 780, 360)), screen()
        for v in (page, told):
            v.texts.append(go)
            v.close = (1448, 38)
        q.body.look.side_effect = [page, told, told, world]
        q.respond.step = Mock(side_effect=["page", "page", None])
        q.body.button = lambda v, words, *a: next((t for t in v.texts if words.match(fold(t.text))), None)
        q._door = Mock(return_value=False)                                 # 改傳送到旁邊的錨點另外測（EnteringFromOutside）
        return q, go, page

    def test_stops_pressing_and_remembers_it(self):
        for words, anchor in (("附近沒有可用傳送錨點", True), ("傳送功能未開啟", False)):
            with self.subTest(words=words):
                q, go, _ = self.travel(words)
                if anchor:
                    q.respond.step.side_effect = ["page", "page", "page", None]      # 沒有錨點那一句：試過旁邊的錨點之後重新看一次，再關地圖
                else:
                    q.body.look.side_effect = [v for k, v in enumerate(q.body.look.side_effect) if k != 2]
                self.assertFalse(q._travel(10))
                q.body.tap.assert_called_once_with(go)                     # 只按了一次
                q.body.back.assert_called_once()
                self.assertGreaterEqual(q.trips, 2)                        # 這一步不再試著傳送
                self.assertIs(q.no_anchor, anchor)

    def test_first_go_can_be_refused_on_map_or_world(self):
        for words, anchor in (("傳送功能未開啟", False), ("附近沒有可用傳送錨點", True)):
            for page_open in (True, False):
                with self.subTest(words=words, page_open=page_open):
                    q, go, page = self.travel(words)
                    q.guide, q.walker = Mock(), Mock()
                    told = screen((words, 780, 360))
                    if page_open:
                        told.texts.append(go)
                        told.close = (1448, 38)
                    q.body.look.side_effect = [told, screen()]
                    q.respond.step.side_effect = ["page", None] if page_open else [None]
                    self.assertTrue(q._go_there(page))
                    q.body.tap.assert_called_once_with(go)
                    q.guide.begin.assert_not_called()
                    self.assertEqual((q.trips, q.no_anchor), (2, anchor))

    def test_a_refusal_with_the_map_open_still_tries_a_nearby_anchor(self):

        for moved in (True, False):
            with self.subTest(moved=moved):
                q, go, page = self.travel("附近沒有可用傳送錨點")
                q.guide, q.walker, q._door = Mock(), Mock(), Mock(return_value=moved)
                told = screen(("附近沒有可用傳送錨點", 780, 360))
                told.texts.append(go)
                told.close = (1448, 38)
                q.body.look.side_effect, q.respond.step.side_effect = [told, screen()], ["page", None]
                self.assertTrue(q._go_there(page))
                q.body.tap.assert_called_once_with(go)
                q._door.assert_called_once()
                q.body.back.assert_not_called()
                self.assertEqual((q.no_anchor, q.trips), (True, 2))                # 送不到的記號照舊，也不算傳送過
                q.guide.begin.assert_not_called()                                  # 不照目標那張地圖找路

    def test_a_refusal_seen_after_the_map_closed_does_not_look_for_a_door(self):
        """地圖已經自己收起來了，沒有地方可以點旁邊的錨點：記下送不到，交給後面處理。"""
        q, go, page = self.travel("附近沒有可用傳送錨點")
        q.guide, q.walker = Mock(), Mock()
        q.body.look.side_effect, q.respond.step.side_effect = [screen(("附近沒有可用傳送錨點", 780, 360))], [None]
        self.assertTrue(q._go_there(page))
        q._door.assert_not_called()
        q.body.back.assert_not_called()                                    # 人在大世界，按返回會打開手機選單
        self.assertEqual((q.trips, q.no_anchor), (2, True))

    def test_after_a_refusal_the_map_is_closed_without_waiting(self):
        """被拒絕之後右邊的說明收起來、沒有「前往」了：不能當成地圖還在載入，多等好幾輪。"""
        q, go, _ = self.travel("傳送功能未開啟")
        q.body.look.side_effect = [screen(("導航", 180, 24), ("傳送功能未開啟", 780, 360)), screen()]
        q.respond.step.side_effect = ["page", None]
        with patch("bot.quest.Chart.here", return_value=True):
            self.assertFalse(q._travel(10, pressed=1))
        q.body.tap.assert_not_called()
        q.body.back.assert_called_once()
        self.assertEqual(q.body.look.call_count, 2)

    def test_it_is_not_counted_as_having_travelled(self):
        """以前回到大世界就當成送到了：照目標那張地圖開始找路，傳送次數也多算一次。"""
        q, go, page = self.travel("附近沒有可用傳送錨點")
        q.guide, q.walker = Mock(), Mock()
        self.assertTrue(q._go_there(page))
        q.guide.begin.assert_not_called()
        self.assertEqual(q.trips, 2)
        ok, _, page = self.travel("")
        ok.guide, ok.walker = Mock(), Mock()
        ok.body.look.side_effect, ok.respond.step = [screen()], Mock(side_effect=[None])
        self.assertTrue(ok._go_there(page))
        ok.guide.begin.assert_called_once()                                # 真的送過去的照舊
        self.assertEqual(ok.trips, 1)

    def test_a_target_on_another_map_is_passed_with_the_reason(self):
        q = quests()
        q.no_anchor, q.link = True, fold("請前往雅利洛-VI-歷史文化博物館")
        with self.assertRaises(Blocked) as stop:
            q._world(Mock(**{"marker.return_value": None}))
        self.assertIn("傳送錨點", str(stop.exception))
        q.body.hands.interact.assert_not_called()

    def test_a_marker_in_sight_is_followed_even_when_the_game_refused(self):

        q = quests()
        q.no_anchor, q.link, q.walker.step.return_value = True, fold("請前往雅利洛-VI-歷史文化博物館"), "moving"
        self.assertIs(q._world(Mock(**{"marker.return_value": (700, 300, 40)})), True)
        q.walker.step.assert_called_once()
        self.assertTrue(q.no_anchor)                                       # 沒有因此被當成傳送過

    def test_the_last_minimap_seen_in_the_world_is_kept(self):
        q = quests()
        q.walker.step.return_value = "moving"
        seen = Mock(**{"marker.return_value": (700, 300, 40)})
        q._world(seen)
        self.assertIs(q.where[0], seen.map)
        q._fresh()
        self.assertIs(q.where[0], seen.map)                                # 換了一步，人還是在同一個地方

    def test_a_target_on_this_map_is_walked_to(self):
        q = quests()
        q.no_anchor, q.link, q.walker.step.return_value = True, fold("前往任務目標"), "moving"
        self.assertIs(q._world(Mock(**{"marker.return_value": (700, 300, 40)})), True)
        q.walker.step.assert_called_once()

    def test_the_next_step_starts_clean(self):
        q = quests()
        q.no_anchor, q.shifted = True, ["调查", 2]
        q._fresh()
        self.assertEqual((q.no_anchor, q.shifted), (False, ["", 0]))


class EnteringFromOutside(Timed):

    def setUp(self):
        super().setUp()
        self.q = q = Quests(Mock())
        q.run.say, q.kind, q.walker, q.guide = Mock(), "side", Mock(), Mock()
        self.chart = chart = Mock()
        chart.middle.return_value = (700, 360)
        chart.known.return_value = []
        self.map = screen(("導航", 180, 24))
        self.world = self.arrived()
        q.where = minimap(*HERE), self.now                                     # 按「前往」之前，人在這裡
        chart.list.return_value = self.map
        q.chart = chart
        q.body.button = lambda v, words, *a: next((t for t in v.texts if words.match(fold(t.text))), None)
        self.taps = []
        q.body.tap.side_effect = lambda where, *a, **k: self.taps.append(where) or True

    def panel(self, *words):
        return screen(("導航", 180, 24), *[(w, 1290, 646 - 40 * k) for k, w in enumerate(words)])

    @staticmethod
    def arrived(*words, meters=46, place=THERE):
        """大世界的畫面。meters：任務標記寫幾公尺，None 是看不到標記。place：小地圖畫的是哪裡。"""
        v = screen(*[(w, 780, 360) for w in words])
        v.map = minimap(*place)
        v.marker = Mock(return_value=None if meters is None else (700, 300, meters))
        return v

    def test_takes_the_nearest_thing_that_can_send_you(self):
        q, chart = self.q, self.chart
        chart.guesses.return_value = [(300, 200), (720, 380), (900, 500)]          # 大的先；離正中間（目標）最近的是第二個
        q.body.look.side_effect = [self.panel("傳送"), self.world, self.world]
        q.respond.step = Mock(return_value=None)
        self.assertTrue(q._door())                                             # 觀察到位置變了
        self.assertEqual(self.taps[0], (720, 380))
        self.assertEqual(getattr(self.taps[1], "text", ""), "傳送")
        chart.learn.assert_called_once()
        q.guide.forget.assert_called_once()                                    # 記下的目標在室內那張圖上，不能照它找路
        q.walker.reset.assert_called_once()                                    # 走路記的牆是原來那個地方的
        self.assertIn("不當成送到了", q.run.say.call_args[0][0])               # 但不說是送到了
        self.assertFalse(q.no_anchor is False and q.trips == 3)

    def test_the_quests_own_button_is_not_pressed_again(self):
        """和任務標記疊在一起的那一個，點了跳出來的是任務的說明（停止追蹤、前往）：那一顆按了還是同一句話。"""
        q, chart = self.q, self.chart
        chart.guesses.return_value = [(705, 362), (760, 420)]
        q.body.look.side_effect = [self.panel("前往", "停止追蹤"), self.panel("傳送"), self.world, self.world]
        q.respond.step = Mock(return_value=None)
        self.assertTrue(q._door())
        self.assertEqual([getattr(t, "text", t) for t in self.taps], [(705, 362), (760, 420), "傳送"])

    def test_a_map_without_anything_goes_to_the_area_it_belongs_to(self):
        """室內那張圖上沒有能傳送的東西：換到清單上選著的那一區再找。"""
        q, chart = self.q, self.chart
        row = Text("行政區", 1300, 300, 1380, 326)
        chart.guesses.side_effect = [[], [(650, 330)]]
        chart.current.return_value, chart.areas.return_value = "行政區", [Text("城郊雪原", 1300, 250, 1400, 276), row]
        q.body.look.side_effect = [self.panel("傳送"), self.world, self.world]
        q.respond.step = Mock(return_value=None)
        self.assertTrue(q._door())
        self.assertEqual([getattr(t, "text", t) for t in self.taps], ["行政區", (650, 330), "傳送"])

    def test_gives_up_when_nothing_sends_you_and_only_tries_once(self):
        q, chart = self.q, self.chart
        chart.guesses.return_value = [(650, 330)]
        chart.current.return_value, chart.areas.return_value = "", []
        q.body.look.side_effect = [self.panel("商店")]
        self.assertFalse(q._door())
        self.assertEqual(self.taps, [(650, 330)])
        self.assertFalse(q._door())                                            # 這一步試過了
        self.assertEqual(self.taps, [(650, 330)])
        q._fresh()
        self.assertFalse(q.by_door)                                            # 換了一步才會再試

    def test_being_told_again_that_it_cannot_send_is_a_failure(self):
        q, chart = self.q, self.chart
        chart.guesses.return_value = [(650, 330)]
        chart.current.return_value, chart.areas.return_value = "", []
        told = screen(("導航", 180, 24), ("附近沒有可用傳送錨點", 780, 360))
        q.body.look.side_effect = [self.panel("傳送"), told]
        q.respond.step = Mock(side_effect=["page"])
        self.assertFalse(q._door())
        q.guide.forget.assert_not_called()

    def test_the_old_marker_in_the_same_place_is_not_an_arrival(self):

        q, chart = self.q, self.chart
        chart.guesses.return_value = [(650, 330)]
        still = self.arrived(meters=46, place=HERE)
        chart.list.side_effect = [self.map, still]                             # 試完之後地圖已經收起來了
        q.body.look.side_effect = [self.panel("傳送")] + [still] * 5
        q.respond.step = Mock(return_value=None)
        before = q.where
        self.assertFalse(q._door())
        q.guide.forget.assert_not_called()                                     # 路線不重設
        q.walker.reset.assert_not_called()
        self.assertIs(q.where, before)
        self.assertEqual(q.body.look.call_count, 5)                            # 一張說明、大世界看四次，不會一直看
        self.assertIn("不當成送到了", q.run.say.call_args[0][0])

    def test_a_real_change_of_place_needs_two_steady_looks(self):
        q = self.q
        there = self.arrived(place=THERE)
        q.body.look.side_effect = [there, there]
        q.respond.step = Mock(return_value=None)
        self.assertTrue(q._sent(12))
        self.assertEqual(q.body.look.call_count, 2)
        self.assertIs(q.where[0], there.map)                                   # 之後從新的地方算

    def test_one_look_alone_is_never_enough(self):
        """剛回到大世界那一張，小地圖還在淡入、線不完整：和傳送前對不起來，但不能就這樣算數。"""
        q = self.q
        fading = self.arrived(place=HERE[:1])                                  # 其實還在原地
        whole = self.arrived(place=HERE)
        q.body.look.side_effect = [fading, whole, whole, whole]
        q.respond.step = Mock(return_value=None)
        self.assertFalse(q._sent(12))

    def test_fading_in_at_the_new_place_waits_for_a_steady_map(self):
        q = self.q
        q.body.look.side_effect = [self.arrived(place=THERE[:1]), self.arrived(), self.arrived()]
        q.respond.step = Mock(return_value=None)
        self.assertTrue(q._sent(12))
        self.assertEqual(q.body.look.call_count, 3)

    def test_two_looks_with_something_in_between_are_not_two_in_a_row(self):

        q = self.q
        frames = [self.arrived(), screen(), self.arrived()] + [self.arrived(place=ELSEWHERE if k % 2 else THERE) for k in range(4)]
        q.body.look.side_effect = lambda *a: frames.pop(0)
        kinds = [None, "loading", None, None, None, None, None]
        q.respond.step = Mock(side_effect=lambda view: kinds.pop(0))
        self.assertTrue(q._sent(12))
        self.assertEqual(len(frames), 3)                                       # 第三張不算數，要到第四張（緊接著的兩張一樣）才是
        q.where = minimap(*HERE), self.now
        frames = [self.arrived(), screen(), self.arrived(place=ELSEWHERE), screen(), self.arrived()]
        kinds = [None, "page", None, "page", None]
        q.body.look.side_effect = lambda *a: frames.pop(0) if frames else screen()
        q.respond.step = Mock(side_effect=lambda view: kinds.pop(0) if kinds else "page")
        q.body.sleep.side_effect = lambda s: setattr(self, "now", self.now + s)
        self.assertFalse(q._sent(12))                                          # 每一張新地方後面都隔了別的頁面：始終沒有連兩張

    def test_a_map_partly_covered_twice_is_not_a_change_of_place(self):

        q = self.q
        covered = self.arrived(place=HERE)
        covered.map._hide(np.fromfunction(lambda y, x: x > 75, (covered.map.n, covered.map.n)))
        missing = self.arrived(place=HERE[:2])                                 # 或是有一條線被別的東西擋掉
        for seen in (covered, missing):
            q.body.look.side_effect = [seen] * 5
            q.respond.step = Mock(return_value=None)
            self.assertFalse(q._sent(12))

    def test_an_old_or_interrupted_baseline_is_not_used(self):
        """之前那張小地圖太舊，或中間有過劇情、戰鬥：人可能早就不在那裡了，不能拿來說「這次被送走了」。"""
        q = self.q
        q.where = minimap(*HERE), self.now - RECENT - 1
        q.body.look.side_effect = [self.arrived()] * 5
        q.respond.step = Mock(return_value=None)
        self.assertFalse(q._sent(12))
        for kind in ("talk", "scene", "fight", "loading"):
            q.where = minimap(*HERE), self.now
            q.body.look.side_effect, q.respond.step = [screen()], Mock(return_value=kind)
            q._stalled = Mock(return_value=False)
            q._turn()
            self.assertIsNone(q.where, kind)
        q.where = minimap(*HERE), self.now
        q.body.look.side_effect, q.respond.step = [screen()], Mock(return_value="page")     # 只是開了一頁：人沒有動
        q._go_there = Mock(return_value=True)
        q._turn()
        self.assertIsNotNone(q.where)

    def test_wherever_it_ends_up_it_is_never_called_an_arrival(self):
        """到的是哪一區、哪個錨點沒有東西可以核實：送到對的地方、錯的地方，結果都一樣，只有「位置變了」。"""
        for place in (THERE, ELSEWHERE):
            with self.subTest(place=place):
                q, go = Quests(Mock()), Text("前往", 1290, 646, 1340, 670)
                q.run.say, q.kind, q.walker, q.guide = Mock(), "side", Mock(), Mock()
                q.where = minimap(*HERE), self.now
                told = screen(("導航", 180, 24), ("附近沒有可用傳送錨點", 780, 360))
                told.texts.append(go)
                q.chart = chart = Mock()
                chart.middle.return_value, chart.known.return_value, chart.guesses.return_value = (700, 360), [], [(650, 330)]
                chart.list.return_value = screen(("導航", 180, 24))
                q.body.button = lambda v, words, *a: next((t for t in v.texts if words.match(fold(t.text))), None)
                q.body.tap.return_value = True
                landed = self.arrived(place=place)
                q.body.look.side_effect = [told, self.panel("傳送"), landed, landed, landed]
                q.respond.step = Mock(side_effect=["page", None, None, None])
                self.assertFalse(q._travel(10, pressed=1))
                self.assertEqual((q.no_anchor, q.trips), (True, 2))
                q.walker.reset.assert_called_once()                            # 位置變了：走路記的牆清掉
                self.assertIn("不當成送到了", q.run.say.call_args[0][0])

    def test_nothing_to_compare_with_is_not_an_arrival(self):
        """之前沒有在大世界看過小地圖（一開始就從任務頁按「前往」），或兩邊都沒有線可以比：不能說位置變了。"""
        for before, place in ((None, THERE), ((minimap(), self.now), THERE), ((minimap(*HERE), self.now), ())):
            with self.subTest(before=before is not None, lines=len(place)):
                q = Quests(Mock())
                q.run.say, q.kind, q.where = Mock(), "side", before
                q.body.look.side_effect = [self.arrived(place=place)] * 5
                q.respond.step = Mock(return_value=None)
                self.assertFalse(q._sent(12))

    def test_a_refusal_seen_in_the_world_comes_first(self):
        """地圖已經收起來才看到送不到的那句話：就算旁邊看得到標記，也是沒有被送走。"""
        for words in ("附近沒有可用傳送錨點", "目前狀態無法傳送"):
            with self.subTest(words=words):
                self.setUp()
                q, chart = self.q, self.chart
                chart.guesses.return_value = [(650, 330)]
                chart.list.side_effect = [self.map, self.arrived(words)]
                q.body.look.side_effect = [self.panel("傳送"), self.arrived(words), self.arrived(), self.arrived()]
                q.respond.step = Mock(return_value=None)
                self.assertFalse(q._door())
                q.guide.forget.assert_not_called()

    def test_loading_or_a_question_that_never_ends_is_given_up(self):

        for kind in ("loading", "confirm"):
            with self.subTest(kind=kind):
                q, began = self.q, self.now
                looks = []

                def look(*a):
                    looks.append(self.now)
                    self.now += 1
                    return screen()
                q.body.look.side_effect = look
                q.respond.step = Mock(return_value=kind)
                self.assertFalse(q._sent(12))
                self.assertLessEqual(self.now - began, 12 + SENT + 1)
                self.assertGreater(len(looks), 12)                             # 讀取中有多等，不是 12 秒就放棄

    def test_slow_loading_that_does_end_still_counts(self):
        q = self.q
        frames = [screen()] * 40 + [self.world, self.world]

        def look(*a):
            self.now += 1
            return frames.pop(0)
        q.body.look.side_effect = look
        q.respond.step = Mock(side_effect=["loading"] * 40 + [None, None])
        self.assertTrue(q._sent(12))

    def test_nothing_is_pressed_once_the_map_has_gone(self):
        """讀字的那兩三秒裡地圖自己收起來了：圖示和「傳送」都要在新截的一張上還在才點（Body.tap 的 on）。"""
        q, chart = self.q, self.chart
        chart.guesses.return_value = [(650, 330), (720, 380)]
        q.body.tap.side_effect = lambda where, *a, **k: self.taps.append((where, k.get("on"))) or False
        self.assertFalse(q._door())
        self.assertEqual(self.taps, [((720, 380), self.map)])                  # 離目標最近的那一個就沒有點出去，後面的也不試
        q.body.look.assert_not_called()

    def test_the_button_is_checked_on_the_frame_it_was_seen_in(self):
        q, chart = self.q, self.chart
        chart.guesses.return_value = [(650, 330)]
        chart.current.return_value, chart.areas.return_value = "", []
        panel = self.panel("傳送")
        seen = []

        def tap(where, *a, **k):
            seen.append((getattr(where, "text", where), k.get("on")))
            return not hasattr(where, "text")                                  # 圖示點得到；「傳送」那一顆在新畫面上已經不在了
        q.body.tap.side_effect = tap
        q.body.look.side_effect = [panel]
        q._sent = Mock()
        self.assertFalse(q._door())
        self.assertEqual(seen, [((650, 330), self.map), ("傳送", panel)])
        q._sent.assert_not_called()

    def test_not_for_events(self):
        self.q.kind = "event"
        self.assertFalse(self.q._door())
        self.chart.list.assert_not_called()

    def test_travel_tries_it_but_never_reports_success(self):
        q, go = Quests(Mock()), Text("前往", 1290, 646, 1340, 670)
        q.run.say, q.kind = Mock(), "side"
        page, told = screen(("導航", 180, 24), ("停止追蹤", 1090, 660)), screen(("附近沒有可用傳送錨點", 780, 360))
        for v in (page, told):
            v.texts.append(go)
        world = screen()
        world.map = object()
        q.body.look.side_effect = [page, told, world]
        q.respond.step = Mock(side_effect=["page", "page", None])
        q.body.button = lambda v, words, *a: next((t for t in v.texts if words.match(fold(t.text))), None)
        q._door = Mock(return_value=True)
        self.assertFalse(q._travel(10))
        q._door.assert_called_once()
        self.assertEqual((q.no_anchor, q.trips), (True, 2))                    # 位置變了也不算送到：送不到的記號照舊
        q.body.back.assert_not_called()


class ClosingTheMap(unittest.TestCase):

    def test_on_a_phone_the_cross_is_looked_at_again(self):
        q, page = Quests(Mock()), screen(("導航", 180, 24))
        page.close = (1448, 38)
        q.body.layout.name = "touch"
        q._shut(page)
        q.body.tap.assert_called_once_with((1448, 38), on=page)                # 叉叉還在才點（Body.tap 的 on）
        q.body.back.assert_not_called()

    def test_without_a_cross_or_on_a_computer_it_goes_back_as_before(self):
        for name, close in (("touch", None), ("desk", (1448, 38))):
            with self.subTest(layout=name):
                q, page = Quests(Mock()), screen(("導航", 180, 24))
                page.close, page.window_close = close, None
                q.body.layout.name = name
                q._shut(page)
                q.body.back.assert_called_once_with(page)
                q.body.tap.assert_not_called()


class PromptsThatChange(Timed):

    def setUp(self):
        super().setUp()
        self.q = quests()
        self.bed = Text("休息", 1106, 400, 1170, 424)

    def world(self, *prompts, meters=3):
        self.q.prompts.return_value = list(prompts)
        return self.q._world(Mock(**{"marker.return_value": (700, 300, meters)}))

    def test_what_is_still_there_is_pressed(self):
        q = self.q
        q.body.same.return_value = True
        self.assertIs(self.world(self.bed), True)
        self.assertEqual(q.body.hands.interact.call_args.args[0], self.bed)
        self.assertEqual(q.body.same.call_args.args[1], self.bed)          # 比的是那一行字
        self.assertEqual(q.total, {fold("休息"): 1})

    def test_what_changed_meanwhile_is_not_pressed(self):
        q = self.q
        q.body.same.return_value = False
        self.assertIs(self.world(self.bed), True)
        q.body.hands.interact.assert_not_called()
        self.assertEqual((q.total, q.used, q.arrived), ({}, {}, 0))         # 沒有點出去，不算點過，也不算「點了沒用」

    def test_wait_for_a_stable_prompt_even_after_two_misses(self):
        q = self.q
        q.body.same.side_effect = [False, False, False, True]
        for _ in range(3):
            self.world(self.bed)
        q.body.hands.interact.assert_not_called()
        self.world(self.bed)
        q.body.hands.interact.assert_called_once()
        self.assertEqual(q.shifted, ["", 0])

    def test_unstable_prompt_has_a_limit(self):
        self.q.body.same.return_value = False
        with self.assertRaises(Blocked):
            for _ in range(4):
                self.world(self.bed)
        self.q.body.hands.interact.assert_not_called()

    def test_another_prompt_in_between_starts_the_count_again(self):
        q, closet = self.q, Text("調查", 1106, 400, 1170, 424)
        q.body.same.return_value = False
        for prompt in (self.bed, self.bed, closet, self.bed, self.bed):
            self.world(prompt)
        q.body.hands.interact.assert_not_called()

    def test_a_door_must_still_be_there(self):
        q, door = self.q, Text("打開青銅門", 1106, 400, 1210, 424)
        q.walker.fails, q.walker.step.return_value, q.body.same.return_value = 1, "moving", False
        self.world(Text("守衛", 1106, 354, 1180, 378), door, meters=40)
        q.body.hands.interact.assert_not_called()
        self.assertEqual(q.arrived, 0)
        q.walker.atlas.forget.assert_not_called()
        q.body.same.return_value = True
        self.world(Text("守衛", 1106, 354, 1180, 378), door, meters=40)
        self.assertEqual(q.body.hands.interact.call_args.args[0], door)

    def test_two_with_the_same_name_take_turns(self):
        """以前每次都點上面那一個：問卷點了三次沒有用，下面的行李箱一次都沒點到。"""
        q = self.q
        form, case, talk = Text("調查", 1106, 354, 1170, 378), Text("調查", 1106, 400, 1170, 424), Text("交談", 1106, 446, 1170, 470)
        picked = []
        for _ in range(5):
            first = q._first([case, talk, form])
            picked.append(first)
            q.total[fold(first.text)] = q.total.get(fold(first.text), 0) + 1
        self.assertEqual(picked, [form, talk, case, talk, form])           # 點得少的先；同名的兩個輪流

    def test_the_same_name_a_few_steps_away_is_another_thing(self):
        q, key = self.q, fold("調查")
        q.tour = None
        q.used[key], q.total[key], q.places[key] = 3, 3, (0, 0, 0)
        self.assertTrue(q._worn(key))                                      # 站在原地：點過三次沒有用，不再點
        q.walker.atlas.x = APART + 1                                       # 走開四公尺
        self.assertFalse(q._worn(key))
        self.assertEqual(q.used[key], 0)
        q.used[key], q.total[key] = 3, 12
        self.assertTrue(q._worn(key))                                      # 整步最多十二次，不會沒完沒了


class NamingThePlayer(Session):

    def test_a_page_that_asks_for_a_name_is_left_to_the_player(self):
        for words in ("確認暱稱", "輸入名稱", "輸入名字……"):
            with self.subTest(words=words):
                with self.assertRaises(PlayerDecision):
                    self.respond.step(screen((words, 780, 300), ("確認", 780, 560)))
        self.assertEqual(self.actions(), [])

    def test_a_line_of_the_story_about_names_is_not_one(self):
        for words in ("首先，請輸入正確的名字。其次，我的秘密並不重要。", "暱稱大師線上取名", "想不出好暱稱"):
            with self.subTest(words=words):
                talk = screen((words, 780, 600))
                talk.more, talk.skip = True, None
                self.assertEqual(self.respond.step(talk), "talk")
                self.assertNotIn(self.respond.step(screen((words, 780, 600))), (None,))      # 沒有丟出要玩家決定

    def test_events_keep_their_own_rules(self):
        self.respond.event = True
        self.respond.step(screen(("輸入名稱", 780, 300), ("確認", 780, 560)))      # 活動頁由活動的流程處理，這裡不攔
        self.respond.step(screen(("確認選擇", 1300, 650)))

    def test_a_whole_page_that_wants_a_choice_is_left_to_the_player(self):
        """選主角的樣子：兩個人站著，只有一顆「確認選擇」。以前會當成劇情演出去點畫面。"""
        with self.assertRaises(PlayerDecision):
            self.respond.step(screen(("確認選擇", 1300, 650)))
        self.assertEqual(self.actions(), [])
        page = screen(("確認選擇", 1300, 650))
        page.close = (1448, 38)                               # 有叉叉的一般頁面照舊，由呼叫的人處理
        self.assertEqual(self.respond.step(page), "page")
        self.assertNotEqual(self.respond.step(screen(("請確認選擇的隊伍後出發", 780, 300), ("取消", 600, 560))), None)      # 句子裡剛好有這四個字的不算


if __name__ == "__main__":
    unittest.main()


class WaitingOnTheTreasureRoute(Timed):
    """找寶箱那邊等傳送的地方（explore.py 的 Chart.arrive）是同一種寫法：一直是讀取或確認視窗時也要會停。"""
    def setUp(self):
        super().setUp()
        patcher = patch("bot.explore.clock.now", side_effect=lambda: self.now)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_it_stops_too(self):
        from bot.explore import Chart
        for kind in ("loading", "confirm"):
            with self.subTest(kind=kind):
                body, began = Mock(), self.now

                def look(*a):
                    self.now += 1
                    return screen()
                body.look.side_effect = look
                chart = Chart(body, Mock(**{"step.return_value": kind}), {})
                self.assertFalse(chart.arrive(8))
                self.assertLessEqual(self.now - began, 8 + 60 + 1)
                self.assertGreater(body.look.call_count, 8)

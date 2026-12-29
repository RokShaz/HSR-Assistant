"""在附近找東西：先去最快走得到、還沒看過的地板；要切換時空才看得到的目標；沒有小地圖的地方。"""
import math
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from bot import clock
from bot import words as W
from bot.quest import Quests
from bot.respond import Responder
from bot.walk import Atlas, Walker
from bot.words import fold
from test_quest_signs import TEAL, scene, view


def land(*rooms, walls=()):
    """拼圖上的房間（左、上、右、下，離正中間幾格）和牆。"""
    atlas = Atlas()
    c = atlas.SIZE // 2
    atlas.seen[c - 60:c + 61, c - 60:c + 61] = 5
    for x1, y1, x2, y2 in rooms:
        atlas.floor[c + y1:c + y2 + 1, c + x1:c + x2 + 1] = 5
    for x1, y1, x2, y2 in walls:
        atlas.wall[c + y1:c + y2 + 1, c + x1:c + x2 + 1] = 5
        atlas.floor[c + y1:c + y2 + 1, c + x1:c + x2 + 1] = 0
    return atlas, (c, c)


class NearestFloor(unittest.TestCase):
    def walk(self, atlas, center, reach, far=4.6):
        """一直走到沒有下一塊為止，回傳走過的點。"""
        past, seen = np.zeros_like(atlas.bump), []
        rows, columns = np.ogrid[:atlas.SIZE, :atlas.SIZE]
        for _ in range(200):
            past |= np.hypot(rows - atlas.y, columns - atlas.x) <= far
            found = atlas.nearest(past, center, reach)
            if not found:
                return past, seen
            seen.append(found)
            atlas.put(*found[0])
        self.fail("走不完")

    def test_goes_to_the_closest_place_and_covers_the_whole_room(self):
        atlas, center = land((-20, -12, 20, 12))
        past, seen = self.walk(atlas, center, 48)
        self.assertLess(seen[0][1], 14)                                    # 先看旁邊的，不會一開始就跑到另一頭
        floor = atlas.floor > 0
        self.assertGreater((past & floor).sum() / floor.sum(), .95)
        self.assertTrue(all(atlas.floor[round(y), round(x)] for (x, y), _ in seen))

    def test_a_narrow_passage_is_not_missed(self):
        """走道只有六格寬（三公尺多）：固定的格點常常一個都沒有落在裡面。"""
        atlas, center = land((-10, -10, 10, 10), (11, -3, 40, 2))
        past, _ = self.walk(atlas, center, 48)
        self.assertTrue(past[center[1], center[0] + 38])

    def test_the_room_behind_the_wall_is_last_and_looks_far(self):
        atlas, center = land((-10, -10, 10, 10), (14, -10, 34, 10), walls=((11, -60, 13, 60),))
        past, seen = self.walk(atlas, center, 48)
        beyond = [k for k, ((x, _), _) in enumerate(seen) if x > center[0] + 13]
        self.assertEqual(beyond, list(range(beyond[0], len(seen))))         # 這一邊都看完了才去
        self.assertGreater(seen[beyond[0]][1], 100)

    def test_nothing_outside_the_radius(self):
        atlas, center = land((-40, -40, 40, 40))
        _, seen = self.walk(atlas, center, 15)
        self.assertTrue(all(math.dist(spot, center) <= 15.5 for spot, _ in seen))

    def test_no_floor_at_all(self):
        atlas, center = land()
        self.assertIsNone(atlas.nearest(np.zeros_like(atlas.bump), center, 48))


class OtherTime(unittest.TestCase):
    def setUp(self):
        self.time = 5000.0
        patcher = patch.object(clock, "now", lambda: self.time)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.q = q = Quests(Mock())
        q.kind, q.goal, q.link = "main", fold("尋找前進的道路"), fold("切換時空以顯示任務目標")
        q.body.hands.sticking = False                                       # 站著看到的；跑著看到的在 test_slow_phone 另外測

    def test_official_words(self):
        for text in ("奇跡典籍", "歐洛尼斯奇跡", "啟用泰坦神跡切換時空", "改變時空，見證真相"):
            self.assertTrue(W.TIME_BOOK.match(fold(text)), text)
        for text in ("典籍管理員", "時空旅人", "歐洛尼斯", "奇跡寶珠"):
            self.assertFalse(W.TIME_BOOK.match(fold(text)), text)

    def test_looks_for_the_book_before_travelling_away(self):
        self.assertTrue(self.q._no_mark(Mock()))
        self.assertTrue(self.q.tour.blind)
        self.q.body.hands.open.assert_not_called()
        self.q.tour = None                                                  # 走過一圈沒有找到：照原本的做法，不會再走一次
        self.q._no_mark(Mock())
        self.assertIsNone(self.q.tour)
        self.q.body.hands.open.assert_called_once_with("tracker")

    def test_after_using_the_book_the_marker_is_read_again(self):
        self.q._look_around(True)
        self.q.spot, self.q.empty = (3, 4), 2
        self.q._use(Mock(text="奇跡典籍"))
        self.assertIsNone(self.q.tour)
        self.assertEqual((self.q.spot, self.q.empty), (None, 0))
        self.assertGreater(sum(call.args[0] for call in self.q.body.sleep.call_args_list), 3)

    def world(self, meters, goal="尋找前進的道路", tour=None):
        q, book = self.q, Mock(text="奇跡典籍", y=400)
        q.goal, q.tour, q.checked, q._use = fold(goal), tour, self.time, Mock()
        q.prompts, q.spot = Mock(return_value=[book]), (800, 300)
        q.walker.step = Mock(return_value="moving")
        q._retry = Mock(return_value=True)
        q._world(Mock(marker=Mock(return_value=(800, 300, meters)), map=object()))
        return q._use.called

    def test_the_book_is_not_used_again_when_the_marker_is_there(self):
        self.assertFalse(self.world(5))                                     # 再按一次會切回去
        self.assertTrue(self.world(2))                                      # 標記就在典籍上
        self.assertTrue(self.world(5, "啟用歐洛尼斯奇跡切換時空"))             # 這一步就是要用它

    def test_a_blocked_way_may_still_use_it(self):
        tour = SimpleNamespace(blind=False, trial=None, reason="走不到任務標記的位置")
        self.assertTrue(self.world(20, tour=tour))


class NoMinimap(unittest.TestCase):
    """「該區域無法查看導航」：左上角看得到追蹤中的任務，就是沒有小地圖。"""
    def setUp(self):
        self.time = 5000.0
        patcher = patch.object(clock, "now", lambda: self.time)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.respond = Responder(Mock())

    def look(self, image, layout=None, **known):
        v = view(image)
        v.layout = layout or v.layout
        for name, value in {"close": None, "fighting": False, "more": False, "dark": False, "dim": False, **known}.items():
            v.__dict__[name] = value
        return v

    def test_waits_a_moment_before_believing_it(self):
        with patch("bot.respond.covered", return_value=False):
            first = self.look(scene(TEAL))
            self.assertIsNone(first.map)
            self.assertEqual(self.respond._step(first), "loading")           # 剛傳送過來，小地圖可能晚一點才出現
            self.assertFalse(first.layout.bare)
            self.time += 4
            second = self.look(scene(TEAL, 2), first.layout)
            self.assertIsNone(self.respond._step(second))
            self.assertIsNotNone(second.map)
            self.assertIsNone(second.target)
            later = self.look(scene(TEAL, 3), first.layout)                    # 之後馬上就認得
            self.assertIsNotNone(later.map)

    def test_not_in_a_dialogue_or_on_a_page(self):
        layout = self.look(scene(TEAL)).layout
        layout.bare = True
        self.assertIsNone(self.look(scene(None), layout).map)                # 對話時左上角的任務會收起來
        self.assertIsNone(self.look(scene(TEAL), layout, close=(1400, 40)).map)
        self.assertIsNone(self.look(scene(TEAL), layout, fighting=True).map)

    def test_not_during_an_activity(self):
        self.respond.event = True
        self.assertFalse(self.respond._no_minimap(self.look(scene(TEAL))))

    def test_goes_around_when_the_distance_stops_changing(self):
        walker = Walker(Mock())
        sticks = walker.body.hands.stick
        layout = self.look(scene(TEAL)).layout
        layout.bare = True
        ways, state, still = [], "moving", self.look(scene(TEAL), layout)
        for _ in range(400):
            self.time += .15
            state = walker.step(still, (780, 300, 20))                         # 一直是 20 公尺
            if state == "stuck":
                break
            ways.append(round(sticks.call_args.args[0]))
        self.assertEqual(state, "stuck")
        self.assertLess(self.time - 5000, 60)
        self.assertEqual(ways[0], 0)                                         # 標記在正前方：先直直走
        self.assertTrue(any(50 < way < 130 for way in ways) and any(-130 < way < -50 for way in ways))      # 左右都繞過


if __name__ == "__main__":
    unittest.main()

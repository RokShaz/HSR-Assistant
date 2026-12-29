"""真手機看一步要 .6～1 秒（截圖、讀字、算路），假遊戲以前只算截圖，這些問題測不出來：
撞牆了看不出來、看到互動的字時人已經跑過頭、找東西時互動的字在兩次看畫面中間就閃過去。"""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

from test_video_recovery import screen        # 順便把 app 加進路徑
from bot import clock
from bot.body import PlayerDecision
from bot.explore import Treasure
from bot.layout import Touch
from bot.quest import STRIDE, Quests
from bot.respond import Responder
from bot.trail import Trail
from bot.view import View
from bot.walk import Walker


class Slow(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.enterContext(patch.object(clock, "now", lambda: self.now))


class HittingAWall(Slow):
    def push(self, every, cells, steps=0):
        """每隔 every 秒看一次，這段時間走了 cells 格。回傳有沒有發現自己沒在動。"""
        walker = Walker(Mock())
        x = 280
        for _ in range(steps or 3 + int(1.2 / every)):
            walker.atlas.x, walker.atlas.y = round(x), 280
            if walker._frozen(self.now):
                return True
            self.now += every
            x += cells
        return False

    def test_a_wall_is_noticed_however_slow_the_phone_is(self):
        """以前只留 1.6 秒內的位置、又要隔 1.1 秒以上才比：一步 .8～1.1 秒、或超過 1.6 秒的手機永遠比不出來，一直推著牆走。"""
        for every in (.2, .35, .6, .8, .9, 1.0, 1.1, 1.3, 1.7, 2.2):
            with self.subTest(every=every):
                self.assertTrue(self.push(every, 0))

    def test_really_walking_is_not_a_wall(self):
        for every in (.2, .35, .6, .9, 1.3, 2.2):
            with self.subTest(every=every):
                self.assertFalse(self.push(every, 6 * every, 12))       # 快到時一小步一小步走，一秒也有六格以上

    def test_one_look_is_never_enough(self):
        self.assertFalse(self.push(.9, 0, 2))                           # 只看過兩次，隔不到 1.1 秒

    def test_standing_still_to_do_something_else_is_not_a_wall(self):
        """中間停下來跟人講話、看地圖：位置沒變是因為沒有在推。"""
        walker = Walker(Mock())
        for _ in range(4):
            self.assertFalse(walker._frozen(self.now))
            self.now += 4


class SeenWhileRunning(Slow):
    """看到「調查」的時候人還在跑。"""

    def setUp(self):
        super().setUp()
        self.q = q = Quests(Mock())
        q.body.layout, q.run.say = Touch(1560), Mock()
        self.atlas = q.walker.atlas
        self.atlas.follow = lambda found: None
        self.atlas.fine, self.atlas.blind = (280.0, 280.0), False
        q.walker.toward = Mock(side_effect=self.back)
        q.walker.aim = Mock()
        self.prompt = screen(("調查", 1150, 400)).texts[0]
        self.world = Mock(map=object())
        q.body.look.return_value = self.world
        self.away = 12.0                       # 站定的時候離剛才看到它的地方幾格
        q.prompts = lambda view: [self.prompt] if self.away < 4 else []

    def back(self, view, spot, fine=False):
        self.assertEqual(spot, (280.0, 280.0))                          # 走回看到它的那一點，不是現在站的地方
        self.assertTrue(fine)
        self.away -= 4
        return "moving"

    def test_goes_back_to_where_it_was_seen(self):
        self.assertIs(self.q._stand_by(Mock(map=object()), self.prompt, True), self.prompt)
        self.assertEqual(self.q.walker.toward.call_count, 3)

    def test_still_there_after_stopping(self):
        self.away = 2
        moved = screen(("調查", 1150, 430)).texts[0]
        self.q.prompts = lambda view: [moved]
        self.assertIs(self.q._stand_by(Mock(map=object()), self.prompt, True), moved)         # 點現在的位置，不是剛才的
        self.q.walker.toward.assert_not_called()

    def test_standing_still_already_costs_nothing(self):
        self.assertIs(self.q._stand_by(Mock(map=object()), self.prompt, False), self.prompt)
        self.q.body.look.assert_not_called()

    def test_gives_up_instead_of_tapping_an_empty_place(self):
        self.q.walker.toward = Mock(return_value="near")                # 走回原地了還是沒有
        self.assertIsNone(self.q._stand_by(Mock(map=object()), self.prompt, True))
        self.q.walker.toward = Mock(return_value="moving")
        self.assertIsNone(self.q._stand_by(Mock(map=object()), self.prompt, True))
        self.assertLessEqual(self.q.body.look.call_count, 12)
        self.q.body.hands.release.assert_called()

    def test_a_chest_we_ran_past_is_not_counted_as_opened(self):
        """開寶箱：跑過頭之後字不見了，以前會當成「按了就不見＝打開了」，多算一個。"""
        hunt = Treasure.__new__(Treasure)
        hunt.body, hunt.quests, hunt.run, hunt.opened = self.q.body, self.q, Mock(), 0
        chest, self.q._use = screen(("普通戰利品", 1150, 400)).texts[0], Mock()
        self.q.body.hands.sticking = True
        self.q.walker.toward = Mock(return_value="near")                # 走回去也沒看到
        seen = [[chest]]
        self.q.prompts = lambda view: seen.pop() if seen else []
        self.assertTrue(hunt.grab(Mock(map=object())))
        self.assertEqual(hunt.opened, 0)
        self.q._use.assert_not_called()
        views = [[], [chest], [chest]]                                  # 這次站定之後還在：按下去，字不見了才算
        self.q.prompts = lambda view: views.pop()
        self.assertTrue(hunt.grab(Mock(map=object())))
        self.assertEqual(hunt.opened, 1)
        self.q._use.assert_called_once_with(chest)

    def test_another_page_meanwhile_is_left_to_the_next_turn(self):
        self.q.body.look.return_value = Mock(map=None)
        self.assertIsNone(self.q._stand_by(Mock(map=object()), self.prompt, True))
        self.q.walker.toward.assert_not_called()


class ReadingWhileWalking(Slow):
    """離標記還遠、路也走得順：互動的字兩三秒看一次就好，省下來的時間才轉得過彎。"""

    def setUp(self):
        super().setUp()
        self.q = q = Quests(Mock())
        q.body.layout, q.run.say, q.run.trace = Touch(1560), Mock(), Mock()
        q.goal, q.spot, q.checked, q.guide = "前往某處", (700, 200), self.now - 1, None
        q.since, q.fought, q.respond.fights = self.now, 0, 0
        q.prompts = Mock(return_value=[])
        q.walker.step = Mock(return_value="moving")

    def walk(self, meters, **state):
        view = Mock(map=object(), target=None)
        view.marker.return_value = (700, 200, meters)
        self.q.heard = self.q.meters = meters
        for name, value in state.items():
            setattr(self.q, name, value)
        self.q.prompts.reset_mock()
        self.assertTrue(self.q._world(view))
        return self.q.prompts.called

    def test_far_away_the_prompts_are_not_read_every_step(self):
        self.assertFalse(self.walk(45))

    def test_close_by_or_in_trouble_they_are(self):
        self.assertTrue(self.walk(18))
        self.q.walker.fails = 1                                         # 撞到東西了：旁邊可能有門
        self.assertTrue(self.walk(45))
        self.q.walker.fails = 0
        self.q._read_goal = Mock(return_value=None)
        self.assertTrue(self.walk(45, checked=self.now - 3))            # 兩三秒還是看一次


    def test_following_the_official_map_does_not_need_the_marker(self):
        """照官方地圖走的時候看不到標記：不用每一步都重讀左上角、也不用把整張的字讀一遍找公尺數（真手機各要一秒）。"""
        q = self.q
        q.guide, q._read_goal = Mock(on=True, left=90), Mock(return_value=None)
        q.guide.step.return_value = "go"
        q.spot = None
        view = Mock(map=object(), target=None)
        view.marker.return_value = None
        self.assertTrue(q._world(view))
        q._read_goal.assert_not_called()
        q.prompts.assert_not_called()
        self.assertTrue(view.marker.call_args.kwargs["quick"])
        self.now += 2                                                   # 兩三秒還是照平常看一次
        self.assertTrue(q._world(view))
        q._read_goal.assert_called_once()
        q.prompts.assert_called_once()
        self.assertFalse(view.marker.call_args.kwargs["quick"])

    def test_no_icon_means_no_marker_without_reading_everything(self):
        view = View(np.full((720, 1560, 3), 90, np.uint8), Touch(1560), Mock())
        view.signs = lambda last=None: []
        self.assertIsNone(view.marker(quick=True))
        view.reader.read.assert_not_called()
        view.reader.read.return_value = []
        self.assertIsNone(view.marker())
        view.reader.read.assert_called()


class NotAnInterruption(Slow):
    """看一步要兩三秒不是中間去做了別的事。"""

    def test_a_blocked_route_is_still_noticed(self):
        trail = Trail.__new__(Trail)
        walker = Mock(best=1e9, fails=0)
        walker.toward.return_value = "moving"
        trail.body, trail.walker, trail.track, trail.grid, trail.spot = Mock(), walker, Mock(score=99), Mock(), (0, 0)
        trail.track.known.return_value, trail.track.where.return_value = True, (0, 0)
        trail.path, trail.fails, trail.last, trail.at, trail.best = [(k, 0) for k in range(60)], 0, self.now, 0, 0
        trail.gained, trail.limit = self.now, self.now + 500
        for step in range(12):                                          # 一步 2.4 秒，人一直在原地
            self.now += 2.4
            trail.step(Mock(map=object()))
            if trail.fails:
                break
        self.assertEqual(trail.fails, 1)
        self.assertLess(step, 8)
        trail.grid.block.assert_called_once()

    def test_the_same_odd_battle_frame_is_counted(self):
        """打到一半連續四次都讀到像付款的字：一次要看三四秒，也要算連續。"""
        respond = Responder(Mock())
        respond.body.button.return_value = None
        respond.fight_since = self.now
        page = screen(("NT$ 170", 900, 300))
        for _ in range(3):
            self.assertEqual(respond.protect_prompt(page, page.joined()), "loading")
            self.now += 4
        with self.assertRaises(PlayerDecision):
            respond.protect_prompt(page, page.joined())


class LookingAround(Slow):
    def test_short_runs_with_a_look_in_between(self):
        """一直推著搖桿跑的話，兩次看畫面中間跑出去八九公尺，旁邊的「交談」根本沒被看到。"""
        body = Mock()
        walker = Walker(body)
        walker.atlas.plan = lambda: (330, 280)
        walker.atlas.goal = (330, 280)
        view = Mock()
        view.map.route.return_value = (90, None)
        walker.stride = STRIDE
        self.assertEqual(walker._go(view, self.now, 30, 90), "moving")
        body.hands.stick.assert_called_once()
        self.assertLess(body.sleep.call_args.args[0], .6)
        body.hands.release.assert_called_once()                         # 推完放開，站著看
        body.reset_mock()
        walker.stride = None
        walker._go(view, self.now, 30, 90)
        body.hands.release.assert_not_called()                          # 平常邊跑邊看

    def test_searching_sets_it_and_takes_it_away(self):
        q = Quests(Mock())
        q.body.layout, q.run.say = Touch(1560), Mock()
        atlas, seen = q.walker.atlas, []
        atlas.follow, atlas.nearest = lambda found: None, lambda *a: ((300.0, 280.0), 20)
        atlas.fine, atlas.blind = (280.0, 280.0), False
        q.walker.toward = lambda view, spot, fine=False: seen.append(q.walker.stride) or "moving"
        q._look_around(True)
        self.assertTrue(q._wander(SimpleNamespace(map=object())))
        self.assertEqual(seen, [STRIDE])
        self.assertIsNone(q.walker.stride)


if __name__ == "__main__":
    unittest.main()

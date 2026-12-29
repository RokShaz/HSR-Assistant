"""找路中斷後，等新畫面再走。所有定位及操作都在本機模擬。"""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from bot.quest import Quests
from bot.tour import Tracker
from bot.trail import Guide
from bot.walk import Walker


class QuestRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.quest = q = Quests(Mock())
        q.prompts = Mock(return_value=[])
        q.respond.step = Mock(return_value=None)
        q.walker = Mock(fails=0, jam=None, flee=None)
        q.walker.step.return_value = "moving"
        q.guide = Guide(q, Mock(), {})
        q.guide.goal = object(), 250, 150
        q.guide.trail = Mock()
        q.guide.trail.step.return_value = "lost"
        q.guide.tour = Mock()
        q.guide.tour.find_me.return_value = None
        self.old = self.frame((270, 400, 25))
        q.body.look.return_value = self.old

    @staticmethod
    def frame(mark):
        view = Mock()
        view.read.return_value = []
        view.marker.return_value = mark
        return view

    def test_failed_map_search_discards_old_marker_and_resumes_on_new_frame(self):
        q = self.quest
        self.assertTrue(q._turn())
        q.guide.tour.find_me.assert_called_once()
        q.walker.step.assert_not_called()
        q.body.hands.release.assert_called()
        self.assertFalse(q.guide.on)
        q.walker.reset.assert_called_once()
        self.assertIsNone(q.spot)
        fresh = self.frame((690, 420, 32))
        q.body.look.return_value = fresh
        self.assertTrue(q._turn())
        fresh.marker.assert_called_once_with(None, quick=False)          # 沒有在照官方地圖走了：標記要好好找
        q.walker.step.assert_called_once_with(fresh, (690, 420, 32))

    def test_lost_without_marker_does_not_tap_tracker_from_previous_frame(self):
        q = self.quest
        self.old.marker.return_value = None
        self.assertTrue(q._turn())
        q.body.hands.open.assert_not_called()
        q.body.hands.turn.assert_not_called()
        self.assertFalse(q.guide.on)

    def test_failed_start_discards_far_marker_instead_of_opening_quest(self):
        q = self.quest
        q.kind, q.track = "main", Mock()
        self.old.marker.return_value = (510, 420, 140)
        q.guide.tour.find_me.return_value = (q.guide.goal[0], [(120, 110)])
        q.guide.tour.start.return_value = False
        self.assertTrue(q._turn())
        q.guide.tour.start.assert_called_once()
        q.track.assert_not_called()
        self.assertFalse(q.guide.on)

    def test_successful_recovery_keeps_new_route_and_skips_old_marker(self):
        q = self.quest
        q.guide.tour.find_me.return_value = (q.guide.goal[0], [(120, 110)])
        q.guide.tour.start.return_value = True
        q.guide._route = Mock(return_value=True)
        self.assertTrue(q._turn())
        self.assertTrue(q.guide.on)
        q.guide._route.assert_called_once()
        q.walker.step.assert_not_called()
        q.walker.reset.assert_not_called()

    def test_near_goal_still_uses_current_marker(self):
        q = self.quest
        q.guide.trail.step.return_value = "near"
        self.assertTrue(q._turn())
        q.walker.step.assert_called_once_with(self.old, (270, 400, 25))
        self.assertFalse(q.guide.on)


class TravelWaitTests(unittest.TestCase):
    def test_quest_stops_movement_before_loading(self):
        q = Quests(Mock())
        q.walker.way = 45.
        q.body.look.return_value = Mock(map=None, dark=True)
        def waiting(seconds):
            q.body.hands.release.assert_called()
            self.assertIsNone(q.walker.way)
        q.body.sleep.side_effect = waiting
        self.assertTrue(q._turn())
        q.body.sleep.assert_called_once()

    def test_travel_does_not_wait_forever_or_abandon_slow_load(self):
        for kind, steps, expected in [("loading", 12, True), ("loading", 60, False), ("confirm", 60, False)]:
            with self.subTest(kind=kind, steps=steps):
                q = Quests(Mock())
                now = [100.]
                def respond(view):
                    now[0] += 2.
                    return kind if now[0] <= 100. + steps * 2 else None
                q.respond.step = Mock(side_effect=respond)
                with patch("bot.quest.clock.now", side_effect=lambda: now[0]):
                    self.assertEqual(q._travel(10), expected)
                self.assertLessEqual(now[0], 170.)


class WalkerPauseTests(unittest.TestCase):
    def test_pause_releases_and_keeps_known_terrain(self):
        walker = Walker(Mock())
        atlas = walker.atlas
        atlas.bump[12, 13] = True
        atlas.wall[22, 23] = 1
        atlas.put(270., 320.)
        walker.trail.append((100., 270, 320))
        walker.way, walker.point, walker.flee = 90., (290, 320), (55., 102.)
        walker.pause()
        walker.body.hands.release.assert_called_once()
        self.assertIsNone(walker.way)
        self.assertIsNone(walker.point)
        self.assertIsNone(walker.flee)
        self.assertFalse(walker.trail)
        self.assertEqual(atlas.fine, (270., 320.))
        self.assertTrue(atlas.bump[12, 13])
        self.assertEqual(atlas.wall[22, 23], 1)

    def test_pause_does_not_predict_movement_or_register_a_wall_on_resume(self):
        walker = Walker(Mock())
        track = Tracker(Mock(), walker, 1.)
        track.base, track.sure = (0., 0.), 100.
        walker.atlas.put(265., 270.)
        walker.way, walker.atlas.pushed = 90., 100.1
        walker.trail.append((100., 265, 270))
        walker.pause()
        track.sheet.locate.return_value = (.92, 265., 270., 1.)
        view = Mock()
        view.map.camera.return_value = None
        view.map.route.return_value = (90., 0)
        with patch("bot.tour.clock.now", return_value=101.3), patch("bot.tour.map_look"):
            self.assertTrue(track.see(view.map))
            self.assertEqual(track.sheet.locate.call_args.args[2:4], (265., 270.))
            self.assertEqual(walker.toward(view, (303., 270.)), "moving")
        self.assertFalse(walker.blocks)
        self.assertFalse(walker.atlas.bump.any())
        self.assertEqual(walker.fails, 0)
        walker.body.hands.stick.assert_called_once()

"""任務路線必須等小地圖重新對上才繼續走。"""
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from bot.trail import Trail
from bot.tour import AHEAD, STILL, Tracker
from bot.walk import Walker


class TrailLocalizationTests(unittest.TestCase):
    def setUp(self):
        self.trail = Trail.__new__(Trail)
        self.track = self.trail.track = Tracker.__new__(Tracker)          # 知不知道自己在哪用真的判斷，只有比對的結果是假的
        self.track.sure, self.track.score = 100., .9
        self.track.see = Mock(side_effect=lambda found: self.track.score > STILL)
        self.track.where = Mock(return_value=(0., 0.))
        self.track.cell = Mock(side_effect=lambda x, y: (x, y))
        self.trail.body = Mock()
        self.trail.walker = Walker(self.trail.body)
        self.trail.walker.toward = Mock(return_value="go")
        self.trail.path = [(float(x), 0.) for x in range(0, 60, 10)]
        self.trail.at = self.trail.best = self.trail.fails = 0
        self.trail.last = self.trail.gained = 101.
        self.trail.limit = 200.
        self.view = SimpleNamespace(map=object())

    def step(self, now=101.):
        with patch("bot.trail.clock.now", return_value=now):
            return self.trail.step(self.view)

    def test_one_bad_picture_keeps_walking_on_the_predicted_position(self):
        """只有一兩張沒對上（特效、蓋到東西）：照跑的方向推算，不用停。"""
        self.track.score = 0.
        self.assertEqual(self.step(100. + AHEAD - .1), "go")
        self.trail.walker.toward.assert_called_once()
        self.trail.body.hands.release.assert_not_called()

    def test_grace_cannot_advance_the_route_or_report_arrival(self):
        self.track.score = STILL
        self.track.where.return_value = self.trail.path[-1]
        self.trail.walker.toward.return_value = "near"
        self.assertEqual(self.step(), "go")
        self.assertEqual((self.trail.at, self.trail.best), (0, 0))
        self.trail.body.hands.release.assert_called_once()
        self.track.score = .91
        self.assertEqual(self.step(101.1), "near")

    def test_grace_cannot_mark_a_route_blocked(self):
        self.track.score = 0.
        self.trail.grid = Mock()
        self.trail.walker.toward.return_value = "stuck"
        self.assertEqual(self.step(), "go")
        self.trail.grid.block.assert_not_called()
        self.assertIsNotNone(self.trail.path)
        self.assertEqual(self.trail.fails, 0)
        self.track.score = .9
        self.assertEqual(self.step(101.1), "go")
        self.trail.grid.block.assert_called_once()

    def test_no_route_to_follow_requires_a_new_location(self):
        self.track.score = 0.
        self.trail.path = None
        self.trail.plan = Mock(return_value=False)
        self.assertEqual(self.step(), "go")
        self.trail.plan.assert_not_called()
        self.trail.walker.toward.assert_not_called()
        self.trail.body.hands.release.assert_called_once()

    def test_real_walker_does_not_treat_reused_positions_as_a_wall(self):
        walker = self.trail.walker = Walker(self.trail.body)
        walker.atlas.put(265., 270.)
        walker.way = 90.
        walker.trail.append((100., 265, 270))
        self.track.cell.return_value = (303., 270.)
        self.track.cell.side_effect = None
        self.track.score = 0.
        self.view.map = Mock()
        self.view.map.camera.return_value = None
        self.view.map.route.return_value = (90., 0)
        self.assertEqual(self.step(101.15), "go")
        self.assertFalse(walker.blocks)
        self.assertFalse(walker.atlas.bump.any())
        self.assertFalse(walker.trail)
        self.assertEqual(walker.fails, 0)
        self.trail.body.hands.stick.assert_called_once()

    def test_recent_position_without_current_match_releases_movement(self):
        self.track.score = 0.
        self.assertEqual(self.step(100. + AHEAD + .1), "go")
        self.trail.body.hands.release.assert_called_once()
        self.trail.walker.toward.assert_not_called()
        self.track.where.assert_not_called()

    def test_at_confidence_threshold_does_not_use_stale_position(self):
        self.track.score = STILL
        self.assertEqual(self.step(100. + AHEAD + .1), "go")
        self.trail.walker.toward.assert_not_called()

    def test_missing_minimap_does_not_call_localizer(self):
        self.view.map = None
        self.track.see.side_effect = AssertionError("不應拿空畫面定位")
        self.assertEqual(self.step(), "go")
        self.track.see.assert_not_called()
        self.trail.body.hands.release.assert_called_once()

    def test_timeout_returns_lost_for_existing_recovery_path(self):
        self.track.see.return_value = False
        self.track.score = 0.
        self.assertEqual(self.step(110.), "lost")
        self.trail.walker.toward.assert_not_called()

    def test_repeated_position_gaps_do_not_turn_into_a_wall(self):
        self.trail.grid = Mock()
        for step in range(33):
            now = 100. + step * .5
            self.track.score = 0.
            if step % 16 == 0:
                self.track.score, self.track.sure = .9, now
            self.assertEqual(self.step(now), "go")
        self.trail.grid.block.assert_not_called()
        self.assertEqual(self.trail.fails, 0)
        self.assertEqual(self.trail.limit, 200.)
        self.assertEqual(self.trail.walker.since, 116.)
        self.trail.walker.toward.return_value = "stuck"
        self.assertEqual(self.step(116.5), "go")
        self.trail.grid.block.assert_called_once()

    def test_route_timeout_during_pause_does_not_change_passability(self):
        self.trail.grid = Mock()
        self.trail.limit = 102.5
        self.track.score = 0.
        self.assertEqual(self.step(102.), "go")
        self.track.score, self.track.sure = .95, 103.
        self.assertEqual(self.step(103.), "lost")
        self.trail.grid.block.assert_not_called()
        self.trail.walker.toward.assert_not_called()

    def test_current_match_resumes_movement_after_rejection(self):
        self.track.score = .1
        self.assertEqual(self.step(102.), "go")
        self.trail.walker.toward.assert_not_called()
        self.track.score = .9
        self.track.sure = 103.
        self.assertEqual(self.step(103.), "go")
        self.trail.walker.toward.assert_called_once()

"""從位置候選到行走，合成圖與替身只在本機測試。"""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from bot.guidemap import Sheet
from bot.minimap import MiniMap
from bot.patrol import Rounds
from bot.respond import Responder
from bot.tour import AHEAD, STILL, Tour, Tracker
from bot.walk import Walker


def task(kind=Tour, known=True):
    hunt = Mock()
    hunt.memo = {"scale": {"1": [1., 1.]}} if known else {}
    hunt.respond.home.return_value = True
    hunt.respond.step.return_value = None
    hunt.respond.fight_since = None
    hunt.grab.return_value = False
    hunt.walker = Walker(hunt.body)
    return kind(hunt, Mock())


class AnchorTests(unittest.TestCase):
    def setUp(self):
        pattern = np.where(np.random.default_rng(6).integers(0, 2, (121, 121)), 40, 240).astype(np.uint8)
        gray = np.full((300, 470), 40, np.uint8)
        gray[90:211, 40:161] = gray[90:211, 300:421] = pattern
        self.sheet = Sheet(1, "地形", gray, (0, 0))
        self.view = SimpleNamespace(map=MiniMap(np.repeat(pattern[..., None], 3, axis=2)))

    def test_remote_duplicate_does_not_depend_on_anchor_order(self):
        for spots in [[(100, 150), (360, 150)], [(360, 150), (100, 150)]]:
            with self.subTest(spots=spots):
                tour = task()
                tour.body.look.return_value = self.view
                self.assertFalse(tour.start(self.sheet, spots))
                self.assertIsNone(tour.track)
                self.assertEqual(tour.body.look.call_count, 4)

    def test_overlapping_windows_can_agree(self):
        tour = task()
        tour.body.look.return_value = self.view
        self.assertTrue(tour.start(self.sheet, [(102, 151), (100, 150)]))
        self.assertEqual(tour.track.where(), (100., 150.))

    def test_distinct_anchors_at_different_scales_are_ambiguous(self):
        tiles = np.where(np.random.default_rng(6).integers(0, 2, (21, 21)), 40, 240).astype(np.uint8)
        pattern = tiles.repeat(6, 0).repeat(6, 1)[:121, :121]
        gray = np.full((340, 670), 40, np.uint8)
        gray[110:231, 40:161] = pattern
        gray[50:292, 330:572] = pattern.repeat(2, 0).repeat(2, 1)
        sheet = Sheet(1, "地形", gray, (0, 0))
        tour = task(known=False)
        tour.body.look.return_value = SimpleNamespace(map=MiniMap(np.repeat(pattern[..., None], 3, axis=2)))
        self.assertFalse(tour.start(sheet, [(100, 170), (450, 170)]))
        self.assertIsNone(tour.track)
        self.assertNotIn("1", tour.memo["scale"])

    def test_empty_candidates_do_not_trigger_search(self):
        tour = task()
        self.assertFalse(tour.start(self.sheet, []))
        tour.body.look.assert_not_called()

    def test_stationary_zoom_can_recover_from_running_zoom_on_same_sheet(self):
        tiles = np.where(np.random.default_rng(6).integers(0, 2, (21, 21)), 40, 240).astype(np.uint8)
        gray = np.full((340, 670), 40, np.uint8)
        gray[90:258, 370:538] = tiles.repeat(8, 0).repeat(8, 1)
        sheet = Sheet(1, "地形", gray, (0, 0))
        tour = task(known=False)
        for scale in (.60, .75):
            offset = np.floor((np.arange(121) - 60) / scale).astype(int)
            sample = gray[170 + offset[:, None], 450 + offset[None, :]]
            tour.body.look.return_value = SimpleNamespace(map=MiniMap(np.repeat(sample[..., None], 3, axis=2)))
            tour.body.look.reset_mock()
            self.assertTrue(tour.start(sheet, [(450, 170)]), scale)
            self.assertLessEqual(tour.body.look.call_count, 4)
            np.testing.assert_allclose(tour.track.where(), (450., 170.), atol=1.5 if scale == .60 else 1.)
            self.assertAlmostEqual(tour.memo["scale"]["1"][0], scale, delta=.025)

    def test_two_low_scores_before_remeasuring_and_no_guess_on_failure(self):
        tour = task()
        tour.body.look.side_effect = [SimpleNamespace(map=None), self.view, self.view, self.view]
        with patch.object(self.sheet, "measure", return_value=(0., None)) as measure, \
             patch.object(self.sheet, "locate", return_value=(.01, 0., 0., 1.)):
            self.assertFalse(tour.start(self.sheet, [(100, 150)]))
        measure.assert_called_once()
        self.assertEqual(tour.memo["scale"]["1"], [1., 1.])
        self.assertIsNone(tour.track)

    def test_short_miss_and_conflicting_positions_do_not_relax_scale(self):
        tour = task()
        tour.body.look.return_value = self.view
        with patch.object(self.sheet, "measure", side_effect=AssertionError):
            self.assertFalse(tour.start(self.sheet, [(100, 150), (360, 150)]))
            with patch.object(self.sheet, "locate", side_effect=[(.1, 0., 0., 1.), (.91, 100., 150., 1.)]):
                self.assertTrue(tour.start(self.sheet, [(100, 150)]))

    def test_remeasurement_rejects_overlapping_scores_at_distant_anchors(self):
        tour = task()
        tour.body.look.return_value = self.view
        low = [(.10, 100., 150., 1.), (.15, 360., 150., 1.)]
        conflict = [(.91, 100., 150., .7), (.90, 360., 150., .9)]
        with patch.object(self.sheet, "measure", side_effect=[(.86, .7), (.85, .9)] * 2) as measure, \
             patch.object(self.sheet, "locate", side_effect=low * 2 + conflict * 2):
            self.assertFalse(tour.start(self.sheet, [(100, 150), (360, 150)]))
        self.assertEqual(measure.call_count, 4)
        self.assertIsNone(tour.track)
        self.assertEqual(tour.memo["scale"]["1"], [1., 1.])

    def test_rejected_scale_is_not_saved(self):
        tour = task(known=False)
        tour.body.look.return_value = self.view
        with patch.object(self.sheet, "measure", return_value=(.85, 1.0)):
            self.assertFalse(tour.start(self.sheet, [(100, 150), (360, 150)]))
        self.assertNotIn("1", tour.memo["scale"])

    def test_reacquire_after_conflicting_frame(self):
        tour = task(known=False)
        tour.body.look.return_value = self.view
        hits = [(.91, 100., 150., 1.), (.90, 360., 150., 1.),
                (.91, 100., 150., 1.), (.60, 360., 150., 1.)]
        with patch.object(self.sheet, "measure", return_value=(.88, 1.0)), \
             patch.object(self.sheet, "locate", side_effect=hits):
            self.assertTrue(tour.start(self.sheet, [(100, 150), (360, 150)]))
        self.assertEqual(tour.body.look.call_count, 2)
        self.assertEqual(tour.track.where(), (100., 150.))
        self.assertEqual(tour.memo["scale"]["1"][0], 1.)

    def test_missing_map_uses_no_location_or_measurement(self):
        tour = task(known=False)
        tour.body.look.return_value = SimpleNamespace(map=None)
        with patch.object(self.sheet, "measure", side_effect=AssertionError), \
             patch.object(self.sheet, "locate", side_effect=AssertionError):
            self.assertFalse(tour.start(self.sheet, [(100, 150)]))
        self.assertEqual(tour.body.look.call_count, 4)


class ReacquireTests(unittest.TestCase):
    def setUp(self):
        self.tour = tour = task()
        self.anchors = [{"id": k, "x": x, "y": 150} for k, x in enumerate((100, 130, 160, 190))]
        self.sheet = SimpleNamespace(anchors=self.anchors)
        tour.hunt.losses = 0
        tour.find_me = Mock(return_value=(self.sheet, [(100, 150)]))
        tour.start = Mock(side_effect=[False, True])
        tour.ride = Mock(return_value=True)

    def test_recovery_uses_one_working_anchor_then_confirms_new_map(self):
        tour = self.tour
        self.assertTrue(tour.recover([self.sheet], float("inf"), {1: 1}))
        tour.ride.assert_called_once_with(self.sheet, self.anchors[2])
        self.assertEqual(tour.start.call_args.args, (self.sheet, [(160, 150)]))

    def test_failed_teleport_cannot_reuse_a_stale_position(self):
        self.tour.ride.return_value = False
        self.assertFalse(self.tour.recover([self.sheet], float("inf")))
        self.tour.start.assert_called_once()
        self.tour.ride.assert_called_once()

    def test_cannot_resume_when_new_minimap_still_ambiguous(self):
        self.tour.start.side_effect = [False, False]
        self.assertFalse(self.tour.recover([self.sheet], float("inf")))
        self.tour.ride.assert_called_once()

    def test_no_teleport_after_deadline_or_when_already_recovering_a_ride(self):
        for end in (None, -1):
            self.tour.start.side_effect = [False]
            self.assertFalse(self.tour.recover([self.sheet], end))
        self.tour.ride.assert_not_called()

    def test_unknown_position_or_floor_cannot_trigger_travel(self):
        for found in (None, (self.sheet, [])):
            self.tour.find_me.return_value = found
            self.assertFalse(self.tour.recover([self.sheet], float("inf")))
        self.tour.ride.assert_not_called()


class LostRouteTests(unittest.TestCase):
    def test_lost_route_changes_only_the_failed_departure_and_goal(self):
        for anchors, goals, rides, visits in [
            ([600, 450], [660], [600, 450], [660, 660]),             # 換另一個定錨
            ([600], [660], [600, 600], [660, 660]),                  # 沒有更好的路，仍能重試
            ([600, 450], [660, 690], [600, 600], [660, 690, 660]),   # 同一定錨去別處不受影響
        ]:
            with self.subTest(anchors=anchors, goals=goals):
                points = [dict(id=x, kind="傳送", x=x, y=30) for x in anchors]
                points.extend(dict(id=x, kind="普通", x=x, y=30, how="open", task=False) for x in goals)
                sheet = Sheet(1, "長廊", np.full((60, 720), 40, np.uint8), (0, 0), points)
                tour = task()
                tour.hunt.losses = 0
                tour.track = Mock()

                def start(sheet, spots):
                    tour.track.where.return_value = spots[0]
                    return True

                tour.start = start
                tour.ride = Mock(return_value=True)
                tour.recover = Mock(side_effect=lambda *_: start(sheet, [(30, 30)]))
                tour.go = Mock(side_effect=["lost"] + ["open"] * len(goals))
                self.assertEqual(tour.floor(sheet, [(30, 30)], float("inf")), 0)
                self.assertEqual([c.args[1]["id"] for c in tour.ride.call_args_list], rides)
                self.assertEqual([c.args[3]["id"] for c in tour.go.call_args_list], visits)
                tour.recover.assert_called_once()


class TravelTests(unittest.TestCase):
    def test_waiting_for_localization_does_not_fence_off_an_open_route(self):
        for kind in (Tour, Rounds):
            with self.subTest(kind=kind.__name__):
                tour, grid = task(kind), Mock()
                tour.track = Mock(score=0., sure=100.)
                tour.track.where.return_value = (100., 150.)
                tour.patch = Mock(return_value=[])
                tour.walker.toward = Mock(return_value="moving")
                now = [99.5]

                def frame():
                    now[0] += .5
                    tour.track.score = 0.
                    if now[0] in (100., 108., 116.):
                        tour.track.sure, tour.track.score = now[0], .9
                    tour.track.known.return_value = now[0] - tour.track.sure <= AHEAD
                    return SimpleNamespace(map=object())

                tour.body.look.side_effect = frame
                with patch("bot.tour.clock.now", side_effect=lambda: now[0]):
                    result = tour.go(Mock(), grid, [(100., 150.), (155., 150.)],
                                     {"id": 1, "kind": "普通", "x": 155., "y": 150.}, 116.25)
                self.assertEqual(result, "late")
                grid.block.assert_not_called()

    def test_grace_does_not_block_a_grid_cell_for_treasure_or_patrol(self):
        for kind in (Tour, Rounds):
            with self.subTest(kind=kind.__name__):
                tour, grid = task(kind), Mock()
                tour.track = Mock(score=0., sure=100.)
                tour.track.where.return_value = (100., 150.)
                tour.track.known.return_value = True
                tour.patch = Mock(return_value=[])
                tour.body.look.return_value = SimpleNamespace(map=object())
                now = [100.]
                def uncertain(*args, **kwargs):
                    now[0] += .3
                    return "stuck"
                tour.walker.toward = uncertain
                with patch("bot.tour.clock.now", side_effect=lambda: now[0]):
                    result = tour.go(Mock(), grid, [(100., 150.), (115., 150.)],
                                     {"id": 1, "kind": "普通", "x": 115., "y": 150.}, 100.5)
                grid.block.assert_not_called()
                self.assertEqual(result, "late")

    def test_release_before_waiting_on_loading_screen(self):
        tour = task()
        tour.respond = Responder(tour.body)
        tour.track = Mock()
        tour.track.where.return_value = (100., 150.)
        tour.patch = Mock(return_value=[])
        tour.hunt._aside.return_value = False
        tour.body.look.return_value = SimpleNamespace(map=None, dark=True)
        events = []
        tour.body.hands.release.side_effect = lambda: events.append("release")
        tour.body.sleep.side_effect = lambda _: events.append("sleep")
        with patch("bot.tour.clock.now", side_effect=lambda: 120. if "sleep" in events else 100.):
            result = tour.go(Mock(), Mock(), [(100., 150.), (115., 150.)],
                             {"kind": "普通", "x": 115, "y": 150}, 111.)
        self.assertEqual(result, "late")
        self.assertEqual(events[:2], ["release", "sleep"])
        tour.track.see.assert_not_called()

    def test_lost_frame_does_not_move_or_swing_before_timeout(self):
        for kind in (Tour, Rounds):
            for score in [0., STILL, None]:
                with self.subTest(kind=kind.__name__, score=score):
                    tour = task(kind)
                    tour.track = Mock()
                    tour.track.where.return_value = (100., 150.)
                    tour.track.sure = 99.
                    tour.track.see.return_value = (score if score is not None else .97) > STILL
                    tour.track.known = lambda found, track=tour.track: Tracker.known(track, found)
                    tour.patch = Mock(return_value=[])
                    tour.walker.toward = Mock(return_value="moving")
                    now = [100.]
                    def wait(seconds):
                        now[0] += seconds
                    tour.body.sleep.side_effect = wait
                    def look():
                        now[0] += .25
                        return SimpleNamespace(map=None if score is None else object())
                    tour.body.look.side_effect = look
                    with patch("bot.tour.clock.now", side_effect=lambda: now[0]):
                        result = tour.go(Mock(), Mock(), [(100., 150.), (115., 150.)],
                                         {"kind": "普通", "x": 115, "y": 150}, 111.)
                    self.assertEqual(result, "lost")
                    tour.walker.toward.assert_not_called()
                    tour.body.hands.press.assert_not_called()
                    self.assertTrue(tour.body.hands.release.called)
                    if score is None:
                        tour.track.see.assert_not_called()

    def test_grace_frame_may_keep_moving_but_cannot_attack(self):
        """剛失配的 1.2 秒只容許沿原方向走，不能依舊座標攻擊撲滿。"""
        tour = task()
        tour.track = Mock(sure=100., score=0.)
        tour.track.where.return_value = (100., 150.)
        tour.track.known.return_value = True
        tour.patch = Mock(return_value=[])
        tour.body.look.return_value = SimpleNamespace(map=object())
        tour.body.hands.press.side_effect = RuntimeError("uncertain attack")
        tour.walker.toward = Mock(side_effect=RuntimeError("movement reached"))
        with patch("bot.tour.clock.now", return_value=100. + AHEAD - .1):
            with self.assertRaisesRegex(RuntimeError, "movement reached"):
                tour.go(Mock(), Mock(), [(100., 150.), (115., 150.)],
                        {"id": 1, "kind": "撲滿", "x": 100., "y": 150.}, 200.)
        tour.body.hands.press.assert_not_called()

    def test_short_mismatch_keeps_the_last_target(self):
        """已經到了、正在旁邊找的時候，一張沒對上不能把目標改回路線終點。"""
        tour, now = task(), [100.]
        tour.track = Mock(sure=100., score=.9)
        tour.track.where.return_value, tour.track.known.return_value = (115., 150.), True
        tour.track.cell.side_effect = lambda x, y: (x, y)
        tour.patch = Mock(return_value=[(125., 150.)])
        tour.body.look.return_value = SimpleNamespace(map=object())
        aims = []

        def toward(view, spot, fine):
            aims.append(spot)
            now[0] += 5 if len(aims) == 1 else .3                 # 在終點看了一下，接著去旁邊那一格
            tour.track.score = 0. if len(aims) == 2 else .9
            if len(aims) > 3:
                raise RuntimeError("夠了")
            return "go"
        tour.walker.toward = toward
        with patch("bot.tour.clock.now", side_effect=lambda: now[0]), self.assertRaisesRegex(RuntimeError, "夠了"):
            tour.go(Mock(), Mock(), [(100., 150.), (115., 150.)], {"id": 1, "kind": "普通", "x": 115., "y": 150.}, 200.)
        self.assertEqual(aims, [(115., 150.)] + [(125., 150.)] * 3)

    def test_fresh_location_can_still_attack(self):
        tour = task()
        tour.track = Mock(sure=100., score=.9)
        tour.track.where.return_value = (100., 150.)
        tour.track.known.return_value = True
        tour.patch = Mock(return_value=[])
        tour.body.look.return_value = SimpleNamespace(map=object())
        tour.body.hands.press.side_effect = RuntimeError("fresh attack")
        with patch("bot.tour.clock.now", return_value=101.5):
            with self.assertRaisesRegex(RuntimeError, "fresh attack"):
                tour.go(Mock(), Mock(), [(100., 150.), (115., 150.)],
                        {"id": 1, "kind": "撲滿", "x": 100., "y": 150.}, 200.)
        tour.body.hands.press.assert_called_once_with("attack")

    def test_recent_but_unconfirmed_location_is_not_fresh(self):
        """沒有對上的那一張不能更新位置。1.2 秒內還可以照推算的走，再久就要停。"""
        sheet = Sheet(1, "地形", np.full((300, 300), 40, np.uint8), (0, 0))
        tracker, wrong = Tracker(sheet, Walker(Mock()), 1.), MiniMap(np.full((121, 121, 3), 200, np.uint8))
        with patch("bot.tour.clock.now", return_value=100.):
            tracker.put(150, 150)
        for later, known in ((.2, True), (1.1, True), (1.3, False), (6., False)):
            with patch("bot.tour.clock.now", return_value=100. + later):
                self.assertFalse(tracker.see(wrong))
                self.assertEqual(tracker.known(wrong), known)
                self.assertEqual(tracker.sure, 100.)
                self.assertEqual(tracker.where(), (150., 150.))

    def test_direction_is_kept_to_search_where_it_ran(self):
        """跑著跑著對不上才停：停下來之後往跑的方向前面找。進戰鬥是馬上停的，從原地找。"""
        sheet = Mock(walk=np.zeros((300, 300), bool), x0=0, y0=0)
        sheet.locate.return_value = 0., 150., 150., 1.
        for ran, ahead in ((True, 30.), (False, 0.)):
            walker = Walker(Mock())
            tracker = Tracker(sheet, walker, 1.)
            with patch("bot.tour.clock.now", return_value=100.):
                tracker.put(150, 150)
            walker.way, walker.atlas.pushed = 90., 101.
            walker.trail.append((100., 1, 1))
            walker.pause(ran)
            self.assertFalse(walker.trail)                        # 站著等的時間不能當成撞牆
            with patch("bot.tour.clock.now", return_value=103.):
                tracker.see(MiniMap(np.full((121, 121, 3), 40, np.uint8)))
            self.assertAlmostEqual(sheet.locate.call_args.args[2], 150 + ahead, delta=.01)

import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from bot import steps
from bot.agent import expired
from bot.experience import Experience
from bot.ledger import Ledger


class ExperienceTests(unittest.TestCase):
    def test_reopen_and_isolate(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "jade.json"
            memory = Experience(Ledger(p), "desk")
            key = memory.scope("side", "同行", "尋路", "城", 1)
            memory.record(key, steps.DONE, proof=[steps.ARRIVED])
            memory.record(key, steps.FAILED, "撞牆")
            restored = Experience(Ledger(p), "desk")
            self.assertIn(steps.ARRIVED, restored.summary(key))
            self.assertIn("撞牆", restored.summary(key))
            self.assertFalse(restored.summary(memory.scope("side", "同行", "尋路", "城", 2)))

    def test_unverified_and_bounded(self):
        memory = Experience(Ledger(), "phone")
        for i in range(302):
            memory.record(str(i), steps.UNKNOWN, proof=[steps.USED])
        self.assertEqual(len(memory.rows), 300)
        self.assertNotIn("verified", memory.rows["301"])

    def test_stale(self):
        self.assertTrue(expired(SimpleNamespace(captured_at=time.monotonic()-3), 2))
        self.assertFalse(expired(SimpleNamespace(captured_at=time.monotonic()), 2))


class RoutesAndParty(unittest.TestCase):
    def test_floor(self):
        from bot.trail import pick_floor
        floors = [SimpleNamespace(name="1層"), SimpleNamespace(name="2層")]
        fit = lambda s: (.88, 1, 0, 0)
        self.assertIsNone(pick_floor(floors, None, fit))
        self.assertIsNone(pick_floor(floors, 3, fit))
        self.assertIs(pick_floor(floors, 2, fit)[1], floors[1])

    def test_auto_lineup_guards(self):
        from bot.pilot import Pilot
        page = Mock(map=None, dark=False, dim=False, texts=[])
        page.joined.return_value = "队伍"
        page.find.return_value = SimpleNamespace(text="自動編隊")
        self.assertTrue(Pilot.respondable_party(page))
        page.texts = [SimpleNamespace(text="NT$ 330")]
        self.assertFalse(Pilot.respondable_party(page))
        page.texts = []
        page.find.return_value = SimpleNamespace(text="確認")
        self.assertFalse(Pilot.respondable_party(page))


class LocalReference(unittest.TestCase):
    def test_frame_match_rejects_ambiguity(self):
        from bot.reference import thumbnail, match
        image = np.zeros((180, 320, 3), np.uint8)
        image[:, 160:] = 255
        row = dict(task="test", second=32, frame=thumbnail(image))
        self.assertEqual(match(image, [row], "test"), 32)
        self.assertIsNone(match(image, [row], "other"))
        self.assertIsNone(match(image, [row, dict(row, second=82)], "test"))
        self.assertIsNone(match(image*0, [row], "test"))

    def test_boss_memory_and_cooldown(self):
        from bot.reference import Reference, fold
        ref = Reference(Ledger(), Mock())
        view = Mock(w=1280, h=720)
        view.joined.return_value = fold("卡芙卡 鎖定")
        ref.observe(view, 10)
        ref.observe(view, 11)
        self.assertEqual(view.joined.call_count, 1)
        ref.finish("戰敗")
        ref.observe(view, 20)
        ref.run.say.assert_called_once()
        ref.finish("結束未確認")
        self.assertEqual(len(ref.ledger["bosses"][fold("卡芙卡")]), 2)


class FeedbackTests(unittest.TestCase):
    def test_reward_learning(self):
        memory = Experience(Ledger(), "desk")
        self.assertEqual(memory.choose("key", set()), "原有求助")
        memory.outcome("key", "原有求助", False)
        self.assertEqual(memory.choose("key", set()), "附近繞路")
        memory.outcome("key", "附近繞路", True)
        self.assertEqual(memory.choose("key", {"附近繞路"}), "原有求助")
        self.assertIsNone(memory.choose("key", {"附近繞路", "原有求助"}))
        self.assertEqual(memory.choose("other", set()), "原有求助")
        for _ in range(23):
            memory.outcome("key", "原有求助", True)
        self.assertEqual(len(memory.rows["key"]["policy"]["原有求助"]), 20)

    def test_verified_transition_only(self):
        from bot.quest import Quests
        for how, human, expected in [("blank", False, None), ("next", True, None),
                                     ("switched", False, None), ("next", False, [1])]:
            quest = Quests(Mock())
            quest.memory = Experience(Ledger(), "desk")
            quest.kind, quest.name, quest.goal = "side", "任務", "前往"
            quest.sort, quest.known = steps.WALK, True
            quest.proof.add(steps.ARRIVED)
            quest.handed = human
            key = quest._scope()
            quest.attempt = key, "附近繞路"
            quest._ended(how)
            self.assertEqual(quest.memory.rows[key].get("policy", {}).get("附近繞路"), expected)


class Waypoints(unittest.TestCase):
    def test_verified_route_only_and_walls_preserved(self):
        from bot.trail import Trail
        memory = Experience(Ledger(), "desk")
        route = [[1, 1], [2, 1], [3, 1], [4, 1]]
        memory.record("x", steps.UNKNOWN, proof=[steps.ARRIVED], route=route)
        self.assertNotIn("route", memory.rows["x"])
        memory.record("x", steps.DONE, proof=[steps.ARRIVED], route=route)
        grid = SimpleNamespace(cell=lambda x, y: (x, y), w=6, h=3, price=[1]*18, cache={})
        grid.price[8] = 0
        Trail.prefer(SimpleNamespace(grid=grid), memory.rows["x"]["route"])
        self.assertEqual(grid.price[8], 0)
        self.assertLess(grid.price[7], grid.price[11])


class NavigationChecks(unittest.TestCase):
    def test_unknown_floor_keeps_candidates_without_riding(self):
        from bot.trail import Guide
        q = Mock()
        guide = Guide(q, Mock(), {})
        guide.chart = Mock()
        guide.chart.level.return_value = None
        guide._floors = Mock(return_value=[(1, "1層"), (2, "2層")])
        guide.maps.sheet.side_effect = lambda number, name: SimpleNamespace(number=number, name=name)
        guide.tour = Mock()
        guide.tour.fit.return_value = (.95, 1, 0, 0)
        self.assertTrue(guide.mark("地圖"))
        self.assertEqual(guide.candidates, [1, 2])
        self.assertIsNone(guide.goal)
        self.assertFalse(guide.begin())
        guide.tour.ride.assert_not_called()

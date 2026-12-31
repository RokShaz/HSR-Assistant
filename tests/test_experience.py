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

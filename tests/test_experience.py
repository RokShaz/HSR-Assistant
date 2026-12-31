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

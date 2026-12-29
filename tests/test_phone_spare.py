"""手機版剩下的體力：遺器和飾品輪流刷，沉浸器不花體力、有就先用。"""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import planner as P
from core import Job
from phone_engine import PhoneEngine


class SpareTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="hsr-spare-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "userdata").mkdir()
        (self.root / "userdata" / "guide.json").write_text('{"characters": {"1": {}}}', encoding="utf-8")
        self.engine = PhoneEngine(self.root, Mock(), reader=object())
        self.engine.replan = Mock()
        self.engine._guard = lambda job, work, *about: work()
        self.week = "2026-51"
        self.engine._week = lambda: self.week
        self.seen = []

    def day(self, farm, did=5):
        """跑一次清體力，回傳排了哪些；次數 0 的那一項假裝刷了 did 次。"""
        self.engine.plan = {"farm": farm}
        self.engine.settings["modes"]["echo"] = False

        def spend(plan):
            self.seen = [(kind, names[0], runs) for kind, names, runs in plan]
            return [(kind, names, did if not runs else max(runs, 0) or 2) for kind, names, runs in plan]

        self.engine._power(Job("power", "清體力", ["準備遊戲", "清體力"]), SimpleNamespace(chores=SimpleNamespace(spend=spend, used_up=set())))
        return self.seen

    def test_ornaments_take_about_a_third(self):
        farm = {"plan": [], "cavern": {"domain": "霜风之径", "score": 1.0}, "ornament": {"domain": "永恒笑剧", "score": 1.0}}
        spare = []
        for _ in range(9):
            rows = self.day(farm)
            self.assertEqual(rows[0], ("飾品提取", "永恒笑剧", -1))          # 先用沉浸器
            self.assertEqual([r[2] for r in rows].count(0), 1)              # 一天只刷一種
            spare.append(rows[-1][0])
        self.assertEqual(spare.count("飾品提取"), 3)
        self.assertEqual(spare[0], "侵蝕隧洞")
        self.assertEqual(self.engine.state["spare"], {"week": self.week, P.CAVERN: 30, P.ORNAMENT: 15})      # 沉浸器刷的不算

    def test_the_bigger_gap_gets_more(self):
        farm = {"plan": [], "cavern": {"domain": "霜风之径", "score": .1}, "ornament": {"domain": "永恒笑剧", "score": 2.0}}
        spare = [self.day(farm)[-1][0] for _ in range(10)]
        self.assertGreaterEqual(spare.count("飾品提取"), 8)

    def test_new_week_starts_over(self):
        farm = {"plan": [], "cavern": {"domain": "霜风之径", "score": 1.0}, "ornament": {"domain": "永恒笑剧", "score": 1.0}}
        self.day(farm)
        self.assertEqual(self.day(farm)[-1][0], "飾品提取")
        self.week = "2026-52"
        self.assertEqual(self.day(farm)[-1][0], "侵蝕隧洞")
        self.assertEqual(self.engine.state["spare"], {"week": "2026-52", P.CAVERN: 5})

    def test_only_one_kind_and_old_plans(self):
        self.assertEqual(self.day({"plan": [], "cavern": {"domain": "霜风之径"}}), [("侵蝕隧洞", "霜风之径", 0)])
        self.assertEqual(self.day({"plan": [], "ornament": {"domain": "永恒笑剧"}}), [("飾品提取", "永恒笑剧", -1), ("飾品提取", "永恒笑剧", 0)])
        self.week = "2026-53"                                              # 3.8 排的表沒有 score
        farm = {"plan": [{"kind": P.CAVERN, "domain": "迅拳之径", "runs": 2, "for": ()}], "cavern": {"domain": "霜风之径"}, "ornament": {"domain": "永恒笑剧"}}
        self.assertEqual([r[2] for r in self.day(farm)], [2, -1, 0])


if __name__ == "__main__":
    unittest.main()

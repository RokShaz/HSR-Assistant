"""Local observations and evidence, never a source of executable actions."""
import json
import time

from . import steps
from .words import fold


class Experience:
    def __init__(self, ledger, platform):
        self.ledger = ledger
        self.platform = platform if isinstance(platform, str) else "unknown"
        self.rows = ledger["experience"]

    def scope(self, kind, title, goal, place="", floor=""):
        return json.dumps(["4.9-b10", self.platform, kind, fold(title)[:80],
                           fold(goal)[:160], fold(place or "")[:80], str(floor)[:60]], ensure_ascii=False)

    def record(self, key, result, detail="", proof=(), route=None):
        row = self.rows.pop(key, {})
        if not isinstance(row, dict):
            row = {}
        entry = dict(at=int(time.time()), result=result, detail=str(detail)[:120],
                     proof=sorted(proof)[:10])
        history = row.get("history")
        row["history"] = ((history if isinstance(history, list) else []) + [entry])[-6:]
        if result == steps.DONE and proof:
            row["verified"] = entry
            if route and steps.ARRIVED in proof:
                row["route"] = route[-128:]
        self.rows[key] = row
        while len(self.rows) > 300:
            self.rows.pop(next(iter(self.rows)))
        self.ledger.save()

    def summary(self, key):
        row = self.rows.get(key)
        if not isinstance(row, dict):
            return ""
        verified = row.get("verified")
        lines = []
        if isinstance(verified, dict) and isinstance(verified.get("proof"), list):
            lines.append("先前驗證過的步驟有" + "、".join(map(str, verified["proof"])))
        history = row.get("history")
        if isinstance(history, list):
            for item in history[-2:]:
                if isinstance(item, dict) and item.get("result") == steps.FAILED:
                    lines.append("上次未通過：" + str(item.get("detail", ""))[:70])
        return "。".join(lines)

    def outcome(self, key, action, success):
        """A contextual bandit with a sliding reward window per allowed action."""
        if action not in ("附近繞路", "原有求助") or type(success) is not bool:
            return
        row = self.rows.get(key)
        if not isinstance(row, dict):
            row = {}
        policy = row.get("policy")
        if not isinstance(policy, dict):
            policy = {}
        rewards = policy.get(action)
        policy[action] = ((rewards if isinstance(rewards, list) else []) + [int(success)])[-20:]
        row["policy"] = policy
        self.rows[key] = row
        self.record(key, "策略驗證" if success else "策略未通過", action)

    def choose(self, key, tried):
        # Smoothed reward estimates plus an uncertainty bonus. Never repeat an
        # unsuccessful action within the same step, even if it used to work.
        import math
        row = self.rows.get(key)
        policy = row.get("policy") if isinstance(row, dict) else None
        available = [a for a in ("原有求助", "附近繞路") if a not in tried]
        if not available:
            return None

        def score(action):
            values = policy.get(action) if isinstance(policy, dict) else None
            rewards = [i for i in values[-20:] if type(i) is int and i in (0, 1)] if isinstance(values, list) else []
            return (1 + sum(rewards)) / (2 + len(rewards)) + .2 / math.sqrt(len(rewards) + 1)
        return max(available, key=score)

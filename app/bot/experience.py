"""Local observations and evidence, never a source of executable actions."""
import json
import time

from . import steps
from .words import fold


class Experience:
    def __init__(self, ledger, platform):
        self.ledger = ledger
        self.platform = platform
        self.rows = ledger["experience"]

    def scope(self, kind, title, goal, place="", floor=""):
        return json.dumps(["4.9-b10", self.platform, kind, fold(title)[:80],
                           fold(goal)[:160], fold(place)[:80], str(floor)[:60]], ensure_ascii=False)

    def record(self, key, result, detail="", proof=()):
        row = self.rows.pop(key, {})
        if not isinstance(row, dict):
            row = {}
        entry = dict(at=int(time.time()), result=result, detail=str(detail)[:120],
                     proof=sorted(proof)[:10])
        history = row.get("history")
        row["history"] = ((history if isinstance(history, list) else []) + [entry])[-6:]
        if result == steps.DONE and proof:
            row["verified"] = entry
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

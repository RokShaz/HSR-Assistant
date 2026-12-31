"""星瓊帳本：限時活動和常時傳略還剩多少、玩過哪些、開過哪些地區的寶箱、用過哪些兌換碼、支線卡在哪一步，以及 AI 的筆記。手機版和電腦版都存在 userdata/jade.json。"""
import json
import os
import time
from pathlib import Path


class Ledger:
    KEYS = {"bosses": dict, "experience": dict, "cards": list, "timed": list, "sums": dict, "read_at": str, "tries": dict, "notes": dict, "claims": dict, "treasure": dict, "patrol": dict, "stuck": dict, "log": list}

    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.data = {}
        if self.path:
            try:
                saved = json.loads(self.path.read_text(encoding="utf-8"))
                self.data = {k: v for k, v in saved.items() if k in self.KEYS and isinstance(v, self.KEYS[k])}
            except (OSError, ValueError, AttributeError):
                pass
        for key, kind in self.KEYS.items():
            self.data.setdefault(key, kind())

    def __getitem__(self, key):
        return self.data[key]

    def __setitem__(self, key, value):
        self.data[key] = value

    def note(self, what, jade=0, more=""):
        """記一筆，給畫面上的「最近拿到」用。"""
        self.data["log"] = [*self.data["log"], {"at": time.strftime("%m/%d %H:%M"), "what": what, "jade": jade, "more": more}][-60:]
        self.save()

    def save(self):
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        for attempt in range(5):
            try:
                os.replace(temporary, self.path)
                return
            except PermissionError:            # 電腦版的調度台可能正在讀
                time.sleep(.1)

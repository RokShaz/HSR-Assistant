"""Local-only guide frame matching and observed boss signals."""
import json
from pathlib import Path

import numpy as np

from .ocr import resize
from .words import fold


def thumbnail(image):
    # Ignore chat, minimap, sidebars and UID. Keep the central 70%.
    h, w = image.shape[:2]
    center = image[h*15//100:h*85//100, w*15//100:w*85//100]
    small = resize(center, 16, 9).mean(axis=2)
    if small.std() < 10:
        return None
    return small.round().astype(np.uint8).tobytes().hex()


def match(image, rows, title):
    if not title or not isinstance(rows, list):
        return None
    current = thumbnail(image)
    if not current:
        return None
    frame = np.frombuffer(bytes.fromhex(current), np.uint8).astype(np.int16)
    matches = []
    for row in rows[:3600]:
        if not isinstance(row, dict) or row.get("task") != fold(title):
            continue
        try:
            raw = bytes.fromhex(row["frame"])
            seconds = int(row["second"])
        except (TypeError, ValueError, KeyError, OverflowError):
            continue
        if len(raw) == frame.size and 0 <= seconds < 86400:
            score = float(np.abs(frame - np.frombuffer(raw, np.uint8)).mean())
            if score <= 14:
                matches.append((score, seconds))
    if not matches:
        return None
    score, second = min(matches)
    if any(abs(t-second) > 6 and s-score < 3 for s, t in matches):
        return None
    return second


# Labels are visual cues, not a prediction of damage or guaranteed timing.
BOSSES = tuple(map(fold, ("末日獸", "可可利亞", "布洛妮婭", "卡芙卡", "史瓦羅", "幻朧",
                         "砂金", "星期日", "豐饒玄鹿", "星核獵手薩姆", "呼雷")))
SIGNALS = {fold(w): w for w in ("蓄力", "鎖定", "召喚", "狂暴", "護盾", "弱點擊破", "第二階段", "第三階段")}


class Reference:
    def __init__(self, ledger, run):
        self.ledger, self.run = ledger, run
        self.rows = None
        self.last_scan = -100
        self.enemy = ""
        self.sequence = []

    def compare(self, view, task):
        if self.rows is None:
            self.rows = []
            if self.ledger.path:
                path = Path(self.ledger.path).with_name("guide-frames.json")
                try:
                    if path.stat().st_size <= 3_000_000:
                        self.rows = json.loads(path.read_text("utf8"))
                except (ValueError, OSError, RecursionError):
                    pass
        if self.rows:
            second = match(view.image, self.rows, task)
            if second is not None:
                self.run.say(f"本機攻略相似畫面 {second//60:02d}:{second%60:02d}，請核對地標")
                return second

    def observe(self, view, now):
        if now - self.last_scan < 2:
            return
        self.last_scan = now
        text = view.joined((0, 0, view.w, int(view.h * .32)))
        if not isinstance(text, str):
            return
        boss = next((b for b in BOSSES if b in text), "")
        if boss and boss != self.enemy:
            self.enemy, self.sequence = boss, []
        if not self.enemy:
            return
        for key, label in SIGNALS.items():
            if key in text and (not self.sequence or label != self.sequence[-1][1]):
                self.sequence.append((round(now, 1), label))
                self.sequence = self.sequence[-24:]
                self.run.trace("首領提示", self.enemy, label)
                prior = self.ledger["bosses"].get(self.enemy, [])
                if isinstance(prior, list) and label in ("蓄力", "鎖定") and any(
                        isinstance(r, dict) and r.get("result") == "戰敗" and r.get("last") == label for r in prior):
                    self.run.say(f"{self.enemy} 出現「{label}」，曾在此提示後戰敗，留意防護與續航")

    def finish(self, result):
        if self.enemy and self.sequence:
            book = self.ledger["bosses"]
            past = book.get(self.enemy, [])
            entry = {"result": result, "last": self.sequence[-1][1],
                     "signals": [[round(t-self.sequence[0][0], 1), key] for t, key in self.sequence]}
            book[self.enemy] = ((past if isinstance(past, list) else []) + [entry])[-12:]
            self.ledger.save()
        self.enemy, self.sequence, self.last_scan = "", [], -100

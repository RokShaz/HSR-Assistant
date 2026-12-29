import re
import time
from dataclasses import dataclass

import numpy as np

from .archive import Card
from .words import fold, near

JADE, PASS = "星瓊", "星軌專票"
SHARE = re.compile(r"^(\d{1,5})/(\d{1,5})$")
WHOLE = re.compile(r"^进度:?(\d{1,5})/(\d{1,5})$")
REST = re.compile(r"(?:(\d{1,3})天)?(?:(\d{1,2})小时)?(?:(\d{1,2})分)?")
# 藍色橫條上的標題：下面那幾列現在能不能玩
NOW = re.compile(r"进行中$")
LATER = re.compile(r"(即将|未开|尚未|预告|敬请|结束|完成|待开)")


def timed_key(title, unit, full):
    """同名活動可能有不同獎勵，剩餘數量變動時仍是同一列。"""
    return f"限時/{fold(title)}/{unit}/{full}"


@dataclass
class Timed(Card):
    """一個限時活動。left 是還沒拿的，full 是一共有多少，ends 是什麼時候結束（不知道是 0）。"""
    full: int = 0
    ends: float = 0.0
    unit: str = JADE
    section: str = ""       # 同樣不能玩的「即將開放」和「已結束」也可能有同名同額的活動

    @property
    def key(self):
        return timed_key(self.title, self.unit, self.full)

    @property
    def days(self):
        """還有幾天結束。"""
        return max(0.0, self.ends - time.time()) / 86400 if self.ends else 99.0


def hours(text):
    """「5天10小時」→ 130.0；讀不出來是 0。"""
    hit = next((m for m in REST.finditer(fold(text)) if m.group()), None)
    if not hit:
        return 0.0
    day, hour, minute = (int(v or 0) for v in hit.groups())
    return day * 24 + hour + minute / 60


def totals(view):
    """最上面那一條：{'星瓊': (拿了, 一共), '星軌專票': (拿了, 一共)}。"""
    u, found = view.layout.unit, {}
    for text in view.texts:
        key = fold(text.text)
        unit = JADE if key == "星琼" else PASS if key == "星轨专票" else None
        if not unit or text.y > 250 * u:
            continue
        beside = [(t.x1 - text.x2, SHARE.match(fold(t.text))) for t in view.texts if abs(t.y - text.y) < 18 * u and 0 < t.x1 - text.x2 < 400 * u]
        hit = min((b for b in beside if b[1]), key=lambda b: b[0], default=None)
        if hit and int(hit[1][1]) <= int(hit[1][2]):
            found[unit] = int(hit[1][1]), int(hit[1][2])
    return found


def _jade(view, x, y):
    """這一列的圖示是不是星瓊：星瓊有藍色，車票只有紅和棕。"""
    u = view.layout.unit
    part = view.crop((x - 24 * u, y - 24 * u, x + 24 * u, y + 24 * u)).astype(np.int16)
    return part.size > 0 and float(((part[..., 2] - part[..., 0]) > 25).mean()) > .06


def _title(view, parts):
    """捲動時短標題可能被上方遮住。只覆核單一低信心文字框，不用獎勵金額猜活動。"""
    title = "".join(t.text.strip() for t in parts)
    text = parts[0]
    if len(parts) != 1 or text.score >= .9:
        return title
    key = fold(title)
    if view.reader is not None and 3 <= len(key) <= 10:
        readings = []
        for pad in (4, 6):
            dy = pad * view.layout.unit
            word, score = view.reader.line(view.crop((text.x1, text.y1 - dy, text.x2, text.y2 + dy)))
            new = fold(word)
            if (score < .94 or score < text.score + .05 or len(new) != len(key)
                    or sum(x != y for x, y in zip(key, new)) > 1):
                break
            readings.append(word.strip())
        if len(readings) == 2 and fold(readings[0]) == fold(readings[1]):
            return readings[0]
    # 接近整頁辨識下限且無法複核，等下一張完整畫面再算這一列。
    return title if text.score >= .6 else ""


def read(view):
    """讀這一頁的活動，由上到下。x、y 是右邊那個箭頭，點了會進去。"""
    u, texts, rows = view.layout.unit, view.texts, []
    for mark in texts:
        key = fold(mark.text)
        if not key.startswith("进度") or mark.y > 635 * u:      # 最下面那一列只露出一半，捲上來再讀
            continue
        share = WHOLE.match(key) or next((hit for t in texts if abs(t.y - mark.y) < 14 * u and 60 * u < t.x1 - mark.x1 < 215 * u
                                          and (hit := SHARE.match(fold(t.text)))), None)
        if not share or int(share[1]) > int(share[2]) or not int(share[2]):
            continue
        edge = mark.x1 - 536 * u                     # 名稱和期限都從這裡開始
        name = sorted((t for t in texts if -34 * u < t.y - mark.y < -2 * u and edge - 24 * u < t.x1 < mark.x1 - 60 * u and t.h > 19 * u), key=lambda t: t.x1)
        if not name or name[0].x1 > edge + 40 * u:
            continue
        title = _title(view, name)
        if not title:
            continue
        rest = next((h for t in texts if 4 * u < t.y - mark.y < 34 * u and abs(t.x1 - edge) < 40 * u and (h := hours(t.text))), 0.0)
        head = max((t for t in texts if t.y < mark.y - 30 * u and edge - 215 * u < t.x1 < edge - 165 * u and (NOW.search(fold(t.text)) or LATER.search(fold(t.text)))),
                   key=lambda t: t.y, default=None)
        got, full = int(share[1]), int(share[2])
        state, section = "", ""
        if head:
            label = fold(head.text)
            state = "open" if NOW.search(label) else "locked"
            if state == "locked":
                section = "ended" if "结束" in label or "完成" in label else "upcoming"
        rows.append(Timed(title, state=state, section=section,
                          left=full - got, full=full, x=mark.x1 + 269 * u, y=mark.y, ends=time.time() + rest * 3600 if rest else 0.0,
                          unit=JADE if _jade(view, mark.x1 - 43 * u, mark.y) else PASS))
    return sorted(rows, key=lambda row: row.y)


def like(a, b):
    """分區不能衝突，獎勵單位與總數必須相同，名稱也要能區分同系列的續作。"""
    if a.unit != b.unit or a.full != b.full:
        return 0.0
    if (a.state and b.state and a.state != b.state) or (a.section and b.section and a.section != b.section):
        return 0.0
    name = near(fold(a.title), fold(b.title))
    return (name + 1) / 2 if name > .8 else 0.0


def merge(known, fresh):
    """把這一頁讀到的併進清單，回傳多了幾個。標題捲出去之後，接在後面的和前一個是同一區。"""
    more, before, taken = 0, None, set()
    for row in fresh:
        if not row.state and before:
            row.state, row.section = before.state, before.section
        # 第一列可能與上一頁重疊。標頭已捲出去又有多列同名同額時，優先接續最後讀到的區段。
        last = known[-1] if known else None
        old, best = None, (0.0, False)
        for candidate in known:
            if id(candidate) in taken:
                continue
            score = like(candidate, row)
            rank = score, candidate.state == last.state and candidate.section == last.section
            if score and rank > best:
                old, best = candidate, rank
        if old is None:
            if not row.state and last:
                row.state, row.section = last.state, last.section
            known.append(row)
            more += 1
            old = row
        else:
            old.state, old.section = row.state or old.state, row.section or old.section
            row.state, row.section = old.state, old.section      # 找活動時用的是本頁的新座標和分區
            old.left, old.x, old.y, old.ends = row.left, row.x, row.y, row.ends or old.ends
        before = old
        taken.add(id(old))
    return more

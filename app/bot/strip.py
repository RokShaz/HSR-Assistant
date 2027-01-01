"""角色頁的頭像列。手機版是左邊一直排、往上捲；電腦版是上面一橫排、往左捲。

手機版的位置照玩家手機上的真實畫面量的（以 720 高的畫面計）：頭像中心離左邊 59，第一個在 112，每個隔 78；
選到的那一個往右凸出 4，外面有一圈半徑 37 的白色細框，所以看框在哪裡就知道現在選到第幾個。

清單放開手指之後還會自己滑，所以不能靠「捲了多少」來算。做法是記住每個頭像長什麼樣子、是第幾個，
每次都從畫面認出現在捲到哪裡，再去點最前面一個還沒點過的；點偏了、滑過頭了，漏掉的下一輪就會補到。
"""
import re
from collections import Counter

import numpy as np

from . import clock

from . import words as W
from .words import fold, near

PITCH, FIRST, LAST = 78, 112, 606
LOWEST = 626               # 再下面就被「全部角色」的按鈕蓋住了
HIGH, LOW = 98, 608        # 頭像中心在這之間才算整個露出來
PATHS = ("毁灭", "巡猎", "智识", "同谐", "虚无", "存护", "丰饶", "记忆", "欢愉")
TABS = (W.TAB_INFO, W.TAB_CONE, W.TAB_TRACE, W.TAB_RELIC, W.Words("星魂"), W.Words("資訊"))


class Away(Exception):
    """已經不在角色頁，或玩家自己動過頭像列：重新打開再從頭點一遍，讀過的人不會重讀。"""


def path_of(line):
    """一行字裡寫的命途。九個命途用到的字都不重複，所以認錯其中一個字也看得出來。"""
    best = next((p for p in PATHS if p in line), None)
    if best is None and "/" in line:
        left = line.split("/", 1)[0][-2:]
        best = next((p for p in PATHS if len(left) == 2 and (left[0] == p[0] or left[1] == p[1])), None)
    return best


def rows(texts, unit):
    """同一行有時會被切成兩段，接起來。"""
    lines = []
    for text in sorted(texts, key=lambda t: t.y):
        if lines and text.y - lines[-1][0].y < 12 * unit:
            lines[-1].append(text)
        else:
            lines.append([text])
    return ["".join(fold(t.text) for t in sorted(line, key=lambda t: t.x1)) for line in lines]


def _split(line):
    """「虛無/千冶刃」→ (命途, 名字)；不是這種格式就是 (None, "")。"""
    path = path_of(line)
    if path is None or "/" not in line:
        return None, ""
    return path, line.split("/", 1)[1].strip("/.:-|1l")


def named(view):
    """角色頁左上角寫的是誰：(命途, 名字)。手機版是「虛無／千冶・刃」一行，上面那行是頁名；電腦版命途和名字可能分兩行。"""
    if view.layout.name == "touch":
        path, name = _split(fold(view.line("L", 106, 35, 420, 64)[0]))
        if path and name:
            return path, name
    lines = rows(view.read("title"), view.layout.unit)
    at = next((i for i, line in enumerate(lines) if path_of(line)), None)
    path, name = None, "".join(lines)
    if at is not None:
        path, line = path_of(lines[at]), lines[at]
        tail = line.split("/", 1)[1] if "/" in line else line.split(path, 1)[-1]
        name = tail.rsplit("/", 1)[-1].strip("/.:-|1l") or "".join(lines[at + 1:])
    return path, name.strip("/.:-|1l")


def _trim(name):
    """名字前面那顆星星圖示有時會被讀成「7」或別的符號。"""
    return re.sub(r"^[^\u4e00-\u9fff]{1,2}(?=[\u4e00-\u9fff])", "", name.strip("/.:-|1l"))


def on_panel(view):
    """「詳情」頁右邊也寫了名字和命途，拿來核對；不在那一頁就是 (None, "")。"""
    lay, u = view.layout, view.layout.unit
    if lay.name != "touch":
        return None, ""
    line = fold(view.line("R", 954, 123, 1084, 149)[0])          # 只有兩個字，認對其中一個就知道是哪個命途
    path, name = next((p for p in PATHS if len(line) <= 4 and (p[0] in line or p[1] in line)), None), _trim(fold(view.line("R", 945, 80, 1206, 121)[0]))
    if path and name:
        return path, name
    lines = rows(view.read((lay._x("R", 925), 78 * u, lay._x("R", 1190), 152 * u)), u)
    for above, line in zip(lines, lines[1:]):
        if path_of(line) and len(line) <= 4:
            return path_of(line), _trim(above)
    return None, ""


# 長得像、文字辨識常常認錯的字。「藿藿」在真手機上每次都讀成「霍霍」
LOOKS = {c: k for k, group in enumerate(("藿霍", "鸟乌岛", "萤莹莺", "冶治", "刃刀", "镜境", "貊陌貉", "驭驳", "卢户", "玲铃伶", "泽译", "彦颜",
                                         "灵炅", "椒淑", "晴睛", "堇槿", "彤形", "缇堤", "赛寒", "遐瑕暇", "阑兰", "曜耀", "帐账")) for c in group}


def alike(a, b):
    """整個名字像不像，0 到 1。長度差很多就不算像，「刃」才不會被當成「千冶・刃」。
    一樣長的時候一個字對一個字比：「流望」是「流螢」認錯，不是「鏡流」。"""
    if a == b:
        return 1.0
    if len(a) == len(b):
        return sum(1 if x == y else .85 if x in LOOKS and LOOKS[x] == LOOKS.get(y) else 0 for x, y in zip(a, b)) / len(a)
    return near(a, b) * 2 * min(len(a), len(b)) / max(1, len(a) + len(b))


def same(a, b, sure=False):
    """是不是同一個名字：允許認錯一個字，但「丹恆」和「丹恆・飲月」這種不能混在一起。sure：命途也對得上。"""
    score = alike(a, b)
    return score >= .8 or len(a) == len(b) >= 3 and score >= .62 or sure and len(a) == len(b) and score >= .5


class Place:
    """一張畫面上清單捲到哪裡：第 0 個頭像在哪個高度（捲過去之後是負的）、選到第幾個、看得到哪幾個。"""

    def __init__(self, base, pitch, ring, looks):
        self.base, self.pitch, self.ring, self.looks = base, pitch, ring, looks

    @property
    def seen(self):
        return list(self.looks)

    def y(self, number):
        return self.base + number * self.pitch

    def near(self, other):
        return other is not None and abs(self.base - other.base) <= 3.5 * self.pitch / PITCH

    def same(self, other):
        """位置沒動，每個頭像的樣子也都一樣（剛捲出來的頭像可能還沒載入完，先不要記）。"""
        return self.near(other) and all(float(face @ other.looks[n]) > .8 for n, face in self.looks.items()
                                        if n in other.looks and (n == self.ring) == (n == other.ring))


class Strip:
    def __init__(self, body):
        self.body = body
        self.moved = False            # 捲過之後頭像不一定還在原本的格子上
        self.faces = []               # 第幾個頭像長什麼樣子：{"off": 沒選到時, "on": 選到時}
        self.names = {}               # 第幾個是誰
        self.done, self.at = set(), None         # 這一輪點過哪幾個、現在停在第幾個
        self.before = None            # 點下去之前左上角寫的是誰：(命途, 名字)；本來就停在這個人身上的話是 None
        self.missed = []              # 點了好幾次都沒反應的
        self.gain = 1.0               # 手指滑 1，清單實際走多少（放開之後還會滑的話就比 1 大）
        self.blind = False            # 認頭像的辦法在這支手機上行不通：改成每個位置都點
        self.pauses = 0               # 點到這一個的時候，已經因為有人碰螢幕停過幾次
        self.tries = Counter()        # 每一個點過幾次

    @property
    def tall(self):
        return self.body.layout.name == "touch"

    # ---- 頭像在哪裡 ----

    def spots(self, view):
        """這一頁每個頭像的位置，照順序。"""
        lay, u = view.layout, view.layout.unit
        if not self.tall:
            return [(view.w * .27 + k * 52 * u, 44 * u) for k in range(int(view.w * .49 / (52 * u)) + 1)]
        x, shift = lay._x("L", 59), self._shift(self._faces(view), u)
        if shift is not None:
            return [(x, y) for y in np.arange(shift, LAST * u, PITCH * u) if y >= 84 * u]
        # 背景太亮分不出頭像：沒捲過就照固定間隔，捲過就點密一點
        step = PITCH / 2 if self.moved else PITCH
        return [(x, y * u) for y in np.arange(FIRST, LAST, step)]

    @staticmethod
    def _shift(found, u):
        """頭像間隔固定，所以由看得清楚的幾個推算整列的位置，比較暗、沒認到的也不會漏。對不起來就回傳 None。"""
        if len(found) < 3:
            return None
        turn = np.exp(2j * np.pi * np.array(found) / (PITCH * u)).mean()
        return float(np.angle(turn) / (2 * np.pi) % 1 * PITCH * u) if abs(turn) > .85 else None

    def _faces(self, view):
        """從亮度變化找出每個頭像的中心：頭像之間的空隙整排幾乎同一個顏色。"""
        lay, u = view.layout, view.layout.unit
        top = 70 * u
        part = view.crop((lay._x("L", 32), top, lay._x("L", 88), 640 * u)).astype(np.float32)
        if part.size == 0:
            return []
        rough = part.mean(2).std(1) > 20
        runs, start = [], None
        for y, on in enumerate([*rough.tolist(), False]):
            if on and start is None:
                start = y
            elif not on and start is not None:
                if runs and start - runs[-1][1] < 5 * u:
                    runs[-1][1] = y                  # 同一個頭像中間剛好有一排很平
                else:
                    runs.append([start, y])
                start = None
        centers = []
        for a, b in runs:
            size = (b - a) / u
            if 40 < size < 84:
                # 「協助」標籤會讓上緣多出一截，所以從下緣往回算
                centers.append(top + b - 29 * u)
        return [y for y in centers if y < LAST * u]

    def chosen(self, view):
        """選到的頭像在哪個高度：外面有一圈白色細框。沒有框（不在角色頁、捲到看不見）回傳 None。"""
        lay, u = view.layout, view.layout.unit
        if not self.tall:
            return None
        left, top = lay._x("L", 63) - 46 * u, 60 * u
        least = view.crop((left, top, left + 92 * u, 690 * u)).min(2).astype(np.float32)       # 白色才會三個顏色都亮
        if least.shape[0] < 200 * u or least.shape[1] < 90 * u:
            return None
        turn = np.arange(72) * np.pi / 36
        ys = np.arange(int(10 * u), int((LOWEST + 10) * u - top))
        best = (0.0, None)
        for dx in (-2, -1, 0, 1, 2):
            def ring(radius):
                x = np.round((46 + dx + radius * np.cos(turn)) * u).astype(int)
                y = np.round(ys[:, None] + radius * u * np.sin(turn)).astype(int)
                return least[np.clip(y, 0, least.shape[0] - 1), x]
            line = np.maximum(ring(37), ring(37.6))
            good = (line - np.maximum(ring(33.5), ring(41.5)) > 25) & (line > 120)
            low = ys[:, None] + 37 * u * np.sin(turn) + top
            shown = (low > 66 * u) & (low < 640 * u)          # 捲到上下緣時框會被切掉一截，只看露出來的部分
            part = np.where(shown.mean(1) > .55, (good & shown).sum(1) / np.maximum(1, shown.sum(1)), 0)
            at = int(part.argmax())
            if part[at] > best[0]:
                best = float(part[at]), float(ys[at] + top)
        return best[1] if best[0] > .45 else None

    def here(self, view):
        """還在不在角色頁：看得到選取的框、左上角寫著「命途／名字」，或左邊那排分頁。
        遺器替換這種第二層的頁面左上角也有名字，但右上角是返回箭頭，不算。"""
        if self.chosen(view) is not None or self.tall and named(view)[0] is not None and view.close is not None and not view.deep:
            return True
        hits = sum(any(t.x < view.w * .42 and t.y > 70 * view.layout.unit and words.match(fold(t.text)) for t in view.texts) for words in TABS)
        return hits >= 2

    # ---- 捲動 ----

    def _picture(self, view):
        lay, u = view.layout, view.layout.unit
        box = (lay._x("L", 30), 76 * u, lay._x("L", 90), 630 * u) if self.tall else (view.w * .27, 10 * u, view.w * .76, 78 * u)
        return view.crop(box)[::2, ::2].astype(np.int16)

    def _changed(self, before, after):
        return before.shape != after.shape or float(np.abs(after - before).mean()) > 7

    def _swipe(self, back, seconds, far=390, hold=True):
        body, lay = self.body, self.body.layout
        u = lay.unit
        if self.tall:
            x, low, high = lay._x("L", 59), 566 * u, (566 - far) * u
            body.drag(x, high if back else low, x, low if back else high, seconds, hold)
        else:
            w = body.view.w
            left, right = w * .27 + 20 * u, w * .76
            body.drag(left if back else right, 44 * u, right if back else left, 44 * u, seconds, hold)

    def _drag(self, back, seconds, far=390, hold=True):
        """捲一下再看看有沒有動。"""
        before = self._picture(self.body.view or self.body.look())
        self._swipe(back, seconds, far, hold)
        self.body.sleep(.6 if hold else .9)
        return self._changed(before, self._picture(self.body.look()))

    def forward(self):
        """往後捲一頁。已經到底、畫面沒動就回傳 False。"""
        self.moved = True
        return self._drag(False, .6, 200 if self.tall else 390)      # 放開之後可能還會滑，手機版一次只捲小半頁

    def rewind(self):
        """捲回最前面：用甩的比較快，滑過頭也沒關係。"""
        self.body.look()
        for _ in range(24):
            if not self._drag(True, .18, 400, hold=False) and not self._drag(True, .4):     # 沒動也可能是那一下沒滑到，再確認一次
                break
        self.moved = False

    # ---- 認頭像：現在捲到第幾個 ----

    @staticmethod
    def _look_of(view, x, y):
        """一個頭像中間那一塊的樣子，縮成 10×10。"""
        r = int(round(20 * view.layout.unit))
        x, y = int(round(x)), int(round(y))
        part = view.image[max(0, y - r):y + r, max(0, x - r):x + r]
        if part.shape[0] < 2 * r or part.shape[1] < 2 * r:
            return None
        k = 2 * r // 10
        part = part[:10 * k, :10 * k].astype(np.float32).reshape(10, k, 10, k, 3).mean((1, 3))
        part -= part.mean((0, 1))
        size = float(np.sqrt((part * part).sum()))
        return (part / size).ravel() if size > 30 else None

    def _scan(self, view):
        """畫面上每個完整露出來的頭像：[(高度, 是不是選到的, 樣子)]，以及選取框的高度。"""
        lay, u, ring = view.layout, view.layout.unit, self.chosen(view)
        phase = self._shift(self._faces(view), u)
        if phase is None or ring is not None and abs((ring - phase + PITCH * u / 2) % (PITCH * u) - PITCH * u / 2) > 8 * u:
            phase = ring % (PITCH * u) if ring is not None else phase        # 有框就以框為準
        if phase is None:
            return [], ring
        found, x = [], lay._x("L", 59)
        for y in np.arange(phase, LOW * u + 1, PITCH * u):
            if y >= HIGH * u:
                on = ring is not None and abs(ring - y) < 24 * u
                face = self._look_of(view, x + (4 * u if on else 0), y)
                found.append((float(y), on, face))
        return found, ring

    def _compare(self, rows, start):
        """假設畫面上第一個是第 start 個，跟記得的比：(像幾個, 同一種狀態卻不像的, 不同狀態而且很不像的)。"""
        like, clash, doubt = 0.0, 0, 0
        for row, on, face in rows:
            known = self.faces[start + row] if start + row < len(self.faces) else {}
            kind, other = ("on", "off") if on else ("off", "on")
            # 選到的底色會變亮，所以盡量拿同一種狀態的比；只有另一種可以比的時候標準放寬，也只算半個證據
            if kind in known:
                score = float(face @ known[kind])
                like, clash = like + (score > .85), clash + (score < .6)
            elif other in known:
                score = float(face @ known[other])
                like, doubt = like + .5 * (score > .5), doubt + (score < .3)
        return like, clash, doubt

    def _match(self, rows):
        """畫面上第一個是記得的第幾個。至少要有一個半的證據，只有一個的時候不能有任何衝突；分不出來回傳 None。"""
        scores = []
        for start in range(len(self.faces)):
            like, clash, doubt = self._compare(rows, start)
            scores.append((like, -clash - doubt, start))
        scores.sort(reverse=True)
        like, unlike, start = scores[0]
        if like < 1 or like == 1 and unlike < 0 or len(scores) > 1 and scores[1][:2] >= (like, unlike):
            return None
        return start

    def _locate(self, view, learn=False, stay=None):
        """從畫面認出清單捲到哪裡。認不出來（捲過頭、沒看過這幾個）回傳 None。learn：畫面是停著的，把新看到的頭像記下來。
        stay：剛才停的地方。只有兩三個角色的帳號，點一下就有兩個頭像變了樣，證據會不夠；間隔對得上、沒有反證就當作沒動。"""
        spots, ring = self._scan(view)
        spots = [s for s in spots if s[2] is not None]
        if not spots:
            return None
        pitch = PITCH * view.layout.unit
        first = spots[0][0]
        rows = [(round((y - first) / pitch), on, face) for y, on, face in spots]
        start = self._match(rows) if self.faces else 0
        if start is None and stay is not None:
            start = round((first - stay.base) / pitch)
            like, clash, _ = self._compare(rows, start) if start >= 0 else (0, 1, 0)
            if abs(first - stay.y(start)) > 3.5 * view.layout.unit or clash or like < 1 and len(rows) > 2:
                return None
        if start is None:
            return None
        if learn:
            for row, on, face in rows:
                number = start + row
                while len(self.faces) <= number:
                    self.faces.append({})
                self.faces[number]["on" if on else "off"] = face
        base = first - start * pitch
        return Place(base, pitch, None if ring is None else int(round((ring - base) / pitch)), {start + row: face for row, _, face in rows})

    def settle(self, seconds=4.0):
        """等清單停下來，回傳停在哪裡。放開手指之後清單還會自己滑一段，要等前後兩張一樣才準。認不出來回傳 None。"""
        body, end, last, blind = self.body, clock.now() + seconds, None, 0
        while True:
            view = body.look()
            now = self._locate(view)
            if now is None:
                blind += 1
                if not self.here(view):
                    raise Away
                if blind >= 3 and self._still(view):
                    return None
            elif now.same(last):
                return self._locate(view, learn=True)
            if clock.now() > end:
                return now and self._locate(view, learn=True)
            last, self._past = now, self._picture(view)
            body.sleep(.15)

    def _still(self, view):
        past = getattr(self, "_past", None)
        return past is not None and not self._changed(past, self._picture(view))

    # ---- 一個一個點 ----

    def begin(self):
        """新的一輪：每個人都還沒點過。已經認得的頭像和名字留著。"""
        self.done, self.missed, self.at = set(), [], None

    def forget(self):
        """清單的排列變了（升級、換排序），之前記的都不準：全部重新認。"""
        self.faces, self.names = [], {}
        self.begin()

    def people(self, seconds=.35, only=None):
        """把頭像一個一個點過去，每換一個人就交出那時的畫面。離開角色頁會丟出 Away，再呼叫一次會接著沒點過的點。
        only 是只要第幾個（名字都記得之後才用得到）。"""
        body = self.body
        if not self.faces or not self.tall:
            self.rewind()
        else:
            body.look()
        if not self.here(body.view):
            raise Away
        if self.tall and not self.blind and self.settle() is not None:
            yield from self._walk(seconds, only)
        else:
            if self.tall:
                body.run.keep(body.view, "認不出頭像列")
            yield from self._sweep(seconds)

    def met(self, name):
        """記住現在停的這個是誰。"""
        if self.at is not None and name:
            self.names[self.at] = name

    def redo(self):
        """剛才那一位沒讀完，等一下要再點一次。是玩家碰了螢幕的話，不算在點不到的次數裡。"""
        self.done.discard(self.at)
        self.tries[self.at] -= self.pauses != self.body.pauses

    def steady(self, view):
        """選到的還是剛才點的那一個嗎。看不出來的話，中間有人碰過螢幕就當作不是。"""
        if self.at is None:
            return True
        place = self._locate(view)
        return place.ring == self.at if place and place.ring is not None else self.pauses == self.body.pauses

    def _walk(self, seconds, only=None):
        body, pulls = self.body, Counter()
        tries = self.tries = Counter()
        place = self._locate(body.view, learn=True) or self._found()
        # 已經知道目標在清單哪裡時，從目前最接近的一端讀，下一頁即可反向走。
        reverse = False
        if only:
            reverse = abs(place.y(max(only)) - 350 * body.layout.unit) < abs(place.y(min(only)) - 350 * body.layout.unit)
        while True:
            order = sorted(only, reverse=reverse) if only is not None else range(len(self.faces))
            todo = next((n for n in order if n not in self.done), None)
            if todo is None:
                place = None if only is not None else self._further(place)
                if place is None:
                    return                                # 到底了，每一個都點過
                continue
            u, y = body.layout.unit, place.y(todo)
            if tries[todo] >= 5 or pulls[todo] >= 8:
                self.done.add(todo)
                self.missed.append(todo)
                body.run.trace("點不到", (todo, round(y)), "")
                continue
            if not HIGH * u <= y <= LOW * u:
                place = self._bring(place, todo)
                # 人很多的時候要捲好幾次才到，有越來越近就不算失敗
                pulls[todo] += abs(place.y(todo) - 350 * u) > abs(y - 350 * u) - 60 * u
                continue
            tries[todo] += 1
            ring, self.before, pauses = place.ring, named(body.view), body.pauses
            place = self._pick(place, (body.layout._x("L", 59), y), seconds)
            if place.ring == ring:
                self.before = None                        # 沒有換人，名字也不會換
            if body.pauses != pauses and place.ring != todo:
                tries[todo] -= 1                          # 玩家剛好在操作，這一下不算
            if place.ring is None and tries[todo] >= 2 and named(body.view)[1]:
                place.ring = todo                         # 這一個的框看不出來，不過名字有出來：當作點到了
            if place.ring != todo:
                body.run.trace("點偏", (todo, place.ring, round(place.base)), "")
            if place.ring is None or place.ring in self.done or place.ring >= len(self.faces):
                continue
            self.done.add(place.ring)
            self.at, self.pauses = place.ring, body.pauses
            yield body.view
            # 交出去之後可能又看過別頁、或有人動過清單，重新認一次
            place = self._locate(body.view) or self._found()

    def _pick(self, place, spot, seconds):
        """點一下，等選取的框移過去，回傳清單現在的位置。"""
        body = self.body
        body.tap(spot, expect=False)                           # 名字認錯時會把同一個人再點一次，畫面本來就不會變
        body.sleep(seconds)
        for attempt in range(3):
            now = self._locate(body.look(), stay=place)
            if now is None or not now.near(place):
                return self.settle() or self._found()          # 選到人之後清單自己挪動了，等它停
            if now.ring is not None and now.ring != place.ring:
                return self._locate(body.view, learn=True, stay=place)
            body.sleep(.2)
        return now

    def _found(self):
        """認不出捲到哪裡，多半是滑過頭：往回捲到認得為止（前面的都認得，所以一定捲得到）。"""
        for attempt in range(12):
            place = self.settle()
            if place is not None:
                return place
            if attempt in (6, 10):
                self.rewind()                              # 還是認不出來就回到最前面
            else:
                self._swipe(True, .55, min(400, max(45, 300 / self.gain)))
        raise Away

    def _move(self, place, want):
        """把清單往後（正的）或往前捲大約 want 那麼遠，回傳停在哪裡；滑過頭認不出來回傳 None。
        手指滑一段，清單實際會走多遠每支手機不一樣，所以邊捲邊量，下一次照比例算。"""
        u = self.body.layout.unit
        far = min(400, max(45, abs(want) / u / self.gain))
        self._swipe(want < 0, .55, far)
        now = self.settle()
        if now is None:
            self.gain = min(12, max(self.gain * 1.7, 520 / far))
        elif (moved := abs(now.base - place.base) / u) > 8:
            self.gain = min(12, max(.5, .3 * self.gain + .7 * moved / far))
        self.body.run.trace("捲", (round(want / u), round(far), None if now is None else round((place.base - now.base) / u)), "")
        return now

    def _bring(self, place, number):
        """把第幾個頭像捲到畫面中間。"""
        return self._move(place, place.y(number) - 350 * self.body.layout.unit) or self._found()

    def _further(self, place):
        """認得的都點過了：再往後捲，看看後面還有誰。沒有了回傳 None。"""
        u, count, still, gain = self.body.layout.unit, len(self.faces), 0, self.gain
        for attempt in range(16):
            # 已經認得的最後兩個留在上面，才接得起來
            now = self._move(place, max(90 * u, place.y(count - 1) - 190 * u))
            if now is None:
                place, still = self._found(), 0
            elif len(self.faces) > count:
                return now
            elif now.near(place):
                still += 1
                if still >= 2:                             # 連滑兩次都沒動：到底了
                    self.gain = gain
                    return self._below(now)
                self.gain = max(.5, self.gain * .6)        # 也可能是滑太短，遊戲沒當成滑動
            else:
                place, still = now, 0
        return self._below(place)

    def _below(self, place):
        """捲到底了。最後一個如果只露出上半截，前面不會算進去，所以往下再點一個試試。"""
        body, u, number = self.body, self.body.layout.unit, len(self.faces)
        y = place.y(number)
        if not LOW * u < y < (LOWEST + 14) * u:
            return None
        before = place.ring
        body.tap((body.layout._x("L", 59), min(y, LOWEST * u)), expect=False)
        body.sleep(.6)
        now = self._locate(body.look())
        if now is None or now.ring != number or before == number:
            return None
        self.faces.append({})
        return now

    def _sweep(self, seconds):
        """認不出頭像時（電腦版的橫排）：把這一頁的位置都點一次再捲，前後重疊所以不會漏。"""
        body, seen, stale = self.body, set(), 0
        self.at = None
        for _ in range(80):
            fresh = False
            for spot in self.spots(body.view):
                self.before = named(body.view)
                body.tap(spot)
                body.sleep(seconds)
                view = body.look()
                title = named(view)
                if title[0] is None and not self.here(view):
                    raise Away
                if title not in seen:
                    seen.add(title)
                    fresh = True
                yield view
            stale = 0 if fresh else stale + 1
            if not self.forward() or stale >= 2:
                break

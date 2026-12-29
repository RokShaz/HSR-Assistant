"""一張畫面：需要什麼才分析什麼，同一張圖不重複做。"""
import math
import re
from collections import namedtuple
from functools import cached_property

import numpy as np

from . import coach, shapes
from .badge import MAYBE, ON_MAP, ON_SCREEN, Badge
from .minimap import RADIUS, MiniMap
from .ocr import regions, resize
from .words import ENTER, fold

# 繁體中文的遊戲寫「17公尺」，簡體是「17米」，其他語言是「17m」。「尺」筆畫少，有時會認成別的字
METERS = re.compile(r"^\D{0,2}?([0-9oOlI|]{1,4})\s*(?:[mM米]|公\D?)$")
STUCK_ON = re.compile(r"^(\d{1,3})\s*(?:m(?![a-zA-Z])|公尺)|(?<!\d)(\d{1,3})\s*(?:m|公尺)$")        # 距離和旁邊的字黏在一起讀成一行
UNDER = re.compile(r"^\D{0,2}?(\d+(?:\.\d)?)(千?)(.{0,4})$")                                       # 任務圖示正下方那一行

Sign = namedtuple("Sign", "x y meters way")            # 畫面上的任務圖示。meters：讀不出來是 None；way：目標在畫面外時小箭頭指哪邊（0 是上、90 是右）


def distance(text):

    hit = UNDER.match(fold(text))
    if not hit:
        return None
    number, far, unit = hit.groups()
    if unit[:1] in ("公", "m", "米") or len(number) == 1 and unit[:1] in ("尺", "r", "四"):
        return int(float(number) * (1000 if far else 1))
    return None                                        # 「42尺」其實是「4公尺」：公認成 2 了，不要猜


class View:
    def __init__(self, image, layout, reader, cover=None):
        """image 是 RGB，高度等於 layout.height；cover 是要忽略的範圍（自己浮在上面的小牌子）。"""
        self.cover = cover
        if cover is not None:
            x1, y1, x2, y2 = (int(v) for v in cover)
            image = image.copy()
            image[max(0, y1 - 2):y2 + 2, max(0, x1 - 2):x2 + 2] = 0
        self.image, self.layout, self.reader = image, layout, reader
        self.h, self.w = image.shape[:2]
        self._parts = {}

    # ---- 文字 ----

    @cached_property
    def texts(self):
        return self.reader.read(self.image)

    def read(self, area):
        """只讀一塊；已經讀過整張圖就直接從裡面挑。area 可以是版面上的名稱。"""
        box = self.layout.box(area) if isinstance(area, str) else area
        if "texts" in self.__dict__:
            return [t for t in self.texts if box[0] <= t.x <= box[2] and box[1] <= t.y <= box[3]]
        key = tuple(int(v) for v in box)
        if key not in self._parts:
            self._parts[key] = self.reader.read(self.image, box, shrink=1 / max(1.0, self.layout.unit))
        return self._parts[key]

    def known(self, area):
        """那一塊已經讀過的字。還沒讀過就是空的，不會現在才去讀。"""
        if "texts" in self.__dict__:
            return self.read(area)
        box = self.layout.box(area) if isinstance(area, str) else area
        return self._parts.get(tuple(int(v) for v in box), [])

    def find(self, words, area=None, last=False):
        """找符合的字，回傳第一個（last 時回傳最後一個）。"""
        hits = [t for t in (self.read(area) if area else self.texts) if words.match(fold(t.text))]
        return (hits[-1] if last else hits[0]) if hits else None

    def has(self, *words, area=None):
        return any(self.find(w, area) for w in words)

    def joined(self, area=None):
        return "".join(fold(t.text) for t in (self.read(area) if area else self.texts))

    def title(self):
        return self.joined("title")

    def gold_claim(self, text):
        """實訓和簽到的金色按鈕有小圖示，整張辨識時常黏到「領取」兩字。"""
        raw = fold(text.text)
        if (self.reader is None or len(raw) > 5 or "取" not in raw
                or raw.startswith(("已", "待", "未", "不可"))):
            return False
        x, y, u = text.x, text.y, self.layout.unit
        area = self.crop((x - 40*u, y - 17*u, x + 40*u, y + 17*u))
        if not area.size:
            return False
        r, g, b = area.transpose(2, 0, 1)
        if ((r > 195) & (g >= 125) & (b < 135)).mean() < .55:
            return False
        label, score = self.reader.line(area)
        return score >= .75 and fold(label) in ("领取", "令领取")

    def line(self, side, x1, y1, x2, y2, tight=True, right=False):
        """位置固定的一行字：不用先找字在哪裡，直接裁下來認，比找字快四倍。座標以 1280×720 計。回傳 (文字, 把握度)。
        tight：沿著亮的字裁緊（旁邊的星空才不會被當成字），字和字最多隔 26。right：字是靠右對齊的。"""
        key = side, x1, y1, x2, y2, tight, right
        if key not in self._parts:
            lay, u = self.layout, self.layout.unit
            part = self.crop((lay._x(side, x1), y1 * u, lay._x(side, x2), y2 * u))
            if tight and part.size:
                lit = np.flatnonzero((part.min(2) > 110).sum(0) >= 2)
                if not len(lit):
                    part = part[:, :0]
                else:
                    if right:
                        lit = lit[::-1]
                    gaps = np.flatnonzero(np.abs(np.diff(lit)) > 26 * u)
                    ends = sorted((int(lit[0]), int(lit[gaps[0] if len(gaps) else -1])))
                    pad = int(8 * u)
                    part = part[:, max(0, ends[0] - pad):ends[1] + pad + 1]
            self._parts[key] = self.reader.line(part) if part.size and part.shape[1] >= 8 else ("", 0.0)
        return self._parts[key]

    # ---- 顏色與圖示 ----

    def ink(self, text):
        """這行字是什麼顏色 (紅, 綠, 藍)：離底色最遠的那些點的平均。"""
        part = self.crop((text.x1, text.y1, text.x2, text.y2)).reshape(-1, 3).astype(np.int16)
        if not len(part):
            return 0.0, 0.0, 0.0
        far = np.abs(part - np.median(part, 0)).sum(1)
        return tuple(float(c) for c in part[far >= np.percentile(far, 90)].mean(0))

    def crop(self, box):
        x1, y1, x2, y2 = (int(round(v)) for v in box)
        return self.image[max(0, y1):max(0, y2), max(0, x1):max(0, x2)]

    def around(self, name, rx, ry):
        x, y = self.layout.at(name)
        u = self.layout.unit
        return x - rx * u, y - ry * u, x + rx * u, y + ry * u

    def icon(self, shape, box, width, height, fine=False, dark=False):
        """在一塊範圍裡找圖示，回傳 (相似度, x, y)。大小以 720 高的畫面計。fine 用原本的解析度比，給很小的圖示用。dark：圖示比底色暗。"""
        part = self.crop(box)
        if part.size == 0:
            return 0.0, 0.0, 0.0
        u = self.layout.unit
        gray = part.astype(np.float32) @ np.array((.299, .587, .114), np.float32)
        if dark:
            gray = 255 - gray
        if fine:
            width, height = width * u, height * u
        elif u > 1.2:     # 縮回 720 的大小再比，快很多
            gray = resize(gray.astype(np.uint8), int(gray.shape[1] / u), int(gray.shape[0] / u)).astype(np.float32)
            score, x, y = shapes.locate(gray, shape, width, height)
            return score, box[0] + x * u, box[1] + y * u
        score, x, y = shapes.locate(gray, shape, width, height)
        return score, box[0] + x, box[1] + y

    # ---- 這是什麼畫面 ----

    @cached_property
    def dark(self):
        """幾乎全黑或全白：轉場或讀取中。"""
        small = self.image[::16, ::16].reshape(-1, 3)
        return small.max() < 40 or small.min() > 225 or float(small.std()) < 6

    @cached_property
    def dim(self):
        """整個畫面都暗暗的：頁面上蓋著轉圈圈的讀取（切回遊戲重新連線時會有），或正在淡入淡出。這時候點了、滑了都沒有用。
        真畫面：蓋著讀取時最亮的地方大約 73，平常的頁面在 220 以上。"""
        return float(np.percentile(self.image[::4, ::4].max(2), 99.5)) < 130

    @cached_property
    def scroll(self):
        """頁面右邊的捲軸，回傳 (滑塊上緣, 滑塊下緣, 軌道上緣, 軌道下緣)，沒有就是 None。看它才知道清單是不是真的捲到底了。
        真畫面：細細一條，軌道比兩邊暗一點，滑塊暗很多。"""
        lay, u = self.layout, self.h / 720
        middle = lay._x("R", 1226.5 if lay.name == "touch" else 1840)
        gap, top = int(10 * u), int(80 * u)
        x1, x2 = int(middle - 60 * u), min(self.w - gap, int(middle + 60 * u))
        part = self.image[top:int(700 * u), x1 - gap:x2 + gap].astype(np.float32).mean(2)
        side = np.minimum(part[:, :-2 * gap], part[:, 2 * gap:])
        low = (side - part[:, gap:-gap]) / np.maximum(side, 20)          # 比兩邊暗幾成
        line = low > .045
        column = int(line.sum(0).argmax())
        rows = np.flatnonzero(line[:, column])
        if len(rows) < 150 * u:
            return None
        runs = np.split(rows, np.flatnonzero(np.diff(rows) > 5 * u) + 1)
        track = max(runs, key=len)
        if len(track) < 150 * u:
            return None
        thumb = track[low[track, column] > .35]
        if len(thumb) < 15 * u or len(thumb) < .85 * (thumb[-1] - thumb[0] + 1):
            return None
        return tuple(float(v + top) for v in (thumb[0], thumb[-1], track[0], track[-1]))

    @staticmethod
    def _blue(part):
        """小地圖箭頭的藍色。"""
        part = part.astype(np.int16)
        r, g, b = part[..., 0], part[..., 1], part[..., 2]
        return (abs(r - 20) < 70) & (abs(g - 192) < 45) & (b > 200) & (b - r > 130)

    def _arrow(self):
        """還不知道留白多寬的時候，在左上角找小地圖的箭頭：高度對、大小剛好的一小塊藍色。回傳 (x, y) 或 None。"""
        lay = self.layout
        k = lay.height / 720
        _, rx, ry = lay.spots["map"]
        low, high = (ry - 8 * k, ry + 8 * k) if lay.w > lay.height * 1.7 else (ry * .7 - 8 * k, ry * 1.2)
        x0, y0 = max(0, int(rx - 30 * k)), max(0, int(low - 20 * k))
        found = []
        for x1, y1, x2, y2, area in regions(self._blue(self.crop((x0, y0, rx + 30 * k + lay.w * .12, high + 20 * k)))):
            x, y = x0 + (x1 + x2) / 2, y0 + (y1 + y2) / 2
            if 7 * k <= x2 - x1 <= 27 * k and 7 * k <= y2 - y1 <= 27 * k and area >= 34 * k * k and low <= y <= high:
                found.append((min((abs(x - rx - v[0]) for v in lay.votes.values()), default=0) > 6, -area, x, y))
        return min(found)[2:] if found else None          # 和之前量到的一致的優先，再來挑大塊的

    @cached_property
    def rail(self):
        """大世界右上角一整排白色圖示，每個隔 69。對得上就知道留白多寬；沒有那一排是 None。"""
        if self.layout.name != "touch":
            return None
        white = (self.image[25:53].min(2) > 200).mean(0)
        total = np.concatenate(([0.0], np.cumsum(white)))
        spots = np.array((667, 736, 805, 874, 943, 1012, 1081, 1150, 1219))

        def mean(centers, half):
            a, b = (np.clip(np.round(centers + d).astype(int), 0, self.w) for d in (-half, half))
            return (total[b] - total[a]) / (2 * half)
        best = (0.0, None)
        for margin in range(int(self.w * .12) + 1):
            x = self.w - margin - (1280 - spots)
            icons, gaps = mean(x, 14), mean((x[1:] + x[:-1]) / 2, 8)
            there = icons > .2
            pairs = there[1:] & there[:-1]
            if there.sum() >= 6 and pairs.sum() >= 5 and gaps[pairs].max() <= .04:
                best = max(best, (float(np.minimum(icons, .6).sum() - 5 * gaps.sum()), margin))
        return best[1]

    def _battle_during_calibration(self):
        """手機留白尚未確定時，水平搜尋戰鬥按鈕。只用來排除假箭頭，不據此操作。"""
        lay = self.layout
        for name, shape, width, height in (("pause", "pause", 13, 16), ("speed", "fast", 29, 17)):
            x, y = lay.at(name)
            x += lay.right  # 從零留白算起，搜尋範圍與 rail 相同
            pad = width // 2 + 5
            area = x - self.w * .12 - pad, y - 14, x + pad, y + 14
            if self.icon(shape, area, width, height)[0] > .80:
                return True
        return False

    @cached_property
    def map(self):
        """小地圖；不在大世界時是 None。有些劇情裡的地方沒有小地圖（layout.bare，Responder 看了幾秒才認定）：給一張空白的，照標記走。"""
        found = self._minimap()
        if found is not None:
            self.layout.bare = False
        elif self.layout.bare and self.badge and not self.fighting and self.close is None:
            return MiniMap(np.full((2 * RADIUS + 1,) * 2 + (3,), (68, 69, 72), np.uint8))
        return found

    def _minimap(self):
        lay = self.layout
        if not lay.sure:
            # 戰鬥行動條的藍色圖案也可能像箭頭，不能拿來校正留白或圓心。
            spot = self._arrow()
            if spot is not None and self.fighting:
                return None
            rail = self.rail
            if rail is not None:
                lay.learn_rail(rail)
            elif spot is not None and lay.name == "touch" and self._battle_during_calibration():
                return None
            if spot is None or not lay.learn(*spot):
                return None
            if not lay.sure:
                # 只看到箭頭、沒看到右上角那排圖示：天空太亮蓋住了，或根本是登入畫面。
                # 同一個位置連續看到很多次、畫面上也沒有「點選進入」這種字才信。量好一次之後就不會再走到這裡
                lay.times = (lay.times[0] + 1 if abs(lay.times[1] - spot[0]) < 3 else 1), spot[0]
                bright = np.median(self.image[25:53, self.w // 2:].min(2)) > 150
                if lay.times[0] < (10 if bright else 25):
                    return None
                if self.has(ENTER):
                    lay.times = 0, 0.0
                    return None
            ax, ay = spot
        else:
            x, y = lay.at("map")
            box = self.crop((x - 26, y - 30, x + 26 + 14 * lay.unit, y + 30))
            if box.size == 0:
                return None
            ys, xs = np.nonzero(self._blue(box))
            least = 34 * lay.unit ** 2
            if len(xs) < least:
                return None
            mx, my = float(np.median(xs)), float(np.median(ys))
            near = np.hypot(xs - mx, ys - my) < 14 * lay.unit
            if near.sum() < least or self.fighting:
                return None
            ax = max(0, int(round(x - 26))) + xs[near].mean()
            ay = max(0, int(round(y - 30))) + ys[near].mean()
            ax, ay = lay.steady(float(ax), float(ay))
        radius = lay.map_radius * lay.zoom
        patch = self.crop((ax - radius, ay - radius, ax + radius + 1, ay + radius + 1))
        if min(patch.shape[:2]) < radius * 1.9:
            return None
        found = MiniMap(resize(patch, RADIUS * 2 + 1, RADIUS * 2 + 1))
        if not found.found:
            return None
        if self.badge:                                 # 目標的圖示也畫在小地圖上，會蓋住一塊地形
            r, u = radius, lay.unit
            spots = self.badge.find(self.image, (ax - r - 18 * u, ay - r - 18 * u, ax + r + 18 * u, ay + r + 18 * u), ON_MAP * u, MAYBE, 2)
            near = next(((x - ax, y - ay) for _, x, y in spots if math.hypot(x - ax, y - ay) < r + 8 * u), None)
            if near:
                found.cover(near[0] * RADIUS / r, near[1] * RADIUS / r)
        return found

    deep = False           # 是不是第二層的頁面（右上角是返回箭頭），看過 close 才知道

    @cached_property
    def close(self):
        """右上角離開這一頁的圖示在哪裡，沒有就是 None。第一層頁面是叉叉，第二層是「回上一頁」的彎箭頭，位置一樣。"""
        lay, u = self.layout, self.layout.unit
        x, y = lay.at("close")
        # 手機兩側的留白還不知道時，圖示可能往左偏一大段
        reach = 30 if lay.sure or lay.name != "touch" else 125
        box = (x - reach * u, y - 30 * u, x + 30 * u, y + 30 * u)
        cross, arrow = self.icon("close", box, 30, 30), self.icon("back", box, 32, 29)
        best = max(cross, arrow)
        if best[0] < (.6 if reach == 30 else .7):
            return None
        self.deep = arrow[0] > cross[0]
        if lay.name == "touch":
            lay.learn_close(best[1], best[2])
        return best[1], best[2]

    @cached_property
    def window_close(self):
        """蓋在頁面中間的小視窗（例如「賽季更新說明」）自己的叉叉，不在右上角那個位置；沒有就是 None。
        三千張真畫面裡只有那一個視窗超過 .7（.90）。"""
        if self.dark or self.close is not None or self.map is not None or self.fighting:
            return None
        score, x, y = self.icon("close", (.45 * self.w, .08 * self.h, .95 * self.w, .45 * self.h), 30, 30)
        return (x, y) if score > .8 else None

    @cached_property
    def bars(self):
        """手機的系統列（時間、電量）是不是正蓋在遊戲上：螢幕最下面中間會多一條細橫條。
        手指從螢幕邊緣滑進來就會出現，會蓋住左上角的名字和右上角的叉叉，幾秒後自己收起來。"""
        if self.layout.name != "touch":
            return False
        u, m = self.h / 720, self.w / 2
        top = int(680 * u)
        part = self.image[top:, int(m - 45 * u):int(m + 45 * u)].astype(np.float32).mean(2)
        rows, rough = part.mean(1), part.std(1)
        side = [self.image[top:, int(a * u + m):int(b * u + m)].astype(np.float32).mean((1, 2)) for a, b in ((-250, -225), (225, 250))]
        for thick in range(max(3, int(4 * u)), int(12 * u) + 1):
            for a in range(4, len(rows) - thick - 4):
                inner, span = rows[a:a + thick], slice(a, a + thick)
                if np.ptp(inner) > 12 or rough[span].max() > 10:
                    continue
                over, under = inner.mean() - rows[a - 4:a - 1].mean(), inner.mean() - rows[a + thick + 1:a + thick + 4].mean()
                if min(abs(over), abs(under)) < 26 or over * under < 0:
                    continue
                if all(abs(inner.mean() - s[span].mean()) > 20 for s in side):       # 橫條有頭有尾，不是橫貫畫面的線
                    return True
        return False

    @cached_property
    def fighting(self):
        """戰鬥中：右上角有暫停和雙箭頭。電腦版的圖示比手機版小。"""
        box = self.layout.box("fight")
        if self.layout.name == "touch":
            pause = self.icon("pause", self.around("pause", 22, 20), 13, 16)[0]
            if pause > .80:
                return True
            fast = self.icon("fast", box, 29, 17)[0]
        else:
            fast = self.icon("fast", box, 22.7, 13.3, fine=True)[0]
            pause = self.icon("pause", self.around("pause", 26, 22), 9.7, 12, fine=True)[0]
        return bool(pause > .80 or fast > .80 or pause > .62 and fast > .62)

    @cached_property
    def settled(self):
        """觸控戰鬥的按鈕完整顯示著。放技能時整排會淡出淡入，外框看不見，自動開著也像關著；那時候按下去反而會關掉。
        真畫面：暫停的兩條白線平常 240 以上，淡出淡入的時候 160 以下。"""
        part = self.crop(self.around("pause", 16, 14))
        return part.size > 0 and float(np.percentile(part.astype(np.float32) @ np.array((.299, .587, .114), np.float32), 97)) >= 200

    def switch_on(self, name):
        """觸控戰鬥介面的開關：打開時外面有一圈細框。"""
        part = self.crop(self.around(name, 35, 18))
        if part.size == 0:
            return None
        rows = (part.astype(np.float32) @ np.array((.299, .587, .114), np.float32)).mean(1)
        edge = []
        n = len(rows)
        for half in (rows[:n // 2], rows[n // 2:]):
            best = 0.0
            for i in range(1, len(half) - 1):
                side = min(half[max(0, i - 4):i].min(), half[i + 1:i + 5].min())
                best = max(best, half[i] - side)
            edge.append(best)
        # 上下兩條介面底線本來就有一點亮，外框明顯更亮
        return bool(min(edge) > 34)

    @cached_property
    def more(self):
        """對話的金色「下一句」箭頭在不在。"""
        part = self.crop(self.around("next", 22, 14)).astype(np.int16)
        if part.size == 0:
            return False
        r, g, b = part[..., 0], part[..., 1], part[..., 2]
        gold = (r > 165) & (g > 140) & (b > 75) & (r - b > 28) & (r - b < 120) & (r >= g)
        count = gold.sum() / self.layout.unit ** 2
        if not 25 < count < 330:
            return False
        return self.icon("next", self.around("next", 22, 16), 18, 10)[0] > .62

    @cached_property
    def lesson(self):
        """教學頁：上方中間有青綠色的書本圖示。"""
        x, y = self.w / 2, 54 * self.layout.unit
        part = self.crop((x - 40 * self.layout.unit, y - 34 * self.layout.unit, x + 40 * self.layout.unit, y + 34 * self.layout.unit))
        r, g, b = (part[..., i].astype(np.int16) for i in range(3))
        teal = (g > 185) & (b > 150) & (g - r > 70) & (abs(g - b) < 75)
        return bool(teal.sum() > 130 * self.layout.unit ** 2)

    @cached_property
    def coach(self):
        """教學硬要你按的那一塊，或只有說明的框；不是教學就是 None。"""
        return coach.read(self.image, self.layout.unit)

    @cached_property
    def skip(self):
        """「跳過劇情」圖示的位置，沒有就是 None。"""
        box = self.layout.box("skip")
        for shape, width in (("skip_thin", 22), ("skip", 17)):        # 真畫面上細的那個 .82 以上，粗的只有 .70 到 .75
            score, x, y = self.icon(shape, box, width, 18)
            if score > .74:
                return x, y
        if self.layout.name == "touch":                               # 動畫的「跳過」可能在更靠邊的地方。三千張真畫面裡最像的是戰鬥的加速，只有 .69
            lay, u = self.layout, self.layout.unit
            score, x, y = self.icon("skip_thin", (lay._x("R", 850), 18 * u, lay._x("R", 1272), 82 * u), 22, 18)
            if score > .76:
                return x, y
        return None

    @cached_property
    def shutter(self):
        """相機的快門：右邊中間的白色圓鈕，上面畫著灰色的相機。看到它就是在拍照的畫面；沒有就是 None。"""
        lay, u = self.layout, self.layout.unit
        if lay.name == "touch":
            width, height, box = 40, 31, self.around("shutter", 46, 42)
        else:                                          # 電腦版只知道大小，不知道在哪裡
            width, height, box = 31.5, 24, (lay._x("R", 1500), 300 * u, lay._x("R", 1900), 780 * u)
        score, x, y = self.icon("shutter", box, width, height, dark=True)
        if score < .75:
            return None
        ways = np.linspace(0, 2 * math.pi, 24, endpoint=False)
        xs, ys = (np.clip(np.round(v + .72 * width * u * f(ways)).astype(int), 0, most - 1) for v, f, most in ((x, np.cos, self.w), (y, np.sin, self.h)))
        around = self.image[ys, xs].astype(np.int16)                # 相機圖示外面一圈都是白的，才是那顆圓鈕
        return (x, y) if ((around.min(1) > 190) & (np.ptp(around, 1) < 40)).mean() > .8 else None

    @cached_property
    def options(self):
        """對話選項：[(文字, 圖示種類)]，由上到下。"""
        found, u = [], self.layout.unit
        for text in self.read("option"):
            if text.h < 13 * u or len(fold(text.text)) < 1:
                continue
            box = (text.x1 - 62 * u, text.y - 22 * u, text.x1 + 2 * u, text.y + 22 * u)
            best = max(((self.icon(kind, box, w, h)[0], kind) for kind, w, h in
                        (("go", 26, 24), ("talk", 27, 25), ("leave", 24, 22))), default=(0, ""))
            if best[0] > .6:
                found.append((text, best[1]))
        return found

    # ---- 任務指引 ----

    @cached_property
    def badge(self):
        """左上角追蹤中的任務，名稱前面的小圖示。沒有在追蹤就是 None。"""
        return Badge.learn(self.image, *self.layout.at("badge"), self.layout.unit, 5) if "badge" in self.layout.spots else None

    def find_badge(self, name):
        """電腦版沒有真畫面可以量圖示在哪裡：照任務名稱那行字往左找，找到就記在版面裡，之後每張圖都看那裡。"""
        lay, u = self.layout, self.layout.unit
        if "badge" in lay.spots:
            return
        found = next((b for dx in (16, 20, 12) if (b := Badge.learn(self.image, name.x1 - dx * u, name.y, u))), None)
        if found:
            lay.spots = {**lay.spots, "badge": ("L", (found.at[0] - lay.left) / lay.zoom, found.at[1] / lay.zoom)}
            self.__dict__.pop("badge", None)

    def signs(self, last=None):
        """畫面上的任務圖示：[Sign]，視野裡的、近的在前面。last 是上次的位置，先只看那附近，快很多。沒有在追蹤任務是 None。"""
        if not self.badge:
            return None
        key = "signs", last and tuple(int(v) for v in last)
        if key not in self._parts:
            lay, u = self.layout, self.layout.unit
            whole = 0, 40 * u, self.w, self.h - 30 * u
            near = last and (max(0, last[0] - 230 * u), max(40 * u, last[1] - 130 * u), min(self.w, last[0] + 230 * u), min(self.h - 30 * u, last[1] + 130 * u))
            mx, my = lay.at("map")
            reach, (bx, by) = lay.map_radius * lay.zoom + 8 * u, self.badge.at
            found = []
            for box in (near, whole):
                spots = self.badge.find(self.image, box, ON_SCREEN * u) if box else []
                found = [self._sign(x, y) for _, x, y in spots if math.hypot(x - mx, y - my) > reach and math.hypot(x - bx, y - by) > 14 * u]
                if found:
                    break
            self._parts[key] = sorted(found, key=lambda s: (s.way is not None, s.meters is None, s.meters or 0))
        return self._parts[key]

    def _sign(self, x, y):
        """圖示正下方 29 的地方寫著距離。目標在畫面外時圖示貼在旁邊，只有一個小箭頭，沒有字。
        先只留白色的筆畫再認：97 張真畫面沒有一張認錯，13 張認不出來；那時再照原樣認一次，裁窄一點，旁邊的景色才不會變成數字。"""
        u, way = self.layout.unit, self._pointing(x, y)
        for half, white in ((52, True), (40, False)) if way is None else ():
            part = self.crop((x - half * u, y + 17 * u, x + half * u, y + 42 * u))
            if not part.size or self.reader is None:
                break
            if white:
                light = part.astype(np.float32)
                low, high = light.min(2), light.max(2)
                part = (255 * np.clip((low - 150) / 85, 0, 1) * np.clip((80 - high + low) / 50, 0, 1)).astype(np.uint8)
            text, score = self.reader.line(part)
            if score >= .5 and (meters := distance(text)) is not None:
                return Sign(x, y, meters, None)
        return Sign(x, y, None, way)

    def _pointing(self, x, y):
        """圖示旁邊那個淡黃色小箭頭在哪個方向；沒有就是 None，代表目標在視野裡。真畫面：離圖示中心 23，二十幾到三十幾個點。"""
        u = self.layout.unit
        left, top = max(0, int(x - 30 * u)), max(0, int(y - 30 * u))
        part = self.image[top:int(y + 30 * u) + 1, left:int(x + 30 * u) + 1].astype(np.int16)
        r, g, b = part[..., 0], part[..., 1], part[..., 2]
        ys, xs = np.nonzero((r > 205) & (g > 185) & (r - b > 28) & (r - b < 150) & (np.abs(r - g) < 48))
        dx, dy = xs + left - x, ys + top - y
        far = np.hypot(dx, dy) / u
        ring = (far > 16) & (far < 30)
        if ring.sum() < 12 * u * u:
            return None
        cx, cy = np.median(dx[ring]), np.median(dy[ring])
        near = ring & (np.hypot(dx - cx, dy - cy) < 8 * u)
        cx, cy = dx[near].mean(), dy[near].mean()
        if near.sum() < max(12 * u * u, .7 * ring.sum()) or not 20 < math.hypot(cx, cy) / u < 27:
            return None                                # 主線圖示外圈的光芒也是黃的，但離中心只有 17
        return math.degrees(math.atan2(cx, -cy)) % 360

    @cached_property
    def target(self):
        """小地圖上的任務圖示離自己多遠：(往右幾格, 往下幾格)，格子和 MiniMap 一樣。沒看到是 None。目標就在腳邊時會被自己的箭頭蓋住。"""
        return self.map and self.map.target

    def marker(self, last=None, quick=False):
        """任務標記：(x, y, 公尺)，看不到就是 None。last 是上次的位置，先只看那附近，快很多。
        quick：只看圖示。看不到圖示時要把整張的字讀一遍才找得到公尺數，真手機要一秒多。"""
        signs = self.signs(last)
        if signs or quick and signs is not None:       # 看得到圖示：公尺數讀不出來、或目標在畫面外，就不用再整張找字了
            return next(((s.x, s.y, s.meters) for s in signs if s.meters is not None), None)
        u = self.layout.unit
        if last and "texts" not in self.__dict__:
            x, y = last
            found = self._measure(self.read((max(0, x - 230 * u), max(40 * u, y - 130 * u), min(self.w, x + 230 * u), min(self.h - 40 * u, y + 130 * u))))
            if found:
                return found
        return self._measure(self.texts if "texts" in self.__dict__ else self._meters())

    def _measure(self, texts):
        lay, u = self.layout, self.layout.unit
        mx, my = lay.at("map")
        best = None
        for text in texts:
            line, x = text.text.strip(), text.x
            hit = METERS.match(line)
            if not hit and len(line) > 5 and (hit := STUCK_ON.search(line)):
                x = text.x1 + (text.x2 - text.x1) * (hit.start() + hit.end()) / 2 / len(line)
            if not hit or not 9 * u < text.h < 44 * u:
                continue
            if math.hypot(x - mx, text.y - my) < lay.map_radius * lay.zoom * 1.25:
                continue
            if text.y < 96 * u and x > lay._x("R", lay.width * .89):       # 右上角的連線延遲「103ms」，少認一個字就像距離
                continue
            meters = int(re.sub("[oO]", "0", re.sub(r"[lI|]", "1", hit.group(1) or hit.group(2))))
            if best is None or text.score > best[3]:
                best = (x, text.y, meters, text.score)
        return best[:3] if best else None

    def _meters(self):
        """只讀畫面中間那一大塊，走路時比較快。"""
        u = self.layout.unit
        return self.read((0, 40 * u, self.w, self.h - 40 * u))

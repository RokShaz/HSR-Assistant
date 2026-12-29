"""官方互動地圖的公開資料：每一區有哪些寶箱、傳送點，各在哪裡，還有那一區的地圖長什麼樣子。

資料從 HoYoLAB 的公開網址下載，不用登入，存在玩家自己的裝置上，過一陣子才更新一次。下載不到就回傳空的，寶箱改用別的找法。
位置一律用官方地圖的像素：圖上的位置 = 點的座標 + 這張圖的原點。遊戲裡的地圖頁、小地圖畫的是同一張圖，只是縮放不同，所以對得起來。
"""
import json
import math
import os
import struct
import time
import urllib.parse
import urllib.request
import zlib
from functools import cached_property
from pathlib import Path

import numpy as np

from . import words as W
from .ocr import regions
from .words import fold, near

API = "https://sg-act-public-api-static.hoyolab.com/common/srmap/sr_map/v1/map/"
ARGS = {"app_sn": "sr_map", "lang": "zh-tw", "app_version": "de16a09fca4e0ab89acf69fe0c12514f"}
DISTINCT, MATCH_GAP = 8, .03  # 相隔幾個地圖像素算不同地點、分數差多少才分得出來
PAPER = 230                # 遊戲把半透明的地圖疊在這個亮度的紙上
ROOM = 8                   # 最多留幾張地圖在記憶體裡：連同算好的地板，一張大約 10～48 MB，鋤大地跑一輪會經過幾十張。同一區最多六層樓
STAIR = 160                # 樓梯的橫線是灰的，多半在 100～150
FLOOR, LINE = 122, 236     # 疊好之後：比 FLOOR 暗是地板（含樓梯），比 LINE 亮是牆的白線（底圖最亮只有 230；欄杆只有一兩個像素寬，沒那麼白）
JADE = {"普通": 5, "豐厚": 20, "貴重": 30, "撲滿": 60}             # 開一個（打贏一次撲滿）拿多少星瓊
HIDDEN, PUZZLE, ANCHOR, FOE = {657, 669, 670, 671}, {658, 665, 666, 667}, 24, 21


def download(url, limit=80_000_000):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=25) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("檔案太大")
    return data


# ---- 圖片 ----

def unfilter(types, body, above):
    """還原 PNG 一疊橫列的壓縮前處理。每個像素要靠左、上、左上三個已經還原的像素，所以沿著斜線一次算一整排。
    types：每列用哪一種；body：(列, 行, 通道)；above：上一列。"""
    rows, wide, deep = body.shape
    slant = np.zeros((wide + rows + 2, rows + 1, deep), np.int16)        # slant[x + r + 1, r]：第 r 列（0 是上一列）第 x 行
    given = np.zeros_like(slant)
    slant[1:wide + 1, 0] = above
    for r in range(1, rows + 1):
        given[r + 1:r + 1 + wide, r] = body[r - 1]
    kind = types.reshape(-1, 1)
    one, two, three, four = ((kind == n) for n in (1, 2, 3, 4))
    for t in range(2, wide + rows + 1):
        lo, hi = max(1, t - wide), min(rows, t - 1) + 1
        a, b, c = slant[t - 1, lo:hi], slant[t - 1, lo - 1:hi - 1], slant[t - 2, lo - 1:hi - 1]
        part = slice(lo - 1, hi - 1)
        guess = np.where(one[part], a, 0)
        if two[part].any():
            guess = np.where(two[part], b, guess)
        if three[part].any():
            guess = np.where(three[part], (a + b) >> 1, guess)
        if four[part].any():
            pa, pb, pc = np.abs(b - c), np.abs(a - c), np.abs(a + b - 2 * c)
            guess = np.where(four[part], np.where((pa <= pb) & (pa <= pc), a, np.where(pb <= pc, b, c)), guess)
        slant[t, lo:hi] = (given[t, lo:hi] + guess) & 255
    out = np.empty((rows, wide, deep), np.uint8)
    for r in range(1, rows + 1):
        out[r - 1] = slant[r + 1:r + 1 + wide, r]
    return out


def png(data, block=192):
    """解開 PNG，疊在紙色上變成一張灰階圖（取最亮的那個顏色）。只認 8 位元、不交錯的；其他回傳 None。"""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    at, palette, clear, packed, head = 8, None, None, [], None
    while at + 8 <= len(data):
        size, kind = struct.unpack(">I4s", data[at:at + 8])
        part = data[at + 8:at + 8 + size]
        at += 12 + size
        if kind == b"IHDR":
            head = struct.unpack(">IIBBBBB", part)
        elif kind == b"PLTE":
            palette = np.frombuffer(part, np.uint8).reshape(-1, 3)
        elif kind == b"tRNS":
            clear = np.frombuffer(part, np.uint8)
        elif kind == b"IDAT":
            packed.append(part)
        elif kind == b"IEND":
            break
    if not head or head[2] != 8 or head[6] or head[3] not in (0, 2, 3, 4, 6) or head[0] * head[1] > 150_000_000:
        return None
    wide, high, color = head[0], head[1], head[3]
    deep = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color]
    if color == 3:
        shade = np.zeros(256, np.float32) + PAPER
        if palette is None:
            return None
        alpha = np.full(len(palette), 255, np.float32)
        if clear is not None:
            alpha[:len(clear)] = clear[:len(palette)]
        shade[:len(palette)] = palette.max(1) * (alpha / 255) + PAPER * (1 - alpha / 255)
    result, stride = np.empty((high, wide), np.uint8), wide * deep + 1
    opened, rest, above, done = zlib.decompressobj(), b"".join(packed), np.zeros((wide, deep), np.int16), 0
    ready = b""
    while done < high:
        want = min(block, high - done) * stride
        while len(ready) < want:
            more = opened.decompress(rest, max(want - len(ready), 1 << 16))
            rest = opened.unconsumed_tail
            if not more:
                return None                                   # 檔案不完整
            ready += more
        raw, ready = np.frombuffer(ready[:want], np.uint8).reshape(-1, stride), ready[want:]
        body = raw[:, 1:].reshape(len(raw), wide, deep)
        if not above.any() and not body.any():                # 整疊都是透明的
            lines = np.zeros((len(raw), wide, deep), np.uint8)
        elif (raw[:, 0] == 0).all():
            lines = body
        else:
            lines = unfilter(raw[:, 0], body, above)
        above = lines[-1].astype(np.int16)
        if color == 3:
            tone = shade[lines[..., 0]]
        else:
            tone = (lines[..., :3] if deep >= 3 else lines[..., :1]).max(2).astype(np.float32)
            if deep in (2, 4):
                alpha = lines[..., -1].astype(np.float32) / 255
                tone = tone * alpha + PAPER * (1 - alpha)
        result[done:done + len(raw)] = np.round(tone)
        done += len(raw)
    return result


# ---- 對圖 ----

def _handy(n):
    """不小於 n、做傅立葉轉換比較快的長度。"""
    while True:
        m = n
        for p in (2, 3, 5):
            while m % p == 0:
                m //= p
        if m == 1:
            return n
        n += 1


def slide(big, small):
    """small 放在 big 的每個位置，對應的格子相乘再加起來。回傳每個位置的總和。"""
    high, wide = big.shape[0] - small.shape[0] + 1, big.shape[1] - small.shape[1] + 1
    size = _handy(big.shape[0]), _handy(big.shape[1])
    return np.fft.irfft2(np.fft.rfft2(big, size) * np.conj(np.fft.rfft2(small, size)), size)[:high, :wide]


def shrink(mask, scale, box=None):
    """把圖縮放成 scale 倍，每一格是那一小塊的平均。box 是要哪一塊（縮放後的格子，可以超出圖外，外面當作 0）。"""
    high, wide = mask.shape
    x1, y1, x2, y2 = box or (0, 0, int(wide * scale), int(high * scale))
    xs, ys = np.arange(x1, x2 + 1) / scale, np.arange(y1, y2 + 1) / scale
    left, right, top, low = (np.clip(f(v).astype(int), 0, n) for v, n, f in
                             ((xs[:-1], wide, np.floor), (xs[1:], wide, np.ceil), (ys[:-1], high, np.floor), (ys[1:], high, np.ceil)))
    a, b = (int(top.min()), int(left.min())) if len(top) and len(left) else (0, 0)
    c, d = (int(low.max()), int(right.max())) if len(low) and len(right) else (0, 0)
    if c <= a or d <= b:
        return np.zeros((len(top), len(left)), np.float32)
    part = mask[a:c, b:d]
    total = np.zeros((part.shape[0] + 1, part.shape[1] + 1), np.float64)
    total[1:, 1:] = part.astype(np.float64).cumsum(0).cumsum(1)
    top, low, left, right = (np.clip(v - o, 0, n) for v, o, n in ((top, a, c - a), (low, a, c - a), (left, b, d - b), (right, b, d - b)))
    area = np.maximum((low - top)[:, None] * (right - left)[None], 1)
    return ((total[np.ix_(low, right)] - total[np.ix_(top, right)] - total[np.ix_(low, left)] + total[np.ix_(top, left)]) / area).astype(np.float32)


def _grow(mask, times):
    """往上下左右各長大 times 格。"""
    for _ in range(times):
        last, mask = mask, mask.copy()
        mask[1:] |= last[:-1]
        mask[:-1] |= last[1:]
        mask[:, 1:] |= last[:, :-1]
        mask[:, :-1] |= last[:, 1:]
    return mask


class Sheet:
    """一張地圖（一個地區的一層樓）：哪裡走得過去、寶箱和傳送點在哪裡。"""

    def __init__(self, number, name, gray, corner, points=()):
        self.number, self.name, self.gray = number, name, gray
        self.x0, self.y0 = corner                                # gray 是裁掉空白之後的圖，這是它在原圖的左上角
        self.floor, self.line = gray < FLOOR, gray >= LINE
        self.points = list(points)

    @cached_property
    def walk(self):
        """走得過去的地方：地板，加上夾在地板中間的灰色細線（樓梯、地上的花紋）。白線和底圖不算，
        四個像素（不到兩公尺）以下的黑色細條：兩邊有白線的是窄門，沒有的是房子的外框，不算。"""
        walk = self.floor | ~_grow(~_grow(self.floor, 2), 2) & (self.gray < STAIR)
        return walk & (_grow(~_grow(~walk, 2), 3) | _grow(self.line, 3))

    @property
    def anchors(self):
        return [p for p in self.points if p["kind"] == "傳送"]

    @property
    def chests(self):
        return [p for p in self.points if p["kind"] in JADE]

    @property
    def foes(self):
        return [p for p in self.points if p["kind"] == "敵"]

    def locate(self, seen, scales, x, y, reach, pull=.0004):
        """小地圖現在對到圖上哪裡：在 (x, y) 附近 reach 個像素內找，回傳 (把握度, x, y, 比例)。
        比例是圖上一個像素等於小地圖幾格。跑起來的時候遊戲會把小地圖拉遠，所以每次都試幾個比例。
        pull：離猜的位置越遠越扣分。空曠的地方到處都長得一樣，這樣才不會亂跳。"""
        look, weight = seen
        half, missed = look.shape[0] // 2, (0.0, x, y, float(scales[0]))
        if weight < look.size * .12:
            return missed
        matches = []
        for scale in scales:
            r = max(2, int(round(reach * scale)))
            cx, cy, w = int(round((x - self.x0) * scale)), int(round((y - self.y0) * scale)), half + r
            part = shrink(self.floor, scale, (cx - w, cy - w, cx + w + 1, cy + w + 1)) * 2 - 1
            score = slide(part, look) / weight
            ys, xs = np.ogrid[-r:r + 1, -r:r + 1]
            dy, dx = divmod(int((score - pull * (xs ** 2 + ys ** 2)).argmax()), 2 * r + 1)
            value = min(float(score[dy, dx]), 1.)
            if value > 0:
                matches.append((value, self.x0 + (cx + dx - r) / scale, self.y0 + (cy + dy - r) / scale, float(scale)))
        if not matches:
            return missed
        # 不同倍率的相同圖案，FFT 的尾差和倍率排列都不能決定要走去哪個房間。
        # 只在接近浮點誤差的同分候選中比較原圖距離，保留走廊中原有的推算。
        top = max(m[0] for m in matches)
        tied = [m for m in matches if top - m[0] <= 1e-6]
        distance = lambda m: math.hypot(m[1] - x, m[2] - y)
        best = min(tied, key=distance)
        if any(math.dist(m[1:3], best[1:3]) >= DISTINCT and distance(m) - distance(best) <= .5 for m in tied):
            return missed
        return best

    def measure(self, seen, x, y):
        """第一次到這張地圖：人在 (x, y) 附近，量小地圖和官方圖的比例。回傳 (把握度, 比例)；看不出來是 (0, None)。"""
        tried = [(self.locate(seen, (float(scale),), x, y, 9)[0], float(scale)) for scale in .68 * 1.04 ** np.arange(-22, 23)]
        best, scale = max(tried)
        off = max((s for s, k in tried if not .85 < k / scale < 1.18), default=0)
        return (best, scale) if best > .55 and best - off > .04 else (0.0, None)

    def fit(self, view, box, hint=None):
        """遊戲的地圖頁對到官方圖：回傳 (把握度, 縮放, 左, 上)，畫面位置 = 圖上位置 × 縮放 + (左, 上)。
        box 是畫面上畫地圖的那一塊；hint 是上次的縮放，有的話先試它附近。"""
        u = view.layout.unit
        scene = _bare(chart_look(view.crop(box)), u)
        k = .2 / u
        small = _squash(scene, k)
        weight = float(np.abs(small).sum())
        # 畫面上多半是底圖的時候，隨便放在哪裡都有八九成一樣。扣掉「整塊都當作底圖（或地板）」就能拿到的分數，剩下的才是真的像
        plain = abs(float(small.sum())) / max(1.0, weight)
        if weight < 200 or plain > .96 or not (small > .5).any():
            return 0.0, 1.0, 0.0, 0.0
        alike = lambda score: max(0.0, (score - plain) / (1 - plain))
        steps = sorted(1.5 * 1.05 ** np.arange(-27, 18), key=lambda s: abs(np.log(s / (hint / u if hint else 1.5))))
        tried = {}
        for step in steps:
            tried[step] = self._place(small, weight, step * u * k)
            best = max(tried, key=lambda s: tried[s][0])
            # 夠像、而且兩邊都試過比較差，就不用再試了
            if alike(tried[best][0]) > .75 and all(any(abs(s / (best * w) - 1) < .01 for s in tried) for w in (1.05, 1 / 1.05)):
                break
        best = max(tried, key=lambda s: tried[s][0])
        score, x, y = tried[best]
        if alike(score) < .35:
            return alike(score), best * u, 0.0, 0.0
        # 再用比較細的圖微調
        fine = .5 / u
        small2, spot = _squash(scene, fine), (x, y)
        weight2, finest = float(np.abs(small2).sum()), (-1.0, best, x, y)
        for step in best * 1.01 ** np.arange(-4, 5):
            scale = step * u * fine
            cx, cy, r = int(round((spot[0] - self.x0) * scale)), int(round((spot[1] - self.y0) * scale)), 9
            h, w = small2.shape
            part = shrink(self.floor, scale, (cx - r, cy - r, cx + w + r, cy + h + r)) * 2 - 1
            found = slide(part, small2) / max(1.0, weight2)
            dy, dx = divmod(int(found.argmax()), found.shape[1])
            finest = max(finest, (float(found[dy, dx]), float(step), self.x0 + (cx + dx - r) / scale, self.y0 + (cy + dy - r) / scale))
        score, step, x, y = finest
        scale = step * u
        return alike(score), scale, box[0] - x * scale, box[1] - y * scale

    def _place(self, small, weight, scale):
        """畫面那一塊放在圖上哪裡最像：(把握度, 那一塊左上角在圖上的 x, y)。"""
        h, w = small.shape
        high, wide = int(self.floor.shape[0] * scale), int(self.floor.shape[1] * scale)
        if high < 6 or wide < 6 or high > 2600 or wide > 2600:
            return 0.0, 0.0, 0.0
        a, b = h * 3 // 4, w * 3 // 4                              # 畫面可以有一部分在圖外面
        part = shrink(self.floor, scale, (-b, -a, wide + b, high + a)) * 2 - 1
        if part.shape[0] < h or part.shape[1] < w:
            return 0.0, 0.0, 0.0
        score = slide(part, small) / weight
        y, x = divmod(int(score.argmax()), score.shape[1])
        return float(score[y, x]), self.x0 + (x - b) / scale, self.y0 + (y - a) / scale


def _squash(look, k):
    """把 +1／-1／0 的圖縮小：每格取平均。"""
    return shrink(look, k)


def chart_look(part):
    """遊戲的地圖頁：地板（中性的深灰）是 1，紙和底圖是 -1，有顏色的圖示和看不出來的是 0。"""
    part = part.astype(np.int16)
    high, low = part.max(2), part.min(2)
    flat = high - low < 22
    return np.where(flat & (high < 108), 1, np.where(flat & (high > 120), -1, 0)).astype(np.float32)


def _bare(scene, u):
    """地圖頁最上面寫寶箱數的黑色長條和地板一樣黑，拿掉。地圖小的時候它比整張地圖還大，不拿掉就會對不上。"""
    for x1, y1, x2, y2, area in regions(scene[:int(90 * u)] > 0):
        wide, high = x2 - x1, y2 - y1
        if y2 < int(90 * u) and 28 * u <= high <= 52 * u and 110 * u <= wide <= 330 * u and area > .72 * wide * high:
            scene[y1:y2, x1:x2] = 0
    return scene


def map_look(found):
    """左上角的小地圖：地板是 1、不是地板是 -1、看不出來的是 0（圖示、鏡頭扇形、最外圈）。回傳 (圖, 加起來有多少)。
    牆外面是透明的，會透出後面的場景，所以只有顏色很中性的深灰才算地板；最外圈本來就會淡掉，不看。
    比地板亮一點的灰色多半是牆外的底圖，偶爾是樓梯，所以只算一點點。"""
    r, g, b = found.rgb[..., 0], found.rgb[..., 1], found.rgb[..., 2]
    high, low = found.rgb.max(2), found.rgb.min(2)
    flat = high - low < 15
    floor, maybe = flat & (high < 66), flat & (high >= 66) & (high < 92)
    cone = (r < 85) & (g < 180) & (b < 190) & (g - r > 4) & (b - r > 8) & (abs(b - g) < 26) & (high < 150)
    blue = found._thick((b > 170) & (b - r > 60), 2)
    known = (found.dist < found.n // 2 * .85) & ~found.icon & ~blue & (floor | maybe | ~cone)
    look = (np.where(floor, 1, np.where(maybe, -.4, -1)) * known).astype(np.float32)
    return look, float(np.abs(look).sum())


# ---- 下載 ----

def alike(a, b):
    """兩個名字像不像，0 到 1。長短差很多的不算像（「奧赫瑪」和「永恆聖城奧赫瑪」不是同一區）。"""
    a, b = fold(a), fold(b)
    return 2 * near(a, b) * min(len(a), len(b)) / max(1, len(a) + len(b))


class GuideMap:
    def __init__(self, folder, say=lambda text: None, fetch=download, picture=None):
        self.folder, self.say, self.fetch = Path(folder), say, fetch
        self.system = picture                                # 自己解不開的圖片交給手機系統解
        self.sheets, self.missed = {}, 0                     # missed：連續幾次抓不到，網路不通就不要一直等

    @property
    def off(self):
        return self.missed >= 3

    def _json(self, name, path, days, **args):
        """下載一份清單；days 天內抓過就用存好的。抓不到就用舊的，沒有舊的回傳 None。"""
        file = self.folder / (name + ".json")
        old = None
        try:
            old = json.loads(file.read_text(encoding="utf-8"))
            if 0 <= time.time() - old["at"] < days * 86400:
                return old["data"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        if not self.off:
            try:
                answer = json.loads(self.fetch(API + path + "?" + urllib.parse.urlencode({**args, **ARGS})))
                if answer.get("retcode") == 0 and answer.get("data"):
                    self.missed = 0
                    self._write(file, json.dumps({"at": time.time(), "data": answer["data"]}, ensure_ascii=False).encode("utf-8"))
                    return answer["data"]
                self.missed += 1
            except (OSError, ValueError, AttributeError):
                self.missed += 1
        return old.get("data") if isinstance(old, dict) else None

    def _write(self, file, data):
        self.folder.mkdir(parents=True, exist_ok=True)
        temporary = file.with_suffix(".tmp")
        temporary.write_bytes(data)
        os.replace(temporary, file)

    def worlds(self):
        data = self._json("tree", "tree", 7, map_id=38)
        return (data or {}).get("tree") or []

    def areas(self, world):
        """這個世界看得到的地區：[(名稱, [(樓層編號, 樓層名稱)])]。"""
        keys = W.WORLDS.get(world) or ((fold(world),) if world else ())
        found = []
        for one in self.worlds():
            if not any(k in fold(one.get("name") or "") for k in keys):
                continue
            for area in one.get("children") or ():
                floors = [(c["id"], c.get("name") or "") for c in area.get("children") or () if c.get("node_type") == 2]
                if floors and not area.get("is_hide"):
                    found.append((area.get("name") or "", floors))
        return found

    def floors(self, world, area):
        """遊戲裡的地區名稱 → 官方地圖上的每一層樓 [(編號, 名稱)]；找不到是空的。"""
        if not area:
            return []
        best = max(((alike(name, area), floors) for name, floors in self.areas(world)), key=lambda item: item[0], default=(0, []))
        return best[1] if best[0] >= .8 else []

    def points(self, number):
        """一層樓的寶箱和傳送點；下載不到是 None。"""
        data = self._json(f"points-{number}", "point/list", 7, map_id=number)
        info = self._json(f"info-{number}", "info", 30, map_id=number)
        if not data or not info:
            return None
        try:
            origin = json.loads(info["info"]["detail"])["origin"]
            labels = {label["id"]: label for label in data.get("label_list") or ()}
            found = []
            for p in data.get("point_list") or ():
                label = labels.get(p["label_id"]) or {}
                name, kin = fold(label.get("name") or ""), {p["label_id"], label.get("parent_id")}
                kind = ("傳送" if p["label_id"] == ANCHOR else "敵" if FOE in kin else "撲滿" if "次元扑满" in name else None if "战利品" not in name else
                        "豐厚" if "丰厚" in name else "貴重" if "贵重" in name else "普通")
                if kind:
                    found.append({"id": p["id"], "x": float(p["x_pos"]) + origin[0], "y": float(p["y_pos"]) + origin[1], "kind": kind,
                                  "how": "puzzle" if kin & PUZZLE else "hidden" if kin & HIDDEN else "open"})
            return found
        except (KeyError, TypeError, ValueError, IndexError):
            return None

    def note(self, number):
        """一個點的文字說明（怎麼拿到）；沒有或下載不到是空的。"""
        data = self._json(f"note-{number}", "point/info", 90, point_id=number)
        return str(((data or {}).get("info") or {}).get("content") or "")

    def sheet(self, number, name=""):
        """一層樓的地圖；下載不到或圖打不開是 None。"""
        if number in self.sheets:
            self.sheets[number] = self.sheets.pop(number)      # 剛用過的排到最後面
            return self.sheets[number]
        points, info = self.points(number), self._json(f"info-{number}", "info", 30, map_id=number)
        picture = self._picture(number, info) if points is not None and info else None
        held = [k for k, sheet in self.sheets.items() if sheet]
        if picture and len(held) >= ROOM:                      # 最久沒用的先放掉，要用再從手機裡的檔案讀
            del self.sheets[held[0]]
        self.sheets[number] = Sheet(number, name, *picture, points) if picture else None
        return self.sheets[number]

    def _open(self, data):
        tile = png(data)
        if tile is None and self.system:
            found = self.system(data)
            if found:
                wide, high, raw = found
                pixels = np.frombuffer(raw, np.uint8).reshape(high, wide, 4)
                tile = np.clip(pixels[..., :3].max(2) + PAPER * (1 - pixels[..., 3] / 255.0), 0, 255).astype(np.uint8)
        return tile

    def _picture(self, number, info):
        file = self.folder / f"map-{number}.npz"
        try:
            detail = json.loads(info["info"]["detail"])
            rows = [row if isinstance(row, list) else [row] for row in detail["slices"]]
            urls = [[(cell or {}).get("url") or "" for cell in row] for row in rows]
            wide, high = (int(v) for v in detail["total_size"])
        except (KeyError, TypeError, ValueError):
            return None
        key = json.dumps(urls)
        try:
            with np.load(file) as saved:
                if str(saved["key"]) == key:
                    return saved["gray"], tuple(int(v) for v in saved["corner"])
        except (OSError, ValueError, KeyError, EOFError, zlib.error):
            pass
        if not urls or not any(any(row) for row in urls) or wide * high > 150_000_000 or self.off:
            return None
        self.say("下載這一區的官方地圖（只有第一次要下載）")
        whole = np.full((high, wide), PAPER, np.uint8)
        for j, row in enumerate(urls):
            for i, url in enumerate(row):
                if not url:
                    continue
                try:
                    tile = self._open(self.fetch(url))
                    self.missed = 0
                except (OSError, ValueError, zlib.error, struct.error):
                    self.missed += 1
                    tile = None
                if tile is None:
                    return None
                x, y = wide * i // len(row), high * j // len(urls)
                w, h = min(tile.shape[1], wide - x), min(tile.shape[0], high - y)
                whole[y:y + h, x:x + w] = tile[:h, :w]
        ys, xs = np.flatnonzero((whole != PAPER).any(1)), np.flatnonzero((whole != PAPER).any(0))
        if len(ys) < 10 or len(xs) < 10:
            return None
        pad = 8
        y1, y2, x1, x2 = max(0, ys[0] - pad), min(high, ys[-1] + pad + 1), max(0, xs[0] - pad), min(wide, xs[-1] + pad + 1)
        gray = whole[y1:y2, x1:x2].copy()
        self.folder.mkdir(parents=True, exist_ok=True)
        temporary = self.folder / f"map-{number}.tmp.npz"
        np.savez_compressed(temporary, gray=gray, corner=np.array((x1, y1)), key=np.array(key))
        os.replace(temporary, file)
        return gray, (int(x1), int(y1))

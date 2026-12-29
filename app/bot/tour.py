"""照官方互動地圖的座標去開寶箱。

先把遊戲的地圖頁對到官方地圖，就知道自己和每個寶箱在哪裡；接著算路，近的先去，用傳送比較快就傳送。
走路的時候一直拿左上角的小地圖去對官方地圖，所以隨時知道走到哪，不會在同一區亂繞。
要解謎才會出現的寶箱不去，記下來告訴玩家。
"""
import math
import re
from collections import Counter, deque

import numpy as np

from . import clock
from . import words as W
from .guidemap import DISTINCT, JADE, MATCH_GAP, map_look, shrink
from .ocr import regions
from .words import fold

STEP = 3               # 算路時幾個像素當一格（官方地圖一個像素大約 0.4 公尺）
PACE, RIDE = 15, 14    # 跑一秒大約幾個像素（含停下來看路的時間）、傳送一次大約幾秒
RUN = 25
AHEAD = 1.2            # 沒對上小地圖的時候，照跑的方向最多往前推幾秒
SCALE = .75            # 站著的時候，官方地圖一個像素等於小地圖幾格（真畫面量的，每張圖第一次去會再量一次）
HERE, STILL = .68, .55  # 小地圖和官方圖要多像：第一次找自己在哪（真畫面對的至少 .81，錯的地方最高 .67）、已經在追蹤時
ENOUGH = .5             # 遊戲的地圖頁和官方圖要多像才算對上（真畫面對的至少 .85，錯的地方最高 .34）
ZOOMS = (1, .93, .86, .8)      # 跑起來小地圖會拉遠（真畫面量到從 .76 變 .60），站一陣子才拉回來
TASK = re.compile(r"解谜|解密|谜题|机关|密码|钥匙|任务|小游戏|剧情|迷宫|棋")       # 說明裡寫到這些的，現在多半還拿不到
LEVEL = re.compile(r"(?:([fb])([1-9il])|([1-9])([fb层]))$")


class Grid:
    """把官方地圖變成一格一格的，用來算路。"""

    def __init__(self, sheet):
        self.sheet, n = sheet, STEP
        h, w = sheet.floor.shape[0] // n, sheet.floor.shape[1] // n
        part = lambda mask: mask[:h * n, :w * n].reshape(h, n, w, n).mean((1, 3))
        self.free = (part(sheet.walk) >= .55) & (part(sheet.line) < .12)      # 細細的欄杆也是牆，漏掉一格就會一直想從那裡穿過去
        self.free[[0, -1]] = self.free[:, [0, -1]] = False
        self.shut = np.zeros(self.free.shape, np.int8)      # 在這裡卡住過幾次：一次先當作很難走，兩次就當作過不去
        self.age, self.cache = 0, {}
        self.h, self.w = h, w
        self._price()

    def _price(self):
        wall = ~self.free | (self.shut > 1)
        near = [wall]
        for _ in range(2):                            # 離牆越近越貴，才不會貼著牆角走
            last, grown = near[-1], near[-1].copy()
            grown[1:] |= last[:-1]
            grown[:-1] |= last[1:]
            grown[:, 1:] |= last[:, :-1]
            grown[:, :-1] |= last[:, 1:]
            near.append(grown)
        price = np.where(near[1], 4, np.where(near[2], 2, 1)) + 25 * (self.shut == 1)
        self.price = np.where(wall, 0, price).ravel().tolist()

    def cell(self, x, y):
        return int((x - self.sheet.x0) // STEP), int((y - self.sheet.y0) // STEP)

    def spot(self, number):
        j, i = divmod(number, self.w)
        return self.sheet.x0 + (i + .5) * STEP, self.sheet.y0 + (j + .5) * STEP

    def near(self, x, y, reach=8):
        """離 (x, y) 最近、走得到的一格；reach 格內都沒有是 None。"""
        i, j = self.cell(x, y)
        y1, y2, x1, x2 = max(0, j - reach), min(self.h, j + reach + 1), max(0, i - reach), min(self.w, i + reach + 1)
        if y1 >= y2 or x1 >= x2:
            return None
        ys, xs = np.nonzero(self.free[y1:y2, x1:x2] & (self.shut[y1:y2, x1:x2] < 2))
        if not len(xs):
            return None
        best = int(((xs + x1 - i) ** 2 + (ys + y1 - j) ** 2).argmin())
        return int(ys[best] + y1) * self.w + int(xs[best] + x1)

    def spread(self, start):
        """從一格走到其他每一格要多遠：(每格的路程, 每格從哪裡來)。同一個起點算過就留著。"""
        key = start, self.age
        if key in self.cache:
            return self.cache[key]
        w, price = self.w, self.price
        far, back = [1 << 30] * len(price), [-1] * len(price)
        far[start], buckets, at, top = 0, {0: deque([start])}, 0, 0
        while at <= top:
            queue = buckets.pop(at, None)
            while queue:
                c = queue.popleft()
                if far[c] != at:
                    continue
                for n in (c - 1, c + 1, c - w, c + w):
                    if price[n] and at + 2 * price[n] < far[n]:
                        far[n], back[n] = at + 2 * price[n], c
                        buckets.setdefault(far[n], deque()).append(n)
                        top = max(top, far[n])
                for a, b in ((-1, -w), (-1, w), (1, -w), (1, w)):
                    n = c + a + b
                    if price[n] and price[c + a] and price[c + b] and at + 3 * price[n] < far[n]:     # 兩邊都空著才能斜著走
                        far[n], back[n] = at + 3 * price[n], c
                        buckets.setdefault(far[n], deque()).append(n)
                        top = max(top, far[n])
            at += 1
        if len(self.cache) > 12:
            self.cache.clear()
        self.cache[key] = far, back
        return far, back

    def path(self, back, goal):
        """一路上的點（圖上的位置），從起點到 goal。"""
        steps = [goal]
        while back[steps[-1]] >= 0:
            steps.append(back[steps[-1]])
        return [self.spot(c) for c in reversed(steps)]

    def block(self, x, y, reach=1):
        """在這裡卡住了，之後算路盡量繞開。"""
        i, j = self.cell(x, y)
        self.shut[max(0, j - reach):j + reach + 1, max(0, i - reach):i + reach + 1] += 1
        self.age += 1
        self.cache.clear()
        self._price()

    @staticmethod
    def seconds(cost):
        return cost / 2 * STEP / PACE


class Tracker:
    """隨時知道自己在官方地圖的哪裡。走路用的拼圖（Atlas）直接鋪上官方地圖的牆和地板，拼圖上的一格永遠對到圖上同一個地方，
    所以還沒看到的轉角也知道怎麼繞；自己的位置則是每次拿小地圖去對出來的。"""

    def __init__(self, sheet, walker, scale=SCALE):
        self.sheet, self.walker, self.scale = sheet, walker, scale       # scale：站著的時候小地圖的比例，拼圖也用這個
        self.now = scale                                         # 小地圖現在的比例
        self.base, self.sure, self.score = None, -99.0, 0.0      # 拼圖的 (0, 0) 在圖上哪裡、上次對得上是什麼時候、像不像

    def put(self, x, y, sure=True):
        """人在圖上的 (x, y)：以這裡為中心重新鋪一張拼圖，撞過的地方留著。"""
        atlas, s = self.walker.atlas, self.scale
        n, bump, old = atlas.SIZE, atlas.bump, self.base
        atlas.reset()
        self.base = x - (n // 2) / s, y - (n // 2) / s
        if old and bump.any():
            dx, dy = (int(round((b - a) * s)) for a, b in zip(old, self.base))
            if abs(dx) < n and abs(dy) < n:
                atlas.bump[max(0, -dy):n - max(0, dy), max(0, -dx):n - max(0, dx)] = bump[max(0, dy):n - max(0, -dy), max(0, dx):n - max(0, -dx)]
        left, top = (int(round((b - o) * s)) for b, o in zip(self.base, (self.sheet.x0, self.sheet.y0)))
        box = left, top, left + n, top + n
        walk = shrink(self.sheet.walk, s, box)
        atlas.floor[:] = walk > .5
        atlas.wall[:] = walk < .7          # 不能走的地方全部當牆：牆裡面是灰的，只認白線會有洞
        atlas.seen[:] = 1
        atlas.firm = True
        self.walker.point = None
        if sure:
            self.sure = clock.now()

    def where(self):
        x, y = self.walker.atlas.fine
        return self.base[0] + x / self.scale, self.base[1] + y / self.scale

    def cell(self, x, y):
        return (x - self.base[0]) * self.scale, (y - self.base[1]) * self.scale

    def see(self, found):
        """看一眼小地圖，更新自己的位置。回傳這一張有沒有對上。"""
        atlas, now = self.walker.atlas, clock.now()
        late = now - self.sure
        # 兩張截圖之間會跑十幾個像素：照剛才推搖桿的方向，從應該跑到的地方開始找，不然會越落越後面，最後跟丟。
        # 剛才還對得上就只找附近；一陣子沒對上（打完架、剛傳送過來）找大一點的範圍
        way, ahead = self.walker.way, RUN * min(late, AHEAD) if atlas.pushed >= self.sure else 0
        x, y = self.where()
        if way is not None and ahead:
            x, y = x + ahead * math.sin(math.radians(way)), y - ahead * math.cos(math.radians(way))
        self.score, x, y, scale = self.sheet.locate(map_look(found), [self.scale * z for z in ZOOMS], x, y, min(48, 9 + .6 * ahead + 16 * max(0, late - .6)))
        if self.score > STILL:
            atlas.put(*self.cell(x, y))
            self.now, self.sure, atlas.zoom = scale, now, scale / self.scale
        n = atlas.SIZE
        if min(atlas.x, atlas.y, n - atlas.x, n - atlas.y) < 130:     # 快走出拼圖了，換到中間
            self.put(*self.where(), sure=False)
        return self.score > STILL

    def known(self, found):
        """看一眼，回傳還知不知道自己在哪裡：這一張有對上，或剛剛才對上過。照跑的方向往前推算只有 1.2 秒內準，再久就是照舊的位置亂走。"""
        return self.see(found) or clock.now() - self.sure <= AHEAD


class Tour:
    OTHERWISE = "，改用原本的找法"                    # 官方地圖用不了的時候怎麼辦

    def __init__(self, hunt, maps):
        self.hunt, self.maps = hunt, maps
        self.body, self.run, self.respond, self.chart, self.walker, self.memo = hunt.body, hunt.run, hunt.respond, hunt.chart, hunt.walker, hunt.memo
        self.memo.setdefault("spots", {})                # 哪張圖的哪個寶箱去過了：{圖: {點: [第幾天, 結果]}}
        self.memo.setdefault("scale", {})                # 每張圖的比例：{圖: [小地圖, 地圖頁]}
        self.track = None
        self.before, self.waiting = 0, 0                 # 到這一區之前開了幾個、這一區要去看幾個

    # ---- 這一區有什麼 ----

    def barren(self, world, area):
        """官方地圖上這一區一個寶箱都沒有（不確定就說有）。"""
        floors = self.maps.floors(world, area)
        points = [self.maps.points(number) for number, _ in floors]
        return bool(points) and all(p is not None and not any(one["kind"] in JADE for one in p) for p in points)

    # 開寶箱和鋤大地（patrol.py）不一樣的地方
    def goals(self, sheet):
        return sheet.chests

    def outline(self, sheets, left):
        total = sum(len(s.chests) for s in sheets)
        puzzles = sum(c["how"] == "puzzle" for s in sheets for c in s.chests)
        return f"官方地圖上這一區有 {total} 個寶箱，" + (f"要去看 {left} 個" if left else "拿得到的都去過了") + (f"，{puzzles} 個要先解謎" if puzzles else "")

    def tell(self, chest, left):
        return ("去打次元撲滿" if chest["kind"] == "撲滿" else f"去開{chest['kind']}戰利品") + f"（這一層還有 {left} 個要看）"

    def swing(self, chest):
        """要走近了一直揮的：次元撲滿是怪，打贏才有獎勵。"""
        return chest["kind"] == "撲滿"

    def cheer(self, chest):
        self.run.say("打贏一隻次元撲滿")

    def weary(self):
        """直接走過去要多算幾秒。"""
        return 0

    def met(self, sheet, here, chest):
        """剛剛在路上打了一場。回傳打的是不是本來要去的那個。"""
        return self.swing(chest) and math.dist((chest["x"], chest["y"]), here) < 45

    def _seen(self, sheet):
        return self.memo["spots"].setdefault(str(sheet.number), {})

    def todo(self, sheet):
        """這層樓還要去的寶箱，先拿得到的、再藏起來的、最後是可能要先做任務的；要解謎的不去。"""
        seen, found = self._seen(sheet), []
        for chest in sheet.chests:
            day, _ = seen.get(str(chest["id"]), (-99, ""))
            if clock.today() - day < 21 or chest["how"] == "puzzle":
                continue
            if "task" not in chest:
                chest["task"] = bool(TASK.search(fold(self.maps.note(chest["id"]))))
            found.append(chest)
        return found

    def _mark(self, sheet, chest, result):
        self._seen(sheet)[str(chest["id"])] = [int(clock.today()), result]

    # ---- 對地圖 ----

    def find_me(self, sheets):
        """打開地圖看自己在哪：(那一層的圖, [圖上可能的位置])；對不上是 None。"""
        for attempt in range(2):
            # 地圖已經開著的話可能拖開過了，自己不在正中間：關掉重開才準
            if attempt or self.chart.here(self.body.look()):
                self.respond.home(40)
            self.chart.open()
            view = self.chart.list()
            level = self.chart.level(view)                       # 打開地圖時停在自己站的那一層
            same = [s for s in sheets if level is None or storey_name(s.name) in (None, level)]
            if not same:
                self.run.trace("對地圖", level, "人在別的樓層")
                return None
            best = max(((self.fit(view, sheet), sheet) for sheet in same), key=lambda item: item[0][0])
            (score, zoom, left, top), sheet = best
            spots = [((x - left) / zoom, (y - top) / zoom) for x, y in self.chart.me(view)]
            self.run.trace("對地圖", (sheet.number, sheet.name, round(score, 2), round(zoom, 3)), [tuple(round(v) for v in s) for s in spots])
            if score >= ENOUGH:
                self._remember(sheet, zoom=zoom / view.layout.unit)
                return sheet, spots
            self.run.keep(view, "地圖對不上")
        return None

    def fit(self, view, sheet):
        zoom = (self.memo["scale"].get(str(sheet.number)) or (None, None))[1]
        return sheet.fit(view, self.chart.canvas(view), zoom and zoom * view.layout.unit)

    def _remember(self, sheet, mini=None, zoom=None):
        old = self.memo["scale"].get(str(sheet.number)) or (None, None)
        self.memo["scale"][str(sheet.number)] = [round(mini, 4) if mini else old[0], round(zoom, 4) if zoom else old[1]]

    def start(self, sheet, spots):
        """回到大世界，從圖上的其中一個位置開始追蹤自己。回傳有沒有對上。"""
        spots = list(dict.fromkeys(tuple(spot) for spot in spots))
        if not spots or not self.respond.home(40):
            return False
        cached = (self.memo["scale"].get(str(sheet.number)) or (None, None))[0]
        misses = 0
        for _ in range(4):
            view = self.body.look()
            if view.map is None:
                self.body.sleep(.6)
                continue
            look, bases = map_look(view.map), [cached]
            # 跑步時記下的小倍率可能涵蓋不到站定後的畫面。連續低分才重測，
            # 沿用四張圖的上限，沒有小地圖或多個高分落點都不能當作倍率錯誤。
            remeasure = bool(cached and misses >= 2)
            if not cached or remeasure:
                tried = [sheet.measure(look, *spot) for spot in spots]
                score, scale = max(tried, key=lambda item: item[0])
                self.run.trace("量比例", (sheet.number, round(score, 2), scale and round(scale, 3)), "")
                # 遠處另一個傳送點可能只在不同倍率才對得上，不能只試最高分的倍率。
                bases = sorted({s for value, s in tried if s and value >= score - MATCH_GAP})
                if remeasure and not bases:
                    self.body.sleep(.6)
                    continue
            scales = list(dict.fromkeys(s * z for s in bases or [SCALE] for z in ZOOMS))
            matches = [sheet.locate(look, scales, *spot, 26) for spot in spots]
            found = max(matches, key=lambda item: item[0])
            if not remeasure:
                misses = misses + 1 if found[0] <= HERE else 0
            # 傳送點或地圖箭頭的搜尋範圍可能重疊。比對實際落點，避免依輸入順序選中另一個房間。
            if found[0] > HERE and not any(
                other[0] >= found[0] - MATCH_GAP and math.dist(other[1:3], found[1:3]) >= DISTINCT
                for other in matches
            ):
                sources = [s for s in bases if any(s * z == found[3] for z in ZOOMS)]
                scale = sources[0] if sources else SCALE
                if len(sources) == 1 and (not cached or remeasure):
                    self._remember(sheet, mini=scale)
                self.walker.reset()
                self.track = Tracker(sheet, self.walker, scale)
                self.track.put(found[1], found[2])
                return True
            self.body.sleep(.6)
        self.run.keep(self.body.view, "小地圖和官方地圖對不上")
        return False

    # ---- 一整區 ----

    def area(self, world, area, end):
        """把這一區拿得到的寶箱都走過一遍。回傳 None（沒有官方資料，改用別的找法）、done 或 left（還有別的辦法可以試）。"""
        floors = self.maps.floors(world, area)
        sheets = [s for s in (self.maps.sheet(number, name) for number, name in floors) if s]
        if not sheets:
            self.run.say(("這一區的官方地圖打不開" if floors and not self.maps.off else
                          "連不到官方互動地圖" if not self.maps.worlds() or self.maps.off else "官方互動地圖上找不到這一區") + self.OTHERWISE)
            return None
        found = self.find_me(sheets)
        if not found:
            self.run.say("遊戲的地圖和官方地圖對不起來" + self.OTHERWISE)
            return None
        here, spots = found
        sheets.sort(key=lambda s: s is not here)                 # 先做自己在的這一層
        left, far = sum(len(self.todo(s)) for s in sheets), 0
        self.before, self.waiting = self.hunt.opened, left
        self.run.say(self.outline(sheets, left))
        for sheet in sheets:
            if not self.todo(sheet) or clock.now() >= end or self.hunt.losses >= 2:
                continue
            if sheet is not here:
                spots = self.upstairs(sheet)
                if spots is None:
                    far += len(self.todo(sheet))
                    self.run.say(f"去不了{sheet.name}，那一層的 {len(self.todo(sheet))} 個先跳過")
                    continue
            missed = self.floor(sheet, spots, end)
            if missed is None:
                self.run.say("走到一半認不出自己在哪" + self.OTHERWISE)
                return None
            far += missed
        if far:
            self.run.say(f"有 {far} 個走不到（隔著門、高低差或機關）")
        return "done"

    def enter(self, world, area):
        """地圖頁已經切到別的地區：照官方座標點傳送點過去。回傳有沒有成功。"""
        sheets = [s for s in (self.maps.sheet(number, name) for number, name in self.maps.floors(world, area)) if s and s.anchors]
        if not sheets:
            return False
        view = self.body.look()
        fits = [(self.fit(view, sheet)[0], k) for k, sheet in enumerate(sheets)]
        best, k = max(fits)
        if best < ENOUGH:
            return False
        sheet = sheets[k]
        chests = [c for c in self.goals(sheet) if c["how"] != "puzzle"] or self.goals(sheet)
        near = lambda a: sorted(math.dist((a["x"], a["y"]), (c["x"], c["y"])) for c in chests)[:3] or [0]
        for anchor in sorted(sheet.anchors, key=lambda a: sum(near(a)))[:3]:
            if self.ride(sheet, anchor, opened=True):
                return True
            if not self.chart.here(self.body.look()):
                return False
        return False

    def upstairs(self, sheet):
        """換到另一層樓：傳送到那一層的傳送點。回傳人在圖上的位置；去不了是 None。"""
        if not sheet.anchors or not self.chart.open():
            return None
        if not self.chart.storey(sheet.name):
            return None
        for anchor in sheet.anchors:
            if self.ride(sheet, anchor, opened=True):
                return [(anchor["x"], anchor["y"])]
            self.chart.open()
            self.chart.storey(sheet.name)
        return None

    def ride(self, sheet, anchor, opened=False):
        """傳送到指定的傳送點：用官方座標算出它在地圖頁的哪裡再點。"""
        body, chart = self.body, self.chart
        if not opened:
            chart.open()
        guess = None
        for _ in range(8):
            view = chart.list()
            score, zoom, left, top = self.fit(view, sheet)
            if score < ENOUGH or guess and (abs(zoom / guess[0] - 1) > .06 or math.dist((left, top), guess[1:]) > 150 * view.layout.unit):
                if not guess:
                    self.run.keep(view, "地圖對不上")
                    return False
                zoom, left, top = guess                        # 大地圖拖到沒什麼路的地方會對不上：照剛才拖了多少推算
            x1, y1, x2, y2 = chart.canvas(view)
            x, y, u = anchor["x"] * zoom + left, anchor["y"] * zoom + top, view.layout.unit
            if x1 + 25 * u < x < x2 - 25 * u and y1 + 25 * u < y < y2 - 25 * u:
                break
            # 在畫面外：把地圖拖過來
            dx, dy = ((a + b) / 2 - v for a, b, v in ((x1, x2, x), (y1, y2, y)))
            most = max(abs(dx) / ((x2 - x1) * .8), abs(dy) / ((y2 - y1) * .8), 1)
            dx, dy = dx / most, dy / most
            cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
            body.drag(cx - dx / 2, cy - dy / 2, cx + dx / 2, cy + dy / 2, .7)
            body.sleep(.5)
            guess = zoom, left + dx, top + dy
        else:
            return False
        blue = sorted((math.dist(spot, (x, y)), spot) for spot in chart.guesses(view))
        spots = [spot for far, spot in blue if far < 45 * u][:2] + [(x, y)]
        for spot in spots:
            body.tap(spot)
            body.sleep(.9)
            if body.button(body.look(), W.TRAVEL, .5):
                return chart.press(W.TRAVEL)
        self.run.keep(body.view, "點不到傳送點")
        return False

    # ---- 一層樓 ----

    def floor(self, sheet, spots, end):
        """把這一層拿得到的都走過。回傳幾個走不到；認不出自己在哪是 None。"""
        grid, broken, far, lost = Grid(sheet), Counter(), 0, 0         # broken：每個傳送點失敗幾次
        departure, unclear = None, set()      # 這一層從哪個定錨走向哪個目標時曾經跟丟
        def retry(origin, chest):
            # 重新規劃和傳送落地後都優先繞路，但只有這條路可走時仍可重試。
            return RIDE if (origin, chest["id"]) in unclear else 0

        todo = self.todo(sheet)
        if not self.start(sheet, spots):
            return None
        while todo and clock.now() < end and self.hunt.losses < 2:
            here = grid.near(*self.track.where(), 14)
            plans = []
            for chest in todo:
                goal = grid.near(chest["x"], chest["y"], 5)
                if goal is None:
                    continue
                wait = 60 * (chest["how"] == "hidden") + 240 * chest["task"]              # 比較難拿到的排後面
                if here is not None:
                    cost, _ = grid.spread(here)
                    if cost[goal] < 1 << 30:
                        plans.append((grid.seconds(cost[goal]) + wait + self.weary() + retry(departure, chest), 0, goal, chest, None))
                for k, anchor in enumerate(sheet.anchors):
                    door = grid.near(anchor["x"], anchor["y"], 12)
                    if door is None or broken[anchor["id"]] > 1:
                        continue
                    cost, _ = grid.spread(door)
                    if cost[goal] < 1 << 30:
                        plans.append((grid.seconds(cost[goal]) + RIDE + wait + retry(anchor["id"], chest), 1 + k, goal, chest, anchor))
            if not plans:
                break
            _, _, goal, chest, anchor = min(plans, key=lambda p: p[:3])
            if anchor is not None:
                if self.ride(sheet, anchor) and self.start(sheet, [(anchor["x"], anchor["y"])]):
                    departure = anchor["id"]
                else:
                    departure = None
                    broken[anchor["id"]] += 1
                    if not self.recover([sheet]):
                        return None
                continue
            left = len(todo)
            self.run.say(self.tell(chest, left))
            _, back = grid.spread(here)
            origin, departure = departure, None
            result = self.go(sheet, grid, grid.path(back, goal), chest, end)
            self.run.trace("寶箱", (chest["id"], chest["kind"], result), "")
            if result == "left":
                break
            if result == "lost":
                if origin is not None:
                    unclear.add((origin, chest["id"]))
                lost += 1
                if lost > 3 or not self.recover([sheet], end, broken):
                    return None
                continue
            if result == "far":
                chest["tries"] = chest.get("tries", 0) + 1
                if chest["tries"] < 3:
                    continue                                   # 那裡記成走不過去了，換一條路再試
                far += 1
            if result != "late":
                self._mark(sheet, chest, result)
            todo.remove(chest)
            todo = [c for c in todo if str(c["id"]) not in self._seen(sheet) or self._seen(sheet)[str(c["id"])][0] != int(clock.today())]      # 路過順手開掉的
        self.body.hands.release()
        for chest in todo:                                     # 剩下的從哪裡都到不了
            if clock.now() < end and self.hunt.losses < 2:
                if not any(n > 1 for n in broken.values()):    # 是傳送點點不到才去不了的話，下次還要再試
                    self._mark(sheet, chest, "far")
                far += 1
        return far

    def recover(self, sheets, end=None, broken=None):
        """先看大地圖。途中跟丟而且原地仍無法定位時，只試一次同層的定錨。"""
        found = self.find_me(sheets)
        if not found:
            return False
        if self.start(*found):
            return True
        sheet, spots = found
        # 傳送本身失敗時不再傳送。沒有可靠的樓層和位置，或已超時，也不操作。
        if end is None or clock.now() >= end or not spots or self.hunt.losses >= 2:
            return False
        anchors = (a for a in sheet.anchors if not broken or not broken.get(a["id"]))
        distance = lambda a: min(math.dist((a["x"], a["y"]), spot) for spot in spots)
        anchor = min((a for a in anchors if distance(a) >= DISTINCT), key=distance, default=None)
        if not anchor:
            return False
        self.run.say("小地圖辨認不出位置，傳送到同一層的定錨再找一次")
        return self.ride(sheet, anchor) and self.start(sheet, [(anchor["x"], anchor["y"])])

    def go(self, sheet, grid, path, chest, end):
        """沿著 path 走到寶箱旁邊打開。回傳 open、none（到了但沒有東西）、far（走不過去）、lost、left 或 late。"""
        body, walker, track, hunt = self.body, self.walker, self.track, self.hunt
        here = track.where()
        walker.reset()
        track.put(*here)
        hunt.quests.used.clear()
        limit, at, best = clock.now() + 45 + 2.5 * len(path) * STEP / PACE, 0, 0
        patience = 30 if chest.get("again") else self.patience()
        first = path[-1]                                           # 座標上的那一點：先站上去看一眼
        left = self.patch(grid, first, chest, 20 if chest.get("again") else 14)        # 寶箱附近還沒走近看過的地方
        arrived, aimed, gained = None, None, clock.now()           # gained：上次有往前走是什麼時候
        aim = path[min(len(path) - 1, 13)]
        pig, fights, brawl, swung = self.swing(chest), [], False, -9.0      # fights：剛剛在哪些地方打過架
        while True:
            if clock.now() > end:
                body.hands.release()
                return "late"
            view, began = body.look(), clock.now()
            if view.map is None:
                walker.pause()                  # 應對載入或戰鬥前就要放開，不能等到下一次能走路
            kind = self.respond.step(view)
            if self.respond.fight_since and not brawl:
                fights.append(track.where())
            brawl = bool(self.respond.fight_since)
            if kind is not None:
                if kind == "lost":
                    fights.clear()                                # 打輸了，那一個還在
                if hunt._aside(kind, view):
                    return "left"
                limit += clock.now() - began + .5                 # 打架、看獎勵的時間不算
                walker.since = gained = clock.now()
                continue
            opened = hunt.opened
            if hunt.grab(view):
                walker.since = clock.now()
                if hunt.opened > opened and self._got(sheet, track.where(), chest):
                    body.hands.release()
                    return "open"
                continue
            if view.map is None or not track.known(view.map):
                walker.pause(ran=view.map is not None)
                gained = None      # 沒有推搖桿時，不累計走不動的秒數
                body.sleep(.5)
                if clock.now() - track.sure > 9:
                    return "lost"
                continue
            x, y = track.where()
            fresh = track.score > STILL
            if fresh and gained is None:
                if clock.now() > limit:
                    body.hands.release()
                    return "lost"
                walker.since = gained = clock.now()
            if fresh and fights:
                won, fights = [self.met(sheet, spot, chest) for spot in fights], []
                if any(won):
                    self.cheer(chest)
                    return "open"
            if fresh and pig and math.dist((chest["x"], chest["y"]), (x, y)) < 22 and clock.now() - swung > 1.4:
                body.hands.release()
                body.hands.press("attack")
                body.sleep(.6)
                swung = clock.now()
                continue
            if fresh:                                              # 1.2 秒的寬限只用來往剛才的目標繼續走；攻擊、抵達和搜尋進度都等這一張重新對上
                left = [spot for spot in left if math.dist(spot, (x, y)) > 5]
                # 走到路上的哪裡了：往前找最近的一點，不回頭
                at = min(range(at, min(len(path), at + 26)), key=lambda k: math.dist(path[k], (x, y)) - .01 * k)
                if at > best + 2:
                    best, walker.best, walker.fails = at, 1e9, max(0, walker.fails - 1)
                    walker.since = gained = clock.now()
                if not arrived and at >= len(path) - 2 and math.dist(path[-1], (x, y)) < 7:
                    arrived = clock.now()
                if not arrived:
                    aim = path[min(len(path) - 1, at + 13)]
                elif first and clock.now() - arrived < 4:
                    aim = first
                elif left and clock.now() - arrived < patience:
                    # 座標是人工標的，自己的位置也會差一點，加起來可能差幾公尺：把旁邊沒走近過的地方也看一下
                    first = None
                    if aimed is None or aimed[0] not in left:
                        aimed = min(left, key=lambda spot: math.dist(spot, (x, y))), clock.now()
                    elif clock.now() - aimed[1] > 3:
                        left.remove(aimed[0])
                        continue
                    aim = aimed[0]
                else:
                    body.hands.release()
                    body.sleep(.4)
                    if hunt.grab(body.look()):
                        continue
                    return "none"
            else:
                walker.coast(view, track.cell(*aim), fine=bool(arrived))
                continue
            state = walker.toward(view, track.cell(*aim), fine=bool(arrived))
            if state == "stuck" or clock.now() > limit or not arrived and clock.now() - gained > 14:
                body.hands.release()
                if arrived:
                    return "none"
                spot = path[min(len(path) - 1, at + 2)]
                grid.block(*spot)                                  # 這裡過不去，下次繞開
                self.run.trace("走不過去", (round(spot[0]), round(spot[1])), str(chest["id"]))
                return "far"
            if state == "near" and fresh:
                if arrived:
                    first = None
                    left = [spot for spot in left if spot != aim]
                else:
                    at = min(len(path) - 1, at + 3)

    def patience(self):
        """到了寶箱的座標，最多在旁邊找幾秒。這一區多半還沒開，就找仔細一點；多半開過了，就看一眼就走，最後數量對不上再回頭找。"""
        count, todo = self.hunt.counted, self.waiting
        if not count or not todo:
            return 15
        return 15 if (count[1] - count[0] - self.hunt.opened + self.before) * 3 >= todo else 6

    def again(self, world, area, end):
        """開完一輪，地圖上的數量還差幾個：到了卻沒看到東西的那幾個，再回去找仔細一點。回傳有沒有回去。"""
        count, today = self.hunt.counted, int(clock.today())
        sheets = [s for s in (self.maps.sheet(number, name) for number, name in self.maps.floors(world, area)) if s]
        chests = [(s, c, self._seen(s).get(str(c["id"]), [0, ""])) for s in sheets for c in s.chests if c["kind"] != "撲滿"]
        blank = [(s, c) for s, c, seen in chests if seen == [today, "none"] and not c.get("again")]
        short = (count[1] - count[0] if count else 0) - sum(c["how"] == "puzzle" or seen[1] == "far" for _, c, seen in chests)
        if not blank or short < 1 or len(blank) > 6 + 3 * short:
            return False
        self.run.say(f"地圖上寫還差 {short} 個，剛才沒看到東西的 {len(blank)} 個再回去找仔細一點")
        for sheet, chest in blank:
            chest["again"] = True
            del self._seen(sheet)[str(chest["id"])]
        return bool(self.area(world, area, end))

    def _got(self, sheet, here, chest):
        """剛剛開到的是圖上哪一個：離自己最近的那個。回傳是不是本來要去的那個。"""
        near = min(sheet.chests, key=lambda c: math.dist((c["x"], c["y"]), here) - 10 * (c is chest))      # 座標有誤差，差不多近就算是要去的那個
        if math.dist((near["x"], near["y"]), here) < 24:
            self._mark(sheet, near, "open")
        return near is chest

    @staticmethod
    def patch(grid, door, chest, reach=14):
        """寶箱座標旁邊 reach 個像素內、從門口走得到的地方。每隔一格取一個點就夠了。"""
        far, _ = grid.spread(grid.near(*door))
        i, j = grid.cell(chest["x"], chest["y"])
        n, spots = reach // STEP + 1, []
        for y in range(max(0, j - n), min(grid.h, j + n + 1)):
            for x in range(max(0, i - n), min(grid.w, i + n + 1)):
                spot = grid.spot(y * grid.w + x)
                if (x + y) % 2 == 0 and far[y * grid.w + x] < 70 and math.dist(spot, (chest["x"], chest["y"])) <= reach:
                    spots.append(spot)
        return spots


def storey_name(text):
    """樓層按鈕或官方地圖的樓層名稱 → 數字（地下一樓是 -1）；不是樓層回傳 None。"""
    key = fold(text)
    hit = re.fullmatch(r"(-?\d)层", text.strip().replace("層", "层"))
    if hit:
        return int(hit.group(1))
    hit = LEVEL.match(key)
    if not hit:
        return None
    letter, digit = (hit.group(1), hit.group(2)) if hit.group(1) else (hit.group(4), hit.group(3))
    number = int(digit.replace("i", "1").replace("l", "1"))
    return -number if letter == "b" else number


def players(view, box):
    """地圖頁上像自己的箭頭（青色）的地方 [(x, y)]；跑到畫面外時邊上會有一個白圈圈著箭頭，那個不算。"""
    u = view.layout.unit
    part = view.crop(box)
    found = []
    for x1, y1, x2, y2, area in regions(view._blue(part)):
        w, h = (x2 - x1) / u, (y2 - y1) / u
        if not (7 <= w <= 24 and 7 <= h <= 24 and area >= 34 * u * u):
            continue
        x, y = (x1 + x2) / 2, (y1 + y2) / 2
        angles = np.radians(np.arange(0, 360, 15))
        ring = 0
        for radius in (17, 19, 21, 23):
            xs, ys = (np.clip((c + radius * u * f(angles)).astype(int), 0, n - 1) for c, f, n in ((x, np.cos, part.shape[1]), (y, np.sin, part.shape[0])))
            ring = max(ring, float((part[ys, xs].min(1) > 205).mean()))
        if ring < .6:
            found.append((box[0] + x, box[1] + y))
    return found

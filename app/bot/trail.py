"""照官方互動地圖走到任務目標。

任務頁按「前往」，遊戲會打開地圖，目標就在正中間，右邊有「停止追蹤」和「前往」。這時把遊戲的地圖對到官方地圖，就知道目標在圖上的哪裡；
傳送過去之後看小地圖找出自己在哪，再算一條走得到的路。離目標剩幾步就交還給原本的走法，跟著畫面上的標記走完。
沒有網路、這一區沒有官方地圖、或對不上的時候什麼都不做，整段照原本的走法。
"""
import math
import re

import numpy as np

from . import clock
from . import words as W
from .explore import Chart
from .ocr import regions
from .tour import ENOUGH, PACE, STILL, STEP, Grid, Tour, storey_name
from .words import fold


class Trail:
    """官方地圖上的一條路。一次只走一步，對話、戰鬥、互動都由呼叫的人處理。"""

    def __init__(self, track, walker, sheet, x, y):
        self.track, self.walker, self.body = track, walker, walker.body
        self.grid, self.spot = Grid(sheet), (x, y)
        self.path, self.fails, self.last = None, 0, clock.now()
        self.visited = []

    def prefer(self, points):
        """Use observations only as a mild tie-breaker on a freshly built grid."""
        if not isinstance(points, list) or len(points) < 3:
            return
        grid = self.grid
        preferred = set()
        for point in points[-128:]:
            if not isinstance(point, list) or len(point) != 2 or not all(type(i) is int and abs(i) < 100000 for i in point):
                return
            x, y = grid.cell(*point)
            if 0 < x < grid.w - 1 and 0 < y < grid.h - 1:
                preferred.add(y * grid.w + x)
        if len(preferred) >= 3:
            # Integer weights preserve walls (0) and relative clearance penalties.
            grid.price = [v * 8 - int(v > 0 and i in preferred) for i, v in enumerate(grid.price)]
            grid.cache.clear()

    def plan(self):
        """從現在的位置算一條路。走不到回傳 False。"""
        grid, (x, y) = self.grid, self.track.where()
        here, goal = grid.near(x, y, 14), grid.near(*self.spot, 10)
        if here is None or goal is None:
            return False
        cost, back = grid.spread(here)
        if cost[goal] >= 1 << 30:
            return False
        self.path, self.at, self.best = grid.path(back, goal), 0, 0
        self.gained = self.walker.since = clock.now()
        self.limit = self.gained + 45 + 2.5 * len(self.path) * STEP / PACE
        self.walker.best, self.walker.fails, self.walker.point = 1e9, 0, None
        return True

    def step(self, view):
        """往前走一步。回傳 go（還在走）、near（快到了）、far（走不過去）或 lost（不知道自己在哪）。"""
        body, walker, track, now = self.body, self.walker, self.track, clock.now()
        if now - self.last > 4:                                # 中間去打架、看劇情了，那段時間不算。真手機看一步最多要兩三秒，不能當成中斷
            walker.since = self.gained = now
            self.limit = getattr(self, "limit", now) + now - self.last
        self.last = now
        # 一兩張沒對上（特效、蓋到東西）照推算的位置走，再久就先放開搖桿，不依舊位置繼續走。
        if view.map is None or not track.known(view.map):
            walker.pause(ran=view.map is not None)
            self.gained = None     # 放開搖桿等定位的時間不能用來判定撞牆
            body.sleep(.5)
            self.last = clock.now()
            return "lost" if clock.now() - track.sure > 9 else "go"
        if track.score <= STILL:
            # 寬限只維持原本方向。重算路線、到達和標記障礙都要等這一幀對上。
            if self.path:
                walker.coast(view, track.cell(*self.path[min(len(self.path) - 1, self.at + 13)]))
            else:
                walker.pause(ran=True)
                body.sleep(.2)
            self.last = clock.now()
            return "go"
        x, y = track.where()
        if not hasattr(self, "visited"):
            self.visited = []
        if not self.visited or math.dist(self.visited[-1], (x, y)) >= STEP:
            self.visited.append([round(x), round(y)])
            self.visited = self.visited[-128:]
        if self.path and min(math.dist(p, (x, y)) for p in self.path[self.at:self.at + 40]) > 30:
            self.path = None                                   # 被劇情帶到別的地方，或追著怪跑遠了：重新算
        if not self.path and not self.plan():
            return "far"
        if self.gained is None:
            if now > self.limit:
                body.hands.release()
                return "lost"
            self.gained = walker.since = now
        path = self.path
        self.at = min(range(self.at, min(len(path), self.at + 26)), key=lambda k: math.dist(path[k], (x, y)) - .01 * k)
        if self.at > self.best + 2:
            self.best, self.gained, walker.since = self.at, now, now
            walker.best, walker.fails = 1e9, max(0, walker.fails - 1)
        if self.at >= len(path) - 3 and math.dist(path[-1], (x, y)) < 8:
            return "near"
        state = walker.toward(view, track.cell(*path[min(len(path) - 1, self.at + 13)]))
        if state == "stuck" or now > self.limit or now - self.gained > 14:
            body.hands.release()
            spot = path[min(len(path) - 1, self.at + 2)]
            self.grid.block(*spot)                             # 這裡過不去，繞開再算一條
            body.run.trace("走不過去", (round(spot[0]), round(spot[1])), "任務")
            self.path, self.fails = None, self.fails + 1
            return "far" if self.fails > 5 else "go"
        if state == "near":
            self.at = min(len(path) - 1, self.at + 3)
        self.last = clock.now()
        return "go"


def pick_floor(sheets, level, fit):
    """An explicit storey wins. Never break a visual tie by list order."""
    if level is not None:
        exact = [s for s in sheets if storey_name(s.name) == level]
        if not exact and any(storey_name(s.name) is not None for s in sheets):
            return None
        sheets = exact or sheets
    ranked = sorted(((fit(s), s) for s in sheets), key=lambda pair: pair[0][0], reverse=True)
    if not ranked or len(ranked) > 1 and ranked[0][0][0] - ranked[1][0][0] < .04:
        return None
    return ranked[0]


class Guide:
    """任務目標在官方地圖的哪裡、怎麼走過去。"""

    def __init__(self, quests, maps, memo):
        self.quests = quests
        self.body, self.run = quests.body, quests.run
        self.respond, self.walker = quests.respond, quests.walker
        self.maps, self.memo = maps, memo
        self.chart = Chart(self.body, self.respond, memo)
        self.tour = Tour(self, maps)                           # 借它的「對地圖」和「找自己」
        self.candidates = []
        self.goal = self.trail = None
        self.again = False                                     # 這條路走丟過、已經重新找過一次自己
        self.moved = False                                     # 為了這個目標換過傳送點了
        self.levels = 1                                        # 目標那一區有幾層樓

    @property
    def on(self):
        return self.trail is not None

    @property
    def left(self):
        """照官方地圖還要走幾公尺（圖上一個像素大約 0.4 公尺）。"""
        path = self.trail.path if self.trail else None
        return (len(path) - self.trail.at) * STEP * .4 if path else 0

    def forget(self):
        self.candidates = []
        self.goal = self.trail = None
        self.again = self.moved = False

    def mark(self, *places):
        """遊戲的地圖正停在任務目標上：記下目標在官方地圖的哪裡。places 是左上角和任務頁寫的地點（世界-地區），先試最新的。看不出來就算了。"""
        self.forget()
        view = self.body.still(1.2)
        return any(self._mark(view, place) for place in dict.fromkeys(p for p in places if p))

    def _mark(self, view, place):
        world = self.chart.world(view) or next((name for name, keys in W.WORLDS.items() if any(k in fold(place) for k in keys)), "")
        sheets = [s for s in (self.maps.sheet(number, name) for number, name in self._floors(world, place)) if s]
        if not sheets:
            self.run.trace("任務在圖上", (world, place), "沒有官方地圖")
            return False
        level = self.chart.level(view)                         # 樓上樓下有一樣的大廳時，看遊戲選的是哪一層
        fits = {s.number: self.tour.fit(view, s) for s in sheets}
        match = pick_floor(sheets, level, lambda s: fits[s.number])
        if not match:
            # Keep the map evidence but do not arm an anchor on an arbitrary floor.
            self.candidates = [s.number for s in sheets if fits[s.number][0] >= ENOUGH]
            self.run.trace("樓層不確定", place, f"候選圖 {self.candidates}，改跟遊戲導航")
            return bool(self.candidates)
        (score, zoom, left, top), sheet = match
        x, y = self._icon(view)
        self.run.trace("任務在圖上", (sheet.number, sheet.name, round(score, 2)), (round((x - left) / zoom), round((y - top) / zoom)))
        if score < ENOUGH:
            self.run.keep(view, "任務的地圖對不上")
            return False
        self.tour._remember(sheet, zoom=zoom / view.layout.unit)
        self.goal, self.levels = (sheet, (x - left) / zoom, (y - top) / zoom), len(sheets) if level is None else 2
        return True

    def _floors(self, world, place):
        """「翁法羅斯-『永恆聖城』奧赫瑪」→ 那一區的每一層樓。世界和地區的名字裡都可能有「-」（雅利洛-VI、「白日夢」飯店-現實），所以不能只切一次。"""
        whole, areas = fold(place), self.maps.areas(world)
        known = max(((len(fold(name)), floors) for name, floors in areas if len(fold(name)) >= 2 and fold(name) in whole), key=lambda item: item[0], default=None)
        if known:
            return known[1]
        parts = re.split("[-－–—]", place)
        return next((floors for k in range(1, len(parts)) if (floors := self.maps.floors(world, "-".join(parts[k:])))), [])

    def _icon(self, view):
        """任務圖示在地圖頁的哪裡：正中間那個有顏色的圖示。目標在地圖邊邊的時候會偏一點；沒看到就當作在正中間。"""
        x, y = self.chart.middle(view)
        u, r = view.layout.unit, 60 * view.layout.unit
        part = view.crop((x - r, y - r, x + r, y + r)).astype(np.int16)
        spots = [((x1 + x2) / 2 - r, (y1 + y2) / 2 - r) for x1, y1, x2, y2, area in regions(part.max(2) - part.min(2) > 60) if area > 60 * u * u]
        near = min(spots, key=lambda s: math.hypot(*s), default=None)
        return (x + near[0], y + near[1]) if near and math.hypot(*near) < 30 * u else (x, y)

    def begin(self):
        """回到大世界了：看小地圖找出自己在圖上的哪裡，算一條路。回傳能不能照著走。"""
        if not self.goal:
            return False
        sheet, x, y = self.goal
        doors = sorted(((a["x"], a["y"]) for a in sheet.anchors), key=lambda a: math.dist(a, (x, y)))[:3]      # 傳送會到最近的傳送點
        found = bool(doors) and self.tour.start(sheet, doors)
        if not found:
            me = self.tour.find_me([sheet])
            found = bool(me) and self.tour.start(*me)
        if found and self._route() or self._other_door(sheet, x, y) and self._route():
            self.run.say("照官方地圖走過去")
            return True
        self.forget()
        return False

    def _other_door(self, sheet, x, y):
        """遊戲傳送到直線最近的傳送點，中間可能隔著牆或斷崖，也可能在另一層樓：換一個真的走得到、路最短的傳送點。回傳有沒有換成。"""
        if self.moved:
            return False
        self.moved = True
        grid = Grid(sheet)
        goal = grid.near(x, y, 10)
        if goal is None:
            return False
        cost, _ = grid.spread(goal)
        doors = [(cost[c], k) for k, a in enumerate(sheet.anchors) if (c := grid.near(a["x"], a["y"], 14)) is not None and cost[c] < 1 << 30]
        if not doors:
            return False
        door = sheet.anchors[min(doors)[1]]
        self.run.say("從這個傳送點走不到，換一個")
        self.chart.open()
        if self.levels > 1:
            selected = self.chart.storey(sheet.name)
            expected = storey_name(sheet.name)
            observed = self.chart.level(self.body.look(.4))
            if not selected or (isinstance(observed, int) and observed != expected):
                self.respond.home(20)
                return False
        if not self.tour.ride(sheet, door, opened=True):       # 劇情做到一半時不能傳送
            self.respond.home(20)
            return False
        return self.tour.start(sheet, [(door["x"], door["y"])])

    def _route(self):
        sheet, x, y = self.goal
        trail = Trail(self.tour.track, self.walker, sheet, x, y)
        if getattr(getattr(self, "quests", None), "memory", None) and self.quests.goal:
            key = self.quests._scope()
            row = self.quests.memory.rows.get(key)
            if isinstance(row, dict):
                trail.prefer(row.get("route"))
        if not trail.plan():
            self.run.trace("任務在圖上", sheet.number, "沒有路可以走到")
            return False
        self.trail = trail
        return True

    def step(self, view):
        state = self.trail.step(view)
        if state == "lost" and not self.again:
            self.again = True                                  # 打開地圖重新看自己在哪，再走一次
            me = self.tour.find_me([self.goal[0]])
            if me and self.tour.start(*me) and self._route():
                return "go"
        return state

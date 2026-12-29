"""走到任務標記：用標記在畫面上的位置算方向，用小地圖繞開牆。"""
import heapq
import math
from collections import deque

import numpy as np

from . import clock
from .minimap import RADIUS, angle, turn

LENS = 1.16            # 鏡頭焦距 ÷ 畫面高度，用來把畫面上的位置換成角度
RUN = 10.0
FAR, RATE, REST = .80, 1.3, 4.0      # 跑起來遊戲會把小地圖拉遠：縮成幾倍、每秒接近多少、停多久才拉回來（在真畫面上量的）


class Atlas:
    """邊走邊把小地圖拼起來，記得哪裡有牆、哪裡撞過，才不會在同一個地方來回打轉。"""

    SIZE = 561

    def __init__(self):
        self.blind = False
        self.lens, self.timed, self.pushed = 1.0, clock.now(), -99.0      # 推算小地圖現在是平常的幾倍、什麼時候推算的、上次推搖桿的時間
        self.reset()

    def reset(self):
        n = self.SIZE
        self.wall, self.seen = np.zeros((n, n), np.float32), np.zeros((n, n), np.float32)
        self.floor = np.zeros((n, n), np.float32)
        self.bump = np.zeros((n, n), bool)
        self.x = self.y = n // 2
        self.fine = float(self.x), float(self.y)     # 沒有四捨五入的位置
        self.zoom, self.base = 1.0, self.lens        # 小地圖現在的比例，以拼圖開始時為 1；拼圖開始時是平常的幾倍
        self.key, self.since = None, 1.0             # 拿來比對的那一張小地圖：(邊界, 當時的位置, 當時的比例)；之後應該縮放了多少
        self.goal = None
        self.firm = False                            # 牆是照官方地圖鋪的，一定準，不用想從牆上穿過去
        self.hurt = 0                                # 這張拼圖上撞過幾次：白線有時只是台階、地毯的邊，先試著走過去；撞過兩次就當作真的是牆
        self.age = getattr(self, "age", 0) + 1       # 第幾張拼圖；傳送後會重新開始

    @staticmethod
    def _sized(mask, k):
        """以正中間為準，把小地圖縮放成 k 倍。"""
        n, c = mask.shape[0], mask.shape[0] // 2
        at = np.rint(c + (np.arange(n) - c) / k).astype(int)
        inside = (at >= 0) & (at < n)
        at = np.clip(at, 0, n - 1)
        return mask[np.ix_(at, at)] * (inside[:, None] & inside[None])

    def _expect(self):
        """跑起來遊戲會慢慢把小地圖拉遠，停一陣子才拉回來：照量到的速度推算從上次看到現在縮放了多少。"""
        now, old = clock.now(), self.lens
        goal = FAR if now - self.pushed < REST else 1.0
        self.lens += (goal - old) * (1 - math.exp(-RATE * max(0.0, now - self.timed)))
        self.timed = now
        return self.lens / old

    @staticmethod
    def _peak(line, at):
        """最像的位置在兩格中間的哪裡（-0.5 到 0.5）。少了這個，慢慢走的時候每次都被捨去，會以為自己沒有動。"""
        if not 0 < at < len(line) - 1:
            return 0.0
        a, c, b = (float(v) for v in line[at - 1:at + 2])
        return max(-.5, min(.5, .5 * (a - b) / (a - 2 * c + b))) if a - 2 * c + b < 0 else 0.0

    def _match(self, edge):
        """現在看到的邊界和記著的那一張比：(多像, 縮放幾倍, 往右幾格, 往下幾格)。先試推算出來的縮放，不夠像才試別的。"""
        most, now, best = 18, np.conj(np.fft.rfft2(edge)), None
        past, _, old = self.key
        for step in (1, 1 / self.since, .95, 1.05, .9, 1.1):
            k = self.since * step
            if step != 1 and not .74 < self.base * old * k < 1.08:
                continue
            was = past if abs(k - 1) < .01 else self._sized(past, k)
            match = np.fft.irfft2(np.fft.rfft2(was) * now, edge.shape)
            part = np.roll(match, (most, most), (0, 1))[:2 * most + 1, :2 * most + 1]
            y, x = divmod(int(part.argmax()), 2 * most + 1)
            same = float(part.max()) / max(1.0, min(float(was.sum()), float(edge.sum())))
            if best is None or same - .05 * (step != 1) > best[0]:
                best = same - .05 * (step != 1), same, k, x - most + self._peak(part[y], x), y - most + self._peak(part[:, x], y)
            if step == 1 and same > .84:
                break
        return best[1:]

    def follow(self, found):
        """用小地圖的位移算出自己走了多少，回傳 (dx, dy)；接不起來（例如傳送過）就重新開始。
        不是一張接一張比，而是和幾步之前記著的那一張比，走了 7 格以上才換一張，誤差才不會越積越多。"""
        edge = (found.line & ~found.icon & found.inside).astype(np.float32)
        self.blind = edge.sum() < 25                 # 小地圖上什麼線都沒有：量不出自己有沒有在動
        move, self.since = (0.0, 0.0), self.since * self._expect()
        if self.key is not None:
            same, k, dx, dy = self._match(edge)
            if same < .45 or edge.sum() < 25:
                self.reset()
            else:
                _, spot, old = self.key
                self.zoom, self.since = old * k, k
                at = spot[0] + dx / self.zoom, spot[1] + dy / self.zoom
                move, self.fine = (at[0] - self.fine[0], at[1] - self.fine[1]), at
                if math.hypot(dx, dy) > 7 or same < .8 or abs(k - 1) > .04:
                    self.key = None
        self.x, self.y = (int(round(v)) for v in self.fine)
        n, r = self.SIZE, 92
        if not (r < self.x < n - r and r < self.y < n - r):
            zoom, lens = self.zoom * self.base, self.lens
            self.reset()
            self.base, self.lens = zoom, lens
        if self.key is None:
            self.key, self.since = (edge, self.fine, self.zoom), 1.0
        window = self.window()
        known = found.inside & ~found.icon
        fit = (lambda mask: mask) if abs(self.zoom - 1) < .02 else lambda mask: self._sized(mask, 1 / self.zoom)
        seen_now = fit(known)
        self.wall[window] += fit(found.line & known)
        self.seen[window] += seen_now
        # 有些邊界會淡入淡出，看過的次數裡超過四成是牆才算。hint 要換回小地圖現在的比例
        c = found.n // 2
        ys, xs = (v + np.rint((np.arange(found.n) - c) / self.zoom).astype(int) for v in (self.y, self.x))
        here = np.ix_(ys, xs)
        wall, seen = self.wall[here], self.seen[here]
        found.hint = (wall > .4 * seen, seen > 0, self.bump[here])
        self.floor[window] += fit(found.floor())
        if found.under.any():  # 目標和傳送點的圖示永遠蓋著同一塊，一直當作沒看過的話會以為可以從那裡穿牆：推算底下的牆，走不到的就當作不是路
            under = found.under & found.inside
            self.seen[window] += fit(under)
            self.wall[window] += fit(found.hidden & under)
        return move

    def put(self, x, y):
        """直接指定自己在拼圖的哪一格（用官方地圖定位時）。"""
        self.fine = float(x), float(y)
        self.x, self.y = int(round(x)), int(round(y))

    def plan(self, ahead=42):
        """從自己到目標的大略路線：沒看過的地方先當作走得過去，撞過、有牆的地方繞開。回傳路上不遠處的一點。"""
        n = self.SIZE
        gx, gy = (int(min(n - 3, max(2, round(v)))) for v in self.goal)
        if math.hypot(gx - self.x, gy - self.y) < 8:
            return self.goal
        left, top = max(0, min(self.x, gx) - 70), max(0, min(self.y, gy) - 70)
        right, low = min(n, max(self.x, gx) + 71), min(n, max(self.y, gy) + 71)
        part = slice(top, low), slice(left, right)
        seen, wall = self.seen[part], self.wall[part]
        line = wall > .4 * np.maximum(seen, .5)
        near = line.copy()
        near[1:] |= line[:-1]
        near[:-1] |= line[1:]
        near[:, 1:] |= line[:, :-1]
        near[:, :-1] |= line[:, 1:]
        known = self.floor[part] > .5 * np.maximum(seen, .5)
        price = np.where(known, 1, np.where(seen > 0, 7, 3))
        price = np.where(near, price + 3, price)
        price = np.where(line, 400 if self.firm or self.hurt >= 2 else 45, price)
        price = np.where(self.bump[part], 300, price).tolist()
        h, w = low - top, right - left
        sx, sy, tx, ty = self.x - left, self.y - top, gx - left, gy - top
        best, back, shut = {(sx, sy): 0}, {}, set()
        guess = lambda x, y: 2 * max(abs(x - tx), abs(y - ty)) + min(abs(x - tx), abs(y - ty))
        queue = [(guess(sx, sy), sx, sy)]
        moves = ((1, 0, 2), (-1, 0, 2), (0, 1, 2), (0, -1, 2), (1, 1, 3), (1, -1, 3), (-1, 1, 3), (-1, -1, 3))
        while queue:
            _, x, y = heapq.heappop(queue)
            if (x, y) in shut:
                continue
            shut.add((x, y))
            if x == tx and y == ty:
                break
            at = best[x, y]
            for dx, dy, length in moves:
                u, v = x + dx, y + dy
                if 0 <= u < w and 0 <= v < h:
                    new = at + length * price[v][u]
                    if new < best.get((u, v), 1e9):
                        best[u, v], back[u, v] = new, (x, y)
                        heapq.heappush(queue, (new + guess(u, v), u, v))
        path, spot = [], (tx, ty)
        while spot in back:
            path.append(spot)
            spot = back[spot]
        if not path:
            return self.goal
        # 往路上看得到的最遠一點走：中間隔著牆的話就先走到轉角，不要直接對著牆後面的目標
        shut = line | self.bump[part]
        for k in range(min(ahead, len(path)), 5, -2):
            x, y = path[len(path) - k]
            steps = max(abs(x - sx), abs(y - sy))
            at = np.linspace(0, 1, 2 * steps + 1)
            if not shut[np.rint(sy + (y - sy) * at).astype(int), np.rint(sx + (x - sx) * at).astype(int)][3:].any():
                return x + left, y + top
        spot = path[max(0, len(path) - 6)]
        return spot[0] + left, spot[1] + top

    def nearest(self, past, center, reach):
        """最快走得到、還沒去看過的一塊地板，回傳 ((x, y), 大約要走幾格)；都看過了回傳 None。past：哪些格看過了（和拼圖一樣大）。
        center、reach：只找離這一點幾格以內的。兩格併成一格算，手機上也很快；隔著白線的要穿過去，算很遠。"""
        n, r = self.SIZE, int(reach) + 8
        xs, ys = (self.x, int(center[0])), (self.y, int(center[1]))
        left, top = (max(0, min(v) - r) for v in (xs, ys))
        w, h = (min(n - a, max(v) + r - a) // 2 for v, a in ((xs, left), (ys, top)))
        part = slice(top, top + 2 * h), slice(left, left + 2 * w)
        some = lambda mask: mask.reshape(h, 2, w, 2).any((1, 3))
        seen, bump = self.seen[part], some(self.bump[part])
        line = some(self.wall[part] > .4 * np.maximum(seen, .5))
        known = some(self.floor[part] > .5 * np.maximum(seen, .5)) & ~line & ~bump
        rows, columns = np.ogrid[:h, :w]
        fresh = known & ~some(past[part]) & (np.hypot(left + 2 * columns + .5 - center[0], top + 2 * rows + .5 - center[1]) <= reach)
        total = np.pad(fresh, ((3, 2), (3, 2))).cumsum(0).cumsum(1)      # 附近五格見方有幾格還沒看過：只剩一點邊邊角角的不用特地去
        many = total[5:, 5:] - total[:-5, 5:] - total[5:, :-5] + total[:-5, :-5]
        wanted = (fresh & (many >= 3)).tolist()
        price = np.where(known, 1, np.where(some(seen > 0), 12, 3))
        price = np.where(line, 300 if self.firm or self.hurt >= 2 else 60, price)
        price = np.where(bump, 300, price).tolist()
        start = min(w - 1, max(0, (self.x - left) // 2)), min(h - 1, max(0, (self.y - top) // 2))
        best, shut, queue = {start: 0}, set(), [(0, start)]
        moves = ((1, 0, 2), (-1, 0, 2), (0, 1, 2), (0, -1, 2), (1, 1, 3), (1, -1, 3), (-1, 1, 3), (-1, -1, 3))
        while queue:
            far, here = heapq.heappop(queue)
            if here in shut:
                continue
            shut.add(here)
            if wanted[here[1]][here[0]]:
                return (left + 2 * here[0] + .5, top + 2 * here[1] + .5), far
            for dx, dy, length in moves:
                x, y = here[0] + dx, here[1] + dy
                if 0 <= x < w and 0 <= y < h:
                    new = far + length * price[y][x]
                    if new < best.get((x, y), 1e9):
                        best[x, y] = new
                        heapq.heappush(queue, (new, (x, y)))
        return None

    def open(self, x, y):
        """那一格是不是路；還沒看過的也當作是。"""
        x, y = int(round(x)), int(round(y))
        if not (2 < x < self.SIZE - 3 and 2 < y < self.SIZE - 3):
            return False
        near = slice(y - 1, y + 2), slice(x - 1, x + 2)
        seen = float(self.seen[near].sum())
        return not seen or float(self.floor[near].sum()) > .5 * seen and not self.bump[near].any()

    def window(self):
        return slice(self.y - RADIUS, self.y + RADIUS + 1), slice(self.x - RADIUS, self.x + RADIUS + 1)

    def hit(self, way):
        """往 way 走不動：在前面畫一小段牆；同一個地方又撞到就畫寬一點。"""
        ux, uy = math.sin(math.radians(way)), -math.cos(math.radians(way))
        for wide, aheads in ((2, (2, 3)), (3, (2, 3, 4)), (5, (2, 3, 4, 5))):
            fresh = 0
            for ahead in aheads:
                for side in range(-wide, wide + 1):
                    x, y = int(round(self.x + ux * ahead - uy * side)), int(round(self.y + uy * ahead + ux * side))
                    fresh += not self.bump[y, x]
                    self.bump[y, x] = True
            if fresh > 2:
                return

    def forget(self, radius=5):
        """被自己畫的牆圍住了：把身邊的記號擦掉。"""
        self.bump[self.y - radius:self.y + radius + 1, self.x - radius:self.x + radius + 1] = False


class Walker:
    def __init__(self, body):
        self.body = body
        self.yaw = 0.0
        self.atlas = Atlas()
        self.patience = 1.0                            # 一直沒有更近的話等多久才算走不到；同一個地方第二次來就等一半
        self.stride = None                             # 找東西的時候，一次最多跑幾公尺就停下來看。平常是 None：一直推著，邊跑邊看
        self.pace = .54    # 站著的時候小地圖一格（半徑 60 的尺度）大約幾公尺；每張圖不太一樣，走的時候會照標記的公尺數修正
        self.reset()

    def reset(self):
        self.best, self.since = 1e9, clock.now()       # 最近離目標多近、什麼時候的事
        self.dodged = -9.0                             # 沒有小地圖可以看的時候，上次往旁邊繞是什麼時候
        self.fails = self.turned = self.glanced = 0
        self.blocks = []                               # 走不動的方向：(角度, 到期時間)
        self.way = self.jam = self.flee = None         # 現在走的方向、卡在哪裡幾次了、要先退開的方向
        self.trail = deque()                           # 最近一秒多走過的位置：(時間, x, y)
        self.point, self.planned = None, -9.0          # 大略路線上不遠處的一點、什麼時候算的
        self.sights = deque(maxlen=40)                 # 站在哪一格、標記在哪個方向、寫幾公尺
        self.atlas.reset()

    def aim(self):
        """換一個地方去，地圖還是同一張：離目標多近、多久沒有進展重新算。"""
        self.best, self.since = 1e9, clock.now()
        self.fails, self.point = 0, None

    def pause(self, ran=False):
        """停下等定位。保留地形，避免沿用舊方向或把等待當成撞牆。
        ran：剛才一直在跑，只是小地圖對不上。方向要留著，重新找位置時才知道往哪裡跑了一段；進戰鬥、劇情的話是馬上停的，不用推算。"""
        self.body.hands.release()
        self.point = self.flee = None
        if not ran:
            self.way = None
        self.trail.clear()

    def _frozen(self, now):
        """推著搖桿一秒多卻幾乎沒有移動。用拼起來的地圖算位置，原地轉身不會被當成有在走。"""
        if self.atlas.blind:
            self.trail.clear()
            return False
        if self.trail and now - self.trail[-1][0] > 3:
            self.trail.clear()                     # 中間停下來做了別的事，不是一直在推
        self.trail.append((now, self.atlas.x, self.atlas.y))
        # 只留最近一秒多。真手機看一步要 .6～1 秒：照「超過 1.6 秒就丟掉」的話，常常只剩一個位置可以比，撞牆了也看不出來
        while len(self.trail) > 2 and now - self.trail[1][0] > 1.1:
            self.trail.popleft()
        _, xs, ys = zip(*self.trail)
        # 跑一秒多會走二十幾格，快到時一小步一小步也有四格以上；站著不動時，量到的位置會在兩三格內跳來跳去
        return now - self.trail[0][0] > 1.1 and math.hypot(max(xs) - min(xs), max(ys) - min(ys)) < 3.2

    def step(self, view, mark):
        """往標記走一步。回傳 near、moving 或 stuck。"""
        hands, now = self.body.hands, clock.now()
        x, y, meters = mark
        self.atlas.follow(view.map)
        seen = view.map.camera()
        if seen is not None:
            self.yaw = seen
            hands.saw(seen)
        tilt = math.degrees(math.atan2(x - view.w / 2, LENS * view.h))
        way = (self.yaw + tilt) % 360
        if meters <= 3:
            hands.release()
            if abs(x - view.w / 2) > .25 * view.w and self.glanced < 2:
                self.glanced += 1
                self.face(view, way)               # 標記在畫面兩邊時，數字常被隊伍清單蓋住一截（「323公尺」剩下「3公尺」）：轉到正面再看一次
                return "moving"
            return "near"
        self.glanced = 0
        if meters < self.best - .5:
            self.best, self.since, self.turned = meters, now, 0
            self.fails = max(0, self.fails - 1)

        if abs(x - view.w / 2) > .80 * view.w / 2 or y > view.h * .90:
            # 快要出視野了：先把鏡頭轉過去，免得走著走著標記不見
            self.face(view, way)
            self.turned += 1
            if self.turned > 9:
                self.turned, self.fails = 0, self.fails + 2
            return "stuck" if self.fails >= 14 else "moving"

        self.atlas.goal = self._target(way, meters)
        return self._go(view, now, meters, way)

    def face(self, view, way, most=75):
        """把鏡頭轉向 way，一次最多 most 度。轉完看小地圖，量到實際轉了幾度，順便校正手指的靈敏度。回傳還差幾度。"""
        body, hands = self.body, self.body.hands
        hands.release()
        self.trail.clear()
        seen = view.map.camera()
        before = self.yaw if seen is None else seen
        left = turn(way, before)
        ask = max(-most, min(most, left))
        if abs(ask) < 8:
            return left
        hands.turn(ask)
        body.sleep(.4)
        after = body.look()
        now = after.map.camera() if after.map is not None else None
        self.yaw = (before + ask) % 360 if now is None else now
        learn = getattr(hands, "turned", None)
        if learn and seen is not None and now is not None:
            learn(ask, turn(now, before))
        return turn(way, self.yaw)

    def seek(self, view, spot):
        """照小地圖上的任務圖示走：標記在背後、被東西擋住的時候用。spot 是離自己往右、往下幾格。回傳 near、moving 或 stuck。"""
        self.atlas.follow(view.map)
        zoom, (x, y) = self.atlas.zoom, self.atlas.fine
        return self.toward(view, (x + spot[0] / zoom, y + spot[1] / zoom))

    def _target(self, way, meters):
        """標記在拼圖的哪一格。知道方向和公尺數，還要知道一格是幾公尺才換得成位置，而每張地圖的比例不太一樣，
        所以把從不同地方看到的幾次放在一起解（最小平方）：目標位置 ＝ 站的位置 ＋ 公尺數 × 一公尺幾格 × 方向。離譜的那幾次不算。"""
        atlas, sights = self.atlas, self.sights
        if sights and sights[-1][0] != atlas.age:
            sights.clear()
        if sights and math.hypot(atlas.fine[0] - sights[-1][1], atlas.fine[1] - sights[-1][2]) < 1.5:
            sights.pop()                                           # 幾乎沒走動，只留最新的一次
        sights.append((atlas.age, *atlas.fine, math.radians(way), meters))
        _, x, y, a, m = np.array(sights, float).T
        ux, uy, usual = np.sin(a), -np.cos(a), atlas.base / self.pace
        sure = .95 ** np.arange(len(x))[::-1] / (usual * (.4 + .09 * m))      # 方向會差幾度，越遠差越多；越久以前的位置越不準
        worth, one, none = sure, np.ones_like(x), np.zeros_like(x)
        for _ in range(4):
            rows = np.concatenate((np.stack((one, none, -m * ux), 1) * worth[:, None], np.stack((none, one, -m * uy), 1) * worth[:, None], [(0, 0, 1 / (.3 * usual))]))
            gx, gy, rate = np.linalg.lstsq(rows, np.concatenate((x * worth, y * worth, [1 / .3])), rcond=None)[0]
            off = np.hypot(gx - m * rate * ux - x, gy - m * rate * uy - y) * sure
            worth = sure / np.sqrt(1 + (off / 1.5) ** 2)
        if not .45 < rate / usual < 2.2:
            rate = usual
            gx, gy = x[-1] + m[-1] * rate * ux[-1], y[-1] + m[-1] * rate * uy[-1]
        self.rate = rate
        return float(gx), float(gy)

    def coast(self, view, spot, fine=False):
        """短暫對不上小地圖，只能往原本的目標走。重複的舊座標不能拿來判斷撞牆。"""
        self.trail.clear()
        state = self.toward(view, spot, fine=fine)
        self.trail.clear()
        if state in ("near", "stuck"):
            self.pause(ran=True)
            self.body.sleep(.2)

    def toward(self, view, spot, fine=False):
        """往拼起來的地圖上的一點走（跑圖用，畫面上沒有標記）。回傳 near、moving 或 stuck。
        fine：快到的時候一小步一小步走，停在那一點旁邊一公尺內，不要跑過頭。"""
        hands, now = self.body.hands, clock.now()
        seen = view.map.camera()
        if seen is not None:
            self.yaw = seen
            hands.saw(seen)
        dx, dy = spot[0] - self.atlas.x, spot[1] - self.atlas.y
        meters = math.hypot(dx, dy) * self.pace
        if meters <= (1 if fine else 2):
            return "near"
        if meters < self.best - .5:
            self.best, self.since = meters, now
        self.atlas.goal = spot
        if fine and meters < 4:
            self.trail.clear()                     # 一小步一小步本來就走不遠，不要當成卡住
        return self._go(view, now, meters if fine else max(meters, 10), angle(dx, dy))

    def _go(self, view, now, meters, goal):
        """照大略路線往 goal 方向走一小步；走不動就記下來繞路。"""
        body, hands = self.body, self.body.hands
        self.blocks = [(b, end) for b, end in self.blocks if end > now]
        if self._frozen(now) and self.way is not None:
            # 推著搖桿卻站在原地：這個方向被擋住，記下來換一條
            self.blocks.append((self.way, now + 3))
            self.atlas.hit(self.way)
            self.atlas.hurt += 1
            self.fails += 1
            self.point = None
            here = self.atlas.x, self.atlas.y
            times = self.jam[1] + 1 if self.jam and math.dist(self.jam[0], here) < 4 else 1
            self.jam = here, times
            if times >= 2:         # 同一個地方又卡住：往旁邊退開一步，換個角度再來
                self.flee = (self.way + (1 if times % 2 else -1) * (80 + 25 * (times // 2))) % 360, now + .9
            self.trail.clear()
            body.run.trace("繞路", (round(self.way), meters), "")
        if self.atlas.blind and now - max(self.since, self.dodged) > 3:
            # 小地圖是空白的，只能看標記的公尺數：三秒沒有更近就是被擋住了，往旁邊繞一段再走，一次比一次遠
            self.dodged, self.fails = now, self.fails + 1
            self.flee = (goal + (1 if self.fails % 2 else -1) * (50 + 8 * self.fails)) % 360, now + .7 + .2 * self.fails
        # 繞遠路時會暫時離目標更遠，所以給久一點；一直沒有更近才算走不到
        if self.fails >= 14 or now - self.since > self.patience * (40 + min(60, 2 * self.best if self.best < 1e8 else 60)):
            hands.release()
            return "stuck"

        if self.point is None or now - self.planned > 1.8 or math.hypot(self.point[0] - self.atlas.x, self.point[1] - self.atlas.y) < 14:
            self.point, self.planned = self.atlas.plan(), now
        dx, dy = self.point[0] - self.atlas.x, self.point[1] - self.atlas.y
        way, _ = view.map.route(angle(dx, dy), math.hypot(dx, dy) * self.atlas.zoom, [b for b, _ in self.blocks])
        if way is None:
            # 四周都是撞過的記號：擦掉身邊的，先往旁邊退開再重新找路
            self.atlas.forget()
            way = ((goal if self.way is None else self.way) + 130 + 50 * (self.fails % 3)) % 360
            self.point = None
        if self.flee:
            if now < self.flee[1]:
                way = self.flee[0]
            else:
                self.flee = None
        self.way, self.atlas.pushed = way, now
        lean = turn(self.way, self.yaw)
        if meters > 9 or math.hypot(dx, dy) > 16:
            hands.stick(lean, run=True)
            if self.stride:
                body.sleep(min(self.stride, max(2.0, math.hypot(dx, dy) * self.pace)) / RUN)
                hands.release()
            else:
                body.sleep(.12)
        else:
            # 快到了：一小步一小步走，免得衝過頭
            hands.stick(lean, run=meters > 5)
            body.sleep(min(.9, .16 * meters))
            hands.release()
            body.sleep(.15)
        return "moving"

    def nudge(self, number):
        """站在目標旁邊卻沒反應時，換個位置站。"""
        hands = self.body.hands
        hands.stick((number * 97) % 360, run=False)
        self.body.sleep(.45)
        hands.release()
        self.body.sleep(.35)

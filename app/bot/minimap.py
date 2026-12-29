"""看左上角的小地圖：自己在哪、鏡頭朝哪、哪裡走得過去。

小地圖永遠朝北，地板是深色、邊界是白線、自己是藍色箭頭、鏡頭看出去的範圍是淡青色的扇形。
角度一律用「正上方為 0 度、順時針增加」。
"""
import math
from collections import deque

import numpy as np

from .ocr import regions

RADIUS = 60            # 統一縮放成這個半徑再分析
ARROW = np.array((2, 199, 255))


def angle(dx, dy):
    return math.degrees(math.atan2(dx, -dy)) % 360


def turn(a, b):
    """從 b 轉到 a 要幾度，-180 到 180。"""
    return (a - b + 180) % 360 - 180


class MiniMap:
    """patch 是以小地圖圓心為中心的正方形彩色圖，邊長 2 * RADIUS + 1。"""

    def __init__(self, patch):
        self.rgb = patch.astype(np.int16)
        n = patch.shape[0]
        self.n, c = n, n // 2
        ys, xs = np.mgrid[:n, :n]
        self.dist = np.hypot(xs - c, ys - c)
        self.inside = self.dist < c * .93
        near = self.dist < c * .35
        r, g, b = self.rgb[..., 0], self.rgb[..., 1], self.rgb[..., 2]
        arrow = (abs(r - 20) < 75) & (abs(g - 190) < 50) & (b > 195) & (b - r > 120) & near
        self.found = int(arrow.sum()) >= n * .08
        self.arrow = arrow
        if self.found:
            y, x = np.nonzero(arrow)
            self.me = (float(x.mean()), float(y.mean()))
        else:
            self.me = (float(c), float(c))
        self._floor, self._yaw, self._looked = None, None, False
        self.target = None     # 任務圖示離自己往右、往下幾格
        self.hidden = None     # 圖示和箭頭底下推算出來的牆，算過 floor 才有
        self.hint = None       # 走過時記下的牆：(牆, 已知範圍, 撞過的地方)，由 Atlas 提供
        low = self.rgb.min(2)
        self.line = low > 108                                # 白色邊界
        self.icon = self._thick(arrow, 3)
        self.under = np.zeros_like(arrow)                    # 被別的圖示蓋住、要照旁邊推算的地方
        glow = (b > 165) & (b - r > 35) & ~self.icon         # 傳送點這些發藍光的圖示；剛傳送過來時一定就在腳邊
        if glow.any():
            self._hide(~self._thick(~self._thick(glow, 4), 3))      # 圖示中間是白的，一起補起來

    def _hide(self, spot):
        """圖示蓋住了一塊地形：那裡白白的不是牆，當作和自己的箭頭一樣，碰到的牆照原本的方向接過去。"""
        self.under = self.under | spot & ~self._thick(self.arrow, 3)
        self.icon = self.icon | self.under
        self.line = self.line & ~self.under

    def cover(self, dx, dy):
        """任務圖示在這裡。真畫面上它外面還有一圈一直往外擴的金色四角星光，最遠到 28 格，也不是牆。"""
        self.target = dx, dy
        ys, xs = np.mgrid[:self.n, :self.n]
        x, y = np.abs(xs - self.n // 2 - dx), np.abs(ys - self.n // 2 - dy)
        golden = self.rgb[..., 0] - self.rgb[..., 2] > 12
        self._hide((x + y < 12) | golden & (np.sqrt(x) + np.sqrt(y) < 5.7))

    # ---- 方向 ----

    def camera(self):
        """鏡頭方向，看不清楚時是 None。"""
        if not self._looked:
            self._looked, self._yaw = True, self._facing()
        return self._yaw

    def _facing(self):
        """鏡頭方向：淡青色扇形的中線。看不清楚時回傳 None。
        扇形約 85 度寬、越遠越淡，也會照在牆裡面，所以不管走不走得到都看；傳送點圖示外圍也有一圈藍光，要先去掉。
        做法是每個方向都試試看「這 85 度裡面比其他方向青多少」，遠近分四圈各自比。"""
        r, g, b = self.rgb[..., 0], self.rgb[..., 1], self.rgb[..., 2]
        n, high, low = self.n, self.rgb.max(2), self.rgb.min(2)
        blue = (b - g >= 26) & (b - r > 40) & (b > 90) & (self.dist < n * .46)
        dark = (high < 92) & (high - low < 26)
        cone = (r < 85) & (g < 180) & (b < 190) & (b - r > 8) & (g - r > 4)
        good = (dark | cone) & (np.abs(b - g) < 26) & self.inside & ~self._thick(blue, 2) & ~self.icon & ~self._thick(self.line, 1)
        tint = np.clip(np.minimum(g, b) - r, 0, 45).astype(np.float64)
        ys, xs = np.mgrid[:n, :n]
        dx, dy = xs - self.me[0], ys - self.me[1]
        far, way = np.hypot(dx, dy) / n, (np.degrees(np.arctan2(dx, -dy)) % 360 / 5).astype(int) % 72
        fan = np.conj(np.fft.rfft(np.r_[np.ones(9), np.zeros(55), np.ones(8)]))
        value, seen = np.zeros(72), 0.0
        for near, end in ((.08, .15), (.15, .22), (.22, .30), (.30, .38)):
            ring = good & (far >= near) & (far < end)
            total, count = (np.bincount(way[ring], weights=w, minlength=72) for w in (tint[ring], None))
            if count.sum() < 20:
                continue
            here, size = (np.fft.irfft(np.fft.rfft(v) * fan, 72) for v in (total, count))
            rest, left = total.sum() - here, count.sum() - size
            gap = np.where((size < 8) | (left < 8), 0, here / np.maximum(size, 1) - rest / np.maximum(left, 1))
            value += np.sign(gap) * gap ** 2 * size * left / (size + left)
            seen += count.sum()
        best = int(value.argmax())
        if value[best] < 4 * max(1.0, seen):
            return None
        a, c, z = (max(0.0, value[(best + k) % 72]) for k in (-1, 0, 1))
        return (best * 5 + 2.5 + 2.5 * (z - a) / max(1e-6, 2 * c - a - z if 2 * c - a - z > abs(z - a) else abs(z - a) + 1e-6)) % 360

    # ---- 地形 ----

    def overlap(self, other):

        ring = self.inside & (self.dist > self.n // 2 * .32)
        both = ring & ~self.icon & ~other.icon
        mine, theirs = self.line & both, other.line & both
        if both.sum() < ring.sum() * .5 or min(int(mine.sum()), int(theirs.sum())) < 60:
            return None
        return float((mine & self._thick(theirs, 1)).sum() / mine.sum()), float((theirs & self._thick(mine, 1)).sum() / theirs.sum())

    def same_place(self, other):
        """兩張是同一個地方、而且都完整：兩邊的線都對得上才高。比不出來是 None。"""
        found = self.overlap(other)
        return None if found is None else min(found)

    @staticmethod
    def _thick(mask, times=1):
        for _ in range(times):
            grown = mask.copy()
            grown[1:] |= mask[:-1]
            grown[:-1] |= mask[1:]
            grown[:, 1:] |= mask[:, :-1]
            grown[:, :-1] |= mask[:, 1:]
            mask = grown
        return mask

    def _hidden_walls(self, line, icon):
        """箭頭會蓋住身邊的牆：把碰到箭頭的白線照原本的方向接過去，不然會以為可以穿牆。"""
        wall = np.zeros_like(line)
        seen = line & ~icon
        ring = self._thick(icon, 1) & ~icon & line
        ys, xs = np.nonzero(seen)
        for x1, y1, x2, y2, _ in regions(ring):
            cx, cy = (x1 + x2 - 1) / 2, (y1 + y2 - 1) / 2
            near = np.hypot(xs - cx, ys - cy) < 9
            if near.sum() < 6:
                continue
            px, py = xs[near] - xs[near].mean(), ys[near] - ys[near].mean()
            spread = np.array([[(px * px).mean(), (px * py).mean()], [(px * py).mean(), (py * py).mean()]])
            value, way = np.linalg.eigh(spread)
            if value[1] < 3 * value[0] + .5:          # 轉角或一小點，看不出方向
                continue
            ux, uy = way[:, 1]
            # 線的主體在哪一邊，就往另一邊（箭頭那邊）接
            if ux * (cx - xs[near].mean()) + uy * (cy - ys[near].mean()) < 0:
                ux, uy = -ux, -uy
            trail = []
            for k in range(1, 32):
                x, y = cx + ux * k, cy + uy * k
                if math.hypot(x - self.me[0], y - self.me[1]) < 2.2:
                    trail = []                        # 牆不可能穿過自己
                    break
                i, j = int(round(x)), int(round(y))
                if not (0 <= i < self.n and 0 <= j < self.n):
                    break
                if k > 2 and not icon[j, i]:
                    break
                trail.append((i, j))
            # 只接一半：牆真的從底下穿過去的話，另一邊也看得到，兩邊各接一半就合起來；只有一邊看得到的多半到這裡就沒了
            for i, j in trail[:len(trail) // 2 + 2]:
                wall[j, i] = True
                wall[j, min(i + 1, self.n - 1)] = True
        return wall & icon

    def _lit(self):
        """鏡頭扇形裡的地板。離自己越近照得越亮（真畫面：十格內大約 (87, 118, 124)，比原本認的上限亮），所以正前方常常被當成牆。
        扇形加上去的顏色紅綠藍大約是 .53：.95：1，照綠比紅多出多少就推得回原本的地板有多暗。"""
        yaw = self.camera()
        r, g, b = self.rgb[..., 0], self.rgb[..., 1], self.rgb[..., 2]
        tint = g - r
        if yaw is None:
            return np.zeros_like(self.arrow)
        ys, xs = np.mgrid[:self.n, :self.n]
        dx, dy = xs - self.me[0], ys - self.me[1]
        lean = np.abs((np.degrees(np.arctan2(dx, -dy)) - yaw + 180) % 360 - 180)
        return (lean < 50) & (np.hypot(dx, dy) < self.n * .42) & (tint > 4) & (np.abs(b - g) < 20) & (r < 125) & (r - 1.1 * tint < 72)

    def _beneath(self, free, sure):
        """圖示蓋住的地方，照旁邊最近的地形補起來。"""
        guess = np.where(sure, np.where(free, 1, -1), 0)
        for _ in range(16):
            left = (guess == 0) & self.under
            if not left.any():
                break
            pull = np.zeros_like(guess)
            pull[1:] += guess[:-1]
            pull[:-1] += guess[1:]
            pull[:, 1:] += guess[:, :-1]
            pull[:, :-1] += guess[:, 1:]
            guess = np.where(left, np.sign(pull), guess)
        return guess > 0

    def floor(self):
        """走得到的地方：從自己腳下開始，往外漫到白線或不是地板的地方為止。"""
        if self._floor is not None:
            return self._floor
        r, g, b = self.rgb[..., 0], self.rgb[..., 1], self.rgb[..., 2]
        high, line, icon = self.rgb.max(2), self.line, self.icon
        flat = high - self.rgb.min(2)
        dark = (high < 92) & (flat < 26)                   # 一般地板；牆外會透出場景，多半帶顏色
        cone = (r < 80) & (g < 175) & (b < 190) & (b - r > 8) & (g - r > 4) | self._lit()      # 扇形照到的地板
        enemy = (r > 70) & (r - g > 35) & (r - b > 35)     # 紅色警戒範圍也是地板
        hidden, bumps = self._hidden_walls(line, icon), np.zeros_like(line)
        if self.hint is not None:
            wall, known, bumps = self.hint
            hidden = np.where(known, wall, hidden) & icon   # 箭頭底下的牆，看過的就用記得的
        self.hidden = hidden
        free = dark | cone | enemy | icon
        if self.target:                                    # 星光把旁邊的地板也照亮了，目標附近不用顏色分，只看白線
            ys, xs = np.ogrid[:self.n, :self.n]
            near = np.hypot(xs - self.n // 2 - self.target[0], ys - self.n // 2 - self.target[1]) < 30
            free = free | near & (high < 140) & (flat < 60)
        if self.under.any():
            free = np.where(self.under, self._beneath(free & ~line, ~icon | self.arrow), free)
        free = free & ~line & ~hidden & ~bumps & (self.dist < self.n // 2 * .86)      # 最外圈會變暗，牆外的景色也像地板，會從那裡漏出去
        reach = np.zeros_like(free)
        x, y = int(round(self.me[0])), int(round(self.me[1]))
        y, x = min(max(y, 0), self.n - 1), min(max(x, 0), self.n - 1)
        # 貼著牆站的時候，腳下那幾格可能已經在線的另一邊：從最近的一塊真的地板開始漫
        ys, xs = np.nonzero(free & ~icon & (flat < 15) & (high < 64) & (np.hypot(*np.ogrid[-y:self.n - y, -x:self.n - x]) < 14))
        if len(xs):
            k = int(((xs - x) ** 2 + (ys - y) ** 2).argmin())
            for i in range(17):
                reach[int(round(y + (ys[k] - y) * i / 16)), int(round(x + (xs[k] - x) * i / 16))] = True
            free |= reach                                  # 腳下到那塊地板之間一定走得過去
        else:
            reach[max(0, y - 1):y + 2, max(0, x - 1):x + 2] = True
        while True:
            grown = self._thick(reach) & free
            if grown.sum() == reach.sum():
                break
            reach = grown
        self._floor = reach
        return reach

    def route(self, bearing, reach=None, blocks=(), ahead=.22):
        """往 bearing 走要先朝哪個方向，以及這張小地圖裡最多能前進多少（0 到 1）。

        reach 是目標離自己多遠（小地圖像素），不知道就當作很遠；blocks 是剛才試過走不動的方向。
        """
        floor, n = self.floor().copy(), self.n
        if blocks:
            ys, xs = np.mgrid[:n, :n]
            dx, dy = xs - self.me[0], ys - self.me[1]
            far, way = np.hypot(dx, dy), np.degrees(np.arctan2(dx, -dy))
            for block in blocks:
                floor &= ~((far > n * .035) & (far < n * .15) & (np.abs((way - block + 180) % 360 - 180) < 32))
        ux, uy = math.sin(math.radians(bearing)), -math.cos(math.radians(bearing))
        sx, sy = int(round(self.me[0])), int(round(self.me[1]))
        far = min(reach, n * .45) if reach else n * .45
        tx, ty = self.me[0] + ux * far, self.me[1] + uy * far
        # 離牆越近越貴，路徑才不會貼著牆角卡住
        wall = ~floor
        tight = self._thick(wall, 1)
        close = self._thick(wall, 2)
        cost = np.where(tight, 5, np.where(close, 2, 1))
        # 比一般地板亮的灰色多半是另一區或背景，能不走就不走
        high, low = self.rgb.max(2), self.rgb.min(2)
        cost = np.where((high > 63) & (high - low < 16), cost * 3, cost)
        steps, back = self._walk(floor, cost, sx, sy)
        ys, xs = np.nonzero(steps < 1e9)
        if len(xs) < 12:
            return None, 0.0
        left = np.hypot(xs - tx, ys - ty)
        i = int(np.argmin(left + .003 * steps[ys, xs]))   # 先求近，再求路短
        gain = 1 - min(1.0, float(left[i]) / max(1.0, far))
        x, y, path = int(xs[i]), int(ys[i]), []
        while (x, y) != (sx, sy):
            path.append((x, y))
            x, y = back[y, x] % n, back[y, x] // n
        path.reverse()
        if not path:
            return None, gain
        # 往路上看得到的最遠一點走：中間隔著牆或撞過的東西就看近一點
        for k in range(min(len(path) - 1, int(n * ahead / 2)), -1, -1):
            if k < 2 or self._clear(floor, path[k]):
                break
        step = path[max(k, min(1, len(path) - 1))]
        return angle(step[0] - self.me[0], step[1] - self.me[1]), gain

    def _clear(self, floor, spot):
        """從自己到 spot 的直線有沒有碰到走不過去的地方。"""
        x1, y1 = self.me
        dx, dy = spot[0] - x1, spot[1] - y1
        steps = max(2, int(math.hypot(dx, dy) * 1.6))
        for i in range(2, steps + 1):
            if not floor[int(round(y1 + dy * i / steps)), int(round(x1 + dx * i / steps))]:
                return False
        return True

    def _walk(self, floor, cost, sx, sy):
        """從腳下出發到每一格的路程（八方向，Dijkstra 的桶子版）。"""
        n = self.n
        best = np.full((n, n), 1e9, np.float32)
        back = np.zeros((n, n), np.int32)
        ok, price = floor.tolist(), cost.tolist()
        dist = [[1e9] * n for _ in range(n)]
        prev = [[0] * n for _ in range(n)]
        dist[sy][sx] = 0
        buckets, at = {0: deque([(sx, sy)])}, 0
        moves = ((1, 0, 2), (-1, 0, 2), (0, 1, 2), (0, -1, 2), (1, 1, 3), (1, -1, 3), (-1, 1, 3), (-1, -1, 3))
        top = 0
        while at <= top:
            queue = buckets.pop(at, None)
            while queue:
                x, y = queue.popleft()
                if dist[y][x] != at:
                    continue
                for dx, dy, length in moves:
                    u, v = x + dx, y + dy
                    if 0 <= u < n and 0 <= v < n and ok[v][u]:
                        new = at + length * price[v][u]
                        if new < dist[v][u]:
                            dist[v][u], prev[v][u] = new, y * n + x
                            buckets.setdefault(new, deque()).append((u, v))
                            top = max(top, new)
            at += 1
        best[:], back[:] = np.array(dist, np.float32), np.array(prev, np.int32)
        return best, back

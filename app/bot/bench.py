from collections import namedtuple

import numpy as np

from .words import Words, fold

Unit = namedtuple("Unit", "spot front back stars mark face")          # mark：2 橘色、1 藍色、0 沒有；face：拿來比對是不是同一個人
Seat = namedtuple("Seat", "side spot unit")                           # side："前" 或 "後"；unit 是 None 表示空的
Item = namedtuple("Item", "spot grand")                               # grand：進階裝備，外框是金色的
OPEN = Words("開啟")
SAME = .70                 # 候補和場上同一個人的頭像至少 .74，不同的人最高 .66
TWIN = .90                 # 都在候補席上，同一個人幾乎一模一樣
LIGHT = np.array((.299, .587, .114))


def mark(view, x, y):
    """圓形的攻略記號：2 橘色、1 藍色、0 沒有。外圈是深色的底，中間是書的圖案。頭像本身很藍的角色外圈不會是深的。"""
    u, r = view.layout.unit, 13.4
    side = int(round(r * u))
    part = view.crop((x - side, y - side, x + side + 1, y + side + 1))
    if part.ndim != 3 or part.shape[0] < 2 * side or part.shape[1] < 2 * side:
        return 0
    part = part.astype("int16")
    ys, xs = np.mgrid[:part.shape[0], :part.shape[1]]
    far = np.hypot(ys - side, xs - side) / u
    red, green, blue = part[..., 0], part[..., 1], part[..., 2]
    core, ring = far <= 8.5, (far > 8.5) & (far <= 13)
    if (part.max(2) < 95)[ring].mean() < .35:
        return 0
    if ((red > 170) & (green > 70) & (green < 190) & (blue < 110) & (red - blue > 90))[core].mean() > .15:
        return 2
    azure = (blue > 120) & (blue - red > 60)
    return int(azure[core].mean() > .4 and azure[ring].mean() < .45)


def _lit(view, x, y):
    u = view.layout.unit
    part = view.crop((x - 2 * u, y - 2 * u, x + 3 * u, y + 3 * u))
    return part.size > 0 and float((part @ LIGHT).mean()) > 170


def _stars(view, x, y):
    """下面那一排有幾顆星。一顆、兩顆、三顆的寬度大約是 9、20、33。"""
    u = view.layout.unit
    part = view.crop((x - 36 * u, y - 10 * u, x + 37 * u, y + 9 * u)).astype("int16")
    if part.ndim != 3 or not part.size:
        return 0
    red, blue = part[..., 0], part[..., 2]
    cols = np.flatnonzero(((red > 215) & (part[..., 1] > 170) & (blue < 190) & (red - blue > 40)).sum(0) >= max(1, round(2 * u)))
    return 0 if not len(cols) else 1 + (cols[-1] - cols[0] > 13.5 * u) + (cols[-1] - cols[0] > 27 * u)


def face(view, x, y):
    """頭像縮成 10×10，減掉平均亮度，兩張相乘就是像不像。"""
    h = round(25 * view.layout.unit)
    part = view.image[max(0, int(y) - h):int(y) + h, max(0, int(x) - h):int(x) + h]
    if part.shape[:2] != (2 * h, 2 * h):
        return None
    step = 2 * h // 10
    part = part[:10 * step, :10 * step].astype("float32").reshape(10, step, 10, step, 3).mean((1, 3)).reshape(-1, 3)
    part -= part.mean(0)
    return part.ravel() / (float(np.linalg.norm(part)) + 1e-6)


def alike(a, b):
    return float(a @ b) if a is not None and b is not None else 0.


def bench(view):
    """候補席九格：None 是空的，"箱" 是還沒打開的武裝箱，"?" 是有東西但看不清楚，其他是 Unit。"""
    lay, u, row = view.layout, view.layout.unit, []
    for i in range(9):
        x, y = lay._x("C", 206 + 104 * i), 596 * u
        card = view.crop((x - 30 * u, y - 30 * u, x + 30 * u, y + 30 * u))
        if not card.size or card.mean(2).std() < 20:
            row.append(None)
            continue
        if any(OPEN.match(fold(t.text)) and abs(t.x - x) < 40 * u and t.y > y for t in view.texts):
            row.append("箱")
            continue
        front, back, stars = _lit(view, x + 32 * u, 556 * u), _lit(view, x + 32 * u, 566 * u), _stars(view, x, 631 * u)
        if not (front or back) or not stars:
            row.append("?")
            continue
        row.append(Unit((x, y), front, back, stars, mark(view, x - 30 * u, 559 * u), face(view, x, y)))
    return row


def seats(view):
    """棋盤上的十格：前台四格、後台六格。有一格看不清楚就回傳 None。"""
    lay, u, out = view.layout, view.layout.unit, []
    for side, n, y, step in (("前", 4, 266, 101), ("後", 6, 450, 103)):
        for i in range(n):
            x = lay._x("C", 640 + (i - (n - 1) / 2) * step)
            part = view.crop((x - 30 * u, y * u - 30 * u, x + 30 * u, y * u + 30 * u))
            if not part.size:
                return None
            contrast = part.mean(2).std()
            if contrast > 25 and (part.min(2) > 115).mean() > .08:
                out.append(Seat(side, (x, y * u), Unit((x, y * u), side == "前", side == "後", _stars(view, x, (y + 30) * u), 0,
                                                       face(view, x, (y - 4) * u))))
            elif contrast < 11 and 35 < part.mean() < 95 and part[:, :, 2].mean() > part[:, :, 0].mean() + 25:
                out.append(Seat(side, (x, y * u), None))
            else:
                out.append(Seat(side, (x, y * u), "?"))
    return out


def items(view):
    """棋盤右邊的裝備格子，照先右後左、先上後下的順序。最上面那一排是消耗品，不算。商店開著的時候會被蓋住，不要問。
    有東西的格子外面有一圈框：簡易的灰色，進階的金色。沒有東西的地方是布幕和天空，綠色的成分很低。"""
    lay, u, out = view.layout, view.layout.unit, []
    for y in (209, 273, 337, 401):
        for x in (1218, 1152, 1086, 1020):
            cx, cy = int(round(lay._x("R", x))), int(round(y * u))
            best, tint = 0, None
            for r in {int(round(v * u)) for v in (28, 29, 30, 31)}:
                box = view.image[cy - r:cy + r + 1, cx - r:cx + r + 1]
                if box.shape[:2] != (2 * r + 1, 2 * r + 1):
                    continue
                low = min(float(np.percentile(line[:, 1], 20)) for line in (box[0], box[-1], box[:, 0], box[:, -1]))
                if low > best:
                    best, tint = low, box[:, 0].mean(0)
            if best > 60:
                out.append(Item((cx, cy), bool(tint[0] - tint[2] > 30)))
    return out


def worn(view, seat):
    """這個人身上有幾件裝備：卡片下面一排小圖，一件寬 28。棋盤是紫色的，綠色的成分不到 60。"""
    u, (x, y) = view.layout.unit, seat.spot
    line = view.crop((x - 50 * u, y + 55 * u, x + 50 * u, y + 57 * u)).astype("int16")
    if line.ndim != 3 or not line.size:
        return 0
    cols = np.flatnonzero(((line[..., 1] > 75) | (line[..., 0] > line[..., 2])).mean(0) > .5)
    return int(round((cols[-1] - cols[0] + 1) / u / 29)) if len(cols) else 0


def recipes(view, title):
    """簡易裝備的「可合成清單」裡，現在就能合的那幾列（外面有一圈白框）的中心。title 是那五個字。"""
    u, out = view.layout.unit, []
    for k in range(5):
        y = title.y + (53 + 67 * k) * u
        side = view.crop((title.x - 163 * u, y - 18 * u, title.x - 157 * u, y + 18 * u))
        if side.size and float((side @ LIGHT).mean(0).max()) > 190:
            out.append((title.x, y))
    return out


# ---- 要怎麼用這些人 ----

def _twins(unit, seats, row, skip=None):
    """場上和候補席還有幾個同一個人：(場上, 候補)。"""
    on = sum(isinstance(seat.unit, Unit) and alike(unit.face, seat.unit.face) >= SAME for seat in seats)
    return on, sum(isinstance(other, Unit) and i != skip and alike(unit.face, other.face) >= TWIN for i, other in enumerate(row))


def pick(row, seats, tried=()):
    """下一個上場的人和要站的格子：(候補第幾格, 起點, 終點)，沒有回傳 None。
    先挑攻略裡的、星星多的；場上已經有同一個人的留到最後。只能站前台或後台的，照卡片右上角的方塊。"""
    empty = {side: [seat.spot for seat in seats if seat.side == side and seat.unit is None] for side in ("前", "後")}
    ways = []
    for i, unit in enumerate(row):
        if i in tried or not isinstance(unit, Unit):
            continue
        side = "前" if unit.front and empty["前"] else "後" if unit.back and empty["後"] else ""
        if side:
            rank = not _twins(unit, seats, row, i)[0], unit.mark, unit.stars, unit.front, -i
            ways.append((rank, (i, unit.spot, empty[side][0])))
    return max(ways, key=lambda way: way[0])[1] if ways else None


def extra(row, seats, guided=False):
    """候補席滿了可以先賣掉哪一格：一顆星、沒有攻略記號、場上和候補都沒有第二個同一個人。沒有這種人回傳 None。
    guided：已經照攻略買人了，沒有記號的就算成對也可以賣，留位置給攻略裡的人。"""
    ways = [(_twins(unit, seats, row, i), i) for i, unit in enumerate(row) if isinstance(unit, Unit) and unit.stars == 1 and not unit.mark]
    return next((i for (on, beside), i in ways if not on and not beside), next((i for (on, _), i in ways if guided and not on), None))


def better(row, seats, known):
    """場上滿了，候補有明顯更好的人：(候補第幾格, 起點, 要換下來的那一格)。
    known：看過的 (頭像, 記號)，場上的卡片不會顯示記號，要靠以前在候補席上看到的。認不出來的人不換。"""
    def value(stars, sign):
        return 2 * sign + 1.5 * (max(1, stars) - 1)

    on = []
    for seat in seats:
        if isinstance(seat.unit, Unit) and seat.unit.stars:
            like, sign = max(((alike(seat.unit.face, face), sign) for face, sign in known), key=lambda a: a[0], default=(0, 0))
            if like >= SAME:
                on.append((value(seat.unit.stars, sign), seat))
    best = None
    for i, unit in enumerate(row):
        if not isinstance(unit, Unit) or _twins(unit, seats, row, i)[0]:
            continue
        worst = min(((v, seat) for v, seat in on if (unit.front if seat.side == "前" else unit.back)), key=lambda a: a[0], default=None)
        gain = value(unit.stars, unit.mark) - worst[0] if worst else 0
        if gain >= 1.5 and (best is None or gain > best[0]):
            best = gain, i, unit.spot, worst[1]
    return best and best[1:]

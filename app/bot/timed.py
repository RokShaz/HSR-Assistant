"""限時機關。用最新畫面決定一次短按或放手，不預排一串手勢。"""
import math

import numpy as np

from . import words as W
from .words import fold


def button(view, labels):
    hits = [t for t in view.texts if t.score >= .82 and fold(t.text) in labels
            and (t.x > .62*view.w or t.y > .68*view.h)]
    if len(hits) == 1:
        return hits[0]


def runs(bits):
    changes = np.diff(np.r_[0, bits.astype(np.int8), 0])
    return list(zip(np.flatnonzero(changes == 1), np.flatnonzero(changes == -1)))


def green_zone(image):
    """長條的綠色區域和白色游標，傳回歸一化的起點、終點和游標。"""
    h, w = image.shape[:2]
    left, top = int(.16*w), int(.12*h)
    r, g, b = image[top:int(.89*h):2, left:w-left:2].astype(np.int16).transpose(2, 0, 1)
    green = (g > 135) & (g > r+35) & (g > b+16)
    white = (r > 207) & (g > 207) & (b > 200)
    candidates = []
    for a, z in runs(green.sum(axis=1) > w*.012):
        if not .004*h <= 2*(z-a) <= .045*h:
            continue
        columns = np.flatnonzero(green[a:z].mean(axis=0) >= .65)
        if not len(columns):
            continue
        lo, hi = columns[0], columns[-1]+1
        if len(columns) < (hi-lo)*.72 or not .016*w < hi-lo < .16*w:
            continue
        pad = max(1, (z-a)//4)
        bars = runs(white[max(0, a-pad):z+pad].mean(axis=0) > .75)
        for x, y in bars:
            if 1 <= y-x <= .008*w and lo-.15*w < x < hi+.15*w:
                candidates.append(tuple(float((left+2*c)/w) for c in (lo, hi, (x+y)/2)))
    if len(candidates) == 1:
        return candidates[0]


def thief(view, old):
    """綠區第一次到達時放開，下一幀才續按。"""
    words = view.joined()
    if any(t in words for t in ("挣扎", "松开", "放开")):
        return 0, None
    zone = gauge(view.image)
    if zone is None:
        return None, None
    return duration(zone, old)


def duration(zone, old):
    lo, hi, cursor = zone[:3]
    if old and zone[3:] != old[3:]:
        return None, None
    inside = lo <= cursor <= hi
    if old and (old[2] < lo and cursor > hi or old[2] > hi and cursor < lo):
        return 0, zone
    if inside and not (old and old[0] <= old[2] <= old[1]):
        return 0, zone
    speed = abs(cursor-old[2]) if old else 0
    distance = min(abs(cursor-lo), abs(cursor-hi))
    if inside:
        return .24, zone
    toward = old and (cursor - old[2]) * ((lo + hi)/2 - cursor) > 0
    if toward and speed > .003:
        return min(.32, max(.06, .16 * distance / speed)), zone
    return (.14 if distance < max(.025, 1.6*speed) else .32), zone


def gauge(image):
    horizontal = green_zone(image)
    if horizontal:
        return (*horizontal, 0)
    vertical = green_zone(image.transpose(1, 0, 2))
    if vertical:
        return (*vertical, 1)


def chase(body, first, control, done):
    """首次 OCR 後只比對固定區域。每次手勢有期限，截圖卡住也不會一直按。"""
    from .feedback import same_place

    pauses = body.pauses
    old = gauge(first.image)
    if old is None or any(t in first.joined() for t in ("挣扎", "松开", "放开")):
        return False
    anchors = [t for t in first.texts if t.y < first.h*.14 and t.score >= .86 and not any(c.isdigit() for c in t.text)]
    sample = first.image[::8, ::8].astype(np.int16)
    try:
        for _ in range(40):
            body.run.check()
            frame = body.look()
            if body.pauses != pauses or first.image.shape != frame.image.shape:
                return False
            zone = gauge(frame.image)
            if zone is None:
                return bool(done(frame))
            diff = np.abs(frame.image[::8, ::8] - sample).max(2)
            if ((diff > 48).mean() > .12 or not same_place(first, frame, control)
                    or any(not same_place(first, frame, t) for t in anchors)
                    or abs(old[0]-zone[0]) > .06 or abs(old[1]-zone[1]) > .06):
                return False
            seconds, old = duration(zone, old)
            if seconds is None:
                return False
            if seconds == 0:
                body.hands.release()
                continue
            body.run.check()
            x, y = control.x, control.y
            if not body.drag(x, y, x+1, y, seconds, hold=False):
                return False
        return False
    finally:
        body.hands.release()



def janus(data, w, h):
    """棋盤按住時轉動，放開時反轉。讓開口在石球的重力落線上。"""
    ball, pivot, gate = (data[k] for k in ("ball", "pivot", "gate"))
    for x, y in (ball, pivot, gate):
        if not (type(x) is int and type(y) is int and .1*w < x < .9*w and .1*h < y < .9*h):
            return None
    if type(data["clockwise"]) is not bool or type(data["remaining"]) is not int:
        return None
    if not 0 <= data["remaining"] <= 100 or data["remaining"] < 5:
        return 0
    # 螢幕 y 向下，正角為順時針。用小角度試算，避開把開口轉到球上方的方向。
    def loss(a):
        dx, dy = gate[0]-pivot[0], gate[1]-pivot[1]
        x = pivot[0] + dx*math.cos(a) - dy*math.sin(a)
        y = pivot[1] + dx*math.sin(a) + dy*math.cos(a)
        if "wall" in data and type(data["wall"]) is int and 0 < data["wall"] < h:
            return math.hypot(ball[0]-x, data["wall"]-y)
        return abs(ball[0]-x) + 2*max(0, ball[1]-y)
    if loss(0) < h*.017:
        return 0
    sign = 1 if data["clockwise"] else -1
    if loss(sign*.12) >= loss(-sign*.12):
        return 0
    return min(.65, max(.14, 1.8*loss(0)/h))


def pulse(body, view, control, seconds):
    if seconds is None or not control:
        return False
    if seconds <= 0:
        body.hands.release()
        body.sleep(.14)
        return True
    x, y = control.x, control.y
    return body.drag(x, y, x+1, y, seconds, hold=False, on=view, keep=(control,))


def allowed(view):
    if view.dark or view.dim or view.fighting or view.options or view.more or view.lesson:
        return False
    whole = view.joined()
    return not (W.payment(view.texts) or W.consent(whole, "") or W.unsafe_confirmation(whole)
                or W.event_cost(whole, view.texts) or W.asks_to_pay("".join(t.text for t in view.texts))
                or any(s in whole for s in ("确认", "确定", "取消", "出售", "支付", "卸下", "购买", "消耗", "退出", "重置")))


def track(before, after, xy, width, height):
    """跟蹤局部高對比記號。相似位置超過一處時拒絕，避免跟到下一個孔。"""
    h, w = before.shape[:2]
    if before.shape != after.shape:
        return None
    x, y = round(xy[0]*w/width), round(xy[1]*h/height)
    radius, reach = max(5, h//72), max(20, h//10)
    if min(x, w-x, y, h-y) <= radius+reach:
        return None
    stride = max(1, radius//4)
    a = before[y-radius:y+radius:stride, x-radius:x+radius:stride].astype(np.int16)
    if a.std(axis=(0, 1)).max() < 22:
        return None
    offsets = np.arange(-reach, reach+1, stride)
    offsets -= offsets[len(offsets)//2]
    delta = np.arange(-radius, radius, stride)
    rows = y + offsets[:, None] + delta
    cols = x + offsets[:, None] + delta
    region = after[rows[:, None, :, None], cols[None, :, None, :]]
    errors = np.abs(region.astype(np.int16) - a).mean(axis=(2, 3, 4))
    i, j = np.unravel_index(errors.argmin(), errors.shape)
    best = errors[i, j]
    errors[(offsets[:, None]-offsets[i])**2 + (offsets[None, :]-offsets[j])**2 <= radius**2] = 256
    if best > 32 or errors.min() < best+8:
        return None
    return [round((x+int(offsets[j]))*width/w), round((y+int(offsets[i]))*height/h)]


def follow(before, after, data, w, h):
    """兩次讀圖之間用畫面追蹤石球和缺口，缺口距軸心的半徑應保持不變。"""
    ball = track(before, after, data["ball"], w, h)
    gate = track(before, after, data["gate"], w, h)
    if ball is None or gate is None:
        return None
    if abs(math.dist(gate, data["pivot"]) - math.dist(data["gate"], data["pivot"])) > h*.025:
        return None
    if ball[1] > gate[1]+h*.02:
        return None
    return dict(data, ball=ball, gate=gate)


def gold_ring(view, point, w, h):
    """寶珠只允許點選中央視野內可核對的金色圓環，排除實心按鈕、文字和畫面邊緣。"""
    x, y = point
    if not (type(x) is int and type(y) is int and .12*w < x < .88*w and .18*h < y < .82*h):
        return None
    x, y = round(x*view.w/w), round(y*view.h/h)
    if any(t.x1 <= x <= t.x2 and t.y1 <= y <= t.y2 for t in view.texts):
        return None
    angles = np.arange(32) * (math.pi/16)
    radii = np.arange(4, 43)[:, None] * view.h/720
    xx = x + np.rint(radii*np.cos(angles)).astype(int)
    yy = y + np.rint(radii*np.sin(angles)).astype(int)
    r, g, b = view.image[yy, xx].astype(np.int16).transpose(2, 0, 1)
    gold = (r > 170) & (g > 115) & (r > b+66) & (g > b+35)
    for i in range(5, len(radii)-6):
        coverage = gold[i-2:i+3].any(0)
        if (coverage.sum() >= 28 and gold[:i-2].mean() < .45
                and gold[i+4:i+7].mean() < .45):
            return x, y

def maze(view, labels=None):
    """同心的金色缺口圓軌。先檢查方向與餘量，再用半徑及角度投票找出口。"""
    import re

    if labels is None:
        labels = [t.text for t in view.texts if t.score >= .88]
    levels = [int(n) for s in labels for n in re.findall(r"(?<!\d)(\d{1,3})\s*[%％]", s)]
    turns = [fold(t) for t in labels if "時針" in t or "时针" in t]
    if len(levels) != 1 or len(turns) != 1 or levels[0] > 100:
        return None
    if turns[0] not in {fold(x) for x in ("順時針", "逆時針", "順時針旋轉", "逆時針旋轉")}:
        return None
    h, w = view.image.shape[:2]
    x0, y0 = w//5, h//8
    r, g, b = view.image[y0:h-y0:2, x0:w-x0:2].astype(np.int16).transpose(2, 0, 1)
    yy, xx = np.nonzero((r > 180) & (g > 120) & (r > b+70) & (g > b+38))
    if not 100 <= len(xx) <= h*w*.02:
        return None
    x, y = x0 + 2*xx, y0 + 2*yy
    cx, cy = int((x.min()+x.max())//2), int((y.min()+y.max())//2)
    dist = np.hypot(x-cx, y-cy)
    # Group concentric arcs by occupied radial bins. Require a clear separation
    # between tracks so glow around a single stroke cannot create another floor.
    histogram = np.bincount(np.rint(dist).astype(int))
    bands = runs(histogram >= 3)
    if not 1 <= len(bands) <= 8:
        return None
    rings = []
    for start, end in bands:
        if (end-start < 2 or end-start > .035*h or start < .055*h or end > .37*h
                or rings and start - rings[-1][0] < .028*h):
            return None
        on = (dist >= start-.5) & (dist < end-.5)
        radius = float(np.median(dist[on]))
        bins = np.floor((np.arctan2(y[on]-cy, x[on]-cx) % math.tau)*96/math.tau).astype(int)
        gap = np.bincount(bins, minlength=96) == 0
        gaps = [(a, z) for a, z in runs(np.tile(gap, 2)) if 0 < a <= 96]
        if not 1 <= len(gaps) <= 4 or any(not 3 <= z-a <= 14 for a, z in gaps):
            return None
        angles = [float(a+z)*math.pi/96 for a, z in gaps]
        rings.append((radius, angles))
    radius = rings[-1][0]
    iy, ix = np.nonzero((r > 215) & (g > 215) & (b > 215))
    x, y = x0 + 2*ix, y0 + 2*iy
    mask = np.hypot(x-cx, y-cy) < radius
    x, y = x[mask], y[mask]
    if len(x) < 10:
        return None
    dx, dy = np.ptp(x)+2, np.ptp(y)+2
    if not (.012*h <= dx <= .07*h and .8 < dx/dy < 1.25 and .60 < len(x)*4/(dx*dy) < .92):
        return None
    ball = [round(x.mean()), round(y.mean())]
    # Pick the first wall intersecting the downward ray, including an inner
    # circle when the ball is above it. Recompute on each new frame.
    crossings = []
    for index, (rad, angles) in enumerate(rings):
        delta = rad**2-(ball[0]-cx)**2
        if delta <= 0:
            continue
        for side in (-1, 1):
            wall = cy + side * math.sqrt(delta)
            if wall >= ball[1]-2:
                crossings.append((wall, index, side))
    if not crossings:
        return None
    wall, layer, _ = min(crossings)
    rad, angles = rings[layer]
    options = [[round(cx+rad*math.cos(a)), round(cy+rad*math.sin(a))] for a in angles]
    target = (ball[0], wall)
    gate = min(options, key=lambda pt: math.dist(pt, target))
    return dict(ball=ball, pivot=[cx, cy], gate=gate, remaining=levels[0],
                layer=layer, radii=[round(r) for r, _ in rings], wall=round(target[1]),
                clockwise=turns[0].startswith(fold("順")))


def spin(body, first, control, initial, done):
    """以同一回合的方向、餘量及按鈕作定位。只重讀有變化的數字區。"""
    from .feedback import same_place

    fixed = [control] + [t for t in first.texts if "時針" in t.text or "时针" in t.text
                         or (t.y < first.h*.14 and "迷津" in t.text)]
    level = next(t for t in first.texts if t.score >= .88 and any(c in t.text for c in "%％"))
    pauses, old, idle = body.pauses, initial, 0
    try:
        for _ in range(40):
            body.run.check()
            now = body.look()
            if body.pauses != pauses or now.image.shape != first.image.shape:
                return False
            if not all(same_place(first, now, t) for t in fixed):
                return bool(done(now))
            labels = [t.text for t in fixed]
            if same_place(first, now, level):
                labels.append(level.text)
            elif now.reader is not None:
                text, score = now.reader.line(now.crop((level.x1, level.y1, level.x2, level.y2)))
                if score < .88:
                    return False
                labels.append(text)
            else:
                return False
            current = maze(now, labels)
            if not current:
                return bool(done(now))
            if (math.dist(current["pivot"], old["pivot"]) > .015*now.h
                    or current["remaining"] > old["remaining"] + 2
                    or len(current["radii"]) != len(old["radii"])
                    or any(abs(a-b) > now.h*.018 for a, b in zip(current["radii"], old["radii"]))):
                return False
            seconds = janus(current, now.w, now.h)
            if seconds is None:
                return False
            idle = idle+1 if current == old else 0
            if idle >= 3:
                return False
            old = current
            if not seconds:
                body.hands.release()
                continue
            body.run.check()
            x, y = control.x, control.y
            if not body.drag(x, y, x+1, y, min(seconds, .28), hold=False):
                return False
        return False
    finally:
        body.hands.release()


def trail_grid(image):
    """正視、深色分隔線的規則方格。格距與每格內部顏色都必須相符。"""
    h, w = image.shape[:2]
    step = max(1, h//360)
    r, g, b = image[::step, ::step].astype(np.int16).transpose(2, 0, 1)
    gray = (np.abs(r-g) < 16) & (np.abs(g-b) < 16)
    values = np.zeros_like(r)
    values[gray & (g >= 185)] = 1
    values[gray & (g >= 25) & (g <= 80)] = 2
    values[(g > 145) & (g > r+75) & (g > b+65)] = 3
    values[(r > 155) & (r > g+75) & (r > b+65)] = 4
    # Infer pitch from regular separators. Ignore thin UI labels.
    minimum = max(8, h//(step*28))
    spans = []
    for axis in (0, 1):
        edges = [(int(a), int(z)) for a, z in runs((values > 0).sum(axis) >= minimum*1.6)
                 if z-a >= minimum]
        if not 2 <= len(edges) <= 16:
            return None
        widths = np.array([z-a for a, z in edges])
        pitch = np.diff([a for a, z in edges])
        if (np.ptp(widths) > widths.mean()*.08 or np.ptp(pitch) > pitch.mean()*.08
                or not .75 < widths.mean()/pitch.mean() < .995):
            return None
        spans.append(edges)
    xs, ys = spans
    if not .87 < (xs[0][1]-xs[0][0])/(ys[0][1]-ys[0][0]) < 1.15:
        return None
    rows = []
    for top, bottom in ys:
        row = ""
        for left, right in xs:
            block = values[top:bottom, left:right]
            counts = np.bincount(block.ravel())
            code = int(counts.argmax())
            if not code or counts[code] < block.size*.91:
                return None
            row += " .#SE"[code]
        rows.append(row)
    if any("".join(rows).count(t) != 1 for t in "SE"):
        return None
    return dict(rows=rows, box=[xs[0][0]*step, ys[0][0]*step,
                                min(w, xs[-1][1]*step), min(h, ys[-1][1]*step)])

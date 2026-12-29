"""磁流解閥的保守子集：紅白亮芯、直線支路、每個出口都有鄰居。"""
from math import atan2, cos, dist, pi, sin

import numpy as np

from .puzzles import blocked

TURN = pi / 3


def rotate(mask, n):
    return ((mask << n) | (mask >> (6 - n))) & 63


def wiring(points):
    """以最近兩芯的距離及夾角推回六角格。不接受偏離格線的雜點。"""
    pitch, a, b = min((dist(a, b), a, b) for i, a in enumerate(points) for b in points[i+1:])
    phase = (atan2(a[1] - b[1], b[0] - a[0]) + TURN/4) % TURN - TURN/4
    nodes = [{} for _ in points]
    for i, (x, y) in enumerate(points):
        for j, (u, v) in enumerate(points):
            if i == j or dist((x, y), (u, v)) > pitch * 1.35:
                continue
            d = round((atan2(y - v, u - x) - phase) / TURN) % 6
            angle = phase + d * TURN
            if d in nodes[i] or dist((u, v), (x + pitch*cos(angle), y - pitch*sin(angle))) > pitch * .09:
                return None
            nodes[i][d] = j
        if not nodes[i]:
            return None
    return pitch, phase, nodes


def plan(nodes, masks, fixed):
    """由外圍開始排除懸空管道與不相接的管道，再檢查整張圖連通。"""
    order = sorted(range(len(nodes)), key=lambda i: (i not in fixed, len(nodes[i])))
    chosen = {}
    turns = [0] * len(nodes)
    remaining = 12000

    def search(k):
        nonlocal remaining
        remaining -= 1
        if remaining < 0:
            return False
        if k == len(order):
            reach = {0}
            todo = [0]
            while todo:
                i = todo.pop()
                for d, j in nodes[i].items():
                    if chosen[i] & (1 << d) and j not in reach:
                        reach.add(j)
                        todo.append(j)
            return len(reach) == len(nodes)
        i = order[k]
        allowed = sum(1 << d for d in nodes[i])
        seen = set()
        for n in range(1 if i in fixed else 6):
            mask = rotate(masks[i], n)
            if mask & ~allowed or mask in seen:
                continue
            seen.add(mask)
            if any(j in chosen and (mask >> d & 1) != (chosen[j] >> ((d+3) % 6) & 1)
                   for d, j in nodes[i].items()):
                continue
            chosen[i], turns[i] = mask, n
            if search(k+1):
                return True
            del chosen[i]
        return False

    return turns if search(0) else None


def read(view):
    if blocked(view) or not any(key in view.title() for key in ("磁流解阀", "磁流解阈")):
        return None
    # 取樣密度與高度成比例，限制在中央盤面；找直徑約 16 像素以上的實心亮點。
    h, w = view.h, view.w
    step = max(1, round(h / 240))
    left, top = max(0, w//2 - int(h*.62)), int(.12*h)
    patch = view.image[top:h-top:step, left:w-left:step].astype(np.int16)
    r, g, b = patch.transpose(2, 0, 1)
    red = (r > 185) & (r > g + 75) & (r > b + 65)
    white = (r > 200) & (g > 200) & (b > 200)
    points, fixed = [], set()
    for mask, locked in ((red, True), (white, False)):
        counts = np.lib.stride_tricks.sliding_window_view(mask, (5, 5)).sum(axis=(-2, -1))
        ys, xs = np.where(counts >= 23)
        while len(xs):
            if len(points) >= 14:
                return None
            near = (xs-xs[0])**2 + (ys-ys[0])**2 <= 10**2
            if locked:
                fixed.add(len(points))
            points.append((round(left + (xs[near].mean()+2)*step), round(top + (ys[near].mean()+2)*step)))
            xs, ys = xs[~near], ys[~near]
    if not fixed or len(points) < 3 or len(points) == len(fixed):
        return None
    grid = wiring(points)
    if not grid or not .09*h < grid[0] < .31*h:
        return None
    pitch, phase, nodes = grid
    masks = []
    for x, y in points:
        mask = 0
        for d in range(6):
            a = phase + d * TURN
            t = np.linspace(.21, .43, 13) * pitch
            xx, yy = np.rint(x+t*cos(a)).astype(int), np.rint(y-t*sin(a)).astype(int)
            if xx.min() < 0 or xx.max() >= w or yy.min() < 0 or yy.max() >= h:
                return None
            lit = (view.image[yy, xx].max(axis=1) >= 148).sum()
            if 3 <= lit < 10:
                return None
            if lit >= 10:
                mask |= 1 << d
        if not mask:
            return None
        masks.append(mask)
    return points, nodes, masks, fixed


def same(expected, actual):
    return (actual is not None and expected[1:] == actual[1:]
            and all(dist(a, b) <= 3 for a, b in zip(expected[0], actual[0])))


def solve(body, view):
    board = read(view)
    if not board:
        return
    points, nodes, masks, fixed = board
    turns = plan(nodes, masks, fixed)
    if not turns or sum(turns) > 36:
        return
    for i, count in enumerate(turns):
        for _ in range(count):
            body.run.check()
            fresh = body.look(.3)
            if not same(board, read(fresh)):
                return
            if not body.tap(points[i], strict=True, on=fresh):
                return
            masks[i] = rotate(masks[i], 1)
            if not same(board, read(body.look(.85))):
                return

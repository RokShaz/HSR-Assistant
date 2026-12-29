from collections import namedtuple

import numpy as np

Coach = namedtuple("Coach", "spot box talk")      # spot：要按哪裡；box：亮著的那一塊；talk：只有說明、點一下就好
DARK = 90                  # 每個點最亮的顏色平均多少：教學 42～81，一般的頁面和戰鬥 98 以上


def read(image, unit):
    """不是教學就回傳 None。"""
    if image[::8, ::8].max(2).mean() >= DARK:
        return None
    red, green, blue = (image[..., k].astype("int16") for k in range(3))
    teal = (green > 150) & (blue > 130) & (green - red > 50) & (np.abs(green - blue) < 75)
    bright = teal & (green > 165) & (blue > 140) & (green - red > 55)
    if box := _frame(bright, unit):
        return Coach(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), box, False)
    if box := _bubble(teal, unit):
        return Coach(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), box, True)
    return None


def _spans(line, gap):
    """一條線上連在一起的幾段：[(頭, 尾, 裡面有幾個點)]。"""
    at = np.flatnonzero(line)
    cut = np.flatnonzero(np.diff(at) > gap)
    return [(int(at[a]), int(at[b]), b - a + 1) for a, b in zip(np.r_[0, cut + 1], np.r_[cut, len(at) - 1])]


def _bars(mask, least, u):
    """框的一邊：[第一條, 最後一條, 頭, 尾, 幾條]。太厚的是整塊青綠色的圖，不是框。"""
    found = []
    for k in np.flatnonzero(mask.sum(1) >= least):
        for a, b, n in _spans(mask[k], 6 * u):
            if b - a < least or n < .9 * (b - a):
                continue
            same = next((o for o in found if k - o[1] <= 10 * u and abs(a - o[2]) <= 10 * u and abs(b - o[3]) <= 10 * u), None)
            if same:
                same[1], same[2], same[3], same[4] = int(k), min(same[2], a), max(same[3], b), same[4] + 1
            else:
                found.append([int(k), int(k), a, b, 1])
    return [o for o in found if 3 * u <= o[4] <= 13 * u and o[1] - o[0] <= 18 * u]


def _frame(mask, u):
    if not 900 * u * u < mask.sum() < 26000 * u * u:
        return None
    sides = _bars(mask.T, 32 * u, u)
    if len(sides) < 2:
        return None
    flats, best = _bars(mask, 44 * u, u), None
    for left in sides:
        for right in sides:
            top, bottom = max(left[2], right[2]), min(left[3], right[3])
            if not 44 * u < right[0] - left[1] < mask.shape[1] * .6 or bottom - top < .8 * max(left[3] - left[2], right[3] - right[2]):
                continue
            edge = [o for o in flats if abs(o[2] - left[0]) <= 24 * u and abs(o[3] - right[1]) <= 24 * u
                    and (abs(o[0] - top) <= 16 * u or abs(o[1] - bottom) <= 16 * u)]
            inner = mask[top + int(14 * u):bottom - int(14 * u), left[1] + int(8 * u):right[0] - int(8 * u)]
            if not edge or not inner.size or inner.mean() > .2:
                continue
            score = left[4] + right[4] + sum(o[4] for o in edge)
            if best is None or score > best[0]:
                best = score, (left[0], top, right[1], bottom)
    return best and best[1]


def _bubble(mask, u):
    """說明的框：上下兩條一樣長的細線。"""
    lines = [(int(k), a, b) for k in np.flatnonzero(mask.sum(1) >= 180 * u) for a, b, n in _spans(mask[k], 24 * u)
             if b - a >= 180 * u and n >= .7 * (b - a)]
    for i, (y, a, b) in enumerate(lines):
        for y2, a2, b2 in lines[i + 1:]:
            if 40 * u < y2 - y < 150 * u and abs(a - a2) < 30 * u and abs(b - b2) < 30 * u:
                return a, y, b, y2
    return None

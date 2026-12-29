"""沒有字的小圖示：用程式畫出形狀，再到畫面上比對。"""
import math
from functools import lru_cache

import numpy as np



def _round(x, y, rx, ry, n=24):
    """橢圓，用多邊形代替。"""
    return tuple((x + rx * math.cos(2 * math.pi * k / n), y + ry * math.sin(2 * math.pi * k / n)) for k in range(n))


# 每個形狀是幾個多邊形（座標 0 到 1）；True 是實心，False 是挖掉
SHAPES = {
    "next": [(((0, .05), (.40, .05), (.5, .32), (.60, .05), (1, .05), (.5, 1)), True)],
    "skip": [(((0, 0), (.13, 0), (.13, 1), (0, 1)), True), (((.22, .16), (1, .5), (.22, .84), (.30, .5)), True)],

    "skip_thin": [(((0, 0), (.064, 0), (.064, 1), (0, 1)), True), (((0, 0), (.064, 0), (.74, .456), (.74, .508), (.70, .508), (0, .096)), True),
                  (((0, 1), (.064, 1), (.74, .544), (.74, .492), (.70, .492), (0, .904)), True),
                  (((.28, .27), (.74, .5), (.28, .73), (.40, .5)), True), (((.94, .06), (1, .06), (1, .94), (.94, .94)), True)],
    "go": [(((.0, .31), (.05, .31), (.05, .62), (.0, .62)), True),
           (((.1, .33), (.47, .33), (.42, 0), (1, .47), (.42, .97), (.47, .62), (.1, .62)), True)],
    "talk": [(((.02, .14), (.95, .14), (.95, .72), (.36, .72), (.12, .95), (.14, .72), (.02, .72)), True),
             (((.13, .34), (.27, .34), (.27, .52), (.13, .52)), False), (((.42, .34), (.56, .34), (.56, .52), (.42, .52)), False),
             (((.71, .34), (.85, .34), (.85, .52), (.71, .52)), False)],
    "leave": [(((0, 0), (.64, 0), (.64, .15), (.15, .15), (.15, .84), (.64, .84), (.64, 1), (0, 1)), True),
              (((.23, .40), (.66, .40), (.66, .20), (1, .5), (.66, .80), (.66, .60), (.23, .60)), True)],
    "pause": [(((0, 0), (.23, 0), (.23, 1), (0, 1)), True), (((.77, 0), (1, 0), (1, 1), (.77, 1)), True)],
    "fast": [(((0, 0), (.055, 0), (.055, 1), (0, 1)), True), (((.47, 0), (.525, 0), (.525, 1), (.47, 1)), True),
             (((.03, .88), (.46, .44), (.50, .52), (.05, .99)), True), (((.15, .12), (.19, .08), (.50, .44), (.46, .52)), True),
             (((.50, .88), (.95, .44), (1, .50), (.52, .99)), True), (((.62, .12), (.66, .08), (1, .46), (.95, .54)), True)],
    "right": [(((0, .0), (.18, .0), (1, .5), (.18, 1), (0, 1), (.80, .5)), True)],
    # 相機的快門：白色圓鈕上一台灰色的相機（比對的時候黑白反過來）
    "shutter": [(((0, .168), (1, .168), (1, 1), (0, 1)), True), (((.34, 0), (.667, 0), (.667, .168), (.34, .168)), True),
                (_round(.502, .58, .233, .305), False), (_round(.502, .58, .144, .19), True)],
    "close": [(((0, .06), (.06, 0), (.36, .30), (.30, .36)), True), (((.94, 0), (1, .06), (.70, .36), (.64, .30)), True),
              (((0, .94), (.30, .64), (.36, .70), (.06, 1)), True), (((.64, .70), (.70, .64), (1, .94), (.94, 1)), True),
              (((.44, .44), (.56, .44), (.56, .56), (.44, .56)), True)],
    # 第二層頁面右上角「回上一頁」的彎箭頭
    "back": [(((0.640, 0.155), (0.763, 0.180), (0.871, 0.253), (0.952, 0.365), (0.995, 0.502), (0.995, 0.648), (0.952, 0.785), (0.871, 0.897), (0.763, 0.970), (0.640, 0.995)), True), (((0.640, 0.265), (0.731, 0.284), (0.810, 0.338), (0.869, 0.420), (0.901, 0.521), (0.901, 0.629), (0.869, 0.730), (0.810, 0.812), (0.731, 0.866), (0.640, 0.885)), False), (((.20, .155), (.65, .155), (.65, .265), (.20, .265)), True),
             (((0, .265), (.27, 0), (.27, .265)), True), (((.20, .885), (.65, .885), (.65, .995), (.20, .995)), True),
             (((.0, .94), (.03, .88), (.09, .88), (.12, .94), (.09, 1), (.03, 1)), True)],
}


def _inside(poly, xs, ys):
    hit = np.zeros(xs.shape, bool)
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if y1 == y2:
            continue
        cross = (ys >= min(y1, y2)) & (ys < max(y1, y2))
        hit ^= cross & (xs < (x2 - x1) * (ys - y1) / (y2 - y1) + x1)
    return hit


@lru_cache(64)
def draw(name, width, height, pad=2):
    """畫成灰階圖（有抗鋸齒），四周留一點底色。"""
    k = 4
    ys, xs = np.mgrid[:height * k, :width * k]
    xs, ys = (xs + .5) / (width * k), (ys + .5) / (height * k)
    big = np.zeros(xs.shape, np.float32)
    for poly, solid in SHAPES[name]:
        big[_inside(tuple(poly), xs, ys)] = 1 if solid else 0
    small = big.reshape(height, k, width, k).mean((1, 3))
    return np.pad(small, pad)


def locate(gray, name, width, height, pad=2):
    """在灰階圖裡找最像的位置，回傳 (相似度 -1 到 1, 中心 x, 中心 y)。"""
    return match(gray, draw(name, int(round(width)), int(round(height)), pad))


def _scores(gray, want):
    """每個位置多像 want（-1 到 1）。用 FFT 算，一個圖示從十幾毫秒變成一毫秒，結果和一格一格比一樣。"""
    gray, want = gray.astype(np.float64), want.astype(np.float64)
    h, w = want.shape
    gh, gw = gray.shape
    gray = gray - gray.mean()                  # 先扣掉平均，數字小一點，算起來比較準
    flat = want - want.mean()
    size = good(gh), good(gw)                  # 只看整個落在圖裡的位置，繞回來的部分用不到
    top = np.fft.irfft2(np.fft.rfft2(gray, size) * np.conj(np.fft.rfft2(flat, size)), size)[:gh - h + 1, :gw - w + 1]
    table = np.zeros((2, gh + 1, gw + 1))
    table[0, 1:, 1:], table[1, 1:, 1:] = gray.cumsum(0).cumsum(1), (gray * gray).cumsum(0).cumsum(1)
    total, square = (t[h:, w:] - t[:-h, w:] - t[h:, :-w] + t[:-h, :-w] for t in table)
    spread = np.maximum(square - total * total / (h * w), 1e-6)
    # 對比太低的地方不算，避免把雜訊當成圖示
    return np.where(spread > 60 * h * w, top / np.sqrt(spread * (flat * flat).sum()), 0)


@lru_cache(512)
def good(n):
    """不小於 n、FFT 算得快的長度：只有 2、3、5 的倍數。"""
    while True:
        m = n
        for p in (2, 3, 5):
            while m % p == 0:
                m //= p
        if m == 1:
            return n
        n += 1


def match(gray, want):
    """最像 want 的地方：(相似度, 中心 x, 中心 y)。want 是要找的小圖（灰階）。"""
    h, w = want.shape
    if gray.shape[0] < h or gray.shape[1] < w:
        return 0.0, 0.0, 0.0
    score = _scores(gray, want)
    y, x = divmod(int(score.argmax()), score.shape[1])
    return float(score[y, x]), x + w / 2, y + h / 2


def spots(gray, want, least=.8, most=12):
    """在一大塊圖裡找出所有像 want 的地方：[(相似度, x, y)]，最像的在前面。"""
    h, w = want.shape
    if gray.shape[0] < h or gray.shape[1] < w:
        return []
    score, found = _scores(gray, want), []
    while len(found) < most:
        y, x = divmod(int(score.argmax()), score.shape[1])
        if score[y, x] < least:
            break
        found.append((float(score[y, x]), x + w / 2, y + h / 2))
        score[max(0, y - h // 2):y + h // 2 + 1, max(0, x - w // 2):x + w // 2 + 1] = 0
    return found

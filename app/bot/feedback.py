"""手機點按前的畫面取樣。只在記憶體比對，不存圖、不呼叫網路。"""
import re

import numpy as np

from .ocr import Text
from .words import asks, fold, near, payment, unsafe_choice

COUNT = re.compile(fold("挑戰次數") + r"([1-6])")
NUMBER = re.compile(r"\d+")
CODE = re.compile(r"(?=.*[a-z])[a-z\d]+")          # 兌換碼這種英文數字混在一起的：0 和 o 本來就會認錯
MOVED = .02, .08           # 一小塊裡有這麼多點不一樣，才算那裡有變：有字的（再認一次那行字就知道，所以嚴一點）、沒有字的
CELL = 12, 24              # 找新冒出來的字要一格一格看（高、寬）：一行小字只佔整個視窗的千分之幾，看整塊的平均看不出來


def count_changed(previous, current):
    """花萼的加號離次數很遠。只在疑似卡住時確認次數，避免把倒數計時當成進展。"""
    def count(view):
        if view.reader is None and "texts" not in view.__dict__:
            return None
        label = "".join(fold(t.text) for t in view.texts if t.score >= .85)
        match = COUNT.search(label)
        return match[1] if match else None

    a = count(previous)
    return a is not None and (b := count(current)) is not None and a != b


class Screen:
    def __init__(self, view, point=None, label=""):
        self.point, self.label = point, label
        self.shape = view.image.shape
        self.cover = view.cover
        self.sample = view.image[::6, ::6].astype(np.int16)

    def changed(self, view):
        """整頁或按鈕附近有明顯變化才重新判斷。浮窗伸縮和移動都不算換頁。"""
        if view.image.shape != self.shape:
            return True
        delta = np.abs(self.sample - view.image[::6, ::6]).max(axis=2) >= 32
        for box in (self.cover, view.cover):
            if box is not None:
                x1, y1, x2, y2 = (int(v // 6) for v in box)
                delta[max(0, y1-1):y2+2, max(0, x1-1):x2+2] = False
        if delta.mean() >= .015:
            return True
        if self.point is None:
            return False
        x, y = (round(v / 6) for v in self.point)
        button = delta[max(0, y-5):y+6, max(0, x-10):x+11]
        return bool(button.size and button.mean() >= .09)

    def same_button(self, other):
        return self.label == other.label and all(abs(a-b) <= 18 for a, b in zip(self.point, other.point))


def _region(view, spot):
    """要比的範圍：一行字就是它的外框，一個位置就是旁邊一小塊。"""
    u = view.layout.unit
    if isinstance(spot, Text):
        box = spot.x1 - 4 * u, spot.y1 - 4 * u, spot.x2 + 4 * u, spot.y2 + 4 * u
    else:
        x, y = view.layout.at(spot) if isinstance(spot, str) else spot
        box = x - 40 * u, y - 24 * u, x + 40 * u, y + 24 * u
    return tuple(int(round(v)) for v in box)


def same_place(before, after, spot):
    """before 上的這行字（或這個位置），在 after 還在原位沒有換掉。只比這一小塊：活動頁的背景一直在動，整張圖一定不一樣。
    這一塊也在動（半透明的底、淡入到一半）就把那一行重認一次，還是同一行字就算沒變。"""
    if before.image.shape != after.image.shape:
        return False
    x1, y1, x2, y2 = _region(before, spot)
    old, new = before.crop((x1, y1, x2, y2)), after.crop((x1, y1, x2, y2))
    if not old.size:
        return False
    seen = np.ones(old.shape[:2], bool)
    for cover in (before.cover, after.cover):              # 自己的小牌子會伸縮，蓋住的地方不比
        if cover is not None:
            a, b, c, d = (int(v) for v in cover)
            top, left = max(0, y1), max(0, x1)
            seen[max(0, b - 3 - top):max(0, d + 3 - top), max(0, a - 3 - left):max(0, c + 3 - left)] = False
    # 要認的字（沒有字就看正中間）整個被小牌子蓋住：看不到就不能說沒變，也不能點在自己的牌子上
    u = before.layout.unit
    edge = int(round(4 * u)) if isinstance(spot, Text) else min(old.shape[:2]) // 2 - 1
    if not seen[edge:seen.shape[0] - edge, edge:seen.shape[1] - edge].any():
        return False
    moved = np.abs(old.astype(np.int16) - new).max(axis=2) >= 32
    words = isinstance(spot, Text)
    if moved[seen].mean() < MOVED[0 if words else 1]:
        return True
    if not words or after.reader is None:
        return False
    text, score = after.reader.line(after.image[max(0, int(spot.y1)):int(np.ceil(spot.y2)), max(0, int(spot.x1)):int(np.ceil(spot.x2))])
    return same_line(spot, Text(text, spot.x1, spot.y1, spot.x2, spot.y2, score))


def _costs(line):
    """這一行提到付錢，或要用掉東西。"""
    folded = fold(line.text)
    return "付费" in folded or unsafe_choice(folded) or payment([line])


def same_line(old, new):
    """同一個地方重認一次，還算不算同一行字。認錯一兩個字沒關係；問句、數字、要不要花錢一個字都不能差——
    「是否領取全部獎勵？」和「是否消耗星瓊領取全部獎勵？」有八成像。"""

    if new.score < min(.85, old.score) - .15:
        return False
    a, b = fold(old.text), fold(new.text)
    if a == b or asks(old.text) or asks(new.text):
        return a == b != ""
    return (near(a, b) >= .75 and (bool(CODE.fullmatch(a)) or NUMBER.findall(a) == NUMBER.findall(b))
            and (_costs(old) or not _costs(new)))


def _stirred(old, new):
    """兩塊圖裡有沒有哪一小格變了。"""
    moved = np.abs(old.astype(np.int16) - new).max(axis=2) >= 32
    moved = np.pad(moved, [(0, -n % c) for n, c in zip(moved.shape, CELL)])
    return bool((moved.reshape(-1, CELL[0], moved.shape[1] // CELL[1], CELL[1]).mean((1, 3)) >= .08).any())


def same_window(before, after, spots):
    """按「確認」之前，問的那句話旁邊有沒有多出原本沒有的字：價錢、數量常常另外寫一行，可能比問句晚淡入。
    spots 是按鈕和一起核對過的字。圖沒有變就不用讀；有一小格變了才把那一塊重讀一次，每一行都要對得起來，一行都不能多。"""
    u, lines = before.layout.unit, [spot for spot in spots if isinstance(spot, Text)]
    x1, y1 = max(0, min(t.x1 for t in lines) - 120 * u), max(0, min(t.y1 for t in lines) - 80 * u)
    x2, y2 = min(before.w, max(t.x2 for t in lines) + 120 * u), min(before.h, max(t.y2 for t in lines) + 12 * u)
    # 費用也可能顯示在視窗上方或右欄，不能只比對原有文字的外框。
    x1 = max(0, min(x1, before.w / 2 - 420 * u))
    x2 = min(before.w, max(x2, before.w / 2 + 420 * u))
    y1 = max(0, min(y1, max(t.y for t in lines) - 300 * u))
    for cover in (before.cover, after.cover):              # 被自己的小牌子蓋住的地方看不到，不能說沒有多出字
        if cover is not None and cover[0] < x2 and cover[2] > x1 and cover[1] < y2 and cover[3] > y1:
            return False
    if not _stirred(before.crop((x1, y1, x2, y2)), after.crop((x1, y1, x2, y2))):
        return True
    if after.reader is None:
        return False

    def inside(texts):
        return [t for t in texts if x1 <= t.x <= x2 and y1 <= t.y <= y2]

    wide = max(0, x1 - 20 * u), max(0, y1 - 20 * u), min(before.w, x2 + 20 * u), min(before.h, y2 + 20 * u)     # 多裁一點，邊上的字才不會只剩半行
    left = inside(before.read(wide))
    for line in inside(after.read(wide)):
        mate = next((t for t in left if abs(t.y - line.y) < 12 * u and t.x1 < line.x2 and line.x1 < t.x2), None)
        if mate is None or not same_line(mate, line):
            return False
        left.remove(mate)
    return not left

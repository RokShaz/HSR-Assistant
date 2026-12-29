"""任務圖示。左上角追蹤中的任務，名稱前面有一個小圖示（主線金色、支線青色）；畫面上的任務標記、目標在畫面外時貼在旁邊的指示、
小地圖上的目標，用的都是同一個。所以程式裡不放任何遊戲圖案：每次從左上角量出它由裡到外每一圈的顏色，再到別的地方找長得一樣的。

真畫面量的（720 高）：三層菱形，亮芯、暗圈、彩色圈，左上角那個從中心到尖端 11；畫面上的是它的 1.1 倍，小地圖上的 1.2 倍。
438 張真的大世界畫面：標記的相似度都在 .80 以上，別的東西最高 .65。小地圖上的 .84 以上，被自己的箭頭蓋到一半時剩 .6 到 .78，別的最高 .51。
"""
from functools import lru_cache

import numpy as np

from .shapes import good

STEPS = np.arange(0, 10.6, .75)           # 每一圈離中心多遠（|x| + |y|）
EDGE = 9.6                                # 再外面是尖端和光芒，主線和支線不一樣，不拿來比
ON_SCREEN, ON_MAP = 1.1, 1.2              # 畫面上、小地圖上的是左上角那個的幾倍大
SURE, MAYBE = .70, .58                    # 畫面上、小地圖上多像才算


@lru_cache(8)
def _probe(n, unit):
    """中心偏一點點時，亮芯、暗圈、彩色圈各在哪些點上：用來找出圖示真正的中心。"""
    g = np.arange(-n, n + 1) / unit
    moves = [(dx, dy) for dy in np.arange(-3, 3.1, .5) for dx in np.arange(-3, 3.1, .5)]
    rows = []
    for dx, dy in moves:
        r = np.abs(g - dy)[:, None] + np.abs(g - dx)[None]
        for near, far in ((0, 2.4), (3.3, 5.0), (6, 9)):
            on = ((r >= near) & (r < far)).ravel()
            rows.append(on / max(1, on.sum()))
    return moves, np.array(rows, np.float32)


def _match(image, art, mask):
    """遮罩裡、三個顏色一起算的相似度，每個位置一個值。"""
    h, w = mask.shape
    rows, columns = image.shape[:2]
    if rows < h or columns < w:
        return np.zeros((1, 1), np.float32)
    size = good(rows), good(columns)
    light = image.astype(np.float64) - 128
    area = float(mask.sum())
    want = art - (art * mask[..., None]).sum((0, 1)) / area
    far = np.conj(np.fft.rfft2(mask, size))
    back = lambda f: np.fft.irfft2(f, size)[:rows - h + 1, :columns - w + 1]
    top, mean = 0, 0
    for c in range(3):
        f = np.fft.rfft2(light[..., c], size)
        top = top + f * np.conj(np.fft.rfft2(want[..., c] * mask, size))
        mean = mean + back(f * far) ** 2 / area
    spread = back(np.fft.rfft2((light * light).sum(2), size) * far) - mean
    score = back(top) / np.sqrt(np.maximum(spread, 1) * (want * want * mask[..., None]).sum())
    score[spread < 300 * area] = 0                   # 幾乎沒有明暗的地方不算，避免把雜訊當成圖示
    return score


class Badge:
    """某一個任務的圖示長什麼樣子。"""

    def __init__(self, rings, at):
        self.rings, self.at = rings, at              # 每一圈的顏色、左上角那個的中心
        self.arts = {}

    @classmethod
    def learn(cls, image, x, y, unit, slack=0):
        """左上角 (x, y) 附近的任務圖示。沒有在追蹤、被別的東西蓋住就是 None。slack：左右再多找幾個像素，
        手機的邊界是照小地圖的箭頭量的，箭頭朝左朝右會差到五個像素。"""
        n, y = int(round(15 * unit)), int(round(y))
        moves, rows = _probe(n, unit)
        top, found = 60, None
        for shift in (0, -slack, slack) if slack else (0,):
            at = int(round(x + shift * unit))
            if not (n <= at < image.shape[1] - n and n <= y < image.shape[0] - n):
                continue
            part = image[y - n:y + n + 1, at - n:at + n + 1].astype(np.float32)
            core, dark, ring = (rows @ part.mean(2).ravel()).reshape(-1, 3).T
            clear = np.minimum(core, ring) - dark
            best = int(clear.argmax())
            tint = rows[3 * best + 2] @ part.reshape(-1, 3)
            if clear[best] >= top and core[best] >= 140 and tint.max() - tint.min() >= 35:
                top, found = clear[best], (at, part, *moves[best])
        if not found:
            return None
        x, part, dx, dy = found
        g = np.arange(-n, n + 1) / unit
        r = np.abs(g - dy)[:, None] + np.abs(g - dx)[None]
        near = np.clip(1 - np.abs(r[..., None] - STEPS) / .9, 0, None)
        total = near.sum((0, 1))
        seen = total > .2                            # 中心剛好在兩個點中間時，最裡面那一圈一個點都沒有
        rings = np.stack([np.interp(STEPS, STEPS[seen], (part[..., c, None] * near).sum((0, 1))[seen] / total[seen]) for c in range(3)], 1)
        return cls(rings, (x + dx * unit, y + dy * unit))

    @property
    def kind(self):
        """主線的彩色圈是金色、支線是青色；看不出來就是 None。"""
        red, _, blue = self.rings[(STEPS >= 6) & (STEPS < 9)].mean(0)
        return "main" if red - blue > 30 else "side" if blue - red > 10 else None

    def art(self, scale):
        """照每一圈的顏色畫出放大 scale 倍的圖示（有抗鋸齒）：(圖, 遮罩)。"""
        key = round(scale, 3)
        if key not in self.arts:
            half, k = int(np.ceil(EDGE * scale)), 4
            n = 2 * half + 1
            g = np.abs((np.arange(n * k) + .5) / k - n / 2)
            r = (g[:, None] + g[None]) / scale
            on = (r < EDGE).astype(np.float64)
            big = np.stack([np.interp(r, STEPS, self.rings[:, c]) for c in range(3)], 2) * on[..., None]
            small = lambda m: m.reshape(n, k, n, k, -1).mean((1, 3))
            mask = small(on)[..., 0]
            self.arts[key] = small(big) / np.maximum(mask, 1e-6)[..., None], mask
        return self.arts[key]

    def find(self, image, box, scale, least=SURE, most=4):
        """在 box 裡找這個圖示：[(相似度, x, y)]，最像的在前面。範圍很大時先縮成一半找，再用原來的大小確認。"""
        x1, y1 = max(0, int(box[0])), max(0, int(box[1]))
        part = image[y1:int(box[3]), x1:int(box[2])]
        if not part.size:
            return []
        if part.shape[0] * part.shape[1] < 260 * 260:
            return [(score, x1 + x, y1 + y) for score, x, y in self._peaks(part, scale, least, most)]
        h, w = part.shape[0] // 2 * 2, part.shape[1] // 2 * 2
        small = part[:h, :w].reshape(h // 2, 2, w // 2, 2, 3).mean((1, 3))
        found, reach = [], self.art(scale)[1].shape[0] // 2 + 4
        for _, x, y in self._peaks(small, scale / 2, least - .2, most + 4):
            left, top = max(0, int(2 * x) - reach), max(0, int(2 * y) - reach)
            near = self._peaks(part[top:int(2 * y) + reach + 2, left:int(2 * x) + reach + 2], scale, least, 1)
            if near and all(abs(near[0][1] + left + x1 - f[1]) + abs(near[0][2] + top + y1 - f[2]) > reach for f in found):
                found.append((near[0][0], near[0][1] + left + x1, near[0][2] + top + y1))
        return sorted(found, reverse=True)[:most]

    def _peaks(self, image, scale, least, most):
        art, mask = self.art(scale)
        score, half, found = _match(image, art, mask), mask.shape[0] // 2, []
        while len(found) < most:
            y, x = divmod(int(score.argmax()), score.shape[1])
            if score[y, x] < least:
                break
            found.append((float(score[y, x]), x + half, y + half))
            score[max(0, y - half):y + half + 1, max(0, x - half):x + half + 1] = 0
        return found

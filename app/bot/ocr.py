"""讀畫面上的字：PP-OCRv5 行動版模型，同時認得繁體與簡體中文。"""
import hashlib
import json
import os
import threading
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

import numpy as np

LONG_SIDE = 960        # 找字時縮到多大，越大越準也越慢
PIXEL, BOX, GROW = .3, .55, 1.5
MEAN = np.array([.485, .456, .406], np.float32) * 255
STD = np.array([.229, .224, .225], np.float32) * 255


@dataclass(frozen=True)
class Text:
    text: str
    x1: float
    y1: float
    x2: float
    y2: float
    score: float = 1.0

    @property
    def x(self):
        return (self.x1 + self.x2) / 2

    @property
    def y(self):
        return (self.y1 + self.y2) / 2

    @property
    def h(self):
        return self.y2 - self.y1


def resize(image, width, height):
    """雙線性縮放；縮小超過一半時先取平均，字才不會斷掉。"""
    h, w = image.shape[:2]
    if (w, h) == (width, height):
        return image
    while h >= height * 2 and w >= width * 2:
        h, w = h // 2 * 2, w // 2 * 2
        part = image[:h, :w].astype(np.uint16)
        image = ((part[::2, ::2] + part[1::2, ::2] + part[::2, 1::2] + part[1::2, 1::2] + 2) >> 2).astype(np.uint8)
        h, w = image.shape[:2]
    ys = np.clip((np.arange(height) + .5) * h / height - .5, 0, h - 1)
    xs = np.clip((np.arange(width) + .5) * w / width - .5, 0, w - 1)
    y0, x0 = ys.astype(np.int32), xs.astype(np.int32)
    y1, x1 = np.minimum(y0 + 1, h - 1), np.minimum(x0 + 1, w - 1)
    fy = (ys - y0).astype(np.float32)[:, None, None]
    fx = (xs - x0).astype(np.float32)[None, :, None]
    source = image if image.ndim == 3 else image[..., None]
    top, low = source[y0].astype(np.float32), source[y1].astype(np.float32)
    rows = top + (low - top) * fy
    left, right = rows[:, x0], rows[:, x1]
    out = left + (right - left) * fx
    out = (out + .5).astype(np.uint8)
    return out if image.ndim == 3 else out[..., 0]


def regions(mask):
    """把相連的點圈成一塊一塊，回傳每塊的外框與點數。"""
    padded = np.pad(mask.astype(np.int8), ((0, 0), (1, 1)))
    step = np.diff(padded, axis=1)
    rows, starts = np.nonzero(step == 1)
    ends = np.nonzero(step == -1)[1]
    count = len(rows)
    if not count:
        return []
    parent = list(range(count))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    edge = np.searchsorted(rows, np.arange(mask.shape[0] + 1)).tolist()
    s, e = starts.tolist(), ends.tolist()
    for row in range(1, mask.shape[0]):
        a, a_end, b, b_end = edge[row - 1], edge[row], edge[row], edge[row + 1]
        while a < a_end and b < b_end:
            if s[a] < e[b] and s[b] < e[a]:
                ra, rb = root(a), root(b)
                if ra != rb:
                    parent[max(ra, rb)] = min(ra, rb)
            if e[a] < e[b]:
                a += 1
            else:
                b += 1
    boxes = {}
    r = rows.tolist()
    for i in range(count):
        key = root(i)
        box = boxes.get(key)
        if box is None:
            boxes[key] = [s[i], r[i], e[i], r[i] + 1, e[i] - s[i]]
        else:
            box[0], box[2], box[3] = min(box[0], s[i]), max(box[2], e[i]), r[i] + 1
            box[4] += e[i] - s[i]
    return list(boxes.values())


class Reader:
    """det、rec 是模型檔；words 是字典。同一行字沒變就直接用上次的結果。"""

    CACHE_LIMIT = 1500

    def __init__(self, folder, threads=None):
        import onnxruntime as ort
        ort.disable_telemetry_events()             # 在載入兩個模型之前停用執行階段的遙測
        threads = threads or max(2, min(4, (os.cpu_count() or 4) // 2))     # 留一半給遊戲
        options = ort.SessionOptions()
        options.intra_op_num_threads, options.log_severity_level = threads, 3
        options.enable_cpu_mem_arena = False      # 每行字長短不同，記憶體池會越留越大；關掉少用 100 MB，速度一樣
        load = lambda name: ort.InferenceSession(str(Path(folder) / name), options, providers=["CPUExecutionProvider"])
        self.det, self.rec = load("det.onnx"), load("rec.onnx")
        self.words = ["", *json.loads((Path(folder) / "words.json").read_text(encoding="utf-8")), " "]
        self.names = self.det.get_inputs()[0].name, self.rec.get_inputs()[0].name
        self.cache, self.lock = OrderedDict(), threading.Lock()

    def find(self, image, shrink=1.0):
        """找出每一行字的外框（整張圖的座標）。shrink 是最多用多大的比例去找，字很大的畫面可以縮小一點。"""
        h, w = image.shape[:2]
        ratio = min(shrink, LONG_SIDE / max(h, w))
        nh, nw = (max(32, int(round(v * ratio / 32)) * 32) for v in (h, w))
        small = resize(image, nw, nh)[..., ::-1].astype(np.float32)
        small = ((small - MEAN) / STD).transpose(2, 0, 1)[None]
        heat = self.det.run(None, {self.names[0]: small})[0][0, 0]
        found = []
        for x1, y1, x2, y2, area in regions(heat > PIXEL):
            bw, bh = x2 - x1, y2 - y1
            if bw < 3 or bh < 3 or area < 12:
                continue
            part = heat[y1:y2, x1:x2]
            if part[part > PIXEL].mean() < BOX:
                continue
            grow = bw * bh * GROW / (2 * (bw + bh))
            found.append((max(0, (x1 - grow) * w / nw), max(0, (y1 - grow) * h / nh),
                          min(w, (x2 + grow) * w / nw), min(h, (y2 + grow) * h / nh)))
        return found

    def line(self, crop):
        """認一行字，回傳 (文字, 把握度)。"""
        if crop is None or not crop.size or crop.ndim not in (2, 3):
            return "", 0.0
        if crop.ndim == 2:
            crop = crop[..., None]
        if crop.shape[2] == 1:
            crop = np.repeat(crop, 3, axis=2)
        elif crop.shape[2] == 4:
            crop = crop[..., :3]
        elif crop.shape[2] != 3:
            return "", 0.0
        h, w = crop.shape[:2]
        width = int(np.clip(round(48 * w / h), 16, 2000))
        part = np.ascontiguousarray(resize(crop, width, 48))
        # 每隔六個像素取樣會漏掉數字的筆畫。用整行縮圖計算摘要，不留存圖片。
        key = (width, part.dtype.str, hashlib.sha256(part).digest())
        with self.lock:
            if key in self.cache:
                self.cache.move_to_end(key)
                return self.cache[key]
        padded = np.zeros((48, max(96, -(-width // 32) * 32), 3), np.float32)
        padded[:, :width] = part[..., ::-1].astype(np.float32) / 127.5 - 1
        out = self.rec.run(None, {self.names[1]: padded.transpose(2, 0, 1)[None]})[0][0]
        best = out.argmax(1)
        keep = (best != 0) & (np.concatenate(([True], best[1:] != best[:-1])))
        score = out[np.arange(len(best)), best][keep]
        result = "".join(self.words[i] for i in best[keep]).strip(), float(score.mean()) if len(score) else 0.0
        with self.lock:
            self.cache[key] = result
            self.cache.move_to_end(key)
            if len(self.cache) > self.CACHE_LIMIT:
                self.cache.popitem(last=False)
        return result

    def read(self, image, area=None, least=.5, shrink=1.0):
        """讀整張圖，或只讀其中一塊 (x1, y1, x2, y2)。"""
        ox = oy = 0
        if area:
            x1, y1, x2, y2 = (int(round(v)) for v in area)
            ox, oy = max(0, x1), max(0, y1)
            image = image[oy:max(oy + 1, y2), ox:max(ox + 1, x2)]
        if min(image.shape[:2]) < 8:
            return []
        found = []
        for x1, y1, x2, y2 in self.find(image, shrink):
            text, score = self.line(image[int(y1):int(np.ceil(y2)), int(x1):int(np.ceil(x2))])
            if text and score >= least:
                found.append(Text(text, x1 + ox, y1 + oy, x2 + ox, y2 + oy, score))
        found.sort(key=lambda t: (round(t.y / 12), t.x1))
        return found

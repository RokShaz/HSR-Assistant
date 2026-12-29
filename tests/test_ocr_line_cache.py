"""離線檢查辨識快取。只用合成色塊與替身，不載入模型。"""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from app.bot.ocr import Reader


class FakeSession:
    """回傳取決於像素的結果，並記錄真正執行辨識的次數。"""

    def __init__(self, *args, **kwargs):
        self.calls = 0

    def get_inputs(self):
        return [SimpleNamespace(name="input")]

    def run(self, outputs, inputs):
        self.calls += 1
        index = 2 if inputs["input"].max() > 0 else 1
        scores = np.zeros((1, 1, 4), np.float32)
        scores[0, 0, index] = 1.0
        return [scores]


class LineCacheTests(unittest.TestCase):
    def setUp(self):
        self.init_steps = []

        def load(*args, **kwargs):
            self.init_steps.append("session")
            return FakeSession()

        runtime = SimpleNamespace(SessionOptions=SimpleNamespace, InferenceSession=load,
                                  disable_telemetry_events=lambda: self.init_steps.append("disable"))
        with tempfile.TemporaryDirectory() as folder, patch.dict(sys.modules, onnxruntime=runtime):
            Path(folder, "words.json").write_text('["0", "8"]', encoding="utf-8")
            self.reader = Reader(folder)
        self.crop = np.zeros((48, 96, 3), np.uint8)

    def test_disable_runtime_telemetry_before_either_model_is_loaded(self):
        self.assertEqual(self.init_steps, ["disable", "session", "session"])

    def test_small_change_between_sample_points(self):
        self.assertEqual(self.reader.line(self.crop), ("0", 1.0))
        self.crop[19:22, 31:35] = 255
        self.assertEqual(self.reader.line(self.crop), ("8", 1.0))
        self.assertEqual(self.reader.rec.calls, 2)

    def test_same_content_in_strided_view(self):
        self.crop[5, 5] = 255
        frame = np.zeros((48, 192, 3), np.uint8)
        frame[:, ::2] = self.crop
        frame[:, 1::2] = 100
        self.assertEqual(self.reader.line(self.crop), self.reader.line(frame[:, ::2]))
        self.assertEqual(self.reader.rec.calls, 1)

    def test_different_widths_do_not_share_results(self):
        self.reader.line(self.crop[:, :95])
        self.reader.line(self.crop)
        self.assertEqual(self.reader.rec.calls, 2)

    def test_equivalent_rgb_inputs_share_one_result(self):
        self.crop[9, 12] = 255
        rgba = np.pad(self.crop, ((0, 0), (0, 0), (0, 1)))
        for image in (self.crop, rgba, self.crop[:, :, 0], self.crop[:, :, :1]):
            with self.subTest(shape=image.shape):
                self.assertEqual(self.reader.line(image), ("8", 1.0))
        self.assertEqual(self.reader.rec.calls, 1)

    def test_matching_resized_lines_are_recognized_once(self):
        self.crop[19:22, 31:35] = 255
        larger = np.repeat(np.repeat(self.crop, 2, axis=0), 2, axis=1)
        self.assertEqual(self.reader.line(larger), self.reader.line(self.crop))
        self.assertEqual(self.reader.rec.calls, 1)

    def test_eviction_preserves_recently_read_lines(self):
        # 三種圖片只需用兩筆快取，就能驗證命中時是否更新使用順序。
        self.reader.CACHE_LIMIT = 2
        a, b, c = (np.full_like(self.crop, value) for value in (0, 80, 255))
        for image in (a, b, a, c, a):
            self.reader.line(image)
        self.assertEqual(len(self.reader.cache), 2)
        self.assertEqual(self.reader.rec.calls, 3)
        self.reader.line(b)
        self.assertEqual(self.reader.rec.calls, 4)

    def test_invalid_crop_does_not_reuse_an_answer(self):
        self.reader.line(self.crop)
        for crop in (None, self.crop[:0], self.crop[:, :0], self.crop[:, :, :2]):
            with self.subTest(shape=getattr(crop, "shape", None)):
                self.assertEqual(self.reader.line(crop), ("", 0.0))
        self.assertEqual(self.reader.rec.calls, 1)
        self.assertEqual(len(self.reader.cache), 1)


if __name__ == "__main__":
    unittest.main()

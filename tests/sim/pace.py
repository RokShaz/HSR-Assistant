import os
import time

from bot import clock
from bot.ocr import LONG_SIDE, Reader

FULL = LONG_SIDE * LONG_SIDE * 720 / 1560        # 整張畫面找一次字框時，縮到多少個像素
PACE = float(os.environ.get('HSR_PACE', 1))


class Phone(Reader):
    """找字框的時間照面積算，認字的時間只算沒看過的那幾行。"""
    frame, letters = .9, .018

    def __init__(self, folder, pace=PACE):
        super().__init__(folder); self.pace = pace

    def spend(self, seconds):
        if self.pace and clock.wait is not time.sleep: clock.wait(self.pace*seconds)          # 沒有換成假時鐘就不等

    def find(self, image, shrink=1.0):
        h, w = image.shape[:2]; ratio = min(shrink, LONG_SIDE/max(h, w))
        self.spend(.02+self.frame*min(1, h*w*ratio*ratio/FULL))
        return super().find(image, shrink)

    def line(self, crop):
        before = next(reversed(self.cache), None) if self.cache else None; many = len(self.cache); result = super().line(crop)
        if len(self.cache) > many or many >= self.CACHE_LIMIT and next(reversed(self.cache), None) != before: self.spend(self.letters)
        return result

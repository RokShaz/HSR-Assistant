"""電腦版的手：截遊戲視窗的畫面，送出滑鼠和鍵盤。遊戲以管理員權限執行，所以這個程式也要有管理員權限。"""
import math

import numpy as np

from . import clock
from .layout import Desk
from .minimap import turn
from .ocr import regions, resize

KEYS = {"quest": "j", "character": "c", "guide": "f4", "menu": "esc", "team": "t", "tracker": "v", "map": "m", "bag": "b", "event": "f1", "message": "p", "pass": "f2"}
PRESS = {"skill": "e", "auto": "v", "speed": "b", "shutter": "f", "hit": "q"}      # hit：戰鬥裡的普通攻擊
WAYS = ("w", "wd", "d", "sd", "s", "sa", "a", "wa")      # 往鏡頭的前、右前、右……左前走要按哪些鍵，每個差 45 度


class DeskHands:
    """window 負責和 Windows 溝通（見 win.py）；測試時換成假的。"""

    kind = "desk"

    def __init__(self, window):
        self.window = window
        self.layout = Desk()
        self.scale = 1.0          # 分析用的圖 → 視窗裡的像素
        self.reason = ""
        self.held = ""            # 現在按著哪些方向鍵
        self.gain = 16.5          # 轉 1 度要移多少滑鼠，跑的時候會自己校正
        self.asked, self.seen_at = 0.0, None

    # ---- 畫面 ----

    def front(self):
        return self.window.front()

    def launch(self):
        return self.window.bring()

    def grab(self):
        image = self.window.grab()
        if image is None:
            self.reason = self.window.reason
            if self.held:
                self.release()
            return None, None
        h, w = image.shape[:2]
        if h < 600 or w < h * 1.2:
            self.reason = "遊戲視窗太小，放大到至少 1280×720"
            return None, None
        self.scale = h / self.layout.height
        if h != self.layout.height:
            image = resize(image, round(w / self.scale), self.layout.height)
        return image, None

    # ---- 滑鼠 ----

    def tap(self, x, y, seconds=.07):
        self.window.click(x * self.scale, y * self.scale, seconds)
        return True

    def drag(self, x1, y1, x2, y2, seconds=.5, hold=True):
        k = self.scale
        self.window.drag(x1 * k, y1 * k, x2 * k, y2 * k, seconds)
        return True

    def person(self):
        """玩家幾秒前動過滑鼠，沒有就是 None。"""
        return self.window.strayed()

    # ---- 走路與鏡頭 ----

    def stick(self, angle, run=True):
        """往相對鏡頭 angle 度的方向走：按最接近的方向鍵（八個方向），剩下差的那一點才轉鏡頭。
        繞路的時候鏡頭就還是朝著目標，不會一邊轉過去走、一邊又要轉回來看標記。"""
        angle = turn(angle, 0)
        number = round(angle / 45)
        keys, left = WAYS[number % 8], angle - 45 * number
        for key in self.held:
            if key not in keys:
                self.window.key(key, False)
        for key in keys:
            if key not in self.held:
                self.window.key(key, True)
        self.held = keys
        if abs(left) > 4:
            self._look(left * .85)

    def release(self):
        for key in self.held:
            self.window.key(key, False)
        self.held = ""

    def turn(self, degrees):
        self._look(degrees)
        return True

    def _look(self, degrees):
        self.asked += degrees
        left = round(degrees * self.gain)
        while left:
            step = max(-160, min(160, left))
            self.window.move(step, 0)
            left -= step
            clock.wait(.012)

    def saw(self, camera):
        """小地圖讀到的鏡頭方向：和剛才要求轉的角度比，慢慢校正滑鼠靈敏度。"""
        if self.seen_at is not None and abs(self.asked) > 18 and abs(self.asked) < 150:
            real = turn(camera, self.seen_at)
            ratio = real / self.asked
            if .25 < ratio < 4:
                self.gain = max(3, min(80, self.gain * (1 + .5 * (1 / ratio - 1))))
        self.seen_at, self.asked = camera, 0.0

    # ---- 按鍵 ----

    def press(self, name):
        if name == "attack":
            self.window.click(None, None, .06)
        else:
            self.window.tap_key(PRESS.get(name, name))

    def open(self, name):
        self.window.tap_key(KEYS[name])

    def back(self):
        self.window.tap_key("esc")

    def interact(self, text, body, hold=0):
        """按 F（hold：要按住幾秒的那種）。右邊同時有好幾個互動時，先用滾輪選到要的那一個。"""
        rows = sorted((t for t in body.view.read("prompt") if t.h > 13 * body.layout.unit), key=lambda t: t.y)
        number = next((i for i, t in enumerate(rows) if abs(t.y - text.y) < 6), 0)
        for _ in range(number):
            self.window.scroll(-1)
            clock.wait(.12)
        self.window.tap_key("f", hold or .06)

    def copy(self, text):
        return self.window.copy(text)

    def needs_auto(self, view):
        """沒開自動戰鬥時，左下角會有「C」這個角色詳情的按鍵提示（黑底金字）。"""
        part = view.crop((0, view.h * .83, view.w * .08, view.h * .95)).astype(np.int16)
        r, g, b = part[..., 0], part[..., 1], part[..., 2]
        gold = (r > 150) & (g > 125) & (b > 60) & (r - b > 35) & (r - b < 130) & (r >= g)
        for x1, y1, x2, y2, count in regions(gold):
            w, h = x2 - x1, y2 - y1
            if not (7 <= w <= 20 and 10 <= h <= 24 and .5 < w / h < 1.1 and count > .22 * w * h):
                continue
            glyph = gold[y1:y2, x1:x2]
            rows, half = slice(int(h * .4), int(h * .6) + 1), w // 2
            left, middle, right = glyph[rows, :max(2, int(w * .35))].any(1).mean(), glyph[rows, int(w * .42):int(w * .65)].mean(), glyph[rows, int(w * .72):].mean()
            top, low = glyph[:max(2, h // 5), half].any(), glyph[-max(2, h // 5):, half].any()
            if left > .7 and middle < .2 and right < .25 and top and low:       # 左邊連著、右邊中間開口
                return True
        return False

    def say(self, text):
        pass

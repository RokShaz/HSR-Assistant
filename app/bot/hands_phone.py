"""手機版的手：透過 App 的無障礙服務點按、滑動、推搖桿。"""
import math

import numpy as np

from . import clock
from .layout import Touch

GAMES = ("com.HoYoverse.hkrpgoversea", "com.miHoYo.hkrpg", "com.miHoYo.hkrpg.bilibili", "com.miHoYo.cloudgames.hkrpg")


class PhoneHands:
    kind = "phone"
    rate = .078               # 手指滑一個像素（以 720 高的畫面計）鏡頭轉幾度。玩家可以在遊戲裡調靈敏度，轉過之後會照小地圖校正

    def __init__(self, bridge, package=None, *, cancelled=lambda: False):
        self.bridge = bridge
        self.package = package or next((g for g in GAMES if bridge.installed(g)), None)
        self.layout = Touch()
        self.cancelled = cancelled
        self._stop = False
        self._size = None         # 有效截圖的尺寸。失去前景後需重新截圖才能再操作。
        self._frame = None        # 觸控中斷時比對原圖與浮窗，只有這一張留在記憶體
        self._scale = (1.0, 1.0)
        self.reason = ""
        self.sticking = False
        self.backward = 0         # 連續幾次鏡頭轉到另一邊

    # ---- 畫面 ----

    def _discard(self, reason):
        self._size = self._frame = None
        self.reason = reason
        self.release()
        return None, None

    def front(self):
        if not self.bridge.ready():
            self._discard("無障礙功能尚未連上，請確認「星鐵調度台」的設定")
        elif not self.package or self.bridge.foreground() != self.package:
            self._discard("遊戲不在最前面，切回遊戲就會繼續")
        else:
            return True
        return False

    def lost_to_web(self):
        """現在最前面是不是瀏覽器。只有自己剛點過、玩家沒有碰螢幕的時候，Body.look 才會用它把遊戲叫回來。"""
        name = str(self.bridge.foreground() or "").lower()
        return any(word in name for word in ("chrome", "browser", "firefox", "emmx", "opera", "customtab"))

    def launch(self):
        # 按下停止之後、無障礙服務斷線時都不要再把遊戲叫到前面。
        return bool(self.package and not self.stopped() and self.bridge.ready() and self.bridge.launch(self.package))

    def grab(self):
        """只使用遊戲在前景時取得的完整畫面。截圖可能耗時數秒，回來後再確認一次。"""
        self._size = self._frame = None
        if self.stopped() or not self.front():
            return None, None
        frame = self.bridge.grab(self.layout.height)
        if self.stopped() or not self.front():
            return None, None
        if frame is None:
            return self._discard("讀不到畫面：" + str(self.bridge.failure()))
        w, h = frame.getWidth(), frame.getHeight()
        rw, rh = frame.getRealWidth(), frame.getRealHeight()
        if min(w, h, rw, rh) <= 0 or h != self.layout.height:
            return self._discard("截圖尺寸不正確，等下一張畫面")
        if w < h * 1.2 or rw < rh * 1.2:
            return self._discard("等遊戲轉成橫向畫面")
        try:
            pixels = np.frombuffer(frame.getPixels(), np.uint8)
        except (TypeError, ValueError, BufferError):
            return self._discard("截圖尚未完整，等下一張畫面")
        if pixels.size != w * h * 4:
            return self._discard("截圖尚未完整，等下一張畫面")
        # 橋接端會重複使用像素緩衝區，先複製，再按各軸的實際比例換算。
        image = pixels.reshape(h, w, 4)[..., :3].copy()
        box = self.bridge.signBox()
        self._scale = rw / w, rh / h
        cover = None if box is None else [v / self._scale[i % 2] for i, v in enumerate(box)]
        self._size, self.reason = (w, h), ""
        self._frame = (image, cover, self._scale)
        return image, cover

    # ---- 動作 ----

    def _can_act(self):
        return not self.stopped() and self._size is not None and self.front()

    def _coordinates(self, points):
        if self._size is None or any(not math.isfinite(v) or not 0 <= v < self._size[i % 2]
                                     for i, v in enumerate(points)):
            return None
        return [float(v) * self._scale[i % 2] for i, v in enumerate(points)]

    def _send(self, points, seconds, hold=0.0):
        if not math.isfinite(seconds) or not math.isfinite(hold) or seconds <= 0 or hold < 0:
            return False
        flat = self._coordinates(points)
        if flat is None:
            return False
        if not self._can_act():
            return False
        began = clock.now()
        duration, tail = int(seconds * 1000), int(hold * 1000)
        if self.bridge.touch(flat, duration, tail):
            return True

        # 系統回報中斷時，遊戲可能已收到這一下。先確認手指、畫面與座標換算都沒變。
        def interrupted():
            if not self._can_act():
                return True
            ago = self.person()
            if ago is not None and ago < max(1, clock.now() - began + .1):
                self._discard("你已接手，取消重試")
                return True
            return False

        if interrupted():
            return False
        before, box, scale = self._frame
        clock.wait(.2)
        if interrupted():
            return False
        image, cover = self.grab()
        if image is None or interrupted():
            return False
        if scale != self._scale or box != cover or not np.array_equal(before, image):
            self._discard("畫面已變，取消重試，重新辨認")
            return False
        if interrupted():
            return False
        if self.bridge.touch(flat, duration, tail):
            return True
        self._discard("重試仍被中斷，重新辨認")
        return False

    def person(self):
        """玩家的手指幾秒前碰過螢幕，沒有就是 None。"""
        ago = self.bridge.personAgo()
        return None if ago < 0 else ago / 1000

    def tap(self, x, y, seconds=.07):
        return self._send((x, y), seconds)

    def drag(self, x1, y1, x2, y2, seconds=.5, hold=True):
        # 尾端停一下再放開，清單才不會因為慣性滑過頭
        return self._send((x1, y1, x2, y2), seconds, .25 if hold else 0)

    def stick(self, angle, run=True):
        """推搖桿：0 是往前，90 是往右。一直推到 release。"""
        if not math.isfinite(angle):
            self.release()
            return
        cx, cy = self.layout.at("stick")
        size = (self.layout.stick_run if run else self.layout.stick_walk) * self.layout.unit
        x = cx + size * math.sin(math.radians(angle))
        y = min(self.layout.height - 8, cy - size * math.cos(math.radians(angle)))
        points = self._coordinates((cx, cy, x, y))
        if points is None or not self._can_act():
            self.release()
            return
        self.bridge.stick(*points)
        self.sticking = True

    def release(self):
        if self.sticking:
            self.bridge.letGo()
            self.sticking = False

    def turn(self, degrees):

        if not math.isfinite(degrees):
            return False
        lay, u = self.layout, self.layout.unit
        _, y1, _, y2 = lay.box("look")
        y, left, right = (y1 + y2) / 2, lay.w * .42, lay._x("R", 1000)          # 左半邊是搖桿的地方，不從那裡開始滑
        go = degrees / self.rate * u
        while abs(go) > 6 * u:
            part = max(left - right, min(right - left, go))
            start = left if part > 0 else right
            if not self._send((start, y, start + part / 2, y, start + part, y, start + part, y), max(.15, abs(part) / u / 1600)):
                return False
            go -= part
        return True

    def turned(self, asked, real):
        """剛才要轉 asked 度，小地圖上量到轉了 real 度：照實際的校正。連續兩次都轉到另一邊的話，代表這台手機的方向是反的。"""
        if not 20 <= abs(asked) <= 80:
            return
        ratio = real / asked
        if .25 < ratio < 4:
            self.rate *= ratio ** .7
            self.backward = 0
        elif ratio < -.25:
            self.backward += 1
            if self.backward >= 2:
                self.rate, self.backward = -self.rate, 0

    def saw(self, camera):
        pass

    def press(self, name):
        return self.tap(*self.layout.at(name))

    def open(self, name):
        """打開任務、角色、指南這些頁面，或點一下任務追蹤。"""
        return self.tap(*self.layout.at(name))

    def back(self):
        return self.tap(*self.layout.at("close"))

    def interact(self, text, body, hold=0):
        """點右邊的互動。hold：要按住幾秒的那種。"""
        if hold:
            body.drag(text.x, text.y, text.x + 1, text.y, hold, hold=False)
        else:
            body.tap(text)

    def needs_auto(self, view):
        return False

    def copy(self, text):
        """把文字放進剪貼簿（貼兌換碼用）。"""
        return self._can_act() and bool(self.bridge.copy(text))

    def picture(self, data):
        """請手機系統解開一張圖片：(寬, 高, RGBA 位元組)；解不開是 None。"""
        raw = self.bridge.picture(data)
        if raw is None:
            return None
        raw = bytes(raw)
        return int.from_bytes(raw[:4], "big"), int.from_bytes(raw[4:8], "big"), raw[8:]

    # ---- 浮在遊戲上的小牌子 ----

    def say(self, text):
        self.bridge.show(text, False)

    def ask(self, text):
        """請玩家幫忙時，牌子上多一顆「繼續」。text 是空的代表不用等了。"""
        self.bridge.show(text or "接著跑", bool(text))

    def stopped(self):
        # 浮窗按鈕只會回報一次。即使先在重試前讀到，工作迴圈仍要收到停止訊號。
        if not self._stop and (self.cancelled() or self.bridge.takeStop()):
            self._stop = True
            self._discard("已停止")
        elif self.sticking:
            self.front()
        return self._stop

    def resumed(self):
        return self.bridge.takeResume()

    def finish(self):
        self._size = self._frame = None
        self._stop = False
        self.release()
        self.bridge.hide()
        if self.front():
            self.bridge.home()

"""Windows 的部分：找遊戲視窗、截圖、送鍵盤滑鼠。只用系統內建的功能，不讀寫遊戲的記憶體。"""
import ctypes
from ctypes import wintypes as t

import numpy as np

from . import clock

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

GAME = ("starrail.exe",)
VK = {"esc": 0x1B, "space": 0x20, "f": 0x46, **{c: ord(c.upper()) for c in "abcdeghijklmnopqrstuvwxyz0123456789"},
      **{f"f{i}": 0x6F + i for i in range(1, 13)}}
STOP_KEY = 0x79           # F10


class _Mouse(ctypes.Structure):
    _fields_ = [("dx", t.LONG), ("dy", t.LONG), ("data", t.DWORD), ("flags", t.DWORD), ("time", t.DWORD), ("extra", ctypes.c_size_t)]


class _Key(ctypes.Structure):
    _fields_ = [("vk", t.WORD), ("scan", t.WORD), ("flags", t.DWORD), ("time", t.DWORD), ("extra", ctypes.c_size_t)]


class _Either(ctypes.Union):
    _fields_ = [("mouse", _Mouse), ("key", _Key)]


class _Input(ctypes.Structure):
    _fields_ = [("kind", t.DWORD), ("either", _Either)]


class _Cursor(ctypes.Structure):
    _fields_ = [("size", t.DWORD), ("flags", t.DWORD), ("handle", t.HANDLE), ("at", t.POINT)]


class _Header(ctypes.Structure):
    _fields_ = [("size", t.DWORD), ("width", t.LONG), ("height", t.LONG), ("planes", t.WORD), ("bits", t.WORD), ("compression", t.DWORD),
                ("image", t.DWORD), ("xppm", t.LONG), ("yppm", t.LONG), ("used", t.DWORD), ("important", t.DWORD), ("pad", t.DWORD * 3)]


_Each = ctypes.WINFUNCTYPE(t.BOOL, t.HWND, t.LPARAM)
for lib, name, result, *args in (
        (user32, "GetDC", t.HDC, t.HWND), (user32, "ReleaseDC", ctypes.c_int, t.HWND, t.HDC), (user32, "EnumWindows", t.BOOL, _Each, t.LPARAM),
        (user32, "GetClientRect", t.BOOL, t.HWND, ctypes.POINTER(t.RECT)), (user32, "ClientToScreen", t.BOOL, t.HWND, ctypes.POINTER(t.POINT)),
        (user32, "GetForegroundWindow", t.HWND), (user32, "SetForegroundWindow", t.BOOL, t.HWND), (user32, "ShowWindow", t.BOOL, t.HWND, ctypes.c_int),
        (user32, "IsIconic", t.BOOL, t.HWND), (user32, "IsWindowVisible", t.BOOL, t.HWND), (user32, "IsWindow", t.BOOL, t.HWND),
        (user32, "GetWindowThreadProcessId", t.DWORD, t.HWND, ctypes.POINTER(t.DWORD)),
        (user32, "SendInput", t.UINT, t.UINT, ctypes.POINTER(_Input), ctypes.c_int), (user32, "SetCursorPos", t.BOOL, ctypes.c_int, ctypes.c_int),
        (user32, "GetCursorInfo", t.BOOL, ctypes.POINTER(_Cursor)),
        (user32, "MapVirtualKeyW", t.UINT, t.UINT, t.UINT), (user32, "GetAsyncKeyState", ctypes.c_short, ctypes.c_int),
        (gdi32, "CreateCompatibleDC", t.HDC, t.HDC), (gdi32, "DeleteDC", t.BOOL, t.HDC), (gdi32, "SelectObject", t.HGDIOBJ, t.HDC, t.HGDIOBJ),
        (gdi32, "DeleteObject", t.BOOL, t.HGDIOBJ),
        (gdi32, "CreateDIBSection", t.HBITMAP, t.HDC, ctypes.POINTER(_Header), t.UINT, ctypes.POINTER(ctypes.c_void_p), t.HANDLE, t.DWORD),
        (gdi32, "BitBlt", t.BOOL, t.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, t.HDC, ctypes.c_int, ctypes.c_int, t.DWORD),
        (user32, "OpenClipboard", t.BOOL, t.HWND), (user32, "EmptyClipboard", t.BOOL), (user32, "CloseClipboard", t.BOOL),
        (user32, "SetClipboardData", t.HANDLE, t.UINT, t.HANDLE), (kernel32, "GlobalAlloc", t.HGLOBAL, t.UINT, ctypes.c_size_t),
        (kernel32, "GlobalLock", t.LPVOID, t.HGLOBAL), (kernel32, "GlobalUnlock", t.BOOL, t.HGLOBAL),
        (kernel32, "OpenProcess", t.HANDLE, t.DWORD, t.BOOL, t.DWORD), (kernel32, "CloseHandle", t.BOOL, t.HANDLE),
        (kernel32, "QueryFullProcessImageNameW", t.BOOL, t.HANDLE, t.DWORD, t.LPWSTR, ctypes.POINTER(t.DWORD))):
    function = getattr(lib, name)
    function.restype, function.argtypes = result, args


def sharp():
    """讓座標對應到真正的像素，不受 Windows 顯示縮放影響。"""
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except AttributeError:
        pass
    user32.SetProcessDPIAware()


def find(names=GAME):
    """找遊戲的主視窗：看是哪個程式開的，不靠標題，各地區的版本都適用。"""
    found = []

    def look(window, _):
        if not user32.IsWindowVisible(window):
            return True
        number = t.DWORD()
        user32.GetWindowThreadProcessId(window, ctypes.byref(number))
        process = kernel32.OpenProcess(0x1000, False, number.value)
        if not process:
            return True
        try:
            text, size = ctypes.create_unicode_buffer(1024), t.DWORD(1024)
            if kernel32.QueryFullProcessImageNameW(process, 0, text, ctypes.byref(size)):
                if text.value.replace("/", "\\").rsplit("\\", 1)[-1].lower() in names:
                    box = t.RECT()
                    user32.GetClientRect(window, ctypes.byref(box))
                    found.append((box.right * box.bottom, window))
        finally:
            kernel32.CloseHandle(process)
        return True

    user32.EnumWindows(_Each(look), 0)
    return max(found, key=lambda item: item[0])[1] if found else None


class Window:
    def __init__(self, names=GAME):
        self.names, self.handle, self.reason = names, None, ""
        self._size = self._dc = self._bitmap = self._bits = None
        self.stop = False
        self._at, self._stray = None, None        # 游標應該停在哪裡、玩家上次動滑鼠的時間

    def _find(self):
        if not self.handle or not user32.IsWindow(self.handle):
            self.handle = find(self.names)
        return self.handle

    def front(self):
        return bool(self._find()) and user32.GetForegroundWindow() == self.handle

    def bring(self):
        if not self._find():
            return False
        if user32.IsIconic(self.handle):
            user32.ShowWindow(self.handle, 9)
        # 先送一個沒作用的按鍵，Windows 才允許切換最前面的視窗
        self._send(_Input(1, _Either(key=_Key(0, 0, 2, 0, 0))))
        user32.SetForegroundWindow(self.handle)
        clock.wait(.6)
        return True

    def pressed_stop(self):
        """在任何地方按 F10 都能停。"""
        if user32.GetAsyncKeyState(STOP_KEY) & 0x8001:
            self.stop = True
        return self.stop

    # ---- 截圖 ----

    def _place(self):
        box, corner = t.RECT(), t.POINT(0, 0)
        user32.GetClientRect(self.handle, ctypes.byref(box))
        user32.ClientToScreen(self.handle, ctypes.byref(corner))
        return corner.x, corner.y, box.right, box.bottom

    def grab(self):
        if not self._find():
            self.reason = "找不到遊戲視窗，先把星穹鐵道打開"
            return None
        if user32.GetForegroundWindow() != self.handle:
            self.reason = "遊戲不在最前面，切回遊戲就會繼續"
            return None
        x, y, w, h = self._place()
        if w < 200 or h < 200:
            self.reason = "遊戲視窗縮到最小了，打開就會繼續"
            return None
        screen = user32.GetDC(None)
        try:
            if self._size != (w, h):
                self._drop()
                self._dc = gdi32.CreateCompatibleDC(screen)
                head = _Header(ctypes.sizeof(_Header) - 12, w, -h, 1, 32, 0)
                bits = ctypes.c_void_p()
                self._bitmap = gdi32.CreateDIBSection(screen, ctypes.byref(head), 0, ctypes.byref(bits), None, 0)
                if not self._bitmap:
                    self.reason = "截不到畫面"
                    return None
                gdi32.SelectObject(self._dc, self._bitmap)
                self._bits = np.ctypeslib.as_array(ctypes.cast(bits, ctypes.POINTER(ctypes.c_uint8)), (h, w, 4))
                self._size = (w, h)
            if not gdi32.BitBlt(self._dc, 0, 0, w, h, screen, x, y, 0x00CC0020 | 0x40000000):
                self.reason = "截不到畫面"
                return None
            gdi32.GdiFlush()
            return self._bits[..., 2::-1].copy()
        finally:
            user32.ReleaseDC(None, screen)

    def _drop(self):
        if self._dc:
            gdi32.DeleteDC(self._dc)
            gdi32.DeleteObject(self._bitmap)
        self._size = self._dc = self._bitmap = self._bits = None

    # ---- 滑鼠鍵盤 ----

    @staticmethod
    def _send(*items):
        pack = (_Input * len(items))(*items)
        return user32.SendInput(len(items), pack, ctypes.sizeof(_Input)) == len(items)

    def _mouse(self, flags, dx=0, dy=0, data=0):
        return self._send(_Input(0, _Either(mouse=_Mouse(dx, dy, data & 0xFFFFFFFF, flags, 0, 0))))

    def _go(self, x, y):
        left, top, _, _ = self._place()
        user32.SetCursorPos(int(left + x), int(top + y))
        self._mouse(0x0001, 1, 0)         # 讓遊戲知道游標動了
        self._mouse(0x0001, -1, 0)
        self._at = int(left + x), int(top + y)

    def strayed(self):
        """玩家幾秒前動過滑鼠，沒有就是 None。只在知道游標該停在哪裡時才算：
        剛按過鍵盤、轉過鏡頭，或遊戲把游標藏起來的時候，游標會被遊戲自己移動，不能當成玩家動的。"""
        now, info = clock.now(), _Cursor(ctypes.sizeof(_Cursor))
        if user32.GetCursorInfo(ctypes.byref(info)):
            if not info.flags & 1:
                self._at = None
            elif self._at is not None and max(abs(info.at.x - self._at[0]), abs(info.at.y - self._at[1])) > 12:
                self._at, self._stray = (info.at.x, info.at.y), now
        return None if self._stray is None else now - self._stray

    def click(self, x, y, seconds=.07):
        if x is not None:
            self._go(x, y)
            clock.wait(.03)
        self._mouse(0x0002)
        clock.wait(seconds)
        self._mouse(0x0004)

    def drag(self, x1, y1, x2, y2, seconds=.5):
        self._go(x1, y1)
        clock.wait(.05)
        self._mouse(0x0002)
        steps = max(8, int(seconds / .02))
        for i in range(1, steps + 1):
            k = min(1.0, i / (steps * .85))         # 最後停一下，清單才不會因為慣性滑過頭
            self._go(x1 + (x2 - x1) * k, y1 + (y2 - y1) * k)
            clock.wait(seconds / steps)
        self._mouse(0x0004)

    def move(self, dx, dy):
        self._at = None
        self._mouse(0x0001, int(dx), int(dy))

    def scroll(self, notches):
        self._mouse(0x0800, data=int(notches * 120))

    def key(self, name, down):
        self._at = None
        code = VK[name]
        self._send(_Input(1, _Either(key=_Key(code, user32.MapVirtualKeyW(code, 0), 0 if down else 2, 0, 0))))

    def tap_key(self, name, seconds=.06):
        self.key(name, True)
        clock.wait(seconds)
        self.key(name, False)

    def copy(self, text):
        """放進剪貼簿，給遊戲裡的「貼上」用。"""
        data = text.encode("utf-16-le") + b"\0\0"
        for _ in range(5):                       # 剪貼簿可能正被別的程式開著
            if user32.OpenClipboard(None):
                break
            clock.wait(.1)
        else:
            return False
        try:
            user32.EmptyClipboard()
            block = kernel32.GlobalAlloc(0x0002, len(data))
            place = kernel32.GlobalLock(block)
            ctypes.memmove(place, data, len(data))
            kernel32.GlobalUnlock(block)
            return bool(user32.SetClipboardData(13, block))
        finally:
            user32.CloseClipboard()

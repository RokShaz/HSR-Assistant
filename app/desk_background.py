"""A PC-only Window adapter for an explicitly selected Windows child session.

Keep the ordinary Window and all phone code unchanged. Frame and focus are
verified before each new desktop action; releases never send fresh clicks.
"""
import time

from child_session import SessionError, guard

FRAME_SECONDS = 30


def isolated_window(base, *, check=guard, now=time.monotonic):
    """Wrap the real Windows Window (or a synthetic base for offline tests)."""
    class BackgroundWindow(base):
        def __init__(self):
            super().__init__()
            self._frame_at = None
            self._mouse_down = False
            self._background_keys = set()

        def _session(self):
            check(check_processes=False)

        def front(self):
            self._session()
            return super().front()

        def bring(self):
            self._session()
            self._frame_at = None
            return super().bring()

        def grab(self):
            self._frame_at = None
            self._session()
            image = super().grab()
            self._session()
            if image is None:
                return None
            if not super().front():
                self.reason = "子會話遊戲已離開前景，重新看畫面"
                return None
            # A black loading screen is not proof of a freeze; just withhold
            # actions while it has no usable content. Static menus are valid.
            if image.size == 0 or int(image.max()) <= 4:
                self.reason = "子會話畫面尚未渲染，等待有效畫面"
                return None
            self._frame_at = now()
            return image

        def _send(self, *items):
            sent = super()._send(*items)
            if not sent:
                self._frame_at = None
                raise SessionError("Windows 未確認輸入送達，不重送")
            return sent

        def _before_input(self):
            self._session()
            if not super().front():
                self._frame_at = None
                raise SessionError("子會話遊戲已離開前景，停止這輪操作")
            if self._frame_at is None or now() - self._frame_at > FRAME_SECONDS:
                raise SessionError("沒有近期有效的子會話畫面，停止這輪操作")

        def _go(self, x, y):
            self._before_input()
            return super()._go(x, y)

        def _mouse(self, flags, dx=0, dy=0, data=0):
            if flags == 0x0004:  # release only a button this adapter pressed
                if not self._mouse_down:
                    return False
                self._mouse_down = False
                try:
                    self._session()
                except SessionError:
                    return False
                return super()._mouse(flags, dx, dy, data)
            self._before_input()
            sent = super()._mouse(flags, dx, dy, data)
            if flags == 0x0002 and sent:
                self._mouse_down = True
            if not sent:
                self._frame_at = None
                raise SessionError("子會話輸入未確認送達，不重送")
            return sent

        def click(self, *args, **kwargs):
            try:
                return super().click(*args, **kwargs)
            finally:
                if self._mouse_down:
                    self._mouse(0x0004)

        def drag(self, *args, **kwargs):
            try:
                return super().drag(*args, **kwargs)
            finally:
                if self._mouse_down:
                    self._mouse(0x0004)

        def key(self, name, down):
            if down:
                self._before_input()
                # Record before sending so finally can release an ambiguous keydown.
                self._background_keys.add(name)
                return super().key(name, True)
            if name not in self._background_keys:
                return False
            self._background_keys.discard(name)
            try:
                self._session()
            except SessionError:
                return False
            return super().key(name, False)

        def release_all(self):
            for name in tuple(self._background_keys):
                try:
                    self.key(name, False)
                except SessionError:
                    pass
            if self._mouse_down:
                try:
                    self._mouse(0x0004)
                except SessionError:
                    pass

        def copy(self, text):
            # RDP can redirect the clipboard to the user's normal desktop.
            # Do not affect that clipboard in isolated mode.
            return False

    return BackgroundWindow()

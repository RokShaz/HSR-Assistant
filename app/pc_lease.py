"""PC-only parent/child launch handshake. The local files contain no credentials.

The host issues a short-lived, same-user lease. A worker never starts tasks
until the host acknowledges the exact session and PID. This is an accidental
misrouting/crash guard, not a security boundary against the same Windows user.
"""
import ctypes
import os
import re
import time
from ctypes import wintypes
from pathlib import Path

TOKEN_ENV = "HSR_BACKGROUND_TOKEN"
ROOT = Path(__file__).resolve().parents[1]
TTL_MS = 8000
TOKEN = re.compile(r"[a-f0-9]{32}\Z")


class LeaseError(RuntimeError):
    pass


def ticks():
    if os.name != "nt":
        raise LeaseError("背景主機租約僅支援 Windows")
    api = ctypes.WinDLL("kernel32", use_last_error=True).GetTickCount64
    api.argtypes, api.restype = [], ctypes.c_ulonglong
    return api()


def process_session(pid):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    call = kernel.ProcessIdToSessionId
    call.argtypes, call.restype = [wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL
    value = wintypes.DWORD()
    if not call(pid, ctypes.byref(value)):
        raise LeaseError("背景主機程序已離開")
    return value.value


def parse_lease(text, token, child, console, now):
    if not TOKEN.fullmatch(token) or len(text) > 255:
        raise LeaseError("背景工作識別不正確")
    try:
        tag, received, pid, parent, target, stamp, state = text.strip().split("|")
        pid, parent, target, stamp = map(int, (pid, parent, target, stamp))
    except (ValueError, TypeError) as error:
        raise LeaseError("背景主機訊息不完整") from error
    if (tag != "HSR1" or received != token or target != child or child == console
            or parent != console or not 0 < parent < 0xffffffff or not 0 < child < 0xffffffff
            or not 0 < pid < 0xffffffff or not 0 <= now - stamp <= TTL_MS
            or state not in ("hold", "open", "run", "stop")):
        raise LeaseError("背景主機連線失效或會話不符")
    return pid, state


class ManagedLease:
    def __init__(self, token, child, console, *, root=ROOT, clock=ticks, pid_session=process_session):
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            raise LeaseError("背景工作識別不正確")
        self.token, self.child, self.console = token, child, console
        self.clock, self.pid_session = clock, pid_session
        self.folder = Path(root) / "userdata" / "pc-background"
        self.path = self.folder / (token + ".lease")

    def read(self, *, allow_hold=False):
        try:
            with self.path.open("r", encoding="ascii") as file:
                data = file.read(256)
        except (OSError, UnicodeError) as error:
            raise LeaseError("背景主機已離開或訊息無法讀取") from error
        pid, state = parse_lease(data, self.token, self.child, self.console, self.clock())
        if self.pid_session(pid) != self.console:
            raise LeaseError("背景主機不在主桌面")
        if state == "stop" or state == "hold" and not allow_hold:
            raise LeaseError("背景主機尚未同意執行或已要求停止")
        return state

    def signal(self, suffix, outcome=""):
        if suffix not in ("ready", "done") or outcome not in ("", "stopped", "failed"):
            raise ValueError("invalid local status")
        # Both processes are the same Windows user. Use an atomic write and
        # keep status minimal, with no account, credentials, or game data.
        target = self.folder / (self.token + "." + suffix)
        temporary = self.folder / (self.token + "." + suffix + ".tmp")
        temporary.write_text("HSR1|{}|{}|{}|{}".format(
            self.token, self.child, os.getpid(), outcome), encoding="ascii")
        os.replace(temporary, target)

    def await_go(self, *, timeout=30, sleep=time.sleep, monotonic=time.monotonic):
        end = monotonic() + timeout
        while monotonic() < end:
            state = self.read(allow_hold=True)
            if state != "hold":
                return state
            sleep(.25)
        raise LeaseError("等待主機確認逾時")


def active():
    return TOKEN_ENV in os.environ

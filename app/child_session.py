"""Opt-in Windows child-session launcher guard; never changes RDP policy or credentials."""
import argparse
import csv
import ctypes
import os
import subprocess
import time
from ctypes import wintypes
from io import StringIO

ENV = "HSR_CHILD_SESSION_ID"
LIMIT_ENV = "HSR_BACKGROUND_MINUTES"
DEFAULT_MINUTES = 240
OTHER_PROCESSES = {"starrail.exe", "m7a.exe", "march7th assistant.exe",
                   "march7th launcher.exe", "march7thassistant.exe"}


class SessionError(RuntimeError):
    pass


def _windows():
    if os.name != "nt":
        raise SessionError("Windows 子會話只支援 Windows 10/11")
    return ctypes.WinDLL("kernel32", use_last_error=True), ctypes.WinDLL("wtsapi32", use_last_error=True)


def parent_child_id():
    """Run in the parent desktop, after a local child-session host has connected."""
    _, wts = _windows()
    call = wts.WTSGetChildSessionId
    call.argtypes, call.restype = [ctypes.POINTER(wintypes.ULONG)], wintypes.BOOL
    child = wintypes.ULONG(0xffffffff)
    if not call(ctypes.byref(child)) or child.value in (0, 0xffffffff):
        raise SessionError("目前主桌面沒有已建立的子會話，請先連線子會話")
    return child.value


def current_and_console():
    kernel, _ = _windows()
    current = wintypes.DWORD()
    query = kernel.ProcessIdToSessionId
    query.argtypes, query.restype = [wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)], wintypes.BOOL
    if not query(os.getpid(), ctypes.byref(current)):
        raise SessionError("無法核對目前程序的 Windows 會話")
    console = kernel.WTSGetActiveConsoleSessionId
    console.argtypes, console.restype = [], wintypes.DWORD
    return current.value, console()


def validate_session(expected, current, console):
    if type(expected) is not int or not 0 < expected < 0xffffffff:
        raise SessionError("請指定由主桌面查到的有效子會話 ID")
    if console == 0xffffffff or current != expected or current in (0, console):
        raise SessionError("不是指定的獨立子會話，拒絕在主桌面執行")


def other_sessions(output, current):
    """Parse tasklist CSV without relying on translated headers / session names."""
    found = []
    for row in csv.reader(StringIO(output)):
        if len(row) < 5:
            continue
        if row[0].casefold() not in OTHER_PROCESSES:
            continue
        try:
            session = int(row[3])
        except ValueError as error:
            raise SessionError("無法核對星鐵或三月七所在的會話") from error
        if session != current:
            found.append(row[0])
    return found


def session_active(session):
    """WTSActive = 0, WTSConnectState = 8. A disconnected child is not usable."""
    _, wts = _windows()
    query = wts.WTSQuerySessionInformationW
    query.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_int,
                      ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.DWORD)]
    query.restype = wintypes.BOOL
    free = wts.WTSFreeMemory
    free.argtypes, free.restype = [ctypes.c_void_p], None
    buffer, size = ctypes.c_void_p(), wintypes.DWORD()
    if not query(None, session, 8, ctypes.byref(buffer), ctypes.byref(size)):
        return False
    try:
        return bool(buffer and size.value >= ctypes.sizeof(ctypes.c_int)
                    and ctypes.cast(buffer, ctypes.POINTER(ctypes.c_int)).contents.value == 0)
    finally:
        if buffer:
            free(buffer)


def require_isolated(expected, *, check_processes=True):
    current, console = current_and_console()
    validate_session(expected, current, console)
    if not session_active(current):
        raise SessionError("子會話已中斷，停止背景操作；重新連線後需手動開跑")
    if check_processes:
        try:
            result = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True,
                                    text=True, errors="replace", timeout=12, check=True,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.SubprocessError) as error:
            raise SessionError("無法核對其他會話的遊戲程序，暫停背景執行") from error
        # A successful tasklist must contain parseable process rows.
        if not any(len(row) >= 5 and row[1].isdigit() for row in csv.reader(StringIO(result.stdout))):
            raise SessionError("程序清單不完整，暫停背景執行")
        if other_sessions(result.stdout, current):
            raise SessionError("另一個桌面仍有星鐵或三月七程序，請先在該桌面正常關閉")
    return current


def guard(*, check_processes=True):
    """Only active after an explicit isolated launch; inherited by desktop workers."""
    if ENV in os.environ:
        try:
            expected = int(os.environ[ENV])
        except ValueError as error:
            raise SessionError("背景會話 ID 不正確") from error
        current = require_isolated(expected, check_processes=check_processes)
        from pc_lease import TOKEN_ENV, ManagedLease, LeaseError
        if TOKEN_ENV in os.environ:
            try:
                _, console = current_and_console()
                ManagedLease(os.environ[TOKEN_ENV], current, console).read()
            except LeaseError as error:
                raise SessionError(str(error)) from error
        return current


def limit_seconds():
    """Only applies to explicitly enabled background jobs; normal mode is unchanged."""
    if ENV not in os.environ:
        return None
    try:
        minutes = int(os.environ.get(LIMIT_ENV, DEFAULT_MINUTES))
    except (TypeError, ValueError) as error:
        raise SessionError("背景工作逾時設定不正確") from error
    if not 1 <= minutes <= 720:
        raise SessionError("背景工作最長時間需為 1 到 720 分鐘")
    return minutes * 60


class Watch:
    """Monotonic, bounded watchdog; never retries or restarts an input."""
    def __init__(self, *, now=time.monotonic):
        self.now = now
        limit = limit_seconds()
        self.deadline = None if limit is None else now() + limit

    def check(self):
        if self.deadline is None:
            return
        guard(check_processes=False)
        if self.now() >= self.deadline:
            raise SessionError("背景工作已達時間上限，停止本輪；請核對畫面後再開跑")


def main():
    parser = argparse.ArgumentParser(description="在主桌面查詢已建立的子會話")
    parser.parse_args()
    try:
        print(parent_child_id())
    except SessionError as error:
        parser.exit(2, str(error) + "\n")


if __name__ == "__main__":
    main()

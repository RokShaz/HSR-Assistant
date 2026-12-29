"""電腦版的操作員連線：另外開一個有管理員權限的程式看畫面、按鍵盤滑鼠，用 userdata/operator 裡的小檔案互通訊息。"""
import ctypes
import json
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

from core import Problem, load_json, save_json

WINDOWS = os.name == "nt"
QUIET = 45          # 這麼久沒有回報就當作它不在了


class Operator:
    def __init__(self, root):
        self.root = Path(root)
        self.folder = self.root / "userdata" / "operator"
        self.running = False
        self.stopping_since = None

    # ---- 開關 ----

    def game_open(self):
        if not WINDOWS:
            return False
        from bot import win
        return bool(win.find())

    def command(self):
        return [sys.executable, str(self.root / "app" / "desk_runner.py"), str(self.folder)]

    def launch(self):
        """用管理員權限開操作員，回傳一個能問「還活著嗎」的函式。"""
        from child_session import guard, SessionError
        try:
            isolated = guard()
        except SessionError as error:
            raise Problem(str(error)) from error
        command = self.command()
        if isolated is not None and not ctypes.windll.shell32.IsUserAnAdmin():
            raise Problem("請由 OK-Manager 以管理員權限開啟指定子會話的調度台，不在主桌面提權")
        if not WINDOWS or ctypes.windll.shell32.IsUserAnAdmin():
            flags = 0x08000000 if WINDOWS else 0
            process = subprocess.Popen(command, cwd=self.root, creationflags=flags, stdin=subprocess.DEVNULL,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if isolated is not None:
                self._isolated_process = process
            return lambda: process.poll() is None
        return _elevated(command, self.root)

    def control(self, action):
        if action == "stop":
            self.stopping_since = time.time()
        save_json(self.folder / "control.json", {"id": self.id, "action": action, "n": secrets.token_hex(3)})

    # ---- 執行 ----

    def run(self, orders, job, say, steps):
        """照順序做完 orders。steps 是每件工作在畫面上對應的那一站。"""
        from child_session import Watch
        watch = Watch()
        self._isolated_process = None
        self.folder.mkdir(parents=True, exist_ok=True)
        self.id, self.stopping_since = secrets.token_hex(6), None
        for name in ("status.json", "control.json"):
            (self.folder / name).unlink(missing_ok=True)
        save_json(self.folder / "orders.json", {"id": self.id, "orders": orders})
        self.running = True
        told, at, heard = 0, -1, time.time()
        try:
            alive = self.launch()
            while True:
                watch.check()
                status = load_json(self.folder / "status.json", {})
                if status.get("id") == self.id:
                    heard = max(heard, status.get("beat", 0))
                    for number, text in status.get("log", ()):
                        if number > told:
                            told = number
                            say(text)
                    if status.get("index", 0) != at:
                        at = status.get("index", 0)
                        job.step(job.steps.index(steps[at]))
                    job.note, job.waiting = status.get("note", ""), status.get("waiting", "")
                    for step, state in zip(steps, status.get("steps", ())):
                        if state in ("success", "failed"):
                            step["state"] = state
                    if status.get("report"):
                        job.report = status["report"]
                    if status.get("state") != "running":
                        break
                gone = not alive()
                if self.stopping_since and (gone or time.time() - self.stopping_since > 20):
                    raise Problem("已停止")
                if gone and load_json(self.folder / "status.json", {}).get("state", "running") == "running":
                    raise Problem("操作員突然關掉了，再跑一次試試")
                if time.time() - heard > QUIET and not job.waiting:
                    raise Problem("操作員沒有回應，再跑一次試試")
                time.sleep(.4)
            job.waiting = ""
            if status["state"] == "stopped" or self.stopping_since:
                job.stopping = True
                raise Problem("已停止")
            job.hints = [*job.hints, *status.get("hints", ())]
            if status["state"] == "failed":
                raise Problem(status.get("error") or "沒有跑完")
        finally:
            # On any error or timeout, stop only the worker that this launcher owns.
            try:
                process = self._isolated_process
                if process is not None and process.poll() is None:
                    try:
                        process.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        pass
                if process is not None and process.poll() is None:
                    try:
                        self.control("stop")
                    except OSError:
                        pass
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.terminate()
                        try:
                            process.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait(timeout=5)
            finally:
                self.running = False
                self._isolated_process = None


def _elevated(command, folder):
    """叫出 Windows 的權限視窗，玩家按「是」才會開。"""
    from ctypes import wintypes as t

    class Info(ctypes.Structure):
        _fields_ = [("size", t.DWORD), ("mask", t.ULONG), ("window", t.HWND), ("verb", t.LPCWSTR), ("file", t.LPCWSTR), ("args", t.LPCWSTR),
                    ("folder", t.LPCWSTR), ("show", ctypes.c_int), ("app", t.HINSTANCE), ("list", ctypes.c_void_p), ("kind", t.LPCWSTR),
                    ("key", t.HKEY), ("hot", t.DWORD), ("icon", t.HANDLE), ("process", t.HANDLE)]

    shell, kernel = ctypes.WinDLL("shell32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    info = Info(ctypes.sizeof(Info), 0x40 | 0x400, None, "runas", command[0], subprocess.list2cmdline(command[1:]), str(folder), 0)
    shell.ShellExecuteExW.argtypes, shell.ShellExecuteExW.restype = [ctypes.POINTER(Info)], t.BOOL
    if not shell.ShellExecuteExW(ctypes.byref(info)):
        raise Problem("沒有拿到管理員權限：請在電腦的權限視窗按「是」" if ctypes.get_last_error() == 1223 else "操作員開不起來")
    kernel.WaitForSingleObject.argtypes, kernel.WaitForSingleObject.restype = [t.HANDLE, t.DWORD], t.DWORD
    return lambda: kernel.WaitForSingleObject(info.process, 0) == 258

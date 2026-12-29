"""Build and launch the HSR-Auto Windows host using the in-box .NET compiler."""
import argparse
import ctypes
import os
import subprocess
import sys
import tempfile
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tools" / "windows" / "PcBackgroundHost.cs"


def compiler():
    if os.name != "nt":
        raise RuntimeError("PC 背景主機只支援 64 位元 Windows")
    path = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "Microsoft.NET" / "Framework64" / "v4.0.30319" / "csc.exe"
    if not path.is_file():
        raise RuntimeError("找不到 Windows 內建的 .NET Framework C# 編譯器")
    return path


def build(target):
    target = Path(target).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    command = [str(compiler()), "/nologo", "/target:winexe", "/platform:x64", "/codepage:65001",
               "/optimize+", "/out:" + str(target), "/reference:System.Windows.Forms.dll",
               "/reference:System.Drawing.dll", "/reference:Microsoft.CSharp.dll", str(SOURCE)]
    subprocess.run(command, check=True, timeout=120)
    return target


def elevated(executable, args):
    """A visible Windows UAC request, using only the fixed locally built host."""
    class Info(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("mask", wintypes.ULONG), ("window", wintypes.HWND),
                    ("verb", wintypes.LPCWSTR), ("file", wintypes.LPCWSTR), ("args", wintypes.LPCWSTR),
                    ("folder", wintypes.LPCWSTR), ("show", ctypes.c_int), ("instance", wintypes.HINSTANCE),
                    ("idlist", ctypes.c_void_p), ("kind", wintypes.LPCWSTR), ("key", wintypes.HKEY),
                    ("hotkey", wintypes.DWORD), ("icon", wintypes.HANDLE), ("process", wintypes.HANDLE)]

    shell = ctypes.WinDLL("shell32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    call = shell.ShellExecuteExW
    call.argtypes, call.restype = [ctypes.POINTER(Info)], wintypes.BOOL
    info = Info(ctypes.sizeof(Info), 0x40 | 0x400, None, "runas", str(executable),
                subprocess.list2cmdline(args), str(ROOT), 1)
    if not call(ctypes.byref(info)) or not info.process:
        raise RuntimeError("背景主機未啟動（請核對 Windows 管理員權限提示）")
    try:
        kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel.WaitForSingleObject.restype = wintypes.DWORD
        kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel.GetExitCodeProcess.restype = wintypes.BOOL
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel.CloseHandle.restype = wintypes.BOOL
        if kernel.WaitForSingleObject(info.process, 0xffffffff) != 0:
            raise RuntimeError("等待背景主機結束失敗")
        result = wintypes.DWORD()
        if not kernel.GetExitCodeProcess(info.process, ctypes.byref(result)):
            raise RuntimeError("讀不到背景主機結束狀態")
        return result.value
    finally:
        kernel.CloseHandle(info.process)


def main():
    parser = argparse.ArgumentParser(description="HSR-Auto PC 背景執行")
    parser.add_argument("--build-only", type=Path, help="只編譯主機，不啟用子會話或執行遊戲")
    args = parser.parse_args()
    if args.build_only:
        build(args.build_only)
        return 0
    # New folder for each launch; no cached executable or automatic downloads.
    with tempfile.TemporaryDirectory(prefix="hsr-pc-background-") as folder:
        executable = build(Path(folder) / "HSR-Background.exe")
        return elevated(executable, [sys.executable, str(ROOT)])


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"背景主機無法啟動：{error}", file=sys.stderr)
        raise SystemExit(2)

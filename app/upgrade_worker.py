"""Windows portable update. Move only package-owned paths, leave userdata in place."""
import ctypes
from pathlib import Path
import os
import ntpath
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile

PARTS = ("app", "data", "desktop", "docs", "dotnet", "licenses", "mfa", "runtime", "tools",
         "start.bat", "LICENSE", "README.md", "PC-Background.cmd")
REQUIRED = ("start.bat", "app/desktop_main.py", "app/release.txt", "mfa/MFAAvalonia.exe",
            "mfa/MFAAvalonia.dll", "runtime/pythonw.exe", "dotnet/dotnet.exe")


def unpack(archive, dest, tag):
    with zipfile.ZipFile(archive) as bundle:
        names = set()
        size = 0
        for entry in bundle.infolist():
            path = entry.filename.rstrip("/")
            parts = path.split("/")
            size += entry.file_size
            if (parts[0] not in PARTS or any(not p or p in (".", "..") or p.endswith((" ", "."))
                    or "\\" in p or ":" in p or ntpath.isreserved(p) for p in parts)
                    or stat.S_ISLNK(entry.external_attr >> 16) or path.casefold() in names
                    or size > 4 * 1024**3 or len(names) > 100000):
                raise ValueError("invalid path")
            names.add(path.casefold())
        if not {name.casefold() for name in REQUIRED}.issubset(names):
            raise ValueError("incomplete package")
        if "v" + bundle.read("app/release.txt").decode("ascii").strip() != tag:
            raise ValueError("wrong version")
        bundle.extractall(dest)
    if not all((dest / part).exists() for part in PARTS):
        raise ValueError("missing components")


def prepare(root, archive, tag):
    if (root / ".git").exists() or not (root / "runtime/python313._pth").is_file():
        raise ValueError("not a portable installation")
    work = Path(tempfile.mkdtemp(prefix=".hsr-stage-", dir=root))
    try:
        unpack(archive, work / "new", tag)
        runner = work / "worker"
        runner.mkdir()
        for path in (root / "runtime").iterdir():
            if path.is_file() and path.suffix.lower() in (".exe", ".zip", ".pyd", ".dll"):
                shutil.copy2(path, runner)
        (runner / "python313._pth").write_text("python313.zip\n.\n", "ascii")
        shutil.copy2(Path(__file__), runner / "upgrade_worker.py")
        return work
    except Exception:
        shutil.rmtree(work, ignore_errors=True)
        raise


def launch(work):
    runner = work / "worker"
    subprocess.Popen([str(runner / "pythonw.exe"), "-B", str(runner / "upgrade_worker.py"),
                      str(os.getpid())], cwd=runner)


def replace(root, work, start):
    new = work / "new"
    backup = Path(tempfile.mkdtemp(prefix=".hsr-backup-", dir=root))
    moved, applied = [], []
    try:
        config = root / "mfa/config"
        if config.is_dir():
            shutil.copytree(config, new / "mfa/config", dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("config.template.json"))
        for name in PARTS:
            if (root / name).exists():
                (root / name).rename(backup / name)
                moved.append(name)
            (new / name).rename(root / name)
            applied.append(name)
        start(root)
    except Exception:
        for name in reversed(applied):
            (root / name).rename(new / name)
        for name in reversed(moved):
            (backup / name).rename(root / name)
        raise
    return backup


def restart(root):
    process = subprocess.Popen([str(root / "runtime/pythonw.exe"), "-X", "utf8", "-B",
                                str(root / "app/desktop_main.py")], cwd=root)
    try:
        process.wait(timeout=6)
    except subprocess.TimeoutExpired:
        return
    raise RuntimeError("啟動失敗")


if __name__ == "__main__":
    work = Path(__file__).resolve().parents[1]
    root = work.parent
    if not work.name.startswith(".hsr-stage-") or not (work / "new/app/release.txt").is_file():
        sys.exit(1)
    try:
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = wintypes.HANDLE
        handle = kernel.OpenProcess(0x100000, False, int(sys.argv[1]))
        if handle:
            try:
                if kernel.WaitForSingleObject(wintypes.HANDLE(handle), 60000) != 0:
                    raise TimeoutError()
            finally:
                kernel.CloseHandle(wintypes.HANDLE(handle))
        elif ctypes.get_last_error() != 87:
            raise OSError("cannot wait for application")
        replace(root, work, restart)
    except Exception:
        ctypes.windll.user32.MessageBoxW(None, "未能完成更新。請關閉其他調度台，檢查備份並重新開啟 start.bat。",
                                        "星鐵調度台", 16)
        sys.exit(1)
    (root / ".hsr-update.zip").unlink(missing_ok=True)

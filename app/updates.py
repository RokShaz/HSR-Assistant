"""Manual GitHub updates and the optional MirrorChyan version check."""
import hashlib
import json
import re
from urllib.parse import urlencode, quote
from urllib.request import urlopen

from core import VERSION

# 僅在官方核准後依交付資料填入 (RID, os, arch)，正式與測試須獨立。
RESOURCES = {}


def version(value):
    if not isinstance(value, str) or not re.fullmatch(r"v?[0-9]{1,6}(?:\.[0-9]{1,6}){1,3}", value):
        raise ValueError("version")
    parts = tuple(map(int, value.lstrip("v").split(".")))
    return parts + (0,) * (4 - len(parts))


def verify_package(stream, digest):
    if not isinstance(digest, str) or not re.fullmatch("[0-9a-fA-F]{64}", digest):
        return False
    return hashlib.file_digest(stream, "sha256").hexdigest() == digest.lower()


def check(kind, channel="beta"):
    fallback = "請到 GitHub 查看最新建置。"
    resource = RESOURCES.get((kind, channel))
    if not resource or channel not in ("stable", "beta") or kind not in ("phone", "desk"):
        return "MirrorChyan 尚未接入。" + fallback
    rid, system, arch = resource
    if not rid or any(key != (kind, channel) and entry[0] == rid for key, entry in RESOURCES.items()):
        return "更新來源未分開。" + fallback
    query = urlencode(dict(os=system, arch=arch, channel=channel, current_version="",
                           cdk="", user_agent="hsrauto_" + kind))
    url = "https://mirrorchyan.com/api/resources/" + quote(rid, safe="") + "/latest?" + query
    try:
        with urlopen(url, timeout=8) as response:
            result = json.loads(response.read(262145))
        data = result["data"]
        if result["code"] != 0 or (data["channel"], data.get("os") or "", data.get("arch") or "") != (channel, system, arch):
            return fallback
        latest = data["version_name"]
        if version(latest) <= version(VERSION):
            return "目前沒有更新的版本。"
        return f"找到新版 {latest}。" + fallback
    except (OSError, ValueError, KeyError, TypeError):
        return "無法確認版本。" + fallback


# Explicit, user-initiated updates from this repository. Never accept an installer URL from the UI.
import os
from pathlib import Path
import threading
from urllib.request import Request
from core import Problem

REPOSITORY = "RokShaz/HSR-Assistant"
FEED = f"https://api.github.com/repos/{REPOSITORY}/releases?per_page=30"
PACKAGES = {"desk": "HSR-Auto-Windows-x64.zip", "phone": "HSR-Auto-Android-arm64.apk"}


def order(tag):
    match = re.fullmatch(r"v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})(?:-beta\.(\d{1,6}))?", tag)
    if not match:
        raise ValueError("tag")
    major, minor, patch, beta = match.groups()
    return int(major), int(minor), int(patch), beta is None, int(beta or 0)


def choose(releases, kind, current):
    wanted = PACKAGES[kind]
    installed = order(current)
    choices = []
    for item in releases:
        tag = item.get("tag_name")
        if item.get("draft") or not isinstance(tag, str) or not tag.startswith("v"):
            continue
        try:
            key = order(tag)
        except ValueError:
            continue
        if key <= installed or installed[3] and not key[3]:
            continue
        assets = [a for a in item.get("assets", []) if a.get("name") == wanted]
        if len(assets) != 1:
            continue
        asset = assets[0]
        digest = asset.get("digest") or ""
        size = asset.get("size")
        url = f"https://github.com/{REPOSITORY}/releases/download/{tag}/{wanted}"
        if (asset.get("browser_download_url") != url or asset.get("state") != "uploaded"
                or not re.fullmatch("sha256:[a-f0-9]{64}", digest)
                or not isinstance(size, int) or not 0 < size <= 1024**3):
            raise ValueError("invalid release asset")
        choices.append((key, dict(tag=tag, digest=digest[7:], size=size, url=url)))
    return max(choices, key=lambda pair: pair[0])[1] if choices else None


def fetch(url, offset=0):
    headers = {"User-Agent": "HSR-Assistant-Updater"}
    if offset:
        headers["Range"] = f"bytes={offset}-"
    response = urlopen(Request(url, headers=headers), timeout=35)
    from urllib.parse import urlsplit
    dest = urlsplit(response.geturl())
    if dest.scheme != "https" or dest.hostname not in {
            "github.com", "api.github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}:
        response.close()
        raise ValueError("unexpected host")
    return response


def save_package(response, target, asset, report):
    import tempfile
    received = 0
    digest = hashlib.sha256()
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
        temp = Path(stream.name)
        try:
            while block := response.read(256 * 1024):
                received += len(block)
                if received > asset["size"]:
                    raise ValueError("oversize")
                digest.update(block)
                stream.write(block)
                report(received * 100 // asset["size"])
            stream.close()
            if received != asset["size"] or digest.hexdigest() != asset["digest"]:
                raise ValueError("digest")
            os.replace(temp, target)
        finally:
            stream.close()
            temp.unlink(missing_ok=True)


def download_package(target, asset, report):
    """Resume only bytes belonging to this digest. Never install a partial file."""
    import errno
    from http.client import IncompleteRead
    from urllib.error import HTTPError

    size, checksum = asset["size"], asset["digest"]
    partial = target.with_name(target.name + "." + checksum + ".part")
    if partial.is_symlink() or (partial.exists() and partial.stat().st_nlink != 1):
        raise PermissionError("invalid partial file")
    for old in target.parent.glob(target.name + ".*.part"):
        if old != partial and re.fullmatch(re.escape(target.name) + r"\.[a-f0-9]{64}\.part", old.name):
            old.unlink(missing_ok=True)
    for attempt in range(3):
        received = partial.stat().st_size if partial.exists() else 0
        if received > size:
            partial.unlink()
            received = 0
        try:
            if received < size:
                with (fetch(asset["url"], received) if received else fetch(asset["url"])) as source:
                    if getattr(source, "status", 200) == 206:
                        if source.headers.get("Content-Range") != f"bytes {received}-{size-1}/{size}":
                            partial.unlink(missing_ok=True)
                            raise ValueError("range")
                    else:
                        # The server ignored Range. Never append a second full file.
                        received = 0
                    with partial.open("ab" if received else "wb") as output:
                        while block := source.read(256 * 1024):
                            received += len(block)
                            if received > size:
                                raise ValueError("oversize")
                            output.write(block)
                            report(received * 100 // size, attempt)
                if received != size:
                    raise ConnectionError("truncated")
            with partial.open("rb") as stream:
                if not verify_package(stream, checksum):
                    raise ValueError("digest")
            os.replace(partial, target)
            return
        except ValueError:
            partial.unlink(missing_ok=True)
            raise
        except HTTPError as error:
            error.close()
            if error.code == 416:
                partial.unlink(missing_ok=True)
            elif error.code not in (408, 500, 502, 503, 504):
                raise
            if attempt == 2:
                raise
        except (OSError, IncompleteRead) as error:
            if getattr(error, "errno", None) in (errno.ENOSPC, errno.EACCES, errno.EROFS):
                raise
            if attempt == 2:
                raise ConnectionError("interrupted") from error


def download_error(error):
    import errno
    from urllib.error import HTTPError
    if isinstance(error, HTTPError):
        return f"GitHub 下載失敗（HTTP {error.code}），請稍後重試。"
    if getattr(error, "errno", None) == errno.ENOSPC:
        return "儲存空間不足，請騰出空間後重試。"
    if isinstance(error, PermissionError):
        return "無法寫入更新檔，請檢查安裝目錄。"
    if isinstance(error, ConnectionError):
        return "傳輸中斷，請檢查網路後再次下載同一版本，將嘗試續傳。"
    if isinstance(error, ValueError):
        return {"digest":"SHA-256 不符，已丟棄下載檔，請重新檢查更新。",
                "range":"伺服器回傳的續傳範圍不符，請重新下載。",
                "oversize":"檔案超過發行大小，已停止下載。",
                "unexpected host":"下載網址不在允許清單，已停止下載。"}.get(str(error), "安裝包無效，請重新檢查更新。")
    return "無法儲存更新，請檢查裝置儲存空間後重試。"


class Updater:
    def __init__(self, engine):
        self.engine = engine
        self.phone = engine.kind == "phone"
        self.root = Path(engine.root) if isinstance(engine.root, (str, os.PathLike)) else Path(".")
        marker = self.root / ("release.txt" if self.phone else "app/release.txt")
        self.current = marker.read_text("ascii").strip() if marker.is_file() else ""
        self.target = self.root / ("update.apk" if self.phone else ".hsr-update.zip")
        self.asset = None
        self.lock = threading.Lock()
        self.set("idle", "按檢查更新，從 GitHub 查詢此平台的新版本。")

    def set(self, phase, message, percent=0):
        self.state = dict(current=self.current, phase=phase, message=message, percent=percent,
                          latest=self.asset["tag"] if self.asset else "")

    def command(self, action):
        with self.lock:
            phase = self.state["phase"]
            if phase in ("checking", "downloading", "installing", "restart"):
                raise Problem("正在處理更新。")
            if not self.current:
                raise Problem("這個版本沒有發行資訊。")
            if action == "check":
                self.asset = None
                self.set("checking", "正在查詢 GitHub…")
            elif action == "download" and phase == "available":
                self.set("downloading", "正在下載…")
            elif action == "install" and phase == "ready":
                with self.engine.lock:
                    if self.engine.busy() or getattr(self.engine, "rung", False):
                        raise Problem("請先停止任務或倒數。")
                    if self.phone and self.engine._screen_status() in ("active", "lost"):
                        raise Problem("請先儲存遊戲進度並關閉虛擬螢幕。")
                    if not self.phone and not getattr(self.engine, "desktop_ui", False):
                        raise Problem("請從 start.bat 開啟桌面版後再更新。")
                    self.engine.installing = True
                self.set("installing", "正在重新驗證安裝包…")
            else:
                raise Problem("請重新檢查版本。")
            threading.Thread(target=self.run, args=(action,), daemon=True).start()

    def run(self, action):
        try:
            if action == "check":
                with fetch(FEED) as source:
                    self.asset = choose(json.loads(source.read(4194304)), self.engine.kind, self.current)
                if self.asset:
                    size = self.asset["size"] / 1048576
                    self.set("available", f"可更新至 {self.asset['tag']}（{size:.1f} MiB）。")
                else:
                    self.set("current", "目前已是最新版本。")
            elif action == "download":
                def progress(pct, attempt):
                    prefix = f"重新連線 {attempt}/2，" if attempt else ""
                    self.set("downloading", prefix + f"正在下載 {pct}%", pct)
                download_package(self.target, self.asset, progress)
                self.set("ready", "SHA-256 驗證通過，可以安裝。", 100)
            else:
                with self.target.open("rb") as stream:
                    if not verify_package(stream, self.asset["digest"]):
                        raise ValueError("package changed")
                if self.phone:
                    message = str(self.engine.bridge.installUpdate())
                    self.engine.installing = False
                    self.set("ready", message, 100)
                else:
                    self.engine.pending_update = self.engine.prepare_upgrade(self.root, self.target, self.asset["tag"])
                    self.set("restart", "已備妥，請關閉桌面主視窗以套用更新。", 100)
        except Exception as error:
            self.engine.installing = False
            self.set("error", {"check":"無法從 GitHub 取得版本，請稍後重試。",
                               "download":download_error(error),
                               "install":"驗證或安裝失敗，原版本已保留。請重新檢查更新。"}[action])


def updater(engine):
    if "_updates" not in vars(engine):
        vars(engine).setdefault("_updates", Updater(engine))
    return vars(engine)["_updates"]

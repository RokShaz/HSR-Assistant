"""手動檢查完整包。未核准時不向外連線，下載仍由GitHub 處理。"""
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

"""手機版的本機紀錄清單與精簡分享。摘要只從所選紀錄取得預先定義的欄位。"""
import hashlib
import json
from pathlib import Path
import re
import tempfile
import zipfile
import zlib
from datetime import datetime

from core import Problem

NAME = re.compile(r"hsr-report-([0-9]{8}-[0-9]{6})(-stopped)?\.zip")
STATES = {"running": "當時進行中", "waiting": "尚未開始", "success": "已完成",
          "failed": "未成功", "skipped": "已略過", "stopped": "已停止"}
LIMIT = 5
MAX_JSON = 2 * 1024 * 1024


def _info(folder, name):
    match = NAME.fullmatch(name) if isinstance(name, str) else None
    if not match:
        raise Problem("找不到這份紀錄")
    path = folder / name
    try:
        stamp = datetime.strptime(match[1], "%Y%m%d-%H%M%S")
        if folder.is_symlink() or path.is_symlink() or not path.is_file():
            raise Problem("這份紀錄已經不在了，請重新選擇")
        st = path.stat()
    except (ValueError, OSError) as exc:
        raise Problem("無法取得這份紀錄，請重新選擇") from exc
    # 只在本機核對預覽與分享時是否仍是同一份檔案。
    identity = f"{name}/{st.st_ino}/{st.st_mtime_ns}/{st.st_size}"
    return {"name": name, "date": stamp.strftime("%Y/%m/%d %H:%M:%S"), "size": st.st_size,
            "kind": "中斷紀錄" if match[2] else "執行紀錄",
            "revision": hashlib.sha256(identity.encode()).hexdigest()}


def recent(folder):
    if folder.is_symlink() or not folder.is_dir():
        return []
    entries = []
    for path in sorted(folder.glob("hsr-report-*.zip"), reverse=True):
        try:
            entries.append(_info(folder, path.name))
        except Problem:
            continue
        if len(entries) == LIMIT:
            break
    return entries


def _read(archive, name):
    # 不解壓整份紀錄，也不讀取圖片、日誌檔或崩潰傾印。
    if archive.getinfo(name).file_size > MAX_JSON:
        raise Problem("這份紀錄的文字太多，無法產生摘要")
    data = json.loads(archive.read(name).decode("utf-8"))
    if not isinstance(data, dict):
        raise Problem("這份紀錄不完整，無法產生摘要")
    return data


def _summary(archive, info, tasks):
    if info["kind"] == "中斷紀錄":
        record = _read(archive, "going.json")
        version = _read(archive, "about.json").get("app")
    else:
        record = _read(archive, "run.json")["about"]
        if not isinstance(record, dict):
            raise ValueError
        version = record.get("app")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]{1,3}\.[0-9]{1,3}(?:\.[0-9]{1,3})?", version):
        version = "未知"
    # 只接受程式內建的名稱，忽略原始標題、裝置、錯誤內容、角色、OCR 文字與遊戲識別碼。
    titles = {key: title for key, (title, _, _) in tasks.items()}
    known = set(titles.values())
    for _, steps, _ in tasks.values():
        if isinstance(steps, (list, tuple)):
            known.update(steps)
    steps = record.get("steps")
    if not isinstance(steps, list) or len(steps) > 64 or not all(isinstance(s, dict) for s in steps):
        raise ValueError
    return {"版本": version, "類型": info["kind"], "任務": titles.get(record.get("task"), "其他任務"),
            "步驟": [{"項目": s.get("name") if s.get("name") in known else "其他步驟",
                      "狀態": STATES.get(s.get("state"), "未知")} for s in steps]}


def preview(folder, name, tasks):
    """summary 是 None 代表整理不出摘要（舊版的紀錄、寫到一半就斷掉），這時仍然可以分享完整檔。"""
    info = _info(folder, name)
    try:
        with zipfile.ZipFile(folder / name) as archive:
            summary = _summary(archive, info, tasks)
    except (Problem, OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError, EOFError, zipfile.BadZipFile, zlib.error):
        summary = None
    if _info(folder, name)["revision"] != info["revision"]:
        raise Problem("紀錄已更新，請重新預覽")
    return {**info, "summary": summary}


def prepare_share(folder, request, tasks):
    """使用者預覽後才呼叫。精簡版只包含畫面中列出的摘要欄位。"""
    name, mode = request.get("name"), request.get("mode")
    if _info(folder, name)["revision"] != request.get("revision"):
        raise Problem("紀錄已變更，請重新預覽")
    if mode == "full" and request.get("confirmed") is True:
        return folder / name
    if mode != "summary":
        raise Problem("請先選擇分享摘要，或確認要分享完整紀錄")
    item = preview(folder, name, tasks)
    if item["revision"] != request.get("revision"):
        raise Problem("紀錄已變更，請重新預覽")
    if item["summary"] is None:
        raise Problem("這份紀錄整理不出摘要，可以改成分享完整檔")
    body = json.dumps(item["summary"], ensure_ascii=False, indent=2).encode()
    # 不重複使用同一檔名，避免分享選單尚未讀取時就被下一份覆蓋。
    path = folder / ("hsr-summary-" + hashlib.sha256(body).hexdigest() + ".zip")
    with tempfile.NamedTemporaryFile(dir=folder, suffix=".tmp", delete=False) as file:
        temp = Path(file.name)
    try:
        with zipfile.ZipFile(temp, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("summary.json", body)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    # 只整理本功能產生的摘要，保留原始報告及尚在分享的最新一份。
    try:
        previous = [p for p in folder.glob("hsr-summary-*.zip") if p != path and not p.is_symlink()
                    and re.fullmatch(r"hsr-summary-[0-9a-f]{64}\.zip", p.name) and p.is_file()]
        for old in sorted(previous, key=lambda p: p.stat().st_mtime_ns, reverse=True)[LIMIT - 1:]:
            old.unlink(missing_ok=True)
    except OSError:
        pass
    return path

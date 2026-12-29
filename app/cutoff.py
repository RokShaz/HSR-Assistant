"""手機版跑到一半 App 整個被關掉時用的：看系統記的原因、換成白話、決定要不要自己接著跑。"""
import json
import zipfile
import time
from pathlib import Path

FRESH, TRIES, CALM = 180, 3, 600      # 幾秒內才自己接著跑；連續最多幾次；撐過幾秒就重新算次數
USER, UPDATE = (10, 11), (15, 16)     # 玩家自己關掉的、剛更新 App 的不要自己跑起來
WHY = {3: "手機的記憶體不夠，系統把 App 關掉了", 4: "App 出錯閃退了", 5: "App 裡的元件閃退了", 6: "App 太久沒有回應，被系統關掉了",
       9: "用掉太多運算，被系統關掉了", 10: "App 被手動關掉了", 11: "App 被手動關掉了", 15: "App 剛更新過", 16: "App 剛更新過",
       17: "App 用的記憶體超過上限，被系統關掉了"}


def cause(exits, beat):
    """(原因代碼, 給玩家看的話)。exits 是系統記的最近幾次結束，beat 是最後一次還活著的時間（秒）。"""
    # 名字有冒號的是網頁元件的小程序，它收掉很正常，不是 App 停掉的原因
    rows = [row for row in exits if isinstance(row, dict) and row.get("at", 0) / 1000 >= beat - 5 and ":" not in str(row.get("process"))]
    if not rows:
        return 0, "系統把 App 關掉了，沒有留下原因"
    row = min(rows, key=lambda r: r["at"])                     # 跑到一半斷掉的是最早的那一次，後面的是重開之後的事
    code = 17 if "MemoryLimiter" in str(row.get("about")) else row.get("reason", 0)
    return code, WHY.get(code, "系統把 App 關掉了")


def read(path, most=200_000):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")[-most:]
    except OSError:
        return ""


def pictures(folder, since=0, most=40):
    """停掉之前最後幾十張縮時畫面，{檔名: PNG}。since：那一趟什麼時候開始的；更早的是別趟留下來、當時刪不掉的，不放進來。"""
    found = []
    try:
        for path in Path(folder).glob("*.png"):
            try:
                if path.stat().st_mtime >= since:
                    found.append(path)
            except OSError:
                pass
    except OSError:
        pass
    pack = {}
    for path in sorted(found)[-most:]:
        try:
            pack["lapse/" + path.name] = path.read_bytes()
        except OSError:
            pass
    return pack


def bundle(folder, parts):
    """把斷掉那一次留下的東西包成紀錄檔，回傳檔名。parts 是 {檔名: 內容}。"""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"hsr-report-{time.strftime('%Y%m%d-%H%M%S')}-stopped.zip"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as pack:
        for name, content in parts.items():
            if content:
                pack.writestr(name, content if isinstance(content, (str, bytes)) else json.dumps(content, ensure_ascii=False, indent=1, default=str))
    return path.name

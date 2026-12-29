"""和三月七小助手對接：找到它、讀狀態、寫設定、執行與停止任務。

只用它公開給腳本的介面（m7a.exe 與 config.yaml），不碰遊戲程式、不改遊戲檔案。
"""
import hashlib
import io
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "vendor"))
from ruamel.yaml import YAML  # noqa: E402

import planner as P  # noqa: E402
from core import Problem  # noqa: E402

WINDOWS = os.name == "nt"
NO_WINDOW = 0x08000000 if WINDOWS else 0
RELEASE_API = "https://api.github.com/repos/moesnow/March7thAssistant/releases/latest"
RELEASE_PAGE = "https://github.com/moesnow/March7thAssistant/releases/latest"
RUN_ID = re.compile(r"\d{8}-\d{6}-[0-9a-f]{4}")

EXIT = {
    0: "完成",
    1: "三月七回報這次沒有全部完成",
    2: "三月七不接受這個指令，可能是版本太舊，請先更新三月七",
    3: "還沒同意三月七的免責聲明：請在電腦上打開 March7th Launcher，自己讀過並確認一次",
    4: "三月七已經在跑別的任務",
    5: "沒有拿到管理員權限：請在電腦的權限視窗按「是」",
    6: "已停止",
}
STEP_TW = {
    "prepare": "日常準備", "redemption": "兌換碼", "relic_cleanup": "遺器清理", "build_target": "培養目標",
    "support": "查詢支援實訓", "activity": "活動", "echo": "歷戰餘響", "power": "清體力", "resin": "合成自塑塵脂",
    "ember": "餘燼兌換", "weekly_currencywars": "貨幣戰爭", "weekly_divergent": "差分宇宙", "fight": "鋤大地",
    "divergent_count": "差分宇宙", "universe": "模擬宇宙", "forgottenhall": "混沌回憶", "purefiction": "虛構敘事",
    "apocalyptic": "末日幻影", "lc3": "光錐疊加", "reward": "領取獎勵", "reward_quest": "實訓獎勵", "daily": "每日實訓",
    "wrap_up": "收尾領獎", "currencywars": "貨幣戰爭", "divergent": "差分宇宙", "unknowable": "不可知域",
    "kitchen": "歡鬧廚房", "character_export": "讀取角色", "main": "全部玩法", "routine": "日常", "game": "啟動遊戲",
}
TRAILBLAZER = {"毁灭": "Destruction", "存护": "Preservation", "同谐": "Imaginary", "记忆": "Remembrance", "欢愉": "Elation"}
FIXED_KEYS = {"1001": "March7th", "1224": "March7thImaginary"}


def _yaml():
    yaml = YAML()
    yaml.width = 4096
    return yaml


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError):
        return None


def registry_file():
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    return Path(base) / "March7thAssistant" / "installs.json"


def default_target():
    return Path(os.path.expanduser("~")) / "Games" / "March7thAssistant"


def find_install(preferred=None):
    """先看玩家指定的位置，再看三月七自己登記的位置，最後看預設位置。不搜尋整個硬碟。"""
    data = _read_json(registry_file())
    listed = [i.get("path") for i in (data or {}).get("installs", ()) if isinstance(i, dict)] if isinstance(data, dict) else []
    for path in [preferred, *listed, default_target()]:
        if path and (Path(path) / "m7a.exe").is_file():
            return Path(path)
    return None


def _fill(old, new):
    """長度相同的清單就地改值，附在項目後面的註解才不會不見。"""
    if not (isinstance(old, list) and isinstance(new, list) and len(old) == len(new) and new):
        return False
    for index, value in enumerate(new):
        if not _fill(old[index], value):
            old[index] = value
    return True


def _same(old, new):
    """要寫的內容是不是已經在設定裡了；字典只比對要改的那幾項。"""
    if isinstance(old, dict) and isinstance(new, dict):
        return all(key in old and old[key] == value for key, value in new.items())
    return old == new


class March7th:
    def __init__(self, folder):
        self.folder = Path(folder)
        self._status, self._read_at, self._runs_dir = None, 0.0, None

    def command(self, *args):
        from child_session import guard, SessionError
        try:
            guard()
        except SessionError as error:
            raise Problem(str(error)) from error
        return [str(self.folder / "m7a.exe"), *args]

    # ---- 狀態 ----

    def status(self, max_age=6.0):
        if self._status is not None and time.monotonic() - self._read_at < max_age:
            return self._status
        try:
            done = subprocess.run(self.command("--status"), cwd=self.folder, capture_output=True, timeout=60,
                                  creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
            text = done.stdout.decode("utf-8", "replace")
            self._status = json.loads(text[text.index("{"):text.rindex("}") + 1])
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            raise Problem(f"讀不到三月七的狀態，請先打開一次三月七再試（{type(error).__name__}）") from error
        self._read_at, self._runs_dir = time.monotonic(), self._status.get("runs_dir")
        return self._status

    def forget(self):
        self._status = None

    def ready(self):
        """能不能跑任務。不能的話丟出寫明怎麼辦的 Problem。"""
        status = self.status(0)
        if not status.get("first_run_completed"):
            raise Problem(EXIT[3])
        if not status.get("cloud_game_enable") and not status.get("game_path_exists"):
            raise Problem("三月七找不到遊戲：請打開三月七，在「設定 → 遊戲與啟動」選遊戲的 StarRail.exe")
        if status.get("active_run"):
            raise Problem(EXIT[4])
        return status

    # ---- 資料表 ----

    def table(self, name):
        return _read_json(self.folder / "assets" / "config" / name) or {}

    def domains(self):
        return P.Domains(self.table("instance_drops.json"), self.table("instance_names.json"))

    def characters(self):
        path = self.status().get("characters_file")
        return _read_json(path) if path else None

    def avatar_keys(self, guide):
        """{攻略編號: 三月七用的頭像名稱}，以及每個角色可以選的造型 {編號: [(名稱, 顯示文字)]}。"""
        names, keys, skins = self.table("character_names.json"), dict(FIXED_KEYS), {}
        cn = {P.norm(c["cn"]): cid for cid, c in guide["characters"].items()
              if not cid.startswith("80") and cid not in FIXED_KEYS}
        for key, label in names.items():
            if P.norm(label) in cn:
                keys[cn[P.norm(label)]] = key
        owner = {key: cid for cid, key in keys.items()}
        for key, label in names.items():
            if key not in owner and not key.startswith(("Caelum", "Stelle")):
                base = max((k for k in owner if key.startswith(k)), key=len, default=None)
                if base:
                    skins.setdefault(owner[base], []).append((key, label))
        return keys, skins

    def has_avatar(self, key):
        return (self.folder / "assets" / "images" / "share" / "character" / f"{key}.png").is_file()

    # ---- 設定檔 ----

    def config_path(self):
        return Path(self.status()["config_file"])

    def read_config(self):
        try:
            with open(self.config_path(), encoding="utf-8") as file:
                return _yaml().load(file) or {}
        except OSError as error:
            raise Problem("讀不到三月七的設定檔，請先打開一次三月七") from error

    def write_config(self, changes, backup_dir):
        """只改指定的項目，其餘內容與註解原樣保留。第一次改之前先留一份原始備份。"""
        path = self.config_path()
        config = self.read_config()
        changed = [key for key, value in changes.items() if not _same(config.get(key), value)]
        if not changed:
            return []
        backup_dir = Path(backup_dir)
        backup_dir.mkdir(parents=True, exist_ok=True)
        original, touched, content = backup_dir / "config-original.yaml", backup_dir / "changed-keys.json", path.read_bytes()
        if not original.exists():
            original.write_bytes(content)
            touched.unlink(missing_ok=True)
        touched.write_text(json.dumps(sorted({*(_read_json(touched) or ()), *changed})), encoding="utf-8")
        (backup_dir / f"config-{datetime.now():%Y%m%d-%H%M%S}.yaml").write_bytes(content)
        for old in sorted(backup_dir.glob("config-2*.yaml"))[:-10]:
            old.unlink(missing_ok=True)
        for key, value in changes.items():
            if isinstance(value, dict) and isinstance(config.get(key), dict):
                config[key].update(value)
            elif not _fill(config.get(key), value):
                config[key] = value
        text = io.StringIO()
        _yaml().dump(config, text)
        self._replace(path, text.getvalue().encode("utf-8"))
        return changed

    @staticmethod
    def _replace(path, content):
        """先寫到旁邊的暫存檔，讀回來確定沒壞再換上去，中途出錯也不會弄壞原本的設定。"""
        temporary = None
        try:
            handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".hsr-", suffix=".yaml")
            with os.fdopen(handle, "wb") as file:
                file.write(content)
            with open(temporary, encoding="utf-8") as file:
                if not isinstance(_yaml().load(file), dict):
                    raise Problem("設定檔寫入後檢查失敗，沒有更動原本的設定")
            for attempt in range(6):
                try:
                    os.replace(temporary, path)
                    return
                except PermissionError:
                    if attempt == 5:
                        raise
                    time.sleep(.15)
        except OSError as error:
            raise Problem(f"寫不進三月七的設定檔：{error.strerror or error}") from error
        finally:
            if temporary and os.path.exists(temporary):
                os.unlink(temporary)

    def restore_config(self, backup_dir):
        """只把調度台改過的項目改回第一次改之前的值，玩家後來自己在三月七改的其他設定不動。"""
        original, touched = Path(backup_dir) / "config-original.yaml", Path(backup_dir) / "changed-keys.json"
        if not original.exists():
            raise Problem("還沒有改過三月七的設定，不用還原")
        path = self.config_path()
        with open(original, encoding="utf-8") as file:
            old = _yaml().load(file) or {}
        config = self.read_config()
        (Path(backup_dir) / f"config-{datetime.now():%Y%m%d-%H%M%S}.yaml").write_bytes(path.read_bytes())
        for key in _read_json(touched) or list(old):
            if key in old:
                config[key] = old[key]
            else:
                config.pop(key, None)
        text = io.StringIO()
        _yaml().dump(config, text)
        self._replace(path, text.getvalue().encode("utf-8"))
        original.unlink()
        touched.unlink(missing_ok=True)

    # ---- 執行 ----

    def run(self, task, on_line, on_start=lambda process: None, on_run=lambda run_id: None):
        """執行任務並即時回報輸出，回傳結束代碼。"""
        from child_session import Watch, SessionError
        watch = Watch()
        command = self.command(task, "--after-finish", "None")
        env = dict(os.environ, M7A_RUN_TRIGGER="script")
        try:
            process = subprocess.Popen(command, cwd=self.folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       stdin=subprocess.DEVNULL, creationflags=NO_WINDOW, env=env)
        except OSError as error:
            raise Problem(f"啟動三月七失敗：{error.strerror or error}") from error
        found = False

        def receive(raw):
            nonlocal found
            line = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", raw.decode("utf-8", "replace")).rstrip()
            if not found and (match := RUN_ID.search(line)):
                found = True
                on_run(match.group(0))
            if line.strip():
                on_line(line)

        stop_reader = threading.Event()
        try:
            on_start(process)
            if watch.deadline is None:
                for raw in process.stdout:
                    receive(raw)
                return process.wait()
            # A descendant may leave stdout open after the CLI exits; do not
            # block the watchdog on reading output or waiting indefinitely.
            out = queue.Queue(maxsize=256)

            def enqueue(item):
                while not stop_reader.is_set():
                    try:
                        out.put(item, timeout=.5)
                        return
                    except queue.Full:
                        pass

            def reader():
                try:
                    for raw in process.stdout:
                        if stop_reader.is_set():
                            break
                        enqueue(raw)
                except OSError:
                    enqueue(SessionError("背景助手輸出中斷"))
                finally:
                    enqueue(None)
                    process.stdout.close()

            threading.Thread(target=reader, daemon=True).start()
            exited_at = None
            while True:
                watch.check()
                if process.poll() is not None and exited_at is None:
                    exited_at = time.monotonic()
                try:
                    item = out.get(timeout=.5)
                except queue.Empty:
                    if exited_at is not None and time.monotonic() - exited_at > 3:
                        raise SessionError("背景助手已結束但輸出仍開啟，請核對其餘程序")
                    continue
                if isinstance(item, SessionError):
                    raise item
                if item is None:
                    while process.poll() is None:
                        watch.check()
                        time.sleep(.25)
                    return process.returncode
                receive(item)
        except BaseException:
            if watch.deadline is not None and process.poll() is None:
                # Only terminate the CLI that this run owns; do not globally
                # kill game/assistant processes or retry uncertain actions.
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
            raise
        finally:
            stop_reader.set()
            self.forget()

    def control(self, action):
        done = subprocess.run(self.command("--control", "current", action), cwd=self.folder, capture_output=True,
                              timeout=60, creationflags=NO_WINDOW, stdin=subprocess.DEVNULL)
        self.forget()
        return done.returncode == 0

    def record(self, run_id):
        """三月七的執行紀錄：跑到哪一步、每步成功與否。"""
        if not run_id or not RUN_ID.fullmatch(run_id):
            return None
        # 位置不會變，記住就好：跑遊戲的時候不要一直另外啟動程式去問
        folder = self._runs_dir or self.status(60).get("runs_dir")
        return _read_json(Path(folder) / f"{run_id}.json") if folder else None

    def open_window(self):
        self.command()  # 背景模式先核對會話及其他桌面的助手。
        launcher = self.folder / "March7th Launcher.exe"
        if not launcher.is_file():
            raise Problem("找不到 March7th Launcher.exe")
        if WINDOWS:
            os.startfile(str(launcher), cwd=str(self.folder))  # noqa: S606
        else:
            subprocess.Popen([str(launcher)], cwd=self.folder, stdin=subprocess.DEVNULL)


def progress(record):
    """把執行紀錄整理成介面要用的步驟清單。"""
    if not isinstance(record, dict):
        return None
    done = {step.get("id"): step.get("status") for step in record.get("steps") or () if isinstance(step, dict)}
    planned = []
    for item in record.get("plan") or ():
        key = item.get("id") if isinstance(item, dict) else item
        if isinstance(key, str) and key not in planned:
            planned.append(key)
    order = planned + [key for key in done if key not in planned]
    detail = record.get("detail")
    note = ""
    if isinstance(detail, dict) and record.get("current_step"):
        try:
            note = str(detail.get("msgid", "")).format(**(detail.get("args") or {})).replace("层", "層")
        except (KeyError, IndexError, ValueError):
            note = ""
    return {"now": STEP_TW.get(record.get("current_step"), record.get("current_step")), "note": note,
            "steps": [{"name": STEP_TW.get(key, key), "state": done.get(key, "waiting")} for key in order]}


# ---------- 計畫 → 三月七設定 ----------

def settings_for(plan, march, guide, options):
    """把規劃結果變成三月七的設定項目。回傳 (設定, 提醒)。"""
    modes, notes = options["modes"], []
    domains = march.domains()
    names = domains.names
    changes = {
        "power_enable": modes["power"], "power_plan_keep": False, "power_plan_continue": True,
        "echo_of_war_enable": modes["power"] and modes["echo"],
        "daily_enable": modes["daily"], "reward_enable": True,
        "weekly_divergent_enable": modes["divergent"], "weekly_divergent_bonus_enable": modes["divergent"],
        "currencywars_enable": modes["currencywars"], "currencywars_bonus_enable": modes["currencywars"],
        "fight_enable": modes["fight"],
    }
    farm = plan.get("farm") or {}
    picked = {}
    for kind, entry in ((P.CAVERN, farm.get("cavern")), (P.ORNAMENT, farm.get("ornament")), (P.ECHO, farm.get("echo"))):
        if entry and entry["domain"] in names.get(kind, {}):
            picked[kind] = entry["domain"]
    if picked:
        changes["instance_names"] = picked
    if P.CAVERN in picked:
        changes["instance_type"] = P.CAVERN
    if options["farm"] == "target":
        # 玩家選擇用遊戲內的培養目標：次數交給遊戲算，三月七照目標刷。
        changes.update(build_target_enable=True, power_plan=[],
                       build_target_use_user_instance_when_only_erosion_and_ornament=True)
    else:
        changes.update(build_target_enable=False, power_plan=[
            [item["kind"], item["domain"], item["runs"]] for item in farm.get("plan") or ()
            if item["domain"] in names.get(item["kind"], {})])

    keys, _ = march.avatar_keys(guide)
    for mode, prefix, top in (("moc", "forgottenhall", 12), ("pf", "purefiction", 4), ("as", "apocalyptic", 4)):
        pair = plan["teams"].get(mode) or []
        usable = modes[mode] and plan["ready"].get(mode, False)
        if modes[mode] and not plan["ready"].get(mode, False):
            notes.append(f"{P.MODES[mode]}先不打：能上場的角色還不夠兩隊，或練度太低")
        teams = []
        for team in pair:
            row = []
            for cid in team["members"]:
                key = avatar_key(guide, keys, cid, options)
                if key is None:
                    usable = False
                    notes.append("先選開拓者是穹還是星，三月七才找得到頭像")
                elif not march.has_avatar(key):
                    usable = False
                    notes.append(f"三月七還認不出{guide['characters'][cid]['tw']}，{P.MODES[mode]}先跳過，請更新三月七")
                row.append([key, team["techniques"][cid]])
            teams.append(row)
        changes[f"{prefix}_enable"] = bool(usable)
        if usable:
            changes.update({f"{prefix}_team1": teams[0], f"{prefix}_team2": teams[1], f"{prefix}_level": [1, top]})
    return changes, list(dict.fromkeys(notes))


def avatar_key(guide, keys, cid, options):
    if cid.startswith("80"):
        hero = {"caelus": "Caelum", "stelle": "Stelle"}.get(options.get("trailblazer"))
        return hero and hero + TRAILBLAZER[guide["characters"][cid]["path"]]
    return options.get("skins", {}).get(cid) or keys.get(cid)


# ---------- 安裝 ----------

def install(target, say, opener=urllib.request.urlopen):
    """從官方 GitHub 下載最新正式版，核對 SHA-256 後解壓到新資料夾。不會覆蓋既有安裝。"""
    target = Path(target)
    if target.exists():
        raise Problem(f"資料夾已經存在，不覆蓋：{target}")
    headers = {"User-Agent": "hsr-auto", "Accept": "application/vnd.github+json"}
    try:
        with opener(urllib.request.Request(RELEASE_API, headers=headers), timeout=30) as response:
            release = json.load(response)
    except (OSError, ValueError) as error:
        raise Problem(f"連不上 GitHub，請改用瀏覽器下載：{RELEASE_PAGE}") from error
    assets = [a for a in release.get("assets", ()) if a.get("name") == "March7thAssistant_full.zip"]
    digest = re.fullmatch(r"sha256:([0-9a-fA-F]{64})", (assets[0].get("digest") or "") if len(assets) == 1 else "")
    if release.get("draft") or release.get("prerelease") or not digest:
        raise Problem(f"官方發布頁的格式變了，請改用瀏覽器下載：{RELEASE_PAGE}")
    asset = assets[0]
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".m7a-install-") as work:
        archive, seen, size = Path(work) / "full.zip", 0, int(asset.get("size") or 0)
        check = hashlib.sha256()
        try:
            with opener(urllib.request.Request(asset["browser_download_url"], headers={"User-Agent": "hsr-auto"}),
                        timeout=60) as response, open(archive, "wb") as file:
                while chunk := response.read(1 << 20):
                    file.write(chunk)
                    check.update(chunk)
                    seen += len(chunk)
                    say(f"下載三月七 {release.get('tag_name', '')}：{seen >> 20} / {size >> 20} MB")
        except OSError as error:
            raise Problem("下載中斷，請再試一次") from error
        if check.hexdigest().lower() != digest.group(1).lower():
            raise Problem("下載的檔案和官方公布的不一致，已經丟掉，沒有安裝")
        say("解壓縮…")
        unpacked = Path(work) / "unpacked"
        with zipfile.ZipFile(archive) as bundle:
            for name in bundle.namelist():
                if not (unpacked / name).resolve().is_relative_to(unpacked.resolve()):
                    raise Problem("壓縮檔內容異常，沒有安裝")
            bundle.extractall(unpacked)
        roots = [p.parent for p in unpacked.rglob("March7th Launcher.exe")
                 if (p.parent / "assets" / "config" / "config.example.yaml").is_file()]
        if len(roots) != 1:
            raise Problem("解壓後找不到三月七的程式，沒有安裝")
        shutil.move(str(roots[0]), str(target))
    return target

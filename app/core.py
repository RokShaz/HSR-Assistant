"""電腦版與手機版共用的總管：保存設定、規劃隊伍與養成、依序執行工作。實際怎麼操作遊戲由各自的版本決定。"""
import copy
import json
import os
import re
import secrets
import tempfile
import threading
import time
from collections import deque
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from pathlib import Path

import guide_builder
import planner as P

VERSION = "4.9"
LAB_RULES = 1
AI_MODEL = "claude-haiku-5-5"
DEFAULTS = {
    "modes": {"daily": True, "power": True, "echo": True, "divergent": True, "currencywars": True,
              "moc": True, "pf": True, "as": True, "fight": False, "grow": True, "side": True, "main": True,
              "claims": True, "events": True, "chests": True},
    "farm": "auto", "trailblazer": None, "skins": {}, "pinned": [], "banned": [],
    "weakness": {"moc": [[], []], "pf": [[], []], "as": [[], []]},
    "export_days": 7, "schedule": None, "m7a_path": None, "phone": False,   # 按「用手機遙控」才開放連線
    "story": {"skip": True},                                                # 主線支線要不要跳過劇情
    "read": {"relics": True, "quick": True},                                # 手機版讀角色：每個人的遺器都細讀（關掉只細讀隊伍會用到的）；只重讀有變的人
    "grow": {"scope": "team", "level": True, "cone": True, "trace": True, "relic": True, "enhance": False},
    "ai": {"on": False, "key": "", "model": AI_MODEL, "url": "", "limit": 400},     # limit：跑一次最多問幾次
    "jade": {"event_minutes": 120, "chest_minutes": 60, "fight_minutes": 60, "war_minutes": 90, "long": False, "deep": True, "skip": []},      # 活動、寶箱、手機版的鋤大地和貨幣戰爭：一次玩多久、要不要碰長期玩法、不玩哪些
}
JADE = (("claims", "領星瓊"), ("events", "活動"), ("chests", "寶箱"))       # 兩個版本都由 bot 資料夾的程式做


def _fold(text):
    from bot.words import fold
    return fold(text or "")


class Problem(RuntimeError):
    """可以直接給玩家看的錯誤。"""


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError):
        return copy.deepcopy(default)


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, suffix=".tmp", delete=False)
    try:
        with temporary as file:
            json.dump(data, file, ensure_ascii=False, indent=1)
        for attempt in range(6):
            try:
                os.replace(temporary.name, path)
                return
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(.1)
    except BaseException:
        # 暫存檔也可能含私人設定。清除失敗時仍要保留原先的錯誤。
        with suppress(OSError):
            os.unlink(temporary.name)
        raise


def merged(defaults, saved):
    result = copy.deepcopy(defaults)
    for key, value in (saved or {}).items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict) and key != "skins":
            result[key].update({k: v for k, v in value.items() if k in result[key]})
            if key == "read" and "eidolon" in value:
                result[key]["eidolon"] = value["eidolon"] is True
        elif key in result:
            result[key] = value
    return result


def _startup_object(path, backup):
    """設定與狀態必須是物件。新安裝回傳空物件，已備份的異常檔回傳 None。"""
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return {}
    except OSError:
        raise Problem("無法讀取原有資料，請檢查讀取權限後再開啟。") from None
    try:
        value = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        value = None
    if isinstance(value, dict):
        return value

    # 備份可能含有私人設定。保留原始位元組，限制讀取權限，不放入分享紀錄。
    try:
        backup.mkdir(mode=0o700, exist_ok=True)
        saved = tempfile.NamedTemporaryFile(dir=backup, prefix=path.name + ".", suffix=".bak", delete=False)
        try:
            with saved:
                saved.write(raw)
                saved.flush()
                os.fsync(saved.fileno())
        except OSError:
            Path(saved.name).unlink(missing_ok=True)
            raise
    except OSError:
        raise Problem("無法備份原有資料，已停止復原。請檢查剩餘空間和寫入權限後再開啟。") from None
    return None


class Job:
    def __init__(self, task, title, steps):
        self.id, self.task, self.title = secrets.token_hex(4), task, title
        self.steps = [{"name": name, "state": "waiting"} for name in steps]
        self.note, self.error, self.state = "", None, "running"
        self.started, self.ended = time.time(), None
        self.run_id, self.hints, self.stopping, self.shot = None, [], False, None
        self.waiting, self.report = "", None      # 等玩家幫忙的說明、出錯時的紀錄檔名
        self.inner = None                         # 三月七自己的小步驟要展開在第幾站
        self.again, self.tries, self.since = False, 0, self.started      # 手機版：是不是接著上次被關掉的地方、自己接過幾次、這次從什麼時候開始

    def step(self, index):
        for number, step in enumerate(self.steps):
            if number < index and step["state"] in ("waiting", "running"):
                step["state"] = "success"
        if index < len(self.steps):
            self.steps[index]["state"] = "running"
        self.note = ""


class Base:
    """子類別要提供 TASKS：{工作: (顯示名稱, 步驟或產生步驟的函式, 執行的方法名稱)}。"""

    kind = ""

    def __init__(self, root):
        self.root = Path(root)
        self.user = self.root / "userdata"
        self.backup = self.user / "backup"
        self.guide = load_json(self.user / "guide.json", None) or load_json(self.root / "data" / "guide.json", None)
        if not self.guide:
            raise SystemExit("找不到攻略資料 data/guide.json，請重新解壓縮一次")
        settings = _startup_object(self.user / "settings.json", self.backup)
        state = _startup_object(self.user / "state.json", self.backup)
        self.settings = merged(DEFAULTS, settings)
        # Migrate only the untouched 4.9 desktop profile. An explicit Lumine2
        # opt-out, a custom provider and every mobile profile are preserved.
        if self.kind == "desk" and self.settings["ai"] == DEFAULTS["ai"]:
            self.settings["ai"].update(on=True, model="Lumine2", url="http://127.0.0.1:8000")
        self.state = state if state is not None else {}
        recovered = [name for name, data in (("設定", settings), ("執行狀態", state)) if data is None]
        self.startup_notice = ""
        try:
            if recovered:
                self.startup_notice = "、".join(recovered) + "的格式有誤，已備份原檔並改用預設值。請先確認設定。"
                self._before_startup_recovery()
            if settings is None:
                self.save_settings()
            if "token" not in self.state:
                self.state["token"] = secrets.token_urlsafe(12)
                self.save_state()
        except OSError:
            raise Problem("無法儲存啟動資料，請檢查剩餘空間和寫入權限後再開啟。") from None
        self.lock = threading.RLock()
        self.job, self.log = None, deque(maxlen=400)
        if self.startup_notice:
            self.log.append(self.startup_notice)
        self.log_count = len(self.log)
        self.environment = {"code": "checking"}
        self.plan = load_json(self.user / "plan.json", None)
        self.lab = None
        active = self.state.get("lab_uid")
        if isinstance(active,str) and re.fullmatch(r"[0-9]{9,10}",active):
            self.lab = load_json(self.user/"hoyolab"/(active+".json"), None)
            if not isinstance(self.lab, dict) or self.lab.get("uid") != active:
                self.lab = self.plan = None
            elif not isinstance(self.plan, dict) or self.plan.get("lab_rules") != LAB_RULES or self.plan.get("exported_at") != self.lab.get("exported_at"):
                self._upgrade_lab_plan()
        self._wake = threading.Event()

    def _upgrade_lab_plan(self):
        """Only refresh the active local snapshot. Do not sign in or switch accounts at startup."""
        record = self.lab
        self.plan = None
        prior = self.state
        try:
            age = datetime.now(timezone.utc) - datetime.fromisoformat(record["exported_at"])
            if not -timedelta(minutes=5) <= age <= timedelta(hours=24):
                raise ValueError
            heroes, unknown = P.load_roster(self.guide, record)
            if (record.get("source") != "hoyolab" or not record.get("done") or not heroes
                    or unknown or len(heroes) != len(record["characters"])):
                raise ValueError
            tables = load_json(self.root / "data" / "domains.json", {})
            self.state = copy.deepcopy(prior)
            self.plan_for(record, P.Domains(tables.get("drops"), tables.get("names")))
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError, IndexError, OSError, Problem):
            self.plan, self.state = None, prior
            self.startup_notice = (self.startup_notice + " 舊版規劃未套用，請重新讀取 HoYoLAB 戰績。").strip()
            self.log.append(self.startup_notice)
            self.log_count += 1

    def activate_lab(self, record, path):
        """Only a complete, explicitly matched account can replace the active plan."""
        tables = getattr(self, "tables", None) or load_json(self.root/"data"/"domains.json", {})
        domains = P.Domains(tables.get("drops"), tables.get("names"))
        if self.kind == "desk":
            march = self.connect()
            if march:
                domains = march.domains()
        # Validate before changing the selected account or its plan.
        plan = P.make_plan(self.guide, record, domains, self.settings, {})
        if plan["unknown"] or not plan["builds"]:
            raise Problem("攻略無法對應戰績，請更新攻略。")
        save_json(path,record)
        previous = self.state.get("lab_uid")
        before = self.state, self.lab, self.plan, getattr(self,"roster",None)
        self.state = copy.deepcopy(self.state)
        try:
            if previous != record["uid"]:
                self._park_lab()
                saved = self.state.get("lab_progress", {}).pop(record["uid"], {})
                for key in ("sent", "farmed", "grown_at"):
                    self.state.pop(key, None)
                    if key in saved:
                        self.state[key] = saved[key]
            self.state["lab_uid"] = record["uid"]
            self.lab = record
            if self.kind=="phone":
                self.roster = record
            self.plan_for(record, domains)
        except Exception:
            self.state, self.lab, self.plan, roster = before
            if self.kind=="phone":
                self.roster = roster
            if load_json(self.user/"plan.json", None) != self.plan:
                save_json(self.user/"plan.json", self.plan)
            raise

    def _park_lab(self):
        uid = self.state.get("lab_uid")
        if self.lab and uid == self.lab.get("uid"):
            self.state.setdefault("lab_progress", {})[uid] = {
                key:self.state[key] for key in ("sent", "farmed", "grown_at") if key in self.state
            }

    def use_scan(self):
        if getattr(self,"lab",None):
            self._park_lab()
            self.lab = None
            for key in ("lab_uid","sent","farmed","grown_at"):
                self.state.pop(key,None)
            self.save_state()

    def _before_startup_recovery(self):
        """子類別在寫入預設值前先處理可能重跑的工作。此時只能用路徑、設定與狀態。"""

    # ---------- 保存 ----------

    def save_settings(self, settings=None):
        save_json(self.user / "settings.json", self.settings if settings is None else settings)

    def save_state(self):
        save_json(self.user / "state.json", self.state)

    def label(self, text):
        """副本、角色等簡體名稱 → 畫面上顯示的繁體。"""
        return text

    def say(self, line):
        with self.lock:
            self.log.append(self.label(line))
            self.log_count += 1

    # ---------- 給畫面用的 ----------

    def tasks(self):
        """「單獨跑一種」的清單。"""
        return []

    def skins(self):
        return {}

    def progress(self, job):
        return None

    def seen(self):
        pass

    def can_restore(self):
        return False

    # ---------- 規劃 ----------

    def plan_for(self, export, domains):
        """用角色面板算出隊伍、養成順序與體力計畫，並記住每個角色刷過多少素材。"""
        if not export or not export.get("characters"):
            raise Problem("還沒有角色資料，先按「讀取角色」")
        heroes, _ = P.load_roster(self.guide, export)
        farmed = self.state.setdefault("farmed", {})
        for cid in list(farmed):
            if cid not in heroes or farmed[cid]["sig"] != P.signature(heroes[cid]):
                del farmed[cid]   # 角色升級過了，之前刷的素材已經用掉
        plan = P.make_plan(self.guide, export, domains, self.settings, farmed)
        if export.get("source") == "hoyolab":
            plan["lab_rules"] = LAB_RULES
        plan["exported_at"], plan["complete"] = export.get("exported_at"), bool(export.get("complete"))
        from bot.hoyolab import summary
        plan["panel"] = {cid:summary(h) for cid,h in heroes.items() if h.get("source")=="hoyolab" or h.get("eidolon") is not None}
        plan["half"] = export.get("done") is False            # 手機版讀到一半就停了，先照讀到的排
        plan["failed"] = [f.get("name") for f in export.get("failed") or () if isinstance(f, dict)]
        plan["made_at"] = time.strftime("%Y-%m-%d %H:%M")
        for item in (plan["farm"] or {}).get("plan", ()):
            for share in item["for"]:
                farmed.setdefault(share["cid"], {"sig": P.signature(heroes[share["cid"]]), "done": {}})
        self.plan = plan
        save_json(self.user / "plan.json", plan)
        self.save_state()
        return plan

    # ---------- 星瓊 ----------

    def jade_stamp(self):
        """帳本上次更新的時間，畫面靠它知道要不要重讀。"""
        try:
            return int((self.user / "jade.json").stat().st_mtime)
        except OSError:
            return 0

    def jade(self):
        """給「星瓊」頁用：限時活動和常時傳略還剩哪些、最近拿到什麼。"""
        from bot.ledger import Ledger
        from bot.focus import timed_key
        from bot.event_steps import canonical, excluded
        book, now = Ledger(self.user / "jade.json"), time.time()
        skip = {canonical(title): title for title in self.settings["jade"]["skip"] if isinstance(title, str)}
        games = [_fold(tip["name"]) for tip in load_json(self.root / "data" / "events.json", []) if tip.get("type") == "小遊戲"]
        cards = [{**{k: c.get(k) for k in ("title", "note", "kinds", "hours", "left", "state", "percent")},
                  "game": any(name in canonical(c.get("title")) for name in games),
                  "why": next((t.get("why") for k, t in book["tries"].items() if k.startswith(_fold(c.get("title")) + "/" + _fold(c.get("note"))[:8])), "")}
                 for c in book["cards"] if isinstance(c, dict)]
        timed = [{"title": str(c.get("title")), "left": int(c.get("left") or 0), "full": int(c.get("full") or 0), "unit": c.get("unit"), "state": c.get("state"),
                  "days": round((c["ends"] - now) / 86400, 1) if c.get("ends") else None,
                  "why": "" if c.get("state") == "locked" else book["tries"].get(
                      timed_key(str(c.get("title") or ""), c.get("unit"), c.get("full")), {}).get("why", "")}
                 for c in book["timed"] if isinstance(c, dict) and c.get("left") and (not c.get("ends") or c["ends"] > now)]
        for row in cards + timed:
            # 畫面用標題原文移除「不玩」設定，繁簡或標點變了也要能重新啟用。
            saved = next((value for name, value in skip.items() if excluded(row["title"], (name,))), None)
            row["skip"] = saved is not None
            if saved is not None:
                row["title"] = saved
        timed.sort(key=lambda c: (c["state"] == "locked", 99 if c["days"] is None else round(c["days"]), -c["left"]))
        areas = [name for name, seen in book["treasure"].get("areas", {}).items() if not (seen or {}).get("skip")]
        return {"read_at": book["read_at"], "cards": cards, "timed": timed, "log": book["log"][-12:][::-1], "areas": len(areas)}

    def replan(self):
        raise NotImplementedError

    def has_roster(self):
        raise NotImplementedError

    def growth(self):
        """要強化的角色，照養成順序：[(可能的寫法, 顯示名稱)]。"""
        everyone = self.settings["grow"]["scope"] == "all"
        chars, result = self.guide["characters"], []
        for item in (self.plan or {}).get("queue", ()):
            cid, build = item["cid"], self.plan["builds"].get(item["cid"], {})
            if cid not in chars or item["reason"] == "later" and not everyone or not build.get("gaps"):
                continue
            result.append((self.names(cid), chars[cid]["tw"]))
        return result

    def names(self, cid):
        """一個角色在遊戲裡可能的寫法：繁體、簡體，開拓者則是玩家取的名字。"""
        c = self.guide["characters"][cid]
        return [n.split("（")[0] for n in (c["tw"], c["cn"])]

    # ---------- 執行 ----------

    def busy(self):
        return self.job is not None and self.job.state == "running"

    def start(self, task, again=None, **options):
        """again：手機版跑到一半 App 被關掉時留下的記號，照它接著跑，做完的步驟不重做。"""
        with self.lock:
            if getattr(self, "installing", False):
                raise Problem("即將安裝更新，請稍後再開始。")
            if self.busy():
                raise Problem(f"正在跑「{self.job.title}」，先停止才能換別的")
            if task not in self.TASKS:
                raise Problem("沒有這個玩法")
            title, steps, work = self.TASKS[task]
            self.log.clear()
            self.job = Job(task, title, [s["name"] for s in again["steps"]] if again else steps(self) if callable(steps) else steps)
            job = self.job
            if again:
                self.log.extend(again.get("log") or ())
                job.again, job.started = True, again.get("began") or job.started
                job.tries = again.get("tries", 0) + 1
                for step, old in zip(job.steps, again["steps"]):
                    step["state"] = old["state"] if old["state"] in ("success", "failed", "skipped") else "waiting"
        threading.Thread(target=self._work, args=(job, work, options), daemon=True).start()
        return job

    def _work(self, job, work, options):
        try:
            getattr(self, work)(job, **options)
            for step in job.steps:
                if step["state"] in ("waiting", "running"):
                    step["state"] = "success"
            job.state = "done"
        except Problem as problem:
            job.state, job.error = ("stopped", None) if job.stopping else ("failed", str(problem))
        except Exception as error:   # 沒預料到的錯誤也要讓玩家看得到，而不是畫面卡住
            job.state, job.error = "failed", f"程式出錯：{type(error).__name__}: {error}"
        finally:
            for step in job.steps:
                if step["state"] == "running":
                    step["state"] = "stopped" if job.state == "stopped" else "failed"
            job.ended, job.waiting = time.time(), ""
            if job.error:
                self.say(job.error)
            self._wake.set()

    def control(self, action):
        raise NotImplementedError

    def update_guide(self, job):
        """抓最新攻略，有角色資料就順便重新規劃。"""
        job.step(0)

        def note(text):
            job.note = text
            self.say(text)

        try:
            guide = guide_builder.Builder(guide_builder.Web(), say=note).build(self.guide.get("files") or ())
        except (guide_builder.GuideError, OSError, KeyError, ValueError, TypeError) as error:
            raise Problem(f"攻略沒有更新，繼續用原本的資料（{error}）") from error
        save_json(self.user / "guide.json", guide)
        self.guide = guide
        job.step(1)
        if self.has_roster():
            self.replan()

    # ---------- 設定 ----------

    def test_ai(self):
        """用存好的金鑰試一次，不行就說原因。"""
        from bot.ai import Helper
        ai = self.settings["ai"]
        if not ai["key"] and ai["model"].casefold() != "lumine2":
            raise Problem("還沒有填金鑰")
        why = Helper(ai["key"], ai["model"], ai["url"]).test()
        if why:
            raise Problem(why)

    def update(self, changes):
        with self.lock:
            fresh = merged(self.settings, clean(changes, self.guide))
            ai = fresh["ai"]
            if "ai" in changes and ai["model"].casefold() == "lumine2":
                from bot.lumine import port
                try:
                    port(ai["url"])
                except ValueError as error:
                    raise Problem("Lumine 2 需要本機網址 http://127.0.0.1:8000") from error
            if isinstance(changes.get("skins"), dict):
                fresh["skins"] = {cid: key for cid, key in changes["skins"].items() if cid in self.guide["characters"]
                                  and isinstance(key, str) and re.fullmatch(r"\w{1,60}", key)}
            # 畫面和執行中的工作會讀取 self.settings，存好才可讓它們看到這次變更。
            try:
                self.save_settings(fresh)
            except OSError as error:
                raise Problem("設定沒有儲存，仍使用原本的設定。請檢查剩餘空間和寫入權限後再試。") from error
            self.settings = fresh
        if {"pinned", "banned", "weakness"} & set(changes) and not self.busy() and self.has_roster():
            self.replan()
        self._wake.set()


def clean(changes, guide):
    """只收認得的設定值，其他一律忽略。"""
    result = {}
    for key, value in changes.items():
        if key == "modes" and isinstance(value, dict):
            result[key] = {k: bool(v) for k, v in value.items() if k in DEFAULTS["modes"]}
        elif key == "grow" and isinstance(value, dict):
            result[key] = {k: bool(v) for k, v in value.items() if k in DEFAULTS["grow"] and k != "scope"}
            if value.get("scope") in ("team", "all"):
                result[key]["scope"] = value["scope"]
        elif key in ("story", "read") and isinstance(value, dict):
            result[key] = {k: bool(v) for k, v in value.items() if k in DEFAULTS[key] or (key=="read" and k=="eidolon")}
        elif key == "ai" and isinstance(value, dict):
            result[key] = _ai(value)
        elif key == "jade" and isinstance(value, dict):
            result[key] = _jade(value)
        elif key in ("pinned", "banned") and isinstance(value, list):
            result[key] = [v for v in value if v in guide["characters"]]
        elif key == "farm" and value in ("auto", "target"):
            result[key] = value
        elif key == "trailblazer" and value in ("caelus", "stelle"):
            result[key] = value
        elif key == "weakness" and isinstance(value, dict):
            result[key] = {mode: [[e for e in half if e in P.ELEMENT_TW] for half in pair][:2]
                           for mode, pair in value.items() if mode in P.MODES and isinstance(pair, list) and len(pair) == 2}
        elif key == "export_days" and isinstance(value, int) and 1 <= value <= 60:
            result[key] = value
        elif key == "schedule" and (value is None or isinstance(value, str) and _is_clock(value)):
            result[key] = value
        elif key == "m7a_path" and (value is None or isinstance(value, str)):
            result[key] = value.strip().strip('"') or None if value else None
        elif key == "phone":
            result[key] = bool(value)
    return result


SAFE_URL = re.compile(r"https://[^/\s]+|http://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+)(:\d+)?(/|$)")


def _ai(value):
    result = {}
    if "on" in value:
        result["on"] = bool(value["on"])
    if isinstance(value.get("limit"), int) and not isinstance(value["limit"], bool):
        result["limit"] = min(5000, max(20, value["limit"]))
    for key, most in (("key", 400), ("model", 120), ("url", 300)):
        text = value.get(key)
        if isinstance(text, str) and len(text) <= most and text.isprintable():
            text = text.strip()
            if key == "url" and text and not SAFE_URL.match(text.lower()):
                raise Problem("AI 網址要用 https:// 開頭，金鑰才不會被別人看到（家裡自己架的可以用 http://192.168…）")
            result[key] = text or (AI_MODEL if key == "model" else "")
    return result


def _jade(value):
    result = {}
    for key, low, high in (("event_minutes", 15, 600), ("chest_minutes", 10, 600), ("fight_minutes", 10, 600), ("war_minutes", 20, 600)):
        if isinstance(value.get(key), int) and not isinstance(value[key], bool):
            result[key] = min(high, max(low, value[key]))
    result.update({key: bool(value[key]) for key in ("long", "deep") if key in value})
    if isinstance(value.get("skip"), list):
        result["skip"] = [v for v in value["skip"] if isinstance(v, str) and len(v) <= 40][:80]
    return result


def _is_clock(text):
    try:
        datetime.strptime(text, "%H:%M")
        return len(text) == 5
    except ValueError:
        return False

"""手機版總管：在手機上自己看畫面、自己點，不需要電腦。遊戲由 bot 資料夾裡的程式操作。"""
import json
import threading
import time
from datetime import datetime, timedelta

import cutoff
import planner as P
from core import JADE, VERSION, Base, Problem, load_json, save_json

OCR_PARTS = ("det.onnx", "rec.onnx", "words.json")
PIECES = (("power", "清體力"), ("daily", "每日獎勵"), ("moc", "混沌回憶"), ("pf", "虛構敘事"), ("as", "末日幻影"), *JADE, ("currencywars", "貨幣戰爭"), ("fight", "鋤大地"), ("side", "支線"), ("main", "主線"))
ECHO_PER_WEEK = 3
STRONGER = .05      # 隊伍練度多了 5 分以上，同一週才值得再打一次高難
EASIER = .25        # 「回憶」比混沌回憶簡單，練度到這裡就可以試
UNLOCK, COUNTDOWN = 30 * 60, 15      # 定時開跑：最多等玩家解鎖幾秒、開始前倒數幾秒
RESUME_STATES = {"waiting", "running", "success", "failed", "stopped", "skipped"}


class _NeedsPlayer(Problem):
    """停在要玩家決定的畫面。一鍵全自動要先確定能安全離開那一頁，才可以做下一項。"""


class _KeepScreen(_NeedsPlayer):
    """沒有確認安全離開的路徑；不能交給通用的自動返回。"""


def _all_steps(engine):
    on = engine.settings["modes"]
    return (["準備遊戲"] + (["讀取角色"] if engine.stale() else []) + ["規劃隊伍與體力"] + (["強化角色"] if on["grow"] else [])
            + [name for key, name in PIECES if on[key]])


class PhoneEngine(Base):
    kind = "phone"
    TASKS = {
        "all": ("一鍵全自動", _all_steps, "_do_all"),
        "export": ("讀取角色並規劃", ["準備遊戲", "讀取角色", "規劃隊伍與體力"], "_do_export"),
        "plan": ("重新規劃", ["規劃隊伍與體力"], "_do_plan"),
        "guide": ("更新攻略", ["下載攻略", "重新規劃"], "update_guide"),
        "grow": ("強化角色", ["準備遊戲", "強化角色"], "_do_single"),
        "peek": ("讀活動清單", ["準備遊戲", "讀清單"], "_do_single"),
        **{key: (name, ["準備遊戲", name], "_do_single") for key, name in PIECES},
        "nonmain": ("支線與續聞", ["準備遊戲", "支線與續聞"], "_do_single"),
    }

    def __init__(self, root, bridge, hands=None, reader=None):
        super().__init__(root)
        self.bridge = bridge
        self.tables = load_json(self.root / "data" / "domains.json", {"drops": {}, "names": {}, "tw": {}})
        self.tw = {cn: tw for table in self.tables["tw"].values() for cn, tw in table.items()}
        self.roster = self.lab or load_json(self.user / "characters.json", None)
        self.made_hands, self.reader = hands, reader
        self.run = None
        self._marker_lock = threading.Lock()
        self.marked, self.fell, self.going = 0.0, None, None      # 上次留記號的時間；上次跑到一半被關掉的說明、記號
        self.rung, self.turn = False, 0                           # 鬧鐘響了，正在等解鎖或倒數；定時的設定改過幾次
        self.bridge.alarm(self.settings["schedule"] or "")
        threading.Thread(target=self._warm, daemon=True).start()

    # ---------- 給畫面用的 ----------

    def label(self, text):
        return self.tw.get(text, P_KIND.get(text, text))

    def tasks(self):
        return [{"id": key, "name": name} for key, name in PIECES if key not in ("side", "main", *dict(JADE))]

    def has_roster(self):
        return bool((self.roster or {}).get("characters"))

    def names(self, cid):
        """開拓者在遊戲裡顯示玩家取的名字，用上次在畫面上讀到的。"""
        seen = next((c.get("seen") for c in (self.roster or {}).get("characters", ()) if P.identify(self.guide, c) == cid), None)
        return [seen] if cid.startswith("80") and seen else super().names(cid)

    # ---------- 環境 ----------

    def _warm(self):
        """先把文字辨識載進來，第一次開跑才不用等。"""
        try:
            self._catch_up()
        except Exception as error:   # 舊資料對不上新版攻略之類的，重新讀取就好，不能擋住其他功能
            self.say(f"上次讀到的角色沒辦法重新規劃：{type(error).__name__}: {error}")
        try:
            self._reader()
        except Exception as error:   # 載入失敗要說得出原因，不能默默卡住
            self.environment = {"code": "broken", "text": f"文字辨識載不進來：{type(error).__name__}: {error}"}

    def _reader(self):
        with self.lock:
            if self.reader is None:
                from bot.ocr import Reader
                self.reader = Reader(str(self.root / "ocr"))
            return self.reader

    def _hands(self):
        if self.made_hands is None:
            from bot.hands_phone import PhoneHands
            from bot.layout import Touch
            try:                    # 上次在這支手機量好的左右留白，這次從登入畫面開始也不會點歪
                Touch.past = {int(w): (float(left), float(zoom)) for w, (left, zoom) in (self.state.get("screen") or {}).items()}
            except (AttributeError, TypeError, ValueError):
                Touch.past = {}
            self.made_hands = PhoneHands(self.bridge, cancelled=lambda: self.job is not None and self.job.stopping)
        return self.made_hands

    def seen(self):
        self.inspect()

    def _screen_status(self):
        bridge = getattr(self, "bridge", None)
        query = getattr(bridge, "screenStatus", None)
        value = query() if query else ""
        return value if isinstance(value, str) else ""

    def inspect(self):
        if self.environment.get("code") == "broken":
            return
        bridge = self.bridge
        if not bridge.ready():
            self.environment = {"code": "hands"}
        elif not any(bridge.installed(name) for name in self._games()):
            self.environment = {"code": "nogame"}
        else:
            self.environment = {"code": "ok"}

        status = self._screen_status()
        if status:
            self.environment["screen"] = status
            if status == "active" and not self.busy() and not bridge.gameVisible():
                self.environment["code"] = "hands"
            self.environment["notice"] = str(bridge.notice())
            self.environment["countdown"] = self.rung

    @staticmethod
    def _games():
        from bot.hands_phone import GAMES
        return GAMES

    # ---------- 規劃 ----------

    def stale(self):
        roster = self.roster or {}
        if not roster.get("characters"):
            return True
        try:
            when = datetime.fromisoformat(roster["exported_at"])
        except (KeyError, TypeError, ValueError):
            return True
        return datetime.now(when.tzinfo) - when > timedelta(days=self.settings["export_days"])

    def replan(self):
        return self.plan_for(self.roster, P.Domains(self.tables["drops"], self.tables["names"]))

    def _catch_up(self):
        """上次讀到一半 App 就被關掉的話，角色已經存好、隊伍卻還是舊的：照存好的重新排，畫面才會是最新的。"""
        stamp = lambda name: (self.user / name).stat().st_mtime if (self.user / name).exists() else 0
        if not self.lab and self.has_roster() and not self.busy() and stamp("characters.json") > stamp("plan.json") + 1:
            self.replan()

    def _keep(self, roster):
        if self.lab and roster.get("uid") == self.lab["uid"]:
            self.lab = self.roster = {**roster, "source":"hoyolab"}
            save_json(self.user/"hoyolab"/(self.lab["uid"]+".json"), self.lab)
            return
        self.use_scan()
        self.roster = roster
        save_json(self.user / "characters.json", roster)

    # ---------- 執行 ----------

    def _pilot(self, job):
        from bot.ledger import Ledger
        from bot.pilot import Pilot
        from bot.run import Run
        hands = self._hands()
        hands.layout = type(hands.layout)(hands.layout.w)      # 每次開始都重新量留白：萬一上次量錯，不會一路錯下去

        def say(text):
            self.say(text)
            job.note = text
            hands.say(text)

        def wait(text):
            job.waiting = text
            hands.ask(text)

        def stopped():
            if hands.stopped():
                self._request_stop(job)
            if job.stopping:
                return True
            self._mark(job)
            if hands.resumed() and self.run:
                self.run.resume = True
            return job.stopping

        self.run = Run(say, stopped, wait, self.user / "diary.txt", self.user / "lapse")
        from bot.hoyolab import advice
        settings = {**self.settings, "role_advice":advice(self.guide,self.lab,self.plan)}
        return Pilot(hands, self._reader(), self.run, settings, self.guide, Ledger(self.user / "jade.json"), self.root / "data")

    def _guard(self, job, work, *about):
        """執行一段；卡住時留下紀錄檔，把原因改成看得懂的錯誤。"""
        from bot.body import PlayerDecision, Stop, Stuck
        from bot.weekly import WeeklyScreenDecision
        try:
            return work()
        except Stop as stop:
            self._request_stop(job)
            raise Problem("已停止") from stop
        except PlayerDecision as decision:
            self._report(job, str(decision), *about)
            error = _KeepScreen if isinstance(decision, WeeklyScreenDecision) else _NeedsPlayer
            raise error(str(decision)) from decision
        except Stuck as stuck:
            self._report(job, str(stuck), *about)
            raise Problem(str(stuck)) from stuck
        finally:
            self._hands().release()

    def _report(self, job, reason, *about):
        heroes = [{k: c.get(k) for k in ("name", "seen", "level", "max_level", "light_cone", "skills", "relics")} for c in (self.roster or {}).get("characters", ())]
        try:
            path = self.run.report(self.root / "reports", reason, {"app": VERSION, "task": job.task, "about": about, "device": str(self.bridge.device()),
                                                                   "log": list(self.log)[-80:], "steps": job.steps, "heroes": heroes})
            job.report = path.name
        except OSError:                        # 手機沒有空間了：存不進去不能蓋掉真正的原因
            job.hints.append("紀錄檔存不進去，請檢查手機儲存空間")

    # ---------- 跑到一半 App 整個被關掉 ----------

    def _resume_record(self, raw):
        """只接受 App 自己可能寫出的接續資料，避免把壞檔交給工作執行。"""
        if not isinstance(raw, dict):
            return None
        task = raw.get("task")
        if not isinstance(task, str) or task not in self.TASKS or raw.get("stopping"):
            return None
        steps = raw.get("steps")
        if not isinstance(steps, list) or not steps or len(steps) > len(PIECES) + 4:
            return None
        if not all(isinstance(step, dict) and isinstance(step.get("name"), str) and isinstance(step.get("state"), str)
                   and step["state"] in RESUME_STATES for step in steps):
            return None

        names = [step["name"] for step in steps]
        if task == "all":
            allowed = ["準備遊戲", "讀取角色", "規劃隊伍與體力", "強化角色", *[name for _, name in PIECES]]
            positions = [allowed.index(name) for name in names if name in allowed]
            if (len(positions) != len(names) or len(set(names)) != len(names) or positions != sorted(positions)
                    or names[0] != "準備遊戲" or "規劃隊伍與體力" not in names):
                return None
        else:
            expected = self.TASKS[task][1]
            expected = expected(self) if callable(expected) else expected
            if len(names) != len(expected):
                return None
            # 顯示文字可能在升級後改名；固定步驟的工作只沿用狀態，名稱改用目前版本。
            names = list(expected)

        def moment(value):
            # 先限制秒數範圍，避免數百位的整數轉成浮點數時溢位。
            return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value < 1e11

        beat, tries = raw.get("beat"), raw.get("tries")
        if not moment(beat) or not isinstance(tries, int) or isinstance(tries, bool) or tries < 0:
            return None

        record = {"task": task, "title": self.TASKS[task][0], "steps": [{"name": name, "state": step["state"]} for name, step in zip(names, steps)],
                  "beat": beat, "tries": tries}
        for key in ("began", "since"):
            if moment(raw.get(key)):
                record[key] = raw[key]
        if isinstance(raw.get("memory"), str):
            record["memory"] = raw["memory"][:120]
        if isinstance(raw.get("log"), list):
            record["log"] = [line[:500] for line in raw["log"][-60:] if isinstance(line, str)]
        if raw.get("virtual") is True:
            record["virtual"] = True
        return record

    def _remove_resume_file(self, path, message):
        try:
            path.unlink(missing_ok=True)
            return True
        except OSError:
            self.say(message)
            return False

    def _before_startup_recovery(self):
        # 寫好預設值到 recover 之間若再次閃退，下次開啟也必須讓玩家決定。
        if (self.user / "going.json").is_file():
            (self.user / "resume-manually").touch()

    def _mark(self, job, now=False):
        """留一個記號寫做到哪裡。正常結束會拿掉；記號還在，就是 App 中途被關掉了。"""
        if job.stopping or (not now and time.time() - self.marked < 5):
            return
        self.marked = time.time()
        try:
            progress = {
                "task": job.task, "title": job.title, "steps": job.steps, "began": job.started, "since": job.since, "beat": self.marked,
                "virtual": getattr(job, "virtual", False), "tries": job.tries if self.marked - job.since < cutoff.CALM else 0, "memory": str(self.bridge.memory()), "log": list(self.log)[-60:]}
            with self._marker_lock:
                if self.job is job and not job.stopping:
                    save_json(self.user / "going.json", progress)
        except OSError:          # 手機空間滿了之類的，記不下來也不影響正在做的事
            pass

    def _request_stop(self, job):
        """先通知工作停止，再等寫入中的進度落盤，避免重開時接續已停止的工作。"""
        if job.stopping:
            return
        job.stopping = True
        if getattr(job, "virtual", False):
            self.bridge.cancelInput()
        if job.task in ("plan", "guide"):
            return
        with self._marker_lock:
            if self.job is job:
                try:
                    (self.user / "going.json").unlink(missing_ok=True)
                except OSError:
                    job.hints.append("無法清除接續記號，請等工作完全停止後再關閉 App")

    def recover(self):
        """App 打開時看上次有沒有做到一半：記下原因、包成紀錄檔，條件允許就自己接著跑。"""
        path = self.user / "going.json"
        manual = self.user / "resume-manually"
        try:
            with open(path, encoding="utf-8") as saved:
                going = self._resume_record(json.load(saved))
        except FileNotFoundError:
            going = None
        except (ValueError, RecursionError):
            going = None
        except OSError:
            # 暫時無法讀取並不代表資料損壞。保留檔案和可能存在的手動確認記號。
            self.say("無法讀取中斷資料，已保留原檔，這次不會接著執行")
            return
        if going is None:
            if path.exists() and self._remove_resume_file(path, "中斷資料損壞且無法清除，這次不會接著執行"):
                self.say("上次的中斷資料已損壞，已略過")
            self._remove_resume_file(manual, "無法清除手動接續記號，之後仍會要求確認")
            return
        if not self._remove_resume_file(path, "無法清除中斷資料，為避免重複執行，這次不會接著執行"):
            return
        needs_review = bool(self.startup_notice) or manual.exists()
        if not self._remove_resume_file(manual, "無法清除手動接續記號，這次請手動確認後再執行"):
            needs_review = True
        try:
            exits = json.loads(str(self.bridge.exits()))
        except Exception:        # 舊系統拿不到原因，還是要能接著跑
            exits = []
        code, why = cutoff.cause(exits, going["beat"])
        crash, deep = cutoff.read(self.user / "crash.txt"), cutoff.read(self.user / "python-crash.txt")
        if crash and code == 4:
            why += "（" + next((line.strip() for line in crash.splitlines()[2:] if line.strip()), "")[:120] + "）"
        (self.user / "crash.txt").unlink(missing_ok=True)
        report = cutoff.bundle(self.root / "reports", {"going.json": going, "exits.json": exits, "crash.txt": crash, "python-crash.txt": deep,
                                                      "diary.txt": cutoff.read(self.user / "diary.txt"), **cutoff.pictures(self.user / "lapse", going.get("since", going["beat"])),
                                                      "about.json": {"app": VERSION, "device": str(self.bridge.device()), "why": why}})
        self.going = going
        self.fell = {"title": going["title"], "why": why, "report": report, "auto": False}
        if going.get("virtual"):
            self.fell["why"] += "。虛擬螢幕已中斷，請重新建立後手動接續"
            return
        if needs_review:
            self.fell["why"] += "。剛復原過資料，請確認設定後再手動接著跑"
            return
        age = time.time() - going["beat"]
        if 0 <= age < cutoff.FRESH and going["tries"] < cutoff.TRIES and code not in (*cutoff.USER, *cutoff.UPDATE):
            threading.Thread(target=self._wait_and_go_on, daemon=True).start()

    def _wait_and_go_on(self):
        """等 Shizuku 連上、遊戲也還在最前面，就自己接著跑；玩家已經切到別的地方的話不要搶回來。"""
        end = time.time() + 60
        while time.time() < end and self.going and not self.busy():
            self.inspect()
            if self.environment["code"] == "ok" and self._hands().front():
                self.go_on(True)
                return
            time.sleep(1)

    def go_on(self, auto=False):
        going = self.going
        if not going:
            raise Problem("沒有要接著跑的工作")
        why = self.fell["why"] + "，" if self.fell else ""
        self.start(going["task"], again=going)
        self.fell = {**self.fell, "auto": True} if auto and self.fell else None
        self.say(why + "從停掉的地方接著跑")

    def forget(self):
        self.fell = self.going = None

    def start(self, task, again=None, **options):
        with self.lock:
            screen = self._screen_status()
            if screen == "lost" or (again and again.get("virtual") and screen != "active"):
                raise Problem("虛擬螢幕已中斷，請先到設定重新建立。")
            if getattr(self, "rung", False) and not options.pop("scheduled", False):
                raise Problem("請先取消排程倒數。")
            if screen and task not in ("plan", "guide") and (screen != "active" or not self.bridge.gameVisible()):
                raise Problem("請先到設定啟動虛擬螢幕上的遊戲，確認畫面後再試。")
            job = super().start(task, again, virtual_screen=screen == "active", **options)
        if not again:
            self.fell = None
        self.going = None
        return job

    def _work(self, job, work, options):
        job.virtual = options.pop("virtual_screen", False)
        job.since = time.time()
        if job.task in ("plan", "guide"):
            return super()._work(job, work, options)
        # 由 Base 在觸控收尾後才公布結果，期間 start 仍會拒絕新工作。
        super()._work(job, "_game_work", {**options, "work": work})

    def _game_work(self, job, work, **options):
        completed = False
        try:
            self._mark(job, True)
            self.inspect()
            if self.environment["code"] != "ok":
                job.steps[0]["state"] = "failed"
                raise Problem(self._blocked())
            if getattr(job, "virtual", False):
                if job.stopping or not self.bridge.beginInput():
                    raise Problem("無法確認 Shizuku 遊戲視窗，已取消操作。")
                if job.stopping:
                    return
            self._watched(job, work, **options)
            completed = True
        finally:
            try:
                if getattr(job, "virtual", False):
                    self.bridge.cancelInput()
                self._finish_game(job)
            except Exception as error:
                if completed:
                    raise
                # 保留原本的失敗或手動停止，另外顯示收尾時的問題。
                job.hints.append(f"結束操作時發生錯誤：{error}")

    def _finish_game(self, job):
        run, self.run = self.run, None
        hands = self.made_hands
        try:
            for name in ("going.json", "census.json"):
                try:
                    (self.user / name).unlink(missing_ok=True)
                except OSError:
                    job.hints.append(f"無法清除進度檔 {name}，請檢查手機儲存空間")
            if run and run.diary:
                run.diary.close()
            if hands is not None and getattr(hands.layout, "seen", False):
                lay = hands.layout
                self.state["screen"] = {str(lay.w): [round(lay.left, 1), round(lay.zoom, 3)]}
                type(lay).past = {lay.w: (lay.left, lay.zoom)}
                self.save_state()
        except OSError:
            job.hints.append("本次資料未能完整儲存，請檢查手機儲存空間")
        finally:
            if hands is not None:
                hands.finish()

    def _watched(self, job, work, **options):
        """跑完不管有沒有卡住，都把看到的頁面存成一份紀錄，方便照真的畫面修。"""
        try:
            getattr(self, work)(job, **options)
        finally:
            if self.run and self.run.seen_any and not job.report:
                self._report(job, "已停止" if job.stopping else "沒有卡住，這是這次的畫面和過程")

    def _blocked(self):
        return {"hands": "請連接 Shizuku，建立虛擬螢幕並在其中開啟遊戲", "nogame": "這支手機上找不到星穹鐵道"}.get(
            self.environment["code"], self.environment.get("text", "現在還不能開始"))

    def _read(self, job, pilot, index):
        job.step(index)
        last, kept = None if self.lab else self.roster, []

        def keep(roster):
            """讀到一半也先存起來，中途停下來才不會白讀。"""
            if not self.lab and roster["characters"]:
                kept.append(len(roster["characters"]))
                self._keep(self._blend(roster, last))

        def note(state):
            try:
                save_json(self.user / "census.json", {**state, "began": job.started})
            except OSError:
                pass
        past = load_json(self.user / "census.json", None) if job.again else None
        past = past if past and past.get("began") == job.started else None
        known = last["characters"] if self.settings["read"]["quick"] and last and last.get("done") else ()
        try:
            roster = self._guard(job, lambda: pilot.census(keep=keep, note=note, past=past, known=known), "census")
        except Problem:
            if kept:
                self.say(f"讀到一半停下來，讀到的 {kept[-1]} 名先存起來，隊伍和養成先照這些排")
                self.replan()
            raise
        if not roster["characters"]:
            raise Problem("一個角色都沒讀到，紀錄傳給我看看是哪裡不一樣")
        if self.lab and not roster.get("done"):
            raise Problem("遊戲畫面未讀完，保留原有 HoYoLAB 戰績")
        self._keep(self._blend(roster, last))

    @staticmethod
    def _blend(roster, last):
        """這次沒讀到的沿用上次的。還沒讀完的話，上次有、這次還沒看到的人也先留著。"""
        old = {c["name"] + c["path"]: c for c in (last or {}).get("characters", ())}
        people = []
        for hero in roster["characters"]:
            past, hero = old.pop(hero["name"] + hero["path"], {}), dict(hero)
            if hero.get("relics") is None:                     # 沒穿遺器是空的，沒讀到才是 None
                hero["relics"] = past.get("relics")
            unread = []
            for key in hero.pop("unread", ()):
                field = {"cone": "light_cone", "trace": "skills"}[key]
                if past and key not in (past.get("unread") or ()):
                    hero[field] = past.get(field)
                else:
                    unread.append(key)
            people.append({**hero, "unread": unread} if unread else hero)
        if roster.get("done"):
            return {**roster, "characters": people}
        return {**roster, "characters": people + list(old.values()), "exported_at": None}      # 沒有日期，下次一鍵全自動會重讀

    def _enter(self, job):
        job.step(0)
        pilot = self._pilot(job)
        self._guard(job, pilot.enter, "enter")
        return pilot

    def _do_all(self, job, fresh=False):
        names = [step["name"] for step in job.steps]
        done = {step["name"] for step in job.steps if job.again and step["state"] in ("success", "failed", "skipped")}
        pilot = self._enter(job)
        if "讀取角色" in names and "讀取角色" not in done:
            self._read(job, pilot, names.index("讀取角色"))
        job.step(names.index("規劃隊伍與體力"))
        self.replan()
        failed, todo = [], [(key, name) for key, name in (("grow", "強化角色"), *PIECES) if name in names and name not in done]
        for key, name in todo:
            index = names.index(name)
            try:
                self._run_piece(job, pilot, key, index)
            except Problem as problem:
                if job.stopping or isinstance(problem, _KeepScreen):
                    raise
                # 最後一項就不用離開，畫面留給玩家
                if isinstance(problem, _NeedsPlayer) and name != todo[-1][1] and not self._let_go(job, pilot):
                    raise
                job.steps[index]["state"] = "failed"       # 一項沒過不影響後面的
                failed.append(f"{name}：{problem}")
                self.say(f"{name}沒有跑完：{problem}")
        job.hints = [*job.hints, *failed]
        if failed and len(failed) == sum(1 for key, name in (("grow", "強化角色"), *PIECES) if name in names):
            raise Problem(failed[-1])

    def _let_go(self, job, pilot):
        """沒有人來決定：能安全回到大世界（視窗已經關了，或可以「暫時離開」）就讓後面的工作照樣做。
        條款、下載、離不開的畫面不試按，回傳 False，整個停下來把畫面留給玩家。"""
        from bot.body import Stop, Stuck
        try:
            return pilot.respond.home(40) is not None
        except Stop:
            self._request_stop(job)
            return False
        except Stuck as problem:
            self.say(str(problem))
            return False

    def _do_export(self, job):
        pilot = self._enter(job)
        self._read(job, pilot, 1)
        job.step(2)
        self.replan()
        # 遺器要一件一件點開看，最花時間；設定裡可以改成先用等級、光錐、行跡排出隊伍，只細讀隊伍會用到的
        everyone = self.settings["read"]["relics"] or self.settings["grow"]["scope"] == "all"
        wanted = [P.identify(self.guide, c) for c in self.roster["characters"]] if everyone else \
            [item["cid"] for item in self.plan["queue"] if item["reason"] != "later"][:16]
        if wanted:
            last = self.roster
            try:
                self._guard(job, lambda: pilot.relics(wanted, lambda export: self._keep(self._blend(export, last))), "relics")
            finally:
                self.replan()

    def _do_plan(self, job):
        job.step(0)
        self.replan()

    def _do_single(self, job):
        if job.task in ("grow", "power", "moc", "pf", "as") and not self.plan:
            raise Problem("還沒有養成順序，先按「讀取角色」")
        pilot = self._enter(job)
        self._run_piece(job, pilot, job.task, 1)

    # ---------- 各種玩法 ----------

    def _run_piece(self, job, pilot, key, index):
        job.step(index)
        skipped = self._piece(job, pilot, key)
        if skipped:
            job.hints.append(skipped)
            self.say(skipped)
        job.steps[index]["state"] = "skipped" if skipped else "success"

    def _piece(self, job, pilot, key):
        if key in ("main", "side", "nonmain"):
            pilot.modes = {P.MODES[mode]: lambda mode=mode: self._stage(pilot, mode) for mode in ("pf", "as")}
            self._guard(job, lambda: pilot.quest(key), key)
        elif key == "grow":
            self._grow(job, pilot)
        elif key == "power":
            self._power(job, pilot)
        elif key == "daily":
            pending = self._guard(job, pilot.chores.rewards, key)
            if pending:
                raise Problem("、".join(pending))
        elif key in (*dict(JADE), "peek"):
            self._jade(job, pilot, key)
        elif key == "fight":
            job.hints = [*job.hints, f"這次在大世界打贏 {self._guard(job, pilot.fight, key)} 場"]
        elif key == "currencywars":
            return self._war(job, pilot)
        else:
            return self._tower(job, pilot, key)

    def _grow(self, job, pilot):
        queue = self.growth()
        if not queue:
            self.say("要養的角色都沒有明顯缺口，這次不用強化")
            return
        result = self._guard(job, lambda: pilot.grow(queue), "grow")
        changed = [cid for cid in (item["cid"] for item in self.plan["queue"])
                   if any(label == self.guide["characters"][cid]["tw"] and any(word in d for d in did for word in ("有提升", "升了", "重來過")) for label, did in result)]
        if changed:
            self._guard(job, lambda: self._keep(pilot.refresh(self.roster, changed)), "refresh")
            self.replan()

    def _jade(self, job, pilot, key):
        """兌換碼與領獎、活動、寶箱。沒看過的頁面會一起放進紀錄檔，方便照真的畫面修。"""
        result = self._guard(job, getattr(pilot, key), key)
        if key == "claims":
            job.hints = [*job.hints, *(f"{title}：{text}" for title, text in result)]
        elif key == "peek":
            job.hints = [*job.hints, *result]
        elif key == "events":
            total, rest = result
            job.hints = [*job.hints, f"活動這次拿到 {total} 星瓊", *rest[:6]]
        else:
            job.hints = [*job.hints, f"這次開了 {result} 個寶箱"]
        if key == "events" and pilot.bill():
            job.hints = [*job.hints, pilot.bill()]

    def _power(self, job, pilot):
        farm = self.plan.get("farm") or {}
        rows = []
        week = self._week()
        echo = self.state.get("echo") if (self.state.get("echo") or {}).get("week") == week else {"week": week, "done": 0}
        if self.settings["modes"]["echo"] and farm.get("echo") and echo["done"] < ECHO_PER_WEEK:
            rows.append((P.ECHO, farm["echo"]["domain"], ECHO_PER_WEEK - echo["done"]))
        rows += [(item["kind"], item["domain"], item["runs"]) for item in farm.get("plan") or ()]
        if farm.get("ornament"):
            rows.append((P.ORNAMENT, farm["ornament"]["domain"], -1))          # 沉浸器不花體力，有就先用掉
        spare = self._spare(farm)
        if spare:
            rows.append((spare, farm["cavern" if spare == P.CAVERN else "ornament"]["domain"], 0))
        if not rows:
            raise Problem("沒有排出要刷的副本，先重新讀取角色")
        plan = [(P_KIND[kind], (domain, self.label(domain)), runs) for kind, domain, runs in rows]
        from bot.words import fold
        pilot.chores.places = tuple({fold(name) for table in self.tables["tw"].values() for pair in table.items() for name in pair})
        result = self._guard(job, lambda: pilot.chores.spend(plan), "power")
        farmed = self.state.setdefault("farmed", {})
        for (kind, domain, runs), (_, _, did) in zip(rows, result):
            if not runs:
                self.state["spare"][kind] = self.state["spare"].get(kind, 0) + did
            if kind == P.ECHO:
                echo["done"] = ECHO_PER_WEEK if P_KIND[kind] in pilot.chores.used_up else echo["done"] + did
                self.state["echo"] = echo
                continue
            item = next((i for i in farm.get("plan") or () if (i["kind"], i["domain"]) == (kind, domain)), None)
            for share in (item or {}).get("for", ()):
                take = min(did, share["runs"])
                did -= take
                if take and share["cid"] in farmed:
                    done = farmed[share["cid"]]["done"]
                    done[domain] = done.get(domain, 0) + take
        self.save_state()
        self.replan()

    def _spare(self, farm):
        """剩下的體力今天刷哪一種。遺器四件、飾品兩件，照缺的程度輪流，一週重新算一次；不在同一天兩邊跑。"""
        cavern, ornament = farm.get("cavern"), farm.get("ornament")
        spent = self.state.get("spare") or {}
        if spent.get("week") != self._week():
            spent = self.state["spare"] = {"week": self._week()}
        if not (cavern and ornament):
            return P.CAVERN if cavern else P.ORNAMENT if ornament else None
        need = ornament.get("score", 1), 2 * cavern.get("score", 1)
        share = need[0] / sum(need) if sum(need) > 0 else 1 / 3
        done = spent.get(P.ORNAMENT, 0), spent.get(P.CAVERN, 0)
        return P.ORNAMENT if done[0] < share * sum(done) else P.CAVERN

    @staticmethod
    def _week():
        """遊戲的一週從星期一早上四點開始。"""
        return "-".join(map(str, (datetime.now() - timedelta(hours=4)).isocalendar()[:2]))

    def _teams(self, mode):
        """規劃好的上下半隊伍（角色名稱），和比較弱的那一隊的練度。"""
        chars, pair = self.guide["characters"], ((self.plan or {}).get("teams") or {}).get(mode, ())
        return [[chars[cid]["tw"] for cid in team["members"]] for team in pair], min((team["ready"] for team in pair), default=0)

    def _stage(self, pilot, mode):
        """支線要你打一場高難（「完成一場末日幻影挑戰」）：過最低的一關就回來做任務。"""
        from bot.quest import Blocked
        done = pilot.chores.stage(mode, self._teams(mode)[0], pilot.quests().prompts)
        if not done:
            raise Blocked(f"{P.MODES[mode]}" + ("還沒解鎖" if done is None else "這次沒有打過，隊伍可能要先養"))

    def _tower(self, job, pilot, mode):
        title = P.MODES[mode]
        teams, strength = self._teams(mode)
        if job.task == "all":
            pair = ((self.plan or {}).get("teams") or {}).get(mode, ())
            issues = [issue for team in pair for issue in team.get("issues", [])]
            if issues:
                return title + "先不打，" + "；".join(issues)
        if mode == "moc":
            opened, why = self._memory(job, pilot, teams, strength)
            if not opened:
                return why
        past = self.state.get("tower") or {}
        if job.task == "all":
            if not self.plan["ready"].get(mode):
                return f"{title}的隊伍練度還不夠，先不打"
            last = past.get(mode) or {}
            if last.get("week") == self._week() and strength < last.get("strength", 0) + STRONGER:
                return f"{title}這週打過了，隊伍也沒有明顯變強，先不重打"
        done = self._guard(job, lambda: pilot.chores.challenge(mode, teams), mode)
        if done is None:
            return f"{title}尚未解鎖，已略過"
        if not done:
            return f"{title}這次沒有新通關，未記入本週進度"
        self.state.setdefault("tower", {})[mode] = {"week": self._week(), "strength": strength}
        self.save_state()
        self.say(f"{title}這次過了 {done} 關")

    def _war(self, job, pilot):
        """貨幣戰爭的每期積分，滿了這一週就不再打。看不到積分的話一天只打一場，免得一直重打。"""
        week, today, last = self._week(), (datetime.now() - timedelta(hours=4)).date().isoformat(), self.state.get("war") or {}
        if job.task == "all" and last.get("week") == week:
            if last.get("full"):
                return "貨幣戰爭這一期的積分已經滿了"
            if last.get("blind") == today:
                return "貨幣戰爭今天打過一場了，看不到積分有沒有滿，明天再打"
        from bot.weekly import WeeklyClaimDecision

        def save_outcome(done, full, why):
            self.state["war"] = {"week": week, "full": full, "blind": today if done and not full and "看不到積分" in why else None}
            self.save_state()

        def hint(done, full, why):
            result = "這一期的積分滿了" + (f"；{why}" if why else "") if full else why or "時間到了，下次接著打"
            job.hints = [*job.hints, (f"貨幣戰爭打完 {done} 場，" if done else "貨幣戰爭") + result]

        def play():
            try:
                return pilot.wars()
            except WeeklyClaimDecision as problem:
                save_outcome(problem.done, problem.full, problem.why)
                hint(problem.done, problem.full, str(problem))
                raise

        done, full, why = self._guard(job, play, "currencywars")
        save_outcome(done, full, why)
        if not done and not full:
            raise Problem(f"貨幣戰爭沒有打完一場{'：' + why if why else ''}")
        hint(done, full, why)

    def _memory(self, job, pilot, teams, strength):
        """混沌回憶要先過了「回憶」第 15 關才會解鎖。回傳 (可以去打混沌回憶了沒, 這一項沒有做的原因)。"""
        last = (self.state.get("tower") or {}).get("memory") or {}
        if last.get("open"):
            return True, None
        if job.task == "all":
            if not self.plan["ready"].get("moc") and strength < EASIER:
                return False, "混沌回憶的隊伍練度還不夠，先不打"
            if last.get("week") == self._week() and strength < last.get("strength", 0) + STRONGER:
                return False, "混沌回憶還沒解鎖，「回憶」這週試過了，隊伍也沒有明顯變強，先不重打"
        done = self._guard(job, lambda: pilot.chores.memory(teams), "moc")
        opened = done is None or pilot.chores.opened
        self.state.setdefault("tower", {})["memory"] = {"open": True} if opened else {"week": self._week(), "strength": strength}
        self.save_state()
        if done:
            job.hints = [*job.hints, f"混沌回憶要先打完「回憶」才會解鎖，這次過了 {done} 關" + ("，已經解鎖了" if opened else "")]
        return opened, None if opened or done else "混沌回憶還沒解鎖，「回憶」也沒有過新的關卡，等隊伍變強再試"

    # ---------- 每天定時開跑 ----------

    def update(self, changes):
        with self.lock:
            if changes.get("schedule") and self._screen_status() and (
                    self._screen_status() != "active" or not self.bridge.gameVisible()):
                raise Problem("請先確認 Shizuku 虛擬螢幕已顯示遊戲。")
            before = self.settings["schedule"]
            super().update(changes)
            changed = self.settings["schedule"] != before
            if changed:
                self.turn += 1                            # 正在等解鎖或倒數的那一次作廢，不能關掉了還自己跑起來
                self.state.pop("scheduled_on", None)      # 換了時間，今天就可以再來一次
        if changed:
            self.save_state()
            self.bridge.alarm(self.settings["schedule"] or "")

    def due(self):
        """鬧鐘響了：今天還沒跑過、也沒有在跑別的，就準備開始。回傳要不要跑。"""
        today = f"{datetime.now():%Y-%m-%d}"
        with self.lock:
            last = self.state.get("scheduled_on")
            if not self.settings["schedule"] or last == today or self.busy() or self.rung:
                return False
            self.state["scheduled_on"] = today
            try:
                self.save_state()
            except OSError as error:                      # 沒有存到就不算開始，不然會一直停在「正在倒數」，或同一天跑兩次
                self.state["scheduled_on"] = last
                self.say(f"到了定時開跑的時間，但是存不了進度（{type(error).__name__}），這次先不跑。請檢查手機的剩餘空間")
                return False
            self.rung, turn = True, self.turn
        threading.Thread(target=self._ring, args=(turn,), daemon=True).start()
        return True

    def _ring(self, turn):
        """手機鎖著就叫醒螢幕等玩家解鎖，接著倒數幾秒再開始。
        倒數時按「停止」、一直沒有解鎖、途中改了定時的設定，今天就不跑；倒數到一半又鎖上，就回去等解鎖，重新倒數。"""
        bridge = self.bridge

        def void():
            return turn != self.turn

        try:
            bridge.awake(UNLOCK + COUNTDOWN + 60)
            self.inspect()
            if self.environment["code"] != "ok":
                self.say("到了定時開跑的時間，但是" + self._blocked())
                return
            end, left = time.time() + UNLOCK, COUNTDOWN
            if bridge.locked():
                bridge.wake()
            bridge.takeStop()
            while left and not void():
                if bridge.locked():
                    if left < COUNTDOWN:
                        bridge.hide()
                    left = COUNTDOWN
                    if time.time() > end:
                        self.say(f"到了定時開跑的時間，等了 {UNLOCK // 60} 分鐘手機都沒有解鎖，今天先不跑")
                        return
                    time.sleep(1)
                    continue
                bridge.show(f"{left} 秒後開始自動遊玩，不要的話按停止", False)
                time.sleep(1)
                left -= 1
                if bridge.takeStop():
                    self.say("你取消了今天的定時開跑")
                    bridge.hide()
                    return
            self.inspect()
            with self.lock:                               # 和改設定用同一把鎖，最後這一刻才關掉的也算數
                why = "定時開跑的設定改了，這一次不跑" if void() else "手機又鎖上了，今天先不跑" if bridge.locked() \
                    else "到了定時開跑的時間，但是" + self._blocked() if self.environment["code"] != "ok" else ""
                if not why:
                    self.start("all", scheduled=True)
            if why:
                self.say(why)
                bridge.hide()
        except Problem as problem:                        # 剛好自己按了開始
            self.say(str(problem))
        finally:
            self.rung = False
            bridge.awake(0)

    def control(self, action):
        with self.lock:
            job = self.job
            if action == "stop" and self.rung and not self.busy():
                self.turn += 1
                return
            if not self.busy():
                raise Problem("現在沒有在跑")
        if action == "stop":
            self._request_stop(job)
            job.note = "正在停止…"
        elif action == "resume" and job.waiting and self.run:
            self.run.resume = True
        else:
            raise Problem("請使用總覽的停止或繼續按鈕")


P_KIND = {"拟造花萼（金）": "擬造花萼（金）", "拟造花萼（赤）": "擬造花萼（赤）", "凝滞虚影": "凝滯虛影", "侵蚀隧洞": "侵蝕隧洞",
          "饰品提取": "飾品提取", "历战余响": "歷戰餘響"}

"""電腦版總管：日常、體力、高難交給三月七小助手，主線、支線、強化角色由自己的操作員（desk_runner）執行。"""
import copy
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "vendor"))
import m7a  # noqa: E402
import planner as P  # noqa: E402
from core import DEFAULTS, JADE, VERSION, Base, Job, Problem, load_json, merged, save_json  # noqa: E402, F401
from operator_link import Operator  # noqa: E402

# 單獨執行的玩法：任務名稱 → (顯示名稱, 開跑前要不要先套用隊伍)
SINGLE = {
    "daily": ("每日實訓", False), "power": ("清體力", True), "divergent": ("差分宇宙", False),
    "currencywars": ("貨幣戰爭", False), "forgottenhall": ("混沌回憶", True), "purefiction": ("虛構敘事", True),
    "apocalyptic": ("末日幻影", True), "unknowable": ("模擬宇宙．不可知域", False), "fight": ("鋤大地", False),
    "redemption": ("兌換碼", False), "game": ("只開遊戲", False),
}
CHALLENGE = {"forgottenhall": "moc", "purefiction": "pf", "apocalyptic": "as"}
OWN = (("grow", "強化角色"), *JADE, ("side", "支線"), ("main", "主線"))      # 自己的操作員做的，照這個順序


def to_tw(text):
    """三月七的訊息是簡體，顯示前轉成台灣繁體。"""
    global _converter
    if _converter is None:
        from opencc import OpenCC
        _converter = OpenCC("s2twp")
    return _converter.convert(text)


_converter = None


def _all_steps(engine):
    return ["檢查環境", "讀取角色", "規劃隊伍與體力", "寫入設定", "開始跑全部玩法"] + [name for key, name in OWN if engine.settings["modes"][key]]


class Engine(Base):
    kind = "desk"
    TASKS = {
        "all": ("一鍵全自動", _all_steps, "_do_all"),
        "export": ("讀取角色並規劃", ["檢查環境", "讀取角色", "規劃隊伍與體力", "寫入設定"], "_do_export"),
        "plan": ("重新規劃", ["規劃隊伍與體力", "寫入設定"], "_do_plan"),
        "guide": ("更新攻略", ["下載攻略", "重新規劃"], "update_guide"),
        "install": ("安裝三月七", ["下載並安裝"], "_do_install"),
        "peek": ("讀活動清單", ["準備遊戲", "讀清單"], "_do_own"),
        **{key: (name, ["準備遊戲", name], "_do_own") for key, name in OWN},
        "nonmain": ("支線與續聞", ["準備遊戲", "支線與續聞"], "_do_own"),
        **{key: (name, ["檢查環境"] + (["規劃隊伍與體力", "寫入設定"] if team else []) + [name], "_do_single")
           for key, (name, team) in SINGLE.items()},
    }

    def __init__(self, root):
        super().__init__(root)
        self.march, self.process = None, None
        self.operator = Operator(self.root)
        self._last_seen = 0.0

    def start(self, task, again=None, **options):
        from child_session import guard, SessionError
        try:
            guard()
        except SessionError as error:
            raise Problem(str(error)) from error
        return super().start(task, again, **options)

    def label(self, text):
        return to_tw(text)

    def tasks(self):
        return [{"id": key, "name": name} for key, (name, _) in SINGLE.items()]

    def skins(self):
        return self.march.avatar_keys(self.guide)[1] if self.march else {}

    def progress(self, job):
        if not job.run_id or not self.march:
            return None
        try:
            return m7a.progress(self.march.record(job.run_id))
        except Problem:
            return None

    def can_restore(self):
        return (self.backup / "config-original.yaml").exists()

    # ---------- 環境 ----------

    def seen(self):
        """有人打開畫面：離開一陣子再回來時馬上重新檢查環境。"""
        if time.time() - self._last_seen > 60:
            self._wake.set()
        self._last_seen = time.time()

    def new_token(self):
        import secrets
        self.state["token"] = secrets.token_urlsafe(12)
        self.save_state()

    def connect(self):
        folder = m7a.find_install(self.settings["m7a_path"])
        if folder is None:
            self.march = None
            return None
        if self.march is None or self.march.folder != folder:
            self.march = m7a.March7th(folder)
        return self.march

    def need_march(self):
        march = self.connect()
        if march is None:
            raise Problem("還沒安裝三月七小助手")
        return march

    def inspect(self):
        """檢查能不能跑，結果給兩個版本的首頁用。"""
        march = self.connect()
        if march is None:
            self.environment = {"code": "missing"}
            return
        try:
            status = march.status(0)
        except Problem as problem:
            self.environment = {"code": "broken", "text": str(problem)}
            return
        active = status.get("active_run") or {}
        code = "ok"
        if not status.get("first_run_completed"):
            code = "consent"
        elif not status.get("cloud_game_enable") and not status.get("game_path_exists"):
            code = "game"
        elif active and not self.busy():
            code = "elsewhere"
        self.environment = {
            "code": code, "version": status.get("version"), "folder": str(march.folder),
            "uac": status.get("elevation") == "uac", "cloud": bool(status.get("cloud_game_enable")),
            "window": bool(status.get("gui_running")),
            "active": m7a.STEP_TW.get(active.get("task"), active.get("task")) if active else None,
        }

    def watch(self):
        """背景執行緒：有人在看畫面時定期更新環境，並負責每天定時開跑。"""
        next_check = 0.0
        while True:
            now = time.time()
            if not self.busy() and now >= next_check and now - self._last_seen < 60:
                try:
                    self.inspect()
                except Exception as error:   # 環境檢查失敗不能讓整個程式停下來
                    self.environment = {"code": "broken", "text": f"檢查環境時出錯：{error}"}
                next_check = time.time() + 20
            try:
                self._tick()
            except Problem as problem:
                self.say(f"定時開跑失敗：{problem}")
            self._wake.wait(3)
            if self._wake.is_set():
                self._wake.clear()
                next_check = 0.0

    def _before_startup_recovery(self):
        # 狀態損壞時無法判斷是否剛執行過。只略過本次，重開亦然。
        now = datetime.now()
        if self.settings["schedule"] == f"{now:%H:%M}":
            self.state["skip_schedule_at"] = f"{now:%Y-%m-%d %H:%M}"
            self.startup_notice += "這次定時工作已略過，以免重複執行。"

    def _tick(self):
        from pc_lease import active
        if active():
            return  # This explicitly launched one-click session never auto-restarts.
        now = datetime.now()
        clock, today = self.settings["schedule"], f"{now:%Y-%m-%d}"
        if self.state.get("skip_schedule_at") == f"{now:%Y-%m-%d %H:%M}":
            return
        if clock and f"{now:%H:%M}" == clock and self.state.get("scheduled_on") != today and not self.busy():
            self.state["scheduled_on"] = today
            self.save_state()
            self.start("all")

    # ---------- 規劃 ----------

    def has_roster(self):
        if self.lab:
            return True
        march = self.connect()
        return bool(march and (march.characters() or {}).get("characters"))

    def settle(self, march):
        """看上次排的體力計畫刷掉了多少，記到每個角色頭上，避免同樣的素材重複刷。"""
        sent = self.state.get("sent") or []
        if not sent:
            return
        left = {}
        for row in march.read_config().get("power_plan") or ():
            if isinstance(row, (list, tuple)) and len(row) == 3 and isinstance(row[2], int):
                left[row[0], row[1]] = left.get((row[0], row[1]), 0) + row[2]
        farmed = self.state.setdefault("farmed", {})
        for item in sent:
            done = item["runs"] - min(item["runs"], left.get((item["kind"], item["domain"]), 0))
            item["runs"] -= done
            for share in item["for"]:
                take = min(done, share["runs"])
                share["runs"] -= take
                done -= take
                if take and share["cid"] in farmed:
                    record = farmed[share["cid"]]["done"]
                    record[item["domain"]] = record.get(item["domain"], 0) + take
        self.state["sent"] = [item for item in sent if item["runs"] > 0]

    def replan(self, march=None):
        """用目前的角色面板重新規劃。"""
        march = march or self.connect()
        export = self.lab or (march.characters() if march else None)
        if march and export and export.get("characters"):
            self.settle(march)
        return self.plan_for(export, march.domains() if march else P.Domains({}, {}))

    def apply(self, march):
        """把隊伍、刷本與玩法開關寫進三月七。"""
        changes, notes = m7a.settings_for(self.plan, march, self.guide, self.settings)
        march.write_config(changes, self.backup)
        farm = self.plan.get("farm") or {}
        self.state["sent"] = copy.deepcopy(farm.get("plan") or []) if self.settings["farm"] == "auto" else []
        self.save_state()
        return notes

    def stale(self, march):
        export = self.lab or march.characters()
        if not export or not (self.lab or export.get("complete")):
            return True
        try:
            when = datetime.fromisoformat(export["exported_at"])
        except (KeyError, TypeError, ValueError):
            return True
        if datetime.now(when.tzinfo) - when > timedelta(days=self.settings["export_days"]):
            return True
        # 上次讀取之後強化過角色，舊的面板已經不準
        return self.state.get("grown_at", 0) > when.timestamp()

    # ---------- 執行 ----------

    def _march_task(self, job, task):
        march = self.need_march()

        def started(process):
            self.process = process

        def identified(run_id):
            job.run_id = run_id
            job.inner = next((i for i, step in enumerate(job.steps) if step["state"] == "running"), len(job.steps) - 1)

        try:
            code = march.run(task, self.say, started, identified)
        finally:
            self.process = None
        record = march.record(job.run_id) if job.run_id else None
        if code and record:
            job.shot = record.get("screenshot")
        if job.stopping or code == 6:
            job.stopping = True
            raise Problem(m7a.EXIT[6])
        if task == "character_export" and not code:
            self.use_scan()
        if code:
            reason = to_tw(str((record or {}).get("error") or "")).strip()
            raise Problem(m7a.EXIT.get(code, f"三月七結束代碼 {code}") + (f"：{reason}" if reason else ""))

    def _check(self, job):
        march = self.need_march()
        march.ready()
        if job.stopping:
            raise Problem(m7a.EXIT[6])
        return march

    def _plan_and_apply(self, job, march, index):
        job.step(index)
        self.replan(march)
        if job.stopping:
            raise Problem(m7a.EXIT[6])
        job.step(index + 1)
        job.hints = self.apply(march)

    def _do_all(self, job, fresh=False):
        job.step(0)
        march = self._check(job)
        job.step(1)
        if fresh or self.stale(march):
            self._march_task(job, "character_export")
        self._plan_and_apply(job, march, 2)
        job.step(4)
        job.run_id = None
        trouble = None
        own = [key for key, _ in OWN if self.settings["modes"][key]]
        try:
            self._march_task(job, "main")
        except Problem as problem:
            if job.stopping or not own:
                raise
            trouble = str(problem)       # 日常沒全過，強化和主線照樣可以跑
            job.steps[4]["state"] = "failed"
            self.say(trouble)
        try:
            self._own(job, own, 5)
        finally:
            if trouble:
                job.steps[4]["state"] = "failed"
                job.hints = [*job.hints, "三月七那一段沒有全部完成：" + trouble]

    def _do_export(self, job):
        job.step(0)
        march = self._check(job)
        job.step(1)
        self._march_task(job, "character_export")
        self._plan_and_apply(job, march, 2)

    def _do_plan(self, job):
        self._plan_and_apply(job, self.need_march(), 0)

    def _do_install(self, job):
        job.step(0)

        def note(text):
            job.note = text

        folder = m7a.install(m7a.default_target(), note)
        self.update({"m7a_path": str(folder)})
        self.march = None
        job.hints = ["下一步：在電腦上打開 March7th Launcher，讀完免責聲明按同意，再回來這裡"]

    def _do_single(self, job):
        task = job.task
        job.step(0)
        march = self._check(job)
        if SINGLE[task][1]:
            self._plan_and_apply(job, march, 1)
            mode = CHALLENGE.get(task)
            if mode and not march.read_config().get(f"{task}_enable"):
                raise Problem(job.hints[0] if job.hints else f"{P.MODES[mode]}沒有打開，到「設定」把它打開")
            job.step(3)
        else:
            job.step(1)
        self._march_task(job, task)

    # ---------- 自己的操作員：強化、支線、主線 ----------

    def _do_own(self, job):
        job.step(0)
        march = self.connect()
        if march and not self.operator.game_open():
            # 遊戲還沒開：有三月七就請它開好、登入完
            try:
                self._march_task(job, "game")
            except Problem:
                if job.stopping:
                    raise
        job.step(1)
        self._own(job, [job.task], 1)

    def _own(self, job, keys, first):
        """請操作員照順序做這幾件事，一次權限視窗就夠。"""
        settings = {k: self.settings[k] for k in ("story", "grow", "ai", "jade")}
        if self.lab:
            from bot.hoyolab import advice
            settings["role_advice"] = advice(self.guide,self.lab,self.plan)
        orders, places = [], []
        for number, key in enumerate(keys):
            order = {"kind": key, "settings": settings}
            if key == "grow":
                if not self.plan:
                    raise Problem("還沒有養成順序，先按「讀取角色」")
                order["queue"] = self.growth()
                if not order["queue"]:
                    self.say("要養的角色都沒有明顯缺口，這次不用強化")
                    continue
            orders.append(order)
            places.append(first + number)
        if not orders:
            return
        steps = job.steps
        view = [steps[i] for i in places]
        self.operator.run(orders, job, self.say, view)
        if "grow" in keys:
            self.state["grown_at"] = time.time()
            self.save_state()

    def control(self, action):
        job = self.job
        if not self.busy():
            active = (self.environment or {}).get("code") == "elsewhere"
            if action == "stop" and active and self.need_march().control("stop"):
                return
            raise Problem("現在沒有在跑")
        if action == "stop":
            job.stopping = True
            job.note = "正在停止…"
        if self.operator.running:
            self.operator.control(action)
            return
        if self.process is not None and not self.need_march().control(action) and action != "stop":
            raise Problem("三月七沒有回應，再按一次試試")
        if action == "pause":
            job.note = "已暫停"
        elif action == "resume":
            job.note = ""

    def restore(self):
        if self.busy():
            raise Problem("先停止正在跑的項目再還原")
        self.need_march().restore_config(self.backup)
        self.state["sent"] = []
        self.save_state()

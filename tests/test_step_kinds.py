import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from test_video_recovery import Session, screen       # 順便把 app 加進路徑
from bot import steps
from bot.agent import ASKED, FADING, MEMO, ROOM, RULES, SHOWN, Agent
from bot.body import PlayerDecision
from bot.pilot import Pilot
from bot.quest import GAIN, LONG, MARKS, NOTHING, SPARE, UNREAD, UNSETTLED, Blocked, Quests, Tracker
from bot.riddles import riddle
from bot.run import Run, Stuck
from bot.words import fold

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import make_steps       # noqa: E402

# 自己編的對照表：一句話 → 代號（w 有標記要先走過去、d 對話、c 打贏、g 底下還有小步驟、i 目標在室內）
LINES = {"在北邊廣場和一位老朋友碰頭": "wd", "前往舊倉庫和守衛隊長會合": "wd", "和倉庫管理員聊聊最近的怪事": "wd",
         "照管理員給的線索四處找找": "g", "交還舊的零件": "wdi", "前往山腳旅店尋找遺失的零件": "wdi", "擊敗闖進倉庫的機械獸群": "wc"}
_kept = None


def setUpModule():
    """把自己編的對照表裝進去。專案裡沒有附對照表，平常全部照動詞判斷。"""
    global _kept
    steps._load()
    _kept = steps._exact, steps._near, steps._kinds
    kinds, whole, near, _ = make_steps.prints({steps.key(line): kind for line, kind in LINES.items()})
    steps._exact, steps._near, steps._kinds = whole, near, tuple(kinds)
    steps._found.clear()


def tearDownModule():
    steps._exact, steps._near, steps._kinds = _kept
    steps._found.clear()


class StepKinds(unittest.TestCase):
    """任務追蹤的那一句話 → 這一步是哪一類。有對照表就查表，查不到的看動詞。"""

    def test_lines_in_the_table_get_their_kind(self):
        for line, code, kind in (("在北邊廣場和一位老朋友碰頭", "wd", steps.TALK), ("前往舊倉庫和守衛隊長會合", "wd", steps.TALK),
                                 ("照管理員給的線索四處找找", "g", steps.GROUP), ("交還舊的零件", "wdi", steps.TALK)):
            with self.subTest(line=line):
                self.assertEqual((steps.code(line), steps.sort(line)), (code, kind))
                self.assertEqual(steps.sort(fold(line)), kind)                     # 程式裡拿到的是折成簡體的

    def test_target_inside_a_building_is_known_beforehand(self):

        self.assertTrue(steps.indoor("交還舊的零件"))
        self.assertTrue(steps.indoor("前往山腳旅店尋找遺失的零件"))
        self.assertFalse(steps.indoor("前往舊倉庫和守衛隊長會合"))
        self.assertFalse(steps.indoor("這一句話不在表裡"))

    def test_counts_and_marks_do_not_matter(self):
        self.assertEqual(steps.key("交還舊的零件（0/1）"), steps.key("  交還舊的零件 "))
        self.assertEqual(steps.key("<unbreak>#1</unbreak>交還{NICKNAME}舊的零件"), steps.key("交還舊的零件"))
        self.assertEqual(steps.code("交還舊的零件 0/1"), "wdi")

    def test_a_line_read_slightly_wrong_still_matches(self):
        # 字壓在景色上常會認錯一兩個：差一個字、多一個字、少一個字都還查得到
        for line in ("前往舊倉庫和守衛隊長會台", "前往舊倉庫和守衛隊長會合一", "往舊倉庫和守衛隊長會合"):
            with self.subTest(line=line):
                self.assertEqual(steps.code(line), "wd")
        self.assertEqual(steps.code("前往舊倉庫和守衛"), "")                       # 差太多就不算
        self.assertEqual(steps.code("交還零件"), "")                               # 太短的不猜

    def test_verbs_decide_when_the_table_has_no_such_line(self):
        for line, kind in (("擊敗擋路的機械守衛", steps.FIGHT), ("前往某個表裡沒有的地方並擊敗敵人", steps.FIGHT), ("回覆表裡沒有的簡訊", steps.PANEL),
                           ("調查表裡沒有的奇怪裝置", steps.PROP), ("和表裡沒有的人聊聊近況", steps.TALK), ("前往表裡沒有的地方", steps.WALK),
                           ("這句話沒有動詞", steps.OTHER), ("", steps.OTHER)):
            with self.subTest(line=line):
                self.assertEqual(steps.code(line), "")
                self.assertEqual(steps.sort(line), kind)

    def test_limits(self):
        self.assertEqual(steps.limit("這句話沒有動詞"), LONG)                      # 分不出來的照舊
        self.assertEqual(steps.limit("照管理員給的線索四處找找"), LONG)        # 底下還有好幾個小步驟
        self.assertEqual(steps.limit("前往舊倉庫和守衛隊長會合"), steps.LIMIT[steps.WALK])
        for line in ("回覆表裡沒有的簡訊", "前往表裡沒有的地方", "擊敗擋路的機械守衛"):        # 只是照動詞猜的，不拿來縮短時限
            self.assertEqual(steps.limit(line), LONG)
        self.assertTrue(all(60 <= seconds <= LONG for seconds in steps.LIMIT.values()))
        for line in ("在北邊廣場和一位老朋友碰頭", "交還舊的零件"):               # 有標記要先走過去的，不會比走路的時間短
            self.assertGreaterEqual(steps.limit(line), steps.LIMIT[steps.WALK])

    def test_six_characters_are_too_few_to_guess_from(self):
        self.assertEqual(steps.code("交還舊的零件"), "wdi")                        # 整句對得上的照樣查得到
        self.assertEqual(steps.code("交還舊的零什"), "")                           # 六個字差一個字：太容易和別的句子撞在一起，不猜
        self.assertEqual(steps.NEAR_FROM, 7)

    def test_the_project_ships_no_table(self):

        self.assertFalse((ROOT / "app/bot/steps_data.py").exists())
        self.assertIn("app/bot/steps_data.py", (ROOT / ".gitignore").read_text(encoding="utf-8").split())
        with patch.object(steps, "_exact", None), patch.object(steps, "_near", None), patch.object(steps, "_kinds", ()), patch.object(steps, "_found", {}):
            self.assertEqual(steps.code("交還舊的零件"), "")
            self.assertEqual((steps._exact, steps._near), (b"", b""))

    def test_a_table_holds_fingerprints_not_sentences(self):
        kinds, whole, near, dropped = make_steps.prints({steps.key(line): kind for line, kind in LINES.items()})
        width = steps.SIZE + 1
        self.assertEqual((len(whole) // width, dropped), (len(LINES), 0))
        for rows in (whole, near):
            self.assertEqual(len(rows) % width, 0)
            signs = [rows[at:at + steps.SIZE] for at in range(0, len(rows), width)]
            self.assertEqual(signs, sorted(set(signs)))                            # 排好、沒有重複，二分法才找得到
            self.assertTrue(all(rows[at + steps.SIZE] < len(kinds) for at in range(0, len(rows), width)))
            for line in LINES:
                self.assertNotIn(steps.key(line).encode("utf-8"), rows)            # 句子本身不在裡面
        short = {words[:at] + words[at + 1:] for words in map(steps.key, LINES) if len(words) >= steps.NEAR_FROM for at in range(len(words))}
        self.assertEqual(len(near) // width, len(short))                           # 每一句「少任何一個字」的樣子各一筆（疊字只算一次）

    def test_the_same_near_miss_from_two_kinds_is_left_out(self):
        table = {steps.key("前往東邊的舊倉庫看看"): "wd", steps.key("前往西邊的舊倉庫看看"): "wc"}      # 只差一個字、類別不同
        with patch.object(steps, "_found", {}):
            kinds, whole, near, dropped = make_steps.prints(table)
            with patch.object(steps, "_exact", whole), patch.object(steps, "_near", near), patch.object(steps, "_kinds", tuple(kinds)):
                self.assertEqual(dropped, 1)
                self.assertEqual(steps.code("前往東邊的舊倉庫看看"), "wd")
                self.assertEqual(steps.code("前往南邊的舊倉庫看看"), "")               # 像兩句、類別又不同：不猜

    def test_the_tool_builds_a_table_from_made_up_data(self):
        """產生工具用自己編的三個小步驟跑一次（資料夾的排法照它要的），不需要任何遊戲資料。"""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("TextMap", "ExcelOutput", "Config/Level/Mission/1"):
                (root / name).mkdir(parents=True)
            (root / "TextMap/TextMapCHT.json").write_text(json.dumps({"11": "前往舊倉庫和守衛隊長會合", "12": "擊敗闖進倉庫的機械獸群", "13": "短"}), encoding="utf-8")
            (root / "ExcelOutput/SubMission.json").write_text(json.dumps([{"SubMissionID": 1, "TargetText": {"Hash": 11}}, {"SubMissionID": 2, "TargetText": {"Hash": 12}},
                                                                            {"SubMissionID": 3, "TargetText": {"Hash": 13}}]), encoding="utf-8")
            (root / "ExcelOutput/MazeFloor.json").write_text(json.dumps([{"FloorID": 7, "FloorType": "Indoor"}]), encoding="utf-8")
            (root / "Config/Level/Mission/1/MissionInfo_1.partial.json").write_text(json.dumps({"SubMissionList": [
                {"ID": 1, "FinishType": "Talk", "WayPointType": "NPC", "WayPointFloorID": 7}, {"ID": 2, "FinishType": "StageWin"},
                {"ID": 3, "FinishType": "Talk"}]}), encoding="utf-8")
            table, count, seen = make_steps.build(root)
        self.assertEqual((count, seen), (3, 2))                                    # 太短的那一句不收
        self.assertEqual(table, {steps.key("前往舊倉庫和守衛隊長會合"): "wdi", steps.key("擊敗闖進倉庫的機械獸群"): "c"})

    def test_a_fingerprint_depends_only_on_the_folded_line(self):
        self.assertEqual(steps.mark(steps.key("交還舊的零件 0/1")), steps.mark(steps.key("交还旧的零件")))
        self.assertEqual(len(steps.mark("交还旧的零件")), steps.SIZE)
        self.assertNotEqual(steps.mark("交还旧的零件"), steps.mark("交还旧的零件", True))       # 整句和「少一個字的樣子」分開算

    def test_without_the_table_everything_falls_back_to_verbs(self):
        with patch.object(steps, "_exact", b""), patch.object(steps, "_near", b""), patch.object(steps, "_found", {}):
            self.assertEqual(steps.code("交還舊的零件"), "")
            self.assertEqual(steps.sort("前往舊倉庫和守衛隊長見面"), steps.TALK)        # 「見面」
            self.assertEqual(steps.limit("交還舊的零件"), LONG)


def quests(kind="side"):
    q = Quests(Mock())
    q.run = Run(say=Mock())
    q.kind = kind
    return q


def read(title, goal, lines=None, link=""):
    """左上角讀到的一次（Quests._tracker 回傳的東西）。"""
    each = tuple(lines) if lines is not None else (fold(goal),) if goal else ()
    return Tracker(fold(title), fold(goal), link, "　".join(part for part in (title, goal) if part), each,
                   "".join(line for line in each if not line.startswith("非必要")))


class Timed(unittest.TestCase):
    def setUp(self):
        self.now = 1000.0
        for name in ("bot.quest.clock.now", "bot.run.clock.now"):
            clock = patch(name, side_effect=lambda: self.now)
            clock.start()
            self.addCleanup(clock.stop)


class StepLimits(Timed):
    """這一步多久沒進展算卡住：照類別，不再一律 900 秒。"""

    def world(self, q, goal, lines=None):
        q._tracker = Mock(return_value=read("任務", goal, lines))
        self.assertIsNone(q._read_goal(screen()))                          # 沒有任務名稱可以比（q.name 是空的）：照讀到的做，只是不會算已驗證

    def test_a_new_step_gets_its_kind_and_limit(self):
        q = quests()
        self.world(q, "交還舊的零件")
        self.assertEqual((q.sort, q.allow), (steps.TALK, steps.LIMIT[steps.WALK]))
        self.world(q, "照管理員給的線索四處找找")
        self.assertEqual((q.sort, q.allow), (steps.GROUP, LONG))

    def test_one_line_of_several_is_enough(self):
        # 左上角有兩行：必要的一行和「非必要」的一行。整句接起來查不到，一行一行查得到
        q = quests()
        self.world(q, "交還舊的零件非必要和路人聊聊", lines=[fold("交還舊的零件"), fold("非必要：和路人聊聊")])
        self.assertEqual(q.sort, steps.TALK)
        self.assertEqual(q.allow, steps.LIMIT[steps.WALK])

    def trigger(self, q, after):
        """人在大世界、任務一直沒動，過了 after 秒：有沒有去求助。"""
        q._help = Mock(return_value=True)
        q._read_goal = Mock(return_value=None)
        q.checked, q.since, q.fought = -9.0, self.now, q.respond.fights
        self.now += after
        view = screen()
        view.marker = Mock(return_value=None)
        q.prompts, q._search = Mock(return_value=[]), Mock(return_value=True)
        q.guide = None
        q.walker = Mock(fails=0)
        q.respond.fights = q.fought
        q._world(view)
        return q._help.called

    def test_a_walking_step_asks_for_help_sooner_than_before(self):
        q = quests()
        q.goal, q.sort, q.allow = "x", steps.WALK, steps.LIMIT[steps.WALK]
        self.assertFalse(self.trigger(q, steps.LIMIT[steps.WALK] - 5))
        self.assertTrue(self.trigger(q, steps.LIMIT[steps.WALK] + 5))
        self.assertLess(steps.LIMIT[steps.WALK], LONG)

    def test_an_unknown_step_waits_as_long_as_before(self):
        q = quests()
        q.goal = "x"
        self.assertEqual(q.allow, LONG)                                    # 還沒讀到目標之前也是舊的秒數
        self.assertFalse(self.trigger(q, LONG - 5))
        self.assertTrue(self.trigger(q, LONG + 5))

    def test_getting_closer_counts_as_progress(self):
        q = quests()
        q.since = self.now
        q._closer(300)
        self.now += 400
        q._closer(300 - GAIN + 1)                                          # 差一點，不算
        self.assertEqual(q.since, 1000.0)
        q._closer(300 - GAIN)                                              # 近了 GAIN 公尺：沒進展的時間歸零
        self.assertEqual((q.since, q.nearest, q.spare), (self.now, 300 - GAIN, SPARE - 400))

    def test_the_extra_time_runs_out(self):
        # 忽遠忽近繞圈子：多給的時間用完就不再歸零
        q = quests()
        q.since = self.now
        q._closer(900)
        given = 0
        for meters in range(890, 0, -10):
            self.now += 300
            q._closer(meters)
            given = self.now - 1000 - (self.now - q.since)
        self.assertEqual(q.spare, 0)
        self.assertEqual(given, SPARE)
        self.assertGreater(self.now - q.since, LONG)                       # 所以最後還是會被當成卡住

    def test_a_marker_that_jumps_away_starts_over(self):
        q = quests()
        q.since = self.now
        q._closer(12)
        q._closer(180)                                                     # 換成下一個比較遠的目標
        self.assertEqual((q.nearest, q.since, q.spare), (180, 1000.0, SPARE))

    def test_a_new_step_starts_over(self):
        q = quests()
        q.nearest, q.spare, q.handed, q.sort, q.allow = 30, 10, True, steps.PANEL, 360
        q._fresh()
        self.assertEqual((q.nearest, q.spare, q.handed), (None, SPARE, False))
        self.assertEqual((q.sort, q.allow), (steps.OTHER, LONG))           # 上一步的時限不會留到下一個任務


class Tally(Timed):


    def test_nothing_to_say_before_any_step_ends(self):
        self.assertEqual(Run(say=Mock()).score(), "")

    def test_counts_and_share(self):
        run = Run(say=Mock())
        for kind, outcome in ((steps.WALK, steps.DONE), (steps.WALK, steps.DONE), (steps.WALK, steps.GIVEN), (steps.TALK, steps.DONE),
                              (steps.PROP, steps.FAILED), (steps.TALK, steps.UNKNOWN), (steps.WALK, steps.SWITCHED), (steps.FIGHT, steps.SWITCHED)):
            run.count(kind, outcome)
        run.waited = 120.0
        self.now += 1200
        text = run.score()
        self.assertIn("90%", text)
        self.assertIn("共 20 分鐘，等你 2 分鐘", text)
        for part in ("走路 2/3", "對話 1/2", "機關 0/1", "玩家接手 1", "失敗 1", "不確定 1", "換了任務 2"):
            self.assertIn(part, text)
        self.assertNotIn("戰鬥", text)                                      # 只有「換了任務」的那一類沒有結束的步驟，不列
        self.assertEqual(run.facts["steps"][steps.WALK], {steps.DONE: 2, steps.GIVEN: 1, steps.SWITCHED: 1})     # 會跟著紀錄檔一起存
        json.dumps(run.facts)

    def test_only_done_counts_as_ours(self):
        run = Run(say=Mock())
        run.count(steps.WALK, steps.UNKNOWN)
        run.count(steps.WALK, "隨便寫的")                                   # 不認得的結果不會被當成做完
        self.assertEqual(run.tally, {steps.WALK: {steps.UNKNOWN: 2}})
        self.assertIn("確認是自己做完的步驟：走路 0/2。其他：不確定 2", run.score())
        only = Run(say=Mock())
        only.count(steps.WALK, steps.SWITCHED)
        self.assertIn("沒有確認做完的步驟。其他：換了任務 1", only.score())

    def test_the_reason_is_kept_in_the_trace(self):
        run = Run(say=Mock())
        run.trace = Mock()
        run.count(steps.TALK, steps.DONE, "換成下一步，這一步裡：對話")
        run.trace.assert_called_once_with("步驟", steps.TALK, "已驗證：換成下一步，這一步裡：對話")

    def test_waiting_for_the_player_is_timed(self):
        run = Run(say=Mock())
        with patch("bot.run.clock.wait", side_effect=lambda s: setattr(self, "now", self.now + s)):
            with self.assertRaises(Stuck):
                run.ask("幫個忙", lambda: False, minutes=1)
            self.assertAlmostEqual(run.waited, 60, delta=4)
            run.ask("再幫一次", lambda: True, minutes=5)                    # 馬上就好了
        self.assertAlmostEqual(run.waited, 63, delta=5)
        self.assertEqual(run.facts["waited"], round(run.waited, 1))

    def step(self, q, goal, title="某個支線"):
        q._tracker = Mock(return_value=read(title, goal))
        q.body.look.return_value = self.world()
        return q._read_goal(self.world())

    @staticmethod
    def world(badge=None):
        v = screen()
        v.map, v.badge = object(), badge
        return v

    def quest(self):
        q = quests()
        q.name = "某個支線"
        q._not_mine, q._next = Mock(return_value=True), Mock(return_value=True)
        return q

    def test_a_changed_line_alone_is_not_a_finished_step(self):
        q = self.quest()
        self.step(q, "前往舊倉庫和守衛隊長會合")
        self.assertEqual(q.run.tally, {})                                  # 第一步才剛開始
        self.step(q, "和倉庫管理員聊聊最近的怪事")                              # 字換了，但這一步裡沒有看到程式自己做了什麼
        self.assertEqual(q.run.tally, {steps.TALK: {steps.UNKNOWN: 1}})
        self.step(q, "和倉庫管理員聊聊最近的怪事")                              # 同一步，不會重複算
        self.assertEqual(q.run.tally, {steps.TALK: {steps.UNKNOWN: 1}})

    def test_it_is_done_when_the_program_did_the_matching_thing(self):
        q = self.quest()
        self.step(q, "前往舊倉庫和守衛隊長會合")                                # 對照表：走過去再對話
        q.proof.add(steps.TALKED)
        self.step(q, "和倉庫管理員聊聊最近的怪事")
        self.assertEqual(q.run.tally, {steps.TALK: {steps.DONE: 1}})
        self.assertEqual(q.proof, set())                                   # 新的一步從頭記

    def test_walking_up_to_it_does_not_prove_a_talk_or_a_fight(self):
        for kind, need in ((steps.TALK, steps.TALKED), (steps.FIGHT, steps.FOUGHT)):
            self.assertFalse(steps.proven(kind, {steps.ARRIVED}, True))
            self.assertTrue(steps.proven(kind, {steps.ARRIVED, need}, True))
        self.assertTrue(steps.proven(steps.TALK, {steps.USED}, True))      # 點了有反應（交給他、調查）也算
        self.assertTrue(steps.proven(steps.WALK, {steps.ARRIVED}, True))
        self.assertFalse(steps.proven(steps.WALK, set(), True))

    def test_a_guessed_kind_is_never_proof(self):

        everything = {steps.TALKED, steps.FOUGHT, steps.ARRIVED, steps.USED, steps.PAGED, steps.SOLVED}
        for kind in steps.ORDER:
            self.assertFalse(steps.proven(kind, everything, False), kind)
        for kind in (steps.GROUP, steps.OTHER):                            # 沒有對得上的東西可以看的類別，查得到表也不算
            self.assertFalse(steps.proven(kind, everything, True), kind)
        for kind, good, bad in ((steps.WALK, steps.ARRIVED, steps.TALKED), (steps.PANEL, steps.PAGED, steps.USED),
                                (steps.PROP, steps.SOLVED, steps.ARRIVED), (steps.PROP, steps.USED, steps.FOUGHT)):
            self.assertTrue(steps.proven(kind, {good}, True), kind)
            self.assertFalse(steps.proven(kind, {bad}, True), kind)

    def test_without_a_table_no_step_is_ever_verified(self):
        """實際出貨的樣子：沒有對照表。舊的一步照動詞猜是戰鬥、只對話過、左上角兩次都是同一句新目標，以前記成已驗證。"""
        with patch.object(steps, "_exact", b""), patch.object(steps, "_near", b""), patch.object(steps, "_kinds", ()), \
                patch.dict(steps._found, clear=True):
            self.assertFalse(steps.ready())
            for did in ({steps.TALKED}, {steps.FOUGHT}, {steps.FOUGHT, steps.ARRIVED, steps.USED}):
                q = self.quest()
                self.step(q, self.C)
                self.assertEqual((q.sort, q.known), (steps.FIGHT, False))
                q.proof |= did
                self.step(q, self.B)
                self.assertEqual(q.run.tally, {steps.FIGHT: {steps.UNKNOWN: 1}})
                self.assertEqual(q.run.facts["steps_acted"], {steps.FIGHT: 1})     # 有操作過另外記，不算進已驗證
                self.assertIn("戰鬥 0/1", q.run.score())
                self.assertIn("沒有附步驟分類表", q.run.score())
        self.assertTrue(steps.ready())

    def test_having_acted_is_kept_apart_from_verified(self):
        run = Run(say=Mock())
        run.count(steps.TALK, steps.UNKNOWN, acted=True)
        run.count(steps.TALK, steps.UNKNOWN)
        run.count(steps.TALK, steps.DONE, acted=True)                      # 已驗證的本來就做過事，不重複記
        run.count(steps.WALK, steps.FAILED, acted=True)                    # 失敗、玩家接手的也不記
        self.assertEqual(run.facts["steps"], {steps.TALK: {steps.UNKNOWN: 2, steps.DONE: 1}, steps.WALK: {steps.FAILED: 1}})
        self.assertEqual(run.facts["steps_acted"], {steps.TALK: 1})
        self.assertIn("對話 1/3", run.score())
        self.assertIn("有 1 步程式操作過，但沒辦法驗證", run.score())

    def test_what_the_program_did_is_noted_as_it_goes(self):
        q = Quests(Mock())
        q.kind = "side"
        q._closer(40)
        self.assertEqual(q.proof, set())
        q._closer(8)
        self.assertEqual(q.proof, {steps.ARRIVED})
        for seen, proof in (("talk", steps.TALKED), ("choose", steps.TALKED), ("fight", steps.FOUGHT)):
            q.proof = set()
            view = screen()
            q.body.look.return_value, q.respond.step = view, Mock(return_value=seen)
            q._stalled = Mock(return_value=False)
            q._turn()
            self.assertEqual(q.proof, {proof}, seen)

    def test_a_step_the_player_helped_with_is_not_ours(self):
        q = self.quest()
        self.step(q, "調查表裡沒有的奇怪裝置")
        q.handed, q.proof = True, {steps.USED}
        self.step(q, "前往舊倉庫和守衛隊長會合")
        self.assertEqual(q.run.tally, {steps.PROP: {steps.GIVEN: 1}})
        self.assertFalse(q.handed)

    def test_another_quest_in_the_tracker_is_not_a_finished_step(self):

        q = self.quest()
        self.step(q, "前往舊倉庫和守衛隊長會合")
        q.proof.add(steps.TALKED)
        self.step(q, "和列車上的人說話", title="完全不相干的另一件事")
        self.assertEqual(q.run.tally, {steps.TALK: {steps.SWITCHED: 1}})
        q._not_mine.assert_called_once()

    def feed(self, q, *reads, away=False):
        """左上角依序讀到這幾次（名稱, 目標）；用完之後一直是最後一次。away：再看的那一張不在大世界。"""
        left = list(reads)
        q._tracker = Mock(side_effect=lambda view: read(*(left.pop(0) if len(left) > 1 else left[0])))
        q.body.look.return_value = self.world()
        if away:
            q.body.look.return_value.map = None
        return q._read_goal(self.world())

    @staticmethod
    def fields(q):
        return q.title, q.goal, q.words, tuple(q.lines), q.must, q.link

    A, B, C = "和倉庫管理員聊聊最近的怪事", "前往舊倉庫和守衛隊長會合", "擊敗闖進倉庫的機械獸群"

    def test_three_different_lines_in_a_row_settle_nothing(self):

        q = self.quest()
        self.step(q, self.A)
        q.proof.add(steps.TALKED)
        q.checked = self.now
        self.assertIs(self.feed(q, ("某個支線", self.B), ("某個支線", self.C)), True)      # 這一輪什麼都不做
        self.assertEqual((q.run.tally, q.goal, q.checked), ({}, fold(self.A), 0))        # 不結算、目標不換、下一輪馬上再看
        self.assertEqual(q.proof, {steps.TALKED})
        self.assertEqual(q.unsure, 1)

    def test_readings_that_never_agree_end_in_choosing_again(self):

        q = self.quest()
        self.step(q, self.A)
        q.proof.add(steps.TALKED)
        before = self.fields(q)
        self.assertEqual(before[1:5], (fold(self.A), f"某個支線　{self.A}", (fold(self.A),), fold(self.A)))
        for _ in range(2):
            self.assertIs(self.feed(q, ("某個支線", self.B), ("某個支線", self.C)), True)
            self.assertEqual(self.fields(q), before)                       # 名稱、目標、每一行、必要的字、連結：全部還是原來那一組
            q._next.assert_not_called()
        self.assertIs(self.feed(q, ("某個支線", self.B), ("某個支線", self.C)), True)
        q._next.assert_called_once()                                       # 回任務頁重新選
        self.assertEqual(q.run.tally, {steps.TALK: {steps.UNKNOWN: 1}})
        self.assertEqual((q.goal, q.unsure, q.redone, q.proof), ("", 0, 1, set()))
        self.assertNotIn(fold(self.C), q.must)                             # 沒有把第三句的字留下來用

    def test_a_steady_reading_after_an_unsteady_one_carries_on(self):
        """恢復：讀不穩一輪之後讀得好好的，就照常；不會留下次數。"""
        q = self.quest()
        self.step(q, self.A)
        q.proof.add(steps.TALKED)
        self.assertIs(self.feed(q, ("某個支線", self.B), ("某個支線", self.C)), True)
        self.assertIsNone(self.feed(q, ("某個支線", self.A)))               # 其實沒有換
        self.assertEqual((q.unsure, q.goal, q.run.tally), (0, fold(self.A), {}))
        self.assertIs(self.feed(q, ("某個支線", self.B), ("某個支線", self.C)), True)
        self.assertIsNone(self.feed(q, ("某個支線", self.B), ("某個支線", self.B)))      # 真的換了，這次兩次一樣
        self.assertEqual(self.fields(q)[1:5], (fold(self.B), f"某個支線　{self.B}", (fold(self.B),), fold(self.B)))
        self.assertEqual((q.unsure, q.redone, q.run.tally), (0, 0, {steps.TALK: {steps.DONE: 1}}))
        q._next.assert_not_called()

    def test_choosing_again_three_times_in_a_row_gives_the_quest_up(self):
        q = self.quest()
        for round in range(3):
            self.step(q, self.A)
            for _ in range(2):
                self.assertIs(self.feed(q, ("某個支線", self.B), ("某個支線", self.C)), True)
            if round < 2:
                self.assertIs(self.feed(q, ("某個支線", self.B), ("某個支線", self.C)), True)
                self.assertEqual(q.redone, round + 1)
            else:
                with self.assertRaises(Blocked):                           # 不在任務頁進進出出
                    self.feed(q, ("某個支線", self.B), ("某個支線", self.C))
        self.assertEqual(q._next.call_count, 2)
        self.assertEqual(q.goal, fold(self.A))                             # 留給 play 記成失敗、跳過這個任務

    def test_a_new_line_under_an_unreadable_name_is_not_taken(self):

        for title in ("", "某", "某個", "某個支", "線支個某"):                # 讀不到、只讀到前面幾個字、字一樣但順序不一樣
            with self.subTest(title=title):
                q = self.quest()
                self.step(q, self.A)
                q.proof.add(steps.TALKED)
                before = self.fields(q)
                for _ in range(2):
                    self.assertIs(self.feed(q, (title, self.B), (title, self.B)), True)      # 先不換，下一輪馬上再看
                    self.assertEqual((self.fields(q), q.run.tally, q.checked), (before, {}, 0))
                self.assertIs(self.feed(q, (title, self.B), (title, self.B)), True)
                q._next.assert_called_once()                               # 一直認不出來：回任務頁重新選
                self.assertEqual(q.run.tally, {steps.TALK: {steps.UNKNOWN: 1}})
                self.assertEqual((q.goal, q.redone), ("", 1))

    def test_the_name_coming_back_in_time_settles_it(self):
        q = self.quest()
        self.step(q, self.A)
        q.proof.add(steps.TALKED)
        self.assertIs(self.feed(q, ("", self.B), ("", self.B)), True)
        self.assertIsNone(self.feed(q, ("某個支線", self.B), ("某個支線", self.B)))      # 下一輪名稱讀到了
        self.assertEqual((q.goal, q.run.tally), (fold(self.B), {steps.TALK: {steps.DONE: 1}}))
        q._next.assert_not_called()

    def test_one_of_the_two_names_unreadable_is_not_enough(self):
        for names in (("某個支線", ""), ("", "某個支線")):
            q = self.quest()
            self.step(q, self.A)
            q.proof.add(steps.TALKED)
            self.assertIs(self.feed(q, (names[0], self.B), (names[1], self.B)), True)
            self.assertEqual((q.goal, q.run.tally), (fold(self.A), {}))

    def test_right_after_choosing_the_first_line_is_taken_as_read(self):
        """剛在任務頁選好（名稱是自己點的）：第一次讀到的目標照用，名稱讀不到也一樣；讀到的是別的任務才回去重選。"""
        q = self.quest()
        self.assertIsNone(self.step(q, self.A, title=""))
        self.assertEqual(q.goal, fold(self.A))
        q._not_mine.assert_not_called()
        q = self.quest()
        self.assertIs(self.step(q, self.A, title="完全不相干的另一件事"), True)
        q._not_mine.assert_called_once()

    def test_the_same_step_read_again_only_refreshes_under_its_own_name(self):
        q = self.quest()
        self.step(q, "交還舊的零件")
        typo = "交還舊的零伴"                                               # 同一步，認錯一個字
        self.assertIsNone(self.feed(q, ("", typo)))
        self.assertEqual((q.must, q.words), (fold("交還舊的零件"), "某個支線　交還舊的零件"))      # 名稱讀不到的那一次不拿來用
        q._tracker = Mock(return_value=read("某個支線", "交還舊的零件", lines=(fold("交還舊的零件"), fold("非必要：和路人聊聊")), link="前往任务目标"))
        self.assertIsNone(q._read_goal(self.world()))
        self.assertEqual((q.must, q.link, len(q.lines)), (fold("交還舊的零件"), "前往任务目标", 2))    # 認得出名稱：整組換成最新的
        self.assertEqual(q.run.tally, {})

    def test_with_no_name_to_compare_nothing_is_verified(self):
        """沒有任務名稱可以比（名稱不到兩個字）：照讀到的做，但不知道是不是同一個任務，所以不算已驗證。"""
        q = self.quest()
        q.name = ""
        self.step(q, self.A)
        q.proof.add(steps.TALKED)
        self.assertIsNone(self.feed(q, ("某個支線", self.B), ("某個支線", self.B)))
        self.assertEqual((q.goal, q.run.tally), (fold(self.B), {steps.TALK: {steps.UNKNOWN: 1}}))

    def test_telling_whose_quest_it_is(self):

        q = self.quest()
        q.name = "甲乙丙丁"
        self.assertIs(q._mine(fold("甲乙丙丁")), True)
        self.assertIsNone(q._mine(fold("丁丙乙甲")))                        # 字一樣、順序不一樣
        self.assertIsNone(q._mine(fold("甲乙丙")))                          # 少讀一個字
        q.name = "阿爾法計畫"
        for title, mine in (("阿爾法計畫", True), ("阿爾法·計畫", True), ("阿爾法計劃", True), ("阿爾法汁畫", True),      # 一樣、只差標點、同一個字的另一種寫法、認錯一個字
                            ("阿爾法計", None), ("今阿爾法計畫", None), ("阿爾", None), ("", None),                       # 少讀、多讀、讀不到
                            ("計畫法爾阿", None), ("阿爾去汁畫", None),                                                   # 順序不一樣、錯兩個字
                            ("完全不相干的另一件事", False), ("阿爾貝托的煩惱", False)):
            self.assertIs(q._mine(fold(title)), mine, title)
        q.name = "漫遊記其一"                                               # 只差數字、順序、上下的是另一個任務，不是認錯
        for title in ("漫遊記其二", "漫遊記其三"):
            self.assertIsNone(q._mine(fold(title)), title)
        q.name = "老宅的秘密上"
        self.assertIsNone(q._mine(fold("老宅的秘密下")))
        self.assertIsNone(q._mine(fold("老宅的秘密中")))
        q.name = "十二個字以上的任務名稱可以錯兩個"
        self.assertIs(q._mine(fold("十二個字以上的任務名稱可以錯兩個").replace("任", "仕").replace("名", "各")), True)
        self.assertIsNone(q._mine(fold("十二個字以上的任務名稱可以錯兩個").replace("任", "仕").replace("名", "各").replace("可", "叮")))
        q.name = "下山"                                                    # 官方真的有兩個字的名稱：要一字不差
        self.assertIs(q._mine(fold("下山")), True)
        self.assertIsNone(q._mine(fold("下")))
        self.assertIsNone(q._mine(fold("上山")))
        q.name = "辛克爾"
        self.assertIsNone(q._mine(fold("辛克的")))                          # 不到四個字的，錯一個就不算
        q.name = "山"
        self.assertIsNone(q._mine(fold("山")))                              # 沒有東西可以比
        q.kind, q.name = "event", "阿爾法計畫"
        self.assertIsNone(q._mine(fold("阿爾法計畫")))

    def test_a_scrambled_name_is_never_a_verified_step(self):

        q = self.quest()
        q.name = "甲乙丙丁"
        self.step(q, self.A, title="甲乙丙丁")
        q.proof.add(steps.TALKED)
        before = self.fields(q)
        self.assertIs(self.feed(q, ("丁丙乙甲", self.B), ("丁丙乙甲", self.B)), True)      # 不換上去，再看
        self.assertEqual((self.fields(q), q.run.tally), (before, {}))
        for _ in range(2):
            self.feed(q, ("丁丙乙甲", self.B), ("丁丙乙甲", self.B))
        self.assertEqual(q.run.tally, {steps.TALK: {steps.UNKNOWN: 1}})     # 一直是這樣：記不確定、回任務頁重新選
        q._next.assert_called_once()

    def test_a_name_that_is_only_close_goes_on_but_verifies_nothing(self):
        """「接著做」和「驗收」分開：名稱照順序幾乎一樣（認錯一個字）可以接著做；要記成已驗證得兩次都一字不差。"""
        for first, second, outcome in (("阿爾法計畫", "阿爾法計畫", steps.DONE), ("阿爾法汁畫", "阿爾法汁畫", steps.UNKNOWN),
                                       ("阿爾法計畫", "阿爾法汁畫", steps.UNKNOWN), ("阿爾法汁畫", "阿爾法計畫", steps.UNKNOWN)):
            with self.subTest(first=first, second=second):
                q = self.quest()
                q.name = "阿爾法計畫"
                self.step(q, self.A, title="阿爾法計畫")
                q.proof.add(steps.TALKED)
                self.assertIsNone(self.feed(q, (first, self.B), (second, self.B)))
                self.assertEqual((q.goal, q.run.tally), (fold(self.B), {steps.TALK: {outcome: 1}}))
                q._next.assert_not_called()

    def test_choosing_again_is_bounded_whatever_the_reason(self):

        q = self.quest()
        goals = [self.A, self.B, self.C, "交還舊的零件", "照管理員給的線索四處找找"]
        self.step(q, goals[0])
        for k in (1, 2):
            for _ in range(3):
                self.assertIs(self.feed(q, ("", goals[k]), ("", goals[k])), True)
            self.assertEqual((q._next.call_count, q.redone, q.goal), (k, k, ""))
            self.assertIsNone(self.feed(q, ("", goals[k])))                # 重選完，第一次讀到的目標照用；次數不歸零
            self.assertEqual(q.redone, k)
        for _ in range(2):
            self.assertIs(self.feed(q, ("", goals[3]), ("", goals[3])), True)
        with self.assertRaises(Blocked):                                   # 第三次不再重選：跳過這個任務
            self.feed(q, ("", goals[3]), ("", goals[3]))
        self.assertEqual(q._next.call_count, 2)
        self.assertEqual(q.goal, fold(goals[2]))                           # 留給 play 記成失敗；沒有換成第四句
        self.assertNotIn(steps.DONE, [name for row in q.run.tally.values() for name in row])

    def test_a_second_look_without_the_line_is_no_confirmation(self):

        q = self.quest()
        self.step(q, self.A)
        q.proof.add(steps.TALKED)
        before = self.fields(q)
        for round in (1, 2):
            self.assertIs(self.feed(q, ("某個支線", self.B), ("某個支線", "")), True)
            self.assertEqual((self.fields(q), q.unsure, q.run.tally, q.checked), (before, round, {}, 0))
        self.assertIs(self.feed(q, ("某個支線", self.B), ("", "")), True)                # 整個追蹤欄都沒讀到也一樣
        q._next.assert_called_once()                                       # 第三輪：記不確定、回任務頁重新選
        self.assertEqual(q.run.tally, {steps.TALK: {steps.UNKNOWN: 1}})

    def test_the_three_ways_a_second_look_can_go(self):
        """對照：A→B→A 是認錯一次（照舊）、A→B→B 是換了（照新的）、A→B→C 和 A→B→空 都是沒有確認。"""
        for second, result, goal, unsure in ((self.A, None, self.A, 0), (self.B, None, self.B, 0), (self.C, True, self.A, 2), ("", True, self.A, 2)):
            with self.subTest(second=second):
                q = self.quest()
                self.step(q, self.A)
                q.unsure = 1                                               # 前一輪已經讀不穩過一次
                self.assertIs(self.feed(q, ("某個支線", self.B), ("某個支線", second)), result)
                self.assertEqual((q.goal, q.unsure), (fold(goal), unsure))

    def test_a_second_look_away_from_the_world_is_counted(self):

        q = self.quest()
        self.step(q, self.A)
        seen = []
        with self.assertRaises(Blocked) as stopped:
            for _ in range(40):
                seen.append((self.feed(q, ("某個支線", self.B), away=True), q.unsure, q.redone, q._next.call_count))
                if q.goal == "":
                    self.step(q, self.A)                                   # 重選之後左上角又是原來那一句
        self.assertEqual(seen[:4], [(True, 0, 0, 0), (True, 1, 0, 0), (True, 2, 0, 0), (True, 0, 1, 1)])
        self.assertEqual(len(seen), 11)                                    # 第 12 輪停：每次重選前 1 輪不算＋3 輪，重選 2 次，第三次要重選時停
        self.assertEqual(q._next.call_count, 2)
        self.assertIn("不在大世界", str(stopped.exception))                 # 為什麼停寫得出來
        self.assertNotIn(steps.DONE, [name for row in q.run.tally.values() for name in row])

    def test_a_scene_handled_in_between_starts_the_free_look_over(self):
        """世界 → 發現換了、再看時劇情開始 → 劇情處理完 → 世界：這是正常的，不能算成讀不穩。只是一般頁面或認不出的畫面不重算。"""
        q = self.quest()
        self.step(q, self.A)
        for kind, away in (("talk", 0), ("fight", 0), ("loading", 0), ("page", 1), ("unknown", 1)):
            self.assertIs(self.feed(q, ("某個支線", self.B), away=True), True)
            self.assertEqual((q.away, q.unsure), (1, 0))
            q.body.look.return_value, q.respond.step = screen(), Mock(return_value=kind)
            q._stalled, q._go_there = Mock(return_value=False), Mock(return_value=True)
            q._turn()
            self.assertEqual(q.away, away, kind)
            q.away = 0
        self.assertIs(self.feed(q, ("某個支線", self.B), away=True), True)
        self.assertIsNone(self.feed(q, ("某個支線", self.B), ("某個支線", self.B)))       # 讀穩了：歸零
        self.assertEqual((q.away, q.unsure, q.goal), (0, 0, fold(self.B)))

    def test_every_kind_of_failed_confirmation_shares_one_limit(self):
        """混在一起也一樣有上限：兩次不一樣、第二次沒讀到目標、名稱認不出來、再看時不在大世界。"""
        def fail(q, how):
            if how == "away":
                return self.feed(q, ("某個支線", self.B), away=True)
            return self.feed(q, ("某個支線", self.B), {"differs": ("某個支線", self.C), "empty": ("某個支線", ""), "nameless": ("", self.B)}[how])
        q = self.quest()
        self.step(q, self.A)
        q.away = 1                                                         # 不算的那一次已經用掉了
        rounds = ["differs", "empty", "away", "nameless", "away", "differs", "empty", "away"]
        for number, how in enumerate(rounds, 1):
            self.assertIs(fail(q, how), True, how)
            self.assertEqual((q.unsure, q.redone), (number % 3, number // 3), (number, how))
            if q.goal == "":
                self.step(q, self.A)
                q.away = 1
        with self.assertRaises(Blocked):
            fail(q, "nameless")
        self.assertEqual(q._next.call_count, 2)

    def test_another_quest_twice_is_a_switch_even_without_its_line(self):
        """左上角兩次都是別的任務的名稱、目標那一行沒讀到：以前因為沒有目標就照舊的做下去。"""
        q = self.quest()
        q.name = "阿爾法計畫"
        self.step(q, self.A, title="阿爾法計畫")
        self.assertIs(self.feed(q, ("完全不相干的另一件事", ""), ("完全不相干的另一件事", "")), True)
        self.assertEqual(q.run.tally, {steps.TALK: {steps.SWITCHED: 1}})
        q._not_mine.assert_called_once()

    def test_marks_are_compared_after_folding(self):

        self.assertEqual((fold("Ⅱ"), fold("Ⅳ"), fold("ＩＶ"), fold("２")), ("ii", "iv", "iv", "2"))
        self.assertTrue(set(fold("".join(MARKS))) <= MARKS)                 # 清單本身就是折過的樣子
        for name, title in (("甲乙丙丁Ⅱ", "甲乙丙丁Ⅳ"), ("甲乙丙丁II", "甲乙丙丁IV"), ("甲乙丙丁ii", "甲乙丙丁iv"), ("甲乙丙丁ＩＩ", "甲乙丙丁iv"),
                            ("甲乙丙丁A", "甲乙丙丁B"), ("甲乙丙丁a", "甲乙丙丁B"), ("甲乙丙丁２", "甲乙丙丁３"), ("甲乙丙丁2", "甲乙丙丁３"),
                            ("甲乙丙丁其一", "甲乙丙丁其二"), ("甲乙丙丁上", "甲乙丙丁下"),
                            ("甲乙丙丁Ⅱ", "甲乙丙丁Ⅲ"), ("甲乙丙丁Ⅸ", "甲乙丙丁Ⅹ")):       # 最後兩組折起來長度不一樣
            q = self.quest()
            q.name = name
            self.assertIsNone(q._mine(fold(title)), (name, title))
            self.assertFalse(q._exact(fold(title)))
        q = self.quest()
        q.name = "甲乙丙丁Ⅱ"
        for same in ("甲乙丙丁Ⅱ", "甲乙丙丁II", "甲乙丙丁ii", "甲乙丙丁ＩＩ", "甲乙·丙丁 Ⅱ"):      # 同一個名稱的不同寫法
            self.assertIs(q._mine(fold(same)), True, same)
            self.assertTrue(q._exact(fold(same)), same)
        self.assertIs(q._mine(fold("甲乙丙了Ⅱ")), True)                     # 普通的字認錯一個：可以接著做
        self.assertFalse(q._exact(fold("甲乙丙了Ⅱ")))                       # 但不拿來驗收
        self.assertIsNone(q._mine(fold("甲乙丙丁")))                        # 少了後面的序號：長度不一樣
        # 分不出來的：名稱完全一樣的兩個任務。名稱上沒有東西可以分，這裡只記下現在的行為
        self.assertTrue(q._exact(fold("甲乙丙丁Ⅱ")))

    def seen_in_turn(self, q, kind):
        """_turn 看到一張不是大世界的畫面（劇情、戰鬥、讀取…）。"""
        q.body.look.return_value, q.respond.step = screen(), Mock(return_value=kind)
        q._stalled, q._go_there = Mock(return_value=False), Mock(return_value=True)
        return q._turn()

    def test_nothing_goes_on_from_the_old_state_while_unconfirmed(self):

        q = self.quest()
        self.step(q, self.A)
        q.spot, q.checked = (700, 300), self.now                           # 正照著 A 的標記走，剛讀過左上角
        self.now += 3
        self.assertIs(self.feed(q, ("某個支線", self.B), away=True), True)
        self.assertEqual((q.checked, q.pending[0], q.goal), (0, "再看一次時不在大世界", fold(self.A)))
        self.now += .5
        q.checked = self.now - .1                                          # 就算有人剛把它設回去
        q._read_goal = Mock(return_value=True)
        view = self.world()
        view.marker = Mock(return_value=(700, 300, 46))
        self.assertIs(q._world(view), True)
        q._read_goal.assert_called_once()                                  # 還沒確認：一定先重讀
        view.marker.assert_not_called()                                    # 沒有去找舊的標記
        q.walker.step.assert_not_called() if isinstance(q.walker, Mock) else None

    def test_what_happens_while_unconfirmed_is_not_credited_to_the_step(self):
        """左上角已經換了（還沒確認）才發生的對話，不能算成舊的一步做過的事。"""
        q = self.quest()
        self.step(q, self.A)                                               # 表裡的對話
        self.assertIs(self.feed(q, ("某個支線", self.B), away=True), True)
        self.seen_in_turn(q, "talk")
        self.seen_in_turn(q, "fight")
        self.assertEqual(q.proof, set())
        self.assertIsNone(self.feed(q, ("某個支線", self.B), ("某個支線", self.B)))
        self.assertEqual(q.run.tally, {steps.TALK: {steps.UNKNOWN: 1}})
        self.assertIsNone(q.pending)
        self.seen_in_turn(q, "talk")                                       # 確認之後照常記
        self.assertEqual(q.proof, {steps.TALKED})
        q = self.quest()                                                   # 對照：先對話、才換，兩次一致 → 已驗證
        self.step(q, self.A)
        self.seen_in_turn(q, "talk")
        self.assertIsNone(self.feed(q, ("某個支線", self.B), ("某個支線", self.B)))
        self.assertEqual(q.run.tally, {steps.TALK: {steps.DONE: 1}})

    def unconfirmed_then(self, q, kind, seconds):
        """大世界那一張沒有確認（再看時不在大世界），接著 _turn 看到 kind，過了 seconds 秒。照 _world 的走法呼叫。"""
        q._tracker = Mock(return_value=read("某個支線", self.B))
        q.body.look.return_value = screen()
        q.checked = 0
        result = q._world(self.world())
        self.now += seconds
        self.seen_in_turn(q, kind)
        return result

    def test_unconfirmed_and_loading_taking_turns_stops_in_time(self):

        q = self.quest()
        self.step(q, self.A)
        start, results = self.now, []
        with self.assertRaises(Blocked) as stopped:
            for _ in range(15):
                results.append(self.unconfirmed_then(q, "loading", 100))
                self.now += 6.6
        self.assertEqual(results, [True, True])                            # 第三次就停（213 秒），不是第十五次
        self.assertLess(self.now - start, UNSETTLED + 110)
        self.assertIn("確認不了", str(stopped.exception))
        self.assertIn("不在大世界", str(stopped.exception))
        self.assertEqual((q.goal, q.run.tally), (fold(self.A), {}))        # 沒有換上去；留給 play 記成失敗
        self.assertLess(UNSETTLED, steps.LIMIT[steps.WALK])                 # 比任何一類步驟自己的時限都短

    def test_talking_or_fighting_meanwhile_is_not_counted_as_waiting(self):
        """對話、戰鬥進行中不算時間（和這一步自己的時限一樣）；確認了就整個歸零。"""
        q = self.quest()
        self.step(q, self.A)
        for kind in ("talk", "fight", "talk", "choose"):
            self.assertIs(self.unconfirmed_then(q, kind, 150), True)       # 每一輪都超過一百秒，但中間都在對話或戰鬥
        self.assertIsNotNone(q.pending)
        self.assertIsNone(self.feed(q, ("某個支線", self.B), ("某個支線", self.B)))
        self.assertIsNone(q.pending)
        q = self.quest()                                                   # 一般頁面、認不出的畫面不是進展：照算時間
        self.step(q, self.A)
        with self.assertRaises(Blocked):
            for kind in ("page", "unknown", "page", "unknown"):
                self.unconfirmed_then(q, kind, 100)
        q._next.assert_not_called()                                        # 時間先到：不是重選，是停
        q = self.quest()                                                   # 間隔短的話是次數先到：第四輪重選（那一輪不算的＋三輪）
        self.step(q, self.A)
        for kind in ("page", "unknown", "page", "unknown"):
            self.unconfirmed_then(q, kind, 20)
        q._next.assert_called_once()

    def test_giving_the_quest_up_clears_the_unconfirmed_state(self):
        q = self.quest()
        self.step(q, self.A)
        self.feed(q, ("某個支線", self.B), away=True)
        self.assertIsNotNone(q.pending)
        q._fresh()
        self.assertEqual((q.pending, q.away, q.unsure), (None, 0, 0))

    def test_a_recognised_step_change_clears_the_count(self):
        q = self.quest()
        self.step(q, self.A)
        for _ in range(3):
            self.feed(q, ("", self.B), ("", self.B))
        self.assertEqual(q.redone, 1)
        self.assertIsNone(self.feed(q, ("某個支線", self.B)))               # 重選完第一次讀到：不歸零
        self.assertEqual(q.redone, 1)
        self.assertIsNone(self.feed(q, ("某個支線", self.C), ("某個支線", self.C)))      # 認得出任務、兩次一致的新目標：歸零
        self.assertEqual(q.redone, 0)
        q = self.quest()                                                   # 兩種原因混在一起也是同一個上限
        self.step(q, self.A)
        for _ in range(3):
            self.feed(q, ("某個支線", self.B), ("某個支線", self.C))
        self.feed(q, ("某個支線", self.A))
        for _ in range(3):
            self.feed(q, ("", self.B), ("", self.B))
        self.feed(q, ("", self.B))
        self.assertEqual(q.redone, 2)
        for _ in range(2):
            self.feed(q, ("某個支線", self.C), ("某個支線", self.A))
        with self.assertRaises(Blocked):
            self.feed(q, ("某個支線", self.C), ("某個支線", self.A))

    def test_reading_the_tracker_changes_nothing_by_itself(self):
        """以前 _tracked 一讀就把字寫進 self.must、self.lines、self.words；_moved 之類只是想看一眼的地方也會改到。"""
        q = self.quest()
        self.step(q, self.A)
        before = self.fields(q)
        q._tracker = Mock(return_value=read("某個支線", self.C))
        self.assertTrue(q._moved(self.world(), fold(self.A)))
        self.assertEqual(q._tracked(self.world()), (fold("某個支線"), fold(self.C), ""))
        self.assertEqual(self.fields(q), before)

    def test_one_wrong_reading_is_not_a_new_step(self):
        q = self.quest()
        self.step(q, self.A)
        q.proof.add(steps.TALKED)
        self.assertIsNone(self.feed(q, ("某個支線", self.B), ("某個支線", self.A)))
        self.assertEqual((q.run.tally, q.goal, q.proof), ({}, fold(self.A), {steps.TALKED}))

    def test_the_same_new_line_twice_is_a_new_step(self):
        q = self.quest()
        self.step(q, self.A)
        q.proof.add(steps.TALKED)
        self.assertIsNone(self.feed(q, ("某個支線", self.B), ("某個支線", self.B)))
        self.assertEqual((q.run.tally, q.goal), ({steps.TALK: {steps.DONE: 1}}, fold(self.B)))

    def test_the_old_steps_own_kind_decides_not_the_new_one(self):

        unknown = "這一句對照表裡絕對查不到"
        q = self.quest()
        self.step(q, self.C)
        self.assertEqual((q.sort, q.known), (steps.FIGHT, True))
        q.proof.add(steps.TALKED)
        self.step(q, unknown)
        self.assertEqual(q.run.tally, {steps.FIGHT: {steps.UNKNOWN: 1}})
        self.assertFalse(q.known)                                          # 新的一步自己的
        q = self.quest()                                                   # 反過來：舊的一步只是照動詞猜的，新的一步在表裡
        self.step(q, "擊敗擋路的機械守衛")
        self.assertEqual((q.sort, q.known), (steps.FIGHT, False))
        q.proof.add(steps.TALKED)
        self.step(q, self.C)
        self.assertEqual(q.run.tally, {steps.FIGHT: {steps.UNKNOWN: 1}})
        q = self.quest()                                                   # 對照組：表裡的戰鬥、真的打過
        self.step(q, self.C)
        q.proof.add(steps.FOUGHT)
        self.step(q, unknown)
        self.assertEqual(q.run.tally, {steps.FIGHT: {steps.DONE: 1}})

    def test_the_same_words_under_another_quest_is_a_switch(self):

        q = self.quest()
        q.name = "阿爾法計畫"
        self.step(q, self.A, title="阿爾法計畫")
        q.proof.add(steps.TALKED)
        self.assertIs(self.feed(q, ("完全不相干的另一件事", self.A), ("完全不相干的另一件事", self.A)), True)
        self.assertEqual(q.run.tally, {steps.TALK: {steps.SWITCHED: 1}})
        q._not_mine.assert_called_once()                                   # 回任務頁重新選

    def test_another_name_seen_only_once_neither_switches_nor_goes_on(self):
        q = self.quest()
        q.name = "阿爾法計畫"
        self.step(q, self.A, title="阿爾法計畫")
        q.checked = self.now
        self.assertIs(self.feed(q, ("完全不相干的另一件事", self.A), ("阿爾法計畫", self.A)), True)      # 還沒確認之前，這一輪不照舊任務做
        self.assertEqual((q.run.tally, q.checked), ({}, 0))
        q._not_mine.assert_not_called()
        self.assertIsNone(self.feed(q, ("阿爾法計畫", self.A)))             # 下一輪讀得好好的：照常
        self.assertEqual(q.unsure, 0)

    def test_an_unreadable_name_is_not_another_quest(self):
        q = self.quest()
        q.name = "阿爾法計畫"
        self.assertFalse(q._other_quest(""))
        self.assertTrue(q._other_quest(fold("完全不相干的另一件事")))
        self.assertFalse(q._other_quest(fold("阿爾法計畫")))

    def test_an_empty_tracker_is_never_proof(self):
        q = self.quest()
        self.step(q, "交還舊的零件")
        q.proof.add(steps.TALKED)
        q._tracker = Mock(return_value=NOTHING)
        q._finished, q._next = Mock(), Mock(return_value=True)
        q._read_goal(self.world())
        self.now += 5
        self.assertTrue(q._read_goal(self.world()))                        # 流程照舊：去選下一個
        self.assertEqual(q.run.tally, {steps.TALK: {steps.UNKNOWN: 1}})     # 但不說是自己做完的
        q._finished.assert_called_once()

    def test_unreadable_words_with_the_icon_still_there_are_not_an_empty_tracker(self):

        q = self.quest()
        self.step(q, "交還舊的零件")
        q._tracker = Mock(return_value=NOTHING)
        q._finished, q._next = Mock(), Mock(return_value=True)
        seen = self.world(badge=Mock())
        q._read_goal(seen)
        self.now += 5
        self.assertIsNone(q._read_goal(seen))                              # 照原來的目標做下去
        self.assertEqual((q.run.tally, q.goal), ({}, fold("交還舊的零件")))
        q._finished.assert_not_called()
        self.now += UNREAD                                                 # 圖示可能認錯：不會一直等
        self.assertTrue(q._read_goal(seen))
        self.assertEqual(q.run.tally, {steps.TALK: {steps.UNKNOWN: 1}})

    def test_a_blocked_step_is_a_failure_counted_once(self):
        q = quests()
        q.track = Mock(return_value=True)
        q._remind = Mock()

        def turn():
            q.goal, q.sort, q.name = "x", steps.WALK, "某個支線"
            raise Blocked("走不到，試過重新傳送")
        q._turn = Mock(side_effect=turn)
        q._another = Mock(return_value=False)
        q.respond.home = Mock(return_value=True)
        q._pass_over = Mock(side_effect=lambda trouble: (q.left.append(q.name), setattr(q, "goal", "")))
        with self.assertRaises(Stuck):
            q.play("side")
        self.assertEqual(q.run.tally, {steps.WALK: {steps.FAILED: 1}})
        self.assertFalse(any("自己操作" in call.args[0] for call in q.run._say.call_args_list))      # 最後一句要留給「為什麼停」，成績由 Pilot 說

    def test_how_a_stopped_step_is_filed(self):
        for trouble, handed, outcome in ((Blocked("走不到"), False, steps.FAILED), (Blocked("等了 6 分鐘沒有人處理"), True, steps.FAILED),
                                         (PlayerDecision("要不要交請你決定"), False, steps.GIVEN)):
            with self.subTest(trouble=trouble):
                q = quests()
                q.goal, q.sort, q.handed = "x", steps.WALK, handed
                q._ended("stopped", trouble)
                self.assertEqual(q.run.tally, {steps.WALK: {outcome: 1}})
        q = quests()
        q._ended("next")                                                   # 還沒有目標：沒有步驟可以結束
        self.assertEqual(q.run.tally, {})

    def test_the_pilot_says_the_score_after_the_quests_even_when_they_stop(self):
        for trouble in (None, Blocked("走不到")):
            with self.subTest(trouble=trouble):
                run = Run(say=Mock())
                pilot = Pilot(Mock(), Mock(), run, {}, {})
                run.count(steps.WALK, steps.DONE)
                quests = Mock()
                quests.play = Mock(side_effect=trouble, return_value=True)
                pilot.quests = Mock(return_value=quests)
                if trouble:
                    with self.assertRaises(Blocked):
                        pilot.quest("side")
                else:
                    self.assertTrue(pilot.quest("side"))
                self.assertIn("走路 1/1", run._say.call_args_list[-1].args[0])

    def test_the_pilot_says_nothing_when_no_step_ended(self):
        run = Run(say=Mock())
        pilot = Pilot(Mock(), Mock(), run, {}, {})
        pilot.quests = Mock(return_value=Mock(play=Mock(return_value=False)))
        self.assertFalse(pilot.quest("main"))
        run._say.assert_not_called()

    def test_asking_the_player_marks_the_step(self):
        q = quests()
        q.goal, q.name, q.words = "x", "某個支線", "某個支線　x"
        q.helper = None
        q.run.ask = Mock()
        q.run.moment = Mock()
        q._help(screen(), "這一步做了很久都沒有往前")
        self.assertTrue(q.handed)


class AgentNotes(Session):
    """AI 的筆記：固定四行；最早的紀錄快看不到、又還沒寫進筆記時，提醒它更新（Gamer 的記憶摘要也是這個時機）。"""

    def setUp(self):
        super().setUp()
        self.body.hands.kind = "phone"
        self.helper = Mock(ready=True)
        self.helper.shrink.return_value = (780, 360)
        self.view = screen(("紅色", 300, 300))
        self.body.look.return_value = self.view
        self.agent = Agent(self.body, self.helper, notes={})
        self.agent.start("某個活動", "過關")

    def turn(self, memo=None):
        answer = {"see": "看畫面", "do": [{"a": "wait", "s": 0}]}
        if memo:
            answer["memo"] = memo
        self.helper.ask.return_value = json.dumps(answer, ensure_ascii=False)
        self.agent.dull = 0
        self.agent.turn(self.view)
        return self.helper.ask.call_args.args[0]

    GOOD = "做完的：無\n試過沒用的：點紅色\n接下來：點綠色\n位置和資源：無"

    def test_rules_ask_for_the_four_lines(self):
        self.assertEqual(MEMO, ("做完的：", "試過沒用的：", "接下來：", "位置和資源："))
        for word in MEMO:
            self.assertIn(word, RULES)
        self.assertIn(f"最多 {ASKED} 字", RULES)                            # 寫給 AI 看的字數和程式裡的是同一個
        self.assertGreaterEqual(ROOM, ASKED)

    def test_a_note_without_the_four_lines_does_not_count_as_written(self):

        for _ in range(SHOWN - 1):
            self.turn()
        self.assertIn(FADING, self.turn(memo="先記一下"))
        asked = self.turn()
        self.assertIn(FADING, asked)                                       # 還是提醒
        self.assertIn("你上次寫的筆記沒有存", asked)
        for label in MEMO:
            self.assertIn(f"少了「{label}」", asked)                        # 少哪幾行說得出來
        self.assertNotIn("某個活動", self.agent.notes)                     # 沒有存
        self.assertIn("你的筆記：（還沒有）", asked)
        self.turn(memo="做完的：無\n接下來：點綠色")
        asked = self.turn()
        self.assertIn("少了「試過沒用的：」、少了「位置和資源：」", asked)
        self.assertNotIn("少了「做完的：」", asked)
        self.turn(memo=self.GOOD)
        asked = self.turn()
        self.assertNotIn(FADING, asked)
        self.assertNotIn("提醒", asked)
        self.assertEqual(self.agent.notes["某個活動"], self.GOOD)

    def test_what_makes_a_note_unfit(self):

        on_one_line = " ".join(label + "無" for label in MEMO)
        empty = "\n".join(MEMO)
        cut = ("做完的：" + "很" * ROOM + "\n試過沒用的：無\n接下來：無\n位置和資源：無")[:ROOM - 6] + "\n位置和資源："
        for note, why in ((on_one_line, "沒有自己一行"), (empty, "後面是空的"), (cut, "後面是空的"),
                          (self.GOOD + "\n接下來：再點一次", "寫了不只一次"), (self.GOOD + "很" * ROOM, f"超過 {ROOM} 個字"),
                          ("做完的：無\n試過沒用的：無\n接下來：無", "少了「位置和資源：」"), ("做完的：無\n試過沒用的：\n接下來：無\n位置和資源：無", "「試過沒用的：」後面是空的")):
            self.assertTrue(any(why in reason for reason in Agent.lacking(note)), (note[:30], Agent.lacking(note)))
        self.assertEqual(len(Agent.lacking(empty)), 4)
        for note in (self.GOOD, "做完的：\n- 第一關\n- 第二關\n試過沒用的：無\n接下來：打第三關\n位置和資源：無", "  做完的：無  \n\n試過沒用的：無\n接下來：無\n位置和資源：無\n"):
            self.assertEqual(Agent.lacking(note), [], note)                # 內容接著寫好幾行、前後有空白都可以

    def test_an_unfit_note_does_not_replace_the_last_good_one(self):
        self.turn(memo=self.GOOD)
        noted = self.agent.noted
        for bad in (" ".join(label + "無" for label in MEMO), "\n".join(MEMO), self.GOOD + "很" * ROOM, "亂寫"):
            self.turn(memo=bad)
            self.assertEqual(self.agent.notes["某個活動"], self.GOOD)      # 上一份合格的還在
            self.assertEqual(self.agent.noted, noted)                      # 也不算摘要過
            asked = self.turn()
            self.assertIn("你上次寫的筆記沒有存", asked)                   # 一直提醒到寫對為止
            self.assertIn("你的筆記：" + self.GOOD, asked)
            self.assertIn("你上次寫的筆記沒有存", self.turn())
        better = self.GOOD.replace("點綠色", "點藍色")
        self.turn(memo=better)
        self.assertEqual(self.agent.notes["某個活動"], better)
        self.assertNotIn("提醒", self.turn())
        self.turn(memo="亂寫")
        self.agent.start("另一個活動", "過關")                              # 換目標：不把上一個目標的提醒帶過來
        self.assertNotIn("沒有存", self.turn())

    def test_a_note_longer_than_the_room_is_not_cut_and_kept(self):
        long = "做完的：" + "很" * ROOM + "\n試過沒用的：無\n接下來：無\n位置和資源：無"
        for _ in range(SHOWN - 1):
            self.turn()
        self.turn(memo=long)
        self.assertNotIn("某個活動", self.agent.notes)                     # 以前切成 400 個字存起來，後三行不見了
        asked = self.turn()
        self.assertIn(FADING, asked)
        self.assertIn(f"超過 {ROOM} 個字", asked)
        fits = "做完的：" + "很" * (ASKED - 30) + "\n試過沒用的：無\n接下來：無\n位置和資源：無"
        self.assertLessEqual(len(fits), ASKED)
        self.turn(memo=fits)
        self.assertEqual(self.agent.notes["某個活動"], fits)
        self.assertNotIn(FADING, self.turn())

    def test_ignoring_the_reminder_keeps_it_coming(self):
        for _ in range(SHOWN - 1):
            self.turn()
        for _ in range(4):
            self.assertIn(FADING, self.turn())                             # 一直不寫，就一直提醒

    def test_an_old_free_form_note_is_asked_to_be_rewritten(self):
        self.agent.notes["某個活動"] = "上一版留下來的筆記，沒有分行"
        asked = self.turn()
        self.assertIn("存著的筆記不合格式", asked)
        self.assertIn("你的筆記：上一版留下來的筆記，沒有分行", asked)      # 舊的照樣給它看，請它重寫
        self.agent.notes["某個活動"] = self.GOOD
        self.assertNotIn("不合格式", self.turn())
        self.assertEqual(Agent.lacking(""), [])                            # 還沒有筆記不算少

    def test_reminder_only_when_the_oldest_line_is_about_to_go(self):
        asked = [self.turn() for _ in range(SHOWN + 1)]
        for number, text in enumerate(asked):                             # 第 number 次問的時候，前面已經有 number 筆
            self.assertEqual(FADING in text, number >= SHOWN - 1, number)

    def test_writing_the_note_stops_the_reminder(self):
        for _ in range(SHOWN - 1):
            self.turn()
        self.assertIn(FADING, self.turn(memo=self.GOOD))
        self.assertEqual(self.agent.notes["某個活動"].splitlines()[1], "試過沒用的：點紅色")
        self.assertNotIn(FADING, self.turn())
        for _ in range(SHOWN - 3):
            self.assertNotIn(FADING, self.turn())
        self.assertIn(FADING, self.turn())                                # 又累積到快看不到了

    def test_a_new_goal_starts_counting_again(self):
        for _ in range(SHOWN):
            self.turn()
        self.agent.start("某個活動", "下一關")
        self.assertNotIn(FADING, self.turn())


class PuzzleHints(unittest.TestCase):
    def test_three_puzzles_from_the_paper_have_hints(self):
        self.assertIn("天軸", riddle("操作引航羅盤"))
        self.assertIn("薄板", riddle("", "枘鑿六合"))
        self.assertIn("磁流", riddle("完成磁流解閾謎題，解鎖戰利品"))
        self.assertEqual(riddle("前往舊倉庫和守衛隊長會合"), "")


if __name__ == "__main__":
    unittest.main()

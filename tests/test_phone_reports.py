"""用暫存目錄與本機服務驗證紀錄預覽及 Android 分享，沒有網路上傳。"""
from http.cookiejar import CookieJar
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPCookieProcessor, ProxyHandler, Request
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "android/python")]
import phone
from bot import reports
from bot.run import Run
from core import Problem
import cutoff
from phone_engine import PhoneEngine

PRIVATE = "玩家名稱-UID-998877665"
NAME = "hsr-report-20261217-214312.zip"


def fixture(folder, name=NAME, task="export"):
    fields = {"task": task, "app": "3.7", "device": PRIVATE, "log": [PRIVATE],
              "steps": [{"name": "準備遊戲", "state": "success"},
                        {"name": "讀取角色", "state": "running"},
                        {"name": PRIVATE, "state": PRIVATE}]}
    with ZipFile(folder / name, "w") as z:
        z.writestr("run.json", json.dumps({"about": fields, "reason": PRIVATE, "texts": [PRIVATE]}))
        z.writestr("last.png", PRIVATE)
        z.writestr("pages/pages.json", PRIVATE)
    return name


class ReportTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.tasks = PhoneEngine.TASKS

    def test_five_newest_only_and_ignore_unrelated_files(self):
        self.assertEqual(reports.recent(self.folder), [])
        for n in range(7):
            fixture(self.folder, f"hsr-report-20261217-21431{n}.zip")
        for n in ("hsr-summary.zip", "hsr-report-20261344-254599.zip", "settings.json", "hsr-report-evil.zip"):
            (self.folder / n).touch()
        items = reports.recent(self.folder)
        self.assertEqual([r["date"][-2:] for r in items], ["16", "15", "14", "13", "12"])
        self.assertEqual(len(list(self.folder.iterdir())), 11)

    def test_summary_is_the_preview_and_has_no_free_text(self):
        fixture(self.folder)
        info = reports.preview(self.folder, NAME, self.tasks)
        data = info["summary"]
        self.assertEqual(data["任務"], "讀取角色並規劃")
        self.assertEqual(data["步驟"][-1], {"項目":"其他步驟", "狀態":"未知"})
        self.assertNotIn(PRIVATE, json.dumps(info, ensure_ascii=False))
        path = reports.prepare_share(self.folder, {**info, "summary":PRIVATE, "mode":"summary"}, self.tasks)
        with ZipFile(path) as z:
            self.assertEqual(z.namelist(), ["summary.json"])
            self.assertEqual(json.loads(z.read("summary.json")), data)
        self.assertEqual([x["name"] for x in reports.recent(self.folder)], [NAME])

    def test_real_report_and_interrupt_formats(self):
        run = Run()
        path = run.report(self.folder, PRIVATE, {"app":"3.7", "task":"daily", "steps":[], "log":[PRIVATE]})
        self.assertEqual(reports.preview(self.folder, path.name, self.tasks)["summary"]["任務"], "每日獎勵")
        name = cutoff.bundle(self.folder, {"going.json":{"task":PRIVATE, "steps":[], "log":[PRIVATE]},
                                          "about.json":{"app":PRIVATE, "why":PRIVATE}, "crash.txt":PRIVATE})
        info = reports.preview(self.folder, name, self.tasks)
        self.assertEqual(info["summary"], {"版本":"未知", "任務":"其他任務", "類型":"中斷紀錄", "步驟":[]})
        self.assertNotIn(PRIVATE, json.dumps(info, ensure_ascii=False))

    def test_reject_unrelated_and_symlink(self):
        (self.folder / "other.zip").touch()
        (self.folder / NAME).symlink_to(self.folder / "other.zip")
        for name in (None, {}, "other.zip", "../" + NAME, NAME, "hsr-summary.zip"):
            with self.subTest(name=name), self.assertRaises(Problem):
                reports.preview(self.folder, name, self.tasks)
        self.assertEqual(reports.recent(self.folder), [])

    def test_no_summary_still_allows_the_full_file(self):
        """舊版的紀錄沒有 steps、寫到一半的 ZIP、文字太多：整理不出摘要，但完整檔仍要分享得出去。"""
        def attempt():
            info = reports.preview(self.folder, NAME, self.tasks)
            self.assertIsNone(info["summary"])
            with self.assertRaises(Problem):
                reports.prepare_share(self.folder, {**info, "mode":"summary"}, self.tasks)
            with self.assertRaises(Problem):
                reports.prepare_share(self.folder, {**info, "mode":"full"}, self.tasks)
            self.assertEqual(reports.prepare_share(self.folder, {**info, "mode":"full", "confirmed":True}, self.tasks), self.folder / NAME)
        (self.folder / NAME).write_bytes(b"partial")
        attempt()
        old = json.dumps({"reason":PRIVATE, "about":{"task":"export", "about":[], "device":PRIVATE}, "events":[]}).encode()
        for body in (b"{}", b'{"about":null}', b"["*2000, b"x" * (reports.MAX_JSON+1), old):
            with ZipFile(self.folder / NAME, "w") as z:
                z.writestr("run.json", body)
            attempt()

    def test_replaced_or_deleted_after_preview(self):
        fixture(self.folder)
        item = reports.preview(self.folder, NAME, self.tasks)
        fixture(self.folder, task="all")
        for mode in ("summary", "full"):
            with self.assertRaises(Problem):
                reports.prepare_share(self.folder, {**item, "mode":mode, "confirmed":True}, self.tasks)
        (self.folder / NAME).unlink()
        with self.assertRaises(Problem):
            reports.prepare_share(self.folder, {**item, "mode":"summary"}, self.tasks)

    def test_new_share_does_not_replace_previous_summary(self):
        for index, task in enumerate(("daily", "plan", "claims", "grow", "chests", "peek")):
            fixture(self.folder, task=task)
            info = reports.preview(self.folder, NAME, self.tasks)
            path = reports.prepare_share(self.folder, {**info, "mode":"summary"}, self.tasks)
            if not index:
                first, original = path, path.read_bytes()
            elif index == 1:
                self.assertNotEqual(path, first)
                self.assertEqual(first.read_bytes(), original)
        self.assertEqual(len(list(self.folder.glob("hsr-summary-*.zip"))), 5)
        self.assertTrue((self.folder / NAME).exists())

    def test_local_api_and_explicit_full_confirmation(self):
        folder = self.folder / "reports"
        folder.mkdir()
        fixture(folder)
        bridge = Mock()
        bridge.ready.return_value = False
        bridge.enabled.return_value = False
        engine = Mock(root=self.folder, state={"token":"local-test-only"}, TASKS=self.tasks, bridge=bridge)
        import threading
        engine.lock = threading.RLock()
        with patch.object(phone, "PORT", 0):
            url, server = phone.open_door(engine, ROOT / "app/web")
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        client = build_opener(HTTPCookieProcessor(CookieJar()), ProxyHandler({}))
        origin = "http://127.0.0.1:" + str(server.server_port)

        def api(path, data=None):
            body = json.dumps(data).encode() if data is not None else None
            request = Request(origin + "/api/" + path, data=body, headers={"Origin":origin, "X-HSR":"1"})
            with client.open(request, timeout=3) as res:
                self.assertEqual(res.headers["Cache-Control"], "no-store")
                return json.load(res)

        with self.assertRaises(HTTPError) as err:
            api("reports")
        self.assertEqual(err.exception.code, 403)
        with client.open(url, timeout=3) as page:
            self.assertIn("摘要預覽", page.read().decode())
        self.assertEqual(api("reports")["reports"][0]["name"], NAME)
        info = api("report?name=" + NAME)
        request = {"name":NAME, "revision":info["revision"]}
        for change in ({}, {"mode":"full"}, {"mode":"full", "confirmed":"true"}, {"mode":"other"}):
            with self.assertRaises(HTTPError) as err:
                api("share", {**request, **change})
            self.assertEqual(err.exception.code, 409)
        bridge.share.assert_not_called()
        self.assertTrue(api("share", {**request, "mode":"summary"})["ok"])
        with ZipFile(bridge.share.call_args.args[0]) as z:
            self.assertEqual(json.loads(z.read("summary.json")), info["summary"])
        self.assertTrue(api("share", {**request, "mode":"full", "confirmed":True})["ok"])
        bridge.share.assert_called_with(str(folder / NAME))
        self.assertEqual(bridge.share.call_count, 2)

    @unittest.skipUnless(shutil.which("node"), "網頁事件測試需要 Node.js")
    def test_mobile_events(self):
        subprocess.run(["node", str(ROOT / "tests/mobile_reports.cjs")], check=True, timeout=15)

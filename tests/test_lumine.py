"""Exercise the shared operator against a real loopback HTTP stub, without a GPU."""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from bot.agent import Agent
from bot.ai import Helper
from bot.body import Stop
from bot.lumine import Server, decode, drive, port
from bot.run import Run


def action(keys="W", mouse="0 0 0"):
    return "<|action_start|>" + mouse + "<|action_sep|>" + keys + "<|action_end|>"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        data = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"null")
        self.server.calls.append((self.path, data, self.headers.get("Authorization")))
        reply = {"/health": {"reasoning": self.server.reasoning, "reasoning_history_rounds": 15,
                             "action_window_frames": 120}, "/reset": {},
                 "/v1/chat/completions": {"choices": [{"message": {"content": self.server.answer}}]}}
        self.send_response(200 if self.path in reply else 404)
        self.end_headers()
        self.wfile.write(json.dumps(reply.get(self.path)).encode())

    do_POST = do_GET


class LumineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Handler)
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/v1"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.server.calls = []
        self.server.reasoning = True
        self.server.answer = action("W Shift")
        self.view = SimpleNamespace(w=160, h=90, image=np.zeros((90, 160, 3), np.uint8),
                                    map=True, cover=None, dim=False, dark=False, texts=[],
                                    joined=lambda: "", title=lambda: "", layout=SimpleNamespace(unit=1))
        self.body = Mock(pauses=0, run=Run(lambda _: None))
        self.body.hands.front.return_value = True
        self.body.look.return_value = self.view
        self.helper = Helper("private", "Lumine2", self.url, limit=2)
        self.agent = Agent(self.body, self.helper)
        self.agent.start("支線", "尋路")

    def test_health_no_key_no_reset(self):
        helper = Helper("", "Lumine2", self.url)
        self.assertTrue(helper.ready)
        self.assertEqual(helper.test(), "")
        self.assertEqual(self.server.calls, [("/health", None, None)])
        self.assertFalse(Helper("", "other", self.url).ready)
        self.assertFalse(Helper("", "Lumine2", self.url, on=False).ready)

    def test_reasoning_history_and_budget(self):
        for _ in range(2):
            self.assertIsNone(self.agent.turn(self.view))
        self.assertFalse(self.helper.ready)
        self.assertEqual(self.agent.turn(self.view), "player")
        self.assertEqual([item[0] for item in self.server.calls],
                         ["/health", "/reset", "/v1/chat/completions", "/v1/chat/completions"])
        self.assertTrue(all(not auth for _, _, auth in self.server.calls))
        data = self.server.calls[-1][1]
        self.assertTrue(data["include_reasoning_context"])
        self.assertEqual(data["messages"][1]["observation_index"], 1)
        self.assertTrue(data["messages"][1]["content"][0]["image_url"].startswith("data:image/png;base64,iVBOR"))
        self.body.hands.stick.assert_called_with(0, run=True)
        self.body.hands.release.assert_called()

    def test_instant_mode(self):
        self.server.reasoning = False
        self.agent.turn(self.view)
        data = self.server.calls[-1][1]
        self.assertTrue(data["action_only"])
        self.assertNotIn("include_reasoning_context", data)

    def test_no_remote_or_credentials(self):
        for url in ("https://example.com", "http://127.0.0.1:80/x", "http://user@localhost:8000",
                    "http://localhost:8000/?key=secret", "http://192.168.1.10:8000"):
            with self.assertRaises(ValueError):
                port(url)

    def test_bad_batch_never_partially_executes(self):
        for raw in (action("W<|action_sep|>Alt"), action("W S"), action("LB W"), action() * 2,
                    action("W", "0 0 1"), action("W", "10000 0 0"), action("W<|action_sep|>" * 7)):
            with self.assertRaises(ValueError):
                decode(raw)
        self.server.answer = action("W<|action_sep|>Ctrl")
        self.agent.turn(self.view)
        self.body.hands.stick.assert_not_called()

    def test_payment_before_upload(self):
        self.view.texts = [SimpleNamespace(text="NT$ 330")]
        self.assertEqual(self.agent.turn(self.view), "player")
        self.assertFalse(self.server.calls)

    def test_payment_after_inference(self):
        from copy import copy
        current = copy(self.view)
        current.joined = lambda: "立即充值"
        self.body.look.return_value = current
        self.agent.turn(self.view)
        self.body.hands.stick.assert_not_called()
        self.body.tap.assert_not_called()

    def test_focus_loss(self):
        self.body.hands.front.side_effect = [True, False]
        self.agent.turn(self.view)
        self.body.hands.stick.assert_not_called()

    def test_stop_releases_stick(self):
        self.body.sleep.side_effect = Stop()
        with self.assertRaises(Stop):
            drive(self.body, decode(action())[2], 0)
        self.body.hands.release.assert_called_once()

    def test_cursor_tap_and_new_goal(self):
        self.view.map = None
        self.server.answer = action("", "10 0 0")
        self.agent.turn(self.view)
        self.server.answer = action("LB")
        self.agent.turn(self.view)
        self.body.tap.assert_called_once_with((90, 45))
        self.agent.start("新任務", "新目標")
        self.assertIsNone(self.agent.lumine_server)

    def test_legacy_api(self):
        send = Mock(return_value={"choices": [{"message": {"content": "ok"}}]})
        self.assertEqual(Helper("key", "model", "https://example.org/v1", send=send).ask("x", b"x", "y"), "ok")
        send.assert_called_once()


class DesktopDefaults(unittest.TestCase):
    def profile(self, kind, ai=None):
        from tempfile import TemporaryDirectory
        from core import Base, save_json
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        save_json(root / "data/guide.json", {"characters": {"demo": {}}})
        if ai is not None:
            save_json(root / "userdata/settings.json", {"ai": ai})
        return type("Profile", (Base,), {"kind": kind})(root)

    def test_new_and_upgraded_pc(self):
        from core import DEFAULTS
        for saved in (None, DEFAULTS["ai"]):
            settings = self.profile("desk", saved).settings["ai"]
            self.assertTrue(settings["on"])
            self.assertEqual(settings["model"], "Lumine2")
            self.assertEqual(port(settings["url"]), 8000)
        self.assertFalse(DEFAULTS["ai"]["on"])

    def test_phone_stays_opt_in(self):
        self.assertFalse(self.profile("phone").settings["ai"]["on"])

    def test_preserve_custom_provider_and_opt_out(self):
        self.assertEqual(self.profile("desk", {"model": "custom"}).settings["ai"]["model"], "custom")
        desk = self.profile("desk")
        desk.update({"ai": {"on": False}})
        self.assertFalse(type(desk)(desk.root).settings["ai"]["on"])

    def test_reject_remote_on_update(self):
        from core import Problem
        desk = self.profile("desk")
        with self.assertRaises(Problem):
            desk.update({"ai": {"url": "https://example.org"}})
        self.assertEqual(port(desk.settings["ai"]["url"]), 8000)

    def test_reject_click_with_motion(self):
        with self.assertRaises(ValueError):
            decode(action("LB", "20 0 0"))

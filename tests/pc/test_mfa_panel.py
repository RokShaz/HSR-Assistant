import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
PANEL = ROOT / "desktop/mfa"
sys.path[:0] = [str(ROOT/"app"), str(PANEL/"resource")]
import dispatch
import server


class Panel(unittest.TestCase):
    def test_entries(self):
        interface = json.loads((PANEL / "interface.json").read_bytes())
        nodes = json.loads((PANEL / "resource/pipeline/dispatch.json").read_bytes())
        self.assertEqual({t["entry"] for t in interface["task"]}, set(nodes))
        for name, node in nodes.items():
            self.assertEqual(node["args"][-1], name)
            self.assertIn(name, {"Daily", "Rewards", "Panel", "Stop"} | dispatch.START.keys())

    def test_no_writes_when_busy_or_scheduled(self):
        for extra in ({"job": {"state": "running"}}, {"settings": {"schedule": "06:00"}}, {"local": False}):
            state = dict(app="4.9", kind="desk", local=True)
            state.update(extra)
            with patch.object(dispatch, "request", return_value=state) as request:
                with self.assertRaises(ValueError):
                    dispatch.dispatch("Daily")
                request.assert_called_once_with("state")

    def test_local_presets(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "data").mkdir()
            shutil.copy(ROOT/"data/guide.json", root/"data")
            engine = server.Engine(root)
            http = server._serve(engine, server.Phone(engine), "127.0.0.1", 0)
            try:
                with patch.object(server, "LOCAL_PORT", http.server_port), patch.object(
                        dispatch, "BASE", f"http://127.0.0.1:{http.server_port}"):
                    for action, names in dispatch.PRESETS.items():
                        self.assertTrue(dispatch.dispatch(action))
                        self.assertEqual({k for k,v in engine.settings["modes"].items() if v}, names)
                        self.assertFalse(engine.busy())
            finally:
                http.shutdown()
                http.server_close()

    def test_stop(self):
        state = dict(app="4.9", kind="desk", local=True, job={"state":"running"})
        with patch.object(dispatch, "request", side_effect=[state, {"ok":True}]) as request:
            self.assertTrue(dispatch.dispatch("Stop"))
            request.assert_called_with("control", {"action":"stop"})

    def test_start_once(self):
        for key, task in dispatch.START.items():
            state = dict(app="4.9", kind="desk", local=True, job=None)
            with patch.object(dispatch, "request", side_effect=[state, {"ok":True}]) as req:
                self.assertTrue(dispatch.dispatch(key))
                req.assert_called_with("start", {"task":task})
            state["job"] = {"state":"running"}
            with patch.object(dispatch, "request", return_value=state) as req:
                with self.assertRaises(ValueError):
                    dispatch.dispatch(key)
                req.assert_called_once_with("state")

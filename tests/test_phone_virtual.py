"""Exercise the Android display boundary without launching a game or requesting permission."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "android/python")]
import phone
from core import Problem
from phone_engine import PhoneEngine


class VirtualDisplayTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        data = Path(folder.name) / "data"
        data.mkdir()
        shutil.copy(ROOT / "data/guide.json", data)
        self.bridge = Mock()
        self.bridge.screenStatus.return_value = "ready"
        self.bridge.installed.return_value = True
        self.engine = PhoneEngine(folder.name, self.bridge, reader=object())
        self.request = Mock(engine=self.engine, command="GET", headers={"X-HSR":"1"})

    def action(self, value):
        return phone.Handler.act(self.request, "/api/game-screen", {"action": value, "game": "untrusted"})

    def test_open_never_launches_and_only_uses_known_game(self):
        self.action("open")
        self.bridge.openScreen.assert_called_once_with(self.engine._games()[0])
        self.bridge.launch.assert_not_called()
        with self.assertRaises(Problem):
            self.action("launch")
        self.bridge.screenStatus.return_value = "active"
        self.action("launch")
        self.bridge.launch.assert_called_once_with(self.engine._games()[0])

    def test_lost_screen_never_resumes_on_primary(self):
        self.bridge.screenStatus.return_value = "lost"
        with self.assertRaises(Problem):
            self.engine.start("all")
        self.bridge.screenStatus.return_value = "offline"
        with self.assertRaises(Problem):
            self.engine.start("all", again={"virtual": True})
        self.assertFalse(self.engine.busy())

    def test_only_visible_game_and_no_timer(self):
        self.bridge.screenStatus.return_value = "active"
        self.bridge.gameVisible.return_value = False
        with self.assertRaises(Problem):
            self.engine.start("all")
        with self.assertRaises(Problem):
            self.engine.update({"schedule": "12:00"})
        self.assertFalse(self.engine.busy())

    def test_no_switch_during_work(self):
        with patch.object(self.engine, "busy", return_value=True):
            for key in ("permit", "open", "launch", "close"):
                with self.assertRaises(Problem):
                    self.action(key)
        self.bridge.closeScreen.assert_not_called()

    def test_probe_never_launches(self):
        for installed, answer in [(False, "missing"), (True, "denied"), (True, "allowed")]:
            self.bridge.installed.return_value = installed
            self.bridge.checkDisplay.return_value = answer
            phone.Handler.extra(self.request, Mock(path="/api/display-check"))
            self.request.json.assert_called_with({"result": answer})
        self.bridge.launch.assert_not_called()
        self.bridge.permitScreen.assert_not_called()

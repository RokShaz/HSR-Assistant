"""Offline tests: never create a real RDP session, game process or ADB input."""
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch, Mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import adb_background as adb
import child_session as child
from desk_background import isolated_window


class SessionTests(unittest.TestCase):
    def test_normal_mode_does_not_query_windows(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(child, "_windows") as windows:
            self.assertIsNone(child.guard())
            child.Watch().check()
            windows.assert_not_called()

    def test_exact_nonconsole(self):
        child.validate_session(3, 3, 1)
        for expected, current, console in [(1, 1, 1), (3, 4, 1), (0, 0, 1),
                                           (3, 3, 0xffffffff), (True, 1, 2)]:
            with self.subTest(expected=expected, current=current, console=console):
                with self.assertRaises(child.SessionError):
                    child.validate_session(expected, current, console)

    def test_active_and_other_processes(self):
        with patch.object(child, "current_and_console", return_value=(3, 1)), \
             patch.object(child, "session_active", return_value=True) as active, \
             patch.object(child.subprocess, "run") as run:
            run.return_value.stdout = '"StarRail.exe","101","RDP","3","1 K"\n'
            self.assertEqual(child.require_isolated(3), 3)
            run.return_value.stdout += '"M7A.EXE","102","Console","1","1 K"\n'
            with self.assertRaises(child.SessionError):
                child.require_isolated(3)
            active.return_value = False
            with self.assertRaises(child.SessionError):
                child.require_isolated(3, check_processes=False)

    def test_invalid_process_list(self):
        with patch.object(child, "current_and_console", return_value=(3, 1)), \
             patch.object(child, "session_active", return_value=True), \
             patch.object(child.subprocess, "run") as run:
            run.return_value.stdout = "unavailable"
            with self.assertRaises(child.SessionError):
                child.require_isolated(3)
            run.side_effect = subprocess.TimeoutExpired("tasklist", 12)
            with self.assertRaises(child.SessionError):
                child.require_isolated(3)

    def test_deadline_disconnect_no_retry(self):
        now = Mock(return_value=10)
        with patch.dict(os.environ, {child.ENV: "3", child.LIMIT_ENV: "1"}, clear=True), \
             patch.object(child, "guard") as guard:
            watch = child.Watch(now=now)
            now.return_value = 69
            watch.check()
            now.return_value = 70
            with self.assertRaises(child.SessionError):
                watch.check()
            now.return_value = 20
            guard.side_effect = child.SessionError("disconnected")
            with self.assertRaisesRegex(child.SessionError, "disconnected"):
                watch.check()

    def test_invalid_duration(self):
        with patch.dict(os.environ, {child.ENV: "3", child.LIMIT_ENV: "0"}, clear=True):
            with self.assertRaises(child.SessionError):
                child.Watch()


class FakeWindow:
    def __init__(self):
        self.focused = True
        self.image = np.full((720, 1280, 3), 100, dtype=np.uint8)
        self.actions = []
        self.reason = ""
        self.fail = False

    def front(self):
        return self.focused

    def bring(self):
        return True

    def grab(self):
        return self.image

    def _send(self, *items):
        return not self.fail

    def _mouse(self, flags, dx=0, dy=0, data=0):
        self.actions.append(("mouse", flags))
        return self._send(flags)

    def _go(self, x, y):
        self.actions.append(("go", x, y))

    def click(self, x, y):
        self._go(x, y)
        self._mouse(2)
        self._mouse(4)

    def drag(self, *args):
        self._mouse(2)
        raise RuntimeError("drag interrupted")

    def key(self, name, down):
        self.actions.append((name, down))
        self._send(name)

    def copy(self, text):
        self.actions.append(("copy", text))
        return True


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.check, self.now = Mock(), Mock(return_value=100)
        self.window = isolated_window(FakeWindow, check=self.check, now=self.now)

    def test_no_action_without_fresh_frame(self):
        with self.assertRaises(child.SessionError):
            self.window.click(1, 2)
        self.assertEqual(self.window.actions, [])
        self.assertIsNotNone(self.window.grab())
        self.window.click(1, 2)
        self.assertEqual(self.window.actions, [("go", 1, 2), ("mouse", 2), ("mouse", 4)])
        self.now.return_value = 131
        with self.assertRaises(child.SessionError):
            self.window.key("w", True)

    def test_black_or_lost_focus_invalidates_frame(self):
        self.window.grab()
        self.window.image[:] = 0
        self.assertIsNone(self.window.grab())
        with self.assertRaises(child.SessionError):
            self.window.click(1, 2)
        self.window.image[:] = 100
        self.window.grab()
        self.window.focused = False
        with self.assertRaises(child.SessionError):
            self.window.key("w", True)
        self.assertEqual(self.window.actions, [])

    def test_disconnection_and_no_clipboard(self):
        self.window.grab()
        self.check.side_effect = child.SessionError("disconnected")
        with self.assertRaises(child.SessionError):
            self.window.click(1, 2)
        self.assertFalse(self.window.copy("not written"))
        self.assertEqual(self.window.actions, [])

    def test_release_only_owned_input(self):
        self.window.grab()
        self.window.key("a", False)
        self.window.key("w", True)
        self.window.release_all()
        self.assertEqual(self.window.actions, [("w", True), ("w", False)])
        with self.assertRaises(RuntimeError):
            self.window.drag(1, 2, 3, 4)
        self.assertEqual(self.window.actions[-2:], [("mouse", 2), ("mouse", 4)])

    def test_failed_key_not_retried(self):
        self.window.grab()
        self.window.fail = True
        with self.assertRaises(child.SessionError):
            self.window.key("w", True)
        self.window.release_all()
        self.assertEqual(self.window.actions, [("w", True), ("w", False)])

    def test_static_frame_is_valid(self):
        for _ in range(3):
            self.assertIsNotNone(self.window.grab())


class AdbTests(unittest.TestCase):
    def test_only_local_emulator(self):
        for serial in ("emulator-5554", "127.0.0.1:5555", "localhost:5555"):
            self.assertEqual(adb.emulator_serial(serial), serial)
        for serial in ("device123", "192.168.1.3:5555", "-s", "emulator-999999", ""):
            with self.assertRaises(ValueError):
                adb.emulator_serial(serial)

    def test_timeout_no_retry(self):
        with patch.object(adb.subprocess, "check_output",
                          side_effect=subprocess.TimeoutExpired("adb", 9)) as send:
            with self.assertRaises(subprocess.TimeoutExpired):
                adb.run_adb(["adb", "-s", "emulator-5554"], ["shell", "input", "tap", 1, 2])
            send.assert_called_once_with(["adb", "-s", "emulator-5554", "shell", "input", "tap", "1", "2"],
                                         timeout=9, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

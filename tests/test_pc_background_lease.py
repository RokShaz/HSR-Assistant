"""New host protocol regressions, no Windows logon, game, or credentials."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import child_session as child
import pc_lease as pc

TOKEN = "0123456789abcdef0123456789abcdef"


def message(state="hold", *, token=TOKEN, pid=123, parent=1, target=3, stamp=1000):
    return "|".join(map(str, ("HSR1", token, pid, parent, target, stamp, state)))


class ProtocolTests(unittest.TestCase):
    def test_host_fixture(self):
        # Same literal fixture is asserted by the compiled C# self test.
        self.assertEqual(pc.parse_lease(message(), TOKEN, 3, 1, 1000), (123, "hold"))

    def test_invalid_and_replay(self):
        cases = [message(token="a"*32), message(target=1), message(parent=3),
                 message(pid=0), message(stamp=1001), message(stamp=-9000),
                 message("execute"), "bad", "x"*256, message(parent=0)]
        for case in cases:
            with self.subTest(case=case):
                with self.assertRaises(pc.LeaseError):
                    pc.parse_lease(case, TOKEN, 3, 1, 1000)

    def test_exact_lease_timeout(self):
        self.assertEqual(pc.parse_lease(message("run"), TOKEN, 3, 1, 9000), (123, "run"))
        with self.assertRaises(pc.LeaseError):
            pc.parse_lease(message("run"), TOKEN, 3, 1, 9001)


class LeaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.now = Mock(return_value=1000)
        self.pid_session = Mock(return_value=1)
        self.lease = pc.ManagedLease(TOKEN, 3, 1, root=self.temp.name, clock=self.now,
                                     pid_session=self.pid_session)
        self.lease.folder.mkdir(parents=True)

    def write(self, state):
        self.lease.path.write_text(message(state), encoding="ascii")

    def test_no_action_before_ack(self):
        self.write("hold")
        with self.assertRaises(pc.LeaseError):
            self.lease.read()
        self.assertEqual(self.lease.read(allow_hold=True), "hold")
        self.write("run")
        self.assertEqual(self.lease.read(), "run")
        self.pid_session.assert_called_with(123)

    def test_only_open_or_run_after_ready(self):
        self.write("hold")
        with patch.object(self.lease, "read", side_effect=["hold", "open"]):
            self.assertEqual(self.lease.await_go(sleep=lambda _: None), "open")

    def test_stop_immediately(self):
        self.write("stop")
        with self.assertRaises(pc.LeaseError):
            self.lease.read(allow_hold=True)

    def test_missing_or_invalid_parent(self):
        with self.assertRaises(pc.LeaseError):
            self.lease.read()
        self.write("run")
        self.pid_session.return_value = 2
        with self.assertRaises(pc.LeaseError):
            self.lease.read()

    def test_lost_heartbeat_revokes_lease(self):
        self.write("run")
        self.now.return_value = 9001
        with self.assertRaises(pc.LeaseError):
            self.lease.read()

    def test_ready_and_done_exact_identity(self):
        self.lease.signal("ready")
        data = (self.lease.folder / (TOKEN + ".ready")).read_text()
        self.assertEqual(data, f"HSR1|{TOKEN}|3|{os.getpid()}|")
        self.lease.signal("done", "stopped")
        self.assertTrue((self.lease.folder / (TOKEN+".done")).read_text().endswith("|stopped"))
        self.assertFalse((self.lease.folder / (TOKEN+".done.tmp")).exists())

    def test_no_path_traversal_token(self):
        for token in ("../else", "A"*32, "", "a"*33):
            with self.assertRaises(pc.LeaseError):
                pc.ManagedLease(token, 3, 1, root=self.temp.name)

    def test_wait_has_deadline(self):
        self.write("hold")
        monotonic = Mock(side_effect=[0, 1, 31])
        with self.assertRaises(pc.LeaseError):
            self.lease.await_go(sleep=lambda _: None, monotonic=monotonic)

    def test_existing_guard_blocks_workers_on_revocation(self):
        with patch.dict(os.environ, {child.ENV: "3", pc.TOKEN_ENV: TOKEN}, clear=True), \
             patch.object(child, "require_isolated", return_value=3), \
             patch.object(child, "current_and_console", return_value=(3, 1)), \
             patch.object(pc, "ManagedLease", return_value=self.lease):
            self.write("open")
            self.assertEqual(child.guard(check_processes=False), 3)
            self.write("stop")
            with self.assertRaises(child.SessionError):
                child.guard(check_processes=False)

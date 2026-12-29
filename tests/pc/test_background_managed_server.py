"""PC-only server handshake tests with mocked Windows and HTTP services."""
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app"))
import child_session
import pc_lease
import server


class ManagedStartup(unittest.TestCase):
    def run_host(self, mode):
        engine, phone, local, lease = Mock(), Mock(), Mock(), Mock()
        engine.busy.return_value = False
        phone.server = None
        if mode == "reject":
            lease.await_go.side_effect = pc_lease.LeaseError("not acknowledged")
        else:
            lease.await_go.return_value = mode
        with patch.object(child_session, "guard", side_effect=[3, child_session.SessionError("revoked")]), \
             patch.object(server.threading, "Thread") as watcher:
            server.managed_server(engine, phone, local, lease)
        lease.signal.assert_any_call("ready")
        lease.signal.assert_any_call("done", "stopped")
        local.shutdown.assert_called_once()
        return engine, phone, watcher

    def test_one_click_starts_once(self):
        engine, phone, watcher = self.run_host("run")
        engine.start.assert_called_once_with("all")
        phone.sync.assert_called_once()
        watcher.assert_called_once()

    def test_open_only_no_tasks(self):
        engine, phone, _ = self.run_host("open")
        engine.start.assert_not_called()
        phone.sync.assert_called_once()

    def test_no_start_without_parent_ack(self):
        engine, phone, watcher = self.run_host("reject")
        engine.start.assert_not_called()
        phone.sync.assert_not_called()
        watcher.assert_not_called()

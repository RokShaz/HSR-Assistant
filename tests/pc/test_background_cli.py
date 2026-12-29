"""PC-only CLI tests with the existing ruamel.yaml PC dependency."""
import io
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app"))
import child_session
import m7a


class MarchBackground(unittest.TestCase):
    def test_session_lost_aborts_only_owned_cli(self):
        process = Mock()
        process.stdout = io.BytesIO(b"test\n")
        process.poll.return_value = None
        process.wait.return_value = 0
        march = m7a.March7th(ROOT)
        with patch.dict(os.environ, {child_session.ENV: "3"}, clear=True), \
             patch.object(child_session, "guard", side_effect=[None, child_session.SessionError("lost")]), \
             patch.object(m7a.subprocess, "Popen", return_value=process):
            with self.assertRaisesRegex(child_session.SessionError, "lost"):
                march.run("main", Mock())
            process.terminate.assert_called_once()
            process.kill.assert_not_called()

    def test_normal_stdout_unchanged(self):
        process = Mock()
        process.stdout = io.BytesIO(b"20261229-111111-abcd\nfinished\n")
        process.wait.return_value = 0
        march = m7a.March7th(ROOT)
        lines, run_id = Mock(), Mock()
        with patch.dict(os.environ, {}, clear=True), patch.object(m7a.subprocess, "Popen", return_value=process):
            self.assertEqual(march.run("main", lines, on_run=run_id), 0)
            run_id.assert_called_once_with("20261229-111111-abcd")
            self.assertEqual(lines.call_count, 2)
            process.terminate.assert_not_called()

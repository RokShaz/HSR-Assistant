import hashlib
import io
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import updates


class Response(io.BytesIO):
    def __init__(self, body, content_range=None):
        super().__init__(body)
        self.status = 206 if content_range else 200
        self.headers = {"Content-Range": content_range}


class ResumeTest(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.target = Path(folder.name) / "update.apk"
        self.target.write_bytes(b"previous")
        self.asset = dict(size=6, digest=hashlib.sha256(b"abcdef").hexdigest(), url="test")

    def download(self, *responses):
        with patch.object(updates, "fetch", side_effect=responses) as request:
            updates.download_package(self.target, self.asset, lambda *args: None)
            return request

    def test_range(self):
        request = self.download(Response(b"abc"), Response(b"def", "bytes 3-5/6"))
        self.assertEqual(request.call_args.args, ("test", 3))
        self.assertEqual(self.target.read_bytes(), b"abcdef")

    def test_restart_when_ignored(self):
        self.download(Response(b"abc"), Response(b"abcdef"))
        self.assertEqual(self.target.read_bytes(), b"abcdef")

    def test_interruption_then_manual_retry(self):
        with self.assertRaises(ConnectionError):
            self.download(Response(b"a"), TimeoutError(), TimeoutError())
        self.assertEqual(self.target.read_bytes(), b"previous")
        request = self.download(Response(b"bcdef", "bytes 1-5/6"))
        self.assertEqual(request.call_args.args, ("test", 1))

    def test_invalid_transfers(self):
        for body, span, error in [(b"def", "bytes 2-4/6", "range"), (b"xxxxxx", None, "digest"),
                                  (b"abcdefg", None, "oversize")]:
            with self.assertRaisesRegex(ValueError, error):
                self.download(Response(b"abc"), Response(body, span))
            self.assertEqual(self.target.read_bytes(), b"previous")
            self.assertFalse(list(self.target.parent.glob("*.part")))

    def test_distinguishes_failures(self):
        self.assertIn("SHA-256", updates.download_error(ValueError("digest")))
        self.assertIn("續傳", updates.download_error(ConnectionError()))

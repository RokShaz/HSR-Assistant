import hashlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import updates


class Updates(unittest.TestCase):
    def test_closed(self):
        with patch("updates.urlopen") as request, patch.dict(updates.RESOURCES, {}, clear=True):
            for kind in ("phone", "desk"):
                self.assertIn("尚未接入", updates.check(kind))
            request.assert_not_called()

    def test_integrity(self):
        digest = hashlib.sha256(b"apk").hexdigest()
        self.assertTrue(updates.verify_package(io.BytesIO(b"apk"), digest))
        self.assertFalse(updates.verify_package(io.BytesIO(b"zip"), digest))
        self.assertFalse(updates.verify_package(io.BytesIO(b"apk"), None))

    @patch.dict(updates.RESOURCES, {("desk", "beta"): ("test", "win", "x64")}, clear=True)
    @patch("updates.urlopen")
    def test_isolation(self, request):
        def answer(**fields):
            data = dict(channel="beta", os="win", arch="x64", version_name="v9.10")
            data.update(fields)
            request.return_value = io.BytesIO(json.dumps(dict(code=0, data=data)).encode())
            return updates.check("desk")
        self.assertIn("找到新版", answer())
        self.assertIn("current_version=&", request.call_args.args[0])
        for wrong in (dict(channel="stable"), dict(arch="arm64"), dict(os="android"),
                      dict(version_name="4.7"), dict(version_name="4.8.0"), dict(version_name="bad")):
            self.assertNotIn("找到新版", answer(**wrong))
        request.side_effect = TimeoutError()
        self.assertIn("GitHub", updates.check("desk"))
        updates.RESOURCES["desk", "stable"] = updates.RESOURCES["desk", "beta"]
        self.assertIn("未分開", updates.check("desk"))

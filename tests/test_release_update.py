"""Offline release selection, installer gate, recovery and data preservation."""
from pathlib import Path
import hashlib
import io
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import updates
import upgrade_worker as worker
from core import Problem


def release(n, kind="phone"):
    name = updates.PACKAGES[kind]
    tag = "v4.9.0-beta." + str(n)
    return dict(tag_name=tag, assets=[dict(name=name, state="uploaded", size=3,
        digest="sha256:" + hashlib.sha256(b"apk").hexdigest(),
        browser_download_url=f"https://github.com/{updates.REPOSITORY}/releases/download/{tag}/{name}")])


class ReleaseUpdates(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "release.txt").write_text("4.9.0-beta.8", "ascii")
        self.engine = Mock(kind="phone", root=self.root, lock=threading.RLock(), rung=False)
        self.engine.busy.return_value = False
        self.engine._screen_status.return_value = "ready"

    def test_channels_and_platforms(self):
        items = [release(9), release(8), release(10), release(11, "desk"), dict(release(12), draft=True)]
        self.assertEqual(updates.choose(items, "phone", "4.9.0-beta.8")["tag"], "v4.9.0-beta.10")
        self.assertIsNone(updates.choose(items, "desk", "4.9.0-beta.11"))
        self.assertIsNone(updates.choose(items, "phone", "4.8.0"))
        self.assertLess(updates.order("4.9.0-beta.19"), updates.order("4.9.0"))

    def test_reject_external_and_missing_digest(self):
        for k, v in [("browser_download_url", "https://example.org/file.apk"), ("digest", None), ("size", -1)]:
            item = release(9)
            item["assets"][0][k] = v
            with self.assertRaises(ValueError):
                updates.choose([item], "phone", "4.9.0-beta.8")

    def test_corruption_and_truncation_keep_previous_file(self):
        path = self.root / "update.apk"
        path.write_bytes(b"old")
        asset = updates.choose([release(9)], "phone", "4.9.0-beta.8")
        for data in [b"ap", b"bad", b"apkk"]:
            with self.assertRaises(ValueError):
                updates.save_package(io.BytesIO(data), path, asset, lambda n: None)
            self.assertEqual(path.read_bytes(), b"old")

    def test_two_stage_install_and_screen_gate(self):
        obj = updates.Updater(self.engine)
        with patch("updates.fetch", side_effect=[
                io.BytesIO(updates.json.dumps([release(9)]).encode()), io.BytesIO(b"apk")]):
            obj.run("check")
            self.assertEqual(obj.state["phase"], "available")
            obj.run("download")
            self.assertEqual(obj.state["phase"], "ready")
        self.engine.bridge.installUpdate.assert_not_called()
        self.engine._screen_status.return_value = "active"
        with self.assertRaises(Problem):
            obj.command("install")
        self.engine._screen_status.return_value = "offline"
        self.engine.busy.return_value = True
        with self.assertRaises(Problem):
            obj.command("install")
        self.engine.busy.return_value = False
        obj.target.write_bytes(b"bad")
        obj.run("install")
        self.engine.bridge.installUpdate.assert_not_called()
        self.assertEqual(obj.state["phase"], "error")

    def build(self, extra=None):
        archive = self.root / "package.zip"
        with ZipFile(archive, "w") as z:
            names = set(worker.REQUIRED)
            for part in worker.PARTS:
                if not any(n.split("/")[0] == part for n in names):
                    names.add(part if "." in part or part == "LICENSE" else part + "/file")
            for name in names:
                z.writestr(name, "4.9.0-beta.9" if name == "app/release.txt" else "new")
            if extra:
                z.writestr(extra, "unexpected")
        return archive

    def test_zip_paths_and_version(self):
        for bad in ("app/../evil", "app/C:bad", "app/NUL", "userdata/settings.json", "app/RELEASE.TXT"):
            with self.assertRaises(ValueError):
                worker.unpack(self.build(bad), self.root / "new", "v4.9.0-beta.9")
        with self.assertRaises(ValueError):
            worker.unpack(self.build(), self.root / "new", "v4.9.0-beta.10")

    def test_swap_preserves_user_data_and_can_roll_back(self):
        work = self.root / "stage"
        worker.unpack(self.build(), work / "new", "v4.9.0-beta.9")
        for name in ("app/release.txt", "userdata/settings.json", "mfa/config/config.json"):
            f = self.root / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("old")
        with self.assertRaises(OSError):
            worker.replace(self.root, work, Mock(side_effect=OSError()))
        self.assertEqual((self.root / "app/release.txt").read_text(), "old")
        backup = worker.replace(self.root, work, Mock())
        self.assertEqual((backup / "app/release.txt").read_text(), "old")
        self.assertEqual((self.root / "app/release.txt").read_text(), "4.9.0-beta.9")
        self.assertEqual((self.root / "userdata/settings.json").read_text(), "old")
        self.assertEqual((self.root / "mfa/config/config.json").read_text(), "old")

    def test_android_checks_identity_before_installer(self):
        path = Path(__file__).resolve().parents[1] / "android/app/src/main/java/tw/hsr/dispatch/Bridge.kt"
        source = path.read_text("utf8").split("fun installUpdate()", 1)[1]
        for check in ("update.packageName != context.packageName", "update.longVersionCode <= current.longVersionCode",
                      "signer != current.signingInfo", "canRequestPackageInstalls"):
            self.assertLess(source.index(check), source.index("Intent.ACTION_VIEW"))

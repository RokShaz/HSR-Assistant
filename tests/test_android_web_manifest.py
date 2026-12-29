"""用實際網頁與縮小的資料檔，檢查 Android 打包和解壓後的本機服務。"""
from html.parser import HTMLParser
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPCookieProcessor, ProxyHandler
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "android/python")]
import phone


class PageLinks(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.links = {}
        self.feed(path.read_text(encoding="utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag == "link":
            link = dict(attrs)
            self.links[link["rel"]] = link


class AndroidWebManifestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        root = Path(folder.name)
        shutil.copytree(ROOT / "app/web", root / "app/web")
        shutil.copy(ROOT / "app/release.txt", root / "app")
        (root / "data/ocr").mkdir(parents=True)
        for name in ("guide.json", "domains.json", "events.json", "ocr/det.onnx", "ocr/rec.onnx", "ocr/words.json"):
            (root / "data" / name).write_bytes(b"{}")
        (root / "android").mkdir()
        script = shutil.copy(ROOT / "android/make_payload.py", root / "android")
        subprocess.run([sys.executable, "-B", script], check=True, capture_output=True, timeout=15)
        with ZipFile(root / "android/payload/payload.zip") as bundle:
            bundle.extractall(root / "unpacked")
        cls.web = root / "unpacked/web"

    def test_template_and_page_request_the_protected_manifest(self):
        for path in (ROOT / "tools/web/index.src.html", self.web / "index.html"):
            with self.subTest(page=path.name):
                link = PageLinks(path).links["manifest"]
                self.assertEqual(link["href"], "/manifest.webmanifest")
                self.assertEqual(link.get("crossorigin"), "use-credentials")

    def test_packaged_page_and_manifest_icons_resolve(self):
        for link in PageLinks(self.web / "index.html").links.values():
            href = link["href"]
            if href.startswith("/"):
                self.assertTrue((self.web / href[1:]).is_file(), href)
        manifest = json.loads((self.web / "manifest.webmanifest").read_bytes())
        for icon in manifest["icons"]:
            self.assertTrue((self.web / icon["src"].lstrip("/")).is_file(), icon["src"])

    def test_phone_serves_the_exact_manifest_after_opening_the_page(self):
        engine = Mock(kind="phone", state={"token": secrets.token_urlsafe(12)})
        with patch.object(phone, "PORT", 0):
            entry, server = phone.open_door(engine, self.web)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        client = build_opener(ProxyHandler({}), HTTPCookieProcessor())
        url = entry.partition("/?")[0] + "/manifest.webmanifest"
        with self.assertRaises(HTTPError) as denied:
            client.open(url, timeout=5)
        self.assertEqual(denied.exception.code, 403)
        denied.exception.close()
        with client.open(entry, timeout=5) as page:
            self.assertEqual(page.read(), (self.web / "index.html").read_bytes())
        with client.open(entry.partition("/?")[0] + "/api/updates", timeout=5) as check:
            self.assertIn("GitHub", json.load(check)["message"])
        with client.open(url, timeout=5) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers.get_content_type(), "application/manifest+json")
            self.assertEqual(response.read(), (ROOT / "app/web/manifest.webmanifest").read_bytes())


if __name__ == "__main__":
    unittest.main()

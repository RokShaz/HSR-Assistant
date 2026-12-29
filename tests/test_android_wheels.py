"""只用合成的 wheel，從 README 指定的路徑執行 Android 套件準備流程。"""
import base64
import csv
import hashlib
import io
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ANDROID = Path(__file__).resolve().parents[1] / "android"
TAG = "-cp313-cp313-android_24_arm64_v8a.whl"
NATIVE = "onnxruntime/capi/model.cpython-313.so"
FIXED = "onnxruntime/capi/model.so"
RECORD = "onnxruntime-1.32.0.dist-info/RECORD"


def fixture(path, files):
    prefix = path.name.split("-cp313-")[0]
    record = prefix + ".dist-info/RECORD"
    table = io.StringIO()
    rows = csv.writer(table)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as wheel:
        for name, data in files.items():
            wheel.writestr(name, data)
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
            rows.writerow([name, "sha256=" + digest, len(data)])
        rows.writerow([record, "", ""])
        wheel.writestr(record, table.getvalue())


class WheelTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.android = self.root / "android"
        self.wheels = self.android / "wheels"
        self.orig = self.wheels / "original"
        self.orig.mkdir(parents=True)
        (self.android / "app").mkdir()
        shutil.copy(ANDROID / "app/build.gradle.kts", self.android / "app")
        self.script = shutil.copy(ANDROID / "fix_wheels.py", self.android)
        self.numpy = self.orig / ("numpy-2.5.4" + TAG)
        self.onnx = self.orig / ("onnxruntime-1.32.0" + TAG)
        fixture(self.numpy, {"numpy/__init__.py": b""})
        fixture(self.onnx, {NATIVE: b"native", "onnxruntime/data,1": b"keep"})

    def prepare(self, cwd=None, success=True):
        proc = subprocess.run([sys.executable, self.script], cwd=cwd or self.root, timeout=15,
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode == 0, success, proc.stdout + proc.stderr)
        self.assertFalse((self.root / "wheels").exists())
        return proc.stderr

    def test_from_root_and_android_preserves_original_and_record(self):
        before = self.onnx.read_bytes()
        for cwd in (self.root, self.android):
            self.prepare(cwd)
            self.assertEqual(before, self.onnx.read_bytes())
            self.assertEqual(self.numpy.read_bytes(), (self.wheels / self.numpy.name).read_bytes())
            with zipfile.ZipFile(self.wheels / self.onnx.name) as output:
                self.assertNotIn(NATIVE, output.namelist())
                self.assertEqual(output.read(FIXED), b"native")
                self.assertEqual(output.read("onnxruntime/data,1"), b"keep")
                rows = list(csv.reader(io.StringIO(output.read(RECORD).decode())))
                self.assertEqual([r[0] for r in rows], [FIXED, "onnxruntime/data,1", RECORD])
                with zipfile.ZipFile(self.onnx) as orig:
                    old = list(csv.reader(io.StringIO(orig.read(RECORD).decode())))
                    self.assertEqual([r[1:] for r in rows], [r[1:] for r in old])

    def test_flet_wheel_build_tag(self):
        # Flet's published cp313 ARM64 files have the optional "-1" build tag.
        tagged = []
        for path in (self.numpy, self.onnx):
            new = path.with_name(path.name.replace("-cp313-", "-1-cp313-", 1))
            path.rename(new)
            tagged.append(new)
        self.prepare()
        self.assertTrue((self.wheels / tagged[0].name).is_file())
        with zipfile.ZipFile(self.wheels / tagged[1].name) as output:
            self.assertEqual(output.read(FIXED), b"native")

    def test_no_input_fails_with_location(self):
        self.numpy.unlink()
        self.onnx.unlink()
        self.assertIn("wheels/original", self.prepare(success=False))

    def test_wrong_version_or_architecture_is_not_used(self):
        for bad in ("numpy-2.5.3" + TAG, self.numpy.name.replace("arm64_v8a", "x86_64"),
                    self.numpy.name.replace("cp313", "cp312")):
            with self.subTest(bad=bad):
                self.numpy.rename(self.orig / bad)
                try:
                    self.assertIn("numpy", self.prepare(success=False))
                    self.assertFalse(list(self.wheels.glob("*.whl")))
                finally:
                    (self.orig / bad).rename(self.numpy)

    def test_damaged_input_leaves_last_pair_intact(self):
        self.prepare()
        before = {p.name: p.read_bytes() for p in self.wheels.glob("*.whl")}
        fixture(self.numpy, {"numpy/changed": b"new"})
        self.onnx.write_bytes(b"truncated")
        self.prepare(success=False)
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.wheels.glob("*.whl")})
        self.assertEqual(sorted(p.name for p in self.wheels.iterdir()), sorted([*before, "original"]))

    def test_refuses_colliding_names(self):
        fixture(self.onnx, {NATIVE: b"native", FIXED: b"another"})
        self.prepare(success=False)
        self.assertFalse(list(self.wheels.glob("*.whl")))

    def test_rejects_incomplete_record_without_publishing(self):
        with zipfile.ZipFile(self.onnx, "w") as wheel:
            wheel.writestr(NATIVE, b"native")
            wheel.writestr(RECORD, RECORD + ",,\n")
        self.assertIn("RECORD", self.prepare(success=False))
        self.assertFalse(list(self.wheels.glob("*.whl")))

    def test_already_compatible_name_and_repeat_have_same_output(self):
        fixture(self.onnx, {FIXED: b"unchanged"})
        self.prepare()
        ready = self.wheels / self.onnx.name
        first = ready.read_bytes()
        self.prepare()
        self.assertEqual(first, ready.read_bytes())
        with zipfile.ZipFile(ready) as output:
            self.assertEqual(output.read(FIXED), b"unchanged")

    def test_legacy_input_is_preserved(self):
        old = self.onnx.read_bytes()
        for path in (self.numpy, self.onnx):
            path.rename(self.wheels / path.name)
        self.prepare(self.android)
        self.assertEqual(self.onnx.read_bytes(), old)
        with zipfile.ZipFile(self.wheels / self.onnx.name) as output:
            self.assertEqual(output.read(FIXED), b"native")

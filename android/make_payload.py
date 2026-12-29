"""把畫面、攻略、副本表和文字辨識模型包成 App 裡的 payload.zip。用法：python make_payload.py"""
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PARTS = {"": (ROOT / "app", ("release.txt",)),
         "web": (ROOT / "app" / "web", ("index.html", "express.png", "icon.svg", "manifest.webmanifest")),
         "data": (ROOT / "data", ("guide.json", "domains.json", "events.json")),
         "ocr": (ROOT / "data" / "ocr", ("det.onnx", "rec.onnx", "words.json"))}

target = HERE / "payload" / "payload.zip"
target.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
    for folder, (source, names) in PARTS.items():
        for name in names:
            info = zipfile.ZipInfo(f"{folder}/{name}".lstrip("/"), (2026, 12, 16, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            bundle.writestr(info, (source / name).read_bytes())
print(target, target.stat().st_size)

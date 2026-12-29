"""依照 Android 建置設定，從 wheels/original 準備 Chaquopy 使用的套件。"""
import argparse
from copy import copy
import csv
import io
from pathlib import Path
import re
import shutil
import tempfile
import zipfile
import zlib

HERE = Path(__file__).resolve().parent
WHEELS = HERE / "wheels"
ORIGINAL = WHEELS / "original"


def source(package, version, abi):
    # 先找 README 指定的位置。相容早期直接把原件放在 wheels 的操作方式。
    prefix = re.escape(f"{package}-{version}")
    pattern = re.compile(rf"{prefix}(?:-[0-9][0-9A-Za-z_]*)?-cp313-(?:cp313|abi3)-android_\d+_{re.escape(abi)}\.whl")
    for folder in (ORIGINAL, WHEELS):
        matches = [p for p in folder.glob("*.whl") if pattern.fullmatch(p.name) and p.is_file()]
        if len(matches) > 1:
            raise ValueError(f"{folder} 有多份 {package} {version}，請只保留要建置的版本")
        if matches:
            return matches[0]
    raise ValueError(f"請把 {package} {version} 的 Android 套件（cp313、{abi}）放進 android/wheels/original")


def record_path(wheel, path):
    records = [n for n in wheel.namelist() if n.endswith(".dist-info/RECORD")]
    if len(records) != 1:
        raise ValueError(f"{path.name} 應有一份 RECORD 清單")
    return records[0]


def convert(path, target):
    """只改 ONNX Runtime 的原生元件檔名，保留各檔內容與 RECORD 的雜湊和大小。"""
    with zipfile.ZipFile(path) as old, zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as new:
        names = {n: re.sub(r"\.cpython-313\.so$", ".so", n) for n in old.namelist()}
        if len(set(names.values())) != len(old.infolist()):
            raise ValueError(f"{path.name} 改名後有重複檔案")
        record = record_path(old, path)
        changed = {src for src, dst in names.items() if src != dst}
        for name, dest in names.items():
            info = copy(old.getinfo(name))
            info.filename = dest
            if name == record:
                rows = csv.reader(io.StringIO(old.read(name).decode("utf-8"), newline=""), strict=True)
                table = io.StringIO(newline="")
                writer = csv.writer(table)
                for row in rows:
                    if len(row) != 3:
                        raise ValueError(f"{path.name} 的 RECORD 格式不完整")
                    changed.discard(row[0])
                    writer.writerow([names.get(row[0], row[0]), *row[1:]])
                if changed:
                    raise ValueError(f"{path.name} 的 RECORD 漏列了原生元件")
                new.writestr(info, table.getvalue())
            else:
                with old.open(name) as src, new.open(info, "w") as out:
                    shutil.copyfileobj(src, out)


def prepare(abi):
    gradle = (HERE / "app/build.gradle.kts").read_text(encoding="utf-8")
    pins = dict(re.findall(r'install\("(numpy|onnxruntime)==([^"]+)"\)', gradle))
    if set(pins) != {"numpy", "onnxruntime"}:
        raise ValueError("請檢查 app/build.gradle.kts 的 numpy 和 onnxruntime 版本設定")
    ORIGINAL.mkdir(parents=True, exist_ok=True)
    inputs = {name: source(name, version, abi.replace("-", "_")) for name, version in pins.items()}
    # 兩個套件都處理完成才替換舊輸出，讀取或轉檔失敗可直接重試。
    with tempfile.TemporaryDirectory(dir=WHEELS) as temp:
        for package, path in inputs.items():
            target = Path(temp) / path.name
            if package == "onnxruntime":
                convert(path, target)
            else:
                shutil.copyfile(path, target)
                with zipfile.ZipFile(target) as wheel:
                    record_path(wheel, path)
                    if wheel.testzip() is not None:
                        raise ValueError(f"{path.name} 有損壞的檔案")
        for path in inputs.values():
            if path.parent == WHEELS:
                shutil.copyfile(path, ORIGINAL / path.name)
            dest = WHEELS / path.name
            (Path(temp) / path.name).replace(dest)
            print(dest)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--abi", default="arm64-v8a", help="與 Gradle 的 -Pabi 一致")
    try:
        prepare(parser.parse_args().abi)
    except (OSError, ValueError, csv.Error, zipfile.BadZipFile, zlib.error) as error:
        raise SystemExit(f"Android 套件準備失敗，{error}") from error

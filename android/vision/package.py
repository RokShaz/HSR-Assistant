"""Pack the two verified GGUF layers without feeding 1.93 GB through AAPT."""
import argparse
from hashlib import file_digest
from pathlib import Path
import re
from zipfile import ZipFile, ZIP_STORED

LAYERS = {
    "vision.gguf": "bd2179e37645d5435e0214e5399e5997408a7e9685ba527cbb60726e6a32fd99",
    "projection.gguf": "4dc7bc5863d7fc3ad784acf677f72f009ab5fd3758855f1996b678b621817190",
    "LICENSE-Qwen.txt": "7339fa418c9ad3e8e12e74ad0fd26a9cc4be8703f9c110728a992b193be85cb2",
}
ENGINE = "lib/arm64-v8a/libhsrvision.so"
PREFIX = "assets/vision/"


def engine(archive):
    for name in (ENGINE, "lib/x86_64/libhsrvision.so"):
        if name in archive.namelist():
            return archive.getinfo(name)
    raise ValueError("Missing native inference library")


def verify(apk):
    with ZipFile(apk) as archive:
        names = archive.namelist()
        if len(set(names)) != len(names):
            raise ValueError("Duplicate APK entries")
        engine(archive)
        archive.getinfo(PREFIX + "LICENSE-llama.cpp.txt")
        for name, digest in LAYERS.items():
            info = archive.getinfo(PREFIX + name)
            with archive.open(info) as f:
                if info.compress_type != ZIP_STORED or file_digest(f, "sha256").hexdigest() != digest:
                    raise ValueError(name)
    print("Verified native engine, model layers and notices")


def pack(apk, folder, output):
    with ZipFile(apk) as src:
        engine(src)
        if any(name.startswith(PREFIX) for name in src.namelist()):
            raise ValueError("Already packed")
        with ZipFile(output, "x", allowZip64=False) as dst:
            for info in src.infolist():
                if not re.fullmatch(r"META-INF/(MANIFEST\.MF|[^/]+\.(SF|RSA|DSA|EC))", info.filename, re.I):
                    dst.writestr(info, src.read(info))
            for name in [*LAYERS, "LICENSE-llama.cpp.txt"]:
                dst.write(folder / name, PREFIX + name, ZIP_STORED)
    verify(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("apk", type=Path)
    parser.add_argument("--folder", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.output and args.folder:
        pack(args.apk, args.folder, args.output)
    elif not args.output and not args.folder:
        verify(args.apk)
    else:
        parser.error("Supply both --folder and --output or neither")

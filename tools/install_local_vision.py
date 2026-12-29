"""首次安裝才連線。只寫到使用者指定或專案旁的工具目錄，不安裝常駐服務。"""
import argparse
import json
from pathlib import Path
import subprocess
import tempfile
import zipfile

from offline_vision import ROOT, digest, verify, vision


OFFICIAL = "https://github.com/ollama/ollama/releases/download/v0.40.26/ollama-windows-amd64.zip"
REGISTRY = "https://registry.ollama.ai/v2/library/qwen3-vl"
ZIP_SHA = "29af00634c3e9122d0c48bc4973b96b5a1fd62ce359b0a25043c36c522bfc891"


def fetch(url, path, sha, size=None):
    if path.exists():
        if digest(path) != sha:
            raise ValueError(f"已有同名檔案且校驗不同，保留原檔 {path}")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    cache = path.parent / (sha + ".download")
    if cache.is_symlink():
        raise ValueError("請使用獨立工具目錄")
    start = cache.stat().st_size if cache.exists() else 0
    if not size or start < size:
        print("下載", path.name, flush=True)
        subprocess.run(["curl.exe", "-fsSL", "--proto", "=https", "--proto-redir", "=https",
                        "--retry", "4", "-C", "-", url, "-o", str(cache)], check=True)
    if (size and size != cache.stat().st_size) or digest(cache) != sha:
        raise ValueError(f"校驗失敗，未啟用 {path.name}")
    cache.rename(path)


def install(home):
    home.mkdir(parents=True, exist_ok=True)
    if not (home / "portable").exists():
        package = home / "portable.zip"
        fetch(OFFICIAL, package, ZIP_SHA, 1812044673)
        with tempfile.TemporaryDirectory(dir=home) as staging:
            directory = Path(staging) / "portable"
            with zipfile.ZipFile(package) as bundle:
                bundle.extractall(directory)
            directory.rename(home / "portable")
    source = home / "manifest.json"
    fetch(REGISTRY + "/manifests/8b", source, vision.MANIFEST)
    data = json.loads(source.read_bytes())
    for part in [data["config"], *data["layers"]]:
        key = part["digest"]
        blob = home / "models/blobs" / key.replace(":", "-")
        fetch(REGISTRY + "/blobs/" + key, blob, key[7:], part["size"])
    target = home / "models/manifests/registry.ollama.ai/library/qwen3-vl/8b"
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        with target.open("xb") as out:
            out.write(source.read_bytes())
    verify(home)
    print("本機解謎工具校驗完成")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", type=Path, default=ROOT.parent / "local-vision")
    install(parser.parse_args().home.resolve())

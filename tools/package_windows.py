"""Build a portable Windows x64 distribution from a clean source tree."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = {
    "mfa": ("mfa.zip",
            "https://github.com/MaaXYZ/MFAAvalonia/releases/download/v2.17.0/MFAAvalonia-v2.17.0-win-x64.zip",
            "44a25eac169811e9c0c314e7e56a9ea4ab8305adb857acdc3e2373229f6b7725"),
    "dotnet": ("dotnet10.zip",
               "https://builds.dotnet.microsoft.com/dotnet/Runtime/10.0.16/dotnet-runtime-10.0.16-win-x64.zip",
               "49d59abed15d08c1369a9b8b4441dc472ef95a915d38c0c1090d0b2d6b5fa9e430cf4e6a410629afeab54dac4b3b0d102ebcdc07ae3930f5954dcf8fe0c30858"),
    "runtime": ("python.zip", "https://www.python.org/ftp/python/3.13.12/python-3.13.12-embed-amd64.zip",
                "76f238f606250c87c6beac75dccd35ee99070a13490555936abb6cb64ecce3d0"),
}


def assemble(dest, cache):
    dest.mkdir(parents=True, exist_ok=False)
    cache.mkdir(exist_ok=True, parents=True)
    files = subprocess.check_output(["git", "ls-files", "-z", "app", "data", "desktop", "licenses",
                                     "tools", "PC-Background.cmd", "LICENSE", "README.md", "docs"], cwd=ROOT)
    for name in files.decode().split("\0"):
        if not name:
            continue
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.suffix in (".bat", ".cmd"):
            target.write_text((ROOT / name).read_text("utf8"), "utf8", newline="\r\n")
        else:
            shutil.copyfile(ROOT / name, target)
    for folder, (name, url, digest) in PACKAGES.items():
        archive = cache / name
        if not archive.exists():
            subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location", "--retry", "3",
                            "--output", str(archive), url], check=True)
        with archive.open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha512" if len(digest)==128 else "sha256").hexdigest()
            if actual != digest:
                raise ValueError("Unexpected archive digest: " + name)
        with ZipFile(archive) as z:
            z.extractall(dest / folder)
    shutil.copytree(dest / "desktop/mfa", dest / "mfa", dirs_exist_ok=True)
    shutil.copyfile(dest / "desktop/start.bat", dest / "start.bat")
    from build_dashboard import build
    shutil.copyfile(dest / "app/web/express.png", dest / "mfa/express.png")
    build(dest)
    subprocess.run(["dotnet", "publish", str(dest / "desktop/hoyolab/Lab.csproj"),
                    "-c", "Release", "-o", str(dest / "desktop/lab")], check=True)
    for folder in ("bin", "obj"):
        shutil.rmtree(dest / "desktop/hoyolab" / folder, ignore_errors=True)
    runtime = dest / "runtime"
    (runtime / "python313._pth").write_text("python313.zip\n.\nLib/site-packages\n../app\nimport site\n", "ascii")
    subprocess.run([sys.executable, "-m", "pip", "install", "--only-binary=:all:", "--no-compile",
                    "--platform", "win_amd64", "--python-version", "3.13", "--implementation", "cp",
                    "--abi", "cp313", "--target", str(runtime / "Lib/site-packages"),
                    "-r", str(ROOT / "desktop/requirements.txt")], check=True)
    for name in ("desktop/lab/HSR-Lab.exe", "desktop/lab/bridge/read.js", "mfa/MFAAvalonia.dll", "mfa/express.png", "mfa/MFAAvalonia.exe", "mfa/interface.json", "mfa/resource/dispatch.py",
                 "mfa/runtimes/win-x64/native/MaaFramework.dll", "dotnet/dotnet.exe",
                 "runtime/pythonw.exe", "app/desktop_main.py", "mfa/config/config.template.json", "start.bat"):
        if not (dest / name).is_file():
            raise FileNotFoundError(name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--folder", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        directory = args.folder or Path(tmp) / "package"
        assemble(directory, args.cache or Path(tmp) / "downloads")
        if not args.folder:
            (ROOT / "dist").mkdir(exist_ok=True)
            with ZipFile(ROOT / "dist/HSR-Auto-Windows-x64.zip", "w", ZIP_DEFLATED, compresslevel=3) as output:
                for entry in directory.rglob("*"):
                    if entry.is_file():
                        output.write(entry, entry.relative_to(directory))

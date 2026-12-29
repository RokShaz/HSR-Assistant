"""Stage disposable Android test projects outside the source checkout."""
import argparse
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
JAVA = Path("app/src/main/java/tw/hsr/dispatch")


def stage(target, mode, ndk, library):
    if target == ROOT or ROOT in target.parents:
        raise ValueError("Use a new directory outside the checkout")
    abi = "x86_64" if mode == "x86" else "arm64-v8a"
    triple = "x86_64" if mode == "x86" else "aarch64"
    stl = ndk / "toolchains/llvm/prebuilt/windows-x86_64/sysroot/usr/lib" / (triple+"-linux-android") / "libc++_shared.so"
    if not stl.is_file() or not library.is_file():
        raise ValueError("Missing NDK runtime or inference library")
    target.mkdir(parents=True, exist_ok=False)
    project = target / "android"
    if mode == "x86":
        (project / JAVA).mkdir(parents=True)
        for name in ("settings.gradle.kts", "build.gradle.kts", "gradle.properties"):
            shutil.copyfile(ROOT / "android" / name, project / name)
        shutil.copyfile(HERE / "x86/build.gradle.kts", project / "app/build.gradle.kts")
        shutil.copyfile(HERE / "x86/VisionProvider.kt", project / JAVA / "VisionProvider.kt")
        shutil.copyfile(ROOT / "android" / JAVA / "DeviceVision.kt", project / JAVA / "DeviceVision.kt")
    else:
        for name in ("android", "app", "data", "licenses"):
            shutil.copytree(ROOT / name, target / name, ignore=shutil.ignore_patterns(
                "build", ".gradle", "__pycache__", ".kotlin", "local.properties", "*.keystore", "*.jks"))
        shutil.copyfile(HERE / "lab/LabActivity.kt", project / JAVA / "LabActivity.kt")
        shutil.copyfile(HERE / "lab/puzzlebench.py", target / "app/puzzlebench.py")
        for path, old, new in [
                (project / "prepare_sources.py", 'MODULES = ("core"', 'MODULES = ("puzzlebench", "core"'),
                (project / "app/build.gradle.kts", 'applicationIdSuffix = ".debug"',
                 'applicationIdSuffix = ".puzzlelab"')]:
            text = path.read_text(encoding="utf-8")
            if text.count(old) != 1:
                raise ValueError(path)
            path.write_bytes(text.replace(old, new).encode())
    shutil.copyfile(HERE / mode / "AndroidManifest.xml", project / "app/src/main/AndroidManifest.xml")
    lib = project / "app/src/main/jniLibs" / abi
    lib.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(stl, lib / stl.name)
    shutil.copyfile(library, lib / "libhsrvision.so")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("lab", "x86"))
    parser.add_argument("target", type=Path)
    parser.add_argument("ndk", type=Path)
    parser.add_argument("library", type=Path)
    args = parser.parse_args()
    stage(args.target.resolve(), args.mode, args.ndk, args.library)

"""核對手機 Python 依賴、打包原始碼及 APK 內容是否同步。"""
import argparse
import ast
import re
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

SOURCE_MODULES = (
    "core", "cutoff", "guide_builder", "phone_engine", "planner",
    "tsliteral", "updates", "views", "web",
)
OPTIONAL_LOCAL_IMPORTS = {"debugtools"}
INSTALL = re.compile(r'^\s*install\("([A-Za-z0-9_.-]+)==([^"]+)"\)', re.MULTILINE)


class ContractError(ValueError):
    """手機封裝契約不一致。"""


def requirements(gradle):
    found = {}
    for name, version in INSTALL.findall(Path(gradle).read_text(encoding="utf-8")):
        key = name.lower().replace("_", "-")
        if key in found:
            raise ContractError(f"Gradle 重複宣告套件：{name}")
        found[key] = version
    if not found:
        raise ContractError("Gradle 沒有宣告任何手機 Python 套件")
    return found


def source_modules(root):
    """優先讀取建置流程實際使用的 MODULES，尚未加入該腳本時使用 3.7 清單。"""
    path = Path(root) / "android/prepare_sources.py"
    if not path.is_file():
        return SOURCE_MODULES
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError, UnicodeError) as error:
        raise ContractError(f"無法分析 android/prepare_sources.py：{error}") from error
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(target, ast.Name) and target.id == "MODULES"
                   for target in node.targets):
            continue
        try:
            modules = ast.literal_eval(node.value)
        except (ValueError, TypeError) as error:
            raise ContractError("android/prepare_sources.py 的 MODULES 必須是文字清單") from error
        if not isinstance(modules, (tuple, list)) or not all(
                isinstance(name, str) for name in modules):
            raise ContractError("android/prepare_sources.py 的 MODULES 必須是文字清單")
        return tuple(modules)
    raise ContractError("android/prepare_sources.py 缺少 MODULES 清單")


def source_files(root):
    root = Path(root)
    files = [root / "android/python/phone.py"]
    modules = source_modules(root)
    files.extend(root / "app" / f"{name}.py" for name in modules)
    files.extend(sorted((root / "app/bot").glob("*.py")))
    missing = [str(path.relative_to(root)) for path in files if not path.is_file()]
    if missing:
        raise ContractError("缺少手機原始碼：" + "、".join(missing))
    return files


def imported_packages(root):
    root = Path(root)
    files = source_files(root)
    internal = {*source_modules(root), "bot", *OPTIONAL_LOCAL_IMPORTS}
    imported = set()
    for path in files:
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (OSError, SyntaxError, UnicodeError) as error:
            raise ContractError(f"無法分析 {path.relative_to(root)}：{error}") from error
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".", 1)[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                imported.add(node.module.split(".", 1)[0])
    return {
        name.lower().replace("_", "-")
        for name in imported
        if name not in internal and name not in sys.stdlib_module_names
    }


def expected_app_modules(root):
    root = Path(root)
    expected = set()
    for path in source_files(root):
        if path == root / "android/python/phone.py":
            expected.add("phone.pyc")
        else:
            expected.add(path.relative_to(root / "app").with_suffix(".pyc").as_posix())
    return expected


def check_sources(root):
    root = Path(root)
    declared = requirements(root / "android/app/build.gradle.kts")
    imported = imported_packages(root)
    missing = sorted(imported - declared.keys())
    unused = sorted(declared.keys() - imported)
    errors = []
    if missing:
        errors.append("Gradle 未宣告手機程式使用的套件：" + "、".join(missing))
    if unused:
        errors.append("Gradle 宣告但手機程式未匯入的套件：" + "、".join(unused))
    if errors:
        raise ContractError("\n".join(errors))
    return declared


def check_apk(root, apk, declared=None):
    root, apk = Path(root), Path(apk)
    declared = declared or check_sources(root)
    try:
        with ZipFile(apk) as outer:
            with ZipFile(BytesIO(outer.read("assets/chaquopy/app.imy"))) as app:
                actual_modules = {name for name in app.namelist() if name.endswith(".pyc")}
            requirement_files = set()
            for name in outer.namelist():
                if name.startswith("assets/chaquopy/requirements-") and name.endswith(".imy"):
                    with ZipFile(BytesIO(outer.read(name))) as wheel:
                        requirement_files.update(wheel.namelist())
    except (KeyError, OSError) as error:
        raise ContractError(f"APK 缺少 Chaquopy 封裝內容：{error}") from error

    expected_modules = expected_app_modules(root)
    missing_modules = sorted(expected_modules - actual_modules)
    stale_modules = sorted(actual_modules - expected_modules)
    errors = []
    if missing_modules:
        errors.append("APK 缺少手機原始碼：" + "、".join(missing_modules))
    if stale_modules:
        errors.append("APK 含有未列入手機原始碼的模組：" + "、".join(stale_modules))
    top = {name.split("/", 1)[0] for name in requirement_files}
    for package, version in sorted(declared.items()):
        module = package.replace("-", "_")
        dist = f"{package.replace('-', '_')}-{version}.dist-info"
        normalized_top = {name.lower().replace("-", "_") for name in top}
        if module not in normalized_top:
            errors.append(f"APK 缺少 Gradle 套件：{package}=={version}")
        if dist.lower().replace("-", "_") not in normalized_top:
            errors.append(f"APK 套件版本不符：{package}=={version}")
    if errors:
        raise ContractError("\n".join(errors))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--apk", type=Path)
    args = parser.parse_args(argv)
    declared = check_sources(args.root)
    if args.apk:
        check_apk(args.root, args.apk, declared)
    print("手機依賴與封裝內容一致：" + "、".join(
        f"{name}=={version}" for name, version in sorted(declared.items())))


if __name__ == "__main__":
    try:
        main()
    except ContractError as error:
        raise SystemExit(str(error)) from error

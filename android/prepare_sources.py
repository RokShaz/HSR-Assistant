"""把共用 Python 原始碼放進 Chaquopy 的原始碼目錄，不覆寫不同內容的檔案。"""
from pathlib import Path
import shutil
import sys

MODULES = ("core", "cutoff", "guide_builder", "phone_engine", "planner",
           "tsliteral", "updates", "views", "web")
ROOT = Path(__file__).resolve().parents[1]


def stage(root=ROOT):
    app = root / "app"
    target = root / "android" / "python"
    if not (target / "phone.py").is_file() or not (app / "bot" / "__init__.py").is_file():
        raise ValueError("缺少手機入口或 bot 套件")
    sources = {Path(name + ".py"): app / (name + ".py") for name in MODULES}
    sources.update({p.relative_to(app): p for p in (app / "bot").rglob("*.py")})
    # 先全部檢查，避免留下只更新一半的原始碼。
    for name, source in sources.items():
        dest = target / name
        if not source.is_file():
            raise ValueError(f"缺少共用模組：{source}")
        if dest.is_symlink() or (dest.exists() and
                                (not dest.is_file() or dest.read_bytes() != source.read_bytes())):
            raise ValueError(f"請先保留或移走不同內容的檔案：{dest}")
    for dest in target.rglob("*.py"):
        name = dest.relative_to(target)
        if name != Path("phone.py") and name not in sources:
            raise ValueError(f"請先移走不在共用原始碼裡的檔案：{dest}")
    for name, source in sources.items():
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            shutil.copyfile(source, dest)
    return len(sources)


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 13):
        raise SystemExit("請使用 Python 3.13")
    print(f"已準備 {stage()} 個共用模組（另有手機入口）。")

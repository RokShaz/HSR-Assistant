"""Index a local gameplay recording. No remote URLs, audio or source frames stored."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import numpy as np
from bot.reference import thumbnail, fold


def frames(path):
    if shutil.which("ffmpeg"):
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file,pipe",
               "-i", str(path), "-an", "-vf", "fps=1/2:start_time=0,scale=320:180",
               "-frames:v", "3600", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE) as process:
            while raw := process.stdout.read(320*180*3):
                yield np.frombuffer(raw, np.uint8).reshape(180, 320, 3)
            if process.wait():
                raise ValueError("影片解碼失敗")
    else:
        import cv2
        capture = cv2.VideoCapture(str(path))
        try:
            for i in range(3600):
                capture.set(cv2.CAP_PROP_POS_MSEC, i * 2000)
                ok, frame = capture.read()
                if not ok:
                    break
                yield frame
        finally:
            capture.release()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("video", type=Path)
    parser.add_argument("task")
    parser.add_argument("--output", type=Path, default=ROOT / "userdata/guide-frames.json")
    args = parser.parse_args()
    if not args.video.is_file() or args.video.suffix.lower() not in (".mp4", ".mkv", ".mov", ".avi", ".webm"):
        parser.error("請提供本機影片")
    task = fold(args.task)
    if not task or len(task) > 80 or args.video.resolve() == args.output.resolve():
        parser.error("請核對任務名稱及輸出路徑")
    rows = [{"task": task, "second": 2*i, "frame": code}
            for i, image in enumerate(frames(args.video.resolve())) if (code := thumbnail(image))]
    if not rows:
        parser.error("無可辨識畫面")
    out = args.output
    out.parent.mkdir(exist_ok=True, parents=True)
    old = json.loads(out.read_text("utf8")) if out.exists() else []
    prior = [r for r in old if r["task"] != task]
    if len(prior) + len(rows) > 3600:
        parser.error("索引上限 3600 筆，請先備份並移出舊索引")
    temp = out.with_suffix(".json.tmp")
    temp.write_text(json.dumps(prior + rows, ensure_ascii=False), "utf8")
    temp.replace(out)
    print(len(rows), out)


if __name__ == "__main__":
    main()

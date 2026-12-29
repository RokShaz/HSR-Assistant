"""Windows 本機視覺工具。預設只測試合成圖，--desk 才啟動桌面程式。"""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from bot import boards, local_vision as vision
from bot.run import png


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify(home):
    program = home / "portable/ollama.exe"
    if digest(program) != "7d8d05b2dad1811fe0b4a7a5b9372e78f8775e74233d99c635ebd0586bba625e":
        raise ValueError("本機 Ollama 版本與已核對的 Windows 版本不同")
    models = home / "models"
    path = models / "manifests/registry.ollama.ai/library/qwen3-vl/8b"
    if digest(path) != vision.MANIFEST:
        raise ValueError("找不到正確的本機模型清單")
    manifest = json.loads(path.read_bytes())
    for part in [manifest["config"], *manifest["layers"]]:
        blob = models / "blobs" / part["digest"].replace(":", "-")
        if blob.stat().st_size != part["size"] or digest(blob) != part["digest"][7:]:
            raise ValueError("本機模型驗證失敗")
    return program, models


@contextmanager
def serving(home):
    program, models = verify(home)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 11538))
    env = dict(os.environ, OLLAMA_HOST="127.0.0.1:11538", OLLAMA_NO_CLOUD="1",
               OLLAMA_MODELS=str(models), OLLAMA_NUM_PARALLEL="1", OLLAMA_KEEP_ALIVE="3m")
    with (home / "vision-service.log").open("ab") as log:
        process = subprocess.Popen([str(program), "serve"], env=env, cwd=home,
                                   creationflags=subprocess.CREATE_NO_WINDOW, stdout=log, stderr=log)
        try:
            for _ in range(60):
                if process.poll() is not None:
                    raise RuntimeError("本機推論服務未啟動")
                try:
                    if vision.installed():
                        break
                except OSError:
                    pass
                time.sleep(.25)
            else:
                raise RuntimeError("沒有正確的本機視覺模型")
            yield
        finally:
            if process.poll() is None:
                try:
                    vision.request("/api/generate", {"model": vision.MODEL, "keep_alive": 0}, timeout=10)
                except (OSError, ValueError):
                    pass
                process.terminate()
                process.wait(timeout=12)


def smoke():
    # 兩張顏色相同、位置相反的自製圖，提示不含正確順序。
    for flip in (False, True):
        img = np.zeros((384, 768, 3), np.uint8)
        img[65:320, 64:320] = (245, 45, 40)
        img[65:320, 448:704] = (40, 80, 245)
        if flip:
            img = img[:, ::-1].copy()
        answer = vision.infer(png(img), 'Which side is the red square on? Return JSON with "side" equal to "left" or "right".')
        if answer.get("side") != ("right" if flip else "left"):
            raise RuntimeError("本機模型未通過左右互換測試")
        print("合成圖辨識通過", answer["side"], flush=True)


def grid_smoke():
    """顏色代表地形。盤面、起終點與方向由視覺推論，搜尋及座標選擇由同一份求解器完成。"""
    for flip in (False, True):
        img = np.zeros((576, 576, 3), np.uint8)
        for k in range(9):
            row, col = divmod(k, 3)
            color = {6: (20, 215, 60), 8: (225, 40, 40), 4: (35, 35, 35), 7: (35, 35, 35)}.get(k, (240, 240, 240))
            img[row*192+6:row*192+186, col*192+6:col*192+186] = color
        if flip:
            img = img[::-1, ::-1].copy()
        prompt = ('Transcribe the 3x3 grid as JSON {"rows":["...", "...", "..."]}. '
                  'One character per cell, left to right and top to bottom. Green=S red=E white=. dark gray=#. '
                  'Only transcribe colors. No calculations.')
        observed = vision.infer(png(img), prompt)
        data = boards.grid(dict(rows=observed["rows"], box=[0, 0, 576, 576]))
        move = boards.action("trail", data, 576, 576)
        expected = (2, 0, {0, 3, 5, 6, 7, 8}) if flip else (6, 8, {0, 1, 2, 3, 5, 8})
        if ((data.get("start"), data.get("end"), set(data.get("remaining", []))) != expected
                or not move or abs(move["x"]-(480 if flip else 96)) > 25 or abs(move["y"]-288) > 25):
            raise RuntimeError(f"合成走格盤面未通過，觀測 {data}，下一步 {move}")
        print("合成走格盤面通過", data["start"], data["end"], move, flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--home", type=Path, default=ROOT.parent / "local-vision")
    parser.add_argument("--desk", action="store_true")
    args = parser.parse_args()
    with serving(args.home.resolve()):
        if args.desk:
            return subprocess.call([sys.executable, "-B", "app/server.py"], cwd=ROOT)
        smoke()
        grid_smoke()


if __name__ == "__main__":
    sys.exit(main())

"""Opt-in local LDPlayer ADB driver. Never sends desktop input or saves frames."""
import argparse
import math
import re
from pathlib import Path
import subprocess
import sys
import time

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from adb_background import emulator_serial, run_adb
from bot.body import Stop, Stuck
from bot.hands_phone import PhoneHands
from bot.ocr import Reader
from bot.pilot import Pilot
from bot.quest import Quests
from bot.run import Run

PACKAGE = "com.HoYoverse.hkrpgoversea"
GAME = (PACKAGE + "/com.mihoyo.combosdk.ComboSDKActivity").encode()


class LDHands(PhoneHands):
    adb_host = True

    def __init__(self, adb, deadline, signal, serial="emulator-5554"):
        super().__init__(None, PACKAGE)
        self.adb = [str(adb), "-s", emulator_serial(serial)]
        self.deadline, self.signal = deadline, signal
        self.next_move = 0

    def command(self, *args):
        if self.stopped():
            raise Stop()
        try:
            return run_adb(self.adb, args)
        except (OSError, subprocess.SubprocessError) as error:
            self._size = None
            raise Stop("ADB 裝置失聯或逾時，停止操作；不重送可能已送達的指令") from error

    def front(self):
        lines = self.command("shell", "dumpsys", "window", "displays").splitlines()
        if not any(b"mCurrentFocus=" in line for line in lines):
            lines = self.command("shell", "dumpsys", "window").splitlines()
        if not any(b"mCurrentFocus=" in line and b" u0 " + GAME + b"}" in line for line in lines):
            raise Stop("雷電遊戲已切離")
        return True

    def grab(self):
        self._size = None
        self.front()
        start = time.monotonic()
        raw = self.command("exec-out", "screencap")
        # Android 14 raw screencap has four little-endian header words.
        if len(raw) < 16:
            raise Stop("模擬器截圖不完整")
        w, h, fmt, _ = map(int, np.frombuffer(raw, dtype="<u4", count=4))
        if (w, h) != (1920, 1080) or fmt not in (1, 2) or len(raw) != 16 + 4*w*h:
            raise Stop("模擬器截圖尺寸或格式改變")
        image = Image.frombytes("RGBA", (w, h), raw[16:]).convert("RGB")
        self.front()
        # Some surveys are embedded inside the game activity. Do not let
        # a WebView masquerade as a quest or a reward panel.
        sample = np.asarray(image.resize((96, 54)))
        if int(sample.max()) <= 4:
            raise Stop("模擬器背景未渲染，請核對雷電視窗及畫面")
        if (sample[8:-8].min(2) > 240).mean() > .76 and (sample[:5].max(2) < 85).mean() > .8:
            raise Stop("偵測到網頁或問卷，停止輸入")
        self._size = (1280, 720)
        self._scale = (1.5, 1.5)
        self.seen = time.monotonic()
        self.ms = round((self.seen-start)*1000)
        return np.asarray(image.resize(self._size, Image.Resampling.BILINEAR)).copy(), None

    def _send(self, points, seconds, hold=0.0):
        coords = self._coordinates(points)
        if not coords or not 0 < seconds+hold <= 3 or not self._can_act():
            return False
        if time.monotonic() - self.seen > 4:
            return False
        if len(coords) == 2 and seconds < .15:
            self.command("shell", "input", "tap", *map(round, coords))
        else:
            self.command("shell", "input", "swipe", *map(round, coords[:2]+coords[-2:]),
                         round((seconds+hold)*1000))
        return True

    def stick(self, angle, run=True):
        if time.monotonic() < self.next_move or not math.isfinite(angle):
            return
        cx, cy = self.layout.at("stick")
        radius = (self.layout.stick_run if run else self.layout.stick_walk) * self.layout.unit
        x, y = cx+radius*math.sin(math.radians(angle)), cy-radius*math.cos(math.radians(angle))
        self._send((cx, cy, x, min(y, self.layout.height-8)), .36 if run else .23)
        self.next_move = time.monotonic()+.02

    def release(self):
        # Every Android swipe is bounded and completed before returning.
        self.sticking = False

    def stopped(self):
        return time.monotonic() >= self.deadline or self.signal.exists()

    def person(self):
        return None

    def resumed(self):
        return False

    def launch(self):
        return False

    def lost_to_web(self):
        return False

    def copy(self, text):
        return False

    def picture(self, data):
        return None

    def say(self, text):
        print(text, flush=True)

    def ask(self, text):
        raise Stuck(text)

    def finish(self):
        self.release()


def pending_titles(lines):
    pending, done = set(), set()
    for line in lines:
        if line[:6] not in ("- [ ] ", "- [x] ", "- [X] "):
            continue
        name = Quests._plain(line[6:].split("（", 1)[0])
        if len(name) >= 2:
            (pending if line[3] == " " else done).add(name)
    return pending - done


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("probe", "timed", "main", "nonmain"))
    parser.add_argument("--adb", type=Path, default=ROOT.parent/"tools/platform-tools/adb.exe")
    parser.add_argument("--serial", default="emulator-5554", type=emulator_serial, help="指定本機雷電模擬器序號")
    parser.add_argument("--minutes", type=int, choices=range(1, 121), default=10)
    parser.add_argument("--ledger", type=Path)
    args = parser.parse_args()
    if (ROOT.parent/"STOP-LD").exists():
        return print("Stopped: STOP-LD")
    allowed = None
    if args.ledger is not None:
        if args.mode != "nonmain":
            parser.error("--ledger requires nonmain")
        allowed = pending_titles(args.ledger.read_text(encoding="utf-8-sig").splitlines())
        if not allowed:
            parser.error("No pending quests in ledger")
    if not args.adb.is_file():
        parser.error("ADB not found")
    hands = LDHands(args.adb, time.monotonic()+60*args.minutes, ROOT.parent/"STOP-LD", args.serial)
    def wait(text):
        raise Stuck(text)
    run = Run(lambda msg: print(msg, flush=True), hands.stopped, wait)
    pilot = Pilot(hands, Reader(ROOT/"data/ocr", threads=2), run,
                  {"story": {"skip": False}, "ai": {"on": False}}, {}, data=ROOT/"data")
    try:
        if args.mode == "probe":
            view = pilot.body.look()
            print("capture ms", hands.ms, "size", view.w, view.h,
                  "map", view.map is not None, "title", view.title()[:30])
        elif pilot.body.look().map is None:
            raise Stop("請先核對雷電測試帳號並進入大世界")
        elif args.mode == "timed":
            play = pilot._play()
            cards, _, missed = pilot._look_focus(play)
            print("timed", [(c.title, c.state) for c in cards], "missed", missed, flush=True)
            for card in pilot.order_timed(cards, play):
                run.check()
                print(card.title, play.event(card, min(args.minutes, 20)), flush=True)
        else:
            quests = pilot.quests()
            quests.allowed_titles = allowed
            quests.on_loss = None
            print(quests.play(args.mode, args.minutes))
    except (Stop, Stuck) as err:
        print("Stopped", err)
    finally:
        hands.release()


if __name__ == "__main__":
    if (ROOT.parent/"STOP-LD").exists():
        print("Stopped: STOP-LD")
    elif len(sys.argv) > 1 and sys.argv[1] in ("timed", "main", "nonmain"):
        from offline_vision import serving
        with serving(ROOT.parent/"local-vision"):
            main()
    else:
        main()

"""電腦版的操作員：由調度台用管理員權限打開，照 orders.json 操作遊戲，進度寫在 status.json。"""
import json
import os
import sys
import threading
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for extra in ("app", "app/vendor", "app/vendor_win"):
    if str(ROOT / extra) not in sys.path:
        sys.path.insert(0, str(ROOT / extra))

from core import load_json, save_json  # noqa: E402


class Post:
    """把進度寫給調度台，並讀它的停止與繼續。"""

    def __init__(self, folder, number, count):
        self.folder, self.lock = Path(folder), threading.Lock()
        self.data = {"id": number, "state": "running", "index": 0, "note": "", "waiting": "", "log": [], "steps": ["waiting"] * count,
                     "hints": [], "beat": time.time()}
        self.lines, self.seen, self.run = 0, None, None
        self.stop = False

    def put(self, **changes):
        with self.lock:
            self.data.update(changes, beat=time.time())
            try:
                save_json(self.folder / "status.json", self.data)
            except OSError:
                pass

    def say(self, text):
        with self.lock:
            self.lines += 1
            self.data["log"] = [*self.data["log"], [self.lines, text]][-150:]
        self.put(note=text)

    def beat(self):
        """每半秒回報一次自己還在，順便看調度台有沒有交代事情。"""
        while self.data["state"] == "running":
            order = load_json(self.folder / "control.json", {})
            if order.get("id") == self.data["id"] and order.get("n") != self.seen:
                self.seen = order.get("n")
                if order.get("action") == "stop":
                    self.stop = True
                elif order.get("action") == "resume" and self.run:
                    self.run.resume = True
            self.put()
            time.sleep(.5)


class Missing(RuntimeError):
    """電腦少了東西，訊息直接給玩家看。"""


def parts():
    """文字辨識要用微軟的執行元件，大部分玩遊戲的電腦都有；沒有的話說清楚去哪裡裝。"""
    try:
        import numpy  # noqa: F401
        import onnxruntime  # noqa: F401
    except ImportError as error:
        raise Missing("這台電腦少了 Microsoft Visual C++ 執行元件。到微軟下載安裝後再開一次：https://aka.ms/vs/17/release/vc_redist.x64.exe"
                      f"（{str(error).splitlines()[0][:120]}）") from error


def leave(post, run, reason, about=None):
    """把這次的畫面和過程存成紀錄檔。存不進去只說一聲，不影響結果。"""
    try:
        post.put(report=run.report(ROOT / "userdata" / "reports", reason, about or {}).name)
    except OSError as error:
        post.say(f"紀錄檔存不進去：{error}")


def work(post, orders, window=None, reader=None):
    parts()
    from bot.body import Stop, Stuck
    from bot.hands_desk import DeskHands
    from bot.ledger import Ledger
    from bot.ocr import Reader
    from bot.pilot import Pilot
    from bot.run import Run

    guide = load_json(ROOT / "userdata" / "guide.json", None) or load_json(ROOT / "data" / "guide.json", None)
    if window is None:
        from bot import win
        win.sharp()
        from child_session import ENV, guard
        if ENV in os.environ:
            from desk_background import isolated_window
            guard()
            window = isolated_window(win.Window)
        else:
            window = win.Window()
    reader = reader or Reader(str(ROOT / "data" / "ocr"))
    hands = DeskHands(window)
    run = post.run = Run(post.say, lambda: post.stop or window.pressed_stop(), lambda text: post.put(waiting=text), lapse=ROOT / "userdata" / "lapse")
    hints, failed, entered = [], [], False
    for index, order in enumerate(orders):
        post.data["steps"][index] = "running"
        post.put(index=index)
        pilot = Pilot(hands, reader, run, order["settings"], guide, Ledger(ROOT / "userdata" / "jade.json"), ROOT / "data")
        try:
            if not entered:
                pilot.enter()
                entered = True
            if order["kind"] == "grow":
                pilot.grow([tuple(item) for item in order["queue"]])
            elif order["kind"] == "claims":
                hints += [f"{title}：{text}" for title, text in pilot.claims()]
            elif order["kind"] == "peek":
                hints += pilot.peek()
            elif order["kind"] == "events":
                total, rest = pilot.events()
                hints += [f"活動這次拿到 {total} 星瓊", *rest[:6], *filter(None, [pilot.bill()])]
            elif order["kind"] == "chests":
                hints.append(f"這次開了 {pilot.chests()} 個寶箱")
            else:
                pilot.quest(order["kind"])
            post.data["steps"][index] = "success"
        except Stop:
            hands.release()
            if run.seen_any:
                leave(post, run, "已停止")
            return "stopped", None, hints
        except Stuck as problem:
            # 一件做不完不影響下一件；留一份紀錄方便查
            failed.append(str(problem))
            post.say(str(problem))
            post.data["steps"][index] = "failed"
            leave(post, run, str(problem), {"order": {k: v for k, v in order.items() if k != "settings"}})
        finally:
            try:
                hands.release()
            finally:
                if hasattr(window, "release_all"):
                    window.release_all()
    if run.seen_any and not post.data.get("report"):
        leave(post, run, "沒有出錯，這是這次的畫面紀錄")
    if len(failed) == len(orders):
        return "failed", failed[-1], hints
    return "done", None, [*hints, *failed]


def main(folder):
    folder = Path(folder)
    sheet = load_json(folder / "orders.json", {})
    post = Post(folder, sheet.get("id"), len(sheet.get("orders", ())))
    post.put()
    threading.Thread(target=post.beat, daemon=True).start()
    try:
        state, error, hints = work(post, sheet["orders"])
    except Missing as problem:
        state, error, hints = "failed", str(problem), []
    except Exception as problem:
        (folder / "crash.txt").write_text(traceback.format_exc(), encoding="utf-8")
        state, error, hints = "failed", f"程式出錯：{type(problem).__name__}: {problem}", []
    post.put(state=state, error=error, hints=hints, waiting="")


if __name__ == "__main__":
    main(sys.argv[1])

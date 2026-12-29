"""手機版的入口：App 打開時由 Kotlin 呼叫 start，回傳畫面的網址。伺服器只開在手機自己身上，還要有通行碼才進得來。"""
import faulthandler
from pathlib import Path
from urllib.parse import parse_qs

import web
from bot import reports
from core import Problem
from phone_engine import PhoneEngine

PORT = 8722
running = None             # 開著的總管；鬧鐘響的時候要找得到它


class Handler(web.Pages):
    how_in = "回到「星鐵調度台」App 再打開一次。"

    def extra(self, url):
        folder = self.engine.root / "reports"
        try:
            if url.path == "/api/reports":
                self.json({"reports": reports.recent(folder)})
            elif url.path == "/api/report":
                name = parse_qs(url.query).get("name", [None])[0]
                self.json(reports.preview(folder, name, self.engine.TASKS))
            else:
                return False
        except Problem as error:
            self.json({"error": str(error)}, 409)
        return True

    def act(self, path, data):
        engine, bridge = self.engine, self.engine.bridge
        if path == "/api/open" and data.get("what") in ("hands", "app"):
            bridge.openSettings(data["what"])
        elif path == "/api/share":
            with engine.lock:
                report = reports.prepare_share(engine.root / "reports", data, engine.TASKS)
            bridge.share(str(report))
        elif path == "/api/control" and data.get("action") == "again":
            engine.go_on()
        elif path == "/api/control" and data.get("action") == "forget":
            engine.forget()
        else:
            return False
        return True


def open_door(engine, folder):
    for port in (PORT, 0):
        try:
            server = web.serve(Handler, "127.0.0.1", port, engine=engine, web=Path(folder))
            return f"http://127.0.0.1:{server.server_port}/?k={engine.state['token']}", server
        except OSError:
            continue
    raise RuntimeError("開不了畫面用的連線")


def due():
    """到了每天定時開跑的時間（Kotlin 的 Alarm 呼叫）。"""
    if running:
        running.due()


def start(bridge, root):
    global running
    engine = running = PhoneEngine(root, bridge)
    try:
        engine.recover()
    except Exception as error:      # 上次留下的東西壞掉了也不能擋住 App 打開
        engine.say(f"沒辦法接著上次的工作：{type(error).__name__}: {error}")
    try:                            # 底層元件閃退時，把當時做到哪裡寫下來。檔案要一直開著
        engine.deep = open(engine.user / "python-crash.txt", "w", encoding="utf-8")
        faulthandler.enable(engine.deep)
    except (OSError, RuntimeError):
        pass
    try:
        import debugtools           # 只有測試版才有
        debugtools.attach(engine)
    except ImportError:
        pass
    return open_door(engine, Path(root) / "web")[0]

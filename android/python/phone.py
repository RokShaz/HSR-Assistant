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
            if url.path == "/api/game-preview" and self.command == "GET" and self.headers.get("X-HSR") == "1":
                data = self.engine.bridge.previewScreen()
                if data is None:
                    self.send(404)
                else:
                    self.send(200, bytes(data), "image/jpeg")
            elif url.path == "/api/display-check" and self.command == "GET" and self.headers.get("X-HSR") == "1":
                engine = self.engine
                with engine.lock:
                    if engine.busy():
                        raise Problem("請先停止任務再檢查。")
                    game = next((g for g in engine._games() if engine.bridge.installed(g)), None)
                    result = str(engine.bridge.checkDisplay(game)) if game else "missing"
                self.json({"result": result})
            elif url.path == "/api/reports":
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
        if path == "/api/game-screen":
            action = data.get("action")
            with engine.lock:
                if engine.busy() or engine.rung:
                    raise Problem("請先停止目前的任務與倒數。")
                if action == "permit":
                    bridge.permitScreen()
                elif action == "open":
                    if engine.settings.get("schedule"):
                        raise Problem("實驗模式僅供手動操作，請先停用排程。")
                    game = next((g for g in engine._games() if bridge.installed(g)), None)
                    if not game:
                        raise Problem("找不到支援的遊戲。")
                    if not bridge.openScreen(game):
                        raise Problem("無法建立虛擬螢幕，請確認裝置已解鎖、無障礙已連線且 Shizuku 已授權。")
                    engine.made_hands = None
                elif action == "close":
                    if not bridge.closeScreen():
                        raise Problem("觸控尚未結束，請稍後再試。")
                    engine.made_hands = None
                elif action == "launch":
                    game = next((g for g in engine._games() if bridge.installed(g)), None)
                    if not game or str(bridge.screenStatus()) != "active" or not bridge.launch(game):
                        raise Problem("無法在指定的虛擬螢幕啟動遊戲。")
                else:
                    raise Problem("未知的螢幕操作。")
        elif path == "/api/open" and data.get("what") in ("hands", "app"):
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

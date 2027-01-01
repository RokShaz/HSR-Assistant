"""兩個版本共用的網頁伺服器底：送檔案、送資料、檢查通行碼與來源，實際的操作由子類別決定。"""
import hmac
import json
import os
import threading
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import views
from core import Problem

MAX_BODY = 64 * 1024
DENIED = "這個連結沒有通行碼。"


class Pages(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "HSR"
    sys_version = ""
    engine = None
    web = None            # 網頁檔案的資料夾
    timeout = 30

    def log_message(self, *_args):
        pass

    # ---- 子類別決定 ----

    def is_local(self):
        """是不是本人的裝置（可以做安裝、換連結這些事）。"""
        return False

    def links(self):
        return None

    def extra(self, url):
        """共用之外的讀取。有處理就回傳 True。"""
        return False

    def act(self, path, data):
        """共用之外的操作。有處理就回傳 True。"""
        return False

    # ---- 身分 ----

    def host(self):
        return (self.headers.get("Host") or "").lower()

    def key_fits(self, key=None):
        jar = cookies.SimpleCookie()
        try:
            jar.load(self.headers.get("Cookie") or "")
        except cookies.CookieError:
            return False
        given = key or (jar["hsr"].value if "hsr" in jar else "")
        return hmac.compare_digest(given.encode(), self.engine.state["token"].encode())

    def allowed(self, key=None):
        return self.key_fits(key)

    # ---- 回應 ----

    def send(self, code, body=b"", kind="text/plain; charset=utf-8", **headers):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", headers.pop("cache", "no-store"))
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, data, code=200):
        self.send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def file(self, path, kind, cache="no-store"):
        try:
            self.send(200, Path(path).read_bytes(), kind, cache=cache)
        except OSError:
            self.send(404)

    # ---- 讀取 ----

    def do_GET(self):
        try:
            self._read()
        except ConnectionError:
            self.close_connection = True   # 對方先關掉了，不用處理
        except Exception as error:         # 沒預料到的錯誤也要回應，不能讓畫面以為斷線
            self.close_connection = True
            self.json({"error": f"程式出錯：{type(error).__name__}: {error}"}, 500)

    do_HEAD = do_GET

    def _read(self):
        url = urlsplit(self.path)
        key = parse_qs(url.query).get("k", [None])[0]
        if key is not None and not self.is_local():
            if not self.allowed(key):
                return self.denied()
            cookie = f"hsr={self.engine.state['token']}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Lax"
            return self.send(303, Set_Cookie=cookie, Location="/")
        if not self.allowed():
            return self.denied()
        self.engine.seen()
        if url.path == "/":
            return self.file(self.web / "index.html", "text/html; charset=utf-8")
        if url.path == "/express.png":
            return self.file(self.web / "express.png", "image/png", "max-age=86400")
        if url.path in ("/icon.svg", "/manifest.webmanifest"):
            kind = "image/svg+xml" if url.path.endswith("svg") else "application/manifest+json"
            return self.file(self.web / url.path[1:], kind, "max-age=86400")
        if url.path == "/api/updates" and (self.is_local() or self.engine.kind == "phone"):
            import updates
            return self.json(updates.updater(self.engine).state)
        if url.path == "/api/state":
            snapshot = views.snapshot(self.engine, self.is_local(), self.links())
            lab = getattr(self.engine,"lab",None)
            if lab and (self.is_local() or self.engine.kind=="phone"):
                snapshot["lab"] = {"suffix":lab["uid"][-4:], "count":len(lab["characters"]),
                                   "warnings":lab["warnings"],"notes":lab["notes"],
                                   "slot":lab.get("slot",1),"at":lab["exported_at"]}
            if self.is_local() or self.engine.kind == "phone":
                import updates
                snapshot["update"] = updates.updater(self.engine).state
            return self.json(snapshot)
        if url.path == "/api/plan":
            return self.json(views.plan_view(self.engine))
        if url.path == "/api/jade":
            return self.json(self.engine.jade())
        if not self.extra(url):
            self.send(404)

    def denied(self):
        page = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
                f"<body style='font:17px/1.7 sans-serif;padding:2rem'>{DENIED}<br>{self.how_in}")
        self.send(403, page.encode("utf-8"), "text/html; charset=utf-8")

    how_in = ""

    # ---- 操作 ----

    def do_POST(self):
        origin = self.headers.get("Origin")
        length = self.headers.get("Content-Length") or "0"
        limit = 1024*1024 if self.path=="/api/lab/import" else MAX_BODY
        if (not self.allowed() or self.headers.get("X-HSR") != "1"
                or origin and urlsplit(origin).netloc.lower() != self.host()
                or not length.isdigit() or int(length) > limit):
            self.close_connection = True
            return self.json({"error": "這個操作沒有通過驗證，重新整理頁面再試"}, 403)
        try:
            data = json.loads(self.rfile.read(int(length)) or b"{}")
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            return self.json({"error": "內容格式不對"}, 400)
        self.engine.seen()
        try:
            if self.path in ("/api/lab/import","/api/lab/open","/api/lab/accounts","/api/lab/switch"):
                if not (self.is_local() or self.engine.kind=="phone") or self.engine.busy():
                    raise Problem("請在本機停止任務後操作。")
                from bot.hoyolab import import_data, profile, saved_accounts, switch_account
                if self.path=="/api/lab/accounts":
                    return self.json(saved_accounts(self.engine))
                if self.path=="/api/lab/switch":
                    switch_account(self.engine,data.get("confirm"))
                    return self.json({"ok":True})
                if self.path=="/api/lab/open":
                    if self.engine.kind!="desk":
                        raise Problem("請在 App 中開啟戰績。")
                    slot = profile(data.get("slot",1))
                    result = self.open_lab(slot)
                    if result:
                        result["slot"] = slot
                    return self.json(result)
                import_data(self.engine,data)
            else:
                self._act(urlsplit(self.path).path, data)
        except Problem as problem:
            return self.json({"error": str(problem)}, 409)
        except Exception as error:
            return self.json({"error": f"程式出錯：{type(error).__name__}: {error}"}, 500)
        self.json({"ok": True})

    def open_lab(self, slot=1):
        import subprocess
        with self.engine.lock:
            if getattr(self.engine,"lab_window",False):
                raise Problem("戰績已開啟。")
            self.engine.lab_window=True
        try:
            exe=self.engine.root/"desktop"/"lab"/"HSR-Lab.exe"
            result=subprocess.run([str(exe),str(slot)],stdout=subprocess.PIPE,timeout=1200)
            if result.returncode:
                raise Problem("戰績視窗未正常結束，請檢查 WebView2。")
            return json.loads(result.stdout) if result.stdout else {}
        except (ValueError,OSError,subprocess.TimeoutExpired):
            raise Problem("無法讀取戰績視窗，請確認安裝完整的 Windows 版和 WebView2。") from None
        finally:
            self.engine.lab_window=False

    def _act(self, path, data):
        engine = self.engine
        if path == "/api/updates":
            if not self.is_local() and engine.kind != "phone":
                raise Problem("更新需要在本機確認。")
            import updates
            updates.updater(engine).command(data.get("action"))
            return
        if self.act(path, data):
            return
        if path == "/api/start":
            options = {"fresh": True} if data.get("fresh") and data.get("task") == "all" else {}
            engine.start(str(data.get("task")), **options)
        elif path == "/api/control" and data.get("action") in ("stop", "pause", "resume"):
            engine.control(data["action"])
        elif path == "/api/settings":
            engine.update(data)
        elif path == "/api/ai":
            engine.test_ai()
        else:
            raise Problem("沒有這個操作")


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # Windows 的位址重用會讓兩個程式搶同一個埠，關掉才偵測得到「已經開著」。
    allow_reuse_address = os.name != "nt"


def serve(handler, host, port, **fields):
    server = Server((host, port), type("Bound", (handler,), fields))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server

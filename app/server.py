"""電腦版的入口：開網頁控制台。只開給本機；按「用手機遙控」時另外開一個埠，要有連結裡的通行碼才進得來。"""
import argparse
import ctypes
import io
import os
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
sys.path.insert(0, str(ROOT / "app" / "vendor"))
sys.path.insert(0, str(ROOT / "app" / "vendor_win"))

import web  # noqa: E402
from engine import Engine  # noqa: E402
from m7a import Problem  # noqa: E402

LOCAL_PORT, PHONE_PORT = 8720, 8721


def lan_addresses():
    """這台電腦在區域網路的位址，最可能的排前面。"""
    found = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))   # 不會真的送出資料，只是讓系統選出對外的網卡
            found.append(probe.getsockname()[0])
    except OSError:
        pass
    try:
        found += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    private = [ip for ip in dict.fromkeys(found) if ip.startswith(("192.168.", "10.")) or
               ip.startswith("172.") and 16 <= int(ip.split(".")[1]) <= 31]
    return private[:3]


class Phone:
    """用手機遙控電腦的連線入口，可以隨時開關。"""

    def __init__(self, engine):
        self.engine, self.server, self.error = engine, None, None

    def sync(self):
        wanted = self.engine.settings["phone"]
        if wanted and self.server is None:
            try:
                self.server = _serve(self.engine, self, "0.0.0.0", PHONE_PORT)
                self.error = None
            except OSError as error:
                self.error = f"遙控開不起來：{error.strerror or error}"
        elif not wanted and self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None

    def info(self):
        addresses = lan_addresses() if self.server else []
        links = [f"http://{ip}:{PHONE_PORT}/?k={self.engine.state['token']}" for ip in addresses]
        return {"on": self.server is not None, "error": self.error, "links": links}


class Handler(web.Pages):
    phone = None
    web = ROOT / "app" / "web"
    how_in = "到電腦上的星鐵調度台按「用手機遙控」，重新掃一次 QR Code。"

    def is_local(self):
        """只有從這台電腦、用本機網址打開才算本人；經過轉發進來的一律驗證通行碼。"""
        return (self.client_address[0] in ("127.0.0.1", "::1")
                and self.host() in (f"127.0.0.1:{LOCAL_PORT}", f"localhost:{LOCAL_PORT}"))

    def allowed(self, key=None):
        return self.is_local() or bool(self.engine.settings["phone"]) and self.key_fits(key)

    def links(self):
        return self.phone.info()

    # ---- 讀取 ----

    def extra(self, url):
        if url.path == "/api/shot":
            self._shot()
        elif url.path == "/api/qr.svg" and self.is_local():
            self._qr(parse_qs(url.query).get("n", ["0"])[0])
        elif url.path.startswith("/avatar/"):
            self._avatar(url.path[8:])
        else:
            return False
        return True

    def _shot(self):
        job, march = self.engine.job, self.engine.march
        if not (job and job.shot and march):
            return self.send(404)
        shot = Path(job.shot)
        base = Path(march.status(60).get("data_dir") or march.folder).resolve()
        shot = (shot if shot.is_absolute() else march.folder / shot).resolve()
        inside = shot.is_relative_to(base) or shot.is_relative_to(march.folder.resolve())
        kinds = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
        if not inside or shot.suffix.lower() not in kinds:
            return self.send(404)
        self.file(shot, kinds[shot.suffix.lower()])

    def _avatar(self, cid):
        march, guide = self.engine.march, self.engine.guide
        if march and cid in guide["characters"]:
            import m7a
            keys, _ = march.avatar_keys(guide)
            key = m7a.avatar_key(guide, keys, cid, {**self.engine.settings, "trailblazer": self.engine.settings["trailblazer"] or "stelle"})
            if key and march.has_avatar(key):
                return self.file(march.folder / "assets" / "images" / "share" / "character" / f"{key}.png",
                                 "image/png", "max-age=3600")
        self.send(404)

    def _qr(self, number):
        import segno
        links = self.phone.info()["links"]
        if not number.isdigit() or int(number) >= len(links):
            return self.send(404)
        out = io.BytesIO()
        segno.make(links[int(number)], error="m").save(out, kind="svg", scale=6, border=2, dark="#14233f", light="#ffffff")
        self.send(200, out.getvalue(), "image/svg+xml")

    # ---- 操作 ----

    def act(self, path, data):
        engine = self.engine
        if path == "/api/start" and data.get("task") == "install" and not self.is_local():
            raise Problem("安裝要在電腦上按")
        if path == "/api/settings":
            if not self.is_local():
                data = {k: v for k, v in data.items() if k not in ("m7a_path", "phone", "ai")}
            engine.update(data)
            self.phone.sync()
        elif path == "/api/restore":
            engine.restore()
        elif path == "/api/open" and self.is_local():
            engine.need_march().open_window()
        elif path == "/api/reports" and self.is_local():
            _show_folder(engine.user / "reports")
        elif path == "/api/newkey" and self.is_local():
            engine.new_token()
        else:
            return False
        return True


def _show_folder(folder):
    folder.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        os.startfile(folder)


def _serve(engine, phone, host, port):
    return web.serve(Handler, host, port, engine=engine, phone=phone)



def managed_server(engine, phone, local, lease):
    """Start only after the parent has verified the child PID and session."""
    from child_session import guard
    from pc_lease import LeaseError
    outcome = "failed"
    try:
        lease.signal("ready")
        mode = lease.await_go()
        guard()
        phone.sync()
        threading.Thread(target=engine.watch, daemon=True).start()
        if mode == "run":
            try:
                engine.start("all")
            except Problem as error:
                engine.say(f"背景一鍵執行未啟動：{error}")
        while True:
            guard(check_processes=False)
            time.sleep(.5)
    except (LeaseError, RuntimeError, KeyboardInterrupt) as error:
        engine.say(f"背景主機已停止：{error}")
    finally:
        # The lease is already revoked; desktop workers and the external CLI
        # watchdog will stop. Never restart work or operate another session.
        if engine.busy():
            try:
                engine.control("stop")
            except Exception as error:
                engine.say(f"正在等待操作員停止：{error}")
            deadline = time.monotonic() + 18
            while engine.busy() and time.monotonic() < deadline:
                time.sleep(.25)
        if not engine.busy():
            outcome = "stopped"
        for server in (phone.server, local):
            if server:
                server.shutdown()
                server.server_close()
        lease.signal("done", outcome)


def main():
    quiet = "--quiet" in sys.argv
    isolated = any(arg == "--child-session" or arg.startswith("--child-session=") for arg in sys.argv[1:])
    lease = None
    if any(arg == "--managed-token" or arg.startswith("--managed-token=") for arg in sys.argv[1:]) and not isolated:
        raise SystemExit("背景主機識別必須與子會話一起使用")
    if isolated:
        from child_session import ENV, LIMIT_ENV, DEFAULT_MINUTES, SessionError, require_isolated, current_and_console
        from pc_lease import TOKEN_ENV, ManagedLease, LeaseError
        parser = argparse.ArgumentParser()
        parser.add_argument("--quiet", action="store_true")
        parser.add_argument("--child-session", required=True, type=int)
        parser.add_argument("--background-minutes", type=int, choices=range(1, 721), default=DEFAULT_MINUTES, metavar="1-720")
        parser.add_argument("--managed-token", help=argparse.SUPPRESS)
        args = parser.parse_args()
        try:
            require_isolated(args.child_session)
            if not ctypes.windll.shell32.IsUserAnAdmin():
                raise SessionError("請在子會話以管理員權限啟動，程式不會自行提權")
            if args.managed_token is not None:
                _, console = current_and_console()
                lease = ManagedLease(args.managed_token, args.child_session, console)
                if lease.read(allow_hold=True) != "hold":
                    raise LeaseError("背景主機未建立新的等待租約")
        except (SessionError, LeaseError) as error:
            parser.exit(2, str(error) + "\n")
        os.environ[ENV] = str(args.child_session)
        os.environ[LIMIT_ENV] = str(args.background_minutes)
        if lease is not None:
            os.environ[TOKEN_ENV] = args.managed_token
        # Avoid touching the shared settings if a controller is already running.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            try:
                probe.bind(("127.0.0.1", LOCAL_PORT))
            except OSError:
                raise SystemExit("控制台已占用，請先關閉原有 HSR-Auto")
        quiet = True  # 控制台由主桌面瀏覽器打開，不在子會話啟動瀏覽器。
    engine = Engine(ROOT)
    phone = Phone(engine)
    address = f"http://127.0.0.1:{LOCAL_PORT}/"
    try:
        local = _serve(engine, phone, "127.0.0.1", LOCAL_PORT)
    except OSError:
        if isolated:
            raise SystemExit("控制台已占用，請先關閉原有 HSR-Auto；不會連到既有主桌面程序")
        print("調度台已經開著，直接打開畫面。")
        webbrowser.open(address)
        return
    if lease is not None:
        return managed_server(engine, phone, local, lease)
    phone.sync()
    threading.Thread(target=engine.watch, daemon=True).start()
    print("星鐵調度台已經啟動，這個視窗要一直開著（可以縮到最小）。\n")
    print(f"  控制台：{address}")
    if isolated:
        print(f"  PC 背景模式：Windows 子會話 #{args.child_session}（每個背景工作最多 {args.background_minutes} 分鐘）", flush=True)
    for link in phone.info()["links"][:1]:
        print(f"  用手機遙控：在控制台按「用手機遙控」掃 QR Code（{urlsplit(link).netloc}）")
    if phone.error:
        print(f"  {phone.error}")
    print("\n要關掉時直接關閉這個視窗。")
    if not quiet:
        webbrowser.open(address)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    if os.name == "nt":
        os.system("title HSR")
    main()

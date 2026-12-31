"""Windows 版由同一入口啟動調度服務和 MFAAvalonia。"""
import ctypes
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))


def environment(root):
    runtime = str(root / "dotnet")
    return dict(os.environ, DOTNET_ROOT=runtime, DOTNET_ROOT_X64=runtime,
                DOTNET_MULTILEVEL_LOOKUP="0", DOTNET_CLI_TELEMETRY_OPTOUT="1",
                PATH=runtime + os.pathsep + os.environ.get("PATH", ""))


def run():
    import server
    ui = ROOT / "mfa"
    import upgrade_worker
    engine = server.Engine(ROOT)
    engine.desktop_ui = True
    engine.prepare_upgrade = upgrade_worker.prepare
    phone = server.Phone(engine)
    try:
        http = server._serve(engine, phone, "127.0.0.1", server.LOCAL_PORT)
    except OSError as error:
        raise RuntimeError("調度台的連接埠已被占用。請先結束先前的調度台或背景模式。") from error
    try:
        if os.environ.get("LOCALAPPDATA"):
            from bot.lumine import launch
            try:
                if launch(engine.settings["ai"], Path(os.environ["LOCALAPPDATA"])):
                    engine.say("正在啟動 Lumine 2，首次預熱可能需要一分鐘。結束服務請關閉模型視窗。")
            except (OSError, ValueError):
                engine.say("Lumine 2 啟動失敗，仍可使用本機流程")
        process = subprocess.Popen([str(ui / "MFAAvalonia.exe")], cwd=ui, env=environment(ROOT))
        phone.sync()
        threading.Thread(target=engine.watch, daemon=True).start()
        result = process.wait()
        if result:
            raise RuntimeError("MFAAvalonia 未正常結束。請確認完整解壓，並檢查 mfa/logs。")
    finally:
        http.shutdown()
        http.server_close()
        if phone.server:
            phone.server.shutdown()
            phone.server.server_close()
        if engine.busy():
            engine.control("stop")
            until = time.monotonic() + 20
            while engine.busy() and time.monotonic() < until:
                time.sleep(.2)
    if getattr(engine, "pending_update", None) and not engine.busy():
        upgrade_worker.launch(engine.pending_update)


if __name__ == "__main__":
    try:
        run()
    except Exception as error:
        message = str(error) if isinstance(error, RuntimeError) else "啟動失敗，請確認檔案完整。"
        ctypes.windll.user32.MessageBoxW(None, message, "星鐵調度台", 16)
        sys.exit(1)

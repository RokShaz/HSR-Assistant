"""只連到已開啟的 Windows 本機調度台。不接受外部位址或任意動作。"""
import ctypes
import json
import sys
import webbrowser
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler, Request

BASE = "http://127.0.0.1:8720"
START = {"RunDaily": "daily", "RunPower": "power", "RunRewards": "claims", "RunAll": "all"}
PRESETS = {"Daily": {"daily", "echo", "power"}, "Rewards": {"claims"}}


class LocalOnly(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = Request(BASE + "/api/" + path, data, {"Content-Type": "application/json", "X-HSR": "1"})
    with build_opener(ProxyHandler({}), LocalOnly()).open(req, timeout=5) as response:
        return json.load(response)


def dispatch(action):
    state = request("state")
    if state.get("kind") != "desk" or state.get("local") is not True or state.get("app") != "4.9":
        raise ValueError("請確認連上本機 4.9 電腦版。")
    running = (state.get("job") or {}).get("state") == "running"
    if action == "Panel":
        return webbrowser.open(BASE + "/")
    if action == "Stop":
        return not running or request("control", {"action": "stop"}).get("ok") is True
    if action in START:
        if running:
            raise ValueError("目前已有工作，請先停止或等候完成。")
        return request("start", {"task": START[action]}).get("ok") is True
    if action not in PRESETS or running or state["settings"].get("schedule"):
        raise ValueError("請先停止任務、關閉排程，再選取組合。")
    modes = state["settings"]["modes"]
    selected = PRESETS[action]
    if not selected.issubset(modes):
        raise ValueError("找不到對應的任務。")
    return request("settings", {"modes": {k: k in selected for k in modes}}).get("ok") is True


if __name__ == "__main__":
    try:
        if len(sys.argv) != 2 or not dispatch(sys.argv[1]):
            raise ValueError("未完成操作。")
    except (OSError, ValueError, KeyError, TypeError) as error:
        message = str(error) if type(error) is ValueError else "請開啟詳細控制台，確認調度服務及遊戲狀態。"
        ctypes.windll.user32.MessageBoxW(None, message, "星鐵調度台", 16)
        sys.exit(1)

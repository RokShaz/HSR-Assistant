"""Lumine 2 client for the shared game operator. One dedicated server per operator."""
import base64
from http.client import HTTPConnection, HTTPException
import json
import math
import re
from urllib.parse import urlsplit


def port(url):
    # No proxies, credential forwarding, redirects or arbitrary destinations.
    parsed = urlsplit(url)
    if (parsed.scheme != "http" or parsed.hostname not in ("127.0.0.1", "localhost")
            or parsed.username is not None or parsed.query or parsed.fragment
            or parsed.path.rstrip("/") not in ("", "/v1", "/v1/chat/completions")
            or not parsed.port):
        raise ValueError("請填本機網址，例如 http://127.0.0.1:8000")
    return parsed.port


class Server:
    def __init__(self, url):
        self.port = port(url)
        self.index = 0

    def request(self, path, data=None):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            payload = None if data is None else json.dumps(data).encode()
            connection.request("GET" if data is None else "POST", path, payload,
                               {"Content-Type": "application/json"})
            response = connection.getresponse()
            if response.status != 200:
                raise ValueError(f"Lumine 2 HTTP {response.status}")
            raw = response.read(2_000_001)
            if len(raw) > 2_000_000:
                raise ValueError("Lumine 2 回應過大")
            if path == "/reset":
                return
            result = json.loads(raw)
            if not isinstance(result, dict):
                raise ValueError("Lumine 2 回應格式不符")
            return result
        except HTTPException as error:
            raise OSError("Lumine 2 連線中斷") from error
        finally:
            connection.close()

    def health(self):
        status = self.request("/health")
        if type(status.get("reasoning")) is not bool or "action_window_frames" not in status:
            raise ValueError("伺服器不是支援的 Lumine 2 版本")
        self.reasoning = status["reasoning"]
        rounds = status.get("reasoning_history_rounds", 0)
        if type(rounds) is not int or rounds < 0:
            raise ValueError("記憶設定無效")
        return rounds

    def start(self, goal, hint):
        rounds = self.health()
        mode = f"Adaptive Thinking，最多保留 {rounds} 輪歷史思考" if self.reasoning else "Instant"
        self.prompt = (
            "你正在操作崩壞：星穹鐵道。依照畫面完成目前目標，禁止消費、登入或接受條款。"
            "每次輸出一組 200 毫秒動作，滑鼠總位移 dx dy 0 和六段 30Hz 按鍵。"
            "W A S D 移動，Shift 跑步，左右轉動滑鼠調整視角，LB 點擊，Esc 返回。"
            "選單上的紫紅色十字代表游標。移動和點擊分開，不支援其他按鍵。無法判斷時保持靜止。"
            f"模式 {mode}。目標 {goal}。提示 {hint}。")
        self.request("/reset", {})
        self.index = 0

    def predict(self, image):
        from .ocr import resize
        from .run import png
        h, w = image.shape[:2]
        ratio = min(1, 1280 / w, 720 / h)
        frame = resize(image, round(w * ratio), round(h * ratio))
        encoded = base64.b64encode(png(frame)).decode("ascii")
        user = {"role": "user", "content": [{"type": "image_url",
                "image_url": "data:image/png;base64," + encoded}]}
        data = {"model": "Lumine2", "max_tokens": 512, "stream": False,
                "messages": [{"role": "system", "content": self.prompt}, user]}
        if self.reasoning:
            user["observation_index"] = self.index
            data["include_reasoning_context"] = True
        else:
            data["action_only"] = True
        self.index += 1
        reply = self.request("/v1/chat/completions", data)
        return reply["choices"][0]["message"]["content"]


def decode(raw):
    """Validate the complete batch before allowing even one input."""
    start, end = "<|action_start|>", "<|action_end|>"
    if (not isinstance(raw, str) or raw.count(start) != 1 or raw.count(end) != 1
            or not raw.rstrip().endswith(end)):
        raise ValueError("不完整的動作")
    parts = raw.split(start)[1].split(end)[0].split("<|action_sep|>")
    if not 2 <= len(parts) <= 7 or not re.fullmatch(r"[+-]?\d{1,4}\s+[+-]?\d{1,4}\s+0", parts[0].strip()):
        raise ValueError("滑鼠或時間片格式錯誤")
    dx, dy, _ = map(int, parts[0].split())
    if abs(dx) > 1200 or abs(dy) > 720:
        raise ValueError("位移超出範圍")
    keys = [set(item.lower().split()) for item in parts[1:]]
    allowed = {"w", "a", "s", "d", "shift", "lb", "esc", "escape"}
    if any(k - allowed or {"w", "s"} <= k or {"a", "d"} <= k for k in keys):
        raise ValueError("不支援這組按鍵")
    all_keys = set.union(*keys)
    if all_keys & {"lb", "esc", "escape"} and (len(all_keys) != 1 or dx or dy):
        raise ValueError("拒絕複合點擊")
    return dx, dy, keys + [set() for _ in range(6 - len(keys))]


def drive(body, keys, dx):
    """Group equal slices for touch devices. Release on cancellation and focus loss."""
    hands = body.hands
    try:
        if dx:
            body.run.check()
            if not hands.front() or not hands.turn(dx / 16.5):
                raise ValueError("鏡頭控制失敗")
        last = None
        for held in keys:
            body.run.check()
            if not hands.front():
                raise ValueError("遊戲已離開前景")
            if held != last:
                x = int("d" in held) - int("a" in held)
                y = int("w" in held) - int("s" in held)
                if x or y:
                    hands.stick(math.degrees(math.atan2(x, y)), run="shift" in held)
                else:
                    hands.release()
                last = held
            body.sleep(1 / 30)
    finally:
        hands.release()


def launch(ai, root):
    """Start the pinned Windows service if installed. Never take over an occupied port."""
    import socket
    import subprocess

    if not ai.get("on") or ai.get("model", "").casefold() != "lumine2":
        return
    number = port(ai["url"])
    folder = root / "HSR-Assistant" / "Lumine2-0faaf2ad8dc688fd5b193726e64d4433900103c0" / "server"
    script = folder / "start.ps1"
    if not script.is_file() or not (folder / ".install-cache/windows/launch.env").is_file():
        return
    with socket.socket() as probe:
        probe.settimeout(.25)
        if probe.connect_ex(("127.0.0.1", number)) == 0:
            return
    return subprocess.Popen(["powershell.exe", "-NoProfile", "-File", str(script),
                             "-ServerHost", "127.0.0.1", "-Port", str(number)],
                            cwd=folder, creationflags=subprocess.CREATE_NEW_CONSOLE)

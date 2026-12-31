"""連到看得懂圖的 AI：遇到解謎、機關、活動小遊戲或不認得的畫面時，把截圖交給它決定下一步（怎麼問寫在 agent.py）。

完全是選用功能：要玩家自己填金鑰並打開。只有卡住時才會傳圖，費用由玩家自己的帳號支付。
"""
import base64
import json
import math
import re
import urllib.error
import urllib.request

CLAUDE = "https://api.anthropic.com/v1/messages"
DOT = "iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAIAAAAlC+aJAAAATUlEQVR42u3PQQ0AAAgEIDX1xTeFDzdoQCepz6aeExAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQELi3HCAB6HApfGIAAAAASUVORK5CYII="      # 一張小小的灰色圖，測試連線用


class Refused(OSError):
    """AI 那邊不接受。code 是狀態碼，text 是對方回的原因。"""

    def __init__(self, code, text=""):
        super().__init__(f"HTTP {code} {text[:200]}")
        self.code, self.text = code, text


def reason(error):
    """把 AI 那邊回的錯誤翻成看得懂的話。回傳 (說明, 再試也沒用)。"""
    code, text = getattr(error, "code", None), getattr(error, "text", "") or ""
    low = text.lower()
    for words, say in ((("credit balance", "insufficient_quota", "insufficient balance", "billing", "payment", "exceeded your current quota"), "AI 帳號的餘額不夠，要先到那家的網站儲值"),
                       (("spend limit", "usage limit", "spending limit"), "到了你在 AI 帳號設的花費上限"),
                       (("api key not valid", "api_key_invalid", "invalid api key", "invalid x-api-key", "incorrect api key"), "AI 金鑰不對，請到設定檢查"),
                       (("workspace",), "這把 AI 金鑰沒有指定工作區。到 Claude 主控台建一把選好工作區的金鑰，或把工作區編號（wrkspc_ 開頭）接在金鑰後面，中間空一格"),
                       (("image_url", "vision", "does not support image", "not support image", "image input"), "這個 AI 模型看不懂圖，請換一個")):
        if any(w in low for w in words):
            return say, True
    if "model" in low and code in (400, 404):
        return "AI 的模型名稱不對，請到設定檢查" + (f"（{text[:60]}）" if text else ""), True
    fixed = {401: "AI 金鑰不對，請到設定檢查", 402: "AI 帳號的付款資料有問題", 403: "AI 金鑰沒有權限", 404: "AI 的網址或模型名稱不對，請到設定檢查"}
    if code in fixed:
        return fixed[code], True
    if code == 429:
        return "AI 那邊太忙或額度用完", False
    if code and code >= 500:
        return "AI 那邊暫時出問題", False
    if code:
        return f"AI 不接受（{code}）" + (f"：{text[:70]}" if text else ""), True
    return f"連不上 AI（{type(error).__name__}）", False


class Helper:
    def __init__(self, key="", model="claude-haiku-5-5", url="", on=True, limit=400, send=None):
        self.key, self.model, self.url = (key or "").strip(), (model or "").strip(), (url or "").strip().rstrip("/")
        self.lumine = self.model.casefold() == "lumine2"
        if self.lumine:
            self.key = ""  # Never forward another provider's credentials.
        found = re.search(r"\bwrkspc_\w+", self.key)           # 整個組織共用的 Claude 金鑰還要說是哪個工作區，接在金鑰後面填
        self.space = found.group() if found else ""
        self.key = self.key.replace(self.space, "").strip() if found else self.key
        self.on, self.left, self._send = on, limit, send or self._http
        self.used, self.tokens = 0, [0, 0]      # 問了幾次、送出與收到多少 token

    @property
    def ready(self):
        return bool(self.on and (self.url if self.lumine else self.key) and self.model and self.left > 0)

    # ---- 連線 ----

    @staticmethod
    def _http(url, headers, body):
        request = urllib.request.Request(url, json.dumps(body).encode("utf-8"), {"content-type": "application/json", **headers})
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:             # 對方會把原因寫在內容裡
            text = ""
            try:
                raw = error.read(4000).decode("utf-8", "replace")
                text = raw
                found = json.loads(raw)
                found = found[0] if isinstance(found, list) and found else found
                inner = found.get("error", found) if isinstance(found, dict) else {}
                text = str(inner.get("message") if isinstance(inner, dict) else inner) or raw
            except (OSError, ValueError, AttributeError):
                pass
            raise Refused(error.code, re.sub(r"\s+", " ", text).strip()[:300]) from None

    def test(self):
        """存好金鑰之後試一次：送一張很小的圖。可以用回傳空字串，不行回傳原因。"""
        try:
            if self.lumine:
                from .lumine import Server
                Server(self.url).health()
                return ""
            self.ask("這是連線測試，回覆 OK 就好。", base64.b64decode(DOT), "回覆 OK。")
            return ""
        except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError, TypeError) as error:
            return reason(error)[0]

    def ask(self, text, picture, rules):
        """送一張 PNG 和一段話，回傳 AI 的文字。"""
        if self.lumine:
            raise ValueError("Lumine 2 只接受遊戲動作請求")
        data = base64.b64encode(picture).decode("ascii")
        self.left -= 1
        self.used += 1
        if not self.url or "anthropic.com" in self.url:
            body = {"model": self.model, "max_tokens": 3000, "system": rules, "messages": [{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}},
                {"type": "text", "text": text}]}]}
            head = {"authorization": "Bearer " + self.key, "anthropic-version": "2026-10-21"}
            if self.space:
                head["anthropic-workspace-id"] = self.space
            reply = self._send(self.url or CLAUDE, head, body)
            self._count(reply.get("usage"), "input_tokens", "output_tokens")
            return "".join(part.get("text", "") for part in reply.get("content", ()) if part.get("type") == "text")
        # 其他家：OpenAI 相容的介面
        body = {"model": self.model, "messages": [{"role": "system", "content": rules}, {"role": "user", "content": [
            {"type": "text", "text": text}, {"type": "image_url", "image_url": {"url": "data:image/png;base64," + data}}]}]}
        reply = self._send(self.url + "/chat/completions", {"authorization": "Bearer " + self.key}, body)
        self._count(reply.get("usage"), "prompt_tokens", "completion_tokens")
        return reply["choices"][0]["message"]["content"] or ""

    def _count(self, usage, sent, got):
        if isinstance(usage, dict):
            self.tokens[0] += int(usage.get(sent) or 0)
            self.tokens[1] += int(usage.get(got) or 0)

    # ---- 一次求助 ----

    @staticmethod
    def shrink(width, height, most=1120):
        """縮到不會再被 AI 那邊縮放的大小，座標才對得上。"""
        ratio = min(1.0, most / width)
        w, h = round(width * ratio), round(height * ratio)
        while math.ceil(w / 28) * math.ceil(h / 28) > 1500:
            w, h = int(w * .97), int(h * .97)
        return w, h

    def solve(self, body, respond, goal, done, steps=28, hint=""):
        """讓 AI 一步一步操作，直到 done(view) 成立。做不到回傳 False。hint：程式為什麼停在這裡、可以試什麼。"""
        from .agent import Agent
        from . import offline
        run, agent = body.run, Agent(body, self)
        agent.start(goal, goal, (hint or "這是任務裡的機關或解謎。") + "任務往前之後，左上角的目標會改變、出現對話或進入戰鬥，那時程式會自己接手。")
        run.say("請 AI 看看怎麼做")
        for _ in range(steps):
            view = body.look()
            if done(view):
                run.say("AI 解開了")
                return True
            # 一般尋路求助途中剛進入機關，也不能把盤面送到外部。
            mode = offline.identify(view.title() if view.map is None else "", goal)
            if mode:
                return offline.solve(body, view, mode, done, hint)
            # 戰鬥、劇情這些本來就會的不用問 AI
            if respond.step(view) not in (None, "page", "unknown"):
                continue
            if not self.ready:
                run.say("這次的 AI 使用次數用完了")
                return False
            end = agent.turn(view)
            if end == "player":
                run.say("AI 覺得要你來：" + agent.why)
            if end:
                break
        return bool(done(body.look()))

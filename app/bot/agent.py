"""AI 代打：程式自己不會的畫面（活動小遊戲、沒看過的頁面），一步一步請看得懂圖的 AI 決定。

和 ai.py 的差別是它會一直記得自己在做什麼：畫面上的字有編號可以直接點，每一步做完有沒有效果會告訴 AI，
AI 也能寫筆記，下次再玩同一個活動接著用。戰鬥、對話、走去任務標記這些程式會的不用問它，省錢也比較準。
"""
import json
import math
import re
import urllib.error
import time

import numpy as np

from . import words as W
from .ai import reason
from .event_steps import unavailable
from .ocr import resize
from .run import png
from .words import fold, near

RULES = """你在幫玩家操作手機或電腦上的《崩壞：星穹鐵道》。每次會給你：一張遊戲截圖、畫面上讀到的字（有編號和位置）、目標、玩法提示、你之前寫的筆記、最近做過的事和結果。
看圖決定接下來怎麼做，只回覆一個 JSON 物件，不要有其他文字：
{"see": "一句話說現在是什麼畫面", "do": [一到五個動作], "memo": "筆記（會整份取代舊的，最多 300 字，格式見下面）"}

動作照順序執行，會換頁的動作放最後：
{"a": "tap", "id": 12}            點第 12 號文字
{"a": "tap", "x": 100, "y": 200}   點圖上的位置（像素，左上角是 0, 0）
{"a": "hold", "x": 1, "y": 2, "s": 1.5}  按住幾秒
{"a": "drag", "x": 1, "y": 2, "x2": 3, "y2": 4, "s": 0.6}  拖曳；捲動清單也用這個
{"a": "back"}                      關掉這一頁
{"a": "walk", "angle": 0, "s": 2}  推搖桿走路，angle 相對鏡頭：0 往前、90 往右、180 往後、-90 往左，最多 4 秒
{"a": "turn", "angle": 45}         轉鏡頭，正的往右
{"a": "attack"}                    普通攻擊（打破東西、先手開戰）
{"a": "wait", "s": 2}              等幾秒
{"a": "done", "why": "…"}          目標完成了，或這裡已經沒有能拿的獎勵
{"a": "player", "why": "…"}        你判斷做不到，要請玩家自己來

規則：
- 目標是拿到星瓊：先完成劇情，再過還沒過的關卡或任務，有「領取」就領。已經拿過的不用重打。
- 一般的回合制戰鬥會自動打完，對話也會自動往下；你只要把戰鬥或對話叫出來。看到戰鬥已經在自動打就回 wait。編隊頁優先用試用角色或「快速編隊」。
- 不可以抽卡、抽獎、購買、分解、兌換、重擲、下注、支持選手或消耗資源（含活動代幣、材料、基金和票券）。不可以同意條款、改設定、加好友、填問卷或退出遊戲。
- 結果寫「畫面沒變」代表那個動作沒有用，換別的方法，不要一直重複。
- 卡住時先找畫面上的「規則說明」看玩法，把重點寫進筆記。
- 筆記固定寫四行：「做完的：…」「試過沒用的：…」「接下來：…」「位置和資源：…」，沒有就寫「無」。有新發現、做完一個小目標，或被提醒舊紀錄快看不到時才寫；沒有要改就不要帶 memo。"""


SHOWN = 10                # 每次給 AI 看最近幾筆做過的事

FADING = "提醒：最早的紀錄再一兩步就看不到了。這次請更新筆記，把做完的、試過沒用的、接下來要做的寫進去。"
MEMO = ("做完的：", "試過沒用的：", "接下來：", "位置和資源：")      # 筆記固定的四行（RULES 裡寫給 AI 看的也是這四個）
ASKED, ROOM = 300, 400    # 請 AI 寫在幾個字以內；超過幾個字整份不收。多留一點，稍微超過不用重寫；不用切的，切了最後幾行會不見
LACKING = "提醒：存著的筆記不合格式（{}）。這次請照四行的格式重寫整份筆記。"
REFUSED = ("提醒：你上次寫的筆記沒有存，因為{}。這次請重寫整份筆記：四個標題各佔一行、各寫一次，冒號後面要有內容（沒有就寫「無」），"
           f"全部不超過 {ASKED} 字。")
KEPT = .6                 # 這麼多的字還在原來的位置，就是同一頁。真畫面同一頁的中位數是 96%，換頁後是 21%
LIVELY = .015             # 沒有人碰，畫面就變了這麼多：這一頁本來就一直在動


def expired(view, limit):
    stamp = getattr(view, "captured_at", None)
    return isinstance(stamp, (int, float)) and time.monotonic() - stamp > limit


class _Recheck(Exception):
    """後續動作依賴這一步，交回外層看新畫面。"""


class _Page:
    """AI 看到的那一頁。它想的時候、上一步之後，畫面可能換掉或跳出視窗，每一步動手前要再核對一次。

    活動頁的背景一直在動：真畫面隔 1.5 秒有兩成的像素不一樣，認出來的字也常差一兩個。整張圖和全部的字都要一樣的話，
    永遠都算「變了」，AI 每次都白問。所以先看字還在不在原來的位置；本來就靜止的頁面才另外比像素。"""

    def __init__(self, view):
        self.view = view
        self.words = [t for t in view.texts if len(fold(t.text)) >= 2 and not fold(t.text).isdigit()]      # 倒數和分數本來就會變
        self.sample = view.image[::6, ::6].astype(np.int16)
        self.lively = None        # 第一次核對時還沒有動手，那時候的變化都是它自己在動
        self.motion = 0.0         # 自己在動的比例（和 Agent._judge 用同樣的算法）
        self.last_tap = None

    def _still(self, text, current):
        """原來的字現在在哪裡；不在原來的位置就是 None。"""
        margin, key = 16 * current.layout.unit, fold(text.text)
        near_by = [t for t in current.texts if abs(t.x - text.x) <= margin and abs(t.y - text.y) <= margin]
        best = max(near_by, key=lambda t: near(fold(t.text), key), default=None)
        return best if best and near(fold(best.text), key) >= .7 else None

    def kept(self, current):
        """原來的字有多少還在原來的位置。"""
        return sum(self._still(t, current) is not None for t in self.words) / len(self.words) if self.words else 1.0

    def fresh(self, current):
        """原來沒有的字。"""
        margin = 16 * current.layout.unit
        return [t for t in current.texts if len(fold(t.text)) >= 2 and not any(
            abs(t.x - o.x) <= margin and abs(t.y - o.y) <= margin and near(fold(o.text), fold(t.text)) >= .5 for o in self.view.texts)]

    def check(self, current, pointing=True):
        """還是同一頁就記下它自己在動的地方，換頁了就不要照原來的想法做。pointing：要按畫面上的某個位置，不是走路或轉鏡頭。"""
        view, changed = self.view, "畫面已變，先重新確認"
        if current.dark or current.dim != view.dim or current.image.shape != view.image.shape:
            raise _Recheck(changed)
        delta = np.abs(self.sample - current.image[::6, ::6]).max(2) >= 32
        for box in (view.cover, current.cover):         # 自己的浮窗伸縮和移動不算
            if box is not None:
                x1, y1, x2, y2 = (int(v // 6) for v in box)
                delta[max(0, y1-1):y2+2, max(0, x1-1):x2+2] = False
        if self.words:
            if self.kept(current) < KEPT:
                raise _Recheck(changed)
        elif delta.mean() >= .35:                       # 沒有字的小遊戲只能看圖：動畫大約兩成，換頁會變掉大半
            raise _Recheck(changed)
        if any(W.CONFIRM.match(fold(t.text)) or W.CANCEL.match(fold(t.text)) or "是否" in fold(t.text) for t in self.fresh(current)):
            raise _Recheck("跳出新的視窗，先重新確認")
        if self.lively is None:
            self.lively = bool(delta.mean() >= LIVELY)
            self.motion = Agent.moved(view, current)
        elif pointing and not self.lively:
            # 點完一格它會變色。只有變化完全在上一格內，才照原來的想法點下一格
            if self.last_tap is not None:
                x, y = (round(v / 6) for v in self.last_tap)
                radius = round(80 * view.layout.unit / 6)
                delta[max(0, y-radius):y+radius+1, max(0, x-radius):x+radius+1] = False
            if delta.mean() >= LIVELY:
                raise _Recheck(changed)
        self.last_tap = None

    def target(self, current, x, y, text=None):
        """要按的地方還是不是原來的東西。回傳現在的位置。"""
        if text is not None:
            now = self._still(text, current)
            if now is None:
                raise _Recheck("要按的字不見了，先重新確認")
            x, y = now.x, now.y
        x0, y0 = round(x), round(y)
        region = np.s_[max(0, y0-30):y0+31:3, max(0, x0-60):x0+61:3]
        # 少數小遊戲只有目標本身很亮。整頁都暗時，仍要看得到目標才能按。
        if current.dim and (current.image[region].max(2) >= 180).mean() < .15:
            raise _Recheck("畫面太暗，先等目標出現")
        if self.lively:
            u = current.layout.unit
            moved = text is None and any(abs(t.x - x) < 70 * u and abs(t.y - y) < 35 * u for t in self.fresh(current))
        else:
            diff = np.abs(self.view.image[region].astype(np.int16) - current.image[region])
            moved = (diff.max(2) >= 32).mean() >= .09
        if moved:
            raise _Recheck("要按的位置已變，先重新確認")
        return x, y


class Agent:
    def __init__(self, body, helper, notes=None):
        self.body, self.run, self.helper = body, body.run, helper
        self.notes = notes if notes is not None else {}    # 每個活動的筆記，會存檔
        self.start("", "")

    @property
    def ready(self):
        return bool(self.helper and self.helper.ready)

    def start(self, title, goal, hint=""):
        """換一個目標。title 是筆記的名字（同一個活動下次接著用）。"""
        self.title, self.goal, self.hint = title, goal, hint
        self.lumine_server = None
        self.cursor = None
        self.past = []              # 最近做過的事和結果
        self.noted = 0              # 筆記寫到第幾筆紀錄為止。只給 AI 看最近 SHOWN 筆，更早的沒寫進筆記就忘了
        self.refused = []           # 上次寫的筆記為什麼沒有存（不合格式）。合格的一份寫進來之前每次都提醒
        self.before = self.page = None      # 上一步之前的畫面（縮小），用來看動作有沒有效果
        self.dull = self.bad = self.turns = self.blocked = 0
        self.why = ""

    @staticmethod
    def lacking(note):

        if not note:
            return []
        found = [f"超過 {ROOM} 個字"] if len(note) > ROOM else []
        rows = [row.strip() for row in note.splitlines() if row.strip()]
        for label in MEMO:
            at = [k for k, row in enumerate(rows) if row.startswith(label)]
            if not at:
                found.append(f"「{label}」沒有自己一行" if label in note else f"少了「{label}」")
            elif len(at) > 1 or note.count(label) > 1:
                found.append(f"「{label}」寫了不只一次")
            else:
                more = []
                for row in rows[at[0] + 1:]:                 # 接著寫的幾行，到下一個標題為止
                    if row.startswith(MEMO):
                        break
                    more.append(row)
                if not (rows[at[0]][len(label):].strip() or more):
                    found.append(f"「{label}」後面是空的")
        return found

    # ---- 一步 ----

    def turn(self, view):
        """看一次、做幾個動作。回傳 done、player、tired（一直沒效果或連不上），其他是 None。"""
        from . import offline
        self._judge(view)
        # 活動代打中也可能打開相同機關，辨認到之後禁止走外部看圖。
        title = view.title() if view.map is None else ""
        mode = offline.identify(title)
        if mode:
            def left(v):
                return v.map is not None or v.fighting or v.more
            if offline.solve(self.body, view, mode, left, self.hint, goal=self.goal):
                self.before = None
                return None
            self.why = "本機無法確認機關盤面，已停止"
            return "player"
        if isinstance(title, str) and any(t in title for t in ("引航罗盘", "磁流解阀", "磁流解阈")):
            self.why = "這個機關請使用任務模式的本機解謎"
            return "player"
        if self.dull >= 7:
            self.why = "AI 試了好幾種方法都沒有反應"
            return "tired"
        if self.blocked >= 4:         # 每問一次都要花玩家的錢，一直輪不到動手就不要再問
            self.why, self.blocked = "AI 想好的時候，畫面每次都已經變了", 0
            return "tired"
        if getattr(self.helper, "lumine", False) is True:
            return self._lumine(view)
        w, h = self.helper.shrink(view.w, view.h)
        k = view.w / w
        texts = [t for t in view.texts if fold(t.text)][:90]
        listing = "\n".join(f"{i} 「{t.text[:28]}」 ({round(t.x / k)}, {round(t.y / k)})" for i, t in enumerate(texts, 1)) or "（沒有字）"
        missing = self.lacking(self.notes.get(self.title) or "")
        parts = [f"目標：{self.goal}", f"玩法提示：{self.hint}" if self.hint else "", f"你的筆記：{self.notes.get(self.title) or '（還沒有）'}",
                 "最近做過的事：\n" + ("\n".join(self.past[-SHOWN:]) or "（剛開始）"),
                 FADING if len(self.past) - self.noted >= SHOWN - 1 else "",
                 REFUSED.format("、".join(self.refused)) if self.refused else LACKING.format("、".join(missing)) if missing else "",
                 f"圖片大小：{w}x{h}\n畫面上的字：\n{listing}"]
        try:
            answer = self.helper.ask("\n\n".join(p for p in parts if p), png(resize(view.image, w, h), rough=True), RULES)
        except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError, TypeError) as error:
            return self._failed(error)
        if expired(view, 20):
            self.blocked += 1
            self.run.say("AI 回覆已逾時，重新觀察")
            return None
        plan = self.parse(answer)
        self.turns += 1
        if plan is None:
            self.bad += 1
            self.past.append("- （上次的回覆不是規定的 JSON，請照格式）")
            self.why = "AI 的回覆看不懂"
            return "tired" if self.bad >= 4 else None
        self.bad = 0
        memo = str(plan.get("memo") or "").strip()
        if memo:
            wrong = self.lacking(memo)
            if wrong:                                 # 不合格式的不存，也不切一半來存：上一份合格的筆記留著，下次說明原因請它重寫
                self.refused = wrong
            else:                                     # 合格的才算把舊紀錄摘要過了
                self.notes[self.title], self.noted, self.refused = memo, len(self.past), []
        self.run.say("AI：" + str(plan.get("see") or "看畫面")[:40])
        self.before = self._small(view)
        self.page = page = _Page(view)
        done, acted = [], False
        for move in plan["do"][:5]:
            if not isinstance(move, dict):
                break
            action = str(move.get("a") or move.get("action") or "")
            if action in ("done", "player"):
                self.why = str(move.get("why") or move.get("note") or "")[:80]
                return action
            try:
                current = view
                if action != "wait":
                    # 回答送達前、上一個動作之後，畫面都可能已換頁或跳出確認。
                    current = self.body.look()
                    if expired(view, 20) or expired(current, 2):
                        raise _Recheck("操作前畫面已過期")
                    page.check(current, action in ("tap", "hold", "drag"))
                    if current.dim and action != "tap":
                        raise _Recheck("畫面太暗，先重新確認")
                done.append(self._act(current, move, action, texts, k, page))
                acted = True
            except _Recheck as stop:
                done.append(str(stop))
                break
            self.body.sleep(.35)
        self.past.append("- " + "；".join(done) if done else "- （沒有動作）")
        self.blocked = 0 if acted else self.blocked + 1
        if not acted:
            self.before = None        # 什麼都沒做，畫面變了也不是這一步的結果
        self.body.sleep(.7)
        return None

    def _lumine(self, view):
        from .lumine import Server, decode, drive

        def sensitive(frame):
            whole = frame.joined()
            return (W.payment(frame.texts) or W.consent(whole, "") or W.unsafe_confirmation(whole)
                    or W.event_cost(whole, frame.texts) or W.deal(whole) or W.asks(whole)
                    or any(word in whole for word in ("密码", "验证码", "登录", "登入", "同意", "充值")))

        body, hands = self.body, self.body.hands
        body.run.check()
        if not self.ready or not hands.front() or view.dark or view.dim or sensitive(view):
            self.why = "畫面需要玩家確認或未就緒，未傳送給 Lumine 2"
            return "player"
        page = _Page(view)
        pauses = body.pauses
        world = view.map is not None
        try:
            if self.lumine_server is None:
                server = Server(self.helper.url)
                context = getattr(self.helper, "roster_hint", "")
                server.start(self.goal, self.hint + context if isinstance(context,str) and context else self.hint)
                self.lumine_server = server
                self.run.say("Lumine 2 已連線，開始處理目前目標")
            image = view.image
            if world:
                self.cursor = None
            else:
                x, y = self.cursor or (view.w // 2, view.h // 2)
                image = image.copy()
                image[y-5:y+6, x-1:x+2] = (255, 0, 255)
                image[y-1:y+2, x-5:x+6] = (255, 0, 255)
            body.run.check()
            self.helper.left -= 1
            self.helper.used += 1
            self.turns += 1
            started = time.monotonic()
            if expired(view, 2):
                raise _Recheck("畫面已過期，重新擷取")
            dx, dy, keys = decode(self.lumine_server.predict(image))
            self.run.trace("推理毫秒", self.turns, round((time.monotonic() - started) * 1000))
            body.run.check()
            current = body.look()
            page.check(current, not world)
            if (body.pauses != pauses or not hands.front() or (current.map is not None) != world
                    or sensitive(current)):
                raise _Recheck("操作前畫面或焦點改變")
            if expired(view, 2) or expired(current, 1):
                raise _Recheck("模型回應超時，放棄舊動作")
            held = set.union(*keys)
            body.run.check()
            if "lb" in held:
                if world or not self.cursor:
                    raise _Recheck("未定位介面游標，略過點擊")
                note = self._act(current, {"x": x, "y": y}, "tap", [], 1, page)
                self.cursor = None
            elif held & {"esc", "escape"}:
                note = self._act(current, {}, "back", [], 1, page)
                self.cursor = None
            elif world:
                if dy and not dx and not held:
                    raise _Recheck("不支援垂直轉向")
                drive(body, keys, dx)
                note = f"移動 {''.join(sorted(held))}，水平位移 {dx}"
            elif held:
                raise _Recheck("介面上不執行移動鍵")
            else:
                scale = max(1, view.w / 1280, view.h / 720)
                x, y = round(x + dx * scale), round(y + dy * scale)
                if not (6 <= x < view.w - 6 and 6 <= y < view.h - 6):
                    raise _Recheck("游標超出遊戲")
                self.cursor = (x, y)
                note = f"游標 {x}, {y}"
        except _Recheck as error:
            self.cursor = None
            self.blocked += 1
            self.run.say(str(error))
            return None
        except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
            self.lumine_server = self.cursor = None
            self.bad += 1
            self.why = f"Lumine 2 連線或動作無效（{type(error).__name__}），未繼續操作"
            self.run.say(self.why)
            return "tired" if self.bad >= 3 else None
        self.bad = self.blocked = 0
        self.before, self.page = self._small(view), page
        self.past.append("- " + note)
        self.run.trace("Lumine 2", self.turns, note)
        return None

    def _failed(self, error):
        self.bad += 1
        self.why, useless = reason(error)
        if self.helper.key:
            self.why = self.why.replace(self.helper.key, "…")
        self.run.say(self.why)
        self.run.trace("AI 錯誤", getattr(error, "code", ""), (getattr(error, "text", "") or str(error)).replace(self.helper.key or "\0", "…")[:200])
        if self.bad >= 3 or useless:
            self.helper.on = False            # 再試也沒用，這次執行就不再問了
            return "tired"
        self.body.sleep(6)
        return None

    @staticmethod
    def parse(text):
        """從回覆裡挑出第一個有 do 的 JSON 物件；舊格式的單一動作也收。"""
        for start in (m.start() for m in re.finditer(r"\{", text or "")):
            try:
                value, _ = json.JSONDecoder().raw_decode(text[start:])
            except ValueError:
                continue
            if not isinstance(value, dict):
                continue
            if isinstance(value.get("do"), dict):
                value["do"] = [value["do"]]
            if isinstance(value.get("do"), list) and value["do"]:
                return value
            if isinstance(value.get("a"), str) or isinstance(value.get("action"), str):
                return {"do": [value]}
        return None

    # ---- 有沒有效果 ----

    @staticmethod
    def _small(view):
        return view.image[::24, ::24].astype(np.int16)

    @classmethod
    def moved(cls, before, after):
        """兩張畫面差多少，0 到 1。"""
        a, b = (v if isinstance(v, np.ndarray) else cls._small(v) for v in (before, after))
        return 1.0 if a.shape != b.shape else float((np.abs(a - b).max(2) > 24).mean())

    def _judge(self, view):
        if self.before is None or not self.past:
            return
        # 背景自己在動的頁面每次都會變（真畫面兩成多，每次差不多），要比平常變得更多、或字不一樣了，才算動作有用。
        # 停在同一頁時，真畫面認出來的字九成以上的時候只差三個以內
        page, motion = self.page, self.page.motion
        moved = self.moved(self.before, view) > .012 + 1.3 * motion or motion > .012 and (page.kept(view) < .8 or len(page.fresh(view)) >= 4)
        self.past[-1] += " → " + ("畫面變了" if moved else "畫面沒變")
        self.dull = 0 if moved else self.dull + 1
        self.before = None

    # ---- 動作 ----

    def _act(self, view, move, action, texts, k, page):
        body, hands = self.body, self.body.hands

        def number(name, low, high, default=0.0):
            try:
                value = move.get(name, move.get("seconds") if name == "s" else None)
                return min(high, max(low, float(value or default)))
            except (TypeError, ValueError, OverflowError):
                return default

        x, y, label, text = number("x", 0, 1e5) * k, number("y", 0, 1e5) * k, "", None
        if "id" in move and action in ("tap", "hold"):
            index = move["id"]
            if isinstance(index, str) and re.fullmatch(r"[1-9][0-9]?", index):
                index = int(index)
            if type(index) is not int or not 1 <= index <= len(texts):
                raise _Recheck("沒有這個編號")
            text = texts[index - 1]
            x, y, label = text.x, text.y, text.text
        spot = f"「{label[:14]}」" if label else f"({round(x / k)}, {round(y / k)})"
        if action in ("tap", "hold", "drag"):
            points = [(x, y)]
            if action == "drag":
                x2, y2 = number("x2", 0, 1e5) * k, number("y2", 0, 1e5) * k
                points.append((x2, y2))
            if any(not (2 < px < view.w - 2 and 2 < py < view.h - 2) for px, py in points):
                raise _Recheck("位置超出畫面，沒有執行")
            points = [page.target(view, px, py, text) for px, py in points]
            x, y = points[0]
            whole = view.joined()
            if W.consent(whole, fold(label)):
                raise _Recheck("需要玩家決定，沒有執行")
            # 說明裡提到「使用道具」「花費金幣」的頁面很多，有在問你要不要的才算；要按的那顆鈕另外看
            if (W.unsafe_confirmation(whole) or W.event_cost(whole, view.texts)) and (W.asks(whole) or body.button(view, W.CONFIRM)) or W.deal(whole) and W.asks(whole):
                cancel = body.button(view, W.CANCEL)
                if cancel and fold(cancel.text) in W.CANCEL.labels and body.tap(cancel):
                    raise _Recheck("可能花費資源，已經改按取消")
                raise _Recheck("可能花費資源，沒有執行")
            if any(self.costly(view, px, py) for px, py in points):
                raise _Recheck("可能要花費資源或由玩家決定，沒有執行")
            u = view.layout.unit
            if any(t.x1 - 8 * u <= x <= t.x2 + 8 * u and abs(t.y - y) <= 18 * u
                   and unavailable(view, t) for t in view.texts):
                raise _Recheck("這一列已完成或尚未開放，沒有執行")
            if action == "drag":
                if not body.drag(x, y, x2, y2, number("s", .2, 3, .6)):
                    raise _Recheck("拖曳中斷")
                return f"拖 {spot} 到 ({round(x2 / k)}, {round(y2 / k)})"
            if action == "hold":
                if not body.drag(x, y, x + 1, y, number("s", .3, 4, 1.2), hold=False):
                    raise _Recheck("長按中斷")
                return f"按住 {spot}"
            if not body.tap((x, y)):
                raise _Recheck("點按中斷")
            page.last_tap = x, y
            return f"點 {spot}"
        if action == "back":
            body.back(view)
            return "關掉這一頁"
        if action == "walk":
            seconds = number("s", .2, 4, 1)
            hands.stick(number("angle", -360, 360), run=seconds > .7)
            try:
                body.sleep(seconds)
            finally:
                hands.release()
            return f"走 {round(number('angle', -360, 360))} 度 {seconds:.1f} 秒"
        if action == "turn":
            hands.turn(number("angle", -170, 170))
            return f"轉鏡頭 {round(number('angle', -170, 170))} 度"
        if action == "attack":
            hands.press("attack")
            return "攻擊"
        if action == "wait":
            body.sleep(number("s", .5, 10, 2))
            return "等一下"
        raise _Recheck(f"不認得的動作 {action[:12]}")

    @staticmethod
    def costly(view, x, y):
        """要點的是不是「花錢」的按鈕：按鈕本身就是儲值、抽卡，或畫面在問要不要花掉星瓊這類東西而且點的是確認。"""
        if W.payment(view.texts):
            return True
        u = view.layout.unit
        near = [t for t in view.texts if math.hypot(t.x - x, t.y - y) < 70 * u or t.x1 - 30 * u < x < t.x2 + 30 * u and abs(t.y - y) < 26 * u]
        if any(W.MONEY.match(fold(t.text)) or W.event_cost(fold(t.text))
               or fold(t.text) in ("同意", "购买", "兑换", "支付", "消耗", "重掷", "销毁", "卸下") for t in near):
            return True
        return bool(near and W.spends("".join(fold(t.text) for t in view.texts)) and any(W.CONFIRM.match(fold(t.text)) or "购买" in fold(t.text) or "兑换" in fold(t.text) for t in near))

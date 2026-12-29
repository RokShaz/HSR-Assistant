"""強化角色：升級、晉階、光錐、行跡、智慧裝配遺器、強化遺器。

只按遊戲裡看得到的按鈕，素材不夠就停在能到的地方；會花掉星瓊或分解東西的彈窗一律取消。
"""
import re

import numpy as np

from . import clock
from . import words as W
from .body import Stuck
from .respond import Responder
from .ocr import Text
from .strip import TABS, Away, Strip, named, same
from .words import count, fold

LEVEL = re.compile(r"(?:lv\.?|等级|等級)?(\d{1,3})(?:/(\d{2}))?$")
PIECE = re.compile(r"^\+?(\d{1,2})$")


class Moved(Exception):
    """這一步做到一半有人碰過螢幕：畫面上可能已經是別的角色，要回去確認。"""


class Grow:
    def __init__(self, body, helper=None, options=None, who=None):
        self.body, self.run, self.helper, self.who = body, body.run, helper, who
        self.options = {"level": True, "cone": True, "trace": True, "relic": True, "enhance": False, "basic": 5, "other": 8,
                        **(options or {})}
        self.respond = Responder(body)
        self.strip = Strip(body)
        self.result, self.mark = [], 0

    # ---- 進角色頁、找人 ----

    def open(self):
        if not self.respond.home():
            raise Stuck("回不到大世界，沒辦法打開角色頁")
        self.body.hands.open("character")
        found = self.body.until(lambda v: v if self._tab(v, W.TAB_TRACE) or self._tab(v, W.TAB_RELIC) else None, 8)
        if not found:
            raise Stuck("打不開角色頁")
        self._fit(found)
        self.body.sleep(.6)

    @staticmethod
    def _column(view):
        """左邊那排分頁裡看得懂的字：[(第幾個, 文字)]。六個名稱用到的字都不重複，所以認對其中一個字就知道是哪一個。"""
        found = []
        for text in view.texts:
            key = fold(text.text)
            if text.x < view.w * .42 and text.y > 70 and len(key) <= 3:
                found += [(number, text) for number, words in enumerate(TABS) if any(c in fold(words.labels[0]) for c in key)]
        return found

    def _fit(self, view):
        """分頁的字都在固定的位置、間隔也固定，拿來核對左右留白和介面大小：登入畫面可能會量錯，這裡改回來。"""
        lay, best = view.layout, (2, None)
        if lay.name != "touch":
            return
        found = self._column(view)
        for m, a in found:
            for n, b in found:
                zoom = (b.y - a.y) / (n - m) / 78 if n > m else 0
                if not .7 < zoom < 1.3:
                    continue
                fit = {k: t for k, t in found if abs(t.y - (110 + 78 * k) * zoom) < 8 and abs(t.x - a.x) < 25}
                if m in fit and n in fit and len(fit) > best[0]:
                    whole = [t.x for k, t in fit.items() if TABS[k].match(fold(t.text))]          # 少認一個字的話中心會偏，有完整的就只用完整的
                    best = len(fit), (zoom, float(np.median(whole or [t.x for t in fit.values()])))
        if best[1] is None:                 # 認得的不到三個，沒把握就不動
            return
        zoom, x = best[1]
        zoom = 1.0 if abs(zoom - 1) < .03 else zoom
        old = round(lay.left), round(lay.zoom, 2)
        if lay.fix(x - 202 * zoom, zoom):
            self.run.trace("校正", old, (round(lay.left), round(lay.zoom, 2)))

    def _tab(self, view, words):
        """左邊的分頁（詳情、光錐、行跡、遺器）。"""
        hits = [t for t in view.texts if t.x < view.w * .42 and t.y > 70 * view.layout.unit and words.match(fold(t.text))]
        lay = view.layout
        if hits or lay.name != "touch" or words not in TABS:
            return min(hits, key=lambda t: t.x) if hits else None
        # 字認錯了（「光錐」旁邊有紅色驚嘆號的時候特別容易）：分頁的位置固定，另外有兩個以上在對的地方就照位置點
        x, u = lay._x("L", 202), lay.unit
        if len({n for n, t in self._column(view) if abs(t.y - (110 + 78 * n) * lay.zoom) < 12 * u and abs(t.x - x) < 30 * u}) < 2:
            return None
        y = (110 + 78 * TABS.index(words)) * lay.zoom
        return Text(words.labels[0], x - 22 * u, y - 12 * u, x + 22 * u, y + 12 * u)

    def tab(self, words, must=True):
        for attempt in range(8 if must else 1):
            view = self.body.look()
            found = self._tab(view, words)
            if found:
                self._fit(view)
                self.body.tap(found)
                self.body.sleep(.7)
                return self.body.still(1.6)
            if attempt == 3:              # 換頁動畫不會這麼久：人已經不在角色頁了，重新打開
                self.open()
            elif must:
                self.body.sleep(.4)
        if must:
            raise Stuck("角色頁找不到分頁：" + words.labels[0])
        return None

    def back_to(self, words):
        """回到角色頁的某個分頁；不在角色頁就從大世界重新打開。"""
        if not self._tab(self.body.look(), words):
            self.open()
        self.tab(words)

    def select(self, names):
        """在頭像列裡找人。names 是這個角色可能的寫法。走過的頭像會記住是誰，下次直接去點。"""
        want, strip = [fold(n) for n in names if n], self.strip

        def hit(view):
            name = self._called(view)
            return any(same(n, name) for n in want)
        if hit(self.body.look()):
            return True
        spots = {n for n, name in strip.names.items() if any(same(w, name) for w in want)}
        if spots:
            strip.begin()
            if self._visit(hit, spots):
                return True
        walked = bool(strip.names)
        strip.begin()
        strip.done = set(strip.names)                       # 先找還沒看過的
        if self._visit(hit):
            return True
        if walked:                                          # 升級之後清單的排列可能變了，記的位置不準：從頭找一遍
            strip.forget()
            return self._visit(hit)
        return False

    def _called(self, view):
        """畫面上這個人叫什麼。有字認錯的話照攻略資料改回正確的寫法；開拓者和資料裡沒有的新角色照畫面上的。"""
        path, name = named(view)
        cid, score = self.who.match(path, name) if self.who else (None, 0)
        return next(iter(self.who.names(cid)), name) if score >= .7 and not cid.startswith("80") else name

    def _visit(self, hit, spots=None):
        """一個一個點過去，點到要找的人就停。"""
        strip = self.strip
        for attempt in range(4):
            try:
                for view in strip.people(only=spots):
                    for _ in range(5):                      # 名字會慢半拍才換過來
                        now = named(view)
                        if now[0] is not None and now != strip.before:
                            break
                        view = self.body.look(.35)
                    strip.met(self._called(view))
                    if hit(view):
                        self.body.sleep(.4)                 # 養錯人就收不回來了，所以再看一眼才算
                        if hit(self.body.look()) and strip.steady(self.body.view):
                            return True
                        strip.redo()
                return False
            except Away:
                self.run.say("角色頁被關掉或切走了，重新打開")
                if attempt:
                    strip.forget()
                    spots = None
                    strip.blind = strip.blind or attempt >= 2
                self.back_to(W.TAB_INFO)
        return False

    # ---- 一個角色 ----

    def character(self, names, label=None):
        label = label or names[0]
        if not self.select(names):
            self.run.say(f"角色頁裡找不到{label}，先跳過")
            return False
        did = []
        steps = (("level", "等級", self._level), ("cone", "光錐", self._cone), ("trace", "行跡", self._trace),
                 ("relic", "遺器", self._relic), ("enhance", "遺器強化", self._enhance))
        for key, title, work in steps:
            if not self.options[key]:
                continue
            for again in range(5):
                if not self.select(names):              # 中間玩家可能點了別人：點回來再繼續
                    outcome = "找不到人，沒有做"
                    break
                self.mark = self.body.pauses
                if not again:
                    self.run.say(f"{label}：{title}")
                try:
                    outcome = work()
                    break
                except Moved:
                    outcome = "一直有人在操作，先跳過"
                    self._back_to_tabs()
                except Stuck as problem:
                    outcome = str(problem)
                    self._back_to_tabs()
                    break
            if again and "有提升" not in outcome and "升了" not in outcome:
                outcome += "（中途重來過）"                 # 前一次可能已經升了一些，之後會重讀這一位
            did.append(f"{title} {outcome}")
        self.result.append((label, did))
        self.run.say(f"{label} 好了：" + "、".join(did))
        return True

    def _press(self, spot, dx=0, dy=0):
        """會用掉素材的按鈕。確認是誰之後又有人碰過螢幕的話不按，先回去確認還是同一個人。"""
        if self.body.pauses != self.mark or not self.body.tap(spot, dx, dy, strict=True) and self.body.pauses != self.mark:
            raise Moved

    def _back_to_tabs(self):
        for _ in range(5):
            view = self.body.look()
            if self._tab(view, W.TAB_TRACE):
                return view
            if self.respond.step(view) in ("page", "unknown", None):
                self.body.back(view)
            self.body.sleep(.9)
        self.open()
        return self.body.look()

    # ---- 升級（角色與光錐共用） ----

    def _primary(self, view):
        """畫面右下的主要按鈕：升級或晉階。"""
        hits = [t for t in view.texts if t.y > view.h * .70 and t.x > view.w * .45
                and (W.LEVEL_UP.match(fold(t.text)) or W.ASCEND.match(fold(t.text)))]
        return max(hits, key=lambda t: (t.y, t.x)) if hits else None

    @staticmethod
    def _numbers(view):
        """畫面右半邊所有數字，用來判斷按了有沒有效果。"""
        return tuple(sorted(d for t in view.texts if t.x > view.w * .4 for d in re.findall(r"\d+", t.text)))

    def _raise(self, first=None):
        """一直按升級／晉階，直到滿級、素材不夠或沒有變化。first 是這一頁打開強化畫面的按鈕（光錐頁寫的是「強化」）。"""
        body = self.body
        view = body.look()
        if view.has(W.FULL):
            return "已滿"
        button = self._primary(view) or first and body.button(view, first, .5)
        if not button:
            return "沒有升級按鈕"
        self._press(button)
        body.sleep(.9)
        quick = False
        before, same, grown = None, 0, 0
        for _ in range(26):
            view = body.look()
            if view.has(W.SHORT):
                self._dismiss(view)
                return self._said(grown, "素材不足")
            if view.has(W.FULL) and not self._primary(view):
                return self._said(grown, "已滿")
            kind = self._window(view)
            if kind == "refuse":                             # 「消耗光錐「…」，是否繼續？」：已經按了取消，再升下去還是會問
                return self._said(grown, "要用掉光錐或別的貴重東西，留給你決定")
            if kind:
                grown += kind in ("blank", "confirm")
                continue
            if not quick and view.has(W.QUICK):
                quick = True
                # 有「自動置入」表示還在一階一階升的模式，打開快速升級；沒有就是已經開著
                if body.button(view, W.AUTO_FILL):
                    self._flip(view.find(W.QUICK))
                continue
            now = self._numbers(view)
            same = same + 1 if now == before else 0
            grown += before is not None and now != before
            before = now
            if same >= 2:
                return self._said(grown, "不能再升")
            fill = body.button(view, W.AUTO_FILL)
            if fill:
                self._press(fill)
                body.sleep(.6)
                view = body.look()
                if view.has(W.SHORT):
                    return self._said(grown, "素材不足")
            button = self._primary(view)
            if not button:
                return self._said(grown, "完成")
            self._press(button)
            body.sleep(1.1)
        return self._said(grown, "完成")

    @staticmethod
    def _said(grown, end):
        return f"有提升（{end}）" if grown else end

    def _window(self, view):
        """處理跳出來的彈窗或成功畫面；沒有就回傳 None。"""
        body = self.body
        if view.has(W.BLANK):
            self._press("blank")
            body.sleep(.8)
            return "blank"
        yes, no = body.button(view, W.CONFIRM), body.button(view, W.CANCEL)
        if yes and no:
            whole = view.joined()
            if W.COSTLY.match(whole) and not W.LEVEL_UP.match(whole):
                self._press(no)
                body.sleep(.7)
                return "refuse"
            self._press(yes)
            body.sleep(1.0)
            return "confirm"
        return None

    def _dismiss(self, view):
        no = self.body.button(view, W.CANCEL)
        if no:
            self.body.tap(no)
            self.body.sleep(.6)

    def _flip(self, text):
        """打開「快速升級」的開關：先點文字，沒變化再點文字旁邊。"""
        body, u = self.body, self.body.layout.unit
        area = lambda v: v.crop((text.x1 - 90 * u, text.y - 24 * u, text.x2 + 90 * u, text.y + 24 * u)).astype(np.int16)
        before = area(body.look())
        for dx in (0, text.x2 - text.x + 38 * u, text.x1 - text.x - 38 * u):
            self._press(text, dx=dx)
            body.sleep(.6)
            after = area(body.look())
            if after.shape == before.shape and np.abs(after - before).mean() > 4:
                return True
        return False

    def _level(self):
        self.tab(W.TAB_INFO)
        outcome = self._raise()
        self._back_to_tabs()
        return outcome

    def _cone(self):
        self.tab(W.TAB_CONE)
        view = self.body.view
        if view.has(W.NO_CONE):
            return "還沒裝光錐"
        rows = [view.line("R", 916, 184, 1216, 212)[0]] if view.layout.name == "touch" else [t.text for t in view.texts if t.x > view.w * .6]
        levels = [int(hit.group(1)) for row in rows if (hit := re.match(r"(?:lv\.?|等级)(\d{1,2})(?:/|$)", fold(row)))]
        if levels and levels[0] >= 80:
            return "已滿"                                # 滿級之後「強化」打開的是疊影，不要進去
        outcome = self._raise(W.ENHANCE)
        self._back_to_tabs()
        return outcome

    # ---- 行跡 ----

    def _trace(self):
        view = self.tab(W.TAB_TRACE)
        body, u, raised = self.body, view.layout.unit, 0
        done, short = set(), False
        for _ in range(40):
            view = body.look()
            if self._window(view):
                continue
            nodes = []
            for t in view.texts:
                hit = count(t.text)
                if hit and view.w * .22 < t.x < view.w * .732:          # 再右邊是素材的「持有／需要」，長得一樣
                    nodes.append((t, *hit))
            todo = []
            for t, now, top in nodes:
                key = (round(t.x / 40 / u), round(t.y / 40 / u))
                goal = min(top, self.options["basic"] if top <= 7 else self.options["other"])
                if now < goal and key not in done:
                    todo.append((now, key, t))
            if not todo or short:
                break
            now, key, text = min(todo, key=lambda item: item[:2])
            # 等級標在圖示下面，點圖示才會打開右邊的說明
            self._press(text, dy=-33 * u)
            body.sleep(.7)
            view = body.look()
            button = next((t for t in reversed(view.texts) if t.y > view.h * .6 and t.x > view.w * .5
                           and (W.LEVEL_UP.match(fold(t.text)) or W.UNLOCK.match(fold(t.text)))), None)
            if not button:
                done.add(key)
                continue
            self._press(button)
            body.sleep(1.0)
            view = body.look()
            if view.has(W.SHORT):
                self._dismiss(view)
                done.add(key)
                continue
            self._window(view)
            after = next((m[0] for t in body.look().texts if (m := count(t.text))
                          and (round(t.x / 40 / u), round(t.y / 40 / u)) == key), now)
            if after <= now:
                done.add(key)
            else:
                raised += 1
        self._back_to_tabs()
        return f"升了 {raised} 級" if raised else "沒有可以升的"

    # ---- 遺器 ----

    def _relic(self):
        view = self.tab(W.TAB_RELIC)
        body = self.body
        smart = view.find(W.SMART)
        if not smart:
            return "找不到智慧裝配"
        self._press(smart)
        body.sleep(1.2)
        for _ in range(8):
            view = body.look()
            whole = view.joined()
            yes, no = body.button(view, W.CONFIRM), body.button(view, W.CANCEL)
            if yes and no:
                # 不搶別的角色身上的遺器
                if W.TAKE_OTHERS.match(whole):
                    self._press(no)
                    self._back_to_tabs()
                    return "推薦的在別人身上，沒有換"
                self._press(yes)
                body.sleep(1.0)
                continue
            low = [t for t in reversed(view.texts) if t.y > view.h * .6]
            smart, equip = (next((t for t in low if words.match(fold(t.text))), None) for words in (W.SMART, W.EQUIP))
            if smart and equip and abs(smart.y - equip.y) < 12 * view.layout.unit:
                break                                    # 「智慧裝配」和「替換」並排：已經裝好，回到原本那一頁了
            button = equip or smart
            if not button:
                break
            before = view.joined()
            self._press(button)
            body.sleep(1.2)
            if body.look().joined() == before:
                break
        self._back_to_tabs()
        return "已照遊戲推薦裝配"

    def _enhance(self):
        """把身上的遺器強化到滿。會吃掉素材與其他遺器，預設關著。"""
        view = self.tab(W.TAB_RELIC)
        body, u, raised = self.body, view.layout.unit, 0
        pieces = [t for t in view.texts if view.w * .22 < t.x < view.w * .74 and PIECE.match(fold(t.text)) and t.y > 90 * u]
        for piece in pieces[:6]:
            if int(PIECE.match(fold(piece.text)).group(1)) >= 15:
                continue
            self._press(piece, dy=-30 * u)
            body.sleep(.9)
            button = body.button(body.look(), W.ENHANCE, .5)
            if not button:
                self._back_to_tabs()
                self.tab(W.TAB_RELIC)
                continue
            self._press(button)
            body.sleep(1.0)
            before, same = None, 0
            for _ in range(14):
                view = body.look()
                if view.has(W.SHORT) or view.has(W.FULL):
                    break
                if self._window(view):
                    raised += 1
                    continue
                now = self._numbers(view)
                same = same + 1 if now == before else 0
                before = now
                if same >= 2:
                    break
                fill = body.button(view, W.AUTO_FILL, .3)
                if fill:
                    self._press(fill)
                    body.sleep(.6)
                go = body.button(body.look(), W.ENHANCE, .6)
                if not go:
                    break
                self._press(go)
                body.sleep(1.1)
            self._back_to_tabs()
            self.tab(W.TAB_RELIC)
        return f"強化了 {raised} 次" if raised else "沒有可以強化的"

    # ---- 一次養好幾個 ----

    def play(self, queue):
        """queue 是 [(寫法清單, 顯示名稱)]，照順序養。"""
        began = clock.now()
        self.open()
        for names, label in queue:
            self.character(names, label)
        self.respond.home()
        self.run.say(f"強化完成，花了 {max(1, round((clock.now() - began) / 60))} 分鐘")
        return self.result

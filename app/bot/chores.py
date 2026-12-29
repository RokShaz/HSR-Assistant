"""手機版的日常：每日實訓、委託、郵件、無名勳禮、清體力、歷戰餘響，以及三種高難。

電腦版這些交給三月七小助手；手機上沒有它，所以自己來。
"""
import re

import numpy as np

from . import clock
from . import words as W
from .body import PlayerDecision, Stuck, redo
from .ocr import regions
from .respond import Responder, reward_choice, reward_receipt
from .tower import SLOW, Tower
from .words import fold, near

POWER = re.compile(r"^(\d{1,3})/(\d{3})\+?$")
FREE = re.compile(r"^(\d{1,2})/12\+?$")                # 沉浸器：刷飾品用的，有就不花體力
ECHO_COUNT = re.compile(r"([0-3])/3")
# 限定在指南／活動的固定分頁標題，不改共用 OCR 比對或資源支出關鍵字。
WORLDS_TITLE = W.Words("曠宇紛爭", "喷宇紛爭", "喷宇紛事")
DAILY_TITLE = W.Words("每日實訓", "每日賓訓")
TABS = {"worlds": WORLDS_TITLE, "summary": W.Words("行動摘要"), "daily": DAILY_TITLE, "index": W.INDEX, "light": W.LIGHT, "journey": W.Words("開拓歷程")}
COST = {"金": 10, "赤": 10, "虚影": 30, "隧洞": 40, "余响": 30, "提取": 40}
PASS = W.Words("無名勳禮", "无名勋礼", like="无名.礼")               # 「勳」筆畫多，真畫面上常常認成「動」或「勵」
RECEIVE = W.Words("領取", "領取獎勵", "全部領取", "一鍵領取", "快速領取")
BEGIN = W.Words("開始挑戰")
RUNNING = W.Words("委託正在進行中", "委託派遣中", "派遣中", "每小時可持續獲得獎勵", part=True)
MAILBOX = W.Words("信箱", "郵箱", "郵件")
TRAINING_ACTION = W.Words("領取", "已領取", "前往", "進行中", "已完成")
MENU_FIRST = W.Words("好友", "成就", "合成")
MENU_LAST = W.Words("問題通報", "版本重點", "帳號設定")
# 手機選單沒有固定頁名；用右側格子中的多個獨立文字，而不是任意頁面的單一功能名稱。
MENU_LABELS = frozenset(MENU_FIRST.labels + MENU_LAST.labels + W.Words(
    "短信", "委託", "旅情事記", "無名勳禮", "隊伍配置", "圖鑑").labels)


class Chores(Tower):
    def __init__(self, body):
        self.body, self.run = body, body.run
        self.respond = Responder(body)
        self.tab_at = {}
        self.power = self.free = None                # 剩下的體力、沉浸器，還沒看到是 None
        self.did = 0
        self.used_up = set()      # 這週次數用完的種類
        self.alone = False        # 上次請玩家排隊伍沒有人理，後面就不要等太久
        self.places = ()          # 所有副本的名字（簡體）：認錯一個字時，用來分辨是不是更像別的副本

    # ---- 頁面 ----

    def home(self):
        if not self.respond.home(40):
            self._walk_out()                     # 高難的場地沒有叉叉，要走左上角的門
            if not self.respond.home(40):
                raise Stuck("回不到大世界")

    @staticmethod
    def _menu_panel(view):
        lay = view.layout
        k = lay.width / 1280
        return (lay._x("R", 700 * k), view.h * .18, lay._x("R", 1195 * k), view.h * .92)

    def _menu_frame(self):
        def visible(view):
            if not self._navigation_clear(view) or view.map is not None:
                return None
            labels = {fold(t.text) for t in view.read(self._menu_panel(view))}
            return view if len(labels & MENU_LABELS) >= 2 else None
        view = self.body.until(visible, 5)
        if not view:
            raise Stuck("未確認手機選單，停止操作")
        return view

    def _open_world_panel(self, view, name):
        # 電腦版選單與指南原本由鍵盤打開，不能換成手機的坐標。
        body = self.body
        if view.layout.name == "desk":
            body.run.check()
            if body.give_way():
                return False
            body.run.check()
            return body.hands.open(name) is not False
        return body.tap(view.layout.at(name), strict=True, expect=False)

    def _open_menu(self):
        self.home()
        body = self.body
        view = body.until(lambda v: v if self._navigation_clear(v) and v.map is not None else None, 4)
        if not view or not self._open_world_panel(view, "menu"):
            raise Stuck("未確認大世界或開啟手機選單時觸控中斷")
        body.sleep(.6)
        return self._menu_frame()

    def menu(self, words, what):
        """從已確認的手機選單開啟功能；只在右側格子中尋找唯一入口。"""
        body = self.body
        view = self._open_menu()

        def find(v):
            hits = [t for t in v.read(self._menu_panel(v)) if words.match(fold(t.text))]
            if len(hits) > 1:
                raise Stuck(f"選單中有多個{what}候選，先停止操作")
            return hits[0] if hits else None

        for attempt in range(4):
            found = find(view)
            if not found and attempt == 0 and words is W.DISPATCH and view.has(MENU_FIRST, area=self._menu_panel(view)):
                # 進場讀字可能晚半拍，等到下一張仍清晰的選單再找；不能用背後文字。
                body.sleep(.7)
                view = self._menu_frame()
                found = find(view)
                if not found and view.reader and any(fold(t.text) == "好友" for t in view.read(self._menu_panel(view))):
                    panel = self._menu_panel(view)
                    hits = [t for t in view.reader.read(view.image, panel)
                            if fold(t.text) == fold("委託") and t.score >= .8
                            and panel[0] <= t.x <= panel[2] and panel[1] <= t.y <= panel[3]]
                    if len(hits) > 1:
                        raise Stuck(f"選單中有多個{what}候選，先停止操作")
                    found = hits[0] if hits else None
            if found:
                if not body.tap(found, strict=True):
                    raise Stuck(f"開啟{what}時觸控中斷")
                body.sleep(1.3)
                return True
            if attempt == 3:
                break
            panel = self._menu_panel(view)
            x = (panel[0] + panel[2]) / 2
            # 從選單底部回到上方；未送出手勢不能算作已搜尋。
            to_top = words is W.DISPATCH and view.has(MENU_LAST, area=panel)
            start, end = (.42, .78) if to_top else (.75, .42)
            if not body.drag(x, view.h * start, x, view.h * end, .5):
                raise Stuck("捲動手機選單時觸控中斷")
            body.sleep(.6)
            view = self._menu_frame()
        self.run.say(f"選單裡找不到{what}")
        return False

    @staticmethod
    def _navigation_clear(view):
        """只在清晰畫面切功能頁；未處理的付款、確認、領獎一律交玩家。"""
        center = (view.w * .2, view.h * .35, view.w * .8, view.h * .85)
        whole = view.joined()
        if (W.payment(view.texts) or W.consent(whole, "")
                or view.has(W.CONFIRM, W.CANCEL, area=center)
                or view.has(W.BLANK) or reward_choice(view) or reward_receipt(view)):
            raise PlayerDecision("切換頁面前有付款、確認或獎勵需要你處理")
        return not view.dark and not view.dim and not view.fighting and not view.more

    def guide(self, tab):
        """打開星際和平指南；只用清晰新畫面的頁名與圖示位置。"""
        want, body = TABS[tab], self.body
        self.home()

        def world(v):
            return self._navigation_clear(v) and v.map is not None

        view = body.until(lambda v: v if world(v) else None, 4)
        if not view or not self._open_world_panel(view, "guide"):
            raise Stuck("未確認大世界或開啟指南時觸控中斷")

        def on_guide(v):
            return (self._navigation_clear(v) and v.map is None
                    and v.has(W.GUIDE, area="title"))

        def here(v):
            if not on_guide(v) or not v.has(want, area="title"):
                return False
            return not any(k != tab and v.has(other, area="title") for k, other in TABS.items())

        view = body.until(lambda v: v if on_guide(v) else None, 6)
        if not view:
            raise Stuck("打不開星際和平指南")
        if here(view):
            return view
        # 記圖示索引而不是舊螢幕的 x。新畫面每次重新換算版面，不重複猜同一格。
        cached = self.tab_at.get(tab)
        spots = ([cached] if cached in range(14) else []) + [i for i in range(14) if i != cached]
        self.tab_at.pop(tab, None)
        for i in spots:
            x1, y1, x2, y2 = view.layout.box("tabs")
            spot = (x1 + (x2 - x1) * (i + .5) / 14, (y1 + y2) / 2)
            for again in range(3):
                sent = body.tap(spot, strict=True, expect=False)
                body.sleep(.55)
                view = body.until(lambda v: v if on_guide(v) else None, 4)
                if not view:
                    raise Stuck("指南切頁未確認，先停止操作" if sent else "切換指南時觸控中斷")
                if sent or here(view):
                    break                            # 玩家剛好碰了螢幕的話沒有點出去：放開之後還在指南，就再按同一格
            else:
                raise Stuck("切換指南時觸控中斷")
            if here(view):
                body.sleep(.4)
                final = body.until(lambda v: v if here(v) else None, 3)
                if not final:
                    raise Stuck("指南目標頁未確認，先停止操作")
                if sent:
                    self.tab_at[tab] = i             # 玩家自己切過去的不算，不知道是哪一格
                return final
        raise Stuck("指南裡找不到「" + want.labels[0] + "」")

    def clear(self, times=3, *, title=None):
        """關掉領獎畫面。有指定來源的免費領獎要重新辨識收據與回頁。"""
        if title is not None:
            for _ in range(times):
                view = self.body.look()
                if self._claim_receipt(view, title):
                    self.body.tap("blank", strict=True)
                elif self._claim_page(view, title):
                    return
                elif not view.dark and not view.dim:
                    raise Stuck("領獎後未確認返回原頁，先停止操作")
                self.body.sleep(.8)
            view = self.body.look()
            if not self._claim_receipt(view, title) and self._claim_page(view, title):
                return
            raise Stuck("領獎收據未確認關閉，先停止操作")
        for _ in range(times):
            view = self.body.look()
            if not (view.has(W.BLANK) or self._receipt(view)):
                return
            self.body.tap("blank")
            self.body.sleep(.8)

    # ---- 領獎 ----

    def rewards(self):
        """委託、郵件、無名勳禮、每日實訓的獎勵。一項失敗不影響其他項。"""
        done, pending = [], []
        for title, work in (("委託", self._dispatch), ("郵件", self._mail), ("無名勳禮", self._pass), ("每日實訓", self._training)):
            try:
                done.append(f"{title}{redo(self.body, work, title)}")
            except PlayerDecision:
                raise
            except Stuck as problem:
                pending.append(f"{title}待確認（{problem}）")
                done.append(pending[-1])
                self.run.say(pending[-1])
        self.home()
        self.run.say("、".join(done))
        return pending

    @staticmethod
    def _bottom(view, words, fraction=.7):
        return next((t for t in reversed(view.texts)
                     if t.y > view.h * fraction and words.match(fold(t.text))), None)

    def _press(self, button, *, strict=False):
        if not (self.body.tap(button, strict=True) if strict else self.body.tap(button)):
            raise Stuck("觸控中斷，未確認操作結果")

    _receipt = staticmethod(reward_receipt)  # 高難的領獎流程也沿用

    @staticmethod
    def _gold(view, button):
        """按鈕是不是亮的金色。信箱沒有附件的時候「全部領取」還在，只是變灰。"""
        u = view.layout.unit
        x, y = int(button.x), int(button.y)
        part = view.image[max(0, int(y - 20 * u)):int(y + 20 * u), max(0, int(x - 85 * u)):int(x + 85 * u)]
        if not part.size:
            return False
        return float(((part[..., 0] > 180) & (part[..., 1] > 125) & (part[..., 2] < 155)).mean()) >= .25

    def _claim_receipt(self, view, title):
        # 信件正文也可能提到付款與確認。中央下半部的按鈕、自選獎勵才是危險遮罩。
        whole = view.joined()
        prompt = view.has(W.CONFIRM, W.CANCEL, area=(view.w * .2, view.h * .35, view.w * .8, view.h))
        if W.payment(view.texts, notice=title is MAILBOX and not prompt) or (prompt and W.consent(whole, "")):
            raise PlayerDecision("領獎時遇到付款或條款，請你處理")
        if prompt or reward_choice(view):
            raise PlayerDecision("領獎時出現尚未處理的確認或自選獎勵，請你處理")
        # 原頁標題還在時，必須同時有領獎收據的關閉提示；背景可能本來就暗，但不可是全黑轉場。
        receipt = (not view.dark and not view.fighting and not view.more and view.map is None and self._receipt(view)
                   and (view.has(W.BLANK) or not view.has(title, area="title")))
        if view.has(W.BLANK) and not receipt and not view.dark:
            raise PlayerDecision("領獎時出現不明收據，請你處理")
        return receipt

    @staticmethod
    def _claim_page(view, title):
        return (not view.dark and not view.dim and view.map is None and not view.more and not view.fighting
                and view.has(title, area="title"))

    def _claim_all(self, title, faded=False, each=None):
        """領到了回傳 True，沒有按鈕是 None。灰色無附件必須在清晰同頁確認。"""
        last, gold = None, False

        def receipt(view):
            nonlocal last
            last = view
            return self._claim_receipt(view, title)

        def ready(view):
            nonlocal gold
            if receipt(view):
                raise PlayerDecision("尚未送出領取就出現收據，請你處理")
            if self._claim_page(view, title):
                found = self._bottom(view, W.CLAIM_ALL)
                gold = bool(found) and self._gold(view, found)
                return found

        button = self.body.until(ready, 3)
        if not button:
            view = self.body.look()
            if receipt(view):
                raise PlayerDecision("尚未送出領取就出現收據，請你處理")
            if not self._claim_page(view, title):
                raise Stuck("沒有確認清晰的頁面標題")
            if self._bottom(view, W.CLAIM):
                if each:
                    return each()
                raise Stuck("只看到個別「領取」，請手動確認")
            # 「全部領取」被遮住時，當前選中的信可能剛好沒有附件，
            # 不能因右下也沒領取字樣就略過其他可見信件。
            if title is MAILBOX and each and self._mail_has_rows(view):
                return each()
            return None
        self._press(button, strict=True)
        last = None
        if not self.body.until(receipt, 3 if faded and not gold else SLOW):
            if faded and not gold and last is not None and self._claim_page(last, title):
                grey = self._bottom(last, W.CLAIM_ALL)
                if grey and not self._gold(last, grey):
                    return False
            raise Stuck("按下全部領取後未看到領獎結果")
        self.clear(title=title)
        return True

    def _dispatch_receipt(self, view):
        """舊版有再次派遣按鈕、新版直接關閉。兩種都須先排除未知確認與自選。"""
        if self._claim_receipt(view, W.DISPATCH):
            return True
        if not view.dark and self._receipt(view):
            if (view.map is None and not view.more and not view.fighting
                    and view.has(W.DISPATCH, area="title") and self._bottom(view, W.DISPATCH_AGAIN, .6)):
                return True
            raise PlayerDecision("委託出現無法確認的收據，請你處理")
        return False

    def _dispatch(self):
        if not self.menu(W.DISPATCH, "委託"):
            raise Stuck("選單裡找不到委託")
        count = got = 0
        pending = False
        said = lambda: f"重新派了 {count} 個" if count else f"領了 {got} 次" if got else "派遣中"
        for _ in range(8):
            view = self.body.look()
            if self._dispatch_receipt(view):
                if not pending:
                    raise PlayerDecision("委託出現尚未處理的收據，請你處理")
                again = [t for t in view.texts if t.y > view.h * .6 and W.DISPATCH_AGAIN.match(fold(t.text))]
                if len(again) > 1:
                    raise PlayerDecision("看不清唯一再次派遣按鈕，請你處理")
                if again:
                    self._press(again[0], strict=True)
                    self.body.sleep(1.2)
                    count += 1
                else:
                    self.clear(title=W.DISPATCH)
                pending = False
            elif not self._claim_page(view, W.DISPATCH):
                raise Stuck("沒有確認清晰的委託頁面")
            else:
                # 本輪見過的收據也可能自己消失。完整清晰原頁且沒有收據遮罩才算返回。
                pending = False
                if button := self._bottom(view, RECEIVE):
                    self._press(button, strict=True)
                    if not self.body.until(self._dispatch_receipt, SLOW):
                        raise Stuck("按了領取，沒有看到領獎結果，已停止重試")
                    got += 1
                    pending = True
                    self.body.sleep(.8)
                elif view.has(RUNNING):
                    return said()
                else:
                    raise Stuck("無法確認派遣狀態")
        view = self.body.look()
        if not self._dispatch_receipt(view) and not pending and self._claim_page(view, W.DISPATCH) and view.has(RUNNING) and not self._bottom(view, RECEIVE):
            return said()
        raise Stuck("未確認全部派遣狀態")

    def _open_mailbox(self):
        view = self._open_menu()
        # 信箱是選單右側沒有文字的圖示。只用已確認的這張選單版面，不能採大世界或別頁的舊位置。
        lay = view.layout
        if not self.body.tap((lay._x("R", 1237), 227 * lay.unit), strict=True, expect=False):
            raise Stuck("開啟信箱時觸控中斷")
        self.body.sleep(1.3)

    def _mail(self):
        self._open_mailbox()
        self.run.say("收信")                 # 「全部領取」在左下角，小牌子上的字一長就蓋住了
        one = []
        got = self._claim_all(MAILBOX, faded=True, each=lambda: one.append(self._letters()))
        if one:
            return f"一封一封領了 {one[0]} 封" if one[0] else "沒有附件可以領"
        return "領完了" if got else "未見全部領取按鈕" if got is None else "沒有附件可以領"

    def _letters(self):
        """看不到「全部領取」（被牌子或別的東西蓋住）：從上面開始一封一封點開，右下角有金色的「領取」就領。"""
        got = 0
        start = self.body.look()
        if self._claim_receipt(start, MAILBOX):
            raise PlayerDecision("信箱仍有未處理收據，請你處理")
        if not self._claim_page(start, MAILBOX):
            raise Stuck("沒有確認信箱清晰頁面，尚未檢查所有信件")
        # 信箱會保留先前選中的信。先從目前列表第一封開始，而非假設畫面已選第一封。
        lay = start.layout
        if not self.body.aim((lay._x("L", 265), 130 * lay.unit)):
            raise Stuck("選擇第一封信件時觸控中斷")
        self.body.sleep(.7)
        for page in range(20):                    # 每頁五封；最多檢查一百封，避免列表異常時無限滑動
            for row in range(5):
                view = self.body.look()
                if self._claim_receipt(view, MAILBOX):
                    raise PlayerDecision("信箱仍有未處理收據，請你處理")
                if not self._claim_page(view, MAILBOX):
                    raise Stuck("沒有確認信箱清晰頁面，尚未檢查所有信件")
                lay = view.layout
                # 左下的「全部領取」被遮掉前兩字時也會讀成「領取」，不能依賴 OCR 順序。
                button = view.find(W.CLAIM, area=(view.w * .6, view.h * .7, view.w, view.h), last=True)
                if button and self._gold(view, button):
                    paused = self.body.pauses
                    self._press(button, strict=True)
                    if not self.body.until(lambda v: self._claim_receipt(v, MAILBOX), SLOW):
                        raise Stuck("按了領取，沒有看到領獎結果，已停止重試")
                    got += 1
                    self.clear(title=MAILBOX)
                    # 領取後左欄徽章可能改變；用關閉收據後的清晰畫面當新基準。
                    view = self.body.look()
                    if self.body.pauses != paused:
                        raise Stuck("領取信件時玩家接手，尚未檢查所有信件")
                    if self._claim_receipt(view, MAILBOX):
                        raise PlayerDecision("信箱仍有未處理收據，請你處理")
                    if not self._claim_page(view, MAILBOX):
                        raise Stuck("領獎後未確認返回信箱，尚未檢查所有信件")
                    lay = view.layout
                if row < 4 and not self.body.aim((lay._x("L", 265), (234 + 104 * row) * lay.unit)):
                    raise Stuck("收信時觸控中斷")
                self.body.sleep(.7)

            # 最後一封的 view 已是新截圖；滑動後等清晰、同版面、穩定的新列表。
            after = self._mail_scroll(view)
            if after is None:
                return got                            # 多張清晰畫面均未移動
            if page == 19:
                raise Stuck("信箱超過一百封，已領取可見附件，其餘待下次繼續檢查")
            lay = after.layout
            if not self.body.aim((lay._x("L", 265), 130 * lay.unit)):
                raise Stuck("選擇下一頁信件時觸控中斷")
            self.body.sleep(.7)
        return got

    def _mail_scroll(self, view):
        """多張新幀確認捲動結果；第一張未移動不等於到底。"""
        def geometry(v):
            lay, u = v.layout, v.layout.unit
            return (v.w, v.h, round(lay._x("L", 35)), round(lay._x("L", 475)),
                    round(90 * u), round(620 * u))

        before, shape = self._mail_list_sample(view), geometry(view)
        if not before.size:
            raise Stuck("信件列表版面無法確認")
        paused = self.body.pauses
        lay, u = view.layout, view.layout.unit
        x = lay._x("L", 265)
        if not self.body.drag(x, 650 * u, x, 130 * u, .55):
            raise Stuck("滑動信件列表時觸控中斷")
        prev, moved = None, False
        for attempt in range(5):
            after = self.body.look(.8 if attempt == 0 else .45)
            if self.body.pauses != paused:
                raise Stuck("滑動信件列表時玩家接手，尚未檢查所有信件")
            if self._claim_receipt(after, MAILBOX):
                raise PlayerDecision("信箱滑動時出現未處理收據，請你處理")
            if not self._claim_page(after, MAILBOX):
                raise Stuck("滑動後未確認信箱頁面，尚未檢查所有信件")
            current = self._mail_list_sample(after)
            if geometry(after) != shape or current.shape != before.shape:
                raise Stuck("滑動時信箱版面改變，尚未檢查所有信件")
            if self._mail_list_changed(before, current):
                if moved and prev is not None and not self._mail_list_changed(prev, current):
                    return after
                moved = True
            prev = current
        if moved:
            raise Stuck("信件列表滑動後尚未穩定，未檢查完所有信件")
        return None

    @staticmethod
    def _mail_has_rows(view):
        """左側至少兩個分開的信件文字帶；單封的標題和寄件人不算兩封。"""
        lay, u = view.layout, view.layout.unit
        rows = set()
        for text in view.read((lay._x("L", 35), 90 * u, lay._x("L", 475), 620 * u)):
            if len(fold(text.text).strip()) < 2 or text.score < .7:
                continue
            y = text.y / u
            row = round((y - 130) / 104)
            if 0 <= row < 5 and abs(y - (130 + 104 * row)) <= 38:
                rows.add(row)
        return len(rows) >= 2

    @staticmethod
    def _mail_list_sample(view):
        """只取左側信件列表的小縮圖；不看會閃動的信件正文，也不存圖。"""
        lay, u = view.layout, view.layout.unit
        part = view.crop((lay._x("L", 35), 90 * u, lay._x("L", 475), 620 * u))
        return part[::8, ::8].astype(np.int16)

    @staticmethod
    def _mail_list_changed(before, after):
        """信件列表有明顯換頁才繼續，防止滑動失敗後重複掃同一頁。"""
        if before.shape != after.shape:
            return True
        if not before.size:
            return False
        changed = np.abs(before - after).max(axis=2) >= 40
        return bool(changed.mean() >= .035)

    def _pass_page(self):
        def ready(view):
            if self._claim_receipt(view, PASS) or (not view.dark and self._receipt(view)):
                raise PlayerDecision("無名勳禮出現未處理收據，請你處理")
            if self._claim_page(view, PASS):
                return view

        view = self.body.until(ready, 4)
        if not view:
            raise Stuck("沒有確認清晰的無名勳禮頁面")
        return view

    def _pass(self):
        if not self.menu(PASS, "無名勳禮"):
            raise Stuck("選單裡找不到無名勳禮")
        view = self._pass_page()
        if button := view.find(W.OPEN_PASS):      # 新的一期要先開啟，免費的
            self._press(button, strict=True)
            self.body.sleep(1.0)
        got = 0
        for y in (211, 120):          # 先領任務經驗，再領等級獎勵
            view = self._pass_page()
            if view.find(W.OPEN_PASS):
                raise Stuck("沒有確認無名勳禮已開啟，先停止操作")
            lay, u = view.layout, view.layout.unit
            if not self.body.tap((lay._x("L", 58), y * u), strict=True, expect=False):
                raise Stuck("切換無名勳禮時觸控中斷")
            self.body.sleep(1.0)
            if self._claim_all(PASS):
                got += 1
        return f"確認領獎 {got} 次" if got else "未見全部領取按鈕"

    def _training_claim(self, view):
        return self._bottom(view, W.CLAIM, .5) or next(
            (t for t in reversed(view.texts) if .73 < t.y / view.h < .88 and view.gold_claim(t)), None)

    @staticmethod
    def _gift(view, number):
        """活躍度第幾個禮物盒（100 到 500）在哪裡。盒子下面寫著數字；寬螢幕的間隔比較大，不能照固定的位置點。"""
        lay, u = view.layout, view.layout.unit
        seen = {int(t.text) // 100: t.x for t in view.texts if 205 * u < t.y < 240 * u and re.fullmatch("[1-5]00", t.text.strip())}
        if number in seen:
            return seen[number], 188 * u
        if len(seen) >= 2:
            (a, x1), (b, x2) = min(seen.items()), max(seen.items())
            return x1 + (x2 - x1) * (number - a) / (b - a), 188 * u
        return lay._x("C", 367 + 795 * number / 5 - 6), 186 * u

    def _training_receipt(self, view):
        if self._claim_receipt(view, DAILY_TITLE):
            return True
        if not view.dark and self._receipt(view):
            raise PlayerDecision("實訓出現不明收據，請你處理")
        return False

    def _training_ready(self, view):
        return (self._claim_page(view, DAILY_TITLE)
                and (self._bottom(view, TRAINING_ACTION, .5) or self._training_claim(view)))

    def _training_page(self):
        def ready(view):
            if self._training_receipt(view):
                raise PlayerDecision("尚未送出實訓操作就出現收據，請你處理")
            if self._training_ready(view):
                return view

        view = self.body.until(ready, 4)
        if not view:
            raise Stuck("每日實訓內容未載入或頁面已切換")
        return view

    def _training_result(self):
        """只接受本次動作後的安全收據，或清晰完整的實訓原頁。"""
        def result(view):
            if self._training_receipt(view):
                return True, view
            if self._training_ready(view):
                return False, view

        outcome = self.body.until(result, 4)
        if not outcome:
            raise Stuck("未確認實訓操作後的畫面")
        received, view = outcome
        if received:
            self.clear(2, title=DAILY_TITLE)
        return received, view

    def _training(self):
        self.guide("daily")
        got = 0
        for _ in range(10):
            view = self._training_page()
            button = self._training_claim(view)
            if not button:
                break
            self._press(button, strict=True)
            self.body.sleep(.9)
            received, result = self._training_result()
            if received:
                got += 1
            else:
                after = self._training_claim(result)
                if after and abs(after.x - button.x) < view.w * .02 and abs(after.y - button.y) < view.h * .02:
                    raise Stuck("未確認實訓按鈕變化，已停止重試")
        for i in range(1, 6):
            view = self._training_page()
            if self._training_claim(view):
                raise Stuck("還有實訓項目待領取")
            if not self.body.tap(self._gift(view, i), strict=True, expect=False):
                raise Stuck("檢查實訓獎勵時觸控中斷")
            self.body.sleep(.7)
            received, _ = self._training_result()
            if received:
                got += 1
        self._training_page()
        return f"確認領獎 {got} 次" if got else "已檢查，未見領獎畫面"

    # ---- 體力 ----

    def read_power(self, view):
        for text in view.texts:
            word = fold(text.text)
            hit, free = POWER.match(word), FREE.match(word)
            if hit and text.y < view.h * .14 and 200 <= int(hit.group(2)) <= 400:
                self.power = int(hit.group(1))
            if free and text.y < view.h * .14 and text.x > view.w * .6:
                self.free = int(free.group(1))
        return self.power

    @staticmethod
    def _echo_left(view):
        """只讀歷戰餘響的本週剩餘次數。沒有欄位沿用原本的遊戲提示，數字不明則停下這一項。"""
        label = fold("本週可領取獎勵次數")
        rows = [(t, fold(t.text)) for t in view.texts if t.x > view.w * .35 and .18 < t.y / view.h < .6]
        # 「培養目標」個別列也可能有相同字樣，只看右欄上方的週次數標頭。
        labels = [(t, text[len(label):].lstrip(":")) for t, text in rows
                  if t.x1 < view.w * .65 and t.y < view.h * .42 and text.startswith(label)]
        if not labels:
            return None
        counts = set()
        for header, suffix in labels:
            values = [suffix] + [text for t, text in rows if abs(t.x1 - header.x1) < 75 * view.layout.unit
                                 and 0 < t.y - header.y < 60 * view.layout.unit]
            for value in values:
                match = ECHO_COUNT.fullmatch(value)
                if match:
                    counts.add(int(match[1]))
        if len(counts) != 1:
            raise Stuck("歷戰餘響剩餘次數看不清楚，這次先略過")
        return counts.pop()

    def spend(self, plan):
        """plan 是 [(種類, 副本名稱或幾種寫法, 次數)]，次數 0 代表刷到體力用完，-1 代表只用沉浸器。回傳每項實際刷了幾次。"""
        result, empty = [], False
        for kind, name, runs in plan:
            self.did = 0
            if empty and runs >= 0:
                result.append((kind, name, 0))
                continue
            names = (name,) if isinstance(name, str) else tuple(name)
            try:
                self.domain(kind, names, runs)
            except PlayerDecision:
                raise
            except Stuck as problem:
                self.run.say(f"{names[-1]}：{problem}")
            result.append((kind, name, self.did))
            if not empty and self.power is not None and self.power < 10:
                self.run.say("體力用完了")
                empty = True
        self.home()
        return result

    def cost(self, kind):
        key = fold(kind)
        return next((v for k, v in COST.items() if k in key), 40)

    def domain(self, kind, names, runs):
        """從生存索引進副本，打指定次數。打了幾次記在 self.did，中途出錯也不會少算。"""
        body, cost, name, extract = self.body, self.cost(kind), names[-1], "提取" in fold(kind)
        batch = 6 if cost == 10 else 1
        echo = fold(kind) == fold("歷戰餘響")
        last, inside, echo_limit = 0, False, None

        def enough():
            """還打得起一次嗎。飾品提取先用沉浸器，用完才用體力。"""
            return extract and bool(self.free) or runs >= 0 and (self.power is None or self.power >= cost)

        while runs <= 0 or self.did < runs:
            if not (extract and self.free is None) and not enough():
                break
            want = min(batch, runs - self.did) if runs > 0 else batch
            if self.power is not None:
                want = max(1, min(want, self.power // cost))
            again = body.button(body.look(), W.AGAIN) if inside and want == last else None
            if again:
                body.tap(again)      # 次數一樣就直接再來一次
                body.sleep(1.0)
            else:
                if inside:
                    self._leave()
                self.read_power(self.guide("index"))
                if extract and self.free is None:       # 右上角沒看到沉浸器：選了飾品提取再看一次
                    self._category(kind)
                    body.until(lambda v: self.read_power(v) is not None and self.free is not None, 2)
                    self.free = self.free or 0
                if not enough():
                    break
                self._category(kind)
                if self.power is not None and not extract:
                    want = min(want, self.power // cost)
                left = self._enter(names, echo, .52 if extract or echo else .40)      # 這兩種上面有橫幅，清單比較矮，一次滑太多會跳過
                if left == 0:
                    self.used_up.add(kind)
                    self.run.say("歷戰餘響本週獎勵次數已用完，已略過")
                    break
                if left is not None:
                    limit = self.did + left
                    echo_limit = limit if echo_limit is None else min(echo_limit, limit)
                last, inside = self._extract() if extract else self._prepare(want), True
                if not last:
                    self.used_up.add(kind)
                    break
            if self._no_power() or not enough():
                break
            if not self._fight():
                self.run.say(f"{name} 打輸了，換下一個")
                break
            self.did += last
            if extract and self.free:
                self.free -= last
            elif self.power is not None:
                self.power -= last * cost
            self.run.say(f"{name}：{self.did}" + (f"/{runs} 次" if runs > 0 else " 次"))
            if echo_limit is not None and self.did >= echo_limit:
                self.used_up.add(kind)
                break
        self._leave()
        return self.did

    def _category(self, kind):
        want = fold(kind)
        for move in range(7):
            view = self.body.look()
            hits = [t for t in view.texts if t.x < view.w * .42 and (fold(t.text) == want or near(fold(t.text), want) > .85)]
            if hits:
                self.body.tap(hits[0])
                self.body.sleep(.9)
                return
            x, up = view.w * .26, move < 4
            self.body.drag(x, view.h * (.78 if up else .42), x, view.h * (.42 if up else .78), .5)
            self.body.sleep(.6)
        raise Stuck(f"生存索引裡找不到「{kind}」")

    def _is_place(self, key, wants):
        """這一行是不是要去的副本。「舊魘」「溟簇」這種字常常認錯一個，所以差一個字也算，但不能更像另一個副本。"""
        like = max(near(key, want) for want in wants)
        if like > .82 or any(want in key for want in wants):
            return True
        return like >= .74 and bool(self.places) and like > max((near(key, p) for p in self.places if p not in wants), default=0)

    def _enter(self, names, echo=False, far=.40):
        body, wants = self.body, [fold(n) for n in names]
        before = None
        left = None
        for _ in range(16):
            view = body.look()
            if echo:
                count = self._echo_left(view)
                if count == 0:
                    return 0
                if count is not None:
                    left = count if left is None else min(left, count)
            rows = [t for t in view.texts if t.x > view.w * .30 and t.y > view.h * .2]
            title = next((t for t in rows if self._is_place(fold(t.text), wants)), None)
            if title:
                # 「進入」和名稱差不多高（凝滯虛影），或在名稱下面一截（歷戰餘響一列有 150 高，差 75）；上一列的在名稱上面，不能按
                buttons = [t for t in rows if t.x > view.w * .62 and -25 < (t.y - title.y) / view.layout.unit < 95 and W.GO.match(fold(t.text))]
                if buttons:
                    body.tap(min(buttons, key=lambda t: abs(t.y - title.y)))
                    break
            # 排除倒數、浮窗計時和其他數字，讓已到底的清單能被認出來。
            now = tuple(fold(t.text) for t in rows if re.search(r"[\u3400-\u9fff]", t.text))
            if now == before:
                raise Stuck("副本清單不再變動，未能確認入口")
            before = now
            x = view.w * .55
            body.drag(x, view.h * .80, x, view.h * far, .5)
            body.sleep(.6)
        else:
            raise Stuck("找不到副本入口，請確認生存索引")
        end = clock.now() + 45
        while clock.now() < end:
            body.sleep(.8)
            view = body.look()
            if body.button(view, W.CHALLENGE, .7):
                return left
            kind_seen = self.respond.step(view)
            if kind_seen is None:
                # 傳送到副本門口：互動一下就會打開
                prompt = next((t for t in view.read("prompt") if t.h > 13 * view.layout.unit), None)
                body.hands.interact(prompt, body) if prompt else body.sleep(.6)
        raise Stuck("進不了副本")

    def _prepare(self, waves):
        """設定次數、按挑戰、按開始挑戰。回傳實際的次數。"""
        body = self.body
        view = body.look()
        u = view.layout.unit
        for _ in range(waves - 1):      # 進來時預設是 1 次
            body.aim((view.layout._x("R", 1214), 577 * u))
            body.sleep(.22)
        if not body.hit(W.CHALLENGE, seconds=3, last=True):
            raise Stuck("找不到「挑戰」")
        body.sleep(1.0)
        view = body.look()
        if view.has(W.USED_UP):         # 歷戰餘響每週次數用完，再打也沒有獎勵
            body.cancel(view)
            body.sleep(.8)
            self.run.say("這週的次數用完了")
            return 0
        if self._no_power(view):
            return waves
        start = body.until(lambda v: body.button(v, BEGIN, .7), 6)
        if start:
            body.tap(start)
            body.sleep(1.0)
        return waves

    def _extract(self):
        """飾品提取沒有「挑戰」那一步，直接開始；進場之後首領站在正前方，要自己走過去打。回傳打幾次。"""
        body, filled = self.body, False
        start = body.until(lambda v: body.button(v, BEGIN, .7), 8)
        if not start:
            raise Stuck("找不到「開始挑戰」")
        body.tap(start)
        end = clock.now() + 120                         # 讀取畫面不一定是黑的，慢的手機要一分鐘
        while clock.now() < end:
            body.sleep(.6)
            view = body.look()
            if view.fighting:
                return 1
            if self._no_power(view):
                self.free = 0
                return 1
            if view.has(W.EXTRACT_ASK):                 # 沒有排滿四個人、沒有存檔：都可以直接打
                body.confirm(view)
            elif view.has(W.EXTRACT_EMPTY):
                if filled:
                    raise Stuck("飾品提取的隊伍是空的，請先在遊戲裡排好一隊")
                filled = True
                self._first_team()
                start = body.until(lambda v: body.button(v, BEGIN, .7), 5)
                if start:
                    body.tap(start)
            elif self._arena(view):
                return self._charge()
        raise Stuck("進不了飾品提取的場地")

    def _arena(self, view):
        """人在飾品提取的場地裡：最左上角的地名是「差分宇宙」（編隊那一頁的標題比較右邊），有小地圖或首領的等級。"""
        lay, u = view.layout, view.layout.unit
        if view.fighting or self.body.button(view, BEGIN, .7):
            return False
        return (any(t.y < 45 * u and t.x1 < lay._x("L", 66) and W.EXTRACT_FIELD.match(fold(t.text)) for t in view.texts)
                and (view.map is not None or any(t.y < 110 * u and view.w * .25 < t.x < view.w * .75 and "等级" in fold(t.text) for t in view.texts)))

    def _retreat(self):
        """還在場地裡的話離開：左上角往左的箭頭，再按確認。留在裡面，後面的工作全部做不了。"""
        body, lay = self.body, self.body.layout
        for _ in range(3):
            view = body.look()
            if not self._arena(view):
                return
            body.tap((lay._x("L", 54), 70 * lay.unit))
            if body.until(lambda v: body.button(v, W.CONFIRM), 3):
                body.confirm()
            body.until(lambda v: v.dark or not self._arena(v), 4)
            body.sleep(1.5)

    def _charge(self):
        body = self.body
        for _ in range(7):                              # 一次走一小段，每段都揮一下，碰到就會開打
            body.hands.stick(0)
            body.sleep(.7)
            body.hands.release()
            body.hands.press("attack")
            body.sleep(1.3)
            view = body.look()
            if view.fighting or not self._arena(view) and body.until(lambda v: v.fighting or v.dark, 4):
                return 1
        self._retreat()
        raise Stuck("走到首領前面了，但是沒有打起來")

    def _first_team(self):
        """從來沒排過飾品提取的隊伍：用預設編隊的第一隊。"""
        body, lay = self.body, self.body.layout
        body.aim((lay._x("C", 548), 517 * lay.unit))
        if not body.hit(W.PRESET, seconds=4):
            raise Stuck("飾品提取的隊伍是空的，也打不開預設編隊")
        body.sleep(.8)
        body.aim((lay._x("L", 248), 110 * lay.unit))
        body.sleep(.6)
        body.back()
        body.sleep(1.0)

    def _no_power(self, view=None):
        view = view or self.body.look()
        if view.has(W.NO_POWER) and self.body.button(view, W.CANCEL):
            self.body.cancel(view)
            self.body.sleep(.8)
            self.power = 0
            self.run.say("開拓力不夠了（不會動用燃料和星瓊）")
            return True
        return False

    def _fight(self, minutes=15):
        """等戰鬥打完，停在結算頁。贏了回傳 True。"""
        end, began, idle = clock.now() + minutes * 60, False, 0
        while clock.now() < end:
            view = self.body.look()
            if view.fighting:
                began = True
                self.respond.step(view)
                continue
            if view.has(W.LOST):
                self.respond.step(view)
                return False
            if began and self.respond.stage_end(view):
                self.respond._fight_over()
                self.body.sleep(.6)
                return True
            if view.has(W.BAG_FULL):
                raise Stuck("遺器背包滿了，先整理再刷")
            seen = self.respond.step(view)
            idle = idle + 1 if seen is None else 0
            if idle > 5 and not began:       # 一直站在大世界，代表沒有真的進戰鬥
                return False
            if seen is None:
                self.body.sleep(.9)
            if seen in ("page", "unknown"):
                self.body.sleep(.8)
        raise Stuck("這場戰鬥太久沒結束")

    def _leave(self):
        view = self.body.look()
        button = next((t for t in reversed(view.texts) if t.y > view.h * .7 and W.LEAVE_STAGE.match(fold(t.text))), None)
        if button:
            self.body.tap(button)
            self.body.sleep(2.0)
        self._retreat()
        self.home()

"""活動代打：常時傳略、角色試用、限時活動都用同一套。

先處理可辨識的活動階段與棋盤，其他畫面交給共用流程。無法判斷時請 AI 或玩家協助。
清單活動回讀剩餘獎勵，從分頁直接進入時另計已確認的領獎畫面。
"""
import json
from pathlib import Path

import numpy as np

from . import archive, birds, clock, event_steps, focus
from . import words as W
from .agent import Agent
from .body import PlayerDecision, Stuck
from .deployment import Deployment, battling, finish_button, finished, hero_choice, inside, leave, round_button, settlement
from .event_steps import page_key, unavailable
from .feedback import Screen
from .market import Market
from .respond import reward_choice, reward_receipt
from .words import fold, near

# 被困在活動專用的場景時，選單裡離開的按鈕
LEAVE = W.Words("離開", "退出", "離開遊戲", "離開關卡", "退出關卡", "離開挑戰", "退出挑戰", "結束挑戰", "返回大世界", "離開活動", "結束探索", "暫離")
# 離開後只確認明確詢問退出的彈窗，不把任何「確認」當成離開。
LEAVE_ASK = tuple(fold(prefix + action) for prefix in ("是否", "確認", "確定", "請確認", "請確定")
                  for action in ("離開", "退出", "結束挑戰", "返回大世界", "暫離", "結束探索"))
LEAVE_YES = W.Words("確認", "確定")
# 點了不會前進、或會離開活動的字
AWAY = W.Words("商店", "兌換商店", "規則說明", "玩法說明", "圖鑑", "分享", "重置", "重新開始", "放棄", "撤退", "結束", "退出", "暫離", "設定", "統計", "返回",
               "排行榜", "好友", "邀請", "連線", "歷史紀錄")
MINUTES = 70                # 一個活動一次最多玩多久
CHECK = 15                  # 每隔幾分鐘回清單看一次剩多少
TIMED = "限時活動。先按前往參與，把還沒完成的關卡或任務做完，再回活動頁領獎。"
LONG_GAMES = W.Words("貨幣戰爭", "差分宇宙", "模擬宇宙", "黃金與機械", "寰宇蝗災", "不可知域", part=True)
EMPTY_TEAM = W.Words("尚未選擇角色", "未選擇出戰角色", "尚未編入角色")
LIST_MODAL = W.Words("確認", "確定", "取消", "同意", "拒絕", "好的", "知道了", "我知道了", "接受", "稍後", "暫不")
MATCH_SPEED = {fold(s) for s in ("點選空白加速", "點擊空白加速", "點選空白處加速", "點擊空白處加速")}
LIST_GO = {fold(s) for s in ("前往", "立即前往", "前往參與", "前往挑戰", "前往活動", "前往體驗", "前往試用", "立即參與", "參與活動")}


class Skip(Exception):
    """這個活動這次做不下去了，原因給玩家看。"""


def load_tips(folder):
    path = Path(folder) / "events.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


class Play:
    patience = 3                   # 看不懂的手機畫面先等幾輪，再當成沒有按鈕可以按

    def __init__(self, body, quests, helper=None, notes=None, tips=(), names=()):
        self.body, self.run, self.quests = body, body.run, quests
        self.respond = quests.respond
        self.agent = Agent(body, helper, notes)
        self.tips, self.names = tips, names      # names：所有角色的名字，貨幣戰爭的商店要認
        self.titles = {fold(t["name"]) for t in tips}
        self.alone = False         # 上次請玩家玩沒有人理，後面就不要等太久
        self.interruptions = 0
        self.unclear = 0
        self.home, self.reopen = self.on_list, self.open_list      # 現在玩的活動在哪一張清單上
        self.known = {}            # 這次從清單上讀到的所有活動：{archive: [...], focus: [...]}
        self.gains = 0             # 看到幾次「獲得物品」
        self.unverified = False    # 沒進去或讀不到結果的活動，下次仍可重試
        self.doubts = set()        # 這次執行裡沒能確認做完了沒的活動
        self.book, self.entry = notes if notes is not None else {}, None      # 存檔的筆記；這次是從哪一格圖示進去的

    # ---- 常時傳略清單 ----

    @staticmethod
    def on_list(view):
        # 旅程焦點左欄也有「常時傳略」，倒數與下一列標題可能正好排成一張卡。
        return not view.has(W.FOCUS_SIGN) and (
            view.has(W.ARCHIVE_SIGN) or view.has(W.ARCHIVE) and bool(archive.read(view)))

    def open_list(self):
        """打開「常時傳略」。入口的位置會跟著版本和回歸活動變，自己找不到就請 AI 或玩家帶一下路。"""
        for attempt in range(2):
            if self.reach():
                return
            if self.body.look().map is not None:        # 人好好的在大世界，是入口找不到，不是被困住
                break
            if attempt == 0:
                self._escape()
        if self._lead("打開「常時傳略」清單（大世界右上角的回歸圖示 → 循星歸程 → 常時傳略）", self.on_list):
            return
        if self.alone:
            raise Stuck("找不到「常時傳略」")
        def ready():
            try:
                return self._arrived(self.body.look(), self.on_list)
            except PlayerDecision:
                return False              # 玩家正在處理彈窗，不能提早結束等待

        try:
            self.run.ask("找不到「常時傳略」，請你打開那一頁，我看到就會接著跑", ready, minutes=3)
        except PlayerDecision:
            raise
        except Stuck:
            self.alone = True
            raise Stuck("找不到「常時傳略」") from None
        if not self._arrived(self.body.look(), self.on_list):
            raise Stuck("還沒確認打開「常時傳略」，下次再試")  # 按繼續不代表頁面已經切換

    def reach(self):
        """走到「常時傳略」。每一步都先看現在停在哪一頁再決定怎麼走，所以玩家幫忙打開了、或跳出別的頁面，都能接著走。"""
        body, doors, taps, guided = self.body, self._doors(), 0, False
        for _ in range(26):
            view = self._clear()
            listed, focused = self.on_list(view), self.on_focus(view)
            if listed or focused:
                self._list_guard(view)
            if view.dim:
                return False                # _clear 已等到上限，仍在讀取不能點背景
            if view.dark or view.fighting or view.more or ((listed or focused) and view.map is not None):
                body.sleep(.5)              # 清單文字仍在，但有世界、戰鬥或對話，等真正換頁
                continue
            if listed:
                if self.entry:
                    self.book["回歸入口"] = self.entry          # 記住是哪一格，下次先按它
                return True
            if view.map is not None and not self.respond._popup(view):
                self._list_guard(view)  # 暗色彈窗不一定被亮色面板偵測到
                door = next(doors, None)
                if door is None:
                    return False
                door()
                continue
            # 活動內頁左上角也寫著「常時傳略」，那是頁名，反覆點它無法回清單。
            tab = next((t for words in (W.ARCHIVE, W.ARCHIVE_DOOR) for t in view.texts
                        if words.match(fold(t.text)) and not (
                            view.layout.name == "touch" and t.x < view.w*.38 and t.y < view.h*.1)), None)
            if tab and taps < 5:
                self._list_guard(view)
                taps += 1
                body.tap(tab)
                body.sleep(1.5)
                continue
            progress = view.find(W.PROGRESS) if not guided else None
            if progress:                                        # 活動頁上面的「獎勵進度」通到獎勵指南
                self._list_guard(view)
                guided = True
                body.tap(progress)
                body.sleep(1.6)
                continue
            if self.respond.step(view) in ("page", "unknown"):
                body.back(view)
                body.sleep(1.1)
        return self._arrived(body.look(), self.on_list)

    def _doors(self):
        """大世界上可能通到清單的入口，一個一個試：藍圈圖示、上次成功的那一格、它附近的幾格，再來是活動頁和手機選單。"""
        tried, touch = set(), self.body.layout.name == "touch"

        def slot(number):
            tried.add(number)
            self.entry = None
            # 圖示候選可能是在上一張大世界畫面找到的。真正點按前重新看，
            # 不沿用已離開、仍在轉場、或晚到的付款／選擇頁面。
            fresh = self.body.look()
            self._list_guard(fresh)
            lay = fresh.layout
            if (lay.name != "touch" or fresh.map is None or fresh.dark or fresh.dim
                    or self.respond._popup(fresh)):
                return
            if self.body.tap((lay._x("R", number), 40 * lay.unit), strict=True):
                self.entry = number
                self.body.sleep(1.8)

        def other(menu):
            self.entry = None
            try:
                self.open_events(menu)
            except PlayerDecision:
                raise
            except Stuck as slow:
                self.run.say(str(slow))  # 回到外層重新辨識畫面後再試下一個入口

        for pick in (lambda: self._comeback(self.body.view), lambda: self.book.get("回歸入口"), lambda: 667, lambda: 736, lambda: 598):
            number = pick() if touch else None
            if number and number not in tried:
                yield lambda number=number: slot(number)
        yield lambda: other(False)
        yield lambda: other(True)

    @staticmethod
    def _comeback(view):
        """回歸玩家的主畫面上方會多一個藍色圓框的圖示，直接通到「循星歸程」。回傳它在哪一格，沒有是 None。
        上方那排圖示每個隔 69，所以一格一格看。圓框左半邊被白色的列車蓋住，只看右半邊；後面的景色也可能是藍的，
        所以要圈上比圈內、圈外都亮才算（119 張真畫面都認得，別的圖示沒有認錯）。"""
        lay, u = view.layout, view.layout.unit
        if lay.name != "touch":
            return None
        image, turn = view.image.astype(np.int16), np.radians(np.arange(-70, 71, 7))
        best = (0.0, None)
        for slot in (598, 667, 736, 805):
            cx, cy = lay._x("R", slot), 40 * u

            def at(dx, dy, r):
                xs = np.clip((cx + (dx + r * np.cos(turn)) * u).round().astype(int), 0, view.w - 1)
                ys = np.clip((cy + (dy + r * np.sin(turn)) * u).round().astype(int), 0, view.h - 1)
                return image[ys, xs]
            for dx in (-3, -1.5, 0, 1.5, 3):
                for dy in (-3, -1.5, 0, 1.5, 3):
                    for r in (19, 20.5, 22):
                        on, inside, outside = at(dx, dy, r), at(dx, dy, r - 5.5), at(dx, dy, r + 5.5)
                        light = on[:, 1] + on[:, 2]
                        blue = (on[:, 2] > 150) & (on[:, 1] > 125) & (on[:, 2] - on[:, 0] > 35)
                        edge = (light - inside[:, 1] - inside[:, 2] > 40) & (light - outside[:, 1] - outside[:, 2] > 25)
                        best = max(best, (float((blue & edge).mean()), slot), key=lambda v: v[0])
        return best[1] if best[0] >= .6 else None

    def _event_entry_view(self, require_menu=False):
        """入口按鍵與選單點擊都要等新畫面；晚到彈窗每一幀照樣攔截。"""
        for attempt in range(4):
            if attempt:
                self.body.sleep(.5)
            view = self.body.look()
            self._list_guard(view)
            if not (view.dark or view.dim or view.fighting or view.more) and (not require_menu or view.map is None):
                return view
        raise Stuck("活動入口仍在讀取或選單尚未打開，下次再試")

    def open_events(self, menu=False):
        """從大世界打開活動頁（旅情事記）。上方那排圖示的位置會變，按不到就改從手機選單進去。"""
        body = self.body
        self._event_entry_view()
        if not menu:
            body.hands.open("event")
            body.sleep(1.6)
            return
        body.hands.open("menu")
        body.sleep(1.3)
        view = self._event_entry_view(require_menu=True)
        if self.on_list(view) or self.on_focus(view):
            return
        door = view.find(W.EVENT_MENU)
        if door:
            body.tap(door)
            body.sleep(1.6)
        else:
            self.respond.home(20)

    @staticmethod
    def _list_ready(view):
        """清單標題還在，但畫面同時顯示大世界、戰鬥、對話或轉場時，不能操作清單。"""
        return view.map is None and not (view.dark or view.dim or view.fighting or view.more)

    def _arrived(self, view, test):
        """帶路的到達判斷與直接入口一樣，不能隔著彈窗讀背景，也不能把大世界或轉場當清單。"""
        self._list_guard(view)
        return self._list_ready(view) and test(view)

    def _lead(self, goal, test, turns=10):
        """請 AI 帶路到活動清單。"""
        if not self.agent.ready:
            return False
        self.agent.start(goal, goal, "只要走到那一頁就好，不要做別的事。")
        for _ in range(turns):
            view = self.body.look()
            if self._arrived(view, test):
                return True
            if view.dark or view.dim:
                self.body.sleep(.5)
                continue
            if self.respond.step(view) in (None, "page", "unknown") and self.agent.turn(view):
                break
        return self._arrived(self.body.look(), test)

    def _scroll(self, read, view, down=True, shift=0):
        for attempt in range(3):
            if attempt:
                view = self._list_view(read)  # 手勢沒送出；核對最新頁面再重試
            u = view.layout.unit
            x = view.w / 2 + (106 + shift) * view.layout.zoom * view.h / 720
            low, high = 590 * u, 300 * u      # 一次捲不到一張半，才不會有卡片每次都只露出一截
            if self.body.drag(x, low if down else high, x, high if down else low, .6) is not False:
                self.body.sleep(.8)
                return
            self.body.sleep(.3)
        raise Stuck("活動清單捲動手勢未送出，尚未確認全部清單")

    def _clear(self):
        """看一眼；頁面上蓋著轉圈圈的讀取時先等它過去，那時候捲不動也點不到。"""
        for _ in range(40):
            view = self.body.look()
            if view.dark or view.dim:
                self._list_guard(view)       # 讀取標記可能和晚到的付款或確認同時存在
            if not view.dim:
                break
            self.body.sleep(.5)
        return view

    def _list_guard(self, view):
        """清單或入口文字仍在不代表能操作背景；不把獎勵列圖示當對話，也不代按遮住頁面的問句。"""
        center = (view.w * .2, view.h * .2, view.w * .8, view.h * .95)
        texts = view.read(center)
        raw = "".join(t.text for t in texts)
        whole = fold(raw)
        if (W.payment(texts) or W.asks_to_pay(raw) or W.consent(whole, "")
                or W.unsafe_confirmation(whole) or W.event_cost(whole, texts)
                or reward_choice(view) or reward_receipt(view)
                or view.has(LIST_MODAL, area=(center[0], view.h * .35, center[2], center[3]))
                # 大世界的互動提示也會被當成 options；真的中央彈窗仍要停。
                or view.options and not view.close and (view.map is None or self.respond._popup(view))):
            raise PlayerDecision("活動頁面上有付款、領獎或不明選擇，請你處理")

    def _list_view(self, read):
        """換頁和讀取時先等標題，不能在別的頁面繼續捲。"""
        check = self.on_focus if read is focus.read else self.on_list
        for attempt in range(3):
            if attempt:
                self.body.sleep(.5)
            view = self._clear()
            self._list_guard(view)           # 就算還沒看見清單標題，也不能略過不明彈窗
            if view.dim:
                break
            if self._list_ready(view) and check(view):
                return view
        raise Stuck("畫面已離開活動清單或仍在讀取，先停止捲動")

    def _glide(self, read, down=True):
        """一次捲一段，每停一次就交出 (畫面, 讀到的)，一直到清單最下面（down=False 是最上面）。
        右邊有捲軸就看捲軸，確定真的到底；沒有捲軸的清單，捲了沒有動就是到底了。"""
        before, where, same, trust, close = None, None, 0, True, 0
        for _ in range(60):
            view = self._list_view(read)
            found = read(view)
            yield view, found
            u, bar = view.h / 720, view.scroll if trust else None
            if bar:
                # 長的清單，捲軸差 5 格就是差半張卡片，所以快到底時再多捲一次
                gap = (bar[3] - bar[1] if down else bar[0] - bar[2]) / u
                close += gap <= 5
                if gap <= 1 or close > 1:
                    return
            moved = before is None or self._slid(before, found, u)
            if bar and where is not None:
                if abs(bar[0] - where) >= 2 * u:
                    moved = True
                elif moved:                    # 卡片動了它沒動，那不是捲軸
                    trust, bar = False, None
            same = 0 if moved else same + 1
            if same >= (4 if bar else 2 if down else 1):
                if bar:
                    self.run.keep(view, "捲不動的清單", again=True)
                    raise Stuck("清單捲到一半就捲不動了")
                return
            before, where = found, bar[0] if bar else None
            self._scroll(read, view, down, (0, 0, 150, -330)[same])
        raise Stuck("活動清單太長，還沒讀完")

    @staticmethod
    def _slid(old, new, u):
        """前後兩次讀到的，位置有沒有變。"""
        # 同名活動可能連續出現四次。逐列對照，不能拿第一列和第四列相比。
        def positions(rows):
            found = {}
            for row in rows:
                found.setdefault(row.key, []).append(row.y)
            return found
        a, b = positions(old), positions(new)
        shared = a.keys() & b.keys()
        if not shared:
            return bool(old or new)
        return any(len(a[k]) != len(b[k]) or any(abs(x - y) > 8 * u for x, y in zip(sorted(a[k]), sorted(b[k])))
                   for k in shared)

    def _top(self, read=archive.read):
        for _ in self._glide(read, down=False):
            pass

    def read_list(self):
        """從頭捲到尾讀一遍，回傳所有還有星瓊的活動。"""
        self.run.say("打開「常時傳略」，把活動清單讀一遍")
        self.open_list()
        self._top()
        known = []
        for view, cards in self._glide(archive.read):
            archive.merge(known, cards)
        self.run.keep(self.body.view, "常時傳略")
        if not known and archive.any_card(self.body.view):      # 不要把「讀不出來」說成「都拿完了」
            raise Stuck("「常時傳略」打開了，可是上面的卡片一張都讀不出來")
        self.run.say(f"常時傳略還有 {len(known)} 個活動，共 {sum(c.left for c in known)} 星瓊")
        self.known[archive] = known
        return known

    def find(self, card):
        """在清單上找到這個活動，停在看得到它的地方。找不到（做完會消失）回傳 None。"""
        page = focus if isinstance(card, focus.Timed) else archive
        self.open_home(card)
        others = [o for o in self.known.get(page, ()) if o.key != card.key]
        split = page is focus and any(o.key == card.key and (o.state == "locked") != (card.state == "locked")
                                      for o in self.known.get(page, ()))

        def like(c):
            """像不像要找的那張；更像清單上另一張的就不是它。"""
            if page is focus and (split and not c.state or c.state and (c.state == "locked") != (card.state == "locked")):
                return 0
            mine = page.like(c, card)
            return mine if mine == 1 or all(page.like(c, o) < mine for o in others) else 0
        best = lambda cards: max(((like(c), c) for c in cards), key=lambda v: v[0], default=(0, None))
        score, hit = best(page.read(self._list_view(page.read)))      # 剛從活動回來的話，多半就在眼前
        if score >= .9:
            return hit
        rough = 0
        for least in (.9, .1):               # 先找字幾乎都對得上的；整份都沒有、但有一張有點像，才回頭去找那張
            self._top(page.read)
            seen, unreadable = {}, False
            scanned = []
            for view, cards in self._glide(page.read):
                if split:
                    focus.merge(scanned, cards)  # 只能從頂部依序讀取分區，不能在半途猜測
                score, hit = best(cards)
                if score >= least and score >= rough:
                    return hit
                rough = max(rough, score)
                if page is archive:
                    seen.update((c.key, c) for c in cards)
                    unreadable |= not cards and archive.any_card(view)
            if not rough:
                # 常時活動做完會消失。其餘卡片也漏讀時不能證明這張已經做完。
                # 捲到不同位置再讀一次，40 張裡總有一兩張差一個字，所以認得出是同一張就算讀到了，也容許少數幾張讀不出來。
                # 前面沒能確認的（可能早就做完、不在清單上了）不算，不然後面做完的每一張都會跟著沒辦法確認
                if page is archive and self.known.get(page) and not unreadable:
                    rest = [o for o in others if o.left and o.key not in self.doubts]
                    lost = sum(o.key not in seen and not any(page.like(o, c) for c in seen.values()) for o in rest)
                    self._absent = lost <= len(rest) // 10
                break
        return None

    # ---- 旅程焦點（限時活動） ----

    @staticmethod
    def on_focus(view):
        return view.has(W.FOCUS_SIGN)

    def open_focus(self):
        """打開「旅程焦點」：和「常時傳略」同一頁，左邊最上面那個分頁。找不到回傳 False。"""
        if self._arrived(self.body.look(), self.on_focus):
            return True
        self.open_list()
        for attempt in range(3):
            view = self._clear()
            if self._arrived(view, self.on_focus):
                return True
            if view.dim:
                return False
            if not self._list_ready(view):
                self.body.sleep(.5)
                continue
            u, near_by = view.layout.unit, view.find(W.ARCHIVE)
            door = view.find(W.FOCUS) or near_by and near_by.y > 150 * u and (near_by.x, near_by.y - 91 * u)      # 分頁每個隔 90，它就在常時傳略上面一格
            if not door:
                return False
            self.body.tap(door)
            self.body.sleep(1.6)
        return self._arrived(self.body.look(), self.on_focus)

    def read_focus(self):
        """限時活動從頭讀到尾。回傳 ([活動], {'星瓊': (拿了, 一共), …}, 沒讀完的原因)；沒有這一頁是 ([], {}, "")。"""
        if not self.open_focus():
            return [], {}, ""
        known, sums, why = [], {}, ""
        try:
            self._top(focus.read)
            for view, rows in self._glide(focus.read):
                sums = {**focus.totals(view), **sums}
                focus.merge(known, rows)
        except PlayerDecision:
            raise
        except Stuck as problem:                # 上面的總數和已經讀到的還是有用
            if not sums and not known:
                raise
            why = str(problem)
        self.run.keep(self.body.view, "旅程焦點")
        if not known and any(full > got for got, full in sums.values()):
            why = why or "上面的活動一個都讀不出來"
        active = [row for row in known if row.state != "locked" and row.left]
        left = sum(row.left for row in active if row.unit == focus.JADE)
        self.run.say(f"限時活動讀到 {len(active)} 個可領進度，還有 {left} 星瓊")
        self.known[focus] = known
        return known, sums, why

    def open_home(self, card):
        """回到這個活動所在的那張清單。"""
        if not isinstance(card, focus.Timed):
            self.open_list()
        elif not self.open_focus():
            raise Stuck("找不到「旅程焦點」")

    # ---- 玩一個活動 ----

    def tip(self, title):
        key = event_steps.canonical(title)

        def score(tip):
            name = fold(tip["name"])
            return (name == key, name in key, near(name, key))

        best = max(self.tips, key=score, default=None)
        if best and (fold(best["name"]) in key or score(best)[2] > .8):
            return best
        return {}

    def activity_type(self, title):
        """攻略沒讀到、或標題加上賽季名稱時，仍要遵守長期玩法的開關。"""
        if LONG_GAMES.match(fold(title)):
            return "長期"
        return self.tip(title).get("type")

    def event(self, card, minutes=MINUTES):
        """玩清單上的一個活動（常時傳略或限時的都一樣），回傳 (拿到多少星瓊, 還剩多少, 說明)。"""
        tip, first = self.tip(card.title), card.left
        timed = isinstance(card, focus.Timed)
        self.home, self.reopen = (self.on_focus if timed else self.on_list), lambda: self.open_home(card)
        self.run.say(f"開始玩「{card.title}」，還有 {card.left} 星瓊")
        self.unverified = self._left_list = False
        entered, unchanged, best = False, 0, first

        def refresh():
            """限時要有同種獎勵的分數。常時要確實離開過清單，並且連續兩遍都確認卡片消失。"""
            absent = 0
            for attempt in range(2):
                if attempt:
                    self.body.sleep(.6)
                self._absent = False
                fresh = self.find(card)
                if fresh is None:
                    if entered and self._left_list and not timed and self._absent:
                        absent += 1
                    continue
                if timed:
                    if not focus.like(card, fresh) or not fresh.full:
                        continue
                elif not fresh.left:  # 卡片還在，數字卻漏讀
                    continue
                card.left, card.state = min(card.left, fresh.left), fresh.state or card.state
                return fresh
            if absent == 2:
                card.left = 0
                return None
            self.unverified = True
            raise Skip("沒能確認剩餘獎勵，保留進度下次再試")

        def enter():
            """回到清單看進度，再進去一次。做完了回傳 False。"""
            nonlocal entered, unchanged, best
            for attempt in range(2):
                fresh = refresh()
                if not card.left:
                    return False
                if card.state == "locked":
                    raise Skip("前置條件還沒完成，暫時不能玩")
                if not attempt and entered:
                    unchanged = 0 if card.left < best else unchanged + 1
                    if unchanged >= 3:
                        raise Skip("進去三次都沒有拿到新的獎勵")
                if self.body.tap((fresh.x, fresh.y), strict=True):  # 玩家接手後必須重新找卡片
                    best, entered = card.left, True
                    self.body.sleep(2)
                    return True
            self.unverified = True
            raise Skip("沒有點進活動，下次再試")

        try:
            why = self._loop(card.title, tip.get("how", TIMED if timed else ""), enter, lambda: card.left, minutes)
        except PlayerDecision:
            raise  # 仍在玩家的選擇頁，不能回清單對進度或試著離開活動
        except (Skip, Stuck) as stop:
            why = str(stop)
        if not entered or not self._left_list:
            self.unverified = True
        if card.left and entered and not (self.unverified and why):
            for attempt in range(2):          # 最後再看一次剩多少，玩到一半也算得出拿了多少
                try:
                    refresh()
                    break
                except Skip as stop:
                    why = str(stop)
                    break
                except PlayerDecision:
                    raise
                except Stuck:
                    if attempt:
                        raise                 # 連清單都回不去，後面的活動也不用試了
                    self._escape()
        if self.unverified:
            self.doubts.add(card.key)
        got = first - card.left
        self.run.say(f"「{card.title}」拿到 {got} 星瓊" + (f"，還剩 {card.left}（{why}）" if card.left else "，全部拿完了"))
        return got, card.left, why if card.left else ""

    def page(self, title, how, enter, minutes=25):
        """玩清單以外的活動（角色試用、限時活動）：沒有剩餘星瓊可以看，做到沒有按鈕可以按為止。"""
        self.unverified = False
        try:
            why = self._loop(title, how, enter, None, minutes)
            if why:                         # 到了時間上限，未必已經玩完
                self.unverified = True
            return why
        except PlayerDecision:
            raise
        except Stuck as stop:
            self.unverified = True          # 畫面或操作失敗，不可當成無新獎勵而休息三天
            return str(stop)
        except Skip as stop:
            return str(stop)

    def match(self, title, how, minutes, enter):
        """貨幣戰爭打一場，整場打完就回來。enter() 走到貨幣戰爭的首頁。回傳 (打完了沒, 沒打完的原因)。"""
        try:
            why = self._loop(title, how, enter, None, minutes, once=True)
            return not why, why
        except PlayerDecision:
            raise
        except (Skip, Stuck) as stop:
            return False, str(stop)

    def _loop(self, title, how, enter, left, minutes, once=False):
        """once：打完一整場貨幣戰爭就停。"""
        body, respond = self.body, self.respond
        self.unclear = 0
        # 貨幣戰爭一場裡到處是大招特寫和過場，畫面上好幾秒都沒有認得的字：多等一下，不能因為這樣就放棄整場
        self.patience = 12 if once else type(self).patience
        deployment = Deployment(body, Market(body, self.names) if self.names else None)
        respond.market = bool(self.names)
        self.interruptions = 0
        self.bird_last, self.bird_wait, self.bird_moves = None, 0, 0
        turn_rule = event_steps.turn_rule(title)
        self.turn_wait = 0
        self.dice_active, self.dice_sent, self.dice_other, self.dice_wait = False, False, 0, 0
        self.action_sent, self.action_clear, self.action_wait = False, 0, 0
        self.league_sent, self.league_wait = None, 0
        self.final_sent, self.final_wait = False, 0
        self.agent.start(title, f"在活動「{title}」裡拿到所有還沒拿的星瓊", how)
        self.quests.kind, self.quests.name, self.quests.goal = "event", title, ""
        self.quests._fresh()
        self.tried, self.pokes, self.sign, self.same, self.lost, self.idle = {}, {}, "", 0, 0, 0
        respond.event = True
        self.quests.untrack()                 # 之後左上角出現的任務目標就一定是這個活動的
        end = clock.now() + minutes * 60
        check, scenes, asked = clock.now() + CHECK * 60, 0, 0.0
        since_reward = respond.fights
        # 清單或旅程焦點有時會把賽季／常駐後綴接在活動名後面；本活動固定四場，
        # 若只用完整相等會在第三場結束後誤判成一般活動並提前停止。
        fight_limit = 4 if fold("磐岩鎮超級聯賽") in event_steps.canonical(title) else 3
        self.limited, last, again = not left, "", 0
        showing_receipt = False
        match_battle, animation_waits, list_waits = False, 0, 0
        try:
            if not enter():
                return "尚未進入貨幣戰爭" if once else ""
            while clock.now() < end:
                view = body.look()
                if deployment.market and deployment.market.notice_pending:
                    # 購買前後遇到已知說明：直到重見原頁都交給商店防護，不猜按或代玩家離開。
                    deployment.step(view)
                    continue
                if deployment.notice_taps and deployment.past_notice(view):
                    deployment.notice_taps = 0
                if deployment.notice_taps and not round_button(view) and not finish_button(view):
                    # 多頁奇遇之間可能一時看不到棋盤或標題，不能退回一般空白試按。
                    if not deployment.step(view):
                        deployment._wait()
                    continue
                if deployment.opening_hero is not None or deployment.moving is not None:
                    # 補位或切換到光環頁時，可能先看到半張畫面、單獨的「確認」或教學箭頭。
                    self._prepare(deployment, view)
                    continue
                if left and self.home(view):
                    protection = respond.protect_prompt(view, view.joined())
                    if protection:
                        if protection == "terms":
                            respond.leave_to_player()
                        continue
                    self._list_guard(view)
                    if not self._list_ready(view):
                        list_waits += 1
                        if list_waits > 12:
                            self.unverified = True
                            raise Skip("活動清單還在換頁或有戰鬥／對話，保留進度下次再試")
                        body.sleep(.6)
                        continue
                    list_waits = 0
                    pick = self._button(view, "清單")       # 點卡片後可能先在旁邊開一塊說明，上面有「前往」
                    if pick:
                        self._press_button(pick, "清單", strict=True)
                        body.sleep(1.8)
                        continue
                    # 回到清單了：有進展就再玩，連續沒有進展就算了
                    if not enter():
                        return ""
                    self.tried.clear()
                    continue
                list_waits = 0
                if left and not view.dim and not view.dark:
                    self._left_list = True
                if event_steps.is_birds(title) and self._bird_turn(view):
                    continue
                if turn_rule and self._activity_turn(view, turn_rule):
                    continue
                if round_button(view):
                    # 殘留在讀取或未知彈窗背後的結果，不可落到一般確認、領獎或 AI 試按。
                    if not settlement(view):
                        deployment.step(view)  # 暗淡有界等待；未知選擇交玩家
                        continue
                    if respond.fight_since and view.has(W.WON):
                        respond.wins += 1
                    respond._fight_over()
                    kind = "deployment"
                elif deployment.market and Market.known_choice(view):
                    # 標題仍可見的淡入選擇頁／不明確認，不能退回共用的確認或試按。
                    if not Market.choice(view):
                        deployment.step(view)
                        continue
                    respond._fight_over()
                    kind = "deployment"
                elif once and finish_button(view):
                    # 結算文字可能殘留在淡入、收據或未知確認背後，先隔離再交專用流程。
                    self._escape_guard(view)
                    if view.dark or view.dim:
                        body.sleep(.6)
                        continue
                    if not finished(view):
                        raise PlayerDecision("無法確認貨幣戰爭結算畫面，請你處理")
                    respond._fight_over()
                    kind = "deployment"
                elif once and match_battle and self._match_transition(view):
                    # 已看過本場戰鬥；大招特寫／回合動畫可能連續幾秒沒文字。
                    # 在共用 scene（第二張空畫面會試按 advance）之前分流，只等，不猜按。
                    animation_waits += 1
                    if animation_waits > 12:
                        raise Skip("戰鬥動畫後一直看不到明確畫面，保留本場進度")
                    body.sleep(.6)
                    continue
                else:
                    kind = respond.step(view)
                match_battle = (kind == "fight" or match_battle and kind == "blank"
                                and any(fold(t.text) in MATCH_SPEED for t in view.texts))
                animation_waits = 0
                receipt = kind == "blank" and reward_receipt(view)
                if receipt and not showing_receipt:
                    self.gains += 1
                    since_reward = respond.fights
                showing_receipt = receipt
                if kind not in ("page", "unknown", "scene", "game"):
                    self.unclear = 0
                # 先處理可辨識的棋盤和結算，不能讓通用的「出戰」搶在補位前面。
                if kind == "deployment":
                    self._prepare(deployment, view)
                    self.idle = self.same = scenes = 0
                    since_reward = respond.fights         # 一場裡面要打很多輪，不是連打幾場都沒有獎勵
                    if once and deployment.over:
                        # 只送出返回不等於已回首頁；等待逐幀核對後才能記成打完。
                        from .weekly import Weekly

                        home = body.until(Weekly._checked(lambda v: v if Weekly._home(v) else None), 10)
                        return "" if home else "已看到結算，但尚未確認返回貨幣戰爭首頁"
                    continue
                if left and kind == "page" and clock.now() > check:
                    # 一直在重打已經過的關卡也不會有新的星瓊，所以每隔一陣子回清單對一次
                    check = clock.now() + CHECK * 60
                    self.run.say("回清單看一下進度")
                    self.reopen()
                    continue
                # 畫面字很少、又一直點不動的不是劇情，多半是小遊戲
                scenes = scenes + 1 if kind == "scene" else 0
                if kind == "scene" and scenes < 5:
                    continue
                if kind is None:
                    self._world(view, enter)
                elif kind in ("page", "unknown", "scene", "game"):
                    # 只在準備重打前檢查已結算的場數。技能動畫不是新戰鬥，第四場後仍能領獎。
                    if not left and kind == "page" and respond.fights - since_reward >= fight_limit:
                        pick = self._button(view, page_key(view))
                        if not pick or not W.takes(fold(pick.text)):
                            raise Skip(f"連打{fight_limit}場都沒有新獎勵")
                    self._page(view, title)
                elif (kind == "fight" and self.agent.ready and clock.now() > asked
                      and clock.now() - respond.fight_since > (240 if deployment.before else 90)):       # 貨幣戰爭的頭目本來就要打很久
                    asked = clock.now() + 60         # 打太久了，請 AI 看看是不是其實在等人操作
                    self._ask_agent(view)
                elif kind == "terms":
                    respond.leave_to_player()
                elif kind == "lost":
                    self.lost += 1
                    if self.lost == 2 and self.quests.on_loss:
                        self.quests.on_loss()
                    if self.lost >= 4:
                        raise Skip("打輸四次，隊伍要再養一下")
                else:
                    self.idle = self.same = 0
                    if kind in ("fight", "blank", "stage"):
                        self.tried.clear()       # 打完一場或領到東西了，同一個按鈕可以再按
                again = again + 1 if kind == last and kind in ("confirm", "refuse", "tutorial", "blank", "choose", "stage", "skip") else 0
                last = kind
                if again > 20:
                    raise Skip("同一個視窗一直跳出來")
            if deployment.opening_hero is not None:
                raise PlayerDecision("活動時間到了，主角和光環請你決定")
            if deployment.moving is not None:
                raise PlayerDecision("活動時間到了，補位結果尚未確認")
            return f"這次先玩到這裡（{minutes} 分鐘）"
        finally:
            respond.event = respond.market = False
            body.hands.release()

    @staticmethod
    def _match_transition(view):
        """只供已辨識本場貨幣戰爭戰鬥後使用；未知動畫不讓通用場景試按。"""
        if view.layout.name != "touch" or view.map is not None:
            return False
        if view.fighting or battling(view):
            return False                       # 看得到暫停鈕或最上面那一條就是還在打，戰場再暗也不是過場
        if view.dark or view.dim:
            return True
        if inside(view):
            return False
        # 清楚的敗北、重連、獎勵頁由原流程辨識與防護，沒有改共用回應。
        if (view.has(W.LOST, W.AGAIN_ASK) or reward_choice(view)
                or reward_receipt(view) and view.has(W.BLANK)):
            return False
        Play._escape_guard(view)
        if view.has(LIST_MODAL) or view.options:
            raise PlayerDecision("貨幣戰爭的戰鬥動畫後出現不明確認，請你處理")
        # 已辨識的明確空白繼續提示（含空白加速）原本就能由 Responder 處理。
        return not view.has(W.BLANK)

    @staticmethod
    def _unsafe_turn(view):
        whole = view.joined()
        return (view.dark or view.dim or view.fighting or view.map is not None or view.options and not view.close or view.more
                or W.consent(whole, "") or W.unsafe_confirmation(whole) or W.event_cost(whole, view.texts) or W.deal(whole)
                or view.has(W.CONFIRM, W.CANCEL, W.BLANK, W.LOST, W.AGAIN, W.GATHER,
                            W.FOCUS_SIGN, W.ARCHIVE_SIGN, event_steps.PAUSED)
                or reward_choice(view) or reward_receipt(view) or inside(view) or view.lesson)

    @staticmethod
    def _turn_receipt_state(view):
        """活動轉場的收據須有明確關閉提示，且不能夾帶其他確認。"""
        if not reward_receipt(view):
            return None
        raw = "".join(t.text for t in view.texts)
        whole = fold(raw)
        if (view.has(LIST_MODAL) or view.options and not view.close
                or W.payment(view.texts) or W.asks_to_pay(raw) or W.consent(whole, "")
                or W.unsafe_confirmation(whole) or W.event_cost(whole, view.texts) or W.deal(whole)):
            return "unsafe"
        return "safe" if view.has(W.BLANK) and not view.more else "residual"

    @staticmethod
    def _turn_result_state(view):
        """勝負字樣可能殘留在旁白或彈窗後；只放行單一清晰結果。"""
        if not view.has(W.WON, W.LOST):
            return None
        Play._escape_guard(view)
        if view.has(LIST_MODAL) or view.options and not view.close:
            return "unsafe"
        won, lost = view.has(W.WON), view.has(W.LOST)
        if (view.dark or view.dim or view.more or view.has(W.BLANK)
                or won == lost):
            return "residual"
        return "safe"

    def _turn_target(self, view, rule):
        pick = event_steps.turn_button(view, rule)
        if (not pick or self._unsafe_turn(view) or unavailable(view, pick)
                or self.agent.costly(view, pick.x, pick.y)):
            return None
        return pick

    def _activity_turn(self, view, rule):
        """階段動作要先於通用的「退出關卡」或劇情點擊，並以新畫面的按鈕為準。"""
        dice = event_steps.is_dice_rule(rule)
        latched = event_steps.is_latched_rule(rule)
        league = event_steps.is_league_rule(rule)
        final = event_steps.is_final_rule(rule)
        league_phase = event_steps.league_phase(view, rule) if league else None
        if dice:
            phase = event_steps.dice_phase(view, rule)
            if phase == "other":
                self.dice_active = True
                # 對手回合不能進一般場景試按；連續兩張清晰且無選擇才承認換手。
                self._escape_guard(view)
                if view.has(W.CONFIRM, W.CANCEL) or view.options and not view.close:
                    raise PlayerDecision("擲骰活動對手回合出現其他確認，請你處理")
                clear = (not view.dark and not view.dim and not view.more and not view.fighting
                         and view.map is None and not view.has(W.BLANK, W.GATHER)
                         and not any(fold(t.text) in rule[1] for t in view.texts))
                self.dice_other = self.dice_other + 1 if clear else 0
                if self.dice_other == 2:
                    self.dice_sent = False
                    self.turn_wait = 0
                self.dice_wait += 1
                if self.dice_wait > 12:
                    self.unverified = True
                    raise Skip("擲骰活動一直未回到我方回合，下次再試")
                self.body.sleep(.7)
                return True
            self.dice_other = 0
            # 換手證據只重新開放擲骰資格，不解除整個棋局的轉場保護。
            if self.dice_active:
                if not (view.dark or view.dim):
                    if view.fighting or view.map is not None or reward_choice(view):
                        return False
                    receipt = self._turn_receipt_state(view)
                    if receipt == "unsafe":
                        raise PlayerDecision("擲骰活動的領獎畫面出現其他確認，請你處理")
                    if receipt == "safe":
                        return False
                    result = self._turn_result_state(view)
                    if result == "unsafe":
                        raise PlayerDecision("擲骰活動的結果頁出現其他確認，請你處理")
                    if result == "safe":
                        return False
                    residual = receipt == "residual" or result == "residual" or view.has(W.GATHER)
                    if not residual:
                        self._escape_guard(view)
                        if view.has(LIST_MODAL) or view.options and not view.close:
                            raise PlayerDecision("擲骰活動換手時出現其他確認，請你處理")
                if phase == "own" and self._turn_target(view, rule):
                    self.dice_wait = 0
                else:
                    # 尚未看清下一回合；即使已換手也不交給通用劇情或場景試按。
                    self.dice_wait += 1
                    if self.dice_wait > 12:
                        self.unverified = True
                        raise Skip("擲骰活動尚未確認下一回合，下次再試")
                    self.body.sleep(.7)
                    return True
        if latched and self.action_sent:
            # 接待／收成按鈕旁的無關文字會抖動；看到清楚離開原頁前不能再按或交給通用試按。
            receipt = self._turn_receipt_state(view)
            if receipt == "unsafe":
                raise PlayerDecision("活動動作後的領獎畫面出現其他確認，請你處理")
            # 領獎標題可能只是背景殘留；有明確關閉提示才交回原收據流程。
            if receipt == "safe":
                self.action_sent, self.action_clear, self.action_wait = False, 0, 0
                return False
            result = self._turn_result_state(view)
            if result == "unsafe":
                raise PlayerDecision("活動動作後的結果頁出現其他確認，請你處理")
            if result == "safe" or view.fighting:
                self.action_sent, self.action_clear, self.action_wait = False, 0, 0
                return False
            residual = receipt == "residual" or result == "residual" or view.has(W.GATHER)
            if not residual:
                self._escape_guard(view)
                if view.has(W.CONFIRM, W.CANCEL) or view.options and not view.close:
                    raise PlayerDecision("活動動作後出現其他確認，請你處理")
            clear = (not residual and not view.dark and not view.dim and not view.more
                     and view.map is None and not view.has(W.BLANK, W.GATHER)
                     and any(rule[0].fullmatch(fold(t.text)) for t in view.texts)
                     and not any(fold(t.text) in rule[1] for t in view.texts))
            if clear:
                self.action_clear += 1
                if self.action_clear >= 2:
                    self.action_sent, self.action_clear, self.action_wait = False, 0, 0
            else:
                self.action_clear = 0
                self.action_wait += 1
                if self.action_wait > 12:
                    self.unverified = True
                    raise Skip("活動動作後一直看不到明確進展，下次再試")
            self.body.sleep(.7)
            return True
        if league and self.league_sent is not None:
            # 場次相同或場次不明時不能因頁首 OCR 抖動再次抽選／挑戰，也不能交給通用試按。
            if view.fighting or view.map is not None or view.has(W.GATHER) or reward_choice(view):
                self.league_wait = 0
                return False
            if view.has(W.WON, W.LOST):
                # 結果文字可能殘留在暗淡、旁白或未知彈窗後；只放行完整且不矛盾的結果頁。
                if not (view.dark or view.dim or view.more):
                    self._escape_guard(view)
                    if view.has(LIST_MODAL) or view.options and not view.close:
                        raise PlayerDecision("聯賽結果頁出現其他確認，請你處理")
                    won, lost = view.has(W.WON), view.has(W.LOST)
                    exits = [t for t in view.texts if W.LEAVE_STAGE.match(fold(t.text))]
                    if (won != lost and not view.has(W.BLANK) and len(exits) == 1
                            and self.body.button(view, W.LEAVE_STAGE, .5)):
                        self.league_wait = 0
                        return False
                self.league_wait += 1
                if self.league_wait > 12:
                    self.unverified = True
                    raise Skip("聯賽動作後一直看不到明確結果或新場次，下次再試")
                self.body.sleep(.7)
                return True
            receipt = self._turn_receipt_state(view)
            if receipt == "unsafe":
                raise PlayerDecision("聯賽換場的領獎畫面出現其他確認，請你處理")
            if receipt == "safe":
                self.league_wait = 0
                return False
            self._escape_guard(view)
            if view.has(W.CONFIRM, W.CANCEL) or view.options and not view.close:
                raise PlayerDecision("聯賽換場時出現其他確認，請你處理")
            # 換場只能前進一場，且同一張畫面要有可安全點的活動按鈕。
            # 舊場次、跳號或只讀到場次標題的半張 OCR 幀都維持鎖定，不能交給通用試按。
            expected = self.league_sent + 1
            if league_phase != expected or self._turn_target(view, rule) is None:
                self.league_wait += 1
                if self.league_wait > 12:
                    self.unverified = True
                    raise Skip("聯賽動作後一直看不到明確的新場次，下次再試")
                self.body.sleep(.7)
                return True
            self.league_wait = 0
        if final and self.final_sent:
            # 進決賽是一次性轉場；失敗文字可能殘留在讀取、旁白或未知彈窗背後。
            if view.has(W.LOST):
                if not (view.dark or view.dim or view.more or view.fighting or view.map is not None):
                    self._escape_guard(view)
                    if view.has(LIST_MODAL) or view.options and not view.close:
                        raise PlayerDecision("決賽失敗頁出現其他確認，請你處理")
                    # 只接受清晰、單一且確實位於結果區的退出按鈕；不能退回通用空白／確認。
                    exits = [t for t in view.texts if W.LEAVE_STAGE.match(fold(t.text))]
                    if (not view.has(W.WON, W.BLANK) and len(exits) == 1
                            and self.body.button(view, W.LEAVE_STAGE, .5)):
                        self.final_sent, self.final_wait = False, 0
                        return False
            else:
                if (view.fighting or view.map is not None or view.has(W.GATHER, W.WON)
                        or reward_choice(view)):
                    self.final_wait = 0
                    return False
                receipt = self._turn_receipt_state(view)
                if receipt == "unsafe":
                    raise PlayerDecision("進入決賽後的領獎畫面出現其他確認，請你處理")
                if receipt == "safe":
                    self.final_wait = 0
                    return False
                self._escape_guard(view)
                if view.has(W.CONFIRM, W.CANCEL) or view.options and not view.close:
                    raise PlayerDecision("進入決賽後出現其他確認，請你處理")
            self.final_wait += 1
            if self.final_wait > 12:
                self.unverified = True
                raise Skip("尚未確認進入決賽，下次再試")
            self.body.sleep(.7)
            return True
        if (view.dark or view.fighting or view.map is not None
                or not any(fold(t.text) in rule[1] for t in view.texts)
                or view.has(W.LOST, W.BLANK) or reward_receipt(view) or reward_choice(view)
                or W.consent(view.joined(), "")):
            return False
        pick = self._turn_target(view, rule)
        if not pick and view.has(W.GATHER) and not view.has(W.CONFIRM, W.CANCEL):
            return False
        if not pick and view.has(W.CONFIRM) and (W.unsafe_confirmation(view.joined()) or W.event_cost(view.joined(), view.texts)):
            return False   # 交給 protect_prompt 明確取消
        sign = page_key(view)
        if self.turn_wait >= 3:
            self.unverified = True
            raise Skip("活動階段沒有更新，下次再試")
        self.turn_wait += 1
        if not pick:
            self.body.sleep(.7)
            return True
        already = (self.dice_sent if dice else self.action_sent if latched
                   else self.league_sent == league_phase if league
                   else self.final_sent if final
                   else self._button_key(pick, sign) in self.tried)
        if already:
            self.body.sleep(.7)
            return True
        fresh = self.body.look(.35)
        target = self._turn_target(fresh, rule)
        if league and event_steps.league_phase(fresh, rule) != league_phase:
            self.body.sleep(.7)
            return True
        if (not target or (view.w, view.h) != (fresh.w, fresh.h) or page_key(fresh) != sign
                or fold(target.text) != fold(pick.text)
                or max(abs(target.x - pick.x), abs(target.y - pick.y)) > 8 * view.layout.unit):
            return True
        if fresh.has(W.WON) and self.respond.fight_since:
            self.respond.wins += 1
            self.respond._fight_over()
        # 玩家在兩張畫面後接手，即使按鈕還在原處，也要回去重認階段，不能沿用舊判斷。
        self._press_button(target, sign, strict=True)
        if not self.interruptions:
            self.turn_wait = 0
            if dice:
                self.dice_active = self.dice_sent = True
            if latched:
                self.action_sent = True
            if league:
                self.league_sent = league_phase
            if final:
                self.final_sent = True
        self.body.sleep(.8)
        return True

    def _bird_board(self, view):
        steps = event_steps.bird_steps(view)
        if not steps or self._unsafe_turn(view) or view.has(W.WON):
            return None
        result = birds.analyze(view)
        if not result or any(self.agent.costly(view, *point) for point in result[-1]):
            return None
        return view.w, view.h, steps, result

    def _bird_turn(self, view):
        """拖動送出後，須確認恰好少一步且盤面已穩定更新，不能在動畫上再拖。"""
        pending = self.bird_last is not None
        has_steps = "步数" in view.joined()
        if pending and not (view.dark or view.dim):
            # 只讓明確收據交回既有領獎流程；單獨的空白提示不是盤面結算。
            if reward_receipt(view) and view.has(W.BLANK) and not view.more:
                raw = "".join(t.text for t in view.texts)
                whole = fold(raw)
                if (view.has(LIST_MODAL) or view.options and not view.close
                        or W.payment(view.texts) or W.asks_to_pay(raw) or W.consent(whole, "")
                        or W.unsafe_confirmation(whole) or W.event_cost(whole, view.texts) or W.deal(whole)
                        or reward_choice(view)):
                    raise PlayerDecision("小鳥棋盤結算時出現其他選擇，請你處理")
                return False
            self._escape_guard(view)
            if view.has(LIST_MODAL) or view.options and not view.close:
                raise PlayerDecision("小鳥棋盤交換後出現其他確認，請你處理")
            if not has_steps and not view.more:
                if view.has(W.WON, W.LOST):
                    # 明確結算離開棋盤，下一局可從自己的初始步數重新核對。
                    self.bird_last, self.bird_wait = None, 0
                    return False
                if view.fighting or view.map is not None:
                    return False
        if not pending and (view.dark or view.fighting or view.map is not None or not has_steps
                            or view.has(W.WON, W.LOST, W.BLANK) or reward_receipt(view)):
            return False
        if self.bird_wait >= (12 if pending else 3) or self.bird_moves >= 48:
            self.unverified = True
            raise Skip("小鳥棋盤未能確認進度，下次再試")
        self.bird_wait += 1
        board = self._bird_board(view) if has_steps else None
        if pending and board:
            # 座標漂移不算有效交換；步數 OCR 跳動也不授權額外拖動。
            before = self.bird_last
            if (board[:2] != before[:2] or board[2] != before[2] - 1
                    or board[3][0] != before[3][0] or board[3][1] == before[3][1]):
                board = None
        if not board:
            self.body.sleep(.65)
            return True
        fresh = self.body.look(.35)
        if self._bird_board(fresh) != board:
            return True
        start, end = board[-1][-1]
        if self.body.drag(*start, *end, .28, hold=False):
            self.bird_last, self.bird_wait = board, 0
            self.bird_moves += 1
            self.body.sleep(.8)
        return True

    def _prepare(self, deployment, view):
        """貨幣戰爭的備戰。要玩家決定、又沒有人在旁邊時，進度存著先離開，不能停在那一頁擋住後面的工作。"""
        try:
            if self.alone and deployment.stumped and hero_choice(view):  # 前面問過一次都沒有人，不用再等一次
                raise PlayerDecision("主角和光環要你選")
            deployment.step(view)
        except PlayerDecision:
            self.alone = True
            view = self.body.look()
            if not inside(view) or not leave(self.body):
                raise                             # 看不出在哪一頁，或出不去：不要亂按
            raise Skip(("主角和光環要你選" if hero_choice(view) else "上場的人不夠") + "，進度先存著") from None

    def _world(self, view, enter):
        """站在場景裡：活動有帶任務就跟著走，沒有就找身邊可以互動的，再不行就回活動頁。"""
        if len(view.joined("tracker")) >= 2:
            self.idle = 0 if self.quests._world(view) else 1
            return
        self.idle += 1
        prompts = self.quests.prompts(view)
        if prompts:
            self.quests._use(prompts[0])
        elif self.idle % 6 == 3:
            # 可能已經做完被送出來了：回活動頁看看，沒做完就再進來
            if not enter():
                raise Skip("")
        elif self.idle > 3 and self.agent.ready:
            self._ask_agent(view)
        else:
            self.body.sleep(1.2)
        if self.idle > 16:
            raise Skip("進到場景後不知道要去哪裡")

    @staticmethod
    def _escape_guard(view):
        whole = view.joined()
        raw = "".join(t.text for t in view.texts)
        if (W.payment(view.texts) or W.asks_to_pay(raw) or W.consent(whole, "")
                or any(W.consent(whole, fold(t.text)) for t in view.texts)
                or W.unsafe_confirmation(whole) or W.event_cost(whole, view.texts)
                or (W.asks(raw) and W.deal(whole))
                or reward_choice(view) or reward_receipt(view)):
            raise PlayerDecision("離開活動時遇到付款、條款、資源支出或玩家選擇，請你處理")

    def _escape(self):
        """困在活動專用的場景或小遊戲裡（打不開活動頁）：從暫停或選單找離開的按鈕。"""
        body = self.body
        self.run.say("回不到活動清單，從選單離開這裡")
        view = body.look()
        self._escape_guard(view)
        if body.button(view, W.CONFIRM) or body.button(view, W.CANCEL):
            raise PlayerDecision("活動畫面有尚未處理的確認，請你先處理")
        if view.map is None and body.layout.name == "touch":
            if not body.tap("pause", strict=True):
                raise PlayerDecision("活動暫停按鈕未按到，請你處理")
        else:
            body.hands.open("menu")
        body.sleep(1.5)
        view = body.look()
        self.run.keep(view, "離開活動場景")
        self._escape_guard(view)
        if body.button(view, W.CONFIRM) or body.button(view, W.CANCEL):
            raise PlayerDecision("活動選單有尚未處理的確認，請你先處理")
        door = view.find(LEAVE)
        if door:
            if not body.tap(door, strict=True):
                raise PlayerDecision("離開活動的按鈕未按到，請你處理")
            body.sleep(1.2)
            view = body.look()
            self._escape_guard(view)
            if body.button(view, W.CONFIRM) or body.button(view, W.CANCEL):
                # 只按唯一、明確的確認鍵與中央離開問句；不使用通用 confirm。
                buttons = [t for t in view.texts if t.y > view.h * .35 and W.CONFIRM.match(fold(t.text))]
                asks_leave = any(abs(t.x - view.w / 2) < view.w * .25 and t.y < view.h * .75
                                 and fold(t.text).startswith(LEAVE_ASK) for t in view.texts)
                if not (asks_leave and len(buttons) == 1 and LEAVE_YES.match(fold(buttons[0].text))):
                    raise PlayerDecision("無法確認這個彈窗是離開活動，請你處理")
                if not body.tap(buttons[0], strict=True):
                    raise PlayerDecision("離開活動的確認未按到，請你處理")
            body.sleep(2.5)
        self.respond.home(40)

    # ---- 活動頁面 ----

    def _page(self, view, title):
        sign = page_key(view)
        self.same = self.same + 1 if near(sign, self.sign) > .93 else 0
        self.sign = sign
        self.run.keep(view, title)
        pick = self._button(view, sign)
        if pick and not (self.agent.ready and self.same >= 1):
            self.unclear = 0
            self.run.say("點：" + pick.text[:16])
            self._press_button(pick, sign)
            self.body.sleep(1.3)
            return
        if self.agent.ready:
            self._ask_agent(view)
            return
        if getattr(self.body.hands, "kind", None) == "phone":
            # 看不懂時先等動畫、文字和按鈕出現，不在手機畫面猜位置試按。
            before = Screen(view)
            self.unclear += 1
            if self.unclear <= self.patience:     # 不讓一直在動的背景或倒數計時無限延後接手
                for _ in range(3):
                    fresh = self.body.look(.6)
                    if before.changed(fresh) or fresh.joined() != view.joined():
                        return
            self.unclear = 0
            if self.limited:
                raise Skip("沒有能按的按鈕了")
            self._ask_player(title, before)
            return
        if self.limited:
            raise Skip("沒有能按的按鈕了")
        if not self._poke(view, sign):
            self._ask_player(title)

    @staticmethod
    def _button_key(pick, sign):
        return sign[:60], fold(pick.text), round(pick.x / 60), round(pick.y / 40)

    def _press_button(self, pick, sign, *, strict=False):
        sent = self.body.tap(pick, strict=True) if strict else self.body.tap(pick)
        if sent:
            self.interruptions = 0
            key = self._button_key(pick, sign)
            self.tried[key] = self.tried.get(key, 0) + 1
        else:
            self.same, self.sign = 0, ""
            self.interruptions += 1
            if self.interruptions >= 3:
                self.unverified = True
                raise Skip("連續三次沒點到，保留進度下次再試")

    def _button(self, view, sign):
        """這一頁該按哪個：先領獎，再開始；同一頁同一個字按過兩次沒反應就不再按。"""
        current = fold(self.agent.title)
        rule = event_steps.turn_rule(current)

        def fresh(t):
            key = fold(t.text)
            if rule and key in rule[1]:
                return False     # 只有同時核對階段和第二張畫面才可執行
            if key == current or event_steps.canonical(key) in self.titles or AWAY.match(key):
                return False
            return self.tried.get(self._button_key(t, sign), 0) < 2

        texts = [t for t in view.texts if t.h > 13 * view.layout.unit and fresh(t)]
        if sign == "清單":
            # 卡片標題也可能以「繼續」開頭，例如「繼續擲骰！戰力黨！」。
            texts = [t for t in texts if fold(t.text) in LIST_GO]
        # 空隊的「開始戰鬥」按了也不會前進。先編隊，讀到隊員後再考慮開始。
        empty = view.layout.name == "touch" and view.has(EMPTY_TEAM)
        for fits in ((W.LINEUP.match,) if empty else (W.takes, W.starts, W.LINEUP.match)):
            hits = [t for t in texts if fits(fold(t.text)) and not unavailable(view, t)
                    and not self.agent.costly(view, t.x, t.y)]
            if hits:
                # 主要的按鈕都在右下角
                return max(hits, key=lambda t: t.y * 1.5 + t.x)
        return None

    def _poke(self, view, sign):
        """沒有 AI 時的土法：先按右下角沒看過的主要按鈕；還是不動就點一張卡片，讓「確認」變成可以按。"""
        key = sign[:60]
        count = self.pokes.get(key, 0)
        if count >= 7:
            return False
        self.pokes[key] = count + 1
        u = view.layout.unit
        if count < 2:
            main = [t for t in view.texts if t.x > view.w * .6 and t.y > view.h * .8 and t.h > 16 * u and 2 <= len(fold(t.text)) <= 8
                    and not AWAY.match(fold(t.text)) and not any(c.isdigit() for c in t.text) and not self.agent.costly(view, t.x, t.y)]
            if main:
                pick = max(main, key=lambda t: t.x + t.y)
                self.run.say("試按：" + pick.text[:16])
                self.body.tap(pick)
                self.body.sleep(1.3)
                return True
        x, y = view.w * (.5, .33, .67, .2, .8, .5, .33)[count], view.h * .45
        if not self.agent.costly(view, x, y):
            self.body.tap((x, y))
            self.body.sleep(.9)
        for used in [k for k in self.tried if k[0] == key]:
            del self.tried[used]
        return True

    def _ask_agent(self, view):
        reference = getattr(self.body, "reference", None)
        if reference is not None and getattr(self.agent, "turns", None) == 0:
            reference.compare(view, self.agent.title)
        end = self.agent.turn(view)
        if end == "done":
            raise Skip("AI 判斷這裡沒有能再拿的了" + (f"：{self.agent.why}" if self.agent.why else ""))
        if end == "player":
            self._ask_player(self.agent.why or "這一段")
            self.agent.dull = 0
        elif end == "tired":
            self._ask_player(self.agent.why)
            self.agent.dull = 0

    def _ask_player(self, what, before=None):
        """小遊戲請玩家玩：先問要不要玩，要的話等他玩完。沒有人在旁邊就跳過這個活動。"""
        gone = "有小遊戲要你玩" if not self.agent.ready else self.agent.why or "AI 玩不下去"
        if self.alone:
            raise Skip(gone)

        def moved():
            if before is None:
                return False
            last = None
            for _ in range(2):
                current = self.body.look(.35)
                if current.dark or current.dim or not before.changed(current):
                    return False
                if last is not None and last.changed(current):
                    return False
                last = Screen(current)
            return True

        try:
            pressed = self.run.ask(f"「{what[:30]}」暫時看不出下一步。要自己玩就按「繼續」，2 分鐘沒動靜就先換下一個", moved, minutes=2)
            if before is not None and not pressed:
                return     # 畫面自己更新了，交給外層重新辨認
        except Stuck:
            self.alone = True
            raise Skip(gone) from None
        try:
            self.run.ask("換你玩，玩到一個段落再按一次「繼續」，我接著跑", lambda: False, minutes=60)
        except Stuck:
            raise Skip(gone) from None
        self.tried.clear()
        self.pokes.clear()
        self.same = 0

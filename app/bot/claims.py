"""不用打、按一按就有的星瓊：兌換碼、成就、行動摘要、開拓歷程、回歸活動的簽到與福利、活動頁的獎勵和角色試用。"""
import json
import re
import time
import urllib.request
from datetime import datetime
from functools import partial

import numpy as np

from . import clock
from . import words as W
from .body import PlayerDecision, Stuck, redo
from .chores import MENU_LABELS, TABS
from .deployment import hero_choice
from .event_steps import canonical, excluded
from .ocr import Text
from .play import LIST_MODAL, TIMED
from .respond import HUB, reward_choice, reward_receipt, shelf
from .words import fold, near

# 官方直播和活動放出的兌換碼，由三月七小助手的維護者整理成公開清單
CODES = "https://raw.githubusercontent.com/moesnow/March7thAssistant/refs/heads/main/assets/config/redemption_codes.json"
ACHIEVE = W.Words("成就")
JOURNEY = W.Words("開拓歷程", "开拓历程")
CODE_DOOR = W.Words("兌換碼", "兑换码")
CODE_OK = W.Words("兌換成功", "兑换成功", part=True)
CODE_USED = W.Words("已被使用", "已使用", "已兌換過", "已經使用", part=True)
CODE_SAME_TYPE = tuple(fold(text) for text in ("已使用過同類型兌換碼", "已經使用過同類型兌換碼"))
CODE_EXPIRED = W.Words("已過期", "已失效", part=True)
CODE_REJECTED = W.Words("無效的兌換碼", "兌換碼無效", "兌換碼不存在", "已達使用上限", "已達兌換上限", part=True)
REJECTIONS = {"used": "已使用", "same_type": "同類型已使用", "expired": "已過期", "no": "無效或達上限"}
NET = W.Words("網路異常", "网络异常", "稍後重試", "稍后重试", "稍後再試", "稍后再试", part=True)
PASTE = W.Words("貼上", "粘貼", "粘贴", "允許", "允许貼上", "允许")
# 回歸頁裡按了就有的分頁；「金裝自選」只能選一次、「重逢簽到」要花錢、問卷要本人填，都不碰
COMEBACK = W.Words("三日簽到", "三日签到", "歸程福利", "归程福利", "旅程焦點", "旅程焦点", "星瓊加倍", "星琼加倍")
DAY = re.compile(r"第[0-9一二三四五六七八九十]+[天日]")
SIGN_CONFIRM = re.compile(r"(是否|确认|确定)要?领取(今日)?(签到)?奖励吗?")
CLAIM_CONFIRM = re.compile(r"(是否|确认|确定)?要?领取(全部|这些|所有|本次|今日)?奖励吗?")
RECEIPT_CLOSE = W.Words("點選空白處關閉", "點擊空白處關閉", "空白處關閉", "空白區域關閉",
                        "任意位置關閉", "任意處關閉", "點選空白處開閉")
RETURN_PAGE = W.Words("循星歸程", "獎勵指南", part=True)
# 活動頁裡不用點進去玩的：雙倍掉落交給清體力
NOT_PLAY = W.Words("花藏繁生", "異器盈界", "位面分裂", "雙倍", "翻倍", "問卷", "社群", "網頁", "儲值", "禮包", "躍遷", "開拓任務", part=True)
PAID_TAB = W.Words("儲值", "充值", part=True)
PAID_PACK_TABS = frozenset((fold("重逢簽到禮包"),))   # Claude 回報與 NT$ 合成反例已指出；不能擴大到所有免費禮包
OUTSIDE = W.Words("網頁", "瀏覽器", "社群", "hoyolab", "問卷", "分享", part=True)
MINUTES = 20               # 一個限時活動一次最多玩多久


def paid_tab(name):
    key = fold(name)
    return PAID_TAB.match(key) or key in PAID_PACK_TABS


def fetch_codes(url=CODES):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def usable(entries, server, used, now=None):
    """從清單挑出這個伺服器、還沒過期、還沒試過的兌換碼。"""
    now, found = now or time.time(), []
    for entry in entries if isinstance(entries, list) else ():
        try:
            code, until = str(entry["code"]).strip(), datetime.fromisoformat(entry["expires_at"]).timestamp()
        except (KeyError, TypeError, ValueError):
            continue
        if entry.get("server") == server and until > now and code and len(code) < 40 and code.lower() not in used:
            found.append(code)
    return found


class Claims:
    def __init__(self, body, chores, play, memo=None, get=None, server="global", listed=(), skip=()):
        self.body, self.run, self.chores, self.play = body, body.run, chores, play
        self.respond = play.respond
        self.memo = memo if memo is not None else {}
        self.get, self.server = get or fetch_codes, server
        self.listed = listed            # 「旅程焦點」上有列的限時活動：這裡只領獎，玩的部分交給「玩活動」
        self.skip = {canonical(title) for title in skip}
        self.deferred = False
        self.checkins = []
        self.unattended = False

    def all(self, only=None):
        """一項一項領，回傳 [(名稱, 結果)]。一項失敗不影響其他項。"""
        done = []
        # 手機單跑「領星瓊」也要收信。兌換清單下載失敗、沒有新碼或全用過都不影響。
        mail = self.body.layout.name == "touch" and (not only or "mail" in only)
        tasks = [("codes", "兌換碼", lambda: self.codes(collect_mail=not mail))]
        if mail:
            tasks.append(("mail", "信箱", self.chores._mail))
        tasks.extend((("comeback", "回歸活動", self.comeback), ("achieve", "成就", self.achievements),
                      ("summary", "行動摘要", self.summary), ("journey", "開拓歷程", self.journey),
                      ("events", "活動頁", self.events)))
        for key, title, work in tasks:
            if only and key not in only:
                continue
            self.deferred = False
            self.checkins.clear()
            try:
                result = redo(self.body, work, title)
                if self.deferred:
                    note = "自選獎勵留給你決定"
                    result = note if result == "沒有新的" else f"{result}，{note}"
            except PlayerDecision:
                raise
            except Stuck as problem:
                result = str(problem)
            if self.checkins:
                notes = "、".join(self.checkins)
                result = notes if result == "沒有新的" else f"{result}，{notes}"
            done.append((title, result))
            self.run.say(f"{title}：{result}")
        self.respond.home(40)
        return done

    # ---- 共用 ----

    def _blocked(self, view):
        """要本人處理的畫面：條款、下載、選主角停下來等玩家。要花掉東西的先按取消，沒有取消才停。
        回傳 True 代表剛取消掉一個，這一張不能再用，要重新看。切頁途中也用這個，不能把彈窗當成還在載入。"""
        whole = view.joined()       # 先讀整頁，區域判斷就能沿用同一份文字
        if shelf(view):                            # 賣禮包的分頁：以前會當成付款視窗，後面的活動全部不領了
            return False
        if hero_choice(view):
            raise PlayerDecision("請先在遊戲選好主角和光環")
        result = self.respond.protect_prompt(view, whole)
        if result == "terms":
            raise PlayerDecision("條款或下載需要你決定，已暫停領獎")
        if result == "loading":
            # 戰鬥辨識可能仍在等待付款證據；領獎不是戰鬥，不能送手勢或宣稱已取消。
            raise PlayerDecision("畫面可能涉及儲值或付款，已暫停領獎，請你確認")
        return result == "refuse"

    @staticmethod
    def _page_transition(view):
        """清單或分頁標題仍在，但暗場、戰鬥或對話顯示這張畫面不能當活動頁。"""
        return view.dark or view.dim or view.fighting or view.more

    @staticmethod
    def _event_overlay(view):
        """活動、回歸活動或子頁標題可能仍留在未知彈窗或收據後面；這時不能操作背景分頁。"""
        center = (view.w * .2, view.h * .25, view.w * .8, view.h * .85)
        if (reward_choice(view) or reward_receipt(view)
                or view.has(W.CONFIRM, W.CANCEL, area=center)
                or view.options and not view.close):
            raise PlayerDecision("活動頁有尚未處理的領獎或確認，請你處理")

    def _defer(self, view):
        if not reward_choice(view):
            return False
        self.respond.defer_reward(view)
        self.deferred = True
        return True

    def _tab(self, find):
        """點左邊的分頁，回傳點到了沒有。find(畫面) 照名稱找出它現在的位置，已經不在那一頁就回傳 None。
        玩家剛好碰了螢幕的話，這一下不會點出去。等他放開之後，清單可能捲動過、換了一頁，舊的座標不能再用。"""
        body = self.body
        for attempt in range(3):
            view = body.view if attempt == 0 and body.view is not None and clock.now() - body.seen_at < .9 else body.look()
            if self._blocked(view):
                continue
            known_page = HUB.match(view.title()) or RETURN_PAGE.match(view.title())
            if known_page:
                self._event_overlay(view)
            if view.map is not None:
                raise Stuck("這一頁剛才被關掉了")
            if self._page_transition(view):
                if not known_page:
                    self._event_overlay(view)
                body.sleep(.5)              # 轉場的文字和座標都可能是舊頁，重讀而不是補點
                continue
            spot = find(view)
            if spot is None:
                return False
            if not known_page:               # 獨立橫幅子頁的標題不同，但同樣不能隔著彈窗點
                self._event_overlay(view)
            # 讀完這一頁要兩三秒。點之前再看一眼，標題和那一格還在原位才點；換掉了或玩家接手，都重跑完整的頁面／名稱檢查。
            name = spot if isinstance(spot, Text) else next((t for t in view.texts if (t.x, t.y) == tuple(spot)), None)
            if body.tap(spot, strict=True, on=view, keep=(name,) if name else ()):
                return True
        return False

    def _named(self, name, page):
        """給 _tab 用：在左欄找叫這個名字的分頁。page 是原本那一頁的標題（讀不到是空的），換成別頁就不找。"""
        def find(view):
            title = fold(view.title())
            if page and not (HUB.match(title) if HUB.match(page) else near(title, page) > .6):
                return None
            tabs = [(near(fold(tab), fold(name)), x, y) for tab, x, y in self.event_tabs(view)
                    if not paid_tab(tab)]
            like, x, y = max(tabs, default=(0, 0, 0))
            return (x, y) if like > .6 else None
        return find

    def _event_heading(self, view, tab):
        """有些活動名稱是小字。只在右邊的內容區補找，左欄一直都在，不能證明已經切頁。"""
        return fold(self._headline(view)) or next(
            (fold(t.text) for t in view.texts if t.x > view.w * .4 and t.y < view.h * .5
             and fold(t.text) == fold(tab)), "")

    def _same_event(self, view, name, picture=False):
        """還在這個活動的頁面。picture：這一頁的標題是圖、本來就讀不到字，還是讀不到才算同一頁。"""
        if view.map is not None or self._page_transition(view) or not HUB.match(view.title()):
            return False
        head = self._event_heading(view, name)
        if paid_tab(name) or paid_tab(head):
            return False
        return not head if picture else near(head, fold(name)) > .8

    def _turned(self, tab):
        """點到不一定有切頁。右邊還是剛才的標題時，等載入完成再領，沒換頁就留給下一輪。"""
        first = self.body.view
        before, target = fold(self._headline(first)), fold(tab)
        changing, picture = before and near(target, before) < .85, None
        for attempt in range(7):
            self.body.sleep(1.3 if not attempt else .6)
            view = self.body.look()
            picture = None                  # 只有最後的新幀才能證明圖片標題，不能回傳先前轉場
            if self._blocked(view):
                continue
            self.play._list_guard(view)      # 就算已跳到橫幅、沒有標題或回到大世界，也先擋晚到的問句
            if view.map is not None:
                raise Stuck("活動頁剛才被關掉了")
            self._event_overlay(view)
            if self._page_transition(view) or not view.title():
                continue
            if HUB.match(first.title()) and not HUB.match(view.title()):
                return view                     # 獨立的橫幅頁交給呼叫端核對
            head = self._event_heading(view, tab)
            picture = view if before and not head else None
            if not head or changing and near(head, before) > .85:
                continue
            # 背景動畫或誤觸可能切到同一份清單上的另一個活動。
            score = max(.85, near(head, target))
            if not any(near(head, fold(other)) > score for other, _, _ in self.event_tabs(view)):
                return view
        return picture                          # 剛才那一頁的標題不見了，等了 5 秒還是讀不到新的：標題是圖，不是沒有換頁

    @staticmethod
    def _asked(view, yes, no):
        """確認視窗裡問的那一句。真的畫面上還有視窗的標題「提示」、左下角的 UID 和右下角的延遲，不能拿整頁的字去比。"""
        u = view.layout.unit
        left, right = min(yes.x1, no.x1) - 120 * u, max(yes.x2, no.x2) + 120 * u
        return [t for t in view.texts if t not in (yes, no) and left < t.x < right and t.y < max(yes.y, no.y) and fold(t.text) != "提示"]

    @staticmethod
    def _question(view, yes, no):
        return "".join(fold(t.text) for t in Claims._asked(view, yes, no))

    @staticmethod
    def _receipt_words(view):
        """收據上的標題和「點選空白處關閉」。要點的是空白的地方，按之前看這幾個字還在不在。"""
        return tuple(t for t in view.texts if fold(t.text) in W.GOT.labels and abs(t.x - view.w / 2) < view.w * .2 and t.y < view.h * .5
                     or W.BLANK.match(fold(t.text)))[:3]

    @staticmethod
    def _clear_receipt(view):
        # 圖示可能是獎品列；有選項樣式時必須同時看見中央領獎標題與明確的底部關閉文字，
        # 不能把「任意位置領取獎勵」或普通對話當成收據。
        return (view.map is None and not view.fighting and not view.more and reward_receipt(view)
                and any(RECEIPT_CLOSE.match(fold(t.text)) for t in view.texts if t.y > view.h * .7))

    def _claim_confirmation(self, view, yes, no, pattern):
        return (yes and no and (not view.options or view.close) and view.map is None
                and pattern.fullmatch(self._question(view, yes, no))
                and fold(yes.text) in ("确认", "确定") and fold(no.text) == "取消"
                and all(.5 < t.y / view.h < .8 for t in (yes, no))
                and not (W.consent(view.joined(), fold(yes.text)) or W.payment(view.texts)
                         or W.unsafe_confirmation(view.joined()) or W.event_cost(view.joined(), view.texts)))

    def _confirm_claim(self, view, yes, no):
        """按下領獎的確認。按之前問的那句話和兩顆按鈕都要還在原位；讀字的時候換成別的畫面就不按，回傳 False，由呼叫端重新看。"""
        pauses = self.body.pauses
        if self.body.tap(yes, strict=True, on=view, keep=(no, *self._asked(view, yes, no))):
            return True
        if self.body.pauses != pauses or not self.body.gone:       # 玩家接手，或手勢被打斷：不知道有沒有按到，不補按
            raise PlayerDecision("領獎確認未送出，請你處理")
        return False

    @staticmethod
    def _unhandled_claim_prompt(view):
        """只有一顆確認或取消的問句也不能隔著它領獎；普通活動的「開始」不算確認。"""
        center = (view.w * .2, view.h * .35, view.w * .8, view.h * .95)
        return view.has(LIST_MODAL, W.CANCEL, area=center)

    @staticmethod
    def _day(view, button):
        """同一欄的天數。待簽到、已領取可能就在相鄰兩欄。"""
        return next((fold(t.text) for t in view.texts if t.y < button.y
                     and abs(t.x - button.x) < 55 * view.layout.unit and DAY.fullmatch(fold(t.text))), "")

    def _wait_for_choice(self, name):
        """讓玩家自己選。按繼續和等候逾時都要重看，不能照舊畫面按取消。"""
        def finished():
            view = self.body.look()
            return (not view.dark and not reward_choice(view)
                    and (reward_receipt(view) or not view.dim and view.close is not None))

        try:
            self.run.ask(f"{name}請自己選獎，按繼續或等 30 秒就先跳過這格", finished, minutes=.5)
        except PlayerDecision:
            raise
        except Stuck:
            self.unattended = True
        return self.body.look()

    def _check_sign(self, page, button, day, sign_in, on_page=None):
        """已送出一次領取。確認獎勵彈窗或原頁同一天的狀態，未確認時最多重讀重按一次。"""
        name = ("三日簽到" if sign_in else "活動簽到") + day

        def report(note, received=False):
            message = f"{name}：{note}"
            self.run.say(message)
            self.checkins.append(message)
            return int(received)

        title = page.title()
        headline = fold(self._headline(page))
        retried = dismissed = asked = confirmed = False
        pauses = self.body.pauses
        for turn in range(5):
            self.body.sleep(1.2 if turn == 0 else .8)
            view = self.body.look()
            if self._blocked(view):
                return report("未領取，已取消")
            if view.fighting or view.more:
                return report("未確認是否領到")
            if reward_choice(view) and not asked and not self.unattended and page.layout.name == "touch":
                asked = True
                view = self._wait_for_choice(name)
                if self._blocked(view):
                    return report("未領取，已取消")
                if view.fighting or view.more:
                    return report("未確認是否領到")
            if self._defer(view):
                return report("尚未領取，請你自選獎勵")
            if view.dark:
                continue
            # 純黑底的獎勵畫面可能只有標題和「點選空白處關閉」是亮的，不能先用亮度排除。
            receipt, mine = reward_receipt(view), self.body.pauses == pauses
            if receipt:
                if view.has(W.CONFIRM, W.CANCEL) or (view.options and not self._clear_receipt(view)):
                    raise PlayerDecision(f"{name}的領獎收據出現不明確認，請你處理")
                if not self.body.tap("blank", strict=True, on=view, keep=self._receipt_words(view)):
                    continue                    # 收據換掉了，或玩家碰過畫面：重新辨識，仍是同一種收據才再關
                self.body.sleep(.9)
                if not mine:                    # 玩家剛才接手過：這張可能是他自己領的。收起來接著領別的，但不說成這一格領到了
                    return report("未確認是否領到")
                return report("已領取", received=True)
            if view.dim:
                continue
            yes, no = self.body.button(view, W.CONFIRM), self.body.button(view, W.CANCEL)
            if view.options and not view.close:
                raise PlayerDecision(f"{name}出現不明選項，請你處理")
            if yes and no:
                if self.body.pauses != pauses:
                    raise PlayerDecision(f"{name}的確認在玩家接手後出現，請你處理")
                # 自選與消耗提示已在上面優先處理。只接受中央的普通領獎詢問，不替玩家確認其他事情。
                ordinary = not asked and self._claim_confirmation(view, yes, no, SIGN_CONFIRM)
                if ordinary:
                    confirmed = confirmed or self._confirm_claim(view, yes, no)
                    continue
                if asked or confirmed:       # 玩家在選，或確認之後跳出不同問句，不替他按
                    raise PlayerDecision(f"{name}的確認內容不明，請你處理")
                if fold(no.text) != "取消" or not self.body.tap(no, strict=True, on=view, keep=(yes, *self._asked(view, yes, no))):
                    raise PlayerDecision(f"{name}的確認未取消，請你處理")
                return report("跳出沒看過的確認，已取消")
            if self._unhandled_claim_prompt(view):
                raise PlayerDecision(f"{name}有尚未處理的確認，請你處理")
            if view.has(W.BLANK):
                if view.has(W.CONFIRM, W.CANCEL) or (view.options and not self._clear_receipt(view)):
                    raise PlayerDecision(f"{name}的領獎畫面出現不明確認，請你處理")
                if not mine:                    # 沒有領獎標題的提示，可能是玩家自己打開的，留著
                    return report("未確認是否領到")
                if not dismissed:
                    dismissed = self.body.tap("blank", strict=True, on=view, keep=self._receipt_words(view))
                continue
            if not title or view.title() != title or (headline and fold(self._headline(view)) != headline):
                continue
            # 同一回歸活動的分頁可能共用頁首、甚至同一欄天數。原頁辨識不能省略。
            if on_page is not None:
                matched = on_page(view)
                if matched is False:
                    return report("未確認是否領到")
                if not matched:
                    continue
            if not day:                    # 天數從未辨識到：只能靠明確收據，不能從舊座標猜已領或補點。
                continue
            slot = [t for t in view.texts if abs(t.x - button.x) < 40 * view.layout.unit
                    and abs(t.y - button.y) < 30 * view.layout.unit and self._day(view, t) == day]
            if any(fold(t.text) == "已领取" for t in slot):
                return report("已領取", received=True)
            # 重試只用新畫面的明確按鈕。對話框、玩家接手、已關閉過提示都不補按。
            if (turn >= 1 and not retried and not dismissed and not asked and not confirmed
                    and self.body.pauses == pauses and view.close and not yes and not no):
                retry = next((t for t in slot if fold(t.text) in ("领取", "领取奖励")
                              and not self.play.agent.costly(view, t.x, t.y)), None)
                if retry:
                    retried = self.body.tap(retry, strict=True, on=view)
        return report("未確認是否領到")

    def sweep(self, limit=12, *, sign_in=False, on_page=None):
        """把這一頁看得到的「領取」都按掉，回傳按了幾次有東西的。"""
        got, tried, pick, kept, closing, fading = 0, {}, None, [], 0, 0
        sign_page, confirmed, picked_at = None, False, None
        for turn in range(limit):
            view = self.body.look()
            if self._blocked(view):
                if pick is None:
                    break
                kept.append(pick)            # 是上一下按出來的，已經取消。那一格跳過，其他的照領
                pick = None
                continue
            if view.fighting or view.more:
                # 戰鬥／對話訊號與領獎頁矛盾：不可把殘影當新領取、收據或確認。
                if pick is not None or closing:
                    raise Stuck("領獎後畫面切換，尚未確認獎勵")
                if fading >= 3 or turn + 1 == limit:
                    raise Stuck("活動領獎頁仍有戰鬥或對話，尚未確認獎勵")
                fading += 1
                self.body.sleep(.5)
                continue
            if shelf(view):
                break
            if self._defer(view):
                if pick is None:
                    break
                kept.append(pick)            # 自選匣開得慢，是上一下按出來的
                pick = None
                continue
            receipt = reward_receipt(view)
            if view.has(W.BLANK) or receipt:
                # 只有本輪確實按出領獎後，或正在關同一串收據，才可點空白處。
                # 直接進來就看到的提示來源不明，不能拿一般領獎頁的權限去關它。
                # 玩家接手之後才看到的：清楚的領獎收據收起來就好（只是顯示領到什麼），不算進次數，也不用整個停下來；其他提示留著。
                mine = self.body.pauses == picked_at
                if pick is None and not closing or not mine and not receipt:
                    break
                if view.has(W.CONFIRM, W.CANCEL) or (view.options and not self._clear_receipt(view)):
                    raise PlayerDecision("領獎收據出現不明確認，請你處理")
                if pick is not None and receipt:
                    got += mine
                    pick = None
                if closing >= 5:             # 一次領很多的時候會連跳好幾個。關不掉就不看這一頁了，其他的分頁照樣看
                    break
                closing += 1
                self.body.tap("blank", strict=True, on=view, keep=self._receipt_words(view))        # 沒送出就重看；換成其他視窗時上面的防護會停止
                self.body.sleep(.9)
                continue
            closing = 0
            # 延遲彈出的確認不能讓背景的領取按鈕重新取得點按資格。
            yes, no = self.body.button(view, W.CONFIRM), self.body.button(view, W.CANCEL)
            # 一般清單的列圖示也會被 OCR 認為選項；有叉叉時仍要檢查雙鍵問句。
            if (yes and no) or (view.options and not view.close):
                ordinary = (pick is not None and self.body.pauses == picked_at
                            and self._claim_confirmation(view, yes, no, CLAIM_CONFIRM))
                if not ordinary:
                    raise PlayerDecision("領獎頁出現不明確認，請你處理")
                confirmed = confirmed or self._confirm_claim(view, yes, no)
                self.body.sleep(.8)
                continue
            if self._unhandled_claim_prompt(view):
                raise PlayerDecision("領獎頁有尚未處理的確認，請你處理")
            matched = on_page(view) if on_page else True
            if not matched or view.dark or view.dim:
                # 背景即使還讀到頁名及「領取」，轉場時不按。None 表示暫缺頁面識別證據。
                if (matched is None or view.dark or view.dim) and fading < 3:
                    fading += 1
                    self.body.sleep(.5)
                    continue
                break                       # 證據矛盾或等不到新畫面，不再領
            fading = 0
            # 金色的「領取」左邊有小圖示，常常黏在一起讀；回歸簽到在下半頁，指南的行動摘要和開拓歷程整頁都有
            title = view.title()
            if sign_page is not None and (title, fold(self._headline(view))) != sign_page:
                break                       # 玩家選完獎換到了別頁，不要繼續領新頁的按鈕
            golden = view.h * .5 if fold("循星歸程") in title else 0 if fold("星際和平指南") in title else view.h
            hits = [t for t in view.texts if t.y > 100 * view.layout.unit
                    and not fold(t.text).startswith(("已", "未", "待", "不可"))
                    and (W.takes(fold(t.text)) or (t.y > golden or "取" in t.text and self._day(view, t)) and view.gold_claim(t))
                    and tried.get((round(t.x / 40), round(t.y / 30)), 0) < 2 and not self.play.agent.costly(view, t.x, t.y)
                    and not any(abs(t.x - k.x) < 40 * view.layout.unit and abs(t.y - k.y) < 30 * view.layout.unit for k in kept)]
            if not hits:
                break
            # 「一鍵領取」排在最前面
            best = min(hits, key=lambda t: (len(fold(t.text)) < 4, t.y))
            if not self.body.tap(best, strict=True, on=view):
                if turn + 1 == limit:
                    raise Stuck("領獎頁一直在變，尚未確認獎勵")
                continue                     # 按鈕換掉了，或玩家剛好碰了螢幕，這一下沒有點出去。重新看過再決定，不沿用這一張
            pick, key = best, (round(best.x / 40), round(best.y / 30))
            confirmed, picked_at = False, self.body.pauses
            tried[key] = tried.get(key, 0) + 1
            day = self._day(view, best)
            if sign_in or day:
                sign_page = title, fold(self._headline(view))
                got += self._check_sign(view, best, day, sign_in, on_page)
                kept.append(best)
                pick = None
                continue
            self.body.sleep(1.2)
            ask = self.body.look()
            if self._blocked(ask):
                kept.append(pick)
                pick = None
                continue
            if ask.fighting or ask.more:
                raise Stuck("領獎後畫面切換，尚未確認獎勵")
            if self._defer(ask):
                kept.append(pick)            # 這一格再按還是同一個自選匣，留給玩家；同一頁其他天的照領
                pick = None
                continue
            yes, no = self.body.button(ask, W.CONFIRM), self.body.button(ask, W.CANCEL)
            if reward_receipt(ask) or ask.has(W.BLANK):
                if ask.has(W.CONFIRM, W.CANCEL) or (ask.options and not self._clear_receipt(ask)):
                    raise PlayerDecision("領獎收據出現不明確認，請你處理")
            elif ask.options and not ask.close:
                raise PlayerDecision("領獎頁出現不明選項，請你處理")
            if yes and no:
                if self.body.pauses != picked_at:
                    raise PlayerDecision("領獎確認在玩家接手後出現，請你處理")
                if self._claim_confirmation(ask, yes, no, CLAIM_CONFIRM):
                    confirmed = self._confirm_claim(ask, yes, no)
                    if not confirmed and turn + 1 == limit:
                        raise Stuck("領獎確認一直在變，尚未確認獎勵")
                else:
                    if fold(no.text) != "取消" or not self.body.tap(no, strict=True, on=ask, keep=(yes, *self._asked(ask, yes, no))):
                        raise PlayerDecision("領獎時出現不明的確認，請你決定")
                    kept.append(pick)
                    pick = None
                    self.run.say("領獎時出現不明的確認，已取消")
                self.body.sleep(1.0)
            elif self._unhandled_claim_prompt(ask):
                raise PlayerDecision("領獎後出現尚未處理的確認，請你處理")
        return got

    # ---- 兌換碼 ----

    def codes(self, *, collect_mail=True):
        body, used = self.body, self.memo.setdefault("codes", {})
        try:
            codes = usable(self.get(), self.server, used)
        except (OSError, ValueError) as error:
            return f"下載不到清單（{type(error).__name__}），下次再試"
        if not codes:
            return "沒有新的"
        lucky = tried = 0
        rejected = dict.fromkeys(REJECTIONS, 0)
        stopped = ""
        for code in codes[:12]:
            result = self._redeem(code)
            if result in (None, "net"):
                stopped = "；" + ("遊戲一直顯示網路異常" if result else "有一個沒有兌換成") + "，後面的下次再試"
                break
            if result in REJECTIONS:
                rejected[result] += 1
            used[code.lower()] = "ok" if result == "ok" else "no"
            tried += 1
            lucky += result == "ok"
            body.sleep(5)                       # 遊戲不讓人連續兌換太快
        note = "獎勵在信箱"
        if collect_mail and lucky and body.layout.name == "touch":   # 單獨執行兌換碼時仍會順便收信
            try:
                if self.chores._mail() == "領完了":
                    note = "信箱也領了"
            except PlayerDecision:
                raise
            except Stuck as problem:
                self.run.say(str(problem))
        details = "".join(f"，{REJECTIONS[key]} {n} 個" for key, n in rejected.items() if n)
        return f"試了 {tried} 個，成功 {lucky} 個" + (f"（{note}）" if lucky else "") + details + stopped

    def _prepare_code(self, code):
        """只有確認選單、唯一兌換入口及表單，才可複製和貼上免費兌換碼。"""
        body = self.body
        menu = self.chores._open_menu()
        lay = menu.layout
        k = lay.width / 1280
        names = tuple(t for t in menu.texts if fold(t.text) in MENU_LABELS)[:3]
        if not body.tap((lay._x("R", 1140 * k), 86 * lay.unit), strict=True, expect=False, on=menu, keep=names):
            raise Stuck("開啟選單更多功能時觸控中斷")
        body.sleep(.9)
        for _ in range(3):
            menu = self.chores._menu_frame()
            lay = menu.layout
            k = lay.width / 1280
            area = (lay._x("R", 900 * k), menu.h * .12, lay._x("R", 1195 * k), menu.h * .45)
            doors = [t for t in menu.read(area) if CODE_DOOR.match(fold(t.text))]
            if len(doors) > 1:
                raise Stuck("選單有多個兌換碼入口，已停止")
            if doors:
                if not body.tap(doors[0], strict=True, on=menu):
                    raise Stuck("開啟兌換碼時觸控中斷")
                break
            body.sleep(.5)
        else:
            self.run.say("選單裡找不到「兌換碼」")
            return None

        def shown(view):
            self._redeem_guard(view)
            if reward_receipt(view) or view.has(W.BLANK):
                raise PlayerDecision("開啟兌換碼時出現未處理的領獎畫面")
            return view if self._code_shell(view) else None

        view = body.until(shown, 5)
        if not view:
            raise Stuck("沒有確認兌換碼表單，未貼上兌換碼")
        if not body.hands.copy(code):
            self.run.say("沒辦法把兌換碼放進剪貼簿")
            return None
        lay = view.layout
        k = lay.width / 1280
        if not body.tap((lay._x("C", 1008 * k), 351 * lay.unit), strict=True, expect=False, on=view, keep=self._code_shell(view) or ()):
            raise Stuck("貼上兌換碼時觸控中斷")
        body.sleep(.9)
        view = body.look()
        self._redeem_guard(view)
        allow = body.button(view, PASTE, .3)
        if allow and self._typed(view, code) is None:
            # 手機可能詢問是否允許貼上；單獨的「允許」並不能證明是剪貼簿。
            explicit = fold(allow.text) != fold("允許") or any(fold(w) in view.joined() for w in ("剪貼簿", "剪貼板"))
            if not explicit or view.map is not None or view.dark or view.dim:
                raise PlayerDecision("兌換碼貼上時出現不明許可，請你處理")
            if not body.tap(allow, strict=True, on=view):
                raise Stuck("貼上許可未送出")
            body.sleep(.9)
            view = body.look()
            self._redeem_guard(view)
        return view

    def _redeem(self, code):
        """只記住成功或明確拒絕的結果。網路異常或讀不到結果時下次再試。"""
        body = self.body
        view = self._prepare_code(code)
        if view is None:
            return None
        self._redeem_guard(view)
        if self._typed(view, code) is None:
            self.run.say("兌換碼沒有貼進去")
            return None
        for attempt in range(3):
            for _ in range(4):
                self._redeem_guard(view)
                form = self._code_form(view, code)
                if form and body.tap(form[0], strict=True, on=view, keep=(form[1], self._typed(view, code))):
                    break
                body.sleep(.6)
                view = body.look()            # 玩家碰過、表單換掉或 OCR 漏讀：每次重新核對完整表單再送出
            else:
                raise Stuck("兌換碼的視窗認不出來，這次先略過兌換碼")
            seen = self._answer()
            if seen != "net":
                break
            self.run.say("遊戲說網路異常，等一下看看有沒有換到")
            for _ in range(10):                              # 常常其實換到了，只是「兌換成功」晚幾秒才跳出來
                body.sleep(.6)
                view = body.look()
                self._redeem_guard(view)
                late = self._result(view)
                if late == "ok" or late in REJECTIONS:
                    seen = late
                    break
            if seen != "net" or self._typed(view, code) is None:      # 輸入框已經不見了，再按會按到別的東西
                break
        # 結果和清理是不同張畫面；「兌換成功」文字會先畫出來，確認鍵可能晚半秒才出現。
        for _ in range(8):
            view = body.look()
            self._redeem_guard(view)
            yes, no = self._code_buttons(view)
            proof = ()
            if seen == "ok":
                # 成功通知只有一個確認鍵；不接受底下仍有取消的其他問句。
                receipt = view.find(CODE_OK, area=(view.w * .2, view.h * .2, view.w * .8, view.h * .65))
                target = yes[0] if receipt and len(yes) == 1 and not no and fold(yes[0].text) in ("确认", "确定") else None
                proof = (receipt,)
            else:
                form = self._code_form(view, code)
                target = form[1] if form else None
                proof = form[:1] if form else ()
            if target:
                if body.tap(target, strict=True, on=view, keep=proof):
                    break
                body.sleep(.5)
                continue                     # 沒送出就重看；只有仍是同一個結果通知才會再點
            if view.map is not None and not yes and not no:
                break
            if yes or no:
                raise PlayerDecision("兌換結果已換成不明畫面，請你處理")
            body.sleep(.5)
        else:
            raise Stuck("兌換結果的確認鍵沒有出現，這次先略過兌換碼")
        body.sleep(.8)
        return seen

    @staticmethod
    def _redeem_guard(view):
        whole = view.joined()
        raw = "".join(t.text for t in view.texts)
        if (W.payment(view.texts) or W.asks_to_pay(raw) or W.consent(whole, "")
                or any(W.consent(whole, fold(t.text)) for t in view.texts)
                or W.unsafe_confirmation(whole) or W.event_cost(whole, view.texts)
                or (W.asks(raw) and W.deal(whole)) or reward_choice(view)):
            raise PlayerDecision("兌換碼時遇到付款、條款、資源支出或玩家選擇，請你處理")

    @staticmethod
    def _code_buttons(view):
        buttons = [t for t in view.texts if t.y > view.h * .35]
        return ([t for t in buttons if W.CONFIRM.match(fold(t.text))],
                [t for t in buttons if W.CANCEL.match(fold(t.text))])

    def _code_shell(self, view):
        """未貼上前先確認清晰的表單標題與同一排唯一確認／取消。"""
        if view.map is not None or view.dark or view.dim or view.fighting or view.more:
            return None
        title = view.find(CODE_DOOR, area=(view.w * .25, view.h * .15, view.w * .75, view.h * .6))
        yes, no = self._code_buttons(view)
        if (title and len(yes) == 1 and len(no) == 1
                and fold(yes[0].text) in ("确认", "确定") and fold(no[0].text) == "取消"
                and title.y < min(yes[0].y, no[0].y)
                and no[0].x < yes[0].x and abs(yes[0].y - no[0].y) < .08 * view.h):
            return title, yes[0], no[0]
        return None

    def _code_form(self, view, code):
        """只能向清晰、仍有本次碼的表單送出確認。"""
        shell, typed = self._code_shell(view), self._typed(view, code)
        if shell and typed and shell[0].y < typed.y < min(shell[1].y, shell[2].y):
            return shell[1], shell[2]
        return None

    def _answer(self):
        """按了確認之後等遊戲回應。畫面轉圈圈的時候代表還在連線，不算逾時，最多等 45 秒。"""
        end, limit = clock.now() + 14, clock.now() + 45
        while clock.now() < min(end, limit):
            view = self.body.look()
            self._redeem_guard(view)
            found = self._result(view)
            if found:
                return found
            if view.dim:
                end = clock.now() + 6
            self.body.sleep(.5)
        return None

    @staticmethod
    def _result(view):
        """畫面上寫的兌換結果；還沒有結果是 None。"""
        results = ((CODE_OK, "ok"), (NET, "net"), (CODE_USED, "used"),
                   (CODE_EXPIRED, "expired"), (CODE_REJECTED, "no"))
        result = next((result for words, result in results if view.has(words)), None)
        # 只細分原本已判定為「已使用」的回應；不放寬辨識、重試或操作條件。
        if result == "used" and any(label in fold(t.text) for t in view.texts for label in CODE_SAME_TYPE):
            return "same_type"
        return result

    @staticmethod
    def _typed(view, code):
        """輸入框裡是不是真的有這串碼（英文大小寫和 0、O 常會認錯，像就算）。"""
        want = fold(code)
        return next((t for t in view.texts if want in fold(t.text) or near(fold(t.text), want) > .75), None)

    # ---- 成就與開拓歷程 ----

    def _sweep_named_page(self, title, *, tab=None, limit=12):
        """免費單頁仍須辨識來源：入口有反應不等於真的進了成就或指定指南分頁。"""
        name = {"summary": "行動摘要", "journey": "開拓歷程"}.get(tab, "成就")

        def same(view):
            if not self.chores._navigation_clear(view):
                return None
            if view.map is not None:
                raise Stuck(f"未確認{name}頁面，尚未檢查獎勵")
            if not view.title():
                return None
            if not view.has(title, area="title") or (tab and (
                    not view.has(TABS[tab], area="title")
                    or any(k != tab and view.has(other, area="title") for k, other in TABS.items()))):
                raise Stuck(f"未確認{name}頁面，尚未檢查獎勵")
            return True

        def verify():
            if not self.body.until(lambda v: v if same(v) else None, 4):
                raise Stuck(f"未確認清晰的{name}頁面，尚未確認獎勵狀態")

        verify()
        got = self.sweep(limit, on_page=same)
        verify()                            # 領獎收據關閉後也須確認原頁；不把錯頁當「沒有新的」
        return "領完了" if got else "沒有新的"

    def achievements(self):
        if not self.chores.menu(ACHIEVE, "成就"):
            return "找不到"
        self.body.sleep(.8)
        return self._sweep_named_page(ACHIEVE)

    def summary(self):
        """指南第一頁：一個階段四件事，做完一件領一次，四件都做完再領整個階段的星瓊，然後換下一個階段。"""
        self.chores.guide("summary")
        return self._sweep_named_page(W.GUIDE, tab="summary", limit=20)

    def journey(self):
        self.chores.guide("journey")
        return self._sweep_named_page(W.GUIDE, tab="journey", limit=20)

    # ---- 回歸活動 ----

    @staticmethod
    def _on_comeback(view):
        return view.map is None and not Claims._page_transition(view) and RETURN_PAGE.match(view.title())

    def _comeback_view(self):
        for attempt in range(3):
            if attempt:
                self.body.sleep(.5)
            view = self.body.look()
            if self._blocked(view):
                continue
            if RETURN_PAGE.match(view.title()):
                self._event_overlay(view)
            if self._on_comeback(view):
                return view
        raise Stuck("已離開回歸活動或仍在讀取，先停止領取和捲動")

    @staticmethod
    def _comeback_lit(view):
        """左欄橘底黑字（Claude 真畫面審查提供判斷）。保留所有命中：兩個以上不能當成沒看到亮色。"""
        u, lit = view.layout.unit, []
        for t in view.texts:
            if t.x < view.w * .22 and 75 * u < t.y < 560 * u and len(fold(t.text)) >= 3:
                part = view.crop((t.x2 + 12 * u, t.y - 12 * u, t.x2 + 40 * u, t.y + 12 * u))
                red, _, blue = np.median(part.reshape(-1, 3), 0) if part.size else (0, 0, 0)
                if red > 180 and red - blue > 60:
                    lit.append(fold(t.text))
        return lit

    def _comeback_heads(self, view):
        """只認右側標題的已知分頁名稱，不把左側清單當成目前頁。"""
        u = view.layout.unit
        return {fold(t.text) for t in view.texts if t.x > view.w * .5
                and 80 * u < t.y < 290 * u and t.h > 32 * u
                and fold(t.text) in COMEBACK.labels}

    @staticmethod
    def _comeback_matches(name, lit, heads, known):
        """只認一致證據：亮著的分頁與已知右標不得衝突。曾有任一證據後，兩邊都消失不能算成功。"""
        if lit:
            return lit == [name] and (not heads or heads == {name})
        return heads == {name} or (not known and not heads)

    def _comeback_switch(self, name, known):
        """等分頁內容載入。真畫面歸程福利右側寫的是歸程謝禮，因此也核對左欄亮色。"""
        for attempt in range(7):
            self.body.sleep(1.4 if attempt == 0 else .6)
            view = self._comeback_view()
            lit, heads = self._comeback_lit(view), self._comeback_heads(view)
            known = known or bool(lit or heads)
            if self._comeback_matches(name, lit, heads, known):
                return view, known
        return None, known

    def comeback(self):
        """「循星歸程」左邊的分頁：簽到和福利。沒有回歸活動就跳過。"""
        if not self.play.reach():
            return "找不到回歸活動的入口"
        seen, pending, got, still, missed = set(), set(), 0, 0, 0
        scroll_missed = 0
        known = False

        def tabs(view):
            """最下面那個分頁會被禮包的橫幅蓋住一半，要往上捲才點得到。"""
            if not self._on_comeback(view):
                return []
            u, left = view.layout.unit, view.w * .28
            return [t for t in view.texts if t.x < left and t.y < 560 * u and COMEBACK.match(fold(t.text))]

        while still < 2 and len(seen) + len(pending) < 6:
            view = self._comeback_view()
            known = known or bool(self._comeback_lit(view) or self._comeback_heads(view))
            u, left = view.layout.unit, view.w * .28
            tab = next((t for t in tabs(view) if fold(t.text) not in seen | pending), None)
            if tab:
                name = fold(tab.text)
                turned = None
                if self._tab(lambda v: next((t for t in tabs(v) if near(fold(t.text), name) > .7), None)):
                    turned, known = self._comeback_switch(name, known)
                if turned is None:
                    missed += 1                  # 沒有點到或尚未確認換頁，不能當成看過了
                    if missed > 2:
                        return (f"領了 {got} 次，" if got else "") + "有分頁點不到，下次再看"
                    continue
                still = scroll_missed = 0
                confirmed_page = True
                self.run.keep(turned, "回歸頁：" + tab.text)
                def here(v):
                    nonlocal known, confirmed_page
                    if not self._on_comeback(v):
                        confirmed_page = False
                        return False
                    lit, heads = self._comeback_lit(v), self._comeback_heads(v)
                    known = known or bool(lit or heads)
                    confirmed_page = self._comeback_matches(name, lit, heads, known)
                    if not confirmed_page and not lit and not heads:
                        return None         # 可能淡入，不能拿上一幀當領取權限
                    return confirmed_page

                got += self.sweep(6, sign_in=name == fold("三日簽到"), on_page=here)
                (seen if confirmed_page else pending).add(name)
                continue
            if self.body.drag(left * .55, 470 * u, left * .55, 240 * u, .5, on=view) is False:
                scroll_missed += 1
                if scroll_missed >= 3:
                    return (f"領了 {got} 次，" if got else "") + "清單尚未確認全部分頁，下次再看"
                self.body.sleep(.5)
                continue                     # 換了頁或沒有送出滑動，不算已掃過清單
            scroll_missed = 0
            still += 1
            self.body.sleep(.8)
        if pending:
            return (f"領了 {got} 次，" if got else "") + "有分頁尚未確認，下次再看"
        return f"領了 {got} 次" if got else "沒有新的" if seen else "沒有回歸活動"

    # ---- 活動頁 ----

    def event_tabs(self, view):
        """活動頁左邊那一欄的活動名稱；名字長的會折成兩行，接在一起。"""
        lay, u, k = view.layout, view.layout.unit, 1 if view.layout.name == "touch" else 1.5
        left, right = lay._x("L", 26 * k), lay._x("L", 190 * k)
        rows = sorted((t for t in view.texts if left < t.x < right and 66 * u < t.y < 645 * u and t.h > 11 * u and len(fold(t.text)) >= 2), key=lambda t: t.y)
        tabs = []
        for text in rows:
            if tabs and text.y - tabs[-1][2] < 30 * u:
                tabs[-1] = [tabs[-1][0] + text.text, tabs[-1][1], text.y]
            else:
                tabs.append([text.text, text.x, text.y])
        return [(name, x, y) for name, x, y in tabs if len(fold(name)) >= 3]

    def _open_events(self):
        body = self.body
        if not self.respond.home(40):
            raise Stuck("回不到大世界，沒辦法打開活動頁")

        last = None

        def here(v):
            nonlocal last
            last = None
            if self._blocked(v):
                return False
            self.play._list_guard(v)
            last = v
            if v.map is not None or self._page_transition(v) or not HUB.match(v.title()):
                return False
            self._event_overlay(v)
            return True

        self.play.open_events()
        if not body.until(here, 5):
            if last is None or self._page_transition(last):
                raise Stuck("活動頁仍在讀取，先停止切換")
            if not self.respond.home(20):
                raise Stuck("未回到大世界，已停止切換活動頁")
            self.play.open_events(menu=True)
            if not body.until(here, 5):
                raise Stuck("打不開活動頁")
        body.sleep(1.2)

    def _other_page(self, name):
        """點了左邊的「開場好禮先抱走」這種橫幅，會打開另一頁，左邊有自己的分頁。每個分頁都領一遍，再回到活動頁。回傳領到幾次。"""
        self.run.say(f"「{name}」是另外一頁，裡面的分頁也看一遍")
        got, seen, page = 0, [], fold(self.body.view.title())
        scanned = False
        for _ in range(4):
            view = self.body.look()
            if self._blocked(view):
                continue
            self._event_overlay(view)
            if self._page_transition(view):
                self.body.sleep(.5)
                continue
            if view.map is not None or near(view.title(), page) <= .6:
                raise Stuck("已離開活動子頁，尚未確認獎勵")
            scanned = True
            fresh = [t for t in self.event_tabs(view) if not any(near(fold(t[0]), fold(n)) > .8 for n in seen)]
            if not fresh:
                break
            for tab, _, _ in fresh:
                if paid_tab(tab):
                    seen.append(tab)
                    self.run.say(f"「{tab}」是付費分頁，不進入")
                    continue
                if not self._tab(self._named(tab, page)):
                    continue                     # 沒有點到，下一輪再找
                view = self._turned(tab)
                if view is None:
                    continue
                seen.append(tab)
                if near(view.title(), page) <= .6:
                    self.run.say("這裡換成別的頁面了，不在這裡領，回活動頁")
                    self._open_events()
                    return got
                heading = self._event_heading(view, tab)
                if paid_tab(heading) or paid_tab(view.title()):
                    self.run.say(f"「{tab}」顯示付費內容，不領取")
                    continue

                def same_child(v):
                    if v.map is not None or self._page_transition(v) or near(v.title(), page) <= .6:
                        return False
                    current = self._event_heading(v, tab)
                    if paid_tab(current) or paid_tab(v.title()):
                        return False
                    if not current:
                        return None if heading else True  # 原本有文字的子頁失去識別證據，先等新畫面
                    # 共用左上頁名不能證明仍在剛才的子頁；圖片標題轉成文字時也必須對得上。
                    return near(current, heading or fold(tab)) > .8

                self.run.keep(view, f"活動頁：{name}／{tab}")
                got += self.sweep(5, on_page=same_child)
        if not scanned:
            raise Stuck("活動子頁仍在讀取，尚未確認獎勵")
        backs = 0
        for _ in range(7):
            view = self.body.look()
            if self._blocked(view):
                continue
            self._event_overlay(view)
            title = fold(view.title())
            if self._page_transition(view) or view.map is None and (not title or not self.body.same(view)):
                self.body.sleep(.5)
                continue                     # 不在轉場或讀字時已經換掉的畫面送返回，也不能把舊標題當成功。大世界沒有標題可以認，看小地圖就夠了
            if view.map is None and HUB.match(title):
                return got
            if view.map is not None or near(title, page) <= .6 or backs == 3:
                self._open_events()         # 只從已看清的畫面恢復，不從讀取幀盲按
                return got
            self.body.back(view)
            backs += 1
            self.body.sleep(1.2)
        raise Stuck("還沒確認返回活動頁，下次再試")

    def _hub_view(self):
        """只交出最新、清楚而且無遮擋的活動清單。取消提示後仍要重新核對。"""
        for attempt in range(4):
            if attempt:
                self.body.sleep(.5)
            view = self.body.look()
            if self._blocked(view):
                continue
            self.play._list_guard(view)
            if view.map is not None:
                return None
            self._event_overlay(view)
            title = fold(view.title())
            if self._page_transition(view) or not title:
                continue
            return view if HUB.match(title) else None
        return None

    def _scroll_events(self):
        """玩家可能已經離開活動頁。只在旅情事記裡往下捲。"""
        for _ in range(3):
            view = self._hub_view()
            if view is None:
                return False
            lay = view.layout
            x = lay._x("L", 100 if lay.name == "touch" else 150)
            if self.body.drag(x, 560 * lay.unit, x, 260 * lay.unit, .5, on=view) is not False:
                self.body.sleep(.8)
                return True
            self.body.sleep(.3)
        return False

    def events(self):
        """活動頁：每個活動的獎勵都領一遍，能玩的限時活動進去玩。"""
        seen, played, got = self.memo.setdefault("events", {}), [], 0
        names, heads, still, rounds, again = [], [], 0, 0, 0
        unconfirmed, strange, paid = {}, [], []
        self._open_events()
        view = self._hub_view()
        if view is None:
            raise Stuck("讀不到活動頁標題，先停止領取")
        page = fold(view.title())
        listed = lambda title, book, least=.8: any(near(canonical(title), canonical(n)) > least for n in book)
        while rounds < 8:
            view = self._hub_view()
            if view is None:
                raise Stuck("活動頁仍在讀取或已離開，尚未確認全部活動")
            fresh = [t for t in self.event_tabs(view)
                     if not listed(t[0], names) and unconfirmed.get(fold(t[0]), 0) < 2]
            retry = False
            for name, _, _ in fresh:
                if paid_tab(name):
                    names.append(name)                    # 已辨識並略過，不讓下一輪再嘗試進入
                    paid.append(name)
                    self.run.say(f"「{name}」是付費分頁，不進入")
                    continue
                view = self._turned(name) if self._tab(self._named(name, page)) else None
                if view is None:
                    key = fold(name)
                    unconfirmed[key] = unconfirmed.get(key, 0) + 1
                    retry = retry or unconfirmed[key] < 2
                    continue
                unconfirmed.pop(fold(name), None)
                names.append(name)
                self.run.keep(view, "活動頁：" + name)
                if shelf(view):
                    self.run.say(f"「{name}」要花錢買，跳過")
                    continue
                if not HUB.match(view.title()):
                    if paid_tab(view.title()):
                        paid.append(view.title())
                        self.run.say(f"「{view.title()}」是付費分頁，不領取")
                        self._open_events()
                        if self._hub_view() is None:
                            raise Stuck("已離開活動頁，先停止領取")
                        continue
                    if near(view.title(), fold(name)) <= .6:
                        # 打開的不是這個分頁的頁面：不領。後面還有別的活動，所以回活動頁接著看；回不去才停
                        self.run.say(f"「{name}」打開了別的頁面，這個先跳過")
                        self._open_events()
                        if self._hub_view() is None:
                            raise Stuck("已離開活動頁，先停止領取")
                        strange.append(name)
                        continue
                    got += self._other_page(name)
                    heads.append(name)
                    continue
                # 左欄的字又小又壓在圖上，常常認錯；右邊的大標題才準，重複的也靠它認
                tab = name
                name = self._headline(view) or tab
                if paid_tab(name) or paid_tab(self._event_heading(view, tab)):
                    paid.append(name)
                    self.run.say(f"「{name}」是付費分頁，不領取")
                    continue
                if listed(name, heads):
                    continue
                heads.append(name)
                here = partial(self._same_event, name=name, picture=not self._event_heading(view, tab))
                got += self.sweep(6, on_page=here)
                view = self.body.look()
                if not here(view) or excluded(tab, self.skip) or excluded(name, self.skip):
                    continue
                if NOT_PLAY.match(fold(name)) or view.has(OUTSIDE) or self._rest(seen, name) or listed(name, self.listed):
                    continue
                if any(self.play.activity_type(label) == "長期" for label in {name, tab}):
                    continue                    # 這裡只領獎，遊玩由活動清單統一檢查設定與 AI
                if not any(W.starts(fold(t.text)) and t.x > view.w * .4 and t.y > view.h * .5 for t in view.texts):
                    continue
                played.append(name)
            if retry and again < 3:
                again += 1                       # 先不往下捲，同一欄重新找一次
                continue
            rounds += 1
            still = 0 if fresh else still + 1
            if still >= 2:
                break
            if not self._scroll_events():
                raise Stuck("活動頁已切換或讀不到，先停止捲動")
        wins, failed = 0, 0
        for name in played:
            entered = False

            def enter():
                nonlocal entered
                ok = self._enter_event(name)
                entered = entered or ok
                return ok

            before = self.play.gains
            why = self.play.page(name, self.play.tip(name).get("how", TIMED), enter, MINUTES)
            more = self.play.gains - before
            wins += more                       # 已領到也可能剛好換頁，沒能開始玩
            if not entered:
                failed += 1
                self.run.say(f"限時活動「{name}」進不去，下次再試" + (f"（{why}）" if why else ""))
                continue
            if self.play.unverified is True and not more:
                self.run.say(f"「{name}」還沒確認進度，下次再試")
                continue
            # 沒有進展的活動隔三天再看，有進展的明天繼續
            seen[name] = {"day": clock.today(), "idle": not more}
            self.run.say(f"限時活動「{name}」" + (f"拿到 {more} 次獎勵" if more else "沒有新獎勵") + (f"（{why}）" if why else ""))
        result = f"看了 {len(heads)} 個活動，玩了 {len(played) - failed} 個，領到 {got + wins} 次獎勵"
        if unconfirmed:
            result += "，有分頁點不到，下次再看"
        if strange:
            result += "，" + "、".join(f"「{name}」" for name in strange) + "打開了別的頁面，沒有領"
        if paid:
            result += "，略過 " + "、".join(f"「{name}」" for name in paid) + "付費分頁"
        return result + (f"，有 {failed} 個進不去，下次再試" if failed else "")

    @staticmethod
    def _rest(seen, name):
        last = seen.get(name) or next((v for k, v in seen.items() if near(fold(k), fold(name)) > .85), None)
        return bool(last) and clock.today() - last["day"] < (3 if last.get("idle") else 1)

    @staticmethod
    def _headline(view):
        """活動頁右上方那行很大的活動名稱。"""
        u = view.layout.unit
        big = [t for t in view.texts if t.x > view.w * .5 and 80 * u < t.y < 290 * u and t.h > 32 * u and len(fold(t.text)) >= 2]
        return max(big, key=lambda t: t.h).text if big else ""

    def _enter_event(self, name):
        """回到活動頁的這一個活動，把獎勵領掉。"""
        if paid_tab(name):
            return False
        self._open_events()
        view = self._hub_view()
        if view is None:
            return False
        tried, page = set(), fold(view.title())
        for _ in range(8):
            view = self._hub_view()
            if view is None:
                return False
            tabs = sorted(((near(fold(t[0]), fold(name)), t) for t in self.event_tabs(view)), key=lambda v: -v[0])
            for like, (tab, _, _) in tabs[:3]:
                if like < .4 or fold(tab) in tried or paid_tab(tab):
                    continue
                if not self._tab(self._named(tab, page)):
                    continue                     # 沒有點到，不能照畫面上現在的活動領
                view = self._turned(tab)
                if view is None:
                    continue
                tried.add(fold(tab))
                if not HUB.match(view.title()):
                    return False
                head = self._event_heading(view, tab)
                if paid_tab(head):
                    return False
                if not excluded(tab, self.skip) and not excluded(head, self.skip) and near(head or fold(tab), fold(name)) > .8:
                    here = partial(self._same_event, name=name, picture=not head)
                    self.play.gains += self.sweep(5, on_page=here)
                    return here(self.body.look())
            if not self._scroll_events():
                break
        return False

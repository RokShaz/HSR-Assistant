import re

from . import clock, shapes
from . import words as W
from .body import PlayerDecision, Stuck
from .chores import WORLDS_TITLE
from .deployment import _round_receipt, inside
from .respond import reward_choice, reward_receipt
from .words import fold

NAME, TITLE = W.Words("貨幣戰爭"), "貨幣戰爭"
GO = W.Words("前往參與", "傳送", "前往", "參與", "進入")
LOCKED = W.Words("未解鎖")
MODAL_BUTTON = W.Words("確認", "確定", "取消", "同意", "拒絕", "好的", "知道了", "我知道了")
QUESTION = re.compile("是否|(确认|确定)(要|放弃|退出|离开|返回)")             # fold 過的：沒有標點
HOME = W.Words("開始貨幣戰爭", "標準博弈", "進入標準博弈")
RESUME = W.Words("繼續進度", "繼續挑戰")
WAR_CONTENT = W.Words("貨幣戰爭", "入畫奇航")
OTHER_CONTENT = W.Words("差分宇宙")
RESULT = W.Words("挑戰成功", "挑戰失敗", "挑戰結束", "金幣收入總覽")
POINTS = re.compile(r"(\d{1,5})/([1-9]\d{3,4})")
HOW = "貨幣戰爭。選「標準博弈」開始對局，買角色、補滿人就出戰，一輪一輪打完。"
CLAIMED = W.Words("已領取")
RECEIPT_CLOSE = W.Words("點選空白處關閉", "點擊空白處關閉", "空白處關閉", "空白區域關閉",
                        "任意位置關閉", "任意處關閉", "點選空白處開閉")
MOST = 3                  # 一次最多打幾場：標準博弈打完一場就有 18000 分，輸掉的才要再打


class WeeklyScreenDecision(PlayerDecision):
    """不能確認安全離開的貨幣戰爭畫面。上層也不能代按返回。"""


class WeeklyClaimUnknown(PlayerDecision):
    """只是不確定領取結果；可以嘗試經過逐幀核對的明確出口。"""


class WeeklyClaimDecision(WeeklyScreenDecision):
    """保留已完成的對局結果；畫面無法安全接續時留給玩家。"""

    def __init__(self, done, full, why, reason):
        super().__init__(reason)
        self.done, self.full, self.why = done, full, why


class Weekly:
    def __init__(self, chores, play):
        self.body, self.run, self.chores, self.play = chores.body, chores.run, chores, play
        self.points = None        # (現在, 上限)，看不到是 None
        self.receipt_pending = False

    def look(self):
        """打開曠宇紛爭的「貨幣戰爭」，看這一期的積分。回傳那一頁的畫面。"""
        self.points = None
        body = self.body
        self._screen_guard(self.chores.guide("worlds"))
        card = body.until(self._checked(self._card), 5)                     # 這一頁換過去之後，內容會晚一點才出來
        if not card or not body.tap(card, strict=True, expect=False):
            raise Stuck("曠宇紛爭裡找不到「貨幣戰爭」")
        body.sleep(1)
        view = body.until(self._checked(lambda v: v if self._door(v) else None), 5) or body.look()
        self._screen_guard(view)
        self.run.keep(view, "曠宇紛爭")
        if not self._selected(view):
            raise Stuck("指南右側尚未確認是貨幣戰爭，先停止進入")
        # 左欄「差分宇宙」也可能顯示未解鎖，只讀選中玩法的內容區。
        if view.find(LOCKED, area=(view.w * .37, view.h * .22, view.w, view.h * .8)):
            raise Stuck("貨幣戰爭還沒解鎖，要先做支線「真珠的委託」")
        self.points = self._points(view)
        return view

    def enter(self):
        """從曠宇紛爭走到貨幣戰爭的首頁。"""
        body = self.body
        view = self.look()
        self._screen_guard(view)
        door = self._door(view)
        if not door or not body.tap(door, strict=True):
            raise Stuck("貨幣戰爭沒有「前往參與」，可能還沒解鎖")
        home = self._arrive(40)
        if not home:
            raise Stuck("進不去貨幣戰爭")
        self.points = self._points(home) or self.points
        self.run.keep(home, "貨幣戰爭首頁")
        return True

    def visit(self, minutes):
        """任務帶你去打的那一場（支線「真珠的委託」的「試用貨幣戰爭新系統」）：從那個人旁邊的「貨幣戰爭」進去，打完回大世界。
        指南的入口要這個支線做完才會開，所以不能走 enter()；旁邊沒有入口時才從指南進。打完了回傳空的，不然是沒打完的原因。"""
        body, quests = self.body, self.play.quests
        quests.untrack = lambda: None              # 這一場就是任務要打的，不能把任務取消追蹤

        def enter():
            view = body.look()
            if view.map is not None:
                door = next((p for p in quests.prompts(view) if NAME.match(fold(p.text))), None)
                if door is None:
                    return self.enter()
                body.hands.interact(door, body)
                body.sleep(1.5)
            home = self._arrive(20, lambda v: self._home(v) or inside(v))
            if not home:
                raise Stuck("進不去貨幣戰爭")
            self.run.keep(home, "貨幣戰爭首頁")
            return True

        over, why = self.play.match(TITLE, HOW, minutes, enter)
        self.chores.home()
        return "" if over else why or "這次沒有打完，進度存著"

    @staticmethod
    def _season_titles(view):
        # 只認賽季更新說明的上方標題；不能從背景首頁的積分推斷已進入。
        return [t for t in view.read((view.w * .15, view.h * .10, view.w * .8, view.h * .29))
                if fold("賽季更新說明") in fold(t.text)]

    @staticmethod
    def _season_close(view):
        """只找已確認的賽季說明自己右上的叉叉，不用固定座標猜測。"""
        if (view.dark or view.dim or view.map is not None or view.more or view.fighting
                or view.close is not None or len(Weekly._season_titles(view)) != 1
                or Weekly._danger(view) or Weekly._modal(view) or reward_choice(view) or reward_receipt(view)
                or view.has(MODAL_BUTTON) or W.asks("".join(t.text for t in view.texts))):
            return None
        # 參考審查回報的置中視窗，限制在同一橫向標題帶的右側；只接受唯一形狀。
        u, m = view.layout.unit, view.w / 2
        x1, y1 = max(0, round(m + 335*u)), max(0, round(95*u))
        x2, y2 = min(view.w, round(m + 480*u)), min(view.h, round(183*u))
        part = view.crop((x1, y1, x2, y2))
        if not part.size:
            return None
        gray = part[:, :, 0] * .299 + part[:, :, 1] * .587 + part[:, :, 2] * .114
        size = max(1, round(30*u))
        hits = shapes.spots(gray, shapes.draw("close", size, size), least=.8, most=2)
        if len(hits) != 1:
            return None
        _, x, y = hits[0]
        return x1+x, y1+y

    def _arrive(self, seconds, there=None):
        """等待清晰首頁或可確認的賽季說明。總期限不因重試而重新起算。there：怎樣算到了，沒給就是首頁。"""
        deadline, there = clock.now() + seconds, there or self._home

        def ready(view):
            if there(view):
                return view, None
            point = self._season_close(view)
            return (view, point) if point is not None else None

        for attempt in range(3):
            remaining = deadline - clock.now()
            if remaining <= 0:
                break
            result = self.body.until(self._checked(ready), remaining)
            if not result:
                break
            view, point = result
            if point is None:
                return view
            if attempt == 2:
                break
            self.run.say("關閉貨幣戰爭賽季更新說明")
            self.body.tap(point, strict=True, expect=False)
            self.body.sleep(1)
        return None

    @staticmethod
    def _card(view):
        # 切到逐光撿金後，原分頁的卡片和入口還會多留幾幀。
        if (view.map is not None or view.dark or view.dim or view.fighting or view.more
                or Weekly._danger(view) or Weekly._modal(view) or reward_choice(view) or reward_receipt(view)
                or not view.has(WORLDS_TITLE, area="title")):
            return None
        return next((t for t in view.texts if t.x < view.w * .45 and t.y > view.h * .18 and NAME.match(fold(t.text))), None)

    @staticmethod
    def _selected(view):
        """左側清單的名稱始終可見；要另外核對右側已換成貨幣戰爭內容。"""
        area = (view.w * .55, view.h * .1, view.w, view.h * .45)
        return (Weekly._card(view) is not None and view.has(WAR_CONTENT, area=area)
                and not view.has(OTHER_CONTENT, area=area))

    @staticmethod
    def _door(view):
        """右側已確認玩法的唯一入口。"""
        if not Weekly._selected(view):
            return None
        hits = [t for t in view.read((view.w * .55, view.h * .7, view.w, view.h))
                if GO.match(fold(t.text))]
        return hits[0] if len(hits) == 1 else None

    @staticmethod
    def _home(view):
        if (view.map is not None or view.dark or view.dim or view.more or view.fighting
                or Weekly._danger(view) or Weekly._modal(view) or reward_choice(view) or reward_receipt(view)
                or view.has(WORLDS_TITLE, area="title") or view.has(RESULT) or Weekly._season_titles(view)):
            return None
        area = (view.w * .45, view.h * .5, view.w, view.h)
        specific = view.find(HOME, area=area)
        if specific:
            return specific
        # 「繼續進度／挑戰」不是貨幣戰爭專有；要看首頁標題，不能把結算或其他活動當作已進入。
        return view.find(RESUME, area=area) if view.has(NAME, area=(0, 0, view.w * .3, view.h * .16)) else None

    @staticmethod
    def _points(view):
        """「週期積分 0/18000」，在左下角。數字可能和「積分」在同一行，也可能分開。"""
        guide = Weekly._selected(view)
        if not guide and not Weekly._home(view):
            return None
        prefix = "周期积分" if guide else "积分"
        u, values = view.layout.unit, []
        region = view.read((0, view.h * .7, view.w * .5, view.h))
        for label in region:
            key = fold(label.text)
            if not key.startswith(prefix):
                continue
            rest = key[len(prefix):].lstrip(":")
            if rest:
                values.append(rest)
            else:
                values.extend(fold(t.text) for t in region if 0 < t.x - label.x <= 310 * u
                              and -15 * u <= t.y - label.y <= (15 if guide else 35) * u
                              and "/" in fold(t.text))
        if len(values) == 1 and (hit := POINTS.fullmatch(values[0])):
            now, most = map(int, hit.groups())
            if now <= most:
                return now, most
        return None

    @property
    def full(self):
        return bool(self.points) and self.points[0] >= self.points[1]

    def play_out(self, minutes):
        """打到積分滿、時間到，或打完 MOST 場。回傳 (打完幾場, 積分滿了沒, 沒有繼續的原因)。"""
        end, done, why = clock.now() + minutes * 60, 0, ""
        uncertain = False
        self.look()
        while not self.full and done < MOST and clock.now() < end:
            if self.points:
                self.run.say(f"貨幣戰爭的積分 {self.points[0]}/{self.points[1]}")
            before = self.points
            over, why = self.play.match(TITLE, HOW, (end - clock.now()) / 60, self.enter)
            if not over:
                break
            done += 1
            try:
                self.look()                      # 打完回到指南再看一次積分
            except Stuck as problem:
                # 對局確實完成，但讀取積分或確認畫面失敗。保留場數，別讓上層通用返回或再開場。
                self.points = None
                why = "看不到積分，這一場已打完，請你處理畫面"
                raise WeeklyClaimDecision(done, False, why, f"{why}；{problem}") from problem
            if before and self.points and (self.points[1] != before[1] or self.points[0] < before[0]):
                # 換期或 OCR 讀錯都可能造成上限變化/分數倒退；不能再開局或記成已滿。
                self.points, uncertain = None, True
                why = "看不到積分的可靠變化（分數下降或上限改變），先停在這一場"
                break
            if before and self.points == before:
                why = "打完一場積分沒有增加"
                break
            if not self.points:
                why = "看不到積分，先打一場"
                break
        full = self.full
        if done or full:
            try:
                try:
                    if not uncertain:
                        self._claim()
                except WeeklyClaimUnknown as problem:
                    # 沒認出獎勵頁不是付款錯誤。保留附註，但只能經明確、安全的出口離開。
                    why = "；".join(filter(None, (why, str(problem))))
                except PlayerDecision:
                    raise
                except Stuck as problem:                     # 進不去首頁：積分已經確認過，不算這一項失敗，獎勵下次再領
                    why = "；".join(filter(None, (why, f"積分獎勵沒有領：{problem}")))
                self._return_from_claim()
            except PlayerDecision as problem:
                reason = "；".join(filter(None, (why, str(problem))))
                raise WeeklyClaimDecision(done, full or self.full, why, reason) from problem
        else:
            self.chores.home()
        return done, full or self.full, why

    @staticmethod
    def _danger(view):
        whole = view.joined()
        raw = "".join(t.text for t in view.texts)
        return (W.payment(view.texts) or W.asks_to_pay(raw)
                or W.consent(whole, "") or W.unsafe_confirmation(whole)
                or any(W.consent(whole, fold(t.text)) for t in view.texts)
                or W.event_cost(whole, view.texts)
                or (W.asks(raw) and ("同意" in whole or W.deal(whole))))

    @staticmethod
    def _modal(view):
        # 中央對話框的確認或取消，不是底部首頁「開始貨幣戰爭」或清單圖示。
        # 未知問句也可能蓋住指南／積分／大世界，不允許背景文字繼續提供操作資格。
        if view.has(MODAL_BUTTON, area=(view.w * .2, view.h * .35, view.w * .8, view.h * .85)):
            return True
        # 按鈕可能尚未讀到；中央問句也不能讓背景指南、積分或收據繼續操作。
        # 只認真的在問要不要的句子：開局的旁白「準備好開始了嗎？先來認識一下奇遇夥伴吧！」和教學的「確認後就選好主角和光環」不是確認視窗。
        question = view.read((view.w * .2, view.h * .2, view.w * .8, view.h * .65))
        return bool(QUESTION.search(fold("".join(t.text for t in question))))

    @staticmethod
    def _reward_guard(view, allow_receipt=False):
        # 背景的首頁、指南甚至小地圖仍可能看得見。只有本輪成功領取後的完整收據可關閉。
        # 最後一輪剛好升級時，按了返回之後還會看到幾張寫著「等級提升 Lv.5」的結算頁，那不是收據
        if reward_choice(view) or _round_receipt(view) and not allow_receipt:
            raise WeeklyScreenDecision("貨幣戰爭有尚未處理的領獎或自選獎勵，請你處理")

    @staticmethod
    def _screen_guard(view, allow_receipt=False):
        if Weekly._danger(view):
            raise WeeklyScreenDecision("貨幣戰爭遇到付款、條款或資源支出，請你處理")
        if Weekly._modal(view):
            raise WeeklyScreenDecision("貨幣戰爭出現不明確認，請你處理")
        Weekly._reward_guard(view, allow_receipt)

    @staticmethod
    def _checked(classify):
        def check(view):
            Weekly._screen_guard(view)
            return classify(view)
        return check

    @staticmethod
    def _claim_guard(view, allow_receipt=False):
        if Weekly._danger(view):
            raise WeeklyScreenDecision("領取積分獎勵時遇到付款、條款或資源支出，請你處理")
        if Weekly._modal(view):
            raise WeeklyScreenDecision("積分獎勵頁出現不明確認，請你處理")
        Weekly._reward_guard(view, allow_receipt)

    @staticmethod
    def _receipt(view):

        return (view.map is None and not view.dark and not view.fighting and not view.more
                and not view.has(W.CONFIRM, W.CANCEL)
                and any(fold(t.text) in W.GOT.labels for t in view.texts if abs(t.x - view.w / 2) < view.w * .2 and t.y < view.h * .5)
                and any(RECEIPT_CLOSE.match(fold(t.text)) for t in view.texts if t.y > view.h * .7))

    def _return_from_claim(self):

        body, previous, shut, gloomy = self.body, None, 0, 0
        for _ in range(45):                                  # 一次大約一秒
            view = body.look()
            self._screen_guard(view, allow_receipt=self.receipt_pending and shut < 3 and self._receipt(view))
            if (view.map is not None and not view.close and not view.dark and not view.dim
                    and not view.fighting and not view.more):
                self.receipt_pending = False
                return
            if self.receipt_pending and self._receipt(view) and shut < 3:
                shut += body.tap("blank", strict=True)     # 沒送出就重看；只在同一種收據上重試
                body.sleep(.9)
                continue
            # 整頁都暗的多半是讀取，等它過去；看得到標題和叉叉、等了七八秒還是一樣，就只是顏色深的頁面
            gloomy = gloomy + 1 if view.dim and view.close else 0
            if not view.dark and (not view.dim or gloomy > 6) and view.texts:
                raw = "".join(t.text for t in view.texts)
                if (view.map is not None or view.fighting or view.more or view.options and not view.close or W.asks(raw)
                        or view.has(W.CONFIRM, W.CANCEL, W.GOT, W.BLANK)):
                    raise WeeklyScreenDecision("無法確認可以安全返回大世界，請你處理")
                self.receipt_pending = False
                key = (view.joined(), view.close)
                if view.close and key != previous and body.tap(view.close, strict=True):
                    previous = key
            body.sleep(.9)
        raise WeeklyScreenDecision("無法確認已返回大世界，請你處理")

    @staticmethod
    def _prize(view):
        # 手機實際獎勵頁尚未確認；只接受模擬頁的完整標題，不能從一般領獎字樣猜。
        return (view.map is None and not view.dark and not view.dim and not view.fighting
                and not view.more and not Weekly._home(view)
                and any(fold(t.text) == fold("積分獎勵") for t in view.read("title")))

    def _claim(self):
        """只在已確認的積分獎勵頁領一次，不在未知畫面代按。"""
        self.receipt_pending = False
        self.enter()
        body = self.body
        for _ in range(3):
            view = body.look()
            self._claim_guard(view)
            if not self._home(view) or view.dim:
                raise WeeklyClaimUnknown("無法確認貨幣戰爭首頁，請你處理")
            signs = [t for t in view.texts if t.x < view.w * .4 and t.y > view.h * .6
                     and (fold(t.text) == "积分" or
                          (fold(t.text).startswith("积分") and POINTS.fullmatch(fold(t.text)[2:].lstrip(":"))))]
            if len(signs) == 1 and body.tap(signs[0], strict=True):
                break
            body.sleep(.5)                 # 入口漏讀或手勢被打斷，重新確認首頁及唯一入口
        else:
            raise WeeklyClaimUnknown("無法確認積分入口，獎勵尚未核對")
        body.sleep(1.2)
        claimed, closed = False, 0
        for _ in range(6):
            view = body.look()
            self._claim_guard(view, allow_receipt=claimed and closed < 3 and self._receipt(view))
            if view.has(W.CONFIRM, W.CANCEL) or view.options and not view.close and not self._receipt(view):
                raise WeeklyScreenDecision("積分獎勵頁出現不明確認，請你處理")
            if claimed and closed < 3 and self._receipt(view):
                # 只有成功點下本頁領取後，才可關閉中央完整領獎標題的收據。剛跳出來的時候點了會沒反應，所以最多點三次
                closed += body.tap("blank", strict=True)
            elif view.map is None and not view.dark and not view.dim:
                receipt = any(fold(t.text) in W.GOT.labels for t in view.texts
                              if abs(t.x - view.w / 2) < view.w * .2 and t.y < view.h * .5)
                if self._prize(view) and not receipt and not view.has(W.BLANK):
                    takes = [t for t in view.texts if W.takes(fold(t.text))]
                    # 每一列自己可能也寫著「可領取」「領取」：只按最下面中間那一顆「一鍵領取」
                    every = [t for t in takes if fold(t.text) == fold("一鍵領取")
                             and abs(t.x - view.w / 2) < view.w * .2 and t.y > view.h * .7]
                    # 只有標題可能是載入或 OCR 漏讀，不能當作獎勵已領。需見已領列，或本輪確實關過收據。
                    known_claimed = view.has(CLAIMED, area=(0, view.h * .15, view.w, view.h))
                    if not takes and known_claimed or claimed and closed and not every:
                        self.receipt_pending = False
                        self.run.keep(view, "貨幣戰爭積分")
                        return
                    if not claimed and takes:
                        if len(every) != 1:
                            raise WeeklyClaimUnknown("無法確認積分的唯一一鍵領取按鈕，請你處理")
                        claimed = self.receipt_pending = body.tap(every[0], strict=True)
            body.sleep(.9)
        raise WeeklyClaimUnknown("無法確認積分獎勵頁或領取結果，沒有繼續代按")

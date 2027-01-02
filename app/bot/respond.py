"""自動應對：不管現在跳出什麼（劇情、選項、教學、彈窗、簡訊、戰鬥），都知道下一下要按哪裡。"""
import re

from . import clock, deployment, puzzles
from . import words as W
from .body import PlayerDecision
from .explore import Chart
from .market import Market, tips
from .words import fold

# 這些選項會結束對話或拒絕，有別的可以選時先不選
AWAY = W.Words("再見", "離開", "算了", "沒什麼", "没什么", "下次再說", "下次再说", "先不", "還沒準備", "还没准备", "再等等", "稍等",
               "我再想想", "拒絕", "結束對話", "结束对话", "返回", "不用了", "暫時不", "暂时不", "還有事", "还有事", part=True)
CHOICE = W.Words("請選擇獎勵", "選擇獎勵", "自選獎勵")
SHORT_TEAM = deployment.SHORT_TEAM
HUB = W.Words("旅情事記", "旅情事记", "旅情見聞", "旅情见闻", "活動札記", "活动札记", part=True)       # 活動頁左上角的標題
ASKING = re.compile("付款|支付|付费|结[账帐]|googleplay|支付宝|微信|是否|同意|确认|确定|取消|消耗|花费|扣除|使用|购买|兑换|抽取|要花|吗")
NOTICE_PAGE = W.Words("信箱", "郵箱", "郵件", "循星歸程", "獎勵指南")
BY_HAND, HITS = 2, 90     # 自動按了幾次都開不起來就自己按普通攻擊；一場最多按幾下（教學戰三四個敵人，二三十下就打完）
SPEED_ICON = .45         # 加速圖示在不在。真手機畫面（1560×720，3,009 張）：加速關著、圖示是灰的時候相似度多半只有 .55～.62（138 張裡 132 張在 .5 以上），
                         # 開著的 254 張最低 .699。沒被認成戰鬥的 2,586 張裡超過 .45 的 24 張，逐張看過都是戰鬥（暫停鍵被大招動畫或狀態列蓋住、或正在淡出），圖示確實在。
                         # 門檻放 .62 的話，自動和加速都關著的戰鬥會被當成沒有圖示


def covered(view):
    """上面有沒有蓋著彈窗：畫面中央有整塊亮色面板。"""
    small = view.image[::20, ::20].astype("int16")
    h, w = small.shape[:2]
    middle = small[int(h * .3):int(h * .7), int(w * .3):int(w * .7)]
    return (middle.min(2) > 205).mean() > .45


def shelf(view):
    """活動頁裡賣禮包的那一頁（「重逢簽到禮包」NT$170）：標題還是活動頁，只是寫著標價。什麼都不按，換下一個活動或關掉就好。
    一定要看得到叉叉。只要在問什麼（嗎、問號）、或出現付款、購買、使用、消耗、同意、確認這些字，就不算，照付款畫面處理。"""
    whole = view.joined()
    if not view.close or any(mark in text.text for text in view.texts for mark in "?？"):
        return False
    return bool(HUB.match(view.title()) and not view.dark and not view.dim and (W.priced(view.texts) or "储值" in whole or "充值" in whole)
                and not covered(view) and not view.options and not view.more and not ASKING.search(whole) and not W.asks_to_pay("".join(t.text for t in view.texts))
                and not W.consent(whole, "") and not W.event_cost(whole, view.texts) and not W.RESTRICTED.match(whole))


def reward_receipt(view):
    """只認中央上方的完整領獎標題。信件正文、任務條件和側欄也可能提到「獲得物品」。"""
    return any(fold(t.text) in W.GOT.labels for t in view.texts
               if abs(t.x - view.w / 2) < view.w * .2 and t.y < view.h * .5)


def reward_choice(view):
    """要玩家自己挑的整頁。只有上方中央的選擇標題才算，選項名稱與說明裡也可能提到自選獎勵。
    標題被浮窗或動畫擋住時看按鈕：一般詢問的「取消／確認」在畫面 65～70% 高，這種整頁的在最下面（約 90%）。
    認錯成一般詢問就會按下「確認」，選了不能反悔，所以寧可多取消一次。"""
    low = [fold(t.text) for t in view.texts if t.y > view.h * .84]
    if any(W.CONFIRM.match(t) for t in low) and any(W.CANCEL.match(t) for t in low):
        return True
    top = [fold(t.text) for t in view.texts if abs(t.x - view.w / 2) < view.w * .2 and t.y < view.h * .22]
    return any(CHOICE.match(t) for t in top) or (
        fold("憶持光匣") in top and any(t.endswith(fold("獎勵")) for t in top))


class Responder:
    def __init__(self, body, skip_story=True):
        self.body, self.run = body, body.run
        self.skip_story = skip_story
        self.nonmain = False
        self.event = False        # 在玩活動，備戰和結算由專用流程處理
        self.market = False       # 貨幣戰爭的整頁選擇有人處理（market.py）
        self.chosen = {}          # 這段對話選過的選項，避免一直重複問同一句
        self.reconnect_count, self.retry_after = 0, 0.0
        self.fight_since = 0.0
        self.losses = self.wins = 0
        self.fights = 0           # 打完幾場（贏的和輸的都算，大世界的戰鬥不一定看得到「勝利」）
        self.auto_tried = 0.0
        self.auto_failed = 0      # 按了自動卻沒有打開的次數：有些小遊戲右上角也有暫停鈕，看起來像戰鬥
        self.auto_off = 0         # 連續幾次清楚地看到自動關著
        self.autoed = False       # 這一場看過自動開著
        self.lit = None           # 戰鬥裡上一張像教學亮框的是哪一塊
        self.by_hand, self.hand_at = 0, -9.0      # 這一場自己按了幾下普通攻擊、上一下是什麼時候
        self.fast, self.slow = False, 0      # 看過加速開著（遊戲會記住）；還沒看過的話，連續幾次看到它沒有亮
        self.quiet = 0            # 連續幾次看不出是什麼畫面
        self.popping = 0          # 「出戰人數不足」的視窗跳出來，還看不到按鈕幾次
        self.odd, self.odd_at = 0, -9.0      # 戰鬥還沒打完，畫面卻像在收錢：連續幾次、最近一次是什麼時候
        self.tutor = 0
        self.bare = None          # 從什麼時候開始，人在大世界卻看不到小地圖
        self.coached = {}         # 教學亮著的那一塊按過幾次
        self.moves = {}           # 劇情裡要你動手的那行字（「長按交付火種」）試過幾次
        self.last = ""

    def step(self, view):
        """處理一次。回傳做了什麼（字串）；沒有要處理的回傳 None，表示在大世界或一般頁面。"""
        kind = self._step(view)
        if kind in (None, "fight", "talk", "choose", "skip"):
            self.reconnect_count, self.retry_after = 0, 0.0
        if kind != self.last and kind:
            self.run.trace("應對", kind, "")
        self.last = kind
        self.quiet = self.quiet + 1 if kind == "unknown" else 0
        return kind

    def _step(self, view):
        body = self.body
        if view.dark:
            body.sleep(.6)
            return "loading"
        # 教學、對話和備戰特例都不能蓋過付款提示。戰鬥的按鈕看得清清楚楚時不用查：跳動的數字會讀成「£1」「71$r」
        if self.event and not view.fighting and W.payment(view.texts):
            return self.protect_prompt(view, view.joined())
        if view.fighting:
            return self._fight(view)
        if view.map is not None and not self._popup(view):
            self._fight_over()                   # 大世界的戰鬥打完會直接回到地圖，不一定有「勝利」的畫面；不收掉的話，下一場會接著算時間
            self.chosen.clear()
            self.moves.clear()
            self.tutor = 0
            self.bare = None
            return None
        if self._no_minimap(view):
            if clock.now() - self.bare < 3:          # 剛傳送過來、畫面正在變亮的時候，小地圖也會晚一點才看得到
                body.sleep(.5)
                return "loading"
            view.layout.bare = True                  # 之後的每一張都照沒有小地圖的地方來看，看到小地圖才改回來
            view.__dict__.pop("map", None)
            return None
        if view.more:
            if self.fight_since and not self.event and self.last in ("talk", "skip"):
                self._fight_over()               # 打完直接接劇情，沒有「勝利」的畫面：連兩張都是對話就是打完了，下一場重新算。活動自己算輸贏，不動它
            # 選項和「下一句」不會同時出現，能跳就跳
            if self._skip(view):
                return "skip"
            body.tap("advance")
            body.sleep(.25)
            return "talk"
        return self._read(view)

    def _no_minimap(self, view):
        """人走得動，卻沒有小地圖：有些劇情裡的地方「該區域無法查看導航」。左上角追蹤任務的圖示只有在大世界才看得到（對話、戰鬥、選單都會收起來）。
        不看有沒有對話選項：隊伍的名字也像一排選項。"""
        if self.event or not view.badge or view.close or self._popup(view):
            self.bare = None
            return False
        self.bare = self.bare or clock.now()
        return True

    # ---- 戰鬥 ----

    def _fight(self, view):
        now, self.odd = clock.now(), 0
        reference = getattr(self.body, "reference", None)
        if reference is not None:
            reference.observe(view, now)
        if not self.fight_since:
            self.fight_since = now
            self.run.say("戰鬥中")
        if now - self.fight_since > 25 * 60:
            from .body import Stuck
            raise Stuck("這場戰鬥打了超過 25 分鐘，先停下來")
        if not self.event and not self.autoed and self._lesson(view):
            return "tutorial"
        if view.layout.name == "touch" and view.settled:
            # 放技能時按鈕會淡出淡入，完整顯示的時候才判斷；連續兩次都看到關著才按，按錯了反而會把自動關掉
            on, quick = view.switch_on("auto"), view.switch_on("speed")

            if not self.event and not (on or quick) and view.icon("fast", view.around("speed", 40, 20), 29, 17)[0] <= SPEED_ICON:
                self.auto_off = 0
                self.body.sleep(1.2)
                return "fight"
            self.auto_off = 0 if on else self.auto_off + 1
            # 放技能時加速也會變灰，和關著分不出來。遊戲會記住這個開關，所以看過一次開著就不再管它
            self.fast = self.fast or bool(quick)
            self.slow = self.slow + 1 if on and not self.fast else 0
            hand = not self.event and self.auto_failed >= BY_HAND
            if on:
                self.auto_failed, self.autoed = 0, True
            elif self.event and self.auto_failed >= 3:
                self.auto_failed = 0
                self.fight_since = 0.0
                return "game"
            if now - self.auto_tried > (20 if hand else 4):
                if self.auto_off >= 2:
                    self.body.tap("auto")
                    hand = False       # 等下一張畫面再決定是否普攻
                    self.auto_failed += 1
                    self.auto_tried, self.auto_off = now, 0
                    self.body.sleep(.4)
                elif self.slow >= 6:
                    self.body.tap("speed")
                    self.auto_tried, self.slow = now, 0
            if hand and not on:
                self._hit(now)
        elif view.layout.name == "desk" and self.body.hands.needs_auto(view):
            if now - self.auto_tried > (20 if self.auto_failed >= BY_HAND else 8):
                self.body.hands.press("auto")
                self.auto_tried, self.auto_failed = now, self.auto_failed + 1
            elif not self.event and self.auto_failed >= BY_HAND:
                self._hit(now)
        elif view.layout.name == "desk":
            self.auto_failed, self.autoed = 0, True
        self.body.sleep(1.2)
        return "fight"

    def _lesson(self, view):

        hint = view.coach
        if not hint:
            self.coached.clear()
            self.lit = None
            return False
        key = hint.talk, round(hint.spot[0] / 40), round(hint.spot[1] / 40)
        if self.lit != key:
            # 連兩張都亮著同一塊才按。教學會停著等你；一般戰鬥裡暗的畫面加上青綠色的特效，偶爾也有一張像亮框（3,009 張真畫面裡有 2 張）
            self.lit = key
            return False
        times = self.coached.get(key, 0)
        if times >= 6:
            return False
        self.coached[key] = times + 1
        if not times:
            self.run.say("照戰鬥教學按亮著的地方")
        spot = hint.spot
        if hint.talk and times % 2:

            spot = hint.spot[0], hint.box[3] - 10 * view.layout.unit
        self.body.tap(spot, expect=False)
        self.body.sleep(1.2)
        return True

    def _hit(self, now):
        """自動按了幾次都開不起來：還沒解鎖自動戰鬥（新帳號的前幾場），或這一場不給開。自己按普通攻擊，不用戰技點、也不花東西。
        輪到敵人時按了沒有反應，所以隔一下按一次就好。一場最多按 HITS 下，免得把別的畫面當成戰鬥一直按。"""
        if now - self.hand_at < 1.5 or self.by_hand >= HITS:
            return
        if not self.by_hand:
            self.run.say("這場戰鬥開不了自動，自己按普通攻擊")
        self.by_hand, self.hand_at = self.by_hand + 1, now
        if self.body.layout.name == "touch":
            self.body.tap("hit", expect=False)
        else:
            self.body.hands.press("hit")

    # ---- 有字的畫面 ----

    def _popup(self, view):
        """大世界上面有沒有蓋著彈窗。"""
        return covered(view)

    def _story(self, view):
        """劇情對話：有對話選項，沒有彈窗、沒有叉叉，也不是「確認／取消」。真的付款視窗不會長這樣，但支線的台詞常常會說
        「貨到付款」「請你設定支付密碼」「儲值的錢還不夠」，不能當成在收錢而停下來。寫著真錢標價的照樣要擋。"""
        return bool(not self.event and view.options and not view.close and not self._popup(view) and not W.priced(view.texts)
                    and not W.asks_to_pay("".join(text.text for text in view.texts))
                    and not (self.body.button(view, W.CONFIRM) and self.body.button(view, W.CANCEL)))

    def _choices(self, view):
        """對話選項裡可以自己選的，空的就是要請玩家決定。
        前面在問要不要用掉、丟掉某種資源、道具或裝備：不猜哪個答案是同意，只按完整、明確的拒絕。
        其他的對話：本身寫著銷毀、卸下、購買這類的不選；劇情只有那一句可以回、前面也不是在問，就照樣往下走。"""
        taken = {id(text) for text, _ in view.options}
        raw = "".join(text.text for text in view.texts if id(text) not in taken)
        asking, told = W.asks(raw), fold(raw)
        if self._story(view):
            told = re.sub("储值|充值|课金", "", told)
        if asking and (W.deal(told) or W.event_cost(told)):
            return [item for item in view.options if W.safe_refusal(fold(item[0].text))]
        available = [item for item in view.options if not W.event_cost(fold(item[0].text))]
        safe = [item for item in available if not W.unsafe_choice(fold(item[0].text))]
        return safe if safe or asking or self.event else available

    def _skip(self, view):
        if not self.skip_story or not view.skip:
            return False
        self.body.tap(view.skip)
        self.body.sleep(.7)
        self._skipping(self.body.look())
        return True

    def _skipping(self, view):
        """遊戲在問「是否跳過目前段落對話？」：照設定答，回傳有沒有答。下面附的劇情梗概是故事，可能寫著「卸下心防」「銷毀」「支付獎金」，
        不是在問你要不要花東西，所以只看問句和兩顆按鈕；寫著真錢標價的不算。"""
        ask = any(W.SKIP_ASK.match(key) and key.startswith("是否") and len(key) < 18 or W.RECAP.match(key) for key in (fold(t.text) for t in view.texts))
        yes, no = self.body.button(view, W.CONFIRM), self.body.button(view, W.CANCEL)
        if not ask or not yes or not no or abs(yes.y - no.y) > 14 * view.layout.unit or W.priced(view.texts):
            return False
        if self.nonmain:
            whole = "".join(fold(t.text) for t in view.texts)
            if W.FOREVER.match(whole) or any(keyword in whole for keyword in
                    ("影响的选择", "影响后续剧情", "预设的选择", "默认选择", "剧情分支")):
                raise PlayerDecision("跳過會替你做劇情選擇，請先決定是否跳過")
            question = [t for t in view.texts if W.SKIP_ASK.match(fold(t.text)) or W.RECAP.match(fold(t.text))]
            if not self.body.same(view, yes, no, *question, window=(yes, no, *question)):
                self.body.sleep(.3)
                return True  # 畫面已改變，這一輪不要再用舊畫面點別的
        self.body.tap(yes if self.skip_story else no)
        if self.skip_story:
            self.run.say("跳過一段劇情")
        self.body.sleep(1.0)
        return True

    def _read(self, view):
        body, texts = self.body, view.texts
        folded = [fold(t.text) for t in texts]
        raw = "".join(t.text for t in texts)
        whole = "".join(folded)

        if self._skipping(view):
            return "confirm"
        # 亮框、投資卡和主角頁也可能被儲值視窗蓋住，先處理它。
        if W.payment(texts) or W.asks_to_pay(raw) or W.consent(whole, ""):
            if protected := self.protect_prompt(view, whole):
                return protected
        if self.event and self.market and tips(view):
            return "deployment"
        # 主角光環也有教學箭頭與「確認」，不能交給通用教學、對話或活動試按。
        if deployment.hero_choice(view):
            if not self.event:
                raise PlayerDecision("請先在遊戲選好主角和光環")
            return "deployment"
        # 「投資策略」這種整頁的選擇，卡片上會寫著「消耗金幣」之類的字，不是在問要不要花帳號裡的東西
        if self.event and self.market and (Market.choice(view) or deployment.finished(view)):
            self._fight_over()
            return "deployment"
        # 輸掉一輪也有收入總覽，按「繼續挑戰」接著打，不是整場打輸
        if self.event and deployment.settlement(view):
            if self.fight_since and view.has(W.WON):
                self.wins += 1
            self._fight_over()
            return "deployment"
        if self.event and deployment.battling(view):
            # 放技能時只剩最上面那一條。這時候沒有東西要按，頭像旁邊的「試用」也不是按鈕
            self.fight_since = self.fight_since or clock.now()
            body.sleep(1.0)
            return "fight"
        # 授權、消耗提示可能同時寫著「網路連線」或「獲得物品」，先於重連和領獎處理。
        if protected := self.protect_prompt(view, whole):
            return protected
        # 選擇獎勵的確認鈕即使不能按，畫面上還是讀得到「確認」。
        if reward_choice(view):
            self.defer_reward(view)
            return "deferred"

        if not self.event and W.NAMING.match(whole) and view.map is None and len(texts) <= 14:
            raise PlayerDecision("這裡要取名字，請你自己輸入，確認後會自動繼續")

        if not self.event and view.map is None and not view.close and len(texts) <= 10 and any(W.PICKING.match(key) for key in folded):
            raise PlayerDecision("這裡要你自己選一個，選好之後會自動繼續")
        if SHORT_TEAM.match(whole):
            from .body import Stuck
            cancel = body.button(view, W.Words("取消"), .5)
            if not cancel and self.popping < 3:
                self.popping += 1
                body.sleep(.5)
                return "short_team"
            self.popping = 0
            if not cancel or not body.tap(cancel):
                raise Stuck("出戰人數不足，請先檢查隊伍")
            self.run.say("隊伍還沒滿，先取消出戰")
            body.sleep(.8)
            return "short_team"
        if self.coach(view):
            return "tutorial"

        # 戰鬥結果
        if view.has(W.LOST):
            self.losses += 1
            self._fight_over("戰敗")
            self.run.say("這場打輸了")
            self._dismiss(view)
            body.sleep(1.5)
            return "lost"
        if self.fight_since and view.has(W.WON):
            self.wins += 1
            self._fight_over("勝利")
        if self.event and deployment.board(view):
            self._fight_over()
            return "deployment"
        leave = self.stage_end(view)
        if leave:
            if self.nonmain and not body.same(view, leave):
                body.sleep(.3)
                return "loading"
            self._fight_over()
            body.tap(leave)
            body.sleep(2.0)
            return "stage"
        blank = view.find(W.BLANK)
        if blank:
            self._fight_over()
            body.tap("blank")
            body.sleep(.8)
            return "blank"

        # 連線與登入
        if W.AGAIN_ASK.match(whole):
            button = body.button(view, W.RETRY) or body.button(view, W.CONFIRM)
            if button:
                # 重試兩次仍未恢復就拉長間隔，期間繼續辨識新畫面。
                remaining = self.retry_after - clock.now()
                if remaining > 0:
                    body.sleep(min(3, remaining))
                    return "reconnect"
                if not body.tap(button, on=view):
                    body.sleep(.5)
                    return "reconnect"
                self.reconnect_count += 1
                if self.reconnect_count >= 2:
                    self.retry_after = clock.now() + 30
                    self.run.say("已重試連線，30 秒內不再重複點擊")
                else:
                    self.run.say("連線中斷，重新連線")
                body.sleep(6)
                return "reconnect"
        enter = view.find(W.ENTER)
        if enter and len(texts) < 40:
            body.tap(enter)
            body.sleep(5)
            return "enter"
        if view.has(W.SUPPLY) and not view.close and not view.has(W.SHOP) and not body.button(view, W.CANCEL):
            body.tap("blank")
            body.sleep(1.5)
            return "supply"

        # 問你要不要的彈窗
        yes, no = body.button(view, W.CONFIRM), body.button(view, W.CANCEL)
        talk = yes and yes in [text for text, _ in view.options]            # 對話選項剛好寫著「好的」「確定」，不是彈窗的按鈕
        if yes and (no or len(texts) <= 12) and (not talk or yes in [text for text, _ in self._choices(view)]):
            return self._ask(view, whole, yes, no)

        # 「二次元JUMP！」過不了時遊戲給的捷徑。教學頁的標題也叫「快速開拓」，那一頁有說明文字
        quick = view.find(W.QUICK_GO)
        if quick and not self.event and not view.lesson and "一段时间" not in whole and "快速传送" not in whole:
            self.run.say("用「快速開拓」直接到終點")
            body.tap(quick)
            body.sleep(1.2)
            return "confirm"

        # 教學：有「關閉」就關，沒有就翻下一頁
        # 地圖頁上自己的箭頭也是青色的，剛好拖到上面中間時會很像教學的圖示
        # 旅情事記的背景動畫也會在上方亮起青綠色。活動頁有自己的標題與關閉鍵。
        event_page = self._page(view) and view.has(W.EVENT_MENU, area="title")
        done, lesson = body.button(view, W.CLOSE), view.lesson and not event_page and not Chart.here(view)
        if done and (lesson or abs(done.x - view.w / 2) < view.w * .16):
            body.tap(done)
            body.sleep(.7)
            return "tutorial"
        if lesson:
            body.tap("page_next")
            body.sleep(.6)
            return "tutorial"

        if self._gesture(view):
            return "gesture"
        # 右上角有叉叉或返回箭頭的是一般頁面；上面一列一列的屬性長得很像對話選項，不能點
        if self._page(view):
            return "page"
        # 對話選項
        if view.options:
            return self._choose(view)
        if self._skip(view):
            return "skip"
        # 商店的叉叉沒認到：不能當成劇情一直點，當成一般頁面，讓呼叫的人去關
        if any(W.SHOP_TAB.match(fold(t.text)) and t.y < view.h * .7 for t in texts):
            return "page"
        # 劇情演出：點一下會出現「跳過」，也會讓對話往下走。換頁的瞬間也是空的，連看兩次都空才點，免得點到剛出現的按鈕
        if len(texts) <= 6 and view.map is None:
            if self.last == "scene":
                body.tap("advance")
            body.sleep(.5)
            return "scene"
        return "unknown"

    def defer_reward(self, view):
        """縮短浮窗讓出取消鍵。只按明確的取消，離開後才允許後續操作。"""
        self.run.say("自選獎勵留給你")
        for _ in range(3):
            cancel = next((t for t in view.texts if fold(t.text) == "取消"
                           and t.y > view.h * .6 and t.x < view.w * .5), None)
            # 玩家剛好碰了螢幕的話這一下不會點出去，重新看一次再按
            if cancel and self.body.tap(cancel, on=view):
                self.body.sleep(.8)
                if self.body.until(lambda v: not v.dark and not v.dim and not reward_choice(v)
                                   and (v.close or v.map is not None or v.has(W.GOT, W.BLANK)), 4):
                    return
                raise PlayerDecision("未確認離開自選獎勵，請手動查看")
            self.body.sleep(.5)
            view = self.body.look()
            if not reward_choice(view):
                return                   # 玩家自己關掉或選好了
        raise PlayerDecision("自選獎勵需要你決定，沒有按確認")

    def coach(self, view):
        """教學硬要你按的那一塊：其他地方按了都沒有用。只有說明的話點一下換下一句。
        同一塊按了三次還在（要用拖的，或其實不是教學），就回傳 False，交回原本的流程。"""
        hint = view.coach
        if not hint:
            self.coached.clear()
            return False
        left, top, right, bottom = hint.box
        words = "".join(fold(t.text) for t in view.texts if left < t.x < right and top < t.y < bottom)
        if W.payment(view.texts) or hint.talk and len(words) < 6 or not hint.talk and W.COSTLY.match(words):
            return False
        key = hint.talk, round(hint.spot[0] / 40), round(hint.spot[1] / 40)
        times = self.coached.get(key, 0)
        if times >= (6 if hint.talk else 3):
            return False
        self.coached[key] = times + 1
        if not hint.talk:
            self.run.say("照教學按亮著的地方")
        self.body.tap(hint.spot, expect=False)
        self.body.sleep(1.0)
        return True

    def _gesture(self, view):
        """劇情演到一半要你動手：長按（「長按交付火種，完成你的使命」）、滑一下、點這裡，光是點畫面不會往下走。
        要按的地方多半就在那行字上面或旁邊：一個位置試一次，試完兩輪還在同一行字就不再試，交回原本的流程。"""
        if self.event or view.close or view.options or view.map is not None:
            return False
        rules = ("hold", W.HOLD), ("slide", W.SLIDE), ("touch", W.TOUCH)
        text, kind, found = next(((t, name, hit) for t in view.texts for name, rule in rules if (hit := rule.search(fold(t.text)))), (None, "", None))
        if not text:
            return False
        u, x, y, middle = view.layout.unit, text.x, text.y, (view.w / 2, view.h / 2)
        if kind == "slide":                                    # 沒寫往哪邊的話四個方向都試
            ways = {"右": (1, 0), "左": (-1, 0), "下": (0, 1), "上": (0, -1)}
            spots = [ways[found[1]]] if found[1] else list(ways.values())
        else:
            spots = [(x, y), (x, max(20 * u, y - 75 * u)), middle, (max(20 * u, text.x1 - 45 * u), y), (x, min(view.h - 20 * u, y + 70 * u))]
        key = fold(text.text)
        times = self.moves.get(key, 0)
        if times >= 2 * len(spots):
            return False
        self.moves[key] = times + 1
        if not times:
            self.run.say("照畫面上寫的做：" + text.text[:20])
            self.run.keep(view, "要動手的劇情：" + text.text[:20], again=True)
        a, b = spots[times % len(spots)]
        if kind == "slide":
            far = 200 * u
            self.body.drag(middle[0] - a * far, middle[1] - b * far, middle[0] + a * far, middle[1] + b * far, .6)
        elif kind == "hold":
            self.body.drag(a, b, a + 1, b, 3.5, hold=False)
        else:
            self.body.tap((a, b), expect=False)
        self.body.sleep(1.0)
        return True

    def stage_end(self, view):
        """副本結算頁的「退出關卡」按鈕；不是結算頁就回傳 None。"""
        leave = self.body.button(view, W.LEAVE_STAGE, .6)
        return leave if leave and (view.has(W.WON) or self.body.button(view, W.AGAIN)) else None

    def _fight_over(self, result="結束未確認"):
        reference = getattr(self.body, "reference", None)
        if reference is not None:
            reference.finish(result)
        if self.fight_since:
            self.fights += 1
            self.run.say("戰鬥結束")
            self.auto_off, self.slow = 0, 0
            self.auto_tried, self.hand_at = 0.0, -9.0
            self.coached.clear()
        self.fight_since, self.auto_failed = 0.0, 0
        self.autoed, self.by_hand, self.lit = False, 0, None

    def _dismiss(self, view):
        for choice in (W.LEAVE_STAGE, W.CONFIRM):
            button = self.body.button(view, choice, .5)
            if button:
                self.body.tap(button)
                return
        self.body.tap("blank")

    def protect_prompt(self, view, whole):
        """沒有讀到取消，不代表畫面只是通知。條款與下載連拒絕也交給玩家。"""
        yes = self.body.button(view, W.CONFIRM)
        if W.consent(whole, fold(yes.text) if yes else ""):
            # 標題畫面下面可能有條款的連結，那不是在問你，照樣可以進遊戲
            return "terms" if yes or not view.find(W.ENTER) else None
        if W.FOREVER.match(whole) and not self._story(view):
            way = self.body.button(view, W.CANCEL) or view.close
            if way and self.body.tap(way):
                self.body.sleep(.8)
            raise PlayerDecision("再往下走，有任務會永遠消失，要不要繼續請你決定")
        if yes and W.EARLY.match(whole) and not self._story(view) and self._early(view, yes):
            raise PlayerDecision("遊戲問要不要提前解鎖（會跳過前面還沒做的劇情），已經先取消，要不要請你決定")
        if (W.payment(view.texts) or W.asks_to_pay("".join(text.text for text in view.texts))) and not self._story(view):
            cancel = self.body.button(view, W.CANCEL)
            if cancel:
                self.body.tap(cancel, strict=True)
                self.body.sleep(.8)
                return "refuse"

            # 真的付款畫面不會自己消失：還沒打完的話停下來多看幾次，連續四次都是才算。這中間什麼都不按
            if self.fight_since:
                self.odd, self.odd_at = self.odd + 1 if clock.now() - self.odd_at < 8 else 1, clock.now()      # 真手機看一次就要三四秒
                if self.odd < 4:
                    self.body.sleep(.6)
                    return "loading"
            raise PlayerDecision("畫面可能涉及儲值或付款，已停止操作")
        if not (yes or "是否" in whole or "确认" in whole) or not (W.unsafe_confirmation(whole) or W.event_cost(whole, view.texts)):
            return None
        # 劇情對話和說明頁也會提到「是否」「銷毀」：沒有「確認」可以按，或前面沒有問「是否」、只有一句「好的」可以回，就不是在問你
        if not self._popup(view) and (not yes and (view.close or view.options)
                                      or yes and "是否" not in whole and [t for t, _ in view.options] == [yes]):
            return None
        way = self.body.button(view, W.CANCEL) or view.close
        if not way:
            raise PlayerDecision("可能消耗資源或更動裝備，無法確認取消，請你處理")
        if self.body.tap(way):           # 玩家剛好碰了螢幕的話沒有點出去，下一輪重新看過再按
            self.run.say("已取消可能消耗資源或更動裝備的操作")
            self.body.sleep(.8)
        return "refuse"

    def _early(self, view, yes):

        no = self.body.button(view, W.CANCEL)
        asked = [t for t in self.body.asked(view, yes) if t is not no]
        words = "".join(fold(t.text) for t in asked)
        if not no or not W.EARLY.match(words) or not ("是否" in words or W.asks("".join(t.text for t in asked))):
            return False
        if self.body.tap(no):
            self.body.sleep(.8)
        return True

    def _ask(self, view, whole, yes, no):
        """已排除消耗與條款。區分一般詢問和只有「確認」的通知。"""
        body = self.body
        refuse = (not self.event and W.COSTLY.match(whole)) or W.QUIT_ASK.match(whole)
        if W.SKIP_ASK.match(whole) and not self.skip_story:
            refuse = True
        if refuse and no:
            self.run.say("彈窗要花掉東西或離開，已取消：" + view.texts[0].text[:30])
            body.tap(no)
            body.sleep(.8)
            return "refuse"
        if refuse and view.close:
            body.tap(view.close)
            body.sleep(.8)
            return "refuse"
        if "关键选择" in whole:            # 「…存在對後續劇情產生影響的關鍵選擇，如跳過對話將採用系統預設的選擇，是否確定跳過？」
            self.run.say("這段劇情有會影響後面的選擇，跳過就用遊戲預設的")
        # 只有一顆「確認」的是通知（例如「兌換成功，請前往信箱領取獎勵」），按了不會花掉東西
        body.tap(yes)
        body.sleep(1.0)
        return "confirm"

    def _choose(self, view):
        """選對話：沒選過的先選，會結束對話的最後才選。會少掉東西的不自己選，只剩那種就請玩家決定。"""
        wary = W.unsafe_confirmation(view.joined()) or W.GIVE_UP.match(view.joined())     # 劇情在問「要刪除這段記憶嗎」：能不答應就先不答應

        def easy(text):                  # 「（跳過解謎）」是另一種顏色的字，常常被讀成右邊另外一塊
            return any(W.EASY_WAY.match(fold(t.text)) and abs(t.y - text.y) < 14 * view.layout.unit and t.x > text.x1 for t in (text, *view.texts))

        def rank(item):
            text, kind = item
            key = fold(text.text)
            return (self.chosen.get(key, 0) * 10 + (6 if kind == "leave" else 0) + (4 if AWAY.match(key) else 0)
                    + (2 if wary and W.AGREE.match(key) else 0) - (8 if easy(text) else 0)), text.y       # 可以不用解謎的話先選那個
        safe = self._choices(view)
        if not safe:
            raise PlayerDecision("這裡的選項可能消耗資源或更動裝備，請你選")
        if not self.event and not wary and self._story(view):
            result = puzzles.answer(view, safe)
            if result:
                self.run.say("教育部答題：" + result.text[:24])
                self.body.tap(result, strict=True, on=view)
                self.body.sleep(.6)
                return "choose"
        text, _ = min(safe, key=rank)
        key = fold(text.text)
        self.chosen[key] = self.chosen.get(key, 0) + 1
        self.run.say("選擇：" + text.text[:24])
        self.body.tap(text)
        self.body.sleep(.6)
        return "choose"

    def _page(self, view):
        """一般頁面：右上角有關閉的叉叉，或回上一頁的箭頭。"""
        return view.close is not None

    def leave_to_player(self, minutes=10):
        """跳出條款或要用行動網路下載：請玩家自己決定。"""
        def handled():
            view = self.body.look()
            yes = self.body.button(view, W.CONFIRM)
            return not view.dark and not view.dim and not W.consent(view.joined(), fold(yes.text) if yes else "")

        self.run.ask("遊戲問你要不要同意條款或下載，請你決定", handled, minutes)

    def home(self, seconds=25):
        """回到大世界：關掉所有頁面與彈窗。"""
        end, left = clock.now() + seconds, False
        while clock.now() < end:
            view = self.body.look()
            if view.map is None and shelf(view):
                self.body.back(view)
                self.body.sleep(.9)
                continue
            # 收信後或回歸頁橫幅可能提到儲值。只允許此處關閉原頁，不把頁面交給活動試按。
            if (not self.event and not view.dark and not view.dim and view.map is None and view.close
                    and W.payment(view.texts) and view.has(NOTICE_PAGE, area="title")
                    and not W.payment(view.texts, notice=True) and not W.consent(view.joined(), "")
                    and not view.more and not view.options and not self._popup(view)
                    and not view.has(W.CONFIRM, W.CANCEL, area=(0, view.h * .35, view.w, view.h))):
                self.body.back(view)
                self.body.sleep(.9)
                continue
            if not left and deployment.inside(view):
                left = True
                if not deployment.leave(self.body):
                    raise PlayerDecision("離不開貨幣戰爭，請先在遊戲裡離開")       # 不在這一頁試別的按鈕
                end = max(end, clock.now() + 15)
                continue
            kind = self.step(view)
            if kind is None:
                return view
            if kind == "terms":
                raise PlayerDecision("條款或下載需要你決定，請先在遊戲處理")
            if kind in ("page", "unknown"):
                if kind == "page" or self.quiet % 3 == 2:
                    self.body.back(view)
                self.body.sleep(.9)
        return None

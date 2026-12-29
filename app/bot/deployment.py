"""貨幣戰爭的手機備戰畫面。候補只移到空格。買角色、選主角和光環、整頁的選擇交給 market.py；它選不出來才請玩家決定。"""
import re

from . import bench, clock
from . import words as W
from .body import PlayerDecision, Stuck
from .market import ARMORY_COST, tips, tips_back
from .outfit import Outfit
from .words import CANCEL, CONFIRM, Words, fold

PREP = Words("備戰階段")
GO = Words("出戰", "選擇主角")
CHOOSE = Words("選擇主角")
RETURN = Words("返回備戰介面", "返回備戰界面")
MATCH = Words("適配角色", "重置")
MISSING = Words("未選擇角色作為主角", "未選擇主角角色和光環", "未選擇光環", part=True)
SHOP, STORE = Words("收起"), Words("商店")
BACK = Words("後台區域", "後臺區域")
BUSY = Words("出售", "賣出", "確認出售")
SHORT_TEAM = Words("可出戰角色人數未達上限", "出戰角色人數未達上限", part=True)
NO_MORE = Words("本局不再提示", "不再提示")  # 缺員視窗的選項字，不點選
RESULT = Words("挑戰結束", "挑戰成功", "挑戰失敗")
FINISHED = Words("返回貨幣戰爭")              # 整場打完的結算頁。照三月七小助手的原始碼，手機上還沒有看過
INCOME = Words("金幣收入總覽")
ROUND = re.compile(r"[1-3]-[1-9]\D{0,2}\d{0,3}%")
NEXT = Words("繼續挑戰")
PAUSE = Words("暫時離開")  # 進度會存著。旁邊的「放棄並結算」會直接結束這一場，不能按
DETAIL = Words("查看詳情", "查看详情")
WAIT = 10                # 換頁、拖曳、收益動畫最多等幾秒
MOVE_WAIT = 4            # 手勢結束後，等人數更新再判斷有沒有補上
AWAY = 8                 # 這麼久沒看到備戰畫面，就是中間打了一場，回來是新的一輪
SELL = 1200, 610         # 拖著候補的卡片時，左右兩邊會出現「出售」，這是右邊那一塊


def hero_choice(view):
    """光環選擇頁有教學箭頭、重置和確認。標題有時被拆成兩行或被擋住。"""
    if view.layout.name != "touch":
        return False
    w, h = view.w, view.h
    title = view.joined((w*.29, 0, w*.71, h*.12))
    # 套用攻略以後最上面會跳出「已開始對○○主角光環的追蹤」，那不是選擇頁
    if fold("主角光環") in title and not re.search("开始对|追", title) or MISSING.match(view.joined((w*.28, h*.76, w*.72, h*.89))):
        return True
    return view.has(RETURN, area=(w*.72, 0, w, h*.16)) and view.has(MATCH)


def board(view):
    """商店的標價也會被辨識成對話選項，要在判讀對話前先分流。"""
    if view.layout.name != "touch":
        return False
    right = (view.w * .72, view.h * .55, view.w, view.h)
    heading = view.has(PREP, area=(0, 0, view.w * .45, view.h * .15))
    if heading and view.has(GO, SHOP, BUSY, area=right):
        return True
    return view.has(BACK) and (heading or view.has(GO, area=right))


MATCH_NOTICE = Words("本局奇遇")
MATCH_CONTINUE = Words("點選空白處繼續", "點擊空白處繼續")
MATCH_NOTICE_LIMIT = 12


def match_notice(view):
    """僅辨認有棋盤背景的已知本局說明，不把一般空白提示當作教學。"""
    from .respond import reward_choice, reward_receipt

    w, h = view.w, view.h
    if (not board(view) or not view.has(MATCH_NOTICE, area=(w*.25, h*.13, w*.75, h*.65))
            or not view.has(W.BLANK)):
        return None
    raw = "".join(t.text for t in view.texts)
    whole = fold(raw)
    buttons = [t for t in view.texts if W.BLANK.match(fold(t.text))]
    # 複查真畫面的夥伴旁白位於右上方（1560×720 約 676,224），不是固定左側句子。
    # 只從「一般問句」檢查排除該區域的旁白；是否／確認／確定仍不能當成旁白，
    # 支出、條款、收據等檢查仍使用完整原文。保留舊有左側已驗證句子。
    def partner_dialogue(t):
        label = fold(t.text)
        return ((w*.3 < t.x < w*.6 and h*.25 < t.y < h*.37
                 and not re.search("是否|确认|确定", label))
                or (t.x < w*.25 and label == fold("準備好了嗎")))

    question_raw = "".join(t.text for t in view.texts if not partner_dialogue(t))
    if (view.has(CONFIRM, CANCEL) or W.payment(view.texts) or W.asks_to_pay(raw)
            or W.consent(whole, "") or W.unsafe_confirmation(whole)
            or W.event_cost(whole, view.texts) or W.deal(whole)
            or W.asks(question_raw) or reward_choice(view) or reward_receipt(view)
            or len(buttons) != 1 or not MATCH_CONTINUE.match(fold(buttons[0].text))
            or not (w*.25 < buttons[0].x < w*.75 and h*.4 < buttons[0].y < h*.95)):
        raise PlayerDecision("本局奇遇有其他提示、獎勵或選擇，請你處理")
    return buttons[0]


def covered(view):
    """棋盤上蓋著別的說明（… 點選空白處繼續），背後的「出戰」「商店」還讀得到。回傳那一行字，沒有就是 None。"""
    if view.dark or view.dim or not board(view) or view.has(CONFIRM, CANCEL):
        return None
    return view.find(W.BLANK, area=(view.w * .3, view.h * .5, view.w * .7, view.h * .97))


def _armory_details(view):
    """辨認和選取都只看中央面板，忽略側欄及下方的同名按鈕。"""
    return sorted((t for t in view.read((view.w * .2, 0, view.w * .82, view.h * .55))
                   if DETAIL.match(fold(t.text))), key=lambda t: t.x)


def armory_choice(view):

    if view.layout.name != "touch" or not view.has(PREP) or not view.has(BACK):
        return False
    panel = fold(view.joined((view.w * .2, 0, view.w * .82, view.h * .55)))
    choose = fold("請選擇1個") in panel or fold("請選擇一個") in panel
    return (fold("武裝箱") in panel and choose and len(_armory_details(view)) >= 2 and not ARMORY_COST.match(panel)
            and not W.deal(panel) and not W.event_cost(panel))


def _armory_pick(view):
    details = _armory_details(view)
    return (details[0].x, view.h * .28) if details else None


def _action(view):
    return next((t for t in view.texts if GO.match(fold(t.text))
                 and t.x > view.w*.72 and .55 < t.y/view.h < .78), None)


def _ready(view, *, after_hero, full=True):
    """浮窗等待期間只讀畫面。即使玩家已選好，也不能沿用這一張的座標。"""
    if (view.dark or view.dim or not board(view) or not view.has(BACK)
            or view.has(SHOP, BUSY, CANCEL, CONFIRM) or hero_choice(view)):
        return False
    go = _action(view)
    if not go or (after_hero and CHOOSE.match(fold(go.text))):
        return False
    count = _count(view)
    return not full or count is not None and count[0] == count[1]


def battling(view):
    """正在打這一輪：畫面最上面一直有「1-7 52%」和剩下的生命。放技能時暫停和自動都會不見，這一條還在。"""
    if view.layout.name != "touch":
        return False
    u = view.layout.unit
    line = "".join(t.text for t in sorted(view.texts, key=lambda t: t.x) if t.y < 40 * u and abs(t.x - view.w / 2) < 260 * u)
    return bool(ROUND.search(line.replace(" ", "")))


def round_button(view):
    """辨識這一輪結算的文字；不表示畫面已可操作。"""
    if view.layout.name != "touch" or not view.has(RESULT, area=(view.w*.3, 0, view.w*.7, view.h*.25)):
        return None

    income = (view.w*.18, view.h*.45, view.w*.48, view.h*.63)
    if view.has(INCOME) or any(fold(t.text) == fold("金幣收入總質") for t in view.read(income)):
        return view.find(NEXT, area=(view.w*.38, view.h*.8, view.w*.62, view.h))



def _round_receipt(view):
    """結算右側的小隊等級提升不是蓋在上面的收據；要求相鄰 Lv. 數字及完整結算。"""
    from .respond import reward_receipt
    if not reward_receipt(view):
        return False
    if not round_button(view):
        return True
    labels = [t for t in view.texts if fold(t.text) in W.GOT.labels
              and abs(t.x - view.w / 2) < view.w * .2 and t.y < view.h * .5]
    level = fold("等級提升")
    for text in labels:
        if (fold(text.text) != level or not view.w * .57 < text.x < view.w * .7
                or not view.h * .17 < text.y < view.h * .35):
            return True
        if not any(re.fullmatch(r"lv[.．]?\s*\d{1,2}", t.text.strip(), re.I)
                   and abs(t.x - text.x) < 100 * view.layout.unit
                   and 15 * view.layout.unit < t.y - text.y < 105 * view.layout.unit for t in view.texts):
            return True
    return False


def _round_blocked(view):
    from .respond import reward_choice

    raw = "".join(t.text for t in view.texts)
    whole = fold(raw)
    return (view.map is not None or view.more or view.fighting or view.has(CONFIRM, CANCEL, W.BLANK)
            or reward_choice(view) or _round_receipt(view) or W.payment(view.texts) or W.asks_to_pay(raw)
            or W.consent(whole, "") or W.unsafe_confirmation(whole)
            or W.asks(raw) and (W.event_cost(whole, view.texts) or W.deal(whole)))


def settlement(view):
    """只取清晰且無其他待處理選擇的結算按鈕。"""
    button = round_button(view)
    return button if button and not view.dark and not view.dim and not _round_blocked(view) else None


def finish_button(view):
    """只辨識結算返回字樣；還不能作為點按或完成證據。"""
    return view.find(FINISHED, area=(0, view.h*.6, view.w, view.h)) if view.layout.name == "touch" else None


def finished(view):
    """整場結算，只接受清晰且沒有玩家選擇的返回按鈕。手機實際結算仍待核對。"""
    from .respond import reward_choice, reward_receipt

    button = finish_button(view)
    if (not button or view.dark or view.dim or view.map is not None or view.more or view.fighting
            or view.has(CONFIRM, CANCEL) or reward_choice(view) or reward_receipt(view)
            or W.payment(view.texts) or W.asks_to_pay("".join(t.text for t in view.texts))
            or W.consent(view.joined(), "")):
        return None
    return button


def _count(view):
    # 人形圖示常被當成 1。「15/5」不採用，若兩邊都合理但互相矛盾就等下一張。
    readings = [(t.text, t.score) for t in view.texts
                if abs(t.x - view.w/2) < 65 * view.layout.unit and 135 < t.y / view.layout.unit < 190]
    if view.reader is not None:
        readings.append(view.line("C", 590, 140, 700, 185, tight=False))
    counts = {}
    for word, score in readings:
        if value := _parse(word):
            counts[value] = max(score, counts.get(value, 0))
    if len(counts) == 1 and max(counts.values()) >= .85:
        return next(iter(counts))


def _parse(word):
    match = re.fullmatch(r"[iI]?([0-9]|10)/([3-9]|10)", fold(word))
    if match:
        used, limit = map(int, match.groups())
        if used <= limit:
            return used, limit


def _slots(view, used, tried):
    """以前排四格、後排六格與已部署人數互相核對。辨識不清的格子不動。"""
    lay, u = view.layout, view.layout.unit

    def sample(cx, cy):
        return view.crop((cx - 30*u, cy - 30*u, cx + 30*u, cy + 30*u))

    empty, occupied = [], 0
    for n, y, step in ((4, 266, 101), (6, 450, 103)):
        for i in range(n):
            x = lay._x("C", 640 + (i - (n-1)/2) * step)
            part = sample(x, y*u)
            if not part.size:
                return None
            contrast = part.mean(2).std()
            if contrast > 25 and (part.min(2) > 115).mean() > .08:
                occupied += 1
            elif contrast < 11 and 35 < part.mean() < 95 and part[:, :, 2].mean() > part[:, :, 0].mean() + 25:
                empty.append((x, y*u))
    if occupied != used or not empty:
        return None
    for i in range(9):
        if i in tried:
            continue
        x = lay._x("C", 206 + 104*i)
        card = sample(x, 596*u)
        badge = view.crop((x+20*u, 552*u, x+43*u, 580*u))
        stars = view.crop((x-29*u, 621*u, x+30*u, 639*u))
        if not card.size or not badge.size or not stars.size:
            continue
        # 物品的「開啟」卡也有圖片，必須同時有右上角的黑白標記和下方的星級。
        r, g, b = stars.transpose(2, 0, 1)
        if (card.mean(2).std() > 25 and (badge.max(2) < 55).mean() > .32
                and (badge.min(2) > 150).mean() > .04
                and ((r > 215) & (g > 175) & (b < 180)).sum() >= 6*u*u):
            return i, (x, 596*u), empty[0]
    return None


def _pause(view):
    """右邊那顆「暫時離開」。字數要一樣，最多認錯一個字：「不暫時離開」「暫時離開嗎」不是它，旁邊的「放棄並結算」差得更遠。"""
    def same(key):
        return any(len(key) == len(label) and sum(a != b for a, b in zip(key, label)) <= 1 for label in PAUSE.labels)
    return next((t for t in view.texts if t.x > view.w*.5 and t.y > view.h*.5 and same(fold(t.text))), None)


def inside(view):
    """人還在貨幣戰爭的一場裡：備戰、選主角，或正在問要不要離開。這幾頁沒有叉叉，一般的返回出不去。"""
    return view.layout.name == "touch" and (hero_choice(view) or board(view) or tips(view) or _pause(view) is not None
                                             or view.has(PAUSE, area=(0, view.h*.5, view.w, view.h)))


def _outside(view):
    """確定已經出來了：看得到大世界的小地圖，或一般頁面右上角的叉叉。讀取的黑畫面、蓋著轉圈圈的不算，那只是還看不出來。"""
    return not view.dark and not view.dim and not inside(view) and (view.map is not None or view.close is not None)


def leave(body):
    """沒有人在旁邊、時間到了，或下一項工作要回大世界：按「暫時離開」，進度存著，下次接著打。
    只按「返回備戰介面」「收起」、左上角的門和「暫時離開」。出不去就回傳 False，不試別的按鈕。"""
    # Responder 在模組頂層也匯入 deployment；在離場時才取共用領獎判斷，不改兩邊的依賴。
    from .respond import reward_choice

    def modal(view):
        return view.has(CONFIRM, CANCEL, area=(view.w*.2, view.h*.25, view.w*.8, view.h*.85))

    def checked(view):
        whole = view.joined()
        raw = "".join(t.text for t in view.texts)
        if (W.payment(view.texts) or W.asks_to_pay(raw)
                or any(W.consent(whole, fold(t.text)) for t in view.texts)
                or W.consent(whole, "")
                or (modal(view) or W.asks(raw)) and (W.unsafe_confirmation(whole)
                    or W.event_cost(whole, view.texts) or W.deal(whole))):
            raise PlayerDecision("離開貨幣戰爭時出現付款、條款或資源支出，請你處理")
        if reward_choice(view) or _round_receipt(view):
            raise PlayerDecision("離開貨幣戰爭時有尚未處理的領獎或自選獎勵，請你處理")
        if view.dark or view.dim:
            return None
        if _outside(view) and modal(view):
            raise PlayerDecision("離開貨幣戰爭時有尚未處理的確認，請你先處理")
        return view if inside(view) or _outside(view) else None

    lay, knocks, paused = body.layout, 0, False
    for _ in range(8):
        view = checked(body.look()) or body.until(checked, 20)
        if view is None:
            return False
        if not inside(view):
            if paused:
                body.run.say("先離開貨幣戰爭，進度存著")
            return True
        way = _pause(view)
        if way and not view.has(CONFIRM, CANCEL):
            paused = body.tap(way) or paused
        elif not view.has(PAUSE) and not modal(view):
            if tips(view) and not view.has(CONFIRM, CANCEL):
                way = tips_back(view)
            elif hero_choice(view) and not view.has(CANCEL):
                way = view.find(RETURN, area=(view.w*.72, 0, view.w, view.h*.16))
            elif view.has(SHOP) and not view.has(CONFIRM, CANCEL):
                way = view.find(SHOP, area=(view.w*.72, view.h*.8, view.w, view.h))
            elif board(view) and not view.has(SHOP, BUSY, CONFIRM, CANCEL):
                # 只有備戰棋盤有左上角的門。還不知道手機兩側留白多寬的話，往裡面多試兩個位置。
                way = lay._x("L", 46) + (0 if lay.sure else (0, 64, 32)[knocks % 3] * lay.unit), 37 * lay.unit
                knocks += 1
            else:
                way = None
            if way:
                body.tap(way)
        body.sleep(1.3)
    return False


class Deployment:
    """每一輪只做一個動作，下一張畫面確定人數增加才算補位成功。
    有 market 的話，每一輪先逛一次商店，主角、光環和整頁的選擇也自己選；沒有的話都請玩家決定。"""

    def __init__(self, body, market=None):
        self.body, self.market = body, market
        self.outfit = Outfit(body) if market else None
        self.known = []                        # 在候補席看過的人：(頭像, 攻略的記號)
        self.sold = self.swaps = self.blurry = 0       # 這一輪賣了幾個、換了幾個、棋盤看不清楚幾次
        self.swap = None                       # 剛才拖去換的人：(頭像, 那一格)，下一張確認有沒有換成
        self.fixed = False                     # 拖到有人的格子不會交換，這一場不再試
        self.shopped = market is None          # 這一輪逛過商店了沒
        self.knocks = 0                        # 按了幾次「商店」
        self.missing = 0                       # 缺商店文字的幀數
        self.notes = 0                         # 連續幾次在點掉蓋在棋盤上的說明
        self.stumped = market is None          # 主角和光環自己選不出來，要請玩家
        self.over = False                      # 整場打完了
        self.before = None
        self.tried = set()
        self.moving = None
        self.moves = 0
        self.last = None
        self.repeats = 0
        self.asked = False
        self.waiting, self.seen, self.cleared = None, clock.now(), False
        self.opening_hero = None
        self.armory_since = self.armory_last = None
        self.armory_taps = 0
        self.notice_taps = 0                  # 多頁奇遇說明獨立於棋盤的重試次數

    @staticmethod
    def past_notice(view):
        """「本局奇遇」早就關掉了：已經打起來，或換成教學的說明和指示（黑幕蓋住人數，也會寫「點選空白處繼續」）。
        人數一直沒讀到時，不能卡在等棋盤。"""
        if view.has(MATCH_NOTICE):
            return False
        return bool((view.fighting or battling(view)) and not board(view) or view.coach)

    def _wait(self, view=None):
        """備戰畫面還在動，等一下再看。人數和出售提示時隱時現也共用同一段等待時間。
        給了 view 的話，等到一半會點一次沒有格子的地方：拖曳被當成點一下時會打開角色或裝備的說明，
        蓋住人數、露出「出售」，不收起來就什麼都不能做。"""
        now = clock.now()
        if self.waiting is None:
            self.waiting, self.cleared = now, False
        elif now - self.waiting >= WAIT:
            raise Stuck("備戰畫面沒有變化，已停止重複操作")
        elif (view is not None and not self.cleared and now - self.waiting >= WAIT / 2
              and not view.dark and not view.dim and not view.has(CONFIRM, CANCEL)):
            self.cleared = True
            self.body.tap((view.layout._x("C", 260), 345 * view.layout.unit), strict=True, expect=False)
        self.body.sleep(.8)
        return True

    def _limited(self, key):
        self.waiting = None
        self.repeats = self.repeats + 1 if self.last == key else 1
        self.last = key
        if self.repeats > 2:
            raise Stuck("備戰畫面沒有變化，已停止重複操作")

    def _tap(self, button):
        self._limited(fold(button.text))
        self.body.run.say("點：" + button.text)
        if self.body.tap(button):
            if CHOOSE.match(fold(button.text)):
                self.opening_hero = clock.now()
            self.body.sleep(1.3)
        return True

    def _player(self, message, *, after_hero):
        def done(view):
            return _ready(view, after_hero=after_hero)

        try:
            pressed = self.body.run.ask(message, lambda: done(self.body.look()), minutes=2)
            # 浮窗的「繼續」會跳過滿員檢查。先等換頁完成，避免把玩家操作中的「確認」交給一般流程。
            if (after_hero or pressed is True) and not self.body.until(done, WAIT):
                raise Stuck("尚未回到滿員的備戰畫面，請確認" + ("主角和光環" if after_hero else "上場人數"))
        except Stuck as problem:
            raise PlayerDecision(str(problem)) from problem
        self.opening_hero = None
        self.last = self.waiting = None
        self.moving, self.moves = None, 0
        self.tried.clear()
        return True

    def _new_round(self):
        self.notice_taps = 0
        self.before = None
        self.tried.clear()
        self.asked = False
        if self.market:
            self.shopped, self.knocks, self.missing = False, 0, 0
            self.sold = self.swaps = self.blurry = 0
            self.swap = None
            self.market.fresh()
            self.outfit.fresh()

    def _hero(self, view):
        """光環選擇頁。自己選得出來就不用等玩家。"""
        if not self.stumped:
            self.body.run.keep(view, "主角光環")
            if self.market.hero(hero_choice):
                return True
            self.stumped = True
            self.body.run.keep(self.body.look(), "主角光環：選不出來", again=True)
        return self._player("請選好主角和光環並在遊戲按確認，回到滿員備戰後自動繼續", after_hero=True)

    def _choose(self, view):
        """整頁的選擇。三張卡都按過還在同一頁的話，請玩家選。"""
        if self.market.choose(view):
            return True
        self.body.run.keep(view, "貨幣戰爭：選不出來", again=True)
        title = self.market.known_choice(view)

        def done():
            fresh = self.body.look()
            if fresh.dark or fresh.dim or fresh.more or fresh.fighting or fresh.map is not None:
                return False
            if page := self.market.choice(fresh):
                return fold(page.title.text) != fold(title.text)
            if self.market.known_choice(fresh):
                return False
            self.market._choice_guard(fresh, None)
            return board(fresh)

        try:
            self.body.run.ask("請在遊戲選一張卡並按確認，選好後自動繼續", done, minutes=2)
        except Stuck as problem:
            raise PlayerDecision(str(problem)) from problem
        self.market.picked.clear()
        return True

    def _store(self, view, close):
        """逛商店。回傳 True 表示這一步做了事；逛完（或商店打不開）回傳 False。"""
        self.last = self.waiting = None
        if close:
            if self.market.shop(view, self._limit(view)):
                return True
            self.shopped = True
            return False
        door = next((t for t in view.texts if STORE.match(fold(t.text)) and t.x > view.w*.72 and t.y > view.h*.8), None)
        if not door and self.missing < 3:
            self.missing += 1
            self.body.sleep(.6)
            return True
        if not door or self.knocks >= 3:
            self.shopped = True
            return False
        self.knocks += 1
        return self._tap(door)

    def _limit(self, view):
        """最多能上幾個人。商店蓋住棋盤時看不到人數，先用上一次看到的，再不然看「Lv.5」。"""
        if self.before:
            return self.before[1]
        level = next((int(m[1]) for t in view.texts if t.x < view.w*.4 and (m := re.fullmatch(r"lv\.?(\d+)", fold(t.text).replace(" ", "")))), 3)
        return max(3, min(10, level))

    def _short(self, go, note):
        """補不滿、已逛過商店才容許缺員出戰；只確認本次送出的同一個明確詢問。"""
        from .respond import reward_choice, reward_receipt

        if not self.market:
            return self._help(note)
        self.body.run.say(note + "，先用現在的隊伍打")
        self._limited("缺人出戰")

        def asked(view):
            raw = "".join(t.text for t in view.texts)
            whole = fold(raw)
            short = SHORT_TEAM.match(whole)
            # 已見明確而清晰的戰鬥不需再點任何按鈕；傷害數字也可能被 OCR 當成幣別。
            if (not short and not view.dark and not view.dim and not view.more and view.map is None
                    and (view.fighting or battling(view)) and not view.has(CONFIRM, CANCEL)
                    and not reward_choice(view) and not reward_receipt(view)):
                return view, None
            if (W.payment(view.texts) or W.asks_to_pay(raw)
                    or any(W.consent(whole, fold(t.text)) for t in view.texts)
                    or reward_choice(view) or reward_receipt(view) or view.has(W.BLANK)
                    or W.unsafe_confirmation(whole) or W.event_cost(whole, view.texts)
                    or W.asks(raw) and W.deal(whole)):
                raise PlayerDecision("缺員出戰時出現付款、領獎或其他選擇，請你處理")
            if view.dark or view.dim or view.map is not None or view.more or view.fighting:
                return None
            if not short:
                if hero_choice(view):
                    return view, None  # 清晰主角頁，由專用流程再辨識，不在此頁確認
                if view.has(CONFIRM, CANCEL):
                    raise PlayerDecision("缺員出戰後出現不明確認，請你處理")
                return None
            # 問句可能分兩列；只接受中央與本次缺員出戰相符的完整問句。
            center = (view.w * .25, view.h * .3, view.w * .75, view.h * .66)
            parts = [t for t in view.read(center) if fold(t.text) != fold("提示") and not NO_MORE.match(fold(t.text))
                     and not CONFIRM.match(fold(t.text)) and not CANCEL.match(fold(t.text))]
            question = "".join(fold(t.text) for t in sorted(parts, key=lambda t: (t.y, t.x)))
            accepted = {label + fold(tail) for label in SHORT_TEAM.labels
                        for tail in ("是否確認出戰", "是否確定出戰")}
            if question not in accepted:
                if any(label in question for label in SHORT_TEAM.labels) and W.asks(question):
                    raise PlayerDecision("缺員出戰的詢問內容不一致，請你處理")
                return None
            yes = [t for t in view.texts if CONFIRM.match(fold(t.text))]
            no = [t for t in view.texts if CANCEL.match(fold(t.text))]
            if len(yes) > 1 or len(no) > 1:
                raise PlayerDecision("缺員出戰有多個確認或取消，請你處理")
            if len(yes) != 1 or len(no) != 1:
                return None
            sure, cancel = yes[0], no[0]
            if (fold(sure.text) not in ("确认", "确定") or fold(cancel.text) != fold("取消")
                    or not view.w * .5 < sure.x < view.w * .82
                    or not view.w * .18 < cancel.x < view.w * .5
                    or not all(view.h * .55 < t.y < view.h * .84 for t in (sure, cancel))
                    or abs(sure.y - cancel.y) > 24 * view.layout.unit):
                raise PlayerDecision("缺員出戰按鈕位置或文字不一致，請你處理")
            return view, sure

        if self.body.tap(go, strict=True):
            # 手勢被玩家中斷才重新核對一遍；不能在舊畫面補按，或交通用流程猜確認。
            for _ in range(2):
                result = self.body.until(asked, 5)
                if not result:
                    raise Stuck("缺員出戰後尚未確認詢問或進入戰鬥，先停止操作")
                _, sure = result
                if sure is None:
                    return True
                if self.body.tap(sure, strict=True):
                    self.body.sleep(1.3)
                    return True
            raise Stuck("缺員出戰確認未送出，先停止操作")
        return True

    def _help(self, note):
        if self.asked:
            raise PlayerDecision(note)
        self.asked = True
        return self._player(note + "。請補好隊伍，滿員後自動繼續", after_hero=False)

    def _people(self, view, used):
        """候補席和棋盤上各是誰，還有棋盤和人數對不對得起來（人剛站上去會發光，要等一下）。"""
        row, seats = bench.bench(view), bench.seats(view) or []
        on = [seat.unit.face for seat in seats if isinstance(seat.unit, bench.Unit)]
        for unit in row:                         # 場上有同一個人的時候，候補的卡片不會顯示記號，那時候看到的不算
            if not isinstance(unit, bench.Unit) or any(bench.alike(unit.face, face) >= bench.SAME for face in on):
                continue
            old = next((i for i, (face, _) in enumerate(self.known) if bench.alike(unit.face, face) >= bench.TWIN), None)
            if old is None:
                self.known.append((unit.face, unit.mark))
            elif unit.mark > self.known[old][1]:
                self.known[old] = unit.face, unit.mark
        self.market.crowd = used + sum(isinstance(unit, bench.Unit) for unit in row)
        clear = all(seat.unit != "?" for seat in seats) and sum(seat.unit is not None for seat in seats) == used
        return row, seats, bool(seats) and clear

    def _room(self, view, row, seats):
        """候補席滿了：賣掉一個用不到的（一顆星、攻略裡沒有、湊不成對的），新買的和掉落的才放得下。"""
        spare = bench.extra(row, seats, self.market.marked) if None not in row and self.sold < 3 else None
        if spare is None:
            return False
        lay = view.layout
        self.sold += 1
        if self.body.drag(*row[spare].spot, lay._x("R", SELL[0]), SELL[1] * lay.unit, .65):
            self.body.run.say("候補席滿了，賣掉一個用不到的人")
            self.market.picks, self.market.heap = 0, 99          # 有空位了，剛才收不起來的可以再收
        self.body.sleep(1.2)
        return True

    def _leaders(self, view, seats):
        """選主角先試誰：攻略裡的、站前台的、星星多的、裝備多的。回傳棋盤上的位置，光環頁也是照這個排。"""
        rank, places = [], {"前": 0, "後": 0}
        for seat in seats:
            place = seat.side, places[seat.side]
            places[seat.side] += 1
            if isinstance(seat.unit, bench.Unit):
                like, sign = max(((bench.alike(seat.unit.face, face), sign) for face, sign in self.known), key=lambda a: a[0], default=(0, 0))
                rank.append(((like >= bench.SAME and sign == 2, seat.side == "前", seat.unit.stars, bench.worn(view, seat), -place[1]), place))
        return [place for _, place in sorted(rank, reverse=True)]

    def _improve(self, row, seats):
        """場上滿了：候補有明顯更好的人就拖過去換。換一次就確認一次，遊戲不給換的話這一場不再試。"""
        if self.swap:
            face, spot = self.swap
            self.swap = None
            done = any(seat.spot == spot and bench.alike(face, seat.unit.face) >= bench.SAME for seat in seats if seat.unit)
            self.fixed = not done
            if done:
                self.body.run.say("換上比較好的人")
        best = bench.better(row, seats, self.known) if not self.fixed and self.swaps < 2 else None
        if not best:
            return False
        index, source, seat = best
        self.swaps += 1
        if self.body.drag(*source, *seat.spot, .65):
            self.swap = row[index].face, seat.spot
        self.body.sleep(1.3)
        return True

    def _armory(self, view, now):
        """每場後的免費局內武裝：選第一張，等它收起來，不連點。"""
        if not armory_choice(view):
            self.armory_since = self.armory_last = None
            self.armory_taps = 0
            return False
        if self.armory_since is None:
            self.armory_since, self.armory_taps = now, 0
        if now - self.armory_since >= WAIT:
            raise Stuck("免費武裝箱沒有收起，已停止重複選擇")
        if self.armory_taps == 0 or now - self.armory_last >= 2:
            point = _armory_pick(view)
            if point and self.body.tap(point, strict=True):
                self.body.run.say("領取免費局內武裝")
                self.armory_taps += 1
                self.armory_last = now
            self.body.sleep(.8)
        else:
            self.body.sleep(.4)
        return True

    def step(self, view):
        now = clock.now()
        if button := round_button(view):
            # 半張結算或背景舊文字不能交給通用處理，也不能先清除本輪商店／補位紀錄。
            if _round_blocked(view):
                raise PlayerDecision("貨幣戰爭結算畫面有尚未處理的選擇，請你先處理")
            if now - self.seen > AWAY:
                self.last = self.waiting = None   # 中間打了一場，不延用備戰的等待時間
            self.seen = now
            if view.dark or view.dim:
                return self._wait()
            self._limited(fold(button.text))
            self.body.run.say("點：" + button.text)
            if self.body.tap(button, strict=True):
                self._new_round()
                self.body.sleep(1.3)
            else:
                self.body.sleep(.5)
            return True
        if notice := match_notice(view):
            if (view.dark or view.dim or view.more or view.fighting or view.map is not None):
                return self._wait()
            # 依複查實際有四頁，獨立限制手勢嘗試（包含未送達），不動棋盤重試紀錄。
            if self.notice_taps >= MATCH_NOTICE_LIMIT:
                raise Stuck("本局奇遇說明一直未結束，已停止重複操作")
            self.notice_taps += 1
            self.waiting = None
            if self.body.tap(notice, strict=True):
                self.body.sleep(.8)
            else:
                self.body.sleep(.5)
            return True
        if self.notice_taps and view.has(MATCH_NOTICE, W.BLANK):
            # OCR 缺字時背景仍可能是棋盤；不能將未知空白提示或其他選擇當成下一頁。
            from .respond import reward_choice, reward_receipt

            raw = "".join(t.text for t in view.texts)
            whole = fold(raw)
            if (view.has(CONFIRM, CANCEL) or W.payment(view.texts) or W.asks_to_pay(raw)
                    or W.consent(whole, "") or W.unsafe_confirmation(whole)
                    or W.event_cost(whole, view.texts) or W.deal(whole)
                    or reward_choice(view) or reward_receipt(view)):
                raise PlayerDecision("本局奇遇後出現其他提示，請你處理")
            return self._wait()
        if self.market and self.market.notice_pending:
            # 剛才在商店讀到奇遇說明；不能把關閉後不明的畫面交給共用試按。
            # _buy_page 先執行商店安全檢查，沒有明確原頁就只等待。
            shop_clear = self.market._buy_page(view, complete=True)
            board_clear = (not shop_clear and view.map is None and not view.more and not view.fighting
                           and _ready(view, after_hero=False, full=False) and _count(view) is not None)
            if not (shop_clear or board_clear):
                return self._wait()
            self.market.notice_pending = False
            self.notice_taps = 0
            self.last = self.waiting = None
            if board_clear and self.market.purchase_uncertain:
                self.shopped = True
        if not view.dark and (W.payment(view.texts) or W.consent(view.joined(), "")):
            raise PlayerDecision("備戰時出現儲值、付款或條款，請你處理")
        if (self.notice_taps and view.map is None and not view.more and not view.fighting
                and not view.has(MATCH_NOTICE, W.BLANK)
                and _ready(view, after_hero=False, full=False) and _count(view) is not None):
            self.notice_taps = 0
        if self.market and self.market.known_choice(view):
            if self.market.choice(view):
                self.opening_hero = self.moving = None
            return self._choose(view)
        if self.market and tips(view):
            self.last = self.waiting = None
            return self.market.advise(view)
        if self.market is None and self._armory(view, now):      # 自己買角色的時候，整頁的選擇都由 market.py 處理
            return True
        if hero_choice(view):
            return self._hero(view)
        if note := covered(view):                              # 本局奇遇在上面處理過了，這裡是別的說明；不點掉就什麼都不能按
            self.notes += 1
            if self.notes > 12:
                raise Stuck("棋盤上的說明一直關不掉")
            self.last = self.waiting = None
            self.body.tap(note, strict=True, expect=False)
            self.body.sleep(.8)
            return True
        self.notes = 0
        if self.opening_hero is not None:
            go = _action(view) if board(view) and not view.dim else None
            if _ready(view, after_hero=True):
                self.opening_hero = None
            elif go and CHOOSE.match(fold(go.text)) and now - self.opening_hero > WAIT / 2:
                self.opening_hero = None         # 還在備戰，是剛才那一下沒有點到，重新來
            elif now - self.opening_hero >= WAIT:
                raise PlayerDecision("看不清主角選擇畫面，請手動確認")
            else:
                self.body.sleep(.6)
            return True
        if self.moving is not None:
            # 拖曳後短暫只剩「確認」或出售區時，不能交給一般的彈窗和活動按鈕。
            if (view.dark or view.dim or not board(view) or view.has(SHOP, BUSY, CONFIRM, CANCEL)
                    or not view.has(BACK) or not _action(view) or not _count(view)):
                if now - self.moving >= WAIT:
                    raise PlayerDecision("補位後看不清隊伍，請你檢查備戰畫面")
                self.body.sleep(.5)
                return True
        if now - self.seen > AWAY:
            self.last = self.waiting = None      # 每一輪都會按一次「出戰」，不是按了沒反應
        self.seen = now
        if (button := finished(view)):
            self._limited(fold(button.text))
            self.body.run.say("點：" + button.text)
            if self.body.tap(button, strict=True):
                self._new_round()
                if self.market:
                    self.market.again()
                    self.known, self.fixed = [], False
                self.over = True       # 已送出返回；呼叫端還要核對首頁
                self.body.sleep(1.3)
            else:
                self.body.sleep(.5)    # 手勢未送達，保留狀態重新讀取
            return True
        if not board(view):
            return False
        go = _action(view)
        close = self.body.button(view, SHOP, .8)
        if view.dim or view.has(BUSY, CONFIRM, CANCEL):
            return self._wait(view)
        if close and close.x > view.w*.72:
            if self.market and self.market.purchase_uncertain:
                # 未確認購買後，只能在重新核對完整商店時收起；遲到收據仍先交玩家。
                if not self.market._buy_page(view, complete=True):
                    return self._wait()
                self.shopped = True
                self._limited(fold(close.text))
                if self.body.tap(close, strict=True):
                    self.body.sleep(1.3)
                return True
            if not self.shopped and self._store(view, close):
                return True
            return self._tap(close)
        if view.has(SHOP) or not go or not view.has(BACK) or not (count := _count(view)):
            return self._wait(view)
        used, limit = count
        row, seats, clear = self._people(view, used) if self.market else ([], [], False)
        if self.market and self.moving is None:
            if not self.market.advised:
                self.market.open_tips(view)
                return True
            if clear and self._room(view, row, seats):
                self.last = self.waiting = None
                return True
        if not self.shopped and self.moving is None:
            self.before = count
            if self._store(view, None):
                return True
        if self.moving is not None:
            if count == self.before and now - self.moving < MOVE_WAIT:
                self.body.sleep(.5)
                return True
            self.moving = None
        if self.market and self.market.gather(view):
            self.last = self.waiting = None
            return True
        if count != self.before:
            self.tried.clear()
            self.moves = 0
            self.asked = False
            self.before = count
        if self.market and not clear and self.blurry < 3:
            self.blurry += 1
            self.body.sleep(.7)
            return True
        if used == limit:
            if self.market and (clear and self._improve(row, seats) or self.outfit.step(view, seats)):
                self.last = self.waiting = None
                return True
            if self.market and CHOOSE.match(fold(go.text)):
                self.market.order = self._leaders(view, seats)
            return self._tap(go)
        if self.moves >= 2:
            return self._short(go, f"補位後人數仍是 {used}/{limit}")
        # 重新辨認當前的候補與空格。只有一人可用時，原卡仍在才會重試。
        move = clear and (bench.pick(row, seats, self.tried) or bench.pick(row, seats)) or _slots(view, used, self.tried)
        if not move and self.tried:
            move = _slots(view, used, set())
        if not move:
            return self._short(go, f"目前上場 {used}/{limit} 人，沒有可確認的補位")
        index, source, target = move
        self.tried.add(index)
        self.moves += 1
        self._limited((count, index))
        self.body.run.say(f"目前 {used}/{limit} 人，" + ("從候補補位" if self.moves == 1 else "重新確認空格後再試一次"))
        self.body.drag(*source, *target, .65)
        self.moving = clock.now()    # 系統回報成功或失敗，都要看接下來的人數
        self.body.sleep(.5)
        return True

import re
from collections import Counter, namedtuple

import numpy as np

from . import bench, words as W
from .body import PlayerDecision, Stuck
from .strip import alike
from .who import bare, plain
from .words import Words, fold, near

# mark：攻略的記號，2 橘色（攻略裡的角色）、1 藍色（羈絆對得上）；tie：2 金框（買了就升星）、1 白框（已經有這個人）
Offer = namedtuple("Offer", "name cost text mark tie", defaults=(0, 0))
CARDS = (-391, -167, 57, 281, 505)                             # 商店五張卡的中心離畫面中間多遠
Choice = namedtuple("Choice", "title sure cards low high")        # cards：每張卡中心的 (x, y)；low、high：卡片的字在哪一段高度
PRICE = re.compile(r"\D([1-5])$")
ARMORY_COST = Words("購買", "兌換", "消耗", "支付", "刷新", "花費", part=True)
LACK = Words("尚未選擇", "未選擇角色作為主角", "未選擇主角角色和光環", "未選擇光環", part=True)
# 標題、每張卡的中心離畫面中間多遠、卡片的高度、字的範圍、要不要按確認
PAGES = ((Words("投資環境"), (0,), 356, (112, 602), True),
         (Words("請選擇投資策略", "投資策略"), (-371, 0, 373), 332, (112, 552), True),
         (Words("補給階段"), (-492, -244, 0, 248, 494), 360, (190, 529), True),
         (Words("簡易武裝箱", "完整武裝箱", "進階武裝箱", "特權武裝箱"), (-306, -66, 178, 418), 190, (93, 300), False))
BOSS, NEXT = Words("本場對局頭目"), Words("下一步")
LEARN, COLLAPSE = Words("購買經驗"), Words("收起")
GOOD = ("金币", "经验", "利息", "招募", "免费", "等级", "大礼包")          # 整頁的選擇先挑對每一輪都有用的
SPARE = 3                  # 上場名額補滿之後，多留幾個人就不再買新面孔，錢留著湊同一個人
ONCE = 10                  # 一次逛商店最多買幾個
LESSON = 4                 # 買一次經驗要幾枚金幣
OPEN = Words("開啟")       # 候補席上的武裝箱
HANDS = 24                 # 一輪最多點幾顆晶礦
BOOK = 1022, 36            # 棋盤右上角「攻略」的圖示，靠右
TIPS = Words("推薦攻略", like="推[荐万兰]攻.")       # 字很小，真畫面上「薦」有一半讀成「万」，「略」也會認錯
APPLY, APPLIED = Words("套用攻略", like="套用攻."), Words("取消套用", "套用中")
KEEP = 50                  # 存著的金幣每十枚有利息，最多算到五十枚


def tips(view):
    """攻略頁：左邊的分頁寫著「推薦攻略」，右邊每一列有「套用攻略」。教學帶過來的也是這一頁。"""
    return (view.layout.name == "touch" and not view.has(LEARN)
            and (view.has(TIPS, area=(0, view.h * .12, view.w * .4, view.h * .27)) or view.has(APPLY, area=(view.w * .75, view.h * .3, view.w, view.h * .85))))


def tips_back(view):
    """攻略頁右上角回棋盤的箭頭。"""
    return view.layout._x("R", 1231), 37 * view.layout.unit


class Market:
    def __init__(self, body, names):
        """names：所有角色的名字（繁體、簡體都給）。"""
        self.body, self.run = body, body.run
        self.names = {plain(bare(n)): bare(n) for n in names if len(plain(bare(n))) >= 2}
        self.again()

    def again(self):
        """新的一場。"""
        self.owned = Counter()                 # 這一場買過誰、幾個
        self.crowd = 0                         # 場上加候補一共幾個人，看到棋盤的時候數的
        self.advised = False                   # 已看到攻略頁，或安全略過本場攻略入口
        self.marked = False                    # 看過攻略的記號：之後只買有記號的和湊星級的
        self.order = []                        # 主角先試誰：棋盤上的位置，例如 ("前", 1)
        self.applied = 0
        self.tips_wait = self.tips_returns = 0
        self.tips_open_attempts = self.tips_open_wait = 0
        self.row = None                        # 商店的名字寫在畫面多高的地方
        self.rounds = 0
        self.picked = {}
        self.fresh()

    def fresh(self):
        """新的一輪：錢又有了，重新逛。"""
        self.rounds += 1
        self.cap, self.bought, self.rolls, self.lessons, self.picks, self.boxes, self.heap = 99, 0, 0, 0, 0, 0, 99
        self.picked.clear()
        self.choice_wait = self.shop_wait = self.lesson_attempts = 0
        self.purchase_uncertain = self.notice_pending = False

    # ---- 商店 ----

    def who(self, word):
        """這幾個字是哪個角色，認不出來是空的。"""
        word = plain(word)
        if len(word) < 2:
            return ""
        like, name = max(((alike(n, word), n) for n in self.names), default=(0, ""))
        return name if like >= .74 else ""

    def offers(self, view):
        """商店現在賣誰、多少錢。價錢有時和名字黏在同一行，有時在名字右邊。"""
        u, rows = view.layout.unit, []
        for text in view.texts:
            if not view.h * .06 < text.y < view.h * .88 or text.h > 40 * u:
                continue
            raw = fold(text.text)
            price = PRICE.search(raw)
            name = self.who(raw) if not price else self.who(raw[:price.start(1)]) or self.who(raw)
            if not name:
                continue
            cost = int(price[1]) if price else self._price(view, text)
            row = next((r for r in rows if abs(r[0].text.y - text.y) < 12 * u), None)
            offer = Offer(name, cost, text, *self._signs(view, text))
            rows.append([offer]) if row is None else row.append(offer)
        best = max(rows, key=len, default=[])
        if len(best) >= 2:
            self.row = best[0].text.y / view.h
        elif self.row is None or not best or abs(best[0].text.y / view.h - self.row) > .02:
            return []                          # 只剩一張的時候，要在看過的那一排才算
        return best[:5]

    @staticmethod
    def _price(view, text):
        """先找名字右邊的價錢。整張漏讀時，只有名字對準手機商店卡位才補讀右下角。"""
        lay, u = view.layout, view.layout.unit
        x = min((640 + c for c in CARDS), key=lambda c: abs(lay._x("C", c) - 97 * u - text.x1))
        center = lay._x("C", x)
        aligned = (lay.name == "touch" and abs(text.y - 236 * u) <= 16 * u
                   and abs(center - 97 * u - text.x1) <= 40 * u)
        for t in view.texts:
            if abs(t.y - text.y) >= 16 * u or not 0 < t.x - text.x < 175 * u:
                continue
            if aligned and abs(t.x - center - 78 * u) > 24 * u:
                continue
            # 金幣圖示黏在左邊時，「3」會讀成「23」「-3」「地3」。
            if len(t.text.strip()) <= 3 and (price := re.search(r"([1-5])$", t.text.strip())):
                return int(price[1])
        if not aligned or view.reader is None:
            return 0
        # 一次只框數字，一次多留一點邊，兩次都看清同一個數字才採用。
        digit, score = view.line("C", x + 67, 220, x + 98, 254, tight=False)
        if score < .9 or not re.fullmatch("[1-5]", digit):
            return 0
        other, score = view.line("C", x + 58, 218, x + 98, 258, tight=False)
        return int(digit) if score >= .9 and other == digit else 0

    @staticmethod
    def _signs(view, text):
        """這張卡上有什麼記號：(攻略的記號, 外框)。名字從卡片左邊開始寫，從名字的位置就知道是哪一張。"""
        lay, u = view.layout, view.layout.unit
        x = min((lay._x("C", 640 + c) for c in CARDS), key=lambda c: abs(c - 97 * u - text.x1))
        if lay.name != "touch" or abs(x - 97 * u - text.x1) > 40 * u:
            return 0, 0
        rims = []
        for side in (-101, 94):                        # 左右兩條邊，取最亮的那一行
            part = view.crop((x + side * u, 70 * u, x + (side + 9) * u, 200 * u))
            if part.ndim != 3 or not part.size:
                return 0, 0
            line = part.mean(0)
            rims.append(line[line.sum(1).argmax()])
        white = all(rim.min() > 135 and rim.max() - rim.min() < 25 for rim in rims)
        gold = all(rim[0] > 110 and rim[0] - rim[2] > 28 for rim in rims)
        return bench.mark(view, x - 75 * u, 60 * u), 2 if gold else int(white)

    @staticmethod
    def kin(view, offer):
        """這張卡的羈絆有幾個是場上已經有的。左邊那一排是場上的羈絆，卡片上的寫在名字上面。"""
        u, name = view.layout.unit, offer.text
        ours = [key for t in view.texts if t.x < view.w * .18 and 170 * u < t.y < 480 * u and len(key := fold(t.text)) >= 2 and not re.search(r"\d", key)]
        card = [key for t in view.texts if name.x1 - 20 * u < t.x < name.x1 + 190 * u and 18 * u < name.y - t.y < 105 * u and len(key := fold(t.text)) >= 2]
        return sum(any(near(a, b) > .7 for b in ours) for a in card)

    def worth(self, offer, limit, kin=0):
        """值不值得買：買了就升星的最先，再來是已經有的、攻略裡的、羈絆對得上的。
        人還不夠才買其他的補位，先挑羈絆和場上一樣的，再挑貴的；都夠了就把錢留著。"""
        have, sign = self.owned[offer.name], 60 if offer.mark == 2 else 25 * offer.mark
        if offer.tie == 2:
            return 300 + offer.cost
        if (have or offer.tie) and (sign or not self.marked):
            return 100 + 20 * (have % 3) + sign + offer.cost
        if sign:
            return sign + 5 * kin + offer.cost
        short = max(sum(self.owned.values()), self.crowd) < limit + (0 if self.marked else SPARE)
        return 10 + 5 * kin + offer.cost if short else 0

    @staticmethod
    def _shop_view(view):
        """只有清晰的同類商店頁能作為購買前後證據；未知選擇先交玩家。"""
        from .respond import reward_choice, reward_receipt

        raw = "".join(t.text for t in view.texts)
        whole = fold(raw)
        if (W.payment(view.texts) or W.asks_to_pay(raw) or W.consent(whole, "")
                or view.has(W.CONFIRM, W.CANCEL, W.BLANK) or reward_choice(view) or reward_receipt(view)
                or W.asks(raw) and (W.unsafe_confirmation(whole) or W.event_cost(whole, view.texts) or W.deal(whole))):
            raise PlayerDecision("貨幣戰爭商店有付款或尚未處理的選擇，請你處理")
        return (view.layout.name == "touch" and not view.dark and not view.dim and view.map is None
                and not view.more and not view.fighting
                and view.has(COLLAPSE, area=(view.w * .72, view.h * .8, view.w, view.h)))

    @staticmethod
    def _buy_page(view, *, complete=False):
        from .deployment import board, hero_choice

        return (Market._shop_view(view) and (not complete or board(view)) and not Market.known_choice(view)
                and not hero_choice(view) and not tips(view) and not view.coach)

    def shop(self, view, limit):
        """商店開著：做一件事回傳 True（外層會重新看過再來），沒有要買的、買不起了回傳 False。"""
        if not self._buy_page(view, complete=True):
            self.shop_wait += 1
            if self.shop_wait >= 12:
                raise Stuck("一直看不清貨幣戰爭的商店，先停止購買")
            self.body.sleep(.6)
            return True
        self.shop_wait = 0
        if self.purchase_uncertain:
            return False           # 本輪不再買、重置或買經驗；外層以這張新商店畫面收起
        if self.bought < ONCE:
            offers = self.offers(view)
            self.marked = self.marked or any(o.mark for o in offers)
            # 不明價錢的卡仍留著核對是否買到，但不能當成免費的一直點。
            goods = [(self.worth(o, limit, self.kin(view, o)), o) for o in offers if 0 < o.cost <= self.cap]
            worth, offer = max(goods, key=lambda g: (g[0], -g[1].text.x), default=(0, None))
            if worth > 0:
                return self._buy(view, offer, offers)
        return self._reroll(view) or self._learn(view, limit)

    def _defer_notice(self, view, *, spent):
        """只把已知無支出奇遇說明交回備戰；已送出購買但未核對則本輪禁止再花。"""
        from .deployment import match_notice

        if not match_notice(view):
            return False
        self.notice_pending = True
        if spent:
            self.purchase_uncertain = True
            self.run.say("購買結果被奇遇說明遮住，本輪先不再購買")
        return True

    def _buy(self, view, offer, offers):
        if not self.body.tap(offer.text, strict=True):
            return True
        self.body.sleep(.9)
        gold = self.gold(view)
        others = [o for o in offers if o is not offer]
        previous = None
        for _ in range(6):
            after = self.body.look()
            if self._defer_notice(after, spent=True):
                return True
            status = None
            if self._buy_page(after, complete=True) and (view.w, view.h) == (after.w, after.h):
                u = after.layout.unit
                goods = self.offers(after)

                def same(old, new):
                    return (old.name == new.name and abs(old.text.x - new.text.x) < 30 * u
                            and abs(old.text.y - new.text.y) < 15 * u)

                present = any(same(offer, new) for new in goods)
                anchor = any(same(old, new) for old in others for new in goods)
                left = self.gold(after)
                delta = gold - left if gold is not None and left is not None else None
                if present and delta in (None, 0):
                    status = False
                elif not present and (delta == offer.cost or delta is None and anchor):
                    status = True
            # 少讀一張卡或動畫閃過不能算買到，至少兩張連續的清晰商店幀同意。
            if status is not None and status == previous:
                if not status:
                    self.cap = offer.cost - 1           # 錢不夠、候補滿了，或按了沒有反應
                    return True
                self.owned[offer.name] += 1
                self.crowd += 1
                self.bought += 1
                self.run.say(f"買了 {offer.text.text.strip()}" + (f"（第 {self.owned[offer.name]} 個）" if self.owned[offer.name] > 1 else ""))
                return True
            previous = status
            self.body.sleep(.35)
        # 沒確認買到，不增人數或購買次數，也不能按下一張。讓外層重讀新幀再收起商店；被別的畫面蓋住的話，也由外層照那個畫面處理。
        self.purchase_uncertain = True
        self.run.say("商店購買結果未確認，本輪先不再購買")
        return True

    @staticmethod
    def _free_button(view):
        # 免費字樣可能殘留在淡入的付費重置、收據或其他選擇頁背後。
        try:
            if not Market._buy_page(view, complete=True):
                return None
        except PlayerDecision:
            return None
        hits = [t for t in view.texts if fold(t.text) == "免费重置" and t.x > view.w * .6
                and view.h * .4 < t.y < view.h * .7]
        if len(hits) != 1:
            return None
        button, u = hits[0], view.layout.unit
        if any(abs(t.x - button.x) < 55 * u and 0 < t.y - button.y < 45 * u
               and re.fullmatch(r"0(?:/\d+|次)?", fold(t.text)) for t in view.texts):
            return None
        return button

    def _reroll(self, view):
        """最後一次免費重置後同一位置會變成付費，等畫面穩定再按。"""
        if self.rolls >= 5 or self.bought >= ONCE or not (button := self._free_button(view)):
            return False
        self.rolls += 1
        fresh = self.body.look(.35)
        target = self._free_button(fresh)
        if (target and (fresh.w, fresh.h) == (view.w, view.h)
                and max(abs(button.x - target.x), abs(button.y - target.y)) <= 8 * view.layout.unit
                and self.body.tap(target, strict=True)):
            self.body.sleep(1.1)
        return True

    @staticmethod
    def _lesson_button(view):
        """只認商店左下唯一的購買經驗，不沿用別頁或重疊的文字。"""
        if not Market._buy_page(view, complete=True):
            return None
        hits = [t for t in view.read((0, view.h * .65, view.w * .35, view.h))
                if LEARN.match(fold(t.text))]
        return hits[0] if len(hits) == 1 else None

    def _learn(self, view, limit):
        """既有局內金幣購買經驗：保留利息、操作前重新核對，操作後看清扣款。"""
        if (self.lessons >= 6 or self.lesson_attempts >= 6
                or sum(self.owned.values()) < limit):
            return False
        reserve = min(KEEP, 10 * self.rounds)
        button, gold = self._lesson_button(view), self.gold(view)
        if not button or gold is None or gold - LESSON < reserve:
            return False
        self.lesson_attempts += 1
        fresh = self.body.look(.35)
        if self._defer_notice(fresh, spent=False):
            return True
        if not self._shop_view(fresh) or (fresh.w, fresh.h) != (view.w, view.h):
            raise Stuck("購買經驗前商店畫面已改變，先停止操作")
        target = self._lesson_button(fresh)
        if (not target or self.gold(fresh) != gold
                or max(abs(target.x - button.x), abs(target.y - button.y)) > 8 * view.layout.unit):
            return True
        if not self.body.tap(target, strict=True):
            return True
        self.body.sleep(.9)
        previous = None
        for _ in range(6):
            after = self.body.look()
            if self._defer_notice(after, spent=True):
                return True
            delta = None
            if self._buy_page(after, complete=True) and (after.w, after.h) == (view.w, view.h):
                left = self.gold(after)
                if left is not None and gold - left in (0, LESSON):
                    delta = gold - left
            if delta is not None and delta == previous:
                if delta == LESSON:
                    self.lessons += 1
                    self.run.say("確認扣除局內金幣，購買經驗")
                else:
                    self.lessons = 99           # 沒扣錢：滿級或沒送達，不再重複
                return True
            previous = delta
            self.body.sleep(.35)
        # 扣款數字無法確認；本輪不再買卡、重置或買經驗，由外層看現在是什麼畫面。
        self.purchase_uncertain = True
        self.run.say("購買經驗結果未確認，本輪先不再消耗局內金幣")
        return True

    @staticmethod
    def gold(view):
        """照真畫面所量到的金幣位置讀取，不能把免費重置次數當成金幣。"""
        u = view.layout.unit
        nearby = [(abs(t.x - view.w + 205 * u) + abs(t.y - 606 * u), int(t.text))
                  for t in view.texts if re.fullmatch(r"\d{1,3}", t.text.strip())
                  and abs(t.x - view.w + 205 * u) < 34 * u and abs(t.y - 606 * u) < 22 * u]
        if len(nearby) != 1:
            return None
        return nearby[0][1]

    # ---- 遊戲推薦的攻略 ----

    @staticmethod
    def _guide_board(view, *, require_store=True):
        """入口只能在完整、清晰、沒有商店／選擇／教學覆蓋的備戰棋盤。"""
        from .deployment import BACK, BUSY, PREP, SHOP, STORE, _action, _count, board, hero_choice

        return (Market._guide_guard(view) and board(view) and not view.coach
                and not tips(view) and not hero_choice(view) and not Market.known_choice(view)
                and view.has(PREP, area=(0, 0, view.w * .45, view.h * .15))
                and view.has(BACK) and _action(view) is not None and _count(view) is not None
                and (not require_store or view.has(STORE, area=(view.w * .72, view.h * .8, view.w, view.h)))
                and not view.has(SHOP, BUSY))

    def open_tips(self, view):
        """入口手勢送達不等於開頁成功。只在完整棋盤重試，最多兩次。
        推薦攻略是加分用的：棋盤清楚、只是入口打不開時就用現有的隊伍打，不能因此把整場停掉。"""
        if not self._guide_board(view):
            self.tips_open_wait += 1
            if self.tips_open_wait >= 12:
                # 其餘備戰證據清楚，只缺商店字樣時略過選用攻略；未知、暗淡或模態仍停。
                if self._guide_board(view, require_store=False):
                    self.advised = True
                    self.run.say("攻略入口看不清楚，先使用現有隊伍")
                    return
                raise Stuck("貨幣戰爭攻略入口一直看不清，先停止操作")
            self.body.sleep(.6)
            return
        self.tips_open_wait = 0
        if self.tips_open_attempts >= 2:
            self.advised = True
            self.run.say("推薦攻略入口未確認開啟，先使用現有隊伍")
            return
        self.tips_open_attempts += 1
        lay = view.layout
        if not self.body.tap((lay._x("R", BOOK[0]), BOOK[1] * lay.unit), strict=True, expect=False):
            self.body.sleep(.5)
            return

        def opened(fresh):
            # 點下去的同時可能跳出對局自己的畫面（「本局奇遇…點選空白處繼續」）：那不是攻略頁的確認，交給外層處理
            return tips(fresh) and self._guide_ready(fresh) and (fresh.w, fresh.h) == (view.w, view.h)

        # 沒有確認打開時不用停：外層會重新看現在是哪一頁。已經在攻略頁就接著套用，還在棋盤就再試一次。
        if self.body.until(opened, 6):
            self.advised = True
        else:
            # 沒有確認成功，不記為已套用；交回外層重新辨識。只有再次清楚見棋盤才可再試。
            self.run.say("推薦攻略尚未確認，重新辨識畫面")

    @staticmethod
    def _guide_guard(view):
        """每一幀先檢查未知選擇；攻略背後殘留文字不是可點按的證據。"""
        from .respond import reward_choice, reward_receipt

        raw = "".join(t.text for t in view.texts)
        whole = fold(raw)
        if (W.payment(view.texts) or W.asks_to_pay(raw) or W.consent(whole, "")
                or view.has(W.CONFIRM, W.CANCEL, W.BLANK) or reward_choice(view) or reward_receipt(view)
                or W.asks(raw) and (W.unsafe_confirmation(whole) or W.event_cost(whole, view.texts) or W.deal(whole))):
            raise PlayerDecision("貨幣戰爭攻略有付款、獎勵或其他確認，請你處理")
        return (view.layout.name == "touch" and not view.dark and not view.dim
                and not view.more and not view.fighting and view.map is None)

    @staticmethod
    def _guide_ready(view):
        side = (view.w * .75, view.h * .15, view.w, view.h * .85)
        return (Market._guide_guard(view) and tips(view)
                and view.has(TIPS, area=(0, view.h * .12, view.w * .4, view.h * .27))
                and view.has(APPLY, APPLIED, area=side))

    def advise(self, view):
        """只在清晰的推薦攻略操作；返回必須看到備戰棋盤。"""
        body, ready = self.body, self._guide_ready(view)
        self.tips_wait = 0 if ready else self.tips_wait + 1
        if not ready and self.tips_wait < 12:
            body.sleep(.6)
            return True
        self.advised = True
        side = (view.w * .75, view.h * .15, view.w, view.h * .85)
        first = ready and view.find(APPLY, area=side)         # 一直看不清楚就不套用，直接回棋盤
        if first and not view.has(APPLIED, area=side) and self.applied < 2 and not self.tips_returns:
            self.applied += 1
            row = [t for t in view.texts if t.x < view.w * .6 and 60 * view.layout.unit < first.y - t.y < 130 * view.layout.unit]

            def applied(fresh):
                if (self._guide_ready(fresh) and (fresh.w, fresh.h) == (view.w, view.h)):
                    return any(APPLIED.match(fold(t.text)) and abs(t.y - first.y) <= 24 * view.layout.unit
                               for t in fresh.read(side))
                return None

            if body.tap(first, strict=True) and body.until(applied, 5):
                title = max(row, key=lambda t: len(t.text), default=None)
                self.run.say("套用遊戲推薦的攻略" + ("：" + title.text.strip()[:24] if title else ""))
            return True
        self.tips_returns += 1
        if self.tips_returns > 2:
            raise Stuck("無法送出貨幣戰爭攻略返回，請你處理")
        if not body.tap(tips_back(view), strict=True):
            body.sleep(.5)
            return True

        def returned(fresh):
            return (fresh.w, fresh.h) == (view.w, view.h) and self._guide_board(fresh, require_store=False)

        if body.until(returned, 5):                  # 還沒確認就由外層重新看；一直停在攻略頁的話上面第三次會停
            self.tips_returns = 0
        return True

    # ---- 主角和光環 ----

    @staticmethod
    def lack(view):
        """還缺什麼：(缺主角, 缺光環)。都選好了是 (False, False)。"""
        text = next((fold(t.text) for t in view.texts if t.y > view.h * .74 and LACK.match(fold(t.text))), "")
        return "主角" in text, text.endswith("光环")

    def hero(self, here):
        """先點一張光環，再把前排的角色拖到中間那一格，都選好了才按「確認」。here(畫面) 是不是還在那一頁。
        前排四個在高度 432、後排六個在 532，站的位置和棋盤上一樣。拖一次就看下面那行紅字有沒有變，沒變換下一個。「重置」要花金幣，不按。"""
        from .deployment import _ready
        from .respond import reward_choice, reward_receipt

        body, tried = self.body, Counter()
        seats = {("前", i): (x, 432) for i, x in enumerate((-109, -36, 36, 109))} | {("後", i): (x, 532) for i, x in enumerate((-175, -105, -35, 35, 105, 175))}
        spots = [seats[key] for key in dict.fromkeys([*self.order, *seats])]
        for _ in range(20):
            view = body.look()
            raw = "".join(t.text for t in view.texts)
            whole, u = fold(raw), view.layout.unit
            active = here(view)
            own = [t for t in view.texts if active and t.y > view.h * .85
                   and abs(t.x - view.w / 2) < 160 * u and fold(t.text) in ("确认", "确定")]
            sure = own[0] if len(own) == 1 else None
            # 光環頁的確認只容許中央底部唯一的那顆；殘留標題或下方按鈕不能跨過其他彈窗。
            if (W.payment(view.texts) or W.asks_to_pay(raw) or W.spends(whole) or W.consent(whole, "")
                    or view.has(W.CANCEL, W.BLANK) or reward_choice(view) or reward_receipt(view)
                    or any(W.CONFIRM.match(fold(t.text)) and t is not sure for t in view.texts)
                    or W.asks(raw) and W.event_cost(whole, view.texts)):
                return False
            if view.dark or view.dim:
                body.sleep(.6)
                continue
            if view.layout.name != "touch" or view.map is not None or view.more or view.fighting:
                return False
            if not active:
                if _ready(view, after_hero=True, full=False):  # 右側明確出戰即已選好主角，不要求補滿
                    if tried["確認"]:
                        self.run.say("主角和光環選好了")
                    return True
                body.sleep(.6)
                continue
            if view.coach and not view.coach.talk and tried["教學"] < 4:
                tried["教學"] += 1
                body.tap(view.coach.spot, strict=True, expect=False)
                body.sleep(1.1)
                continue
            lay = view.layout
            who, halo = self.lack(view)
            if halo:
                if tried["光環"] >= 4:
                    return False
                x = self._halo(view)[tried["光環"] % 2]
                if body.tap((lay._x("C", 640 + x), 310 * u), strict=True):
                    tried["光環"] += 1
            elif who:
                if tried["主角"] >= len(spots):
                    return False
                x, y = spots[tried["主角"]]
                if body.drag(lay._x("C", 640 + x), y * u, lay._x("C", 640), 307 * u, .65):
                    tried["主角"] += 1
            else:
                if not sure or tried["確認"] >= 3:
                    return False
                if body.tap(sure, strict=True):
                    tried["確認"] += 1
            body.sleep(1.1)
        return False

    @staticmethod
    def _halo(view):
        """左右兩張光環先試哪一張：卡片左上角有攻略記號的先，再來是有寫「輸出」的，前排第一個通常是主力。"""
        lay, u, worth = view.layout, view.layout.unit, []
        for side, (x, y) in ((-1, (-577, 104)), (1, (338, 128))):
            sign = max(bench.mark(view, lay._x("C", 640 + x + dx), (y + dy) * u) for dx in (-8, 0, 8) for dy in (-8, 0, 8))
            worth.append((sign, any("输出" in fold(t.text) for t in view.texts if side * (t.x - view.w / 2) > view.w * .15 and t.y < view.h * .6)))
        return (449, -450) if worth[1] > worth[0] else (-450, 449)

    # ---- 棋盤旁邊的東西 ----

    @staticmethod
    def orbs(view):
        """棋盤右上角掉的晶礦：藍色的大球和灰色的小球。那一塊的底是深紫色，綠色的成分只有 40～55，球都在 95 以上。回傳每一顆的中心。"""
        lay, u = view.layout, view.layout.unit
        left, top, step = int(lay._x("C", 640 + 205)), int(66 * u), max(1, round(2 * u))
        part = view.image[top:int(322 * u):step, left:int(lay._x("C", 640 + 462)):step].astype("int16")
        if part.ndim != 3 or min(part.shape[:2]) < 30:
            return []
        g, b = part[..., 1], part[..., 2]
        ball = np.pad(((g > 88) & (b > 120)).astype("int32").cumsum(0).cumsum(1), ((1, 0), (1, 0)))
        size = max(5, round(18 * u / step))             # 灰色小球的直徑大約 26，裡面放得下 18 見方
        full = ball[size:, size:] - ball[:-size, size:] - ball[size:, :-size] + ball[:-size, :-size]
        spots, full = [], full.astype(float)
        while len(spots) < HANDS:
            y, x = np.unravel_index(full.argmax(), full.shape)
            if full[y, x] < .86 * size * size:
                break
            # 大球裡面整片都是滿的，取那一片的中間
            near_by = full[max(0, y - 2):y + size + 6, max(0, x - size):x + size + 6] >= full[y, x] - 1
            ys, xs = np.nonzero(near_by)
            cy, cx = max(0, y - 2) + ys.mean(), max(0, x - size) + xs.mean()
            spots.append((left + (cx + size / 2) * step, top + (cy + size / 2) * step))
            r = round(24 * u / step)
            full[max(0, int(cy) - r):int(cy) + r + 1, max(0, int(cx) - r):int(cx) + r + 1] = 0
        return spots

    @staticmethod
    def _gather_view(view):
        from .deployment import BACK, BUSY, STORE, board

        heading = Market._choice_heading(view)
        Market._choice_guard(view, Market._choice_page(view, heading))
        return (not heading and not view.dark and not view.dim and not view.more
                and not view.fighting and view.map is None and board(view)
                and view.has(BACK) and view.has(STORE) and not view.has(COLLAPSE, BUSY))

    def gather(self, view):
        """晶礦可能觸發新畫面；每顆之間重新辨認棋盤及目標，不能連點舊坐標。"""
        if not self._gather_view(view):
            return False  # 這一張讀不清不收；付款、確認、自選仍由 _gather_view 拒絕
        spots = self.orbs(view) if self.picks < HANDS else []
        if spots and len(spots) >= self.heap:
            self.picks = HANDS                          # 完整試過一遍仍沒少：候補席可能滿了
        elif spots:
            if not self.picks:
                self.run.say(f"收 {len(spots)} 顆晶礦")
            for i, (x, y) in enumerate(spots):
                if i:
                    fresh = self.body.look()
                    if not self._gather_view(fresh) or (view.w, view.h) != (fresh.w, fresh.h):
                        return True
                    # 只按新畫面仍存在且位置一致的晶礦；若已消失，不按背景。
                    nearby = [(a, b) for a, b in self.orbs(fresh) if max(abs(a-x), abs(b-y)) <= 14 * fresh.layout.unit]
                    if len(nearby) != 1:
                        continue
                    x, y = nearby[0]
                if self.picks >= HANDS:
                    break
                self.picks += 1
                if not self.body.tap((x, y), strict=True, expect=False):
                    return True
                self.body.sleep(.25)
            self.heap = len(spots)
            self.body.sleep(1.2)
            return True
        box = next((t for t in view.texts if t.y > view.h * .8 and view.w * .18 < t.x < view.w * .83 and OPEN.match(fold(t.text))), None)
        if box and self.boxes < 6:
            self.boxes += 1
            self.body.tap((box.x, box.y - 30 * view.layout.unit), strict=True)
            self.body.sleep(1.3)
            return True
        return False

    # ---- 整頁的選擇 ----

    @staticmethod
    def _choice_heading(view):
        if view.layout.name != "touch":
            return None
        u, middle = view.layout.unit, view.w / 2
        for text in view.texts:
            if text.y > 140 * u:
                continue
            key = re.sub(r"[请請][选選][择擇]\d*[个個]?$", "", fold(text.text))
            if BOSS.match(key):
                return text, None
            if abs(text.x - middle) <= 250 * u:
                for rule in PAGES:
                    if rule[0].match(key):
                        return text, rule
        return None

    @staticmethod
    def known_choice(view):
        """只辨識整頁選擇的標題；淡入或未出現確認也不能交給通用按鈕。"""
        heading = Market._choice_heading(view)
        return heading[0] if heading else None

    @staticmethod
    def _choice_page(view, heading):
        if not heading:
            return None
        text, rule = heading
        if rule is None:                      # 頭目頁的「下一步」在右下角
            corner = (view.w * .6, view.h * .8, view.w, view.h)
            sure = view.find(NEXT, area=corner) or next((t for t in view.read(corner) if fold(t.text).startswith("下")), None)
            return Choice(text, sure, [], 0, 0) if sure else None
        _, xs, y, (low, high), confirm = rule
        lay, u = view.layout, view.layout.unit
        sure = next((t for t in reversed(view.texts) if t.y > view.h * .8 and t.x > view.w * .4
                     and fold(t.text) in ("确认", "确定")), None)
        if confirm and not sure:
            return None
        return Choice(text, sure if confirm else None, [(lay._x("C", 640 + x), y * u) for x in xs], low * u, high * u)

    @staticmethod
    def _choice_guard(view, page):
        """整頁卡片內容可提局內金幣；只有本頁自己的確認可按，其他提示一律交玩家。"""
        from .respond import reward_choice, reward_receipt

        raw = "".join(t.text for t in view.texts)
        whole = fold(raw)
        if (W.payment(view.texts) or W.asks_to_pay(raw) or W.spends(whole) or W.consent(whole, "")
                or view.has(W.CANCEL, W.BLANK) or reward_choice(view) or reward_receipt(view)
                or any(W.CONFIRM.match(fold(t.text)) and t is not (page.sure if page else None)
                       for t in view.texts if t.y > view.h * .25 and view.w * .2 < t.x < view.w * .95)):
            raise PlayerDecision("貨幣戰爭選擇頁有付款、獎勵或其他確認，請你處理")
        if page and page.cards and not page.sure:  # 武裝箱點下就算選定，只能點免費面板
            panel = view.joined((view.w * .2, 0, view.w * .82, view.h * .55))
            if ARMORY_COST.match(panel) or W.deal(panel) or W.event_cost(panel):
                raise PlayerDecision("武裝箱的免費條件無法確認，請你處理")

    @staticmethod
    def choice(view):
        """只回傳明確可操作的整頁選擇。"""
        page = Market._choice_page(view, Market._choice_heading(view))
        if not page or view.dark or view.dim or view.more or view.fighting or view.map is not None:
            return None
        try:
            Market._choice_guard(view, page)
        except PlayerDecision:
            return None
        return page

    def choose(self, view):
        """挑一張卡再按確認。按了沒有換頁就換下一張，都試過了還在同一頁回傳 False。"""
        heading = self._choice_heading(view)
        if not heading:
            return False
        page = self._choice_page(view, heading)
        self._choice_guard(view, page)
        # 蓋著教學字幕、說明泡泡或對話箭頭時要點一下空白處才會繼續，「確認」也可能被它擋住。其他缺確認的畫面只能等，不猜著點。
        tutorial = (view.more or not page and (bool(view.coach and view.coach.talk) or PAGES[0][0].match(fold(heading[0].text))
                    and view.has(Words("歡迎來到貨幣戰爭"), area=(view.w * .25, view.h * .65, view.w * .75, view.h * .94))))
        if view.fighting or view.map is not None:
            raise PlayerDecision("貨幣戰爭選擇頁被其他畫面遮住，請你處理")
        if view.dark or view.dim or view.more or not page:
            self.choice_wait += 1
            if self.choice_wait >= 12:
                raise Stuck("貨幣戰爭選擇畫面一直看不清，先停止操作")
            if tutorial and not view.dark and not view.dim and (view.more or self.choice_wait % 3 == 0):
                self.body.tap("advance", strict=True, expect=False)
            self.body.sleep(.6)
            return True
        self.choice_wait = 0
        key, u = fold(page.title.text), view.layout.unit
        key = next((k for k in self.picked if near(k, key) > .8), key)
        turn = self.picked.get(key, 0)
        if turn >= max(2, len(page.cards)) + 1:
            return False
        self.picked[key] = turn + 1
        if page.cards:
            words = [[fold(t.text) for t in view.texts if abs(t.x - x) < 110 * u and page.low < t.y < page.high] for x, _ in page.cards]
            order = sorted(range(len(page.cards)), key=lambda k: (-sum(g in w for w in words[k] for g in GOOD), k))
            best = order[turn % len(order)]
            self.run.keep(view, "貨幣戰爭：" + page.title.text)
            self.run.say(f"{page.title.text}：選第 {best + 1} 張")
            if not self.body.tap(page.cards[best], strict=True):
                self.picked[key] = turn             # 玩家碰到螢幕時沒有送出，不能把這張算成試過
                return True
            self.body.sleep(.8)
            if page.sure:
                from .deployment import board

                # 點卡後等待同一個清晰選擇頁，不使用淡入或背景舊確認。
                for _ in range(4):
                    fresh = self.body.look()
                    heading = self._choice_heading(fresh)
                    check = self._choice_page(fresh, heading)
                    try:
                        self._choice_guard(fresh, check)
                    except PlayerDecision:
                        self.picked[key] = turn
                        raise
                    if not fresh.dark and not fresh.dim and not fresh.more and not fresh.fighting and fresh.map is None:
                        if check and fold(check.title.text) != fold(page.title.text) or not heading and board(fresh):
                            return True  # 玩家已經換到另一個明確的頁面，不能再按舊確認
                        if (check and check.sure and (view.w, view.h) == (fresh.w, fresh.h)
                                and fold(check.title.text) == fold(page.title.text)
                                and max(abs(check.sure.x - page.sure.x), abs(check.sure.y - page.sure.y)) <= 12 * u):
                            page = check
                            break
                    self.body.sleep(.35)
                else:
                    self.picked[key] = turn
                    raise Stuck("選卡後未確認清晰的貨幣戰爭選擇頁，先停止操作")
        if page.sure:
            if not self.body.tap(page.sure, strict=True):
                self.picked[key] = turn             # 確認中斷時重試同一張，不改選下一個候選
                return True
        self.body.sleep(1.2)
        return True

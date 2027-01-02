import math
import re
from collections import namedtuple
from dataclasses import replace
from types import SimpleNamespace

import numpy as np

from . import boards, clock, flux, offline, puzzles, tablet, timed
from . import words as W
from .body import PlayerDecision, Stuck
from .explore import Chart
from .minimap import angle, turn
from .respond import Responder
from . import steps
from .riddles import riddle
from .walk import Walker
from .words import fold, near

FAR = 80               # 標記寫超過幾公尺就先打開地圖：傳送到比較近的地方，再照官方地圖走
ROUND, WIDE = 100, 26  # 在附近找東西最多走幾秒、離中心最多幾公尺
STRIDE = 4.5            # 找東西的時候，一次跑幾公尺就停下來看：互動的字大約三四公尺內才會出現
CLOSE_BY = 60, 12       # 只是找找旁邊有沒有人可以問：幾秒、幾公尺
STILL, SILENT = 75, 600  # 劇情停在同一個畫面幾秒就求助；一個字都沒有的可能是影片，等久一點
LONG, MANY = 900, 12   # 同一步做了幾秒、打了幾場都沒有往前，就不再自己試。分得出是哪一類步驟的，秒數照 steps.LIMIT
GAIN, SPARE = 5, 900   # 離標記近了幾公尺算有進展（把沒進展的時間歸零）；一步最多因為「一直有在變近」多給幾秒，免得繞著圈子做到天亮
ARRIVE = 12            # 標記寫的公尺數到這裡以內，算走到它旁邊了（只用來記這一步做過什麼）
UNREAD = 20            # 左上角的字讀不到、但名稱前面的圖示還在：等這麼多秒才當成追蹤欄真的空了
ROLL = 9               # 打開一次相機拍幾張（一張轉 40 度，剛好一圈）
SENT = 60              # 按了地圖上的「傳送」之後，讀取和確認視窗最多再多等幾秒：不管畫面上是什麼，超過就不等了
MOVED, STEADY = .6, .8
RECENT = 180           # 傳送前的那一張小地圖最多隔幾秒還能拿來比
UNSETTLED = 180        # 左上角換了沒有一直確認不了，最多幾秒就停（對話、戰鬥進行中不算）。讀取畫面再慢也不會這麼久
# 左上角讀到的一次：名稱、這一步、連結（都折成簡體），原本的字，這一步的每一行，去掉「（非必要）」那幾行的字
Tracker = namedtuple("Tracker", "title goal link words lines must")
NOTHING = Tracker("", "", "", "", (), "")
AGAIN = 3              # 支線卡在同一步，幾天內不再去試（玩家自己過了那一步就會接著做）
APART = 7
# 程式停下來的原因 → 告訴 AI 可以試什麼
HINTS = {"走不到": "畫面上有任務標記，下面寫著幾公尺，程式卻走不過去。看看是不是要搭電梯、開門、啟動機關，或從樓梯、旁邊的路繞過去。用 turn 轉鏡頭看四周，用 walk 走。",
         "已經到": "人已經站在任務標記旁邊，附近也走過一圈，沒有看到可以點的互動。看看標記是不是在樓上樓下、有沒有要打破的東西（attack）、要使用的機關，或要拍照的目標。",
         "要切換時空": "左上角寫著要切換時空才看得到目標。附近找立著的書（奇跡典籍）互動一次，標記出現就走過去；再互動一次會切回去。",
         "看不到": "這一步沒有任務標記。照左上角寫的目標，在附近找找看有沒有能互動的東西或人。",
         "這裡打開": "剛才互動之後打開了這一頁，關掉沒有用，要把它解開。先找「規則說明」或畫面上的提示。",
         "拍了很多": "這一步要拍照，程式朝四周拍過都不對。用 drag 在畫面上半部轉動相機，對準要拍的東西再按右邊中間的白色快門。",
         "不認得": "任務裡跳出程式沒看過的頁面。看看要怎麼完成它，或怎麼關掉。",
         "這一步做": "程式在這一步來回走了很久，或一直在打同樣的怪，任務都沒有往前。照左上角寫的目標重新想一次要做什麼。",
         "劇情停": "劇情停在這個畫面，點一下不會往下走。照畫面上寫的做：可能要長按（hold）、滑動（drag）、點某一個東西，或做一個選擇。"}
COUNTS = set("0123456789一二三四五六七八九十两首次末上下左右前后东西南北")      # 兩步只差這些字的話是真的換了，不是認錯
# 任務名稱只差這些字的是另一個任務，不是認錯（其一／其二、上／中／下、Ⅱ／Ⅳ、A／B）。比的是 fold 之後的字：
# 全形、羅馬數字、大寫都已經變成半形小寫的英數字（「Ⅱ」是 ii），所以這裡放的也是折過的樣子，英數字全部算
MARKS = COUNTS | set("中终续") | set("abcdefghijklmnopqrstuvwxyz")
SKIP_PROMPT = W.Words("界域定錨", "界域定锚", "模擬宇宙", "侵蝕隧洞", "擬造花萼", "凝滯虛影", "歷戰餘響", "商店", "列車補給", part=True)
SEAT = W.Words("坐下", part=True)                  # 到處都有椅子，任務要你坐的時候才坐：「落座休息一下」「坐到沙發上，等待躍遷開始」
SIT = re.compile("(?<!乘)坐|落座|就座|入座|(?:休息|休憩|歇息)(?![室区站])|等待")


def joined(texts, u, gap=46):
    """一行字有時會被切成好幾段（「翁法羅斯-「」「半神議院」黎明雲崖」「貨幣戰爭·」「入畫奇航」），接起來才不會把後半段當成別的東西。
    gap：兩段最多隔幾個像素；隔得更遠的是旁邊別的字。"""
    rows = []
    for t in sorted(texts, key=lambda t: t.x1):
        same = next((k for k, o in enumerate(rows) if abs(o.y - t.y) < 10 * u and -20 * u < t.x1 - o.x2 < gap * u), None)
        if same is None:
            rows.append(t)
        else:
            o = rows[same]
            rows[same] = replace(o, text=o.text + t.text, x2=t.x2, y1=min(o.y1, t.y1), y2=max(o.y2, t.y2))
    return rows


class Blocked(Stuck):
    """這個任務自己過不去（機關沒人解、打不贏），和程式或遊戲狀態無關。"""


class Later(Blocked):
    """做到一半、進度存著，下次可以直接接著做：換下一個任務，但不要記成卡住（記了會放三天）。"""


class Quests:
    def __init__(self, body, helper=None, skip_story=True, on_loss=None):
        self.body, self.run, self.helper = body, body.run, helper
        self.respond = Responder(body, skip_story)
        self.walker = Walker(body)
        self.memory = None
        self.route_evidence = None
        self.attempt, self.tried_routes = None, set()
        self.on_loss = on_loss
        self.allowed_titles = None  # 可選的任務清單，只縮小範圍，不改變任務類別
        self.goal, self.name = "", ""            # goal：現在這一步寫什麼（折成簡體；不含任務名稱和下面那行連結）
        self.title, self.link = "", ""           # 左上角寫的任務名稱、最下面那行「前往任務目標」或「請前往某世界-某地區」
        self.words = ""                          # 名稱和這一步原本的字，給玩家和 AI 看
        self.must = ""                           # 這一步寫的字，去掉「（非必要）」那幾行
        self.skipped, self.left = set(), []      # 不要再選的任務、卡住先跳過的支線
        self.shut, self.stale = set(), set()     # 點開發現還鎖著、現在不能做的；其中在那之後又做完過別的任務，可能已經開了的
        self.alone = False                       # 上次求助沒有人理
        self.empty = self.arrived = self.asked = 0
        self.lost = self.gone = 0                # 輸了幾次、按過幾次「前往」
        self.trips = 0                           # 這一步傳送過幾次：同一個地方傳送兩次還不行，再傳也一樣
        self.no_anchor = False                   # 這一步按「前往」，遊戲說附近沒有可用的傳送錨點
        self.by_door = False                     # 這一步已經試過改傳送到目標旁邊的錨點、從入口走進去
        self.where = None                        # 最後一次在大世界看到的小地圖和時間 (小地圖, 幾點)：之後拿來比位置有沒有變。中間有劇情、戰鬥、讀取就作廢
        self.chart, self.icons = None, {}        # 地圖頁的幫手（要用才建）、它記住的傳送點圖示
        self.shifted = ["", 0]                   # 要點的互動在讀字的時候換成別的了：哪一個、連續幾次
        self.used, self.retried = {}, False      # 點了沒有反應的次數
        self.total, self.places = {}, {}         # 這一步總共點過幾次、在哪裡點的
        self.opened, self.last = -99.0, ""       # 最近一次互動是什麼時候、點了什麼
        self.shown = {}                          # 點了之後跳出整頁畫面、關掉也沒有進展的次數
        self.turns = self.pressed = self.letters = 0      # 找標記轉了幾次鏡頭、按過幾次頁面上的下一步、看過幾次訊息
        self.swing = [0, 50]                     # 照畫面外的指示轉鏡頭：上次往哪邊、這次轉幾度
        self.following = None                    # 從什麼時候開始跟著人走
        self.gone_quiet = 0                      # 請玩家幫忙的時候，連續幾次看不到左上角的任務
        self.kind = None
        self.nonmain = False
        self.fire_until = 0.0
        self.spot, self.checked = None, -9.0      # 標記上次在畫面的哪裡、上次讀任務目標的時間
        self.heads = []                          # 任務清單上看過的類別標題，照順序：[(名稱, main／side／other)]
        self.wrong = 0                           # 左上角追蹤的不是選的那個任務，連續幾次
        self.guide, self.place = None, ""        # 照官方地圖走路的幫手（有的話由 Pilot 放進來）、任務頁寫的地點
        self.memo, self.save = {}, lambda: None  # 支線上次卡在哪一步：{名稱: {step, day, why}}，由 Pilot 換成帳本
        self.later = []                          # 還卡在同一步、這次沒有去做的支線
        self.looked = False                      # 這個目標已經打開地圖看過了
        self.tour, self.toured = None, False     # 正在附近走一圈找東西、這一步已經走過了
        self.blank = None                        # 從什麼時候開始左上角一個任務都沒有
        self.modes = []                          # 停在「要去玩別的玩法」那一步的任務
        self.halfway = []                        # 做到一半、進度存著的任務（貨幣戰爭打到時間到了），下次直接接著做
        self.games, self.played = {}, {}         # 任務帶你去玩、程式也會玩的玩法：{摺過的名稱: 去打一場}，由 Pilot 放進來；打過幾次
        self.scouted = 0                         # 支線分三批做（會開新玩法的、一般的、整段都在解謎的），做完幾批了
        self.shots = self.rolls = 0              # 這一步拍了幾張照片、從手機選單打開過幾次相機
        self.leaving = False                     # 剛才按了離開相機
        self.hit = None                          # 上次打擋路的東西是在拼圖的哪一格
        self.compass_tried = self.flux_tried = self.tablet_tried = False
        self.offline_tried = set()
        self.puzzle = ""                         # 打開兩次都是機關的互動：先去旁邊找人問，沒有人再回來解
        self.meters = self.heard = 0             # 標記寫幾公尺：連兩次差不多、可以相信的，和上一次讀到的
        self.still = None                        # 劇情停著的畫面：[寫什麼, 從什麼時候開始, 上次讀整頁的字]
        self.told = -99.0                        # 最近一次看到劇情是什麼時候
        self.since, self.fought = clock.now(), 0  # 這一步上次有動靜（劇情、戰鬥）是什麼時候、開始做的時候打過幾場
        self.sort, self.allow = steps.OTHER, LONG  # 這一步是哪一類（走路、對話、戰鬥、介面、機關）、在大世界多久沒進展算卡住
        self.lines = []                           # 左上角這一步寫的每一行（折成簡體）
        self.nearest, self.spare = None, SPARE    # 這一步離標記最近到幾公尺、還能因為「有在變近」多給幾秒
        self.handed = False                       # 這一步請玩家動過手了
        self.proof = set()                        # 這一步裡程式自己做過、看得到的事（steps.TALKED…），步驟結束時拿來判斷算不算自己做完的
        self.known = False                        # 這一步的類別是不是對照表查到的（_sort 時記下來，結算時用，不能等新的一步讀進來才查）
        self.unsure = 0                           # 左上角連續幾輪讀不穩（兩次讀到的不一樣，或目標換了卻認不出任務名稱）
        self.redone = 0                           # 因為左上角讀不穩或認不出任務，回任務頁重新選了幾次；認得出任務又讀到一致的新目標才歸零
        self.away = 0                             # 要確認左上角換了沒有，再看的那一張卻不在大世界，連續幾輪（中間 _turn 處理過劇情、戰鬥就重算）
        self.pending = None                       # 左上角換了沒有還沒確認：[為什麼, 從幾點開始]。確認之前不照舊的做、做的事也不算在這一步

    # ---- 任務頁 ----

    def track(self, kind, again=False):
        """打開任務頁，選這一類的第一個任務並開始追蹤。沒有可以做的回傳 False。kind 是 main、side 或 event。"""
        body = self.body
        body.hands.release()
        if not self.respond.home():
            raise Stuck("回不到大世界，沒辦法打開任務頁")
        opened = lambda v: W.QUEST_PAGE.match(self._head(v)) or v.has(W.MAIN, W.SIDE, W.TRACK, W.TRACKED)
        for _ in range(2):                 # 剛好跳出別的東西、手指碰到的話會沒點到：再開一次
            body.hands.open("quest")
            page = body.until(lambda v: v if opened(v) or v.has(W.NO_OPEN) else None, 6)
            if page and opened(page):
                break
            if page or not self.respond.home(10):
                return self._stay(kind, "現在打不開任務頁")
        else:
            return self._stay(kind, "現在打不開任務頁")
        body.sleep(.6)
        if kind == "event":                # 活動帶的任務：打開時就停在正在追蹤的那一個
            return self._follow(body.look(), again)
        if body.layout.name == "touch" and not page.has(W.ALL_QUESTS, area="title") and page.has(W.MAIN, W.SIDE, W.OTHER, area="title"):
            body.tap("all_quests")         # 左邊那排圖示停在某一類：換回「全部任務」
            body.sleep(.8)
        batches = (W.UNLOCKS.match, lambda name: not W.PUZZLES.match(name), lambda name: True)
        for batch in range(self.scouted, 3) if kind == "side" else (2,):      # 虛構敘事、末日幻影每一期都有星瓊，會開它們的先做
            self._list_top()
            for _ in range(16):
                view = body.look()
                row = next((text for group, text in self._rows(view) if group == kind and not self._passed(text.text) and batches[batch](fold(text.text))), None)
                if row:
                    view = self._pick(row)
                    if view:
                        return self._follow(view, again)
                    continue
                # 這一頁沒有，往下捲
                x, u = view.w * .24, view.layout.unit
                body.drag(x, 560 * u, x, 250 * u, .5)
                body.sleep(.7)
                if self._same_list(view, body.look()):
                    break
            if kind == "side":
                self.scouted = min(2, batch + 1)
        body.back()
        return False

    def _stay(self, kind, why):
        """劇情做到一半，有些地方不能打開任務頁、換任務或傳送（「在目前的狀態下無法開啟」）。左上角追蹤的就是這一類的任務，
        那就接著做它；不是的話只好停下來，說清楚要先做完哪一個。"""
        if self.nonmain:
            self.body.hands.release()
            raise Stuck(why + "，無法核對任務分類，先停止以免推進主線")
        view = self.respond.home(20)
        seen = self._tracker(view) if view else NOTHING
        title, step, name = seen.title, seen.goal, seen.words.split("　")[0]
        badge = view.badge if view else None
        if kind not in ("main", "side") or not title and not step or badge and badge.kind not in (None, kind) or self._passed(title):
            raise Stuck(why + (f"，要先把「{name}」做到一個段落" if title else ""))
        self.run.say(why + "，接著做正在追蹤的任務")
        self.name, self.trips = name, 2
        self.walker.reset()
        return True

    def _list_top(self):
        """捲到清單最上面：打開時會停在正在追蹤的任務，看不到它屬於哪一類。"""
        body, self.heads = self.body, []
        for _ in range(8):
            view = body.look()
            u, x = view.layout.unit, view.w * .24
            body.drag(x, 250 * u, x, 560 * u, .4)
            body.sleep(.6)
            if self._same_list(view, body.look()):
                return

    @staticmethod
    def _same_list(old, new):
        """捲過之後左邊的清單有沒有動。"""
        rows = lambda v: [(fold(t.text), round(t.y / 6 / v.layout.unit)) for t in v.texts if t.x < v.w * .4 and 80 * v.layout.unit < t.y < 600 * v.layout.unit]
        a, b = rows(old), rows(new)
        return sum(r in b for r in a) >= .6 * max(1, len(a))

    def _passed(self, name):
        """這個任務先前跳過了（辨識差一兩個字也算同一個）。"""
        if self.allowed_titles is not None and self._plain(name) not in self.allowed_titles:
            return True
        key = fold(name)
        return any(key == old or len(old) >= 3 and abs(len(key) - len(old)) <= 2 and near(key, old) > .8 for old in self.skipped)

    def _rows(self, view):
        """任務清單上看得到的任務：[(類別, 名稱那行字)]。清單有三種列：類別標題（開拓任務、同行任務…）、章節橫幅
        （「第四幕·第二節」、「爐前百態」）、任務。章節點了只有介紹，不能追蹤；任務縮得比較進去，下面還有一行地點。"""
        lay, u = view.layout, view.layout.unit
        x1, x2 = (lay._x("L", x * (1 if lay.name == "touch" else 1.5)) for x in (100, 515))      # 左邊是切換類別的圖示、右邊是說明
        left = joined((t for t in view.texts if x1 < t.x1 < x2 and 66 * u < t.y < 622 * u), u)
        left = sorted((t for t in left if len(fold(t.text)) >= 2), key=lambda t: t.y)

        def group(t):
            key = fold(t.text)
            if self.nonmain:
                if key in ("开拓续闻", "同行任务", "冒险任务"):
                    return "side"
                if W.MAIN.match(key) or W.SIDE.match(key) or W.OTHER.match(key):
                    return "other"
                return None
            return next((name for name, words in (("main", W.MAIN), ("side", W.SIDE), ("other", W.OTHER)) if words.match(key)), None)

        titles = [(fold(t.text), group(t)) for t in left if group(t)]
        for one in titles:
            if one not in self.heads:
                self.heads.append(one)
        # 最上面那幾列的標題可能已經捲出畫面：看得到的第一個標題，它前一個就是
        at = self.heads.index(titles[0]) - 1 if titles else len(self.heads) - 1
        kind = self.heads[at][1] if at >= 0 and not self.nonmain else None
        rows, last = [], None
        for k, text in enumerate(left):
            if group(text):
                kind, last = group(text), None
                continue
            if last and 16 * u < text.y - last.y < 38 * u and text.x1 > last.x1 - 26 * u:
                last = None                                                  # 任務下面那行地點（前半段沒認到的話會從比較右邊開始）
                continue
            below = next((t for t in left[k + 1:k + 4] if 16 * u < t.y - text.y < 38 * u and t.x1 > text.x1 - 26 * u), None)
            # 真畫面：主線的任務名稱從 226 開始、支線的從 206 開始，章節標題是 200，差太少，所以靠左的還要看下面有沒有那行地點
            inner = lay.name == "touch" and text.x1 >= lay._x("L", 150) or below is not None and below.h < text.h + 3 * u
            if inner:
                red, _, blue = view.ink(text)
                inner = red - blue < 11                                      # 任務名稱是白字（選到時是黑字），章節標題和地點都偏黃：標題捲出畫面、只剩地點的也認得出來
            last = text if inner else None
            if inner and not W.TRACKED.match(fold(text.text)) and not fold(text.text).isdigit():
                rows.append((kind, text))
        return rows

    def _pick(self, row):
        """點清單上的一個任務。右邊有追蹤或前往的按鈕才算選到，回傳那時的畫面；不能做的記下來，回傳 None。"""
        body = self.body
        body.tap(row)
        body.sleep(.8)
        view = body.look()
        ready = [b for b in (body.button(view, words) for words in (W.TRACK, W.TRACKED, W.TRAVEL)) if b and b.x > view.w * .45]
        if not ready:
            self.run.say(f"「{row.text}」" + ("還沒解鎖" if view.has(W.LOCKED) else "現在不能做") + "，換下一個")
            self.skipped.add(fold(row.text))
            self.shut.add(fold(row.text))
            return None
        detail = self._line(self._detail(view), view.layout.unit)
        name = detail or row.text
        # 換頁延遲時可能仍顯示原本正在追蹤的主線。必須讀到右側名稱，不能用左欄代替。
        if self.nonmain and (len(self._plain(detail)) < 2 or self._plain(row.text) != self._plain(detail)):
            self.skipped.add(fold(row.text))
            self.run.say("無法核對清單和右側的任務名稱，略過這一列")
            return None
        if self._passed(name) or self._waiting(name, view) or self._other_mode(name, view):
            self.skipped.update((fold(row.text), fold(name)))
            return None
        if self.nonmain and self._plain(name) != self._plain(self.name):
            self.redone = 0
        self.name = name
        return view

    @staticmethod
    def _detail(view):
        u = view.layout.unit
        return [t for t in view.texts if view.w * .36 < t.x1 < view.w * .75
                and 104 * u < t.y < 150 * u and t.h > 26 * u]

    def _track_tap(self, view, button):
        if self.nonmain:
            title = self._detail(view)
            if not self._exact(self._line(title, view.layout.unit)) or not self.body.same(view, button, *title):
                raise Blocked("任務名稱或追蹤按鈕已改變，先停止追蹤操作")
        self.body.tap(button)

    @staticmethod
    def _line(texts, u):
        """這幾段字裡最左邊那一行；隔得遠的是別的東西。"""
        return next((t.text for t in joined(texts, u)), "")

    @staticmethod
    def _step_here(view):
        """任務頁右邊、名稱下面第一行寫著現在這一步。"""
        u = view.layout.unit
        return "".join(fold(t.text) for t in view.texts if view.w * .36 < t.x1 < view.w * .6 and 160 * u < t.y < 205 * u)

    def _other_mode(self, name, view):
        """這一步要去玩別的玩法（「試用貨幣戰爭新系統」）：不用傳送過去才發現做不了。"""
        step = self._step_here(view)
        if self.kind not in ("main", "side") or not W.MODES.match(step) or self._game(step):
            return False
        self.run.say(f"「{name}」這一步要玩別的玩法，先做別的")
        self.modes.append(name)
        return True

    def _game(self, text):
        """這幾個字說的玩法，程式會不會自己玩。"""
        return next((play for name, play in self.games.items() if name in fold(text)), None)

    def _play_game(self, text):
        """任務帶你去玩別的玩法（「試用貨幣戰爭新系統」）：會玩的就去打一場，打完回來接著做任務。
        不會的、打過三場任務還是沒有往前的，就換下一個任務（官方的步驟裡同一句話連著兩步，所以不能打一場就放棄）。"""
        game, key = self._game(text) or self._game(self.goal), (fold(self.name), self.goal)
        if not game or self.played.get(key, 0) >= 3:
            raise Blocked(f"這一步要玩「{text}」，" + ("打過三場任務還是沒有往前" if game else "不在任務的流程裡"))
        self.played[key] = self.played.get(key, 0) + 1
        self.body.hands.release()
        self.run.say(f"任務要玩「{text[:20]}」，先去打一場")
        why = game()
        if why:
            raise Later(f"這一步要玩「{text}」，{why}")
        if not self.respond.home(40):
            raise Stuck("打完之後回不到大世界")
        goal = self.goal
        self._fresh()
        self.goal, self.checked, self.spot = goal, -9.0, None      # 左上角的字換了就是下一步；還是一樣就再打一場
        return True

    def _waiting(self, name, view):
        """這個支線上次卡住，現在還在同一步：先不做，免得每天都在那裡等。"""
        key = fold(name)
        old = next((k for k in self.memo if k == key or len(k) >= 3 and abs(len(k) - len(key)) <= 2 and near(k, key) > .8), None)
        if self.kind != "side" or old is None:
            return False
        was, step = self.memo[old], self._step_here(view)
        if clock.today() - was["day"] < AGAIN and step and self._same_step(step, was["step"]):
            self.run.say(f"「{name}」還在上次卡住的那一步（{was['why']}），先做別的")
            self.later.append(name)
            return True
        del self.memo[old]
        self.save()
        return False

    def untrack(self):
        """停止追蹤目前的任務，畫面上就不會有別的距離標記和目標。"""
        body = self.body
        if not self.respond.home(40):
            raise Stuck("回不到大世界")
        if len(body.look().joined("tracker")) < 2:
            return
        body.hands.open("quest")
        view = body.until(lambda v: v if v.has(W.TRACKED, W.TRACK, W.QUEST_PAGE) else None, 5)
        button = view and body.button(view, W.TRACKED)
        if button:
            body.tap(button)
            body.sleep(.8)
        self.respond.home(40)

    @staticmethod
    def _head(view):
        texts = view.read("title")
        return fold(texts[0].text) if texts else ""

    def _follow(self, view, again):
        body, u = self.body, view.layout.unit
        self.place = self._line([t for t in view.texts if view.w * .36 < t.x1 < view.w * .75 and 76 * u < t.y < 104 * u], u)      # 任務名稱上面那行小字：「翁法羅斯-『永恆聖城』奧赫瑪」
        self.link = ""                                         # 左上角上次寫的地點可能是前一步的
        tracked = body.button(view, W.TRACKED)
        # 尋人記室內點追蹤無效時，保留追蹤直接前往。沒有入口才取消再追蹤。
        if tracked and again and not (self.kind == "side" and body.button(view, W.TRAVEL)):
            self._track_tap(view, tracked)
            body.sleep(.8)
            view = body.look()
            tracked = None
        start = body.button(view, W.TRACK)
        pressed = 0
        if start and not tracked:
            self._track_tap(view, start)
            body.sleep(1.0)
            if self.kind in ("main", "side") and body.look().has(W.NO_SWITCH):      # 提示只出現兩三秒
                return self._stay(self.kind, "現在不能換任務")
        else:
            travel = body.button(view, W.TRAVEL)
            if travel:
                self._track_tap(view, travel)
                pressed = 1
                body.sleep(1.0)
        there = self._travel(10, pressed=pressed) and not self.no_anchor
        self.run.say(f"追蹤任務：{self.name}")
        self.walker.reset()
        self.meters = self.heard = 0
        if there and self.guide:
            self.guide.begin()
        return True

    def _aim(self, view):
        """地圖正停在任務目標上的話，記下目標在官方地圖的哪裡。"""
        if not self.guide or self.guide.goal or not Chart.here(view) or not self.body.button(view, W.TRACKED, .6):
            return False
        return self.guide.mark(self.link if W.ELSEWHERE.match(self.link) else "", self.place)      # 換了一步之後，左上角的「請前往…」比任務頁上次寫的新

    def _travel(self, seconds, marked=False, pressed=0):
        """追蹤後可能會問要不要傳送：確認，並等讀取完。marked：目標在官方地圖的哪裡已經記下來了。"""
        end, waited, denied = clock.now() + seconds, 0, False
        deadline = end + 60                 # 慢載入可延長等待，但重複的黑畫面或確認頁不能無限續期
        if self.guide and not marked:
            self.guide.forget()
        while clock.now() < min(end, deadline):
            view = self.body.look()
            kind = self.respond.step(view)

            if pressed and not denied and kind in ("page", None):
                anchor = view.has(W.NO_ANCHOR)             # 「附近沒有可用傳送錨點」：目標在室內，遊戲送不過去，再按也一樣
                if anchor or view.has(W.NO_TRAVEL):        # 「目前狀態無法傳送」：再按也一樣，用走的
                    denied, self.trips = True, 2
                    self.no_anchor = self.no_anchor or bool(anchor)
                    self.run.say("遊戲說目標附近沒有可用的傳送錨點" if anchor else "這裡不能傳送，用走的")
                    if anchor and kind == "page":          # 地圖還開著：試一次改傳送到目標旁邊的錨點

                        # 回到大世界之後，看得到標記和公尺數就照平常跟著走；看不到就記下來換下一個
                        self._door()
                        continue                           # 地圖可能換過區，也可能已經收起來了，重新看一次再決定
            if kind is None:
                return not denied                          # 回到大世界不等於送到了
            if kind in ("confirm", "loading", "talk", "scene"):      # 讀取畫面最下面的徽章有時像「下一句」的箭頭
                end = max(end, clock.now() + 30)
            elif kind == "page":
                move = self.body.button(view, W.TRAVEL)
                if move and not denied and pressed < 2:             # 延遲時避免重送，兩次後退出地圖重新定位
                    pressed += 1
                    self._aim(view)
                    self.body.tap(move)
                    self.body.sleep(1.2)
                    end, waited = max(end, clock.now() + 8), 0
                elif not denied and waited < 8 and not move and (view.has(W.LOCATING) or Chart.here(view)):
                    waited += 1                      # 地圖還在「導航中…」，等右邊的說明和「前往」出來
                    end = max(end, clock.now() + 6)
                    self.body.sleep(.8)
                else:
                    self._shut(view)
                    self.body.sleep(.8)
        return False

    def _shut(self, view):

        spot = (view.close or view.window_close) if self.body.layout.name == "touch" else None
        if spot:
            self.body.tap(spot, on=view)
        else:
            self.body.back(view)

    def _door(self):

        if self.by_door or self.kind not in ("main", "side"):
            return False
        self.by_door = True
        body = self.body
        chart = self.chart = self.chart or Chart(body, self.respond, self.icons)
        for again in (False, True):
            view = chart.list()
            if not Chart.here(view):
                break
            cx, cy = chart.middle(view)
            spots = sorted(chart.known("anchor", view) or chart.guesses(view), key=lambda spot: math.hypot(spot[0] - cx, spot[1] - cy))
            for spot in spots[:6]:

                if not body.tap(spot, on=view, keep=tuple(view.known("title")[:1])):
                    return False
                body.sleep(.9)
                seen = body.look()
                go = body.button(seen, W.TRAVEL, .5)
                if go and not body.button(seen, W.TRACKED, .5):      # 任務自己的說明也有「前往」，那一顆按了還是同一句話
                    chart.learn("anchor", view, spot)
                    if body.tap(go, on=seen):                  # 「傳送」也一樣：這一顆還在原來的位置才按
                        self.run.say("試著傳送到目標旁邊")
                        body.sleep(1.2)
                        if self._sent(12):
                            if self.guide:
                                self.guide.forget()        # 記下的目標在室內那張圖上，人不在那裡，不能照它找路
                            self.walker.reset()            # 走路記的牆是原來那個地方的
                            self.empty = self.meters = self.heard = 0
                            self.run.say("位置變了，但沒辦法確認是不是送到目標旁邊，不當成送到了；看得到標記就跟著走")
                            return True
                        self.run.say("沒辦法確定有沒有被送走，不當成送到了")
                view = chart.list()                        # 不是傳送點，或沒有送走：收起說明，試下一個
                if not Chart.here(view):
                    return False
            name = chart.current(view)
            row = next((row for row in chart.areas(view) if row.text == name), None)
            if again or not row:
                break
            body.tap(row)                                  # 換到那一區的大地圖
            body.sleep(1.2)
            body.still(2)
        return False

    def _apart(self, view):
        """和最後一次在大世界看到的小地圖比：位置變了回傳 True，沒變回傳 False，比不出來回傳 None。
        變了＝兩個方向都對不上（各自的線在對方那裡都找不到）。只有一邊對不上，是其中一張被東西蓋住或還沒畫完，不算。
        比不出來＝之前沒看過、那一張太舊（超過 RECENT 秒）、中間有過劇情或戰鬥（_turn 會把它作廢）、兩張都看得到的範圍或線太少。
        小地圖永遠朝北，不靠任務標記，所以是另外一個證據；但它只說「不在原地了」，不說到了哪裡。"""
        now = view.map
        if self.where is None or now is None or clock.now() - self.where[1] > RECENT:
            return None
        found = self.where[0].overlap(now)
        return None if found is None else max(found) < MOVED

    def _sent(self, seconds):

        end = clock.now() + seconds
        limit, home, last = end + SENT, 0, None
        while clock.now() < min(end, limit):
            view = self.body.look()
            kind = self.respond.step(view)
            if view.has(W.NO_ANCHOR) or view.has(W.NO_TRAVEL):
                return False
            if kind is None:
                apart = self._apart(view)
                if apart and last is not None and (last.same_place(view.map) or 0) >= STEADY:
                    self.where = view.map, clock.now()
                    return True
                last = view.map if apart else None
                home += 1
                if home >= 4:                                  # 人在大世界看了好幾次，位置都不像變了，或沒有東西可以比
                    break
                end = max(end, clock.now() + 6)                # 剛回到大世界時畫面還在變亮，多看幾張
                self.body.sleep(.6)
                continue
            last = None                                        # 不是緊接著的兩張大世界：重來
            if kind in ("confirm", "loading"):
                end = max(end, clock.now() + 30)
            else:
                self.body.sleep(.6)
        self.run.trace("傳送", "沒有觀察到位置變了", "人在大世界" if home else "等到時限，還沒回到大世界")
        return False

    # ---- 主迴圈 ----

    def play(self, kind, minutes=0):
        """把這一類任務一個接一個做下去。"""
        self.nonmain = kind == "nonmain"
        self.respond.nonmain = self.nonmain
        if self.nonmain:
            kind = "side"  # 只改選取範圍，沿用支線的卡關、暫緩和重選流程
        self.kind = kind
        self.where = None                                      # 上一趟記的小地圖不拿來比
        title = "主線" if kind == "main" else "支線"
        end = clock.now() + minutes * 60 if minutes else None
        self.skipped -= self.shut | self.stale
        self.shut, self.stale = set(), set()
        if not self.track(kind):
            self.run.say("沒有找到能核對的支線或續聞" if self.nonmain else f"現在沒有可以做的{title}任務")
            self._remind()
            return False
        tracked, broken, first = True, 0, None
        self.since, self.fought = clock.now(), self.respond.fights
        while end is None or clock.now() < end:
            try:
                if not (self._turn() if tracked else self._another()):
                    break
                tracked = True
            except Stuck as trouble:
                self._ended("stopped", trouble)                # 接下來不是停下來，就是 _pass_over 把這一步清掉，不會再算一次
                # 卡住就先做下一個（主線也常常有好幾條：開拓任務、開拓續聞）。連續三個都不是任務本身的問題，就是別的地方壞了，停下來
                broken = 0 if isinstance(trouble, (Blocked, PlayerDecision)) else broken + 1
                # 要玩家決定的：主線就停在那個畫面等他；支線退得回大世界才做別的
                if self.nonmain and isinstance(trouble, PlayerDecision):
                    self.body.hands.release()
                    raise
                if broken >= 3 or not isinstance(trouble, Blocked) and (kind == "main" or not self.respond.home(20)):
                    raise (first if kind == "main" and first else trouble)
                first = first or trouble
                self._pass_over(trouble)
                tracked = False
        self.body.hands.release()
        self._remind()
        if self.left and kind == "main":                       # 主線說得出為什麼停，玩家才知道要去哪裡處理
            raise first if len(self.left) == 1 else Blocked(f"「{self.left[0]}」{first}。另外這幾條主線也要你處理：" + "、".join(self.left[1:]))
        if self.left:
            raise Stuck(f"這幾個{title}要你處理，先跳過了：" + "、".join(self.left))
        if end is not None and clock.now() >= end:
            self.run.say("設定的時間到了，先停在這裡")
        return True

    def _remind(self):
        if self.later:
            self.run.say("這幾個支線還在上次卡住的那一步，你做完那一步，下次就會接著做：" + "、".join(self.later))
        if self.modes:
            self.run.say("這幾個任務要先玩過別的玩法才會往下走：" + "、".join(self.modes))
        if self.halfway:
            self.run.say("這幾個任務做到一半，進度存著，下次接著做：" + "、".join(self.halfway))

    def _turn(self):
        """看一次畫面、做一件事。這一類任務都做完了回傳 False。"""
        view = self.body.look()
        if view.map is None:
            self.walker.pause()
            if view.shutter:
                return self._photo(view)
            if not view.fighting and not view.dark and not view.more and not view.options:
                title = view.title()
                if not self.tablet_tried and boards.identify(title) == "tablet":
                    data = tablet.read(view)
                    if data:
                        self.tablet_tried = True
                        self.body.hands.release()
                        self.run.say("預言算碑：比對碎片與目標圖案")
                        tablet.play(self.body, view, data)
                        self.still, self.since = None, clock.now()
                        return True
                if not self.flux_tried and "磁流解" in title and flux.read(view):
                    self.flux_tried = True
                    self.body.hands.release()
                    self.run.say("磁流解閥：檢查支路和核心是否連通")
                    flux.solve(self.body, view)
                    self.still, self.since = None, clock.now()
                    return True
                if not self.compass_tried and "引航罗盘" in title and puzzles.panel(view) and puzzles.axes(view.image) is not None:
                    self.compass_tried = True
                    self.body.hands.release()
                    self.run.say("引航羅盤：量各圈轉動的角度，逐步核對")
                    puzzles.solve_compass(self.body, view)
                    self.still, self.since = None, clock.now()
                    return True  # 下一輪讓任務流程確認進展，不因離開機關就記為完成
                mode = offline.identify(title)
                if mode and mode not in self.offline_tried and timed.allowed(view):
                    self.offline_tried.add(mode)
                    return self._help(view, "這裡打開了要解的機關")
        kind_seen = self.respond.step(view)
        if kind_seen not in (None, "page", "unknown"):
            self.where = None                    # 劇情、戰鬥、讀取之後人可能已經換了地方：之前記的小地圖不能再拿來比
            self.away = 0                        # 剛才再看的那一張不在大世界，是因為這個
        if kind_seen is None:
            self.still = None
            return self._world(view)
        if kind_seen in ("page", "unknown", "scene") and view.has(W.CAMERA):
            return self._photo(view)             # 快門的樣子沒認到，但是有相機的提示：按它該在的位置
        if self._stalled(kind_seen, view):
            if self.last and clock.now() - self.opened < 240 and not self.puzzle and kind_seen in ("scene", "gesture"):
                self.body.back(view)                   # 剛點開的東西停在這裡，沒有叉叉也可能是機關：離得開的話，先去旁邊問問看能不能跳過
                self.body.sleep(1.2)
                if self.body.look().map is not None:
                    return self._ask_nearby(self.last)
            words, talking = view.joined(), view.more

            def moved(v):
                return v.map is not None or v.fighting or v.more and not talking or len(v.joined()) > 3 and near(v.joined(), words) < .7
            if self.puzzle:
                return self._help(view, "這裡打開了要解的機關", moved)
            return self._help(view, "劇情停在這個畫面，按了沒有往下走", moved)
        if kind_seen in ("talk", "choose", "skip", "gesture"):
            self.told = self.since = clock.now()
            self._did(steps.TALKED)
        elif kind_seen == "fight":
            self.since = clock.now()
            self._did(steps.FOUGHT)
        if self.pending and kind_seen in ("talk", "choose", "skip", "gesture", "fight"):
            self.pending[1] = clock.now()    # 對話、戰鬥進行中不算時間，和 since 一樣；讀取、一般頁面照算
        if kind_seen in ("reconnect", "enter"):
            # 重登後的位置和對話不能證明先前點擊有效。保留嘗試次數，重新定位。
            self.last, self.opened = "", -99.0
            self.spot, self.checked = None, -9.0
            self.meters = self.heard = self.arrived = 0
        elif kind_seen not in ("page", "unknown", "loading") and self.last and clock.now() - self.opened < 25:
            self.used[self.last] = 0         # 點了之後有對話、劇情、戰鬥：有用，下一步可能還要找同一個人
            self._did(steps.USED)
        if kind_seen == "page" and self._go_there(view) or kind_seen in ("page", "unknown") and (self._forward(view) or self._jumping()):
            return True
        if kind_seen == "terms":
            self.respond.leave_to_player()
        elif kind_seen == "lost":
            self._beaten()
        elif kind_seen in ("page", "unknown") and self.respond.quiet % 6 == 5 or kind_seen == "page":
            self._odd(view)
        else:
            if view.map is not None:
                self.body.hands.release()
            self.empty = 0
            if kind_seen == "fight":
                self.arrived = 0         # 打得起來就代表來對地方了
        return True

    def _stalled(self, kind, view):
        """劇情、教學、彈窗一直停在同一個畫面：該按的都按過了還是不動，程式自己過不去。每隔十幾秒才讀一次整頁的字，不拖慢對話。"""
        now = clock.now()
        if kind in ("fight", "page", "unknown", "terms", "lost", "deferred"):      # 這幾種另外有人處理
            self.still = None
            return False
        if self.still and now - self.still[2] < 12:
            return False
        text = view.joined()
        if not self.still or text != self.still[0] and near(text, self.still[0]) < .9:
            self.still = [text, now, now]
            return False
        self.still[2] = now
        if now - self.still[1] < (STILL if len(text) > 3 and kind != "loading" else SILENT):
            return False
        self.still = None
        return True

    def _go_there(self, view):
        """目標在別的地圖時，點任務會打開地圖，右下有「停止追蹤」和「前往」：按「前往」讓遊戲送過去。"""
        go, tracked = self.body.button(view, W.TRAVEL, .6), self.body.button(view, W.TRACKED, .6)
        if not go or not tracked or self.gone >= 3 or self.trips >= 2:
            return False
        self.gone += 1
        self.run.say("任務在別的地方，傳送過去")
        self.body.hands.release()
        marked = self._aim(view)
        self.body.tap(go)
        self.body.sleep(1.4)
        there = self._travel(12, marked, pressed=1) and not self.no_anchor      # 沒有送過去就不算傳送過，也不能照目標那張地圖找路
        self.trips += bool(there)
        self.walker.reset()
        self.empty = self.meters = self.heard = 0
        if there and self.guide:
            self.guide.begin()
        return True

    def _pass_over(self, blocked):
        """這個支線卡住了：記下來，換下一個做。"""
        self.run.moment(self.body.view, f"跳過，{blocked}：{self.words or self.name}")
        self.skipped.add(fold(self.name))
        pile = self.halfway if isinstance(blocked, Later) else self.left
        if self.name not in pile:
            pile.append(self.name)
        if self.goal and self.kind == "side" and isinstance(blocked, (Blocked, PlayerDecision)) and not isinstance(blocked, Later):
            self.memo[fold(self.name)] = {"step": self.goal, "day": clock.today(), "why": str(blocked).split("，")[0][:40]}
            self.save()
        self.run.say(f"「{self.name}」先跳過：{blocked}")
        self.goal = ""
        self._fresh()

    def _fresh(self):
        self.route_evidence = None
        self.attempt, self.tried_routes = None, set()
        self.compass_tried = self.flux_tried = self.tablet_tried = False
        self.offline_tried = set()
        self.empty = self.arrived = self.asked = self.lost = self.gone = self.trips = self.meters = self.heard = 0
        self.turns = self.pressed = self.letters = self.shots = self.rolls = 0
        self.leaving, self.puzzle = False, ""
        self.no_anchor, self.by_door, self.shifted = False, False, ["", 0]
        self.nearest, self.spare, self.handed = None, SPARE, False
        self.proof, self.known, self.unsure = set(), False, 0
        self.away, self.pending = 0, None
        self.sort, self.allow = steps.OTHER, LONG              # 讀到新的目標之後由 _sort 重新分類
        self.swing = [0, 50]
        for kept in (self.used, self.total, self.places, self.shown):
            kept.clear()
        self.since, self.fought = clock.now(), self.respond.fights
        self.following = self.tour = None
        self.retried = self.looked = self.toured = False
        self.walker.patience = 1.0
        if not (self.guide and self.guide.on):                 # 照官方地圖走的時候，拼圖上的位置還要用
            self.walker.reset()

    def _tracker(self, view):

        u, badge = view.layout.unit, view.badge
        lines = sorted(joined((t for t in view.read("tracker") if not badge or t.x2 > badge.at[0] + 30 * u), u, 14), key=lambda t: t.y)      # 名稱前面的圖示有時也會讀成字（「今1」）
        if not lines:
            return NOTHING
        name = min(lines, key=lambda t: abs(t.y - badge.at[1])) if badge else lines[0]
        view.find_badge(name)
        rest = [t for t in lines if t.y > name.y + 10 * u and abs(t.x1 - name.x1) < 14 * u]
        link = ""
        if rest:
            text, ink = fold(rest[-1].text), view.ink(rest[-1])
            # 連結是黃色的字，永遠在最下面。字壓在景色上時顏色和字都可能不準，所以像哪一種都算
            if W.AIM.match(text) or W.ELSEWHERE.match(text) or W.OTHER_TIME.match(text) or len(rest) > 1 and ("前往" in text[:5] or ink[0] - ink[2] > 15):
                link = text
                rest.pop()
        each = tuple(fold(t.text) for t in rest)
        return Tracker(fold(name.text), "".join(each), link, "　".join(t.text for t in (name, *rest)), each,
                       "".join(line for line in each if not line.startswith("非必要")))

    def _tracked(self, view):
        """左上角追蹤的任務：(名稱, 這一步, 連結)，都折成簡體。只是讀。"""
        return self._tracker(view)[:3]

    def _take(self, seen):
        """把左上角讀到的一次整組換上去：名稱、連結、原本的字、每一行、必要的字，都來自同一次讀取。只有 _read_goal 認定可以用的時候才呼叫。"""
        self.title, self.link = seen.title or self.title, seen.link
        self.words, self.lines, self.must = seen.words, list(seen.lines), seen.must

    @staticmethod
    def _same_step(a, b):
        """同一步認出來的字常會差一兩個；只差數字、順序、方向的話是真的換了（1/3 → 2/3、第一個 → 第二個）。"""
        if a == b:
            return True
        if near(a, b) < .8:
            return False
        if len(a) != len(b):
            return re.findall(r"\d+/\d+", a) == re.findall(r"\d+/\d+", b)
        return not all(x in COUNTS and y in COUNTS for x, y in zip(a, b) if x != y)

    def _fire_stage(self, title, goal):
        return (self._plain(self.name) == "庸人自扰" and self._plain(title) == "逃逸冥火"
                and self._plain(goal) in ("追踪逃逸的冥火", "捕捉逃逸的冥火"))

    def _identity(self, seen):
        if self._fire_stage(seen.title, seen.goal):
            return True  # 副本暫時換標題，仍不能用來證明整個任務已完成
        if self.nonmain:
            return bool(seen.goal and self._exact(seen.title))
        return self._mine(seen.title)

    def _read_goal(self, view):

        seen = self._tracker(view)
        mine = self._identity(seen)
        if self.nonmain and not mine:
            self.body.hands.release()
            return self._unsteady("支線與續聞名稱或目標未確認")
        moved = bool(seen.goal and self.goal and not self._same_step(seen.goal, self.goal))
        other = bool(self.goal and mine is False)
        known, exact = mine is True, self._exact(seen.title)
        if moved or other:
            # 字壓在景色上偶爾會認錯：再看一次。要讀到同一句新目標、同樣認成（或認不成）別的任務，才照它做
            first, was = seen, mine
            view = self.body.look(.25)
            if view.map is None:
                # 再看的那一張不在大世界：多半是劇情或頁面剛好開始，下一輪 _turn 會處理它，所以第一次不算。
                # 下一輪又回到大世界、又是這樣，就是確認一直做不成，和其他讀不穩的一樣算次數

                self.away += 1
                if self.away > 1:
                    return self._unsteady("再看一次時不在大世界")
                self._doubt("再看一次時不在大世界")                # 不算次數，但還是沒有確認：下一張大世界馬上重讀，不照舊的做
                return True
            seen = self._tracker(view)
            mine = self._identity(seen)
            if self.nonmain and not mine:
                self.body.hands.release()
                return self._unsteady("支線與續聞名稱或目標未確認")
            if moved and not seen.goal:

                return self._unsteady("第二次沒有讀到目標")
            again = bool(seen.goal and not self._same_step(seen.goal, self.goal))
            if again and not (moved and self._same_step(seen.goal, first.goal)) or other != (mine is False):
                return self._unsteady("兩次讀到的不一樣")       # A→B→C，或任務名稱一次像別的、一次不像
            moved, known = moved and again, was is True and mine is True     # 第二次又和原來一樣：只是認錯一次，沒有換
            exact = exact and self._exact(seen.title)
            if moved and not other and not known and self._named():
                return self._unsteady("目標換了，但任務名稱認不出來")        # 不知道是不是同一個任務：不換上去
        self.unsure, self.away, self.pending = 0, 0, None
        self.blank = None if seen.goal or seen.title else self.blank or clock.now()
        # 字讀不到、名稱前面的圖示卻還在：是字壓在景色上認不出來，任務還在追蹤，照原來的目標做下去。圖示也不在了才是追蹤欄空了；

        if self.blank and self.goal and clock.now() - self.blank > (UNREAD if view.badge else 4) and self.kind in ("main", "side"):
            self._ended("blank")                               # 這個任務不追蹤了，多半是做完了：去選下一個。這一步算不算做完，不靠這個
            self.blank, self.goal = None, ""
            self._finished()
            self._fresh()
            return self._next()
        if other:                                              # 兩次都認成別的任務，目標那一行有沒有讀到都一樣：不照舊的做下去
            self._ended("switched")
            if self.guide:
                self.guide.forget()
            self._fresh()
            return self._not_mine()                            # 別的任務的字不換上去，回任務頁重新選
        if not seen.goal:
            return None
        if self.goal and not moved:                            # 同一個任務的同一步
            if known:
                self._take(seen)                               # 字照最新的一次；認不出任務名稱的那幾次不拿來用
            return None
        # 用的是舊這一步自己的類別和做過的事，新的一步還沒有套上去。算不算已驗證，任務名稱要兩次都一字不差（exact）；
        # 只是很像（known）可以接著做，但不拿來說是同一個任務做完的
        self._ended("next", sure=known and exact)
        changed = bool(self.goal)
        if changed and self.guide:
            self.guide.forget()                                # 剛才那條路是去上一個目標的
        self._fresh()
        self._take(seen)
        self.goal = seen.goal
        self.run.say("目標：" + self.words[:60])
        self._sort()
        if mine is False:                                      # 才剛選好，左上角追蹤的卻是別的：也要回去重新選
            return self._not_mine()
        self.wrong = 0
        if changed and known:                                  # 認得出任務、又讀到一致的新目標：左上角讀得穩了。剛重選完的第一次不算
            self.redone = 0
        return None

    def _unsteady(self, why):

        self.unsure += 1
        self._doubt(why)
        if self.unsure < 3:
            return True
        self.unsure, self.pending = 0, None
        self.redone += 1
        if self.redone >= 3:
            self.redone = 0
            raise Blocked(f"左上角追蹤的任務一直讀不穩（{why}）")       # play 會把這一步記成失敗、跳過這個任務
        self._ended("unsure", note=why)
        self.run.say(f"左上角追蹤的任務連續幾次讀不穩（{why}），回任務頁重新選一次")
        if self.guide:
            self.guide.forget()
        self.goal = ""
        self._fresh()
        return self._next()

    def _doubt(self, why):
        """左上角換了沒有，這一輪沒有確認：記下來。確認之前，下一張大世界一定重讀左上角（不照舊的標記走），
        對話、戰鬥照常處理但不算成這一步做過的事（_did），而且有時間上限（_world 會看，UNSETTLED 秒）。"""
        self.checked = 0
        self.pending = [why, self.pending[1] if self.pending else clock.now()]

    def _did(self, what):
        """程式在這一步裡自己做過、看得到的事。左上角還沒確認的時候不記：不知道該算在哪一步。"""
        if not self.pending:
            self.proof.add(what)

    def _scope(self):
        target = self.guide.goal if self.guide else None
        floor = target[0].number if isinstance(target, tuple) and target else ""
        return self.memory.scope(self.kind, self.name or self.title, self.goal, self.place, floor)

    def _ended(self, how, trouble=None, sure=True, note=""):

        if not self.goal:
            return
        known = self.known                                     # _sort 時記下的，是這一步自己的
        did = "、".join(sorted(self.proof)) or "沒有看到自己做了什麼"
        if how == "switched":
            outcome, note = steps.SWITCHED, "左上角變成別的任務"
        elif isinstance(trouble, PlayerDecision):
            outcome, note = steps.GIVEN, "遊戲問了要玩家決定的事"
        elif trouble is not None:
            outcome, note = steps.FAILED, ("請玩家幫忙，沒有人處理；" if self.handed else "") + str(trouble).split("，")[0][:30]
        elif self.handed:
            outcome, note = steps.GIVEN, "請玩家動過手"
        elif how == "next" and sure and steps.proven(self.sort, self.proof, known):
            outcome, note = steps.DONE, f"換成下一步，這一步裡：{did}"
        else:
            why = (note or "左上角讀不穩") if how == "unsure" else "追蹤欄空了" if how == "blank" else \
                "換成下一步，但任務名稱沒有兩次都一字不差" if not sure else "換成下一步，但這一步的類別只是照動詞猜的" if not known else "換成下一步，但沒有做過這一類對得上的事"
            outcome, note = steps.UNKNOWN, f"{why}，這一步裡：{did}"
        self.run.count(self.sort, outcome, note, acted=bool(self.proof))
        if self.memory:
            if self.route_evidence and outcome == steps.DONE and steps.ARRIVED in self.proof:
                key, points = self.route_evidence
                self.memory.record(key, outcome, note, self.proof, route=points)
            else:
                self.memory.record(self._scope(), outcome, note, self.proof)
            if self.attempt and outcome in (steps.DONE, steps.FAILED) and not self.handed:
                key, action = self.attempt
                self.memory.outcome(key, action, outcome == steps.DONE)
            self.attempt = None

    def _sort(self):
        """這一步是哪一類、多久沒進展算卡住。先一行一行查遊戲資料的對照表，查不到再看整句的動詞（steps.py）。"""
        line = next((text for text in self.lines if steps.code(text)), self.must or self.goal)
        self.sort, self.allow, self.known = steps.sort(line), steps.limit(line), bool(steps.code(line))
        if self.memory:
            key = self._scope()
            prior = self.memory.summary(key)
            if prior:
                self.run.say(prior)
            self.memory.record(key, "進行中", self.sort)
        self.run.trace("步驟", self.sort, f"{self.allow} 秒" + ("，目標在室內" if steps.indoor(line) else ""))

    def _world(self, view):
        if view.map is not None:
            self.where = view.map, clock.now()                 # 之後按了傳送，拿這一張比位置有沒有變
        fresh, led = clock.now() - self.checked > 2.5, bool(self.guide and self.guide.on)
        if self.nonmain or fresh or self.pending or (not self.spot and not led):      # 走路時不用每一步都重讀左上角。照官方地圖走的時候，看不到標記也一樣。還沒確認的時候一定重讀
            self.checked = clock.now()
            done = self._read_goal(view)
            if done is not None:
                if self.pending and self.kind in ("main", "side") and clock.now() - self.pending[1] > UNSETTLED:
                    # 確認不了的那幾輪到不了下面「做了很久沒有往前」的檢查，次數又可能被讀取畫面一直重算，所以這裡另外看時間

                    raise Blocked(f"左上角追蹤的任務超過 {UNSETTLED} 秒都確認不了（{self.pending[0]}）")
                return done
            if self.no_anchor and W.ELSEWHERE.match(self.link) and self.kind in ("main", "side") and not view.marker(self.spot):
                # 目標在別的地圖，遊戲又送不過去，這裡也看不到標記：怎麼走都到不了。記下來換下一個，不要在原地找標記找到求助。

                raise Blocked("目標在別的地方，按「前往」遊戲說附近沒有可用的傳送錨點。請先傳送到旁邊的錨點、從入口走進去，下次就會接著做")
            if self.kind in ("main", "side") and (clock.now() - self.since > self.allow or self.respond.fights - self.fought > MANY):
                self.since, self.fought = clock.now(), self.respond.fights      # 一直在走、一直在打，任務卻沒有動：別的地方都沒發現，也不能這樣做到天亮
                return self._help(view, "這一步做了很久都沒有往前")
        if fresh and not self.pending:
            mode = offline.identify(self.goal, self.name)
            if mode in offline.NEARBY and mode not in self.offline_tried:
                # 有對應互動才停止尋路，不能只憑任務名字搶走一般導航。
                if offline.nearby(mode, view):
                    self.offline_tried.add(mode)
                    self.walker.pause()
                    return self._help(view, "這裡打開了要解的機關")
        mark = view.marker(self.spot, quick=led and not fresh)
        # 找互動的字在真手機上一次要 .3 秒。離標記還遠、路也走得順的時候用不到，兩三秒看一次就好：少看這一塊，轉彎才來得及
        near_by = fresh or self.tour or self.walker.fails or (mark[2] <= 20 if mark else not led)
        prompts = self.prompts(view) if near_by else []
        # 在路徑估算沿用舊距離之前，先用當前畫面排除遠處的調查。
        if prompts and self._tea_step() and not self._at_tea_table(mark, view):
            prompts = []
        if mark and mark[2] > 3 and not self.tour and not W.TIME_BOOK.match(self.goal):      # 看得到標記就是在對的時空了，旁邊的典籍再按會切回去
            prompts = [p for p in prompts if not W.TIME_BOOK.match(fold(p.text))]
        self.spot = mark[:2] if mark else None
        if fresh:                                              # 之後查得到當時看到的標記和正在用哪一種走法
            how = "找東西" if self.tour else "官方地圖" if self.guide and self.guide.on else ""
            self.run.trace("標記", mark and tuple(round(v) for v in mark), how + "／".join(t.text for t in prompts))
        sure = False
        if mark:
            # 連兩次差不多才相信：「94公尺」偶爾會讀成「4公尺」，照著做的話官方地圖的路走到一半就丟掉了
            sure, self.heard = bool(self.heard) and abs(mark[2] - self.heard) <= 40, mark[2]
            if sure:
                if self.meters and abs(mark[2] - self.meters) > 40:      # 真的突然差很多：換成下一個目標了（有些任務每一步寫的字都一樣）
                    self.looked, self.tour = False, None
                    if self.guide and self.guide.on:
                        self.guide.forget()
                        self.walker.reset()
                self.meters = mark[2]
                self._closer(mark[2])
            elif self.meters:
                mark = (*mark[:2], self.meters)
            self.turns, self.swing = 0, [0, 50]
            if self.tour and (self.tour.blind or mark[2] > 30 and not self.tour.reason.startswith("走不到")):      # 找著找著標記出來了，或換成比較遠的下一個了
                self.tour = None
                self.walker.reset()
        # 名字和目標對得上就點；標記還很遠的話，是剛好同名的別人
        useful = [p for p in prompts if self._about(p)] if not mark or mark[2] <= 15 else []
        if prompts and (useful or self.tour and not self.tour.trial or mark and mark[2] <= 6 or not mark and (self.empty > 1 or self._beside(view))):
            running = getattr(self.body.hands, "sticking", False)
            self.body.hands.release()
            other = next((p for p in useful if W.MODES.match(fold(p.text))), None)
            if other and self.kind in ("main", "side"):
                return self._play_game(other.text)
            first = self._first(useful or prompts)
            pick = self._stand_by(view, first, running)
            if pick:
                self._use(pick, on=view if pick is first else self.body.view)      # 站定之後重看到的，是在最新那一張上讀的
            return True
        if self.walker.fails and not self.tour and self._open_way(prompts, view):
            return True
        if self.tour:
            return self._retry(view, mark) if self.tour.trial and mark else self._wander(view)
        if self.guide and self.guide.on and not (mark and mark[2] <= 5 and sure and self.guide.left <= 12):      # 標記只隔著一面牆的話，直線很近、路還很長：繼續照地圖繞過去
            state = self.guide.step(view)
            if state == "go":
                self.empty = 0
                return True
            if state != "near":
                self.run.say("照官方地圖走不過去，改跟著畫面上的標記走")
            if state == "lost":
                # 重新找位置時可能已打開地圖。等下一輪看過新畫面再決定怎麼走。
                self.body.hands.release()
                self.guide.forget()
                self.walker.reset()
                self.spot = None
                self.empty = self.meters = self.heard = 0
                return True
        if self.guide and self.guide.on:
            if self.memory and isinstance(self.guide.left, (int, float)) and self.guide.left <= 12:
                points = getattr(self.guide.trail, "visited", None)
                if isinstance(points, list) and len(points) >= 3:
                    self.route_evidence = self._scope(), points.copy()
            self.guide.forget()                                # 剩幾步，或走不過去：接下來看標記
            self.walker.reset()
        if not mark:
            return self._search(view)
        self.empty = 0
        if self.guide and mark[2] > FAR and not self.looked and self.trips < 3 and self.kind in ("main", "side"):      # 傳送過三次還是這麼遠，再傳也一樣，用走的
            self.looked = True
            self.run.say(f"目標還有 {mark[2]:.0f} 公尺，先看地圖怎麼走")
            self.trips += 1
            return self.track(self.kind)
        return self._went(self.walker.step(view, mark), view)

    def _closer(self, meters):
        """離標記真的變近了就是有進展：把「沒進展」的時間歸零，長路才不會走到一半被當成卡住。
        標記換到更遠的下一個目標時重新記。多給的時間有上限，繞著圈子忽遠忽近也會停。"""
        if meters <= ARRIVE:
            self._did(steps.ARRIVED)
        if self.nearest is None or meters > self.nearest + 40:
            self.nearest = meters
        elif meters <= self.nearest - GAIN:
            back = min(self.spare, max(0.0, clock.now() - self.since))
            self.nearest, self.spare, self.since = meters, self.spare - back, self.since + back

    def _open_way(self, prompts, view):
        """往標記走的路上被擋住，旁邊剛好有門或升降梯可以用：馬上用，不用等到確定走不到才回頭找。回傳有沒有用。
        同一個地方第二次被擋住、又沒有東西可以互動，就打一下，有些擋路的東西打得破。"""
        hands, walker = self.body.hands, self.walker
        way = next((p for p in prompts if W.LIFT.match(fold(p.text)) or W.GATE.match(fold(p.text))
                    or self._fire_stage(self.title, self.goal) and fold(p.text) == "触摸火墙"), None)
        if way:
            hands.release()
            self.run.say("路被擋住了，先用旁邊的東西")
            if not self._use(way, on=view):
                return True
            if fold(way.text) == "触摸火墙":
                return True
            self.arrived -= 1                                  # 還在半路上，不算到了標記旁邊
            self.body.sleep(5.0 if W.LIFT.match(fold(way.text)) else 1.0)
            walker.atlas.forget(9)                             # 剛才撞出來的記號擦掉，不然門開了還是會繞開它
            walker.aim()
            return True
        here = walker.jam
        if here and here[1] == 2 and here[0] != self.hit:
            self.hit = here[0]
            hands.release()
            hands.press("attack")
            self.body.sleep(.9)
            walker.trail.clear()
            if walker.flee:
                walker.flee = walker.flee[0], clock.now() + .9      # 打完還是要往旁邊退開，再換個角度走
            return True
        return False

    def _went(self, state, view):
        if state == "near":
            return self._near(view)
        self.following = None
        if state == "stuck":
            if self.memory and self.goal and self.kind in ("main", "side") and not self.pending and not self.handed:
                self.body.hands.release()
                key = self._scope()
                self._route_failed()
                if self.toured:
                    self.tried_routes.add("附近繞路")
                choice = self.memory.choose(key, self.tried_routes)
                if choice:
                    self.attempt = key, choice
                    self.tried_routes.add(choice)
                    self.run.trace("尋路策略", self.sort, choice)
                    if choice == "附近繞路":
                        return self._look_around(False, reason="走不到任務標記的位置")
                    return self._help(view, "走不到任務標記的位置")
            if self.retried and not self.toured:               # 重新傳送過還是走不到：附近可能有電梯、升降台或要打開的門
                return self._look_around(False, reason="走不到任務標記的位置")
            return self._help(view, "走不到任務標記的位置")
        return True

    def _route_failed(self):
        if self.attempt and self.memory and not self.handed:
            self.memory.outcome(*self.attempt, False)
        self.attempt = None

    def _retry(self, view, mark):
        """走不到標記、在附近找路的時候，互動過一樣東西（電梯、開門）：往標記再走走看，比剛才近五公尺就是走得通了，不然回去繼續找。"""
        trial = self.tour.trial
        trial[1] = trial[1] or mark[2]
        if mark[2] < trial[1] - 5 or mark[2] <= 5:
            self.tour = None
            return self._went(self.walker.step(view, mark), view)
        if clock.now() > trial[0] or self.walker.step(view, mark) == "stuck":
            self.body.hands.release()
            self.tour.trial, self.tour.age = None, None        # 從現在站的地方重新排要看的點
            self.walker.reset()
        return True

    def _beside(self, view):
        """小地圖上的目標就在旁邊（大約六公尺內）。"""
        spot = view.target
        return bool(spot) and math.hypot(*spot) * self.walker.pace <= 6

    def _search(self, view):
        """畫面上沒有寫著距離的標記：照小地圖上的圖示、或畫面外的指示箭頭，把目標找出來。"""
        signs, spot, walker = view.signs(self.spot) or [], view.target, self.walker
        inside = next((s for s in signs if s.way is None), None)
        if inside:                                             # 標記在畫面裡，只是距離看不清楚
            self.spot, self.empty = (inside.x, inside.y), 0
            meters = math.hypot(*spot) * walker.pace if spot else self.meters or 12
            return self._went(walker.step(view, (inside.x, inside.y, max(4, meters))), view)
        seen = view.map.camera()
        if seen is not None:
            walker.yaw = seen
            self.body.hands.saw(seen)                          # 拿剛才要求轉的角度和真的轉了多少比，校正靈敏度
        here = walker.yaw
        if spot:
            self.empty = 0
            way = angle(*spot)
            if self.turns < 6 and abs(turn(way, here)) > 38:   # 先把鏡頭轉過去，畫面上就有標記可以看
                self.turns += 1
                walker.face(view, way)
                return True
            return self._went(walker.seek(view, spot), view)
        if signs and self.turns < 12:                          # 目標比小地圖還遠，而且不在前面
            self.turns += 1
            self.empty = 0
            lean = turn(signs[0].way, 0)
            if abs(lean) < 32:                                 # 箭頭往上：就在前面，只是太高
                return self._went(walker.step(view, (view.w / 2 + 60 * lean / 32, view.h * .4, 20)), view)
            # 在左右兩邊的話只轉一點；轉過頭、跑到另一邊了就改轉一半。在背後就多轉一些
            if self.swing[0] * lean < 0 and abs(lean) <= 120:
                self.swing[1] = max(12, self.swing[1] / 2)
            self.swing[0] = lean
            walker.face(view, (here + math.copysign(self.swing[1] if abs(lean) <= 120 else 120, lean)) % 360, 120)
            return True
        return self._no_mark(view)

    @staticmethod
    def _plain(text):
        """只留字（折成簡體，去掉標點和空白），拿來比任務名稱。"""
        return re.sub(r"\W", "", fold(text))

    def _named(self):
        """有沒有任務名稱可以拿來和左上角比（主線、支線，而且記著的名稱至少兩個字）。"""
        return self.kind in ("main", "side") and len(self._plain(self.name)) >= 2

    def _mine(self, title=None):

        read, name = self._plain(self.title if title is None else title), self._plain(self.name)
        if not self._named():
            return None
        if read == name:
            return True
        if len(set(read)) >= 3 and len(set(read) & set(name)) < .34 * len(set(read)):
            return False
        if len(read) != len(name) or len(name) < 4:
            return None
        wrong = [(x, y) for x, y in zip(read, name) if x != y]
        return True if len(wrong) <= max(1, len(name) // 6) and not any(x in MARKS or y in MARKS for x, y in wrong) else None

    def _exact(self, title):
        """左上角的任務名稱和選的那個一字不差（不算標點）。步驟要記成「已驗證」得是這樣；只是很像（_mine）可以接著做，不能拿來驗收。"""
        return self._named() and self._plain(title) == self._plain(self.name)

    def _other_quest(self, title=None):
        """左上角追蹤的是別的任務。讀不到名稱不算別的任務（也不算同一個，見 _mine）。"""
        return self._mine(title) is False

    def _not_mine(self):
        """左上角追蹤的是別的任務（剛做完一個、或沒有追蹤成功）：回任務頁重新選，免得做到別的去。"""
        self.wrong += 1
        if self.wrong >= 3:
            self.wrong = 0
            raise Blocked("追蹤不到這個任務")
        self.run.say("現在追蹤的是別的任務，重新選一次")
        self.goal = ""
        self._finished()                                       # 多半是剛才那個做完了，遊戲自己換成下一個
        return self._next()

    def _finished(self):
        """做完一個任務：之前點開還鎖著的，現在可能開了（「完成「…」後解鎖」）。"""
        self.stale |= self.shut
        self.shut = set()

    def _another(self, again=False):
        """選下一個來做。都沒有的時候，再回頭看一次可能已經開了的。"""
        if self.track(self.kind, again=again):
            return True
        if not self.stale:
            return False
        self.skipped -= self.stale
        self.stale = set()
        return self.track(self.kind)

    def _next(self, again=False):
        """回任務頁選一個來做。沒有可以做的了回傳 False。"""
        if self._another(again):
            return True
        title = "主線" if self.kind == "main" else "支線"
        self.run.say("沒有找到能核對的支線或續聞" if self.nonmain else f"{title}任務都做完了，或剩下的還沒解鎖")
        return False

    def prompts(self, view):
        """右邊可以互動的東西（交談、調查、拾取…）。"""
        u = view.layout.unit
        left, _, right, _ = view.layout.box("prompt_from")
        found = []
        for text in view.read("prompt"):
            key = re.sub(r"\W", "", fold(text.text))
            # 互動文字都從同一個位置開始；更右邊的是隊伍成員的名字
            if not left <= text.x1 <= right or text.h < 13 * u or len(key) < 1 or key.isdigit():
                continue
            twin = next((other for other in found if abs(text.y - other.y) < 12 * u), None)
            if twin:                                 # 前面的圖示（對話泡泡）有時認成「日」「V」，留字多的那一個
                if len(key) > len(re.sub(r"\W", "", fold(twin.text))):
                    found[found.index(twin)] = text
                continue
            found.append(text)
        if self._tea_step():
            found = [t for t in found if fold(t.text) == fold("調查")]
        sit = self.kind in ("main", "side") and SIT.search(self.goal)
        return [t for t in found if not SKIP_PROMPT.match(fold(t.text)) and (sit or not SEAT.match(fold(t.text))) and not self._worn(fold(t.text))]

    def _first(self, prompts):
        """先點還沒點過的。同一個名字同時有兩個（旅館房間裡的問卷和行李箱都叫「調查」），就輪流點，不要每次都點上面那一個。"""
        def order(p):
            key = fold(p.text)
            twins = sorted((o for o in prompts if fold(o.text) == key), key=lambda o: o.y)
            return self.total.get(key, 0), (twins.index(p) - self.total.get(key, 0)) % len(twins), p.y
        return min(prompts, key=order)

    def _worn(self, key):
        """這個互動點過三次都沒有用，就不再點。走到別的地方看到的同名互動（好幾個「調查」）是另一個，重新算；整步最多點十二次。
        在附近走一圈找東西的時候，同一個人聊過兩次就往下一個走。"""
        if self.tour and key == self.puzzle:
            return True                                        # 正在找人問怎麼跳過這個機關，先不要再打開它
        chatted = self.tour and self.total.get(key, 0) - self.tour.before.get(key, 0) >= 2
        if self.used.get(key, 0) < 3 and self.total.get(key, 0) < 12 and not chatted:
            return False
        here, spot = self.walker.atlas, self.places.get(key)
        if spot and self.total.get(key, 0) < 12 and (here.age != spot[2] or math.hypot(here.x - spot[0], here.y - spot[1]) > APART):
            self.used[key] = 0
            return False
        return True

    def _at_tea_table(self, mark, view=None):
        # 重登或換步驟會清空距離。先看畫面和小地圖，兩者都消失才沿用記錄。
        if mark:
            return mark[2] <= 6
        if view is not None and view.target is not None:
            return self._beside(view)
        return 0 < self.meters <= 6

    def _tea_step(self):
        # 「杜老闆」是茶的所有者，此時要調查茶桌，不要再找他聊天。
        return (self.kind == "side" and self._plain(self.title) == fold("尋人記・得閒飲茶")
                and self._plain(self.goal) == fold("品嚐杜老闆的新茶"))

    def _guard_memory(self):
        # 此步的目標沒有寫出 NPC 名稱，旁邊另有尤利安與小機器人。
        return (self.kind == "side" and self._plain(self.title) == fold("尋人記・舊日重現")
                and self._plain(self.goal) == fold("瞭解被忘卻的往事"))

    def _about(self, text):
        key = fold(text.text)
        if self._tea_step():
            return False  # 僅靠近標記才調查，避免遠處同名互動
        if self._guard_memory():
            return key == fold("銀鬃尉官")
        return len(key) >= 2 and (key in self.goal or any(key[i:i + 3] in self.goal for i in range(max(1, len(key) - 2))) and len(key) >= 3)

    def _stand_by(self, view, text, running):
        """看到這個互動的時候人還在跑（running）：真手機讀完字已經過了快一秒，跑出去好幾公尺，字早就不見了，照舊位置點會點空。
        站定再看一次；不見了就走回剛才看到它的地方找。回傳現在的字，找不到是 None。"""
        if not running:
            return text
        body, walker, key = self.body, self.walker, fold(text.text)
        walker.atlas.follow(view.map)
        spot, age = walker.atlas.fine, walker.atlas.age        # 看到它的時候站在哪裡
        walker.aim()
        for _ in range(8):
            body.sleep(.2)
            view = body.look()
            if view.map is None:
                return None                                    # 跳出別的畫面了，下一輪再看
            now = next((p for p in self.prompts(view) if near(fold(p.text), key) > .7), None)
            if now:
                if self._tea_step() and not self._at_tea_table(view.marker(), view):
                    return None
                return now
            walker.atlas.follow(view.map)
            if walker.atlas.blind or walker.atlas.age != age or walker.toward(view, spot, fine=True) != "moving":
                break
        body.hands.release()
        walker.aim()
        return None

    def _use(self, text, on=None):

        key, here = fold(text.text), self.walker.atlas
        if key == "触摸火墙" and (clock.now() < self.fire_until or on is None):
            self.body.sleep(.25)
            return False
        if on is not None and not self.body.same(on, text):
            self.shifted = [key, self.shifted[1] + 1 if self.shifted[0] == key else 1]
            self.run.trace("互動換了", (round(text.x), round(text.y)), text.text[:20])
            if self.shifted[1] >= 4:
                raise Blocked("連續四次無法核對互動文字")
            self.body.sleep(.25)
            return False
        self.shifted = ["", 0]
        for count in (self.used, self.total):
            count[key] = count.get(key, 0) + 1
        self.places[key] = here.x, here.y, here.age
        self.opened, self.last = clock.now(), key
        self.run.say("互動：" + text.text[:20])
        if self.tour and self.tour.reason.startswith("走不到"):
            self.tour.trial = [clock.now() + 40, 0]
            self.tour.end = min(self.tour.end + 40, self.tour.last)
            self.walker.reset()
        self.body.hands.interact(text, self.body, 4.0 if W.REWIND.search(key) else 0)
        self.body.sleep(1.1)
        self.arrived += 1
        if key == "触摸火墙":
            # 傳送會換樓層，也可能送回原點。清掉路徑與距離，不把按下算成已抵達。
            self.fire_until = clock.now() + 6
            self.spot, self.checked, self.where, self.tour = None, -9.0, None, None
            self.meters = self.heard = self.empty = self.arrived = 0
            if self.guide:
                self.guide.forget()
            self.walker.reset()
            self.body.sleep(2.0)
        if W.TIME_BOOK.match(key):                             # 切換時空要一點時間。換好之後重新看標記，不要馬上再按（會切回去）
            self.body.sleep(3.0)
            self.spot, self.checked, self.empty = None, -9.0, 0
            if self.tour and self.tour.blind:
                self.tour = None
        return True

    def _near(self, view):
        """到了標記旁邊：可能要打、要互動，或等劇情自己開始。"""
        hands = self.body.hands
        if W.FOLLOW.match(self.goal):      # 跟著人走：走近了就等他往前，標記會自己變遠
            self.following = self.following or clock.now()
            if clock.now() - self.following < 60:
                hands.release()
                self.body.sleep(.8)
                return True
        self.arrived += 1
        if self.arrived > 1 and self._camera():
            return True
        hit, wait = (1, 2) if W.BEAT.match(self.goal) else (2, 1)
        if self.arrived % 4 == hit and (self._guard_memory() or self._tea_step()):
            # 回憶和茶桌皆為互動目標，略微換位，再從新畫面辨識互動。
            self.walker.nudge(self.arrived)
        elif self.arrived % 4 == hit:
            hands.press("attack")          # 標記在敵人身上時，先手攻擊就會進戰鬥
            self.body.sleep(1.3)
        elif self.arrived % 4 == wait:
            self.body.sleep(1.2)
        else:
            self.walker.nudge(self.arrived)
        if self.arrived > 6 and not self.toured:
            if W.MODES.match(self.goal) and self.kind in ("main", "side"):
                return self._play_game(self.words.split("　")[-1])
            return self._look_around(False)
        if self.arrived > 9:
            self.arrived = 0
            return self._help(view, "已經到任務標記旁邊，但不知道要做什麼")
        return True

    def _look_around(self, blind, near_by=False, reason="已經到任務標記旁邊，但不知道要做什麼"):
        """要找的東西離標記還有幾步，或這一步根本沒有標記：在附近一圈一圈走，看到能互動的就去試。
        blind：看不到標記。near_by：只看旁邊有沒有人可以問，不走遠。reason：走完一圈還是不行的話，求助時說什麼。"""
        seconds, reach = CLOSE_BY if near_by else (ROUND, WIDE)
        self.run.say("看看旁邊有沒有人可以問" if near_by else "在附近走一圈找找看")
        self.toured, self.arrived = self.toured or not near_by, 0
        self.tour = SimpleNamespace(blind=blind, began=clock.now(), end=clock.now() + seconds, reach=reach, before=dict(self.total), age=None, past=None, center=None, spot=None, since=0.0, reason=reason, trial=None, beyond=0, last=clock.now() + seconds + 120)
        return True

    def _looked(self, x, y, far):
        """在附近找東西時，離這一點幾格以內的都算看過了。"""
        r, (x, y) = int(far) + 1, (int(round(x)), int(round(y)))
        rows, columns = np.ogrid[-r:r + 1, -r:r + 1]
        self.tour.past[y - r:y + r + 1, x - r:x + r + 1] |= np.hypot(rows, columns) <= far

    def _wander(self, view):
        tour, walker, atlas, now = self.tour, self.walker, self.walker.atlas, clock.now()
        atlas.follow(view.map)
        if atlas.blind and now < tour.end:                     # 沒有小地圖可以看，不知道走到哪裡了：輪流往各個方向走幾秒
            self.body.hands.stick(int((now - tour.began) // 3) * 137 % 360, run=True)
            self.body.sleep(.2)
            return True
        (x, y), cell = atlas.fine, 1 / walker.pace             # 一公尺幾格
        if tour.age != atlas.age:                              # 剛開始，或打了一場、傳送過，位置重新算：以現在站的地方為中心
            tour.age, tour.spot, tour.center = atlas.age, None, (x, y)
            tour.past = np.zeros_like(atlas.bump)
        self._looked(x, y, 2.5 * cell)                         # 兩三公尺內的東西會跳出互動，走過旁邊就算看過了
        while now < tour.end:
            if tour.spot is None:
                # 每次都去最快走得到、還沒看過的那塊地板。中間隔著牆的排在最後，試三塊都過不去就算走完了
                found = atlas.nearest(tour.past, tour.center, tour.reach * cell)
                tour.beyond += bool(found) and found[1] > 60 + 3 * math.hypot(found[0][0] - atlas.x, found[0][1] - atlas.y)
                if not found or tour.beyond > 3:
                    break
                tour.spot, tour.since = found[0], now
                walker.aim()
            a, b = (int(round(v)) for v in tour.spot)
            walker.stride = STRIDE                             # 一直跑的話，互動的字在兩次看畫面中間就閃過去了
            state = "near" if tour.past[b, a] else walker.toward(view, tour.spot)
            walker.stride = None
            if state == "moving" and now - tour.since < 8 and walker.fails < 3:
                return True
            self._looked(a, b, 2.5 * cell)                     # 到了，或過不去：不要再選這附近
            tour.spot = None
        self.body.hands.release()
        self.tour = None
        if self.puzzle:
            self.used[self.puzzle] = 0                         # 沒有人可以問：回去打開機關來解
            return True
        self.run.say("附近走過一圈了，沒有找到")
        if self.attempt and self.attempt[1] == "附近繞路":
            self._route_failed()
        return True if tour.blind else self._help(view, tour.reason)

    def _no_mark(self, view):
        """哪裡都看不到標記：先點任務名稱叫它出來，再不行就重新追蹤並傳送。有些步驟本來就沒有標記。"""
        self.empty += 1
        body = self.body
        body.hands.release()
        if W.LETTER.match(self.goal) and self.letters < 2:
            return self._letter(view)
        if W.OTHER_TIME.match(self.link) and not self.toured:  # 目標在另一個時空：先在附近找可以切換的典籍，不要傳送走
            return self._look_around(True, reason="要切換時空才看得到任務目標")
        if W.WAIT.match(self.goal) and self.empty >= 5 and self.kind == "side" and (self.toured or W.LATER.search(self.goal)):
            raise Blocked("這一步要等遊戲裡的時間到才能繼續")      # 「在廠房外等候」附近可能有東西可以點，先走一圈；等聯絡、等明天的就不用找
        if self.empty <= 2:
            body.hands.open("tracker")
            body.sleep(1.2)
        elif self._camera():
            return True
        elif W.MODES.match(self.goal) and self.kind in ("main", "side") and not self.blank:
            return self._play_game(self.words.split("　")[-1])      # 「完成一場末日幻影挑戰」：要去指南那裡打，大世界不一定有標記。左上角空著就先別打，可能已經換下一步了
        elif self.empty == 3:
            body.hands.turn(120)
            body.sleep(.6)
        elif self.empty in (4, 8) and self.trips < 2:
            self.trips += 1
            return self._next(again=True)
        elif self.empty == 5 and not self.toured:
            return self._look_around(True)
        elif self.empty > 10:
            self.empty = 0
            return self._help(view, "看不到任務標記")
        else:
            body.sleep(.8)
        return True

    def _forward(self, view):
        """自己互動或劇情說完之後跳出來的頁面，有明確的下一步就按：把要交的東西交出去、開始打。回傳有沒有按。
        會花開拓力的副本不開；要交的是珍貴的東西就關掉，留給玩家。"""
        now = clock.now()
        if self.pressed >= 6 or (not self.last or now - self.opened > 120) and now - self.told > 30:      # 剛互動過，或劇情剛說完
            return False
        hand, fight = self.body.button(view, W.HAND_IN, .5), self.body.button(view, W.START_FIGHT, .5)
        whole = view.joined()
        if hand and W.PRECIOUS.match(whole):
            self.body.back(view)
            self.body.sleep(1.0)
            raise Blocked("要交出去的東西很珍貴，要不要交請你決定")
        if not hand and (not fight or W.NO_POWER.match(whole) or "开拓力" in whole):
            return False
        self.pressed += 1
        self._did(steps.PAGED)
        self.body.hands.release()
        if hand and self.pressed % 2 == 0:                     # 按了還在同一頁：要先選交哪一個
            fill = self.body.button(view, W.AUTO_FILL, .2)
            self.run.say("選要交出去的東西")
            self.body.tap(fill or (view.w * .5, view.h * .42))
            self.body.sleep(.8)
            view = self.body.look()
            hand = self.body.button(view, W.HAND_IN, .5) or hand
        self.run.say("把任務要的東西交出去" if hand else "任務要打一場，開始")
        self.body.tap(hand or fight, strict=bool(hand))
        self.body.sleep(1.5)
        return True

    def _jumping(self):
        """「二次元JUMP！」的關卡程式不會跳。一陣子沒過，遊戲會給「快速開拓」的按鈕（respond 看到就按），等它出來，不要把關卡關掉。"""
        if not (W.JUMP.match(self.last) or W.JUMP.match(self.goal)) or clock.now() - self.opened > 480:
            return False
        self.body.sleep(2.0)
        return True

    def _camera(self):
        """這一步要拍照，附近又沒有東西可以點：從手機選單打開相機。一步最多開三次。回傳有沒有去開。"""
        if self.rolls >= 3 or not W.photo(self.must):
            return False
        body = self.body
        self.rolls += 1
        self.run.say("這一步要拍照，打開相機")
        body.hands.release()
        body.hands.open("menu")
        body.sleep(1.2)
        if body.look().map is None:
            body.tap("camera")
            if body.until(lambda v: v.shutter, 5):
                if self.rolls > 1 and body.layout.name == "touch":      # 平的拍過一圈了：第二次往上看，第三次往下看
                    x, y, up = body.view.w * .6, 205 * body.layout.unit, 70 * body.layout.unit * (1 if self.rolls == 2 else -1)
                    body.drag(x, y + up, x, y - up, .4)
                return True
        self.respond.home(20)
        return True

    def _photo(self, view):
        """拍照的畫面：按快門，再把照片關掉。合照拍一張就好；要拍某個東西的話相機得對到它，所以一個方向拍一張，
        轉完一圈就離開相機，看任務有沒有往前。"""
        body, hands = self.body, self.body.hands
        hands.release()
        if self.shots >= 3 * ROLL:
            self.shots = 0
            return self._help(view, "拍了很多張照片，任務都沒有往前")
        if self.shots and self.shots % ROLL == 0 and not self.leaving:
            self.leaving = True
            body.back(view)
            body.sleep(1.2)
            return True
        self.leaving = False
        if self.shots % ROLL and not any(fold(line.text) == "发现目标对象" for line in view.texts):
            hands.turn(360 / ROLL)
            body.sleep(.6)
        self.shots += 1
        self._did(steps.PAGED)
        self.run.say(f"拍照（第 {self.shots} 張）")
        if body.layout.name == "touch":
            body.tap(view.shutter or "shutter")
        else:
            hands.press("shutter")
        body.sleep(1.2)
        after = body.until(lambda v: v if not v.shutter or v.has(W.PHOTO_DONE) else None, 3)
        if after and after.map is None and after.has(W.PHOTO_DONE):
            body.back(after)                                   # 不存到手機，也不分享
            body.sleep(1.0)
        return True

    def _letter(self, view):
        """這一步要看手機裡的訊息：打開訊息，有話可以回就回，說完就關掉。
        訊息頁沒有會花掉東西的按鈕，所以右半邊下面的字一個一個點過去，有反應就從頭再看一次。"""
        body, end, idle, before = self.body, clock.now() + 100, 0, ""
        self.letters += 1
        self._did(steps.PAGED)
        self.run.say("看手機裡的訊息")
        body.hands.open("message")
        body.sleep(1.5)
        tried = set()
        while clock.now() < end and idle < 9:
            view = body.look()
            if view.map is not None and not view.close:
                break
            now = view.joined()
            if near(now, before) < .97:
                idle, before = 0, now
                tried.clear()
            idle += 1
            says = [t for t in view.texts if t.x > view.w * .36 and t.y > view.h * .45 and t.h > 13 * view.layout.unit and len(fold(t.text)) >= 2
                    and fold(t.text) not in tried and not W.LETTER_OFF.match(fold(t.text))]
            if says and idle > 1:                              # 對方可能還在打字，畫面停下來才點
                pick = max(says, key=lambda t: t.y)
                tried.add(fold(pick.text))
                body.tap(pick, expect=False)
            body.sleep(1.1)
        if body.look().map is None:
            body.back()
            body.sleep(1.0)
        return True

    def _ask_nearby(self, opened):
        """有些解謎可以不用做：和旁邊的人對話，有一句會寫「（跳過解謎）」。先去問，沒有人再回來打開。"""
        self.used[opened], self.puzzle = 3, opened
        return self._look_around(False, near_by=True)

    def _odd(self, view):
        """不認得的頁面：先關掉（信、書、公告看過就算）。同一個東西點開兩次都是整頁的畫面、任務也沒有往前，多半是機關，就求助。"""
        self.body.hands.release()
        if W.BUY.search(self.goal) and (W.SHOP.match(view.title()) or any(W.SHOP_TAB.match(fold(t.text)) for t in view.texts)):
            raise Blocked("這一步要在商店買東西，要不要買請你決定")
        if view.map is None and boards.identify(view.title()) and not puzzles.blocked(view):
            # 已知機關保留在原頁，沿用玩家原有的求助設定與額度。
            self._help(view, "這裡打開了要解的機關")
            return
        if self.last and clock.now() - self.opened < 20 and not W.QUEST_PAGE.match(self._head(view)) and not Chart.here(view):
            opened, self.last = self.last, ""
            self.shown[opened] = self.shown.get(opened, 0) + 1
            self.run.trace("點開的頁面", opened, view.title())
            self.run.keep(view, "任務裡打開的：" + opened)
            if self.shown[opened] == 2 and not self.puzzle:
                self.body.back(view)
                self.body.sleep(1.0)
                self._ask_nearby(opened)
                return
            if self.shown[opened] >= 2:
                self._help(view, "這裡打開了要解的機關")
                return
        if self.kind in ("main", "side") and self._game(view.title()):
            self._play_game(view.title())                      # 對話之後直接打開了會玩的玩法（「聽遊辭跟你講一段刺激的故事」）
            return
        self.asked += 1
        if self.asked % 8 == 7:
            self._help(view, "不認得現在的畫面")
            return
        self.body.back(view)
        self.body.sleep(1.0)

    def _beaten(self):
        self.lost += 1
        if self.lost == 2 and self.on_loss and self.on_loss():
            self.walker.reset()
            return
        if self.lost >= 4:
            raise Blocked("同一場戰鬥連輸 4 次，隊伍可能要先養。到「養成」看看缺什麼，或換一隊再開始")

    # ---- 求助 ----

    def _route_note(self):
        """只提示目前已確認的章節，重連後不以舊任務清單覆蓋追蹤欄。"""
        if self.pending or self.blank is not None or not self.goal:
            return ""
        title = fold(self.title or self.name)
        if "寻人记" not in title:
            return ""
        if "冷暖岁月" in title:
            return "室內追蹤兩次無反應就從任務清單按前往，再確認地圖前往。歌德賓館繞開石柱，花店走右側電車坡道。先核對目標和距離再移動。"
        if "旧日重现" not in title:
            return ""
        goal = fold(self.goal)
        if "了解被忘却的往事" in goal:
            return "已進入戰後步驟，先核對新標記與附近互動，不要重走尋找尤利安的路線。"
        if "尤利安" in goal and "磐岩镇" in fold(self.place) and 23 <= self.meters <= 33:
            return "若前方是藍色貨櫃，往右前繞過再直走，左前方礦石堆旁找尤利安。"
        return ""

    def _help(self, view, reason, passed=None):
        """機關只在本機處理。一般非機關的求助保留原設定。"""
        self.body.hands.release()
        before, self.gone_quiet = self.goal, 0
        passed = passed or (lambda v: self._moved(v, before))
        way = riddle(self.goal, self.puzzle or self.last, view.joined() if view.map is None else "", self.name)       # 公開攻略和遊戲教學寫的解法
        self.run.say(reason)
        self.run.moment(view, f"{reason}：{self.words}")
        if self.memory:
            self.body.reference.compare(view, self.name or self.title)
        mode = offline.identify(view.title() if view.map is None else "", self.goal, self.puzzle, self.last, self.name)
        hint = next((text for start, text in HINTS.items() if reason.startswith(start)), "") + (f"這種機關的解法：{way}。" if way else "")
        if self.memory:
            hint += self.memory.summary(self._scope())
        if "凯西迪" in fold(self.words) and "机械聚落" in fold(self.place + self.words):
            hint += "若目標很近卻有高低差，先找東南綠色補給點，再向西繞帳篷右側靠近營火。"
        route = self._route_note() if view.map is not None and not mode else ""
        if route:
            hint = route + hint
        if "跟随小飞" in fold(self.words):
            hint += "先查互動提示和追蹤狀態，勿反覆靠近和退出。"
        if hint:
            self.run.trace("任務提示", self.sort, hint[:160])
        solved = False
        if mode:
            self.run.say("在本機辨識機關")
            solved = offline.solve(self.body, view, mode, lambda v: self._moved(v, before), hint, goal=self.goal)
            self.since = clock.now()
        elif (not way and not self.puzzle and not any(label in reason for label in ("機關", "解謎", "不認得"))
              and self.helper and self.helper.ready):
            solved = self.helper.solve(self.body, self.respond, self._task(), passed, hint=hint)
            self.since = clock.now()
        if solved:
            self._did(steps.SOLVED)
            self.walker.reset()
            return True
        if reason.startswith("走不到") and not self.retried:
            # 還沒試過重新傳送
            self.retried, self.walker.patience = True, .5
            self.walker.reset()
            return self.track(self.kind, again=True)
        # 沒人理就跳過做下一個；主線多等一會
        minutes = 1 if self.alone else 30 if self.kind == "main" else 6
        self.alone = True
        name = self.name or "目前的任務"
        text = f"這裡要你動一下手：{way}（{name}，{reason}）" if way else f"{reason}。這裡要你動一下手：{name}"      # 牌子只有三行，解法放前面
        if route and not way:
            text = route + " " + text
        self.handed = True                                     # 這一步不算自己做完的
        try:
            self.run.ask(text, lambda: passed(self.body.look()), minutes=minutes)
        except Stuck as stuck:
            raise Blocked(f"{reason}，等了 {minutes} 分鐘沒有人處理") from stuck
        self.alone = False
        self.walker.reset()
        self.empty = self.arrived = self.asked = 0
        self.since = clock.now()                               # 等玩家的時間不算
        return True

    def _task(self):
        return f"完成目前追蹤的任務「{self.name}」，任務目標是：{self.words or '（畫面左上角）'}"

    def _moved(self, view, before):
        """任務有沒有往前：目標文字變了、進了劇情或戰鬥、拿到東西，或左上角整個不見（做完了）。"""
        if view.fighting or view.more:
            return True
        if view.map is None:
            return view.has(W.GOT, W.BLANK)
        goal = self._tracked(view)[1]
        self.gone_quiet = 0 if goal else self.gone_quiet + 1
        return not self._same_step(goal, before) if goal else bool(before) and self.gone_quiet >= 3

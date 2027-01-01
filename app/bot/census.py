"""讀角色：在角色頁把頭像列從頭點到尾，讀等級、光錐、行跡，需要時再讀遺器。

輸出和三月七匯出的角色面板同一個格式，規劃器不用分是電腦還是手機讀的。
行跡節點的排列參考三月七小助手（GPL-3.0）公開的位置表。
"""
from concurrent.futures import ThreadPoolExecutor
import itertools
import re
import time
from collections import Counter, defaultdict

import numpy as np

from . import clock
from . import words as W
from .body import Stuck
from .grow import PIECE, Grow
from .strip import TABS, Away, Strip, alike, named, on_panel
from .who import Who
from .words import count, fold, near

# 各命途行跡標籤的位置（1920×1080），只拿來比對相對排列
NODES = {
    "毁灭": {"普攻": (985, 629), "战技": (1316, 629), "终结技": (1150, 650), "天赋": (1150, 514)},
    "巡猎": {"普攻": (1003, 591), "战技": (1298, 591), "终结技": (1150, 662), "天赋": (1150, 514)},
    "智识": {"普攻": (1012, 650), "战技": (1290, 650), "终结技": (1150, 650), "天赋": (1151, 488)},
    "同谐": {"普攻": (1012, 608), "战技": (1290, 607), "终结技": (1151, 712), "天赋": (1149, 581)},
    "虚无": {"普攻": (996, 574), "战技": (1308, 574), "终结技": (1151, 560), "天赋": (1151, 434)},
    "存护": {"普攻": (1008, 670), "战技": (1296, 670), "终结技": (1152, 650), "天赋": (1152, 514)},
    "丰饶": {"普攻": (1012, 628), "战技": (1291, 628), "终结技": (1151, 656), "天赋": (1150, 514)},
    "记忆": {"普攻": (1028, 770), "战技": (1308, 770), "终结技": (1168, 809), "天赋": (1384, 631),
           "忆灵技": (1168, 606), "忆灵天赋": (1168, 433)},
    "欢愉": {"普攻": (1008, 392), "战技": (1296, 392), "终结技": (1150, 508), "天赋": (1150, 656), "欢愉技": (1150, 338)},
}
BASIC = ("普攻", "忆灵技", "忆灵天赋")
SLOTS = {"头部": "头部", "手部": "手部", "躯干": "躯干", "脚部": "脚部", "位面球": "位面球", "次元球": "位面球", "连结绳": "连结绳"}
ORDER = ("头部", "手部", "躯干", "脚部", "位面球", "连结绳")
HINTS = dict(zip(ORDER, ("头豆页", "手", "躯驱区身干乾", "脚腳却", "位面次元球", "连结绳缆")))      # 部位的字又小又灰，認對其中一個字就算
STATS = {"生命值": "hp", "攻击力": "atk", "防御力": "def", "速度": "spd", "暴击率": "crit_rate", "暴击伤害": "crit_dmg",
         "效果命中": "effect_hit_rate", "效果抵抗": "effect_res", "效果抗性": "effect_res", "击破特攻": "break_effect",
         "能量恢复效率": "energy_regen", "治疗量加成": "outgoing_healing", "物理属性伤害提高": "physical_dmg",
         "火属性伤害提高": "fire_dmg", "冰属性伤害提高": "ice_dmg", "雷属性伤害提高": "lightning_dmg", "风属性伤害提高": "wind_dmg",
         "量子属性伤害提高": "quantum_dmg", "虚数属性伤害提高": "imaginary_dmg"}
LEVEL = re.compile(r"(\d{1,2})/+(\d{1,2})(?!\d)")
PLUS = re.compile(r"^\+\d{1,2}$")
PLAIN = re.compile(r"(?:等级|lv\.?)(\d{1,2})$")
VALUE = re.compile(r"(\d+(?:\.\d+)?)(?:(%).{0,2})?$")       # 百分比後面可能黏著強化次數的小圓圈
SLOT_X = (59, 136, 212, 288, 364, 441)                     # 手機版「遺器替換」頁上方六個部位，高度 101
PANEL = (919, 118, 1254, 474)                              # 同一頁右邊寫著身上那件的名稱、部位、等級、詞條和套裝的那一塊（靠右算）
RING = ((459, 227), (561, 292), (794, 285), (638, 510), (401, 575), (743, 627))      # 「遺器著裝」頁六件遺器下面「+15」的位置（靠中間算）
HOLES = ((457, 149), (562, 239), (793, 207), (400, 497), (649, 442), (741, 548))     # 同一頁沒有穿的時候，六個「+」的位置
CONE_SLOT = (924, 512, 1250, 614)                          # 「詳情」頁右下的光錐欄：有裝是一張圖，沒裝只有一個「+」
LENT = "借:"                                               # 頭像列裡的「協助」角色（遊戲借給玩家的）記成 借:編號，才不會和自己的搞混
# 一條副詞條最多強化到多少（五星、六次都中、每次都最高），超過的就是認錯了
MOST = {("hp", False): 254, ("atk", False): 127, ("def", False): 127, ("spd", False): 16, ("hp", True): 26, ("atk", True): 26, ("def", True): 33,
        ("crit_rate", True): 20, ("crit_dmg", True): 39, ("effect_hit_rate", True): 26, ("effect_res", True): 26, ("break_effect", True): 39}
STAGES = ((W.TAB_INFO, "等級", "level"), (W.TAB_CONE, "光錐", "cone"), (W.TAB_TRACE, "行跡", "trace"))


def rank_text(view):
    """只收明示解鎖數量的文字，節點動畫、單個星魂說明與材料數量都不算。"""
    ranks = set()
    for t in view.texts:
        x = re.sub(r"\s+","",t.text)
        m = re.fullmatch(r"(?:已解鎖星魂|已解锁星魂|星魂已解鎖|星魂已解锁|星魂)[:：]?([0-6])[/／]6",x)
        if m and t.score >= .9:
            ranks.add(int(m[1]))
    return ranks.pop() if len(ranks)==1 else None


class Census:
    def __init__(self, body, guide):
        self.body, self.run, self.guide = body, body.run, guide
        self.grow, self.who = Grow(body), Who(guide)
        self.strip, self.paused = Strip(body), -1                       # 頭像列；上次看名字時停下來等過幾次
        self.order, self.score = {}, {}                                 # 第幾個頭像是誰、有多確定
        self.wrong, self.checked = defaultdict(set), set()              # 第幾個頭像已經確定不是誰；哪些重新確認過
        self.cones = [(c, {fold(c["tw"]), fold(c["cn"])} - {""}) for c in guide["cones"].values()]
        self.sets = [(r["cn"], {fold(r["tw"]), fold(r["cn"])} - {""}) for r in guide["relics"].values()]
        self.rank_enabled = False
        self.worker = None
        self.heroes, self.lost = {}, []
        self.got = {"level": set(), "cone": set(), "trace": set()}      # 哪些人的哪一頁確定讀到了
        self.page, self.title, self.before = W.TAB_INFO, "等級", {}      # 現在在讀哪個分頁、上一個人讀到什麼
        self.thin = set()                                               # 行跡沒讀全過一次的人
        self.full = set()                                               # 哪幾頁已經從頭到尾讀完
        self.note, self.noted = None, -99.0                             # 每讀一個人就把進度交出去的函式、上次交出去的時間
        self.past, self.kept = {}, set()                                # 上次讀到的 {編號: 面板}；這次詳情頁一模一樣、直接沿用的人
        self.lent = {}                                                  # 遊戲借的「協助」角色：{編號: 名字}，不是自己的，不讀也不養

    # ---- 逐個點頭像 ----

    def each(self, read, only=None, seconds=.35, have=()):
        """把頭像列從頭點到尾，每遇到一位沒看過的就呼叫 read(編號, 名字, 畫面)。only：只要這幾位。have：已經讀過、認出來就好的。
        中途離開角色頁（有人按了返回、跳出別的東西）就重新打開，接著點還沒點過的。"""
        strip, seen = self.strip, set()
        strip.begin()
        # 走過一遍之後就知道誰在第幾個，只要其中幾位的話直接去點，不用再從頭走
        spots = {n for n, cid in self.order.items() if cid in only} if only is not None else None
        if only is not None and not set(only) <= {self.order[n] for n in spots}:
            spots = None
        reached, idle, doubts = (-1, 0), 0, Counter()
        for attempt in range(30):
            busy = False
            try:
                for view in strip.people(seconds, spots):
                    busy = True
                    if not self._one(strip, view, read, only, seen, doubts, have):
                        strip.redo()
                    elif only is not None and only <= seen:
                        return seen
                    busy = False
                self._note(strip, only)
                return seen
            except Away:
                if busy:
                    strip.redo()                     # 讀到一半頁面被關掉，等一下重讀這一位
                self.run.say(f"角色頁被關掉或切走了，重新打開接著讀（已經讀到 {len(seen)} 名）")
                idle = 0 if len(strip.done) > reached[0] or len(seen) > reached[1] else idle + 1
                if idle >= 6:
                    break
                if idle:                             # 上次重來之後一個都沒點到：清單的排列可能變了，重新認
                    strip.forget()
                    for book in (self.order, self.score, self.wrong, self.checked):
                        book.clear()
                    spots = None
                    strip.blind = strip.blind or idle >= 3        # 認頭像一直不成功，換笨一點的辦法：每個位置都點
                reached = len(strip.done), len(seen)
                self.grow.back_to(self.page)
        raise Stuck("角色頁一直被關掉，讀不完。讀的時候先不要碰手機，再試一次" if strip.tall else "角色頁一直被關掉，讀不完")

    def _one(self, strip, view, read, only, seen, doubts, have):
        """點到一個頭像之後：看是誰、沒讀過就讀。這一次不算數（名字沒出來、玩家點了別人）就回傳 False，會再點一次。"""
        cid, name, view, score = self._meet(strip, view)
        key = cid or name
        if key and self._borrowed(view):
            strip.met(name)
            if strip.at is not None:
                self.order[strip.at], self.score[strip.at] = LENT + key, 1
            if key not in self.lent:
                self.lent[key] = self.guide["characters"][cid]["tw"] if cid in self.guide["characters"] else name
                self.run.say(f"{self.lent[key]}是遊戲借你的「協助」角色，不能養也不能換裝備，跳過")
            seen.add(LENT + key)
            return True
        if not key or self._twin(strip, key, score, seen, doubts):
            return False
        strip.met(name)
        self.who.learn(cid, name)
        if (at := strip.at) is not None:
            self.score[at] = max(score, self.score.get(at, 0) if self.order.get(at) == key else 0)
            self.order[at] = key
        if key in seen:
            return True
        if cid is None:
            self.run.keep(view, "認不出來的角色：" + name)
        if (only is None or cid in only) and cid not in have:
            read(cid, name, view)
            if not self._still(strip, key, name):
                self._doubt(key)                     # 讀的時候畫面換成別人了，剛才讀的不算
                return False
            self._tell()
        seen.add(key)
        count = len(seen if only is None else seen & set(only))
        if (only is None or cid in only) and count % 10 == 0:
            self.run.say(f"{self.title}讀到第 {count} 名")
        return True

    def _borrowed(self, view):
        """這一位是不是「協助」角色：頭像左上角有藍底的「協助」兩個字，頁面右上角也沒有「角色攻略」。只有手機版的頁面看過。"""
        at = self.strip.chosen(view)
        if at is None:
            return False
        lay, u = view.layout, view.layout.unit
        tag = view.crop((lay._x("L", 14), at - 40 * u, lay._x("L", 64), at - 20 * u)).astype(np.int16)
        if not tag.size or ((tag[..., 2] > 150) & (tag[..., 2] - tag[..., 0] > 60)).mean() < .25:
            return False
        return near(fold(view.line("R", 1080, 18, 1200, 54)[0]), "角色攻略") < .5

    def _still(self, strip, key, name):
        """讀完再看一眼：還是同一個人嗎。讀到一半名字才換過來、或玩家點了別人，剛才讀的就不能算。"""
        view = self.body.view
        path, now = named(view)
        other, sure = self.who.match(path, now, self.wrong.get(strip.at, ()))
        return strip.steady(view) and (path is None or (other or now) == key or sure < 1 and alike(now, name) >= .5)

    def _doubt(self, key):
        if self.page is TABS[4]:
            self.heroes.get(key,{}).pop("eidolon",None)
        """這個人之前讀的可能是別人的，這一頁要重讀。"""
        for title, words in ((k, w) for w, _, k in STAGES):
            if words is self.page:
                self.got[title].discard(key)

    def _twin(self, strip, key, score, seen, doubts):
        """同一個人不會出現在兩個位置。是的話回傳 True，這個頭像要再點一次。"""
        at, where = strip.at, self.order.items()
        if at is None:
            return False
        twin = next((n for n, cid in where if n != at and cid == key and n in strip.done), None) if key in seen else None
        # 前面幾頁已經知道這個頭像是別人，而且這個名字是另一個頭像的
        other = self.score.get(at, 0) >= .7 and self.order[at] != key and any(n != at and cid == key and self.score[n] >= 1 for n, cid in where)
        if twin is None and not other:
            return False
        doubts[at] += 1                              # 多半是名字還沒換過來就看了，或是玩家點到別人
        if doubts[at] > 2:                           # 點了三次都一樣：有一個認錯了
            past = self.score.get(twin, 0)
            if not other and (score > past or score == past and (twin, key) not in self.checked):
                # 前面那個比較不像，或是一樣像但還沒再確認過：這一個算數，前面那個重新點
                self.run.trace("重認", (twin, strip.names.get(twin), key), "")
                self.checked.add((twin, key))
                if score > past:
                    self.wrong[twin].add(key)
                strip.done.discard(twin)
                self.order.pop(twin)
                self.score.pop(twin, None)
                seen.discard(key)
                self._doubt(key)
                return False
            self.run.trace("認錯", (at, strip.names.get(at), key), "")
            self.wrong[at].add(key)
        return True

    def _note(self, strip, only):
        """讀完一頁，把看到幾個頭像、各是誰記進紀錄檔；有點不到的就說一聲。"""
        def label(n):
            name, cid = strip.names.get(n, ""), self.order.get(n)
            return name if self.score.get(n, 0) >= 1 or cid not in self.guide["characters"] else f"{name}→{self.guide['characters'][cid]['tw']}"
        self.run.facts[self.title] = {"頭像": len(strip.faces), "讀到": [label(n) for n in sorted(strip.done)], "點不到": strip.missed}
        if strip.missed and only is None:
            self.run.say(f"有 {len(strip.missed)} 個頭像點了沒反應：第 " + "、".join(str(n + 1) for n in strip.missed) + " 個")

    def _sight(self, view, wrong, taken):
        """這一眼看到的是誰：(編號, 名字, 有多確定)。詳情頁右邊也有名字，字比較大，所以兩邊都看；說的不一樣就算不確定。"""
        tall, places = self.strip.tall, [named(view)]
        if tall and (self.page is W.TAB_INFO or places[0][0] is None):
            places.insert(0, on_panel(view))
        found = [(*self.who.match(path, name, wrong, taken), name) for path, name in places if name and (path or not tall)]
        if not found:
            return None, "", 0
        cid, score, name = max(found, key=lambda f: f[1])
        if len({f[0] or f[2] for f in found}) > 1:
            return cid, name, min(score, .9)
        # 開拓者顯示的是玩家取的名字，沒有資料可以對；兩個地方讀到的一模一樣就可以放心
        return cid, name, 1 if cid and cid.startswith("80") and len(found) == 2 and found[0][2] == found[1][2] else score

    def _meet(self, strip, view):
        """點了頭像之後看是誰，回傳 (編號, 名字, 畫面, 有多確定)。名字還沒換過來、被東西蓋住、有字對不上，就再多看幾次。"""
        # 名字會慢半拍才換，所以要和點下去之前不一樣才算。之前沒看到名字、或剛剛有人動過，就要連看兩次都一樣
        old = self.who.match(*strip.before)[0] or strip.before[1] if strip.before else None
        calm, held, best, sights = bool(old) and self.paused == self.body.pauses, None, None, 0
        self.paused = self.body.pauses
        wrong, taken = self.wrong.get(strip.at, ()), {self.order.get(n) for n in strip.done if n != strip.at}
        for attempt in range(8):
            cid, name, score = self._sight(view, wrong, taken)
            if name:
                key = cid or name
                if (key != old or attempt >= 5) and (calm or key == held):
                    if not strip.steady(view):
                        return None, "", view, 0                # 玩家點到別人了
                    if best is None or score > best[3]:
                        best = cid, name, view, score
                    sights += 1
                    if score >= 1 or sights >= 4:
                        break
                held = key
            if not strip.here(view):
                raise Away
            view = self.body.look(.3 if calm else .5)
        known, sure = (self.order.get(strip.at) or "").removeprefix(LENT) or None, self.score.get(strip.at, 0)
        if best is None:                                    # 名字一直沒出來。前面幾頁已經知道這個頭像是誰的話就照那個
            return (known, strip.names.get(strip.at, ""), view, 0) if sure >= .7 and known not in wrong and strip.steady(view) else (None, "", view, 0)
        if known not in (None, best[0]) and known not in wrong and best[3] < min(1, sure) \
                and (best[0] is None or max((alike(n, best[1]) for n in self.who.names(known)), default=0) >= .3):
            return known, best[1], best[2], best[3]         # 這次看不清楚，不過前面幾頁已經知道這個頭像是誰
        return best

    # ---- 一頁一頁讀 ----

    def read(self, relics=(), keep=lambda export: None):
        """讀全部角色。relics 是還要細讀遺器的角色編號。回傳三月七的匯出格式。
        每讀完一頁（或中途停下來）都會把目前讀到的交給 keep，才不會白讀。"""
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="roster") as worker:
            self.worker = worker
            try:
                return self._scan(relics,keep)
            finally:
                self.worker = None

    def _scan(self, relics, keep):
        self.grow.open()
        for words, title, key in STAGES:
            if key in self.full:
                continue
            have = set(self.got[key])
            want = None if key == "level" else self._need(key)
            if want is not None and not want:
                self.full.add(key)
                continue
            self.run.say(f"讀角色的{title}" + (f"，只有 {len(want)} 名要看" if want is not None and len(want) < len(self.heroes) else
                                           f"，接著上次讀到的 {len(have)} 名往下讀" if have else ""))
            self._turn(words, title)
            try:
                seen = self.each(getattr(self, "_" + key), only=want, have=have)
                missed = (set(self.heroes) if want is None else want) - seen
                if missed:                          # 這一輪沒點到的人，再走一遍
                    self.run.say(f"有 {len(missed)} 名沒點到，再走一遍")
                    seen |= self.each(getattr(self, "_" + key), only=missed, seconds=.5)
                self.full.add(key)
                self._tell(True)
            finally:
                keep(self.export())
            self.run.say(f"{title}讀完，看到 {len(seen)} 名")
        self._again()
        if self.rank_enabled and self.heroes and self.grow.tab(TABS[4], must=False) is not None:
            self.page, self.title = TABS[4], "星魂"
            self.each(self._rank, only=set(self.heroes))
            missing = sum("eidolon" not in h for h in self.heroes.values())
            if missing:
                self.run.say(f"{missing} 名星魂未顯示穩定數字，請在 HoYoLAB 核對")
        self.run.say(f"讀到 {len(self.got['level'])} 名角色" + ("（" + "、".join(self.lent.values()) + "是遊戲借的協助角色，不算）" if self.lent else ""))
        keep(self.export())
        if relics:
            self.relics(relics)
        self.grow.respond.home()
        return self.export(True)

    # ---- 不用看的就不看 ----

    def remember(self, characters):
        """上次完整讀到的面板。詳情頁的等級、數值、有沒有光錐都和上次一樣的人，光錐和遺器一定沒換過，直接沿用。"""
        ids = {(c["cn"], c["path"]): cid for cid, c in self.guide["characters"].items()}
        self.past = {cid: c for c in characters if c.get("stats") and (cid := ids.get((c.get("name"), c.get("path"))))}

    def _same_as_before(self, cid, hero):
        past = self.past.get(cid)
        stats = hero.get("stats") or [None]
        return (bool(past) and not past.get("unread") and None not in stats and hero.get("coned") is not None
                and all(past.get(k) == hero.get(k) for k in ("level", "max_level", "stats", "coned")))

    def _need(self, key):
        """這一頁還有誰要看。其他人的答案已經知道了，順便填好。"""
        want = set()
        for cid, hero in self.heroes.items():
            if cid in self.got[key] or cid not in self.got["level"]:
                want |= {cid} - self.got[key]
                continue
            known = self._known(key, hero, self.past.get(cid) if cid in self.kept else None)
            if known is None:
                want.add(cid)
            else:
                hero["light_cone" if key == "cone" else "skills"] = known[0]
                self.got[key].add(cid)
        return want

    @staticmethod
    def _known(key, hero, past):
        """不用去看就知道的：(答案,)；要看才知道是 None。"""
        if key == "cone":
            return (None,) if hero.get("coned") is False else (past["light_cone"],) if past and past.get("light_cone") else None
        kinds = NODES[hero["path"]]
        if hero["max_level"] <= 20 and hero.get("stats"):          # 還沒突破過，行跡一定都是 1 級
            return ([{"type": kind, "level": 1, "max_level": 6 if kind in BASIC else 10} for kind in kinds],)
        skills = past and past.get("skills") or []
        full = len(skills) >= len(kinds) and all(s["level"] >= (6 if s["type"] in BASIC else 10) for s in skills)
        return (skills,) if full else None                         # 技能升級不會反映在數值上，所以只有全滿的才能沿用

    # ---- App 中途被關掉也接得下去 ----

    def _tell(self, now=False):
        """把目前讀到的交出去存起來，最多兩秒一次。"""
        if self.note and (now or clock.now() - self.noted > 2):
            self.noted = clock.now()
            self.note({"heroes": self.heroes, "lost": self.lost, "got": {k: sorted(v) for k, v in self.got.items()}, "full": sorted(self.full)})

    def restore(self, past):
        """接著上次被關掉的地方：讀過的人不用重讀。"""
        self.heroes = {cid: hero for cid, hero in past["heroes"].items() if cid in self.guide["characters"]}
        self.lost = list(past["lost"])
        self.got = {key: {cid for cid in past["got"].get(key, ()) if cid in self.heroes} for key in self.got}
        self.full = set(past["full"])
        for cid, hero in self.heroes.items():
            self.who.learn(cid, hero["seen"])

    def _turn(self, words, title=""):
        """換到一個分頁。"""
        self.page, self.title, self.before = words, title or self.title, {}
        self.run.keep(self.grow.tab(words), "角色頁：" + (title or words.labels[0]))

    def _again(self):
        """有人某一頁沒讀到（剛好在換畫面、或認錯字）：只補讀那幾位那一頁。"""
        for words, title, key in STAGES:
            missing = {cid for cid in self.heroes if cid not in self.got[key]}
            if missing and len(missing) <= max(6, len(self.heroes) * .4):
                self.run.say(f"補讀 {len(missing)} 名的{title}")
                self._turn(words, title)
                self.each(getattr(self, "_" + key), only=missing, seconds=.6)

    def reread(self, cids, relics=()):
        """只讀指定的幾位，回傳他們的面板。"""
        self.grow.open()
        for words, title, key in STAGES:
            self._turn(words, title)
            self.each(getattr(self, "_" + key), only=set(cids))
        if relics:
            self.relics(relics)
        self.grow.respond.home()
        return self.export(True)["characters"]

    def more(self, cids):
        """剛讀完，接著細讀這幾位的遺器。頭像列已經認得了，直接去點。"""
        self.grow.open()
        self.relics(cids)
        self.grow.respond.home()

    def export(self, done=False):
        """done：從頭到尾讀完了。連等級都沒讀到的人不放進來，光錐、行跡沒讀到的會寫在 unread。"""
        people, lost = [], list(self.lost)
        for cid, hero in self.heroes.items():
            if cid not in self.got["level"]:
                lost.append(hero["seen"])
                continue
            unread = [key for key in ("cone", "trace") if cid not in self.got[key]]
            people.append({**hero, "unread": unread} if unread else hero)
        return {"source": "phone", "exported_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "complete": done and not lost, "done": done,
                "failed": [{"name": n} for n in lost], "characters": people}

    def _hero(self, cid, name):
        if cid is None:
            if name not in self.lost:
                self.lost.append(name)
            return None
        c = self.guide["characters"][cid]
        return self.heroes.setdefault(cid, {
            "name": c["cn"], "path": c["path"], "is_trailblazer": cid.startswith("80"), "seen": name, "partial": True,
            "level": 1, "max_level": 20, "light_cone": None, "skills": [], "relics": None})

    @staticmethod
    def _find_level(view, texts):
        """「等級 70/80」或「等級 70」→ (70, 80)。"""
        # 等級是亮的大字、上限是灰的小字，有時會被切成兩段，所以同一行的先接起來
        lines = [fold(t.text) for t in texts]
        lines += ["".join(fold(o.text) for o in sorted(texts, key=lambda o: o.x1) if abs(o.y - t.y) < t.h * .5 and -1 <= o.x1 - t.x1 < t.h * 6)
                  for t in texts if "级" in fold(t.text)]
        for line in lines:
            hit = LEVEL.search(line)
            if hit:
                # 上限是灰色的，最後的 0 有時讀不到；上限一定是 10 的倍數
                level, top = int(hit.group(1)), int(hit.group(2))
                top = top * 10 if top < 10 else top
                if top % 10 == 0 and 20 <= top <= 90 and 1 <= level <= top:
                    return level, top
        for line in lines:
            hit = PLAIN.search(line)
            if hit and 1 <= int(hit.group(1)) <= 90:
                level = int(hit.group(1))
                return level, max(20, -(-level // 10) * 10)
        return None

    def _right(self, view):
        return view.read((view.w * .55, view.h * .08, view.w, view.h * .95))

    def _rank(self, cid, name, view):
        rank = rank_text(view)
        if rank is not None and rank == rank_text(self.body.look(.35)):
            self.heroes[cid]["eidolon"] = rank

    def _level(self, cid, name, view):
        hero = self._hero(cid, name)
        if hero is None:
            return
        found = None
        for attempt in range(4):
            # 僅預讀這一幀，不在背景操作裝置。身分未通過的結果直接丟棄。
            pending = self.worker.submit(self._quick_level,view) if self.worker and view.layout.name=="touch" else None
            other, sure = self.who.match(*on_panel(view), self.wrong.get(self.strip.at, ()))       # 已經知道這個位置不是誰的，看到那個名字也不算
            if other in (None, cid) or sure < 1:             # 右邊也換成這個人了才讀，免得記成上一位的；一直沒換過來就等一下再補讀
                found = (pending.result() if pending else self._quick_level(view)) or self._find_level(view, self._right(view))
                if found:
                    break
            if pending:
                pending.cancel()
            view = self.body.look(.35)
        if found:
            hero["level"], hero["max_level"] = found
            self.got["level"].add(cid)
            self._numbers(hero, view)
            if self._same_as_before(cid, hero):
                self.kept.add(cid)
            else:
                self.kept.discard(cid)
        else:
            self.run.keep(view, "讀不到等級：" + name, again=True)

    @staticmethod
    def _quick_level(view):
        """等級寫在固定的位置（光錐頁也是同一個地方），直接認那一行。"""
        if view.layout.name != "touch":
            return None
        text, score = view.line("R", 921, 183, 1040, 212, tight=False)
        hit = LEVEL.search(fold(text)) if score > .6 else None
        if not hit:
            return None
        level, top = int(hit.group(1)), int(hit.group(2))
        return (level, top) if top % 10 == 0 and 20 <= top <= 90 and 1 <= level <= top else None

    @staticmethod
    def _numbers(hero, view):
        """詳情頁右邊的六個數值和光錐欄：下次拿來看這個人有沒有變，也看得出有沒有裝光錐、有沒有穿遺器。"""
        if view.layout.name != "touch":
            return
        stats = []
        for row in range(6):
            text, sure = view.line("R", 1130, 279 + 30 * row, 1250, 306 + 30 * row, right=True)
            hit = re.fullmatch(r"(\d{1,5}(?:\.\d)?)(%?)", fold(text).strip(".-:+/")) if sure >= .75 else None      # 真畫面最低是 .84
            stats.append(float(hit.group(1)) if hit else None)
        x1, y1, x2, y2 = CONE_SLOT
        lay, u = view.layout, view.layout.unit
        rough = float(view.crop((lay._x("R", x1), y1 * u, lay._x("R", x2), y2 * u)).astype(np.float32).std())
        hero["stats"], hero["coned"] = stats, True if rough > 48 else False if rough < 34 else None
        # 1 級的基本生命不到 200、攻擊不到 110，穿了任何一件遺器都會超過；雙暴是預設的 5%、50% 也代表沒有加成
        if hero["max_level"] <= 20 and hero["coned"] is False and None not in stats and stats[0] < 200 and stats[1] < 110 and stats[4:] == [5.0, 50.0] and hero["level"] <= 5:
            hero["relics"] = {"pieces": []}

    def _settle(self, key, view, read):
        """讀一頁；和上一個人一模一樣的話，可能是畫面還沒換過來，再看一次。讀不到回傳 None。"""
        found = None
        for attempt in range(4):
            found = read(view)
            if found is not None and (found != self.before.get(key) or attempt):
                break
            view = self.body.look(.4)
        if found is not None:
            self.before[key] = found
        return found, view

    def _find_cone(self, view):
        """光錐頁 → (光錐, 等級, 上限)；沒裝是空的；讀不到是 None。"""
        if view.layout.name == "touch":                            # 名稱和等級都在固定的位置
            name, level = fold(view.line("R", 923, 80, 1206, 121)[0]), self._quick_level(view)
            if len(name) >= 2 and (W.NO_CONE.match(name) or name in ("未装备", "未装備")):
                return ()
            best = max(((near(name, n), len(n), c["cn"]) for c, names in self.cones for n in names), key=lambda item: item[:2], default=(0, 0, None))
            if best[0] >= .8 and level:
                return best[2], *level
        texts = self._right(view)
        if any(W.NO_CONE.match(fold(t.text)) for t in view.texts):
            return ()
        best = max(((near(fold(t.text), n), len(n), c["cn"]) for t in texts if t.y < view.h * .6 for c, names in self.cones for n in names),
                   key=lambda item: item[:2], default=(0, 0, None))
        if best[0] < .72:
            return None
        return (best[2], *(self._find_level(view, texts) or (1, 20)))

    def _cone(self, cid, name, view):
        hero = self._hero(cid, name)
        if hero is None:
            return
        found, view = self._settle("cone", view, self._find_cone)
        if found is None:
            self.run.keep(view, "認不出光錐：" + name, again=True)
            return
        self.got["cone"].add(cid)
        hero["light_cone"] = None
        if found:
            cone = next(c for c, _ in self.cones if c["cn"] == found[0])
            hero["light_cone"] = {"name": cone["cn"], "path": cone["path"], "rarity": cone["rarity"], "level": found[1], "max_level": found[2]}

    def _nodes(self, view, zoom=False):
        """行跡頁上所有「6/10」這種標籤：[(x, y, 等級, 上限)]。zoom：分成左右兩半放大再讀一次。"""
        w, h = view.w, view.h
        texts = list(view.read((w * .2, h * .1, w * .8, h * .95)))
        if zoom:
            for x1, x2 in ((.22, .53), (.47, .78)):
                texts += self.body.reader.read(view.image, (w * x1, h * .1, w * x2, h * .95), shrink=1.6)
        nodes = []
        for t in texts:
            hit = count(t.text)
            if hit and not any(abs(t.x - x) < 22 * view.layout.unit and abs(t.y - y) < 22 * view.layout.unit for x, y, *_ in nodes):
                nodes.append((t.x, t.y, *hit))
        return nodes

    def _trace(self, cid, name, view):
        hero = self._hero(cid, name)
        if hero is None:
            return
        want, best = len(NODES[hero["path"]]), []
        for attempt in range(4):
            nodes = self._nodes(view, zoom=attempt > 0)
            levels = sorted(n[2:] for n in nodes)
            best = nodes if len(nodes) > len(best) or len(nodes) == len(best) and attempt == 1 else best
            # 和上一個人一模一樣的話，可能是畫面還沒換過來，再看一次
            if len(nodes) >= want and (levels != self.before.get("trace") or attempt):
                break
            view = self.body.look(.35)
        self.before["trace"] = sorted(n[2:] for n in best)
        if len(best) >= want or len(best) >= 4 and cid in self.thin:         # 重讀還是只有這些，就用這些
            self.got["trace"].add(cid)
        else:
            self.thin.add(cid)
            self.run.keep(view, "行跡沒讀全：" + name, again=True)
        hero["skills"] = self.assign(hero["path"], best) or hero["skills"]

    @staticmethod
    def assign(path, nodes):
        """依排列把「6/10」這些標籤對應到普攻、戰技、終結技、天賦。"""
        table = NODES[path]
        kinds = list(table)
        low, high = [n for n in nodes if n[3] <= 7], [n for n in nodes if n[3] > 7]
        want_low, want_high = [k for k in kinds if k in BASIC], [k for k in kinds if k not in BASIC]
        low, high = low[:len(want_low)], high[:len(want_high)]
        if not low and not high:
            return []
        points = low + high
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        best = None
        for a in itertools.permutations(want_low, len(low)):
            for b in itertools.permutations(want_high, len(high)):
                names = a + b
                tx, ty = [table[k][0] for k in names], [table[k][1] for k in names]
                span = lambda v: max(v) - min(v)
                scale = max(span(xs), span(ys), 1) / max(span(tx), span(ty), 1)
                cx, cy = sum(xs) / len(xs), sum(ys) / len(ys)
                mx, my = sum(tx) / len(tx), sum(ty) / len(ty)
                cost = sum(((x - cx) - (kx - mx) * scale) ** 2 + ((y - cy) - (ky - my) * scale) ** 2
                           for x, y, kx, ky in zip(xs, ys, tx, ty))
                if best is None or cost < best[0]:
                    best = (cost, names)
        return [{"type": kind, "level": p[2], "max_level": p[3]} for kind, p in zip(best[1], points)]

    # ---- 遺器 ----

    def relics(self, cids):
        """細讀指定角色的遺器：一件一件點開看主詞條與副詞條。讀不到的保留原樣。"""
        for cid in self.kept & set(cids):                          # 和上次一模一樣的人，遺器也一樣
            if self.heroes[cid]["relics"] is None:
                self.heroes[cid]["relics"] = self.past[cid].get("relics")
        want = {cid for cid in cids if cid in self.heroes and self.heroes[cid]["relics"] is None}      # 接著跑的時候，讀過的不用重讀
        if not want:
            return
        self.run.say(f"接著細讀隊伍會用到的 {len(want)} 名的遺器，其他人這一步不用讀" if len(want) < len(self.heroes) else
                     "接著細讀每個人的遺器，這一步最久；中途停下來，讀到的也會存起來")
        self.grow._back_to_tabs()
        self._turn(W.TAB_RELIC, "遺器")
        self.each(self._pieces, only=want, seconds=.6)
        missed = {cid for cid in want if self.heroes[cid]["relics"] is None}
        if missed:
            self.run.say(f"有 {len(missed)} 名的遺器沒讀到，再讀一次")
            self.each(self._pieces, only=missed, seconds=.8)

    def _pieces(self, cid, name, view):
        hero, u, body = self.heroes.get(cid), view.layout.unit, self.body
        if hero is None:
            return
        if view.layout.name == "touch":
            self._slots(hero, name, view)
            return
        spots = [t for t in view.texts if view.w * .2 < t.x < view.w * .76 and t.y > 90 * u and PIECE.match(fold(t.text))]
        pieces = {}
        for number, spot in enumerate(spots[:6]):
            body.tap(spot, dy=-34 * u)
            body.sleep(.7)
            detail = body.look()
            piece = self.piece(detail)
            if piece is None:
                body.sleep(.5)
                piece = self.piece(body.look())
            if piece:
                pieces[piece["slot"]] = piece
            if not self.grow._tab(body.view, W.TAB_RELIC):
                self.grow._back_to_tabs()
                self.grow.tab(W.TAB_RELIC)
        if pieces or not spots:
            hero["relics"] = {"pieces": list(pieces.values())}

    @staticmethod
    def _stat(label):
        """詞條名稱。「擊」常被認成「擎」「撃」，所以挑最像的，差距夠大才算。"""
        if label in STATS:
            return label
        ranks = sorted(((near(label, k), k) for k in STATS if abs(len(label) - len(k)) <= 1 and len(label) >= 2), reverse=True)
        if not ranks or ranks[0][0] < .6 or len(ranks) > 1 and ranks[0][0] - ranks[1][0] < .12 and STATS[ranks[0][1]] != STATS[ranks[1][1]]:
            return None
        return ranks[0][1]

    @staticmethod
    def _title(view):
        """左上角的頁名：角色詳情、角色光錐、角色行跡、遺器著裝、遺器替換。"""
        return fold(view.line("L", 84, 14, 200, 37)[0])

    @staticmethod
    def _worn(view):
        """「遺器著裝」頁上有沒有穿遺器：圖下面有「+15」就是有；六格都是「+」就是沒有；還看不出來是 None。"""
        lay, u, bare = view.layout, view.layout.unit, 0
        for x, y in RING:
            if re.search(r"\+\d{1,2}$", fold(view.line("C", x - 48, y - 15, x + 54, y + 15, tight=False)[0])):
                return True
        for x, y in HOLES:
            part = view.crop((lay._x("C", x) - 16 * u, (y - 16) * u, lay._x("C", x) + 16 * u, (y + 16) * u)).min(2).astype(int)
            if min(part.shape) < 20:
                continue
            m, n, arm = part.shape[0] // 2, part.shape[1] // 2, int(8 * u)
            cross = np.concatenate((part[m - arm:m + arm, n - 1:n + 2].max(1), part[m - 1:m + 2, n - arm:n + arm].max(0)))
            corner = np.concatenate([part[i, j].ravel() for i in (slice(0, 8), slice(-8, None)) for j in (slice(0, 8), slice(-8, None))])
            bare += np.median(cross) > 170 and np.median(corner) < 110
        return False if bare >= 5 or any("无生效" in fold(t.text) for t in (view.read((lay._x("R", 916), 500 * u, lay._x("R", 1254), 570 * u)) if bare >= 3 else ())) else None

    def _slots(self, hero, name, view):
        """手機版：按「替換」進遺器替換頁，上面六個部位一個一個點，右邊就是身上那件的詳細詞條。
        拍完一張就先點下一個部位，等換頁動畫的時候才認上一張的字，這樣兩邊都不用等。"""
        body, lay, u = self.body, view.layout, view.layout.unit
        for attempt in range(4):
            worn = self._worn(view)
            if worn is not None:
                break
            view = body.look(.35)
        if worn is None:                                           # 位置和記得的不一樣：整頁找一次「+15」
            worn = any(view.w * .2 < t.x < view.w * .76 and t.y > 90 * u and PLUS.match(fold(t.text)) for t in view.texts)
        if not worn:
            hero["relics"] = {"pieces": []}
            return
        quick = W.CHANGE.match(fold(view.line("R", 1100, 648, 1240, 684)[0]))
        door = (lay._x("R", 1170), 665 * u) if quick else body.button(view, W.CHANGE, .8)
        if not door:
            self.run.keep(view, "遺器頁沒有替換鈕：" + name)
            return
        body.tap(door)
        view = body.until(lambda v: v if "替换" in self._title(v) else None, 5, .2)
        if not view:
            return
        body.sleep(.25)
        pieces, todo, at = {}, list(range(6)), 0                   # 進來的時候停在第一個部位
        for attempt in range(3):
            shot = None
            for number in todo:
                if number != at:
                    body.tap((lay._x("L", SLOT_X[number]), 101 * u))
                    at = number
                ready = clock.now() + (.5 if attempt == 0 else .8)
                if shot:
                    self._take(pieces, *shot, attempt == 2)
                body.sleep(max(.05, ready - clock.now()))
                shot = number, body.look()
            self._take(pieces, *shot, attempt == 2)
            todo = [number for number in todo if number not in pieces]
            if not todo:
                break
        for number in todo:
            self.run.keep(body.view, f"認不全的遺器：{name}的{ORDER[number]}", again=True)
        self.run.keep(body.view, "遺器替換頁")
        hero["relics"] = {"pieces": [p for _, p in sorted(pieces.items()) if p]}
        self._leave()

    @staticmethod
    def _sound(piece):
        """詞條合不合理：數值沒有超過上限；+12 以上一定有四條副詞條。"""
        return all(0 < s["value"] <= MOST.get((s["stat"], s["percent"]), 99) * 1.02 for s in piece["sub_stats"]) and (piece["level"] < 12 or len(piece["sub_stats"]) == 4)

    def _take(self, pieces, number, view, last=False):
        """從替換頁的一張畫面讀出這個部位身上那件，記進 pieces；空的記 None，還沒換過來或認不全的不記，等一下重拍。last：最後一次，不合理的詞條拿掉就好。"""
        title = self._title(view)
        if "替换" not in title and near(title, "遗器替换") < .7:
            raise Away                                             # 不在替換頁了，再點下去會點到別的東西
        button = fold(view.line("R", 924, 648, 1078, 684)[0])
        if W.TAKE_OFF.match(button):                               # 有「卸下」才是身上穿的那件
            piece = self.piece(view)
            # 部位要對得上，才不是上一張還沒換過來；部位看不清楚的話，詞條和其他件都不一樣也可以
            if piece and (piece["slot"] == ORDER[number] or piece["slot"] is None
                          and all(p is None or {**p, "slot": None} != piece for p in pieces.values())) and (last or self._sound(piece)):
                subs = [s for s in piece["sub_stats"] if s["value"] <= MOST.get((s["stat"], s["percent"]), 99) * 1.02]
                pieces[number] = {**piece, "slot": ORDER[number], "sub_stats": subs}
        elif len(button) >= 2:
            pieces[number] = None

    def _leave(self):
        """從替換頁回到角色頁。一定要看到還停在替換頁才再按一次，多按會把整個角色頁關掉。"""
        body = self.body
        for _ in range(3):
            body.tap("close")
            end = clock.now() + 2.2
            while clock.now() < end:
                title = self._title(body.look(.2))
                if "替换" not in title and ("遗器" in title or near(title, "遗器着装") >= .7):
                    return
            if "替换" not in title:
                break
        self.grow._back_to_tabs()
        self.grow.tab(W.TAB_RELIC)

    def _quick_piece(self, view):
        """手機版替換頁的說明每一行都在固定的高度，一行一行直接認。副詞條後面的小圓圈是強化次數，不能一起認進去（84② 會變成 840）。
        有任何一樣對不上就回傳 None，改用整塊找字的方法。"""
        line = lambda *box, **how: fold(view.line("R", *box, **how)[0])
        label = line(918, 165, 990, 187, tight=False)
        hits = [slot for slot, marks in HINTS.items() if any(c in label for c in marks)]
        level = re.fullmatch(r"[+4]?(\d{1,2})", line(921, 188, 1010, 216))             # 換部位時有一圈光掃過去，「+」會像「4」
        main, value = self._stat(line(958, 229, 1150, 258, tight=False)), VALUE.match(line(1150, 229, 1250, 258, tight=False).strip(".-:"))
        kind = re.sub(r"\(?\d\)?$", "", line(921, 443, 1210, 473, tight=False))
        best = max(((near(kind, n), cn) for cn, names in self.sets for n in names), default=(0, None)) if len(kind) >= 3 else (0, None)
        if not level or int(level.group(1)) > 15 or not main or not value or best[0] < .75:
            return None
        row = lambda key, hit: {"stat": STATS[key], "value": float(hit.group(1)), "percent": hit.group(2) == "%" or STATS[key] not in ("hp", "atk", "def", "spd")}
        subs = []
        for y in (279, 311, 343, 375):
            label = line(958, y - 14, 1140, y + 14)
            if len(label) < 2:
                break                                              # 等級低的遺器副詞條比較少
            key, hit = self._stat(label), VALUE.match(line(1130, y - 14, 1227, y + 14, right=True).strip(".-:"))
            if not key or not hit:
                return None
            subs.append(row(key, hit))
        return {"slot": hits[0] if len(hits) == 1 else None, "set": best[1], "level": int(level.group(1)), "main_stat": row(main, value), "sub_stats": subs}

    def piece(self, view):
        """把遺器說明整理成一件：部位、套裝、等級、主詞條、副詞條。認不全就回傳 None。"""
        lay, u = view.layout, view.layout.unit
        if lay.name == "touch" and (quick := self._quick_piece(view)):
            return quick
        if lay.name == "touch":                                    # 只讀寫詞條的那一塊，整頁讀要好幾秒
            x1, y1, x2, y2 = PANEL
            texts = view.read((lay._x("R", x1), y1 * u, lay._x("R", x2), y2 * u))
        else:
            texts = [t for t in view.texts if t.x > view.w * .5]
        folded = [(t, fold(t.text)) for t in texts]
        slot = next((SLOTS[k] for _, f in folded for k in SLOTS if k in f and len(f) <= len(k) + 2), None)
        best = max(((near(re.sub(r"\(?\d\)?$", "", f), n), cn) for _, f in folded if len(f) >= 4 for cn, names in self.sets for n in names), default=(0, None))
        level = next((int(m.group(1)) for _, f in folded if (m := re.match(r"^\+(\d{1,2})$", f)) and int(m.group(1)) <= 15), None)
        rows = []
        for t, f in folded:
            joined = re.match(r"^\D*?([㐀-鿿]{2,8})(\d+(?:\.\d+)?)(?:(%).{0,2})?$", f)
            label, value = (joined.group(1), (joined.group(2), joined.group(3))) if joined else (f, None)
            key = self._stat(label)
            if key is None:
                continue
            if value is None:
                side = [(o.x - t.x, VALUE.match(g)) for o, g in folded if abs(o.y - t.y) < 14 * u and o.x > t.x and VALUE.match(g)]
                if not side:
                    continue
                value = min(side, key=lambda item: item[0])[1].groups()
            rows.append((t.y, {"stat": STATS[key], "value": float(value[0]), "percent": value[1] == "%" or STATS[key] not in ("hp", "atk", "def", "spd")}))
        rows = [r for _, r in sorted(rows, key=lambda item: item[0])]
        if best[0] < .7 or not rows or level is None or slot is None:
            return None
        return {"slot": slot, "set": best[1], "level": level, "main_stat": rows[0], "sub_stats": rows[1:5]}

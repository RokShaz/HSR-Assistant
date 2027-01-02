"""把各種玩法串起來，手機版和電腦版都用它：進遊戲、讀角色、強化、日常、主線支線。"""
import re

import time

from . import clock
from . import words as W
from .ai import Helper
from .body import Body, PlayerDecision, Stuck
from .census import Census
from .chores import Chores
from .claims import Claims
from .event_steps import excluded
from .explore import Treasure
from .focus import JADE, PASS, Timed
from .grow import Grow
from .guidemap import GuideMap
from .ledger import Ledger
from .patrol import Patrol
from .play import MINUTES, Play, load_tips
from .quest import Quests
from .respond import Responder
from .trail import Guide
from .weekly import TITLE as WAR_TITLE, Weekly
from .who import Who, bare
from .words import fold, near

TITLE = {"main": "主線", "side": "支線"}
WAR = fold(WAR_TITLE)


def download_progress(view):
    """只認遊戲啟動時的已下載量，瞬時速度變化不代表進度。"""
    text = "".join(t.text for t in view.texts).replace(" ", "").upper()
    if not any(label in text for label in ("檔案下載中", "文件下载中", "資源下載中", "资源下载中")):
        return None
    match = re.search(r"(\d+(?:\.\d+)?)MB[/／](\d+(?:\.\d+)?)MB", text)
    if match:
        done, total = map(float, match.groups())
        if 0 <= done <= total and total > 0:
            return done, total


class Pilot:
    def __init__(self, hands, reader, run, settings, guide, ledger=None, data=None):
        self.hands, self.run, self.settings, self.guide = hands, run, settings, guide
        self.body = Body(hands, reader, run)
        ai = settings.get("ai") or {}
        self.helper = Helper(ai.get("key"), ai.get("model"), ai.get("url"), on=ai.get("on"), limit=ai.get("limit") or 400)
        if getattr(self.helper, "lumine", False) is True and self.helper.ready and self.helper.test():
            self.helper.on = False
            run.say("Lumine 2 未就緒，這輪沿用本機流程，下次任務再連線")
        if settings.get("role_advice") and self.helper.lumine is True:
            from .hoyolab import hint
            self.helper.roster_hint = hint(settings["role_advice"])
        self.respond = Responder(self.body)
        self.chores = Chores(self.body)
        self.drilled = 0          # 主線打輸後已經補強過幾次
        self.ledger, self.data = ledger or Ledger(), data
        from .reference import Reference
        self.body.reference = Reference(self.ledger, self.run)
        self.sheets = None
        self.modes = {}           # 支線會要你打一場的高難玩法：{名稱: 去打一場}，隊伍在外面規劃，所以由外面放進來

    def maps(self):
        """官方互動地圖的資料：寶箱和任務共用同一份，下載過的就不用再下載。"""
        if self.sheets is None and self.ledger.path:
            self.sheets = GuideMap(self.ledger.path.parent / "maps", self.run.say, picture=getattr(self.hands, "picture", None))
        return self.sheets

    def quests(self):
        quests = Quests(self.body, self.helper, (self.settings.get("story") or {}).get("skip", True), self._drill)
        if self.maps():
            quests.guide = Guide(quests, self.maps(), self.ledger["treasure"])
        from .experience import Experience
        quests.memory = Experience(self.ledger, getattr(self.hands, "kind", "unknown"))
        quests.memo, quests.save = self.ledger["stuck"], self.ledger.save
        quests.games = {fold(name): play for name, play in self.modes.items()}
        if self._wars_on:                          # 支線「真珠的委託」會要你去打一場貨幣戰爭
            quests.games[WAR] = lambda: Weekly(self.chores, self._play()).visit(self.jade["war_minutes"])
        return quests

    # ---- 進遊戲 ----

    def enter(self, minutes=8):
        """把遊戲叫到最前面，一路點到大世界。登入與更新這種要玩家決定的就停下來等。"""
        body, hands = self.body, self.hands
        if not hands.front() and not hands.launch():
            raise Stuck("叫不出遊戲，先自己打開星穹鐵道再開始")
        end, strange = clock.now() + minutes * 60, None
        last, changed = None, clock.now()
        download_start = None
        report_at = 0
        while clock.now() < end:
            view = body.look()
            if view.has(W.METERED):
                self._please("遊戲要用行動網路下載東西，請你決定要不要下載", view)
                end = clock.now() + 20 * 60
                continue
            progress = download_progress(view)
            if progress and not view.has(W.TERMS, W.RETRY, W.CONFIRM, W.CANCEL):
                now = clock.now()
                if download_start is None:
                    download_start = now
                done, total = progress
                new_part = last is None or total != last[1]
                if new_part or done > last[0]:
                    last, changed = progress, now
                if now - changed >= 180:
                    raise Stuck(f"遊戲資源下載停滯，180 秒未見進展（{last[0]:.2f}/{total:.2f} MB），請檢查連線")
                if now - download_start >= 8 * 3600:
                    raise Stuck(f"遊戲資源下載等候已達 8 小時（{done:.2f}/{total:.2f} MB），請檢查進度")
                if new_part or now >= report_at:
                    self.run.say(f"遊戲資源下載中，{done:.2f}/{total:.2f} MB（{done / total:.1%}），等待下載完成")
                    report_at = now + 600
                strange, end = None, now + minutes * 60
                body.sleep(5)
                continue
            kind = self.respond.step(view)
            if kind is None:
                return view
            if kind == "terms":
                self._please("遊戲跳出條款，請你看過再決定要不要同意", view)
                end = clock.now() + minutes * 60
            elif kind == "page":
                body.back(view)
                body.sleep(1)
            elif kind == "unknown":
                strange = strange or clock.now()
                body.sleep(1.5)
                if clock.now() - strange > 75:
                    self._please("遊戲停在登入、更新或不認得的畫面，請你處理一下，進到大世界就會接著跑", view)
                    strange, end = None, clock.now() + minutes * 60
                continue
            else:
                body.sleep(.6)
            strange = None
        raise Stuck("等了很久還沒進到大世界，先自己進遊戲再開始")

    def _please(self, text, view):
        def back():
            now = self.body.look()
            return now.map is not None or now.fighting or now.more
        self.run.ask(text, back)

    # ---- 角色 ----

    def census(self, relics=(), keep=lambda export: None, note=None, past=None, known=()):
        """讀全部角色。每讀完一頁、或中途停下來，都會先把讀到的交給 keep。
        note：每讀一個人就把進度交給它存起來；past：上次跑到一半 App 被關掉時存的進度，接著讀；known：上次完整讀到的，沒變的人直接沿用。"""
        self.counted = Census(self.body, self.guide)
        self.counted.rank_enabled = bool((self.settings.get("read") or {}).get("eidolon"))
        self.counted.note = note
        self.counted.remember(known)
        if past:
            self.counted.restore(past)
        return self.counted.read(relics, keep)

    def relics(self, cids, keep):
        """剛讀完全部角色之後，接著細讀這幾位的遺器。中途停下來也會把讀到的交給 keep。"""
        try:
            self.counted.more(cids)
        finally:
            keep(self.counted.export(True))

    def refresh(self, export, cids, relics=()):
        """只重讀幾位角色（強化過之後用），其他沿用上次的資料。"""
        census = Census(self.body, self.guide)
        fresh = census.reread(set(cids), relics)
        known = {c["name"] + c["path"]: c for c in (export or {}).get("characters", ())}
        for c in fresh:
            old = known.pop(c["name"] + c["path"], {})
            if c.get("relics") is None:
                c["relics"] = old.get("relics")
            missing = []                                        # 這次沒讀到的沿用上次；「沒裝光錐」是讀到了，不能拿上次的蓋過去
            for key in c.pop("unread", ()):
                field = {"cone": "light_cone", "trace": "skills"}[key]
                if field in old and key not in (old.get("unread") or ()):
                    c[field] = old[field]
                else:
                    missing.append(key)
            if missing:
                c["unread"] = missing
        rest = list(known.values())
        return {**(export or {}), **{k: v for k, v in census.export().items() if k != "characters"},
                "exported_at": (export or {}).get("exported_at"), "complete": (export or {}).get("complete", False),
                "done": (export or {}).get("done", True),
                "failed": (export or {}).get("failed", []), "characters": rest + fresh}

    def grow(self, queue):
        return Grow(self.body, self.helper, self.settings.get("grow"), Who(self.guide)).play(queue)

    # ---- 主線支線 ----

    def quest(self, kind, minutes=0):
        self.drilled = 0
        quests = self.quests()
        try:
            return quests.play(kind, minutes)
        finally:
            score = self.run.score()                           # 自己操作的時間佔多少、每一類步驟自己做完幾個
            if isinstance(score, str) and score:
                self.run.say(score)

    # ---- 星瓊 ----

    @property
    def jade(self):
        return {"event_minutes": 120, "chest_minutes": 60, "fight_minutes": 60, "war_minutes": 90, "long": False, "deep": True, "skip": [], **(self.settings.get("jade") or {})}

    def _play(self):
        quests = self.quests()
        names = [c[k] for c in (self.guide or {}).get("characters", {}).values() for k in ("tw", "cn")]
        return Play(self.body, quests, self.helper, self.ledger["notes"], load_tips(self.data) if self.data else (), names)

    def claims(self):
        """兌換碼、成就、簽到、福利、活動頁、角色試用。回傳每一項的結果。"""
        cloud = (getattr(self.hands, "package", "") or "").startswith("com.miHoYo")
        listed = [t["title"] for t in self.ledger["timed"] if t.get("unit") == JADE and t.get("ends", 0) > time.time()]      # 這些留給「玩活動」，那邊看得到進度
        done = Claims(self.body, self.chores, self._play(), self.ledger["claims"], server="cn" if cloud else "global",
                      listed=listed, skip=self.jade["skip"]).all()
        self.ledger.note("領星瓊", more="、".join(f"{title} {result}" for title, result in done))
        return done

    def bill(self):
        """這次問了 AI 幾次、用了多少 token，給玩家對帳。沒用到回傳空的。"""
        if getattr(self.helper, "lumine", False) is True and self.helper.used:
            return f"Lumine 2 本機推理請求 {self.helper.used} 次"
        sent, got = self.helper.tokens
        return f"這次問了 AI {self.helper.used} 次，約 {(sent + got) / 1000:.0f} 千 token" if self.helper.used else ""

    def peek(self):
        """只讀活動清單（限時的和常時傳略），看各剩多少，不玩。回傳幾句話。"""
        play = self._play()
        cards, (timed, sums, why) = self._look_list(play), self._look_focus(play)
        lines = [f"限時活動沒有讀完：{why}"] if why else []
        if sums or timed:
            now = [t for t in timed if t.left and t.state != "locked"]
            got, full = sums.get(JADE) or (0, sum(t.left for t in now if t.unit == JADE))
            passes = sums.get(PASS) or (0, 0)
            ends = min((t.days for t in now if t.ends), default=None)
            lines.append(f"限時活動 {len(now)} 個：還有 {full - got:,} 星瓊" + (f"、{passes[1] - passes[0]} 張星軌專票" if passes[1] > passes[0] else "")
                         + (f"，最早的 {ends:.0f} 天後結束" if ends is not None and ends >= 1 else "，最早的今天就結束" if ends is not None else ""))
        ready, locked = (sum(c.left for c in cards if (c.state == "locked") == shut) for shut in (False, True))
        lines.append(f"常時傳略 {len(cards)} 個：可以玩的還有 {ready:,} 星瓊" + (f"，另外 {locked:,} 要先解鎖" if locked else "") if cards
                     else "「常時傳略」裡沒有還能拿星瓊的活動了")
        return lines

    def _look_list(self, play):
        cards, book = play.read_list(), self.ledger
        book["cards"], book["read_at"] = [c.plain() for c in cards], time.strftime("%Y-%m-%d %H:%M")
        book.save()
        return cards

    def _look_focus(self, play):
        """限時活動。讀不到不影響常時傳略，所以原因一起回傳，不當成整個失敗。"""
        try:
            timed, sums, why = play.read_focus()
        except PlayerDecision:
            raise
        except Stuck as problem:
            self.run.say(str(problem))
            return [], {}, str(problem)
        self.ledger["timed"], self.ledger["sums"] = [t.plain() for t in timed], {k: list(v) for k, v in sums.items()}
        self.ledger.save()
        return timed, sums, why

    def events(self):
        """玩活動：限時的先玩，再照每小時能拿多少玩常時傳略，一個接一個。回傳 (拿到多少, [沒做完的原因])。"""
        from .experience import Experience
        play, book, want = self._play(), self.ledger, self.jade
        memory = Experience(book, getattr(self.hands, "kind", "unknown"))
        cards, (timed, _, missed) = self._look_list(play), self._look_focus(play)
        end, total, rest = clock.now() + want["event_minutes"] * 60, 0, [f"限時活動沒有讀完：{missed}"] if missed else []
        todo = self.order_timed(timed, play) + self.order(cards, play)
        if not todo:
            self.run.say("現在沒有可以自動玩的活動")
        for card in todo:
            minutes = (end - clock.now()) / 60
            if minutes < 5:
                self.run.say("這次排給活動的時間用完了，下次接著玩")
                break
            if play.activity_type(card.title) == "長期" and not self._allow_long(card.title):
                why = "已關閉貨幣戰爭" if self._mobile_war(card.title) else "需要開啟長期玩法且 AI 可用"
                self.run.say(f"「{card.title}」{why}，這次先跳過")
                continue                        # 上一項可能已用完額度，不要記成玩過
            key = memory.scope("event", card.title, card.note or "", str(card.key))
            memory.record(key, "進行中", "活動清單核對後進入")
            got, left, why = play.event(card, min(MINUTES, minutes))
            result = "待核對" if play.unverified else "仍有獎勵" if left else "清單已無剩餘"
            memory.record(key, result, f"取得 {got}，剩餘 {left}。{why or ''}")
            total += got
            if not play.unverified or got:
                book["tries"][card.key] = {"day": clock.today(), "got": got, "why": why, "ai": self.helper.ready}
            shelf = "timed" if isinstance(card, Timed) else "cards"
            for row in book[shelf]:
                if row["title"] != card.title or row["note"] != card.note:
                    continue
                if isinstance(card, Timed) and (row["unit"] != card.unit or row["full"] != card.full
                                                or (row.get("state") == "locked") != (card.state == "locked")):
                    continue
                row["left"] = left
            book["cards"] = [c for c in book["cards"] if c["left"]]
            if got or why:
                book.note(card.title, got, why)
            if why:
                rest.append(f"{card.title}：{why}")
        book.save()
        return total, rest

    def _idle(self, card):
        """上次玩沒有進展的先放三天（後來才打開 AI 的不算）。"""
        past = self.ledger["tries"].get(card.key) or {}
        return bool(past) and not past.get("got") and clock.today() - past.get("day", 0) < 3 and bool(past.get("ai")) == self.helper.ready

    def _mobile_war(self, title):
        return self.body.layout.name == "touch" and WAR in fold(title)

    def _allow_long(self, title=""):
        # 手機貨幣戰爭有自己的開關，兩份清單與正式進入前都要遵守。
        if self._mobile_war(title):
            return self._wars_on
        return self.jade["long"] and self.helper.ready

    def order_timed(self, timed, play=None):
        """限時活動：快結束的先玩，同一天結束的先玩剩比較多的。送車票的由「領星瓊」順便領。"""
        skip = {title for title in self.jade["skip"] if isinstance(title, str)}
        play = play or self._play()
        todo = [t for t in timed if t.unit == JADE and t.left and (not t.ends or t.ends > time.time())
                and t.state != "locked" and not excluded(t.title, skip) and not self._idle(t)
                and (play.activity_type(t.title) != "長期" or self._allow_long(t.title))]
        return sorted(todo, key=lambda t: (round(t.days), -t.left))

    def order(self, cards, play):
        """要玩哪些、先玩哪個。會自己玩的（劇情、戰鬥）和划算的排前面；上次沒進展的先放三天。"""
        want, todo = self.jade, []
        skip = {title for title in want["skip"] if isinstance(title, str)}
        for card in cards:
            kind = play.activity_type(card.title) or ("小遊戲" if card.kinds == ("休閒",) else "戰鬥")
            if card.state == "locked" or not card.left or excluded(card.title, skip):
                continue
            if kind == "長期" and not self._allow_long(card.title):
                continue
            if self._idle(card):
                continue
            easy = self.helper.ready or self._mobile_war(card.title) or kind in ("戰鬥", "劇情")
            todo.append((kind == "長期", not easy, -card.rate, card))
        return [card for *_, card in sorted(todo, key=lambda row: row[:3])]

    def chests(self):
        """跑圖開寶箱，回傳開了幾個。"""
        quests = self.quests()
        hunt = Treasure(self.body, quests, self.ledger["treasure"], self.maps())
        try:
            return hunt.play(self.jade["chest_minutes"], self.jade["deep"])
        finally:
            if hunt.opened:
                self.ledger.note("寶箱", more=f"開了 {hunt.opened} 個")
            self.ledger.save()

    @property
    def _wars_on(self):
        """貨幣戰爭有沒有要自己打。電腦版由三月七小助手打。"""
        return self.body.layout.name == "touch" and (self.settings.get("modes") or {}).get("currencywars", True)

    def wars(self):
        """貨幣戰爭的每期積分。回傳 (打完幾場, 積分滿了沒, 沒有繼續的原因)。"""
        try:
            return Weekly(self.chores, self._play()).play_out(self.jade["war_minutes"])
        finally:
            self.ledger.save()

    def fight(self):
        """鋤大地，回傳打贏幾場。"""
        patrol = Patrol(self.body, self.quests(), self.ledger["treasure"], self.maps(), self.ledger["patrol"])
        try:
            return patrol.play(self.jade["fight_minutes"])
        finally:
            self.ledger.save()

    def party(self):
        """目前隊伍裡的人：讀大世界右邊的名字。"""
        self.respond.home()
        found = []
        for text in self.body.look().read("party"):
            name = fold(text.text)
            if len(name) < 1 or re.fullmatch(r"[\d/%.:+\-a-z]+", name) and len(name) < 4:
                continue
            best = max(((1.0 if n == name else near(n, name), c) for c in self.guide["characters"].values()
                        for n in (bare(c["tw"]), bare(c["cn"]))), key=lambda item: item[0], default=(0, None))
            if best[0] >= .75:
                c = best[1]
                found.append(([c["tw"].split("（")[0], c["cn"]], c["tw"].split("（")[0]))
        return found[:4]

    def _fill_party(self):
        # Do not guess portrait positions or press a generic confirmation.
        view = self.body.look()
        if view.map is None or not self.body.hands.front():
            return False
        self.body.hands.open("team")
        page = self.body.look(1)
        if not self.respondable_party(page):
            self.respond.home()
            return False
        button = page.find(W.LINEUP)
        if not self.body.tap(button, strict=True, on=page):
            self.respond.home()
            return False
        return self.respond.home()

    @staticmethod
    def respondable_party(page):
        if page.map is not None or page.dark or page.dim or not page.has(W.LINEUP_PAGE):
            return False
        whole = page.joined()
        if W.payment(page.texts) or W.asks(whole) or W.consent(whole, "") or W.unsafe_confirmation(whole) or W.event_cost(whole, page.texts):
            return False
        button = page.find(W.LINEUP)
        return bool(button and fold(button.text) in {fold(t) for t in ("一鍵編隊", "自動編隊", "一鍵上陣", "自動上陣", "使用推薦隊伍")})

    def _drill(self):
        """同一場連輸兩次：先把現在這隊能升的都升一升，再試一次。每次任務最多做兩回。"""
        if self.drilled >= 2:
            return False
        self.drilled += 1
        party = self.party()
        if 0 < len(party) < 4 and self._fill_party():
            party = self.party()
            self.run.say(f"編隊後重新辨識到 {len(party)} 名角色")
        if not party:
            return False
        roles = getattr(self, "settings", {}).get("role_advice", {})
        if roles:
            # 只調整已辨認的隊員順序，不從戰績猜測誰已上陣。
            party.sort(key=lambda entry: roles.get(entry[1], {}).get("score", 101))
            if self.helper.lumine is True:
                self.helper.roster_hint = " 已連敗，先確認生存能力與裝備，再重試。"
        self.run.say("連輸兩次，先強化目前的隊伍：" + "、".join(label for _, label in party))
        self.grow(party)
        return True

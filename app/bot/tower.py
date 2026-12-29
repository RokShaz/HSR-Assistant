"""高難：混沌回憶、虛構敘事、末日幻影，和打完才會解鎖混沌回憶的「回憶」。

從關卡列表走到開打，每一種經過的頁面都不一樣（首領說明、編隊、確認、警告、本期說明），改版也常常調整，所以不寫死順序：
看到什麼按什麼，直到真的進到關卡裡。按鈕上的字照遊戲現在的版本。
"""
import re

from . import clock
from . import words as W
from .body import PlayerDecision, Stuck
from .ocr import regions
from .words import fold, near

SLOW = 10                 # 按了領取之後，最多等幾秒看到「獲得物品」（網路慢、升級動畫都會拖）
BACK = W.Words("返回忘卻之庭", "返回忘却之庭", "返回")
# 顯示名稱、指南左邊的分類、打完後回列表的按鈕
MODES = {"moc": ("混沌回憶", W.Words("忘卻之庭", "混沌回憶"), BACK),
         "pf": ("虛構敘事", W.Words("虛構敘事"), W.Words("返回虛構敘事", "返回虚构叙事", "返回")),
         "as": ("末日幻影", W.Words("末日幻影"), W.Words("返回末日幻影", "返回"))}
MEMORY = "回憶"                                                          # 忘卻之庭平常就有的 15 關
START = W.Words("開始挑戰", "挑戰", "進入戰鬥", "出擊", "前往挑戰")
ENTER = W.Words("混沌回憶", "回憶", "進入故事", "開啟故事")              # 編隊頁右下角的開始按鈕，寫的是玩法的名字
ONWARD, AGREE = W.Words("下一步", "前往編隊"), W.Words("確認")           # 末日幻影：首領說明、編隊
ROSTER = W.Words("角色列表", "節點一")
NEXT_NODE = W.Words("前往節點", part=True)                               # 末日幻影和星啟模式，一個節點打完要自己按
CLEAR_ASK = W.Words("將清空當前", part=True)                             # 上次打到一半：會清掉上次的隊伍和分數
GIVE_UP = W.Words("放棄挑戰", "結束挑戰", "終止挑戰", "退出挑戰", "離開挑戰", part=True)


class Tower:
    """給 Chores 用的：body、run、respond、guide、home、clear、_receipt 都在那邊。"""

    # ---- 從指南進去 ----

    @staticmethod
    def _tower_entry(view, mode):
        """只看左側指定列與右側的解鎖條件。回傳（分類、是否鎖定、可確認的入口）。"""
        title, side, _ = MODES[mode]
        name = fold(title)
        if not view.has(W.LIGHT, area="title"):
            return None, False, None
        rows = [(t, fold(t.text)) for t in view.texts if t.y > view.h * .2]
        cards = [t for t, text in rows if t.x < view.w * .4 and text in side.labels]
        if len(cards) != 1:
            return None, False, None
        card, u = cards[0], view.layout.unit
        # 「最近更新」也會重複玩法名；其他列的鎖和右側「前往任務」都不能用來判定此列可進。
        locked = any(0 < t.y - card.y < 60 * u and abs(t.x1 - card.x1) < 65 * u
                     and text in ("尚未解锁", "未解锁", "尚未开放", "未开放") for t, text in rows)
        panel = [(t, text) for t, text in rows if t.x > view.w * .4]
        detail = "".join(text for _, text in sorted(panel, key=lambda item: (item[0].y, item[0].x)))
        if locked or (("完成" in detail or "未解锁" in detail) and "解锁" + name in detail) or name + "尚未解锁" in detail:
            return card, True, None
        # 普通「回憶」也有「傳送」。必須同一張畫面的標題和按鈕都對，且沒有解鎖提示。
        identified = any(t.y < view.h * .55 and text.startswith(name) for t, text in panel)
        buttons = [t for t, text in panel if t.y > view.h * .55 and text in ("传送", "进入", "前往")]
        if (not identified or len(buttons) != 1 or "前往任务" in detail or "解锁" in detail
                or any(fold(other) in detail for other, _, _ in MODES.values() if other != title)):
            return card, False, None
        return card, False, buttons[0]

    def _open_tower(self, mode, title):
        card, locked, _ = self._tower_entry(self.guide("light"), mode)
        if not card:
            raise Stuck(f"逐光撿金裡無法確認{title}的分類")
        if locked:
            return False
        if not self.body.tap(card):
            raise Stuck(f"沒能選到{title}，請確認畫面")
        self.body.sleep(.9)
        for _ in range(6):
            _, locked, button = self._tower_entry(self.body.look(), mode)
            if locked:
                return False
            if button:
                if not self.body.tap(button):
                    raise Stuck(f"沒能進入{title}，請確認畫面")
                return True
            self.body.sleep(.5)
        raise Stuck(f"無法確認{title}的入口，已停止這一項")

    @staticmethod
    def _memory_rows(view):
        """點了「忘卻之庭」之後右邊是「回憶」的清單：[(名稱, 過了幾關, 一共幾關, 傳送鈕)]。真畫面：名稱在「傳送」上面 61，進度在左邊高一點的地方。"""
        u, rows = view.layout.unit, []
        for door in (t for t in view.texts if t.x > view.w * .6 and t.y > view.h * .4 and re.fullmatch(r".送", fold(t.text))):      # 「傳」的筆畫多，常常認成別的字
            beside = [t for t in view.texts if view.w * .4 < t.x < door.x and -90 * u < t.y - door.y < 40 * u]
            count = next((m for t in beside if -45 * u < t.y - door.y < 5 * u and (m := re.fullmatch(r"\D?(\d{1,2})/(\d{1,2})", fold(t.text)))), None)
            names = [t for t in beside if len(fold(t.text)) >= 4 and re.search(r"[\u3400-\u9fff]{4}", t.text)]
            if count and names:
                rows.append((fold(min(names, key=lambda t: t.y).text), int(count[1]), int(count[2]), door))
        return rows

    def _open_memory(self, skip=()):
        """混沌回憶還沒解鎖的時候，同一頁的「傳送」會到「回憶」。已經解鎖回傳 False，「回憶」都打過了回傳 None，進去了回傳名稱。
        15 關的「永屹之城遺秘」打完會解鎖混沌回憶，所以先打；其他的也有星瓊。"""
        card, _, _ = self._tower_entry(self.guide("light"), "moc")
        if not card:
            raise Stuck("逐光撿金裡無法確認忘卻之庭的分類")
        if not self.body.tap(card):
            raise Stuck("沒能選到忘卻之庭，請確認畫面")
        self.body.sleep(.9)
        for _ in range(6):
            view = self.body.look()
            _, locked, button = self._tower_entry(view, "moc")
            if button:
                return False
            rows = self._memory_rows(view)
            todo = [r for r in rows if r[1] < r[2] and not any(near(r[0], s) > .7 for s in skip)]
            door = next((t for t in view.texts if t.x > view.w * .4 and t.y > view.h * .7 and re.fullmatch(r".送", fold(t.text))), None)
            if rows and not todo:
                return None
            if todo or locked and door and not skip:
                name, *_, door = max(todo, key=lambda r: r[2]) if todo else (MEMORY, door)
                if not self.body.tap(door):
                    raise Stuck("沒能進入忘卻之庭，請確認畫面")
                return name
            self.body.sleep(.5)
        raise Stuck("無法確認忘卻之庭的入口，已停止這一項")

    # ---- 打 ----

    def challenge(self, mode, teams):
        """從還沒滿星的最低一關往上打。回傳實際通關數。明確未解鎖回傳 None，畫面不明則交給上層處理。"""
        title, _, back = MODES[mode]
        if not self._open_tower(mode, title):
            self.home()
            return None
        return self._climb(mode, title, back, teams)

    def stage(self, mode, teams, prompts):
        """任務要你打一場（「完成一場末日幻影挑戰」）：過最低的一關就回來。回傳過了幾關，還沒解鎖回傳 None。
        指南要等任務做完才解鎖，所以已經在那一頁就直接打，旁邊有它的入口就從那裡進去，都沒有才走指南。prompts：看旁邊有什麼可以互動。"""
        title, _, back = MODES[mode]
        view = self.body.look()
        door = next((p for p in prompts(view) if fold(title) in fold(p.text)), None) if view.map is not None else None
        if door:
            self.body.hands.interact(door, self.body)
            self.body.sleep(1.5)
        elif fold(title) not in view.title() and not self._open_tower(mode, title):
            self.home()
            return None
        return self._climb(mode, title, back, teams, 1)

    def memory(self, teams):
        """忘卻之庭的「回憶」：第 15 關過了才會解鎖混沌回憶，關卡本身也有星瓊。回傳過了幾關；已經解鎖、不用打了回傳 None。"""
        self.opened = False                  # 這次有沒有打到解鎖混沌回憶
        done, gone = 0, []
        for _ in range(3):
            name = self._open_memory(gone)
            if name is False and not gone:
                self.home()
                return None
            if not name:
                break
            gone.append(fold(name))
            try:
                done += self._climb("moc", MEMORY, BACK, teams)
            except Stuck as problem:         # 前面打過的不能因為後面這一座進不去就不算
                if not done:
                    raise
                self.run.say(f"{name}：{problem}")
                break
        self.home()
        return done

    def _climb(self, mode, title, back, teams, most=0):
        body = self.body
        cleared, tried, self.asked = 0, {}, False
        while (not most or cleared < most) and self._list(title):
            level = self._pick(tried, title)
            if level is None:
                break
            number, spot = level
            if not body.tap(spot):
                raise Stuck(f"沒能選到{title}第 {number} 關")
            if not self._launch(mode, title, teams):
                if cleared:
                    self.run.say(f"無法確認下一關，保留已通關的 {cleared} 關")
                    break
                raise Stuck(f"未能確認{title}第 {number} 關的挑戰按鈕")
            self.run.say(f"{title}第 {number} 關")
            tried[number] = tried.get(number, 0) + 1
            if self._stage(back):
                cleared += 1
                tried[number] = 9            # 過了就往下一關，沒滿星也不重打
                if title == MEMORY and number == 15:
                    self.opened = True
                self.run.say(f"{title}過了第 {number} 關")
            elif tried[number] >= 2:
                self.run.say(f"{title}第 {number} 關打了兩次都沒過，停在這裡")
                break
        try:
            if self._list(title):
                self._prizes(title)
        except PlayerDecision:
            raise
        except Stuck as problem:             # 關卡已經打了，獎勵沒領到不能算整項失敗
            self.run.say(f"{title}的星數獎勵沒有領到（{problem}）")
        self.home()
        return cleared

    def _lineup(self, title, mode, teams):
        """編隊頁只有頭像沒有名字，所以請玩家照建議排；沒有人在旁邊就用遊戲裡目前的隊伍打。"""
        minutes = 1 if self.alone else 5
        lineup = "；".join(f"{half}：{'、'.join(names)}" for half, names in zip(("上半", "下半"), teams) if names)
        what = "隊伍" if mode == "moc" else "隊伍和增益"
        self.alone = True
        try:
            self.run.ask(f"{title}的{what}請你排一下，排好按「繼續」，{minutes} 分鐘沒動靜就用目前的隊伍打" + (f"。建議 {lineup}" if lineup else ""),
                         lambda: False, minutes=minutes)
            self.alone = False
        except Stuck:
            self.run.say("沒等到你，用遊戲裡目前的隊伍打")

    def _list(self, title):
        """等關卡列表出現。換期後第一次進來會有說明或彈窗，交給自動應對。"""
        end = clock.now() + 60
        while clock.now() < end:
            view = self.body.look()
            if not view.dark and not view.fighting and view.map is None and self._levels(view):
                return True
            if self.respond.step(view) == "page":
                self.body.sleep(1.2)
            self.body.sleep(.4)
        raise Stuck(f"進不了{title}的關卡列表")

    @staticmethod
    def _levels(view, wide=84):
        """畫面上的關卡：[(第幾關, 文字, 幾顆星)]，由左到右、由上到下。wide 是星星排到號碼右邊多遠。"""
        u, found = view.layout.unit, []
        for t in view.texts:
            key = fold(t.text)
            if not re.fullmatch(r"0[1-9]|1[0-5]", key) or not view.h * .1 < t.y < view.h * .95:
                continue
            part = view.crop((t.x1 - 10 * u, t.y1, t.x1 + wide * u, t.y1 + 84 * u)).astype("int16")
            gold = (part[..., 0] > 205) & (abs(part[..., 1] - 199) < 34) & (abs(part[..., 2] - 104) < 46)
            stars = sum(1 for *_, count in regions(gold) if count > 18 * u * u)
            found.append((int(key), t, min(3, stars)))
        return found

    def _pick(self, tried, title):
        """挑下一關：還沒滿星、沒有打過的最低一關。這一頁沒有就往右捲。「回憶」先挑一顆星都沒有的，才能往後解鎖。"""
        memory = title == MEMORY
        wide = 185 if title == "末日幻影" else 84            # 末日幻影的星星在號碼右邊
        spare = None
        for _ in range(5):
            view = self.body.look()
            heading = view.title()
            if memory:
                right = "忘却之庭" in heading and "混沌回忆" not in heading
            else:
                right = fold(title) in heading or title == "混沌回憶" and heading == fold("逐光撿金忘卻之庭")
            if not right:
                raise Stuck(f"關卡頁面與{title}不符，沒有選關")
            levels = self._levels(view, wide)
            locks = [t for t in view.texts if fold(t.text) in ("尚未解锁", "未解锁")]
            todo = [(n, t, stars) for n, t, stars in levels if stars < 3 and tried.get(n, 0) < 2
                    and not any(0 < lock.y - t.y < 65 * view.layout.unit
                                and abs(lock.x - t.x) < 65 * view.layout.unit for lock in locks)]
            fresh = [item for item in todo if not item[2]] if memory else todo
            if fresh:
                return min(fresh, key=lambda item: item[0])[:2]
            spare = min(todo, key=lambda item: item[0])[:2] if todo else None
            before = [n for n, _, _ in levels]
            y = view.h * .76
            self.body.drag(view.w * .85, y, view.w * .25, y, .5)
            self.body.sleep(.7)
            if [n for n, _, _ in self._levels(self.body.look())] == before:
                break
        return spare

    @staticmethod
    def _start_button(view):
        """開打的按鈕。「混沌回憶」這種也可能是標題，所以只認右下角的。"""
        hits = [t for t in view.texts if START.match(fold(t.text)) and t.y > view.h * .68 and t.x > view.w * .34
                or ENTER.match(fold(t.text)) and t.y > view.h * .84 and t.x > view.w * .7]
        return hits[-1] if hits else None

    def _onward(self, view):
        """往關卡裡走要按的下一顆，和按了是不是就會開打（開打之前要先請玩家排隊伍）。"""
        start = self._start_button(view)
        if start:
            return start, True
        step = self.body.button(view, ONWARD, .6)
        if step:
            return step, False
        agree = next((t for t in reversed(view.texts) if t.y > view.h * .8 and t.x > view.w * .7 and AGREE.match(fold(t.text))), None)
        return (agree, True) if agree and view.has(ROSTER) else (None, False)

    def _afield(self, view):
        """人已經在關卡的場地裡。高難的場地沒有小地圖，左上角寫「剩餘輪次」，右邊是隊伍四個人的名字。"""
        if view.fighting or view.map is not None:
            return True
        if view.dark or view.dim or view.close is not None or view.has(W.BLANK):
            return False
        if any("剩余轮" in fold(t.text) and t.y < view.h * .45 and t.x < view.w * .35 for t in view.texts):
            return True
        return sum(bool(re.search(r"[\u3400-\u9fff]", t.text)) for t in view.read("party")) >= 3

    def _walk_out(self):
        """人還在高難的場地裡就離開：左上角往左的箭頭，再按確認。留在裡面，後面的工作全部做不了。"""
        body, lay = self.body, self.body.layout
        view = body.look()
        if view.map is not None or view.fighting or not self._afield(view):
            return
        body.tap((lay._x("L", 36), 60 * lay.unit))
        if body.until(lambda v: body.button(v, W.CONFIRM), 3):
            body.confirm()
            body.sleep(3.0)

    def _fill(self):
        """沒有人排隊伍、格子又是空的：點左邊角色列表最前面的人（等級高的排前面，一列四個），兩隊的也一起補。"""
        body, lay = self.body, self.body.layout
        self.run.say("隊伍還是空的，先用等級最高的幾位")
        for k in range(8):
            if k == 4:                       # 第一隊滿了，換選第二隊那一列
                body.aim((lay._x("R", 900), 561 * lay.unit))
                body.sleep(.5)
            body.aim((lay._x("L", 80 + 112 * (k % 4)), (202 + 132 * (k // 4)) * lay.unit))
            body.sleep(.35)

    def _launch(self, mode, title, teams):
        """點了關卡之後一路按到進關卡。進去了回傳 True，點了什麼都沒發生回傳 False。
        讀取中的黑畫面不算進去了：換頁的時候也會黑一下。"""
        body, began, filled = self.body, clock.now(), False
        last, since, pressed = None, 0.0, None
        for _ in range(300):
            view = body.look()
            if view.fighting or view.map is not None:
                return True
            if view.has(CLEAR_ASK) and body.button(view, W.CONFIRM):
                body.confirm(view)
                body.sleep(1.5)
                continue
            button, ready = self._onward(view)
            if not button:
                if last is None and clock.now() - began > 7:
                    return False
                if last is not None and self._afield(view):
                    return True
                self.respond.step(view)                        # 說明、「空白處關閉」
                body.sleep(.6)
                continue
            if ready and not self.asked:
                self.asked = True
                self._lineup(title, mode, teams)
                button, ready = self._onward(body.look())      # 玩家可能已經換到別的頁面
                if not button:
                    raise Stuck("編隊畫面已改變，沒有開始挑戰")
            key, now = (fold(button.text), round(button.x / 40), round(button.y / 40)), clock.now()
            if key != last:
                last, since, pressed = key, now, None
            if now - since > 45:
                raise Stuck(f"按了「{button.text}」沒有反應，隊伍可能還沒排滿")
            if now - since > 20 and ENTER.match(fold(button.text)) and not filled:
                filled, pressed = True, None
                self._fill()
            if pressed is None or now - pressed > 12:          # 進關卡要讀取幾秒，不要一直重按
                if not body.tap(button):
                    raise Stuck("編隊畫面已改變，沒有開始挑戰")
                pressed = now
                body.sleep(1.5)
            body.sleep(.5)
        raise Stuck(f"進不了{title}的關卡")

    def _stage(self, back):
        """進關卡後往前走到敵人面前開打，每個節點都打完。贏了回傳 True，最後停在關卡列表。"""
        body, began, pushes, lost = self.body, clock.now(), 0, False
        while clock.now() - began < 60 * 60:
            view = body.look()
            if not view.fighting and not view.dark:
                lost = lost or view.has(W.LOST)
                ahead = None if lost else body.button(view, NEXT_NODE, .55)
                if ahead:
                    self.respond._fight_over()
                    body.tap(ahead)
                    body.sleep(2.0)
                    pushes = 0
                    continue
                if body.button(view, back, .7):
                    self.respond._fight_over()
                    self._return(back)
                    return not lost
            if lost and view.map is None and self._levels(view):
                return False                     # 輸了直接被送回關卡列表
            kind = None if not view.fighting and self._afield(view) else self.respond.step(view)
            if kind == "lost":
                lost = True
            elif kind is None and lost:
                return False
            elif kind is None:
                # 大世界：敵人就在正前方。一次跑大約 7 公尺就揮一下，一口氣跑太遠會從旁邊衝過頭；跑了一大段都沒遇到就回頭找
                pushes += 1
                if pushes > 30:
                    self._walk_out()
                    raise Stuck("關卡裡找不到敵人")
                if pushes % 5 == 1:
                    body.hands.press("skill")
                    body.sleep(1.2)
                body.hands.stick(0 if (pushes - 1) // 10 % 2 == 0 else 180, run=True)
                body.sleep(.7)
                body.hands.release()
                body.hands.press("attack")
                body.sleep(1.0)
            elif kind == "fight":
                pushes = 0
        return False

    def _return(self, back):
        """結算頁的返回：第一下可能只是把詳細積分展開，輸了還會再問一次，按到真的離開為止。"""
        body = self.body
        for _ in range(4):
            view = body.look()
            if view.has(GIVE_UP) and body.button(view, W.CONFIRM):
                body.confirm(view)
            elif leave := body.button(view, back, .7):
                body.tap(leave)
            else:
                return
            body.sleep(2.0)

    # ---- 星數獎勵 ----

    @staticmethod
    def _marks(view):
        """下面兩個角落的紅色驚嘆號。真手機上是直徑 17～20 的紅圓，裡面一個白色驚嘆號。"""
        u, found = view.layout.unit, []
        for left, right in ((.72, 1.0), (0.0, .28)):
            x0, y0 = int(view.w * left), int(view.h * .55)
            part = view.image[y0:, x0:int(view.w * right)].astype("int16")
            red = (part[..., 0] > 165) & (part[..., 1] < 95) & (part[..., 2] < 100)
            for x1, y1, x2, y2, count in regions(red):
                w, h = x2 - x1, y2 - y1
                if 12 * u <= w <= 28 * u and 12 * u <= h <= 28 * u and count > .4 * w * h \
                        and (part[int(y1):int(y2), int(x1):int(x2)].min(2) > 175).mean() > .03:
                    found.append((x0 + (x1 + x2) / 2, y0 + (y1 + y2) / 2))
        return found

    def _prizes(self, title):
        """過關拿到的星瓊不會自己進背包：角落的獎勵圖示上有驚嘆號就點進去，把「領取」按完。回傳領了幾次。"""
        body, got = self.body, 0
        find = lambda v: next((t for t in v.texts if t.y > v.h * .12 and W.CLAIM.match(fold(t.text)) and self._gold(v, t)), None)
        for spot in self._marks(body.look())[:3]:
            body.tap(spot)
            if not body.until(find, 4):
                view = body.look()
                if not self._levels(view):
                    body.back(view)
                    body.sleep(1.0)
                continue
            for _ in range(24):
                button = body.until(find, 1.5)
                if not button or not body.tap(button) or not body.until(self._receipt, SLOW):
                    break
                got += 1
                self.clear()
            body.back(body.look())
            body.sleep(1.0)
            break
        if got:
            self.run.say(f"{title}的星數獎勵領了 {got} 次")
        return got

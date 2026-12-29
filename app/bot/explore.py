"""跑圖開寶箱。

有四種找法，能用前面的就不用後面的：
1. 官方互動地圖寫了每個寶箱在哪裡：照座標一個一個走過去（tour.py）。
2. 遊戲送的「尋寶小道具」（各世界一個、不限次數）：用一次就在地圖上標出一個還沒開的普通戰利品，點標記追蹤、傳送、走過去開。
   這一區大部分都開過的話先用它，才不用把開過的全部再走一遍。
3. 地圖上已經看得到的寶箱圖示：圖示長什麼樣子是第一次用小道具時從玩家自己的畫面學來的。
4. 都沒有的話，把這一區走得到的地方走過一遍，經過寶箱就開。
"""
import base64
import re
from dataclasses import replace

import numpy as np

from . import clock, shapes
from . import words as W
from .body import Stuck
from .ocr import regions
from .tour import Tour, players, storey_name
from .walk import Walker
from .words import fold, near

PANS = ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1))     # 地圖先看中間，再往右、左、下、上拖開看
BULLET = re.compile(r"^[^\u3400-\u9fff「『]+(?=[\u3400-\u9fff「『]{2})")       # 地區名稱前面的小圖示，有時會被認成「+」「C」
CLOSE_BY = 4           # 看畫面時離自己幾格以內算找過了（小地圖的格子，一格大約半公尺）。要比互動出現的距離短才不會漏


def pack(patch):
    """小圖存成文字，放進紀錄裡下次用。"""
    return {"size": list(patch.shape), "data": base64.b64encode(patch.astype(np.uint8).tobytes()).decode("ascii")}


def unpack(saved):
    try:
        return np.frombuffer(base64.b64decode(saved["data"]), np.uint8).reshape(saved["size"]).astype(np.float32)
    except (KeyError, TypeError, ValueError):
        return None


class Chart:
    """地圖頁：看圖示、點標記、換地區、傳送。"""

    def __init__(self, body, respond, memo):
        self.body, self.run, self.respond, self.memo = body, body.run, respond, memo

    def open(self):
        body = self.body
        if self.here(body.look()):
            return body.still(1.5)
        if not self.respond.home(40):
            raise Stuck("回不到大世界，沒辦法打開地圖")
        body.hands.release()
        body.hands.open("map")
        if not body.until(self.here, 6):
            raise Stuck("打不開地圖")
        body.sleep(.8)
        return body.still(2.5)

    @staticmethod
    def here(view):
        """這一頁是不是地圖：左上角第一行寫「導航」（第二行是世界的名字），或有「星軌航圖」。"""
        if view.map is not None:
            return False
        names = [fold(t.text) for t in view.read("title")]             # 「導」筆畫多，小字偶爾會認錯，有「航」就算
        return any(W.MAP_PAGE.match(n) or "航" in n and len(n) <= 4 for n in names) or view.has(W.WORLD_MAP)

    @staticmethod
    def panel(view):
        """右邊開著任務或圖示的說明（有追蹤、傳送的按鈕），這時看不到地區清單。"""
        low = [t for t in view.texts if t.x > view.w * .6 and t.y > view.h * .75]
        return view.has(W.REWARDS) or any(words.match(fold(t.text)) for t in low for words in (W.TRACKED, W.TRACK, W.TRAVEL))

    @staticmethod
    def count(view):
        """左上角的戰利品數量「4 / 39」→ (開了幾個, 全部幾個)；看不到是 None。"""
        lay, u, k = view.layout, view.layout.unit, 1 if view.layout.name == "touch" else 1.5
        area = lay._x("L", 160 * k), 92 * u, lay._x("L", 330 * k), 140 * u
        for text in view.read(area):
            hit = re.fullmatch(r"\D{0,2}(\d{1,3})/(\d{1,3})\D?", fold(text.text))
            if hit and int(hit.group(1)) <= int(hit.group(2)) and int(hit.group(2)):
                return int(hit.group(1)), int(hit.group(2))
        return None

    def list(self):
        """讓右邊回到地區清單：說明開著的話，點一下地圖上空的地方。"""
        body = self.body
        view = body.look()
        for attempt in range(2):
            if not self.panel(view):
                break
            x1, y1, x2, y2 = self.field(view)
            gray, size = view.crop((x1, y1, x2, y2)).astype(np.float32).mean(2), int(36 * view.layout.unit)
            spots = [(float(gray[y:y + size, x:x + size].std()), x + size / 2, y + size / 2)
                     for y in range(size, gray.shape[0] - 2 * size, size) for x in range(size, gray.shape[1] - 2 * size, size)]
            _, x, y = min(spots, key=lambda s: s[0] + attempt * ((s[1] * 7 + s[2]) % 5))
            body.tap((x1 + x, y1 + y))
            body.sleep(.8)
            view = body.look()
        return view

    def survey(self):
        """依序看地圖的中間和四邊（標記可能在畫面外），一次給一張。地圖要剛打開，停在自己的位置。"""
        at, u = (0, 0), self.body.layout.unit
        for spot in PANS:
            dx, dy = (spot[0] - at[0]) * 460 * u, (spot[1] - at[1]) * 330 * u
            at = spot
            x1, y1, x2, y2 = self.field(self.body.view)
            x, y = (x1 + x2) / 2, (y1 + y2) / 2
            for _ in range(2 if max(abs(dx), abs(dy)) > 500 * u else 1 if dx or dy else 0):
                half = .5 if max(abs(dx), abs(dy)) <= 500 * u else .25
                self.body.drag(x + dx * half, y + dy * half, x - dx * half, y - dy * half, .7)
                self.body.sleep(.35)
            yield self.body.still(2.0)

    def field(self, view):
        """畫地圖的那一塊，不含左邊樓層和右邊的地區清單。"""
        lay, u = view.layout, view.layout.unit
        wide = 1280 if lay.name == "touch" else 1920
        k = wide / 1280
        return lay._x("L", 92 * k), 78 * u, lay._x("R", 858 * k), 655 * u

    def canvas(self, view):
        """地圖乾淨的那一塊：再扣掉下面會淡掉的一條和縮放的滑桿。"""
        x1, y1, x2, y2 = self.field(view)
        return x1, y1, x2, min(y2, 616 * view.layout.unit)

    @staticmethod
    def middle(view):
        """地圖頁的正中間：打開時自己在這裡，從任務頁打開時任務目標在這裡。"""
        lay, k = view.layout, 1 if view.layout.name == "touch" else 1.5
        return (lay._x("L", 92 * k) + lay._x("R", 862 * k)) / 2, 356 * lay.unit

    def me(self, view):
        """自己可能在地圖頁的哪裡：[(x, y)]，最可能的在前面。剛打開時自己會在正中間；箭頭有時會被圖示蓋住，所以正中間也算一個。"""
        lay, middle = view.layout, self.middle(view)
        far = lambda spot: abs(spot[0] - middle[0]) + abs(spot[1] - middle[1])
        arrows = sorted(players(view, self.canvas(view)), key=far)
        return (arrows[:1] + [middle] if arrows and far(arrows[0]) < 60 * lay.unit else [middle] + arrows[:2])

    @staticmethod
    def _storeys(view):
        """左下角那一疊樓層按鈕：[(第幾層, 那個字)]。"""
        lay, u, k = view.layout, view.layout.unit, 1 if view.layout.name == "touch" else 1.5
        texts = view.read((lay._x("L", 8 * k), 290 * u, lay._x("L", 160 * k), 700 * u))
        return [(number, t) for t in texts if (number := storey_name(t.text)) is not None]

    @classmethod
    def level(cls, view):
        """地圖現在畫的是第幾層：選到的那顆按鈕是白底黑字，其他的是灰底白字。只有一層或看不清楚是 None。
        不同樓層常有一模一樣的大廳，光看圖分不出來。"""
        found, u = [], view.layout.unit
        for number, t in cls._storeys(view):
            gray = view.crop((t.x1, t.y1 + 3 * u, t.x2, t.y2 - 3 * u)).astype(np.float32).mean(2)
            edge = max(2, int(4 * u))                              # 字框的左右兩邊各留了幾個像素，看到的是按鈕的底色
            if gray.shape[0] < 2 or gray.shape[1] < 4 * edge:
                continue
            back = float(np.median(np.concatenate((gray[:, :edge], gray[:, -edge:]), 1)))
            dark, light = back - float(np.percentile(gray, 8)), float(np.percentile(gray, 92)) - back
            if dark > 50 and dark > 2 * light:
                found.append(number)
        return found[0] if len(found) == 1 else None

    def storey(self, name):
        """換到另一層樓（左下角一疊按鈕，下面是低的）。回傳有沒有找到按鈕。"""
        want, body = storey_name(name), self.body
        if want is None:
            return False
        view = self.list()
        for number, text in self._storeys(view):
            if number == want:
                body.tap(text)
                body.sleep(1.0)
                body.still(2)
                return True
        self.run.keep(view, "找不到樓層按鈕")
        return False

    # ---- 圖示 ----

    def fresh(self, before, after):
        """前後兩張地圖多出來的標記：[(x, y)]。整張圖都動了就沒辦法比，回傳空的。"""
        if before is None or before.image.shape != after.image.shape:
            return []
        box, u = self.field(after), after.layout.unit
        a, b = before.crop(box).astype(np.int16), after.crop(box).astype(np.int16)
        change = np.abs(a - b).max(2) > 45
        if change.mean() > .12:
            return []
        step = 2 if u > 1.2 else 1
        small = change[::step, ::step]
        thick = small.copy()
        for _ in range(3):                      # 同一個圖示裡斷開的筆畫接起來
            grown = thick.copy()
            grown[1:] |= thick[:-1]
            grown[:-1] |= thick[1:]
            grown[:, 1:] |= thick[:, :-1]
            grown[:, :-1] |= thick[:, 1:]
            thick = grown
        found = []
        for x1, y1, x2, y2, count in regions(thick):
            w, h = (x2 - x1) * step / u, (y2 - y1) * step / u
            if 12 < w < 90 and 12 < h < 90 and count > 60:
                found.append((count, box[0] + (x1 + x2) / 2 * step, box[1] + (y1 + y2) / 2 * step))
        found.sort(reverse=True)
        return [(x, y) for _, x, y in found[:6]]

    def learn(self, name, view, spot):
        """記住這個圖示長什麼樣子（只存在玩家自己的裝置）。"""
        u, r = view.layout.unit, 13
        patch = view.crop((spot[0] - r * u, spot[1] - r * u, spot[0] + r * u, spot[1] + r * u))
        if min(patch.shape[:2]) < 10:
            return
        gray = patch.astype(np.float32) @ np.array((.299, .587, .114), np.float32)
        self.memo[name] = {**pack(gray), "unit": round(u, 3)}

    def known(self, name, view):
        """地圖上所有長得像的圖示。"""
        want = unpack(self.memo.get(name) or {})
        if want is None or abs(self.memo[name].get("unit", 0) - view.layout.unit) > .05:
            return []
        box = self.field(view)
        gray = view.crop(box).astype(np.float32) @ np.array((.299, .587, .114), np.float32)
        return [(box[0] + x, box[1] + y) for _, x, y in shapes.spots(gray, want, .82)]

    def guesses(self, view):
        """還不知道傳送點長什麼樣子時，先從偏藍、大小像圖示的地方試起。"""
        box, u = self.field(view), view.layout.unit
        part = view.crop(box).astype(np.int16)
        r, g, b = part[..., 0], part[..., 1], part[..., 2]
        step = 2 if u > 1.2 else 1
        blue = ((b > 170) & (b - r > 45) & (g > 110))[::step, ::step]
        found = []
        for x1, y1, x2, y2, count in regions(blue):
            w, h = (x2 - x1) * step / u, (y2 - y1) * step / u
            if 9 < w < 60 and 9 < h < 60 and count * step * step > 40 * u * u and .5 < w / h < 2:
                found.append((count, box[0] + (x1 + x2) / 2 * step, box[1] + (y1 + y2) / 2 * step))
        found.sort(reverse=True)
        return [(x, y) for _, x, y in found]

    # ---- 點圖示之後 ----

    def press(self, words):
        """按右邊說明欄的「追蹤」或「傳送」，跳出來的詢問就確認。成功回到大世界回傳 True。"""
        body = self.body
        button = body.button(body.look(), words, .3)
        if not button:
            return False
        body.tap(button)
        return self.arrive()

    def arrive(self, seconds=8):

        body, end = self.body, clock.now() + seconds
        limit = end + 60
        while clock.now() < min(end, limit):
            view = body.look()
            kind = self.respond.step(view)
            if kind is None:
                return True
            if kind in ("confirm", "loading"):
                end = max(end, clock.now() + 30)
            elif kind in ("page", "unknown"):
                # 已經在追蹤但人沒被傳走：地圖還開著，關掉它
                if clock.now() > end - 4:
                    body.back(view)
                body.sleep(.8)
        return False

    def teleport(self):
        """傳送到目前這張地圖的其中一個界域定錨。"""
        body = self.body
        view = body.look()
        spots = self.known("anchor", view) or self.guesses(view)
        for spot in spots[:9]:
            body.tap(spot)
            body.sleep(.9)
            seen = body.look()
            self.run.keep(seen, "地圖圖示")
            if body.button(seen, W.TRAVEL, .5):
                self.learn("anchor", view, spot)
                if self.press(W.TRAVEL):
                    return True
        return False

    # ---- 地區與世界 ----

    def areas(self, view):
        """右邊清單上的地區名稱。「黎明」「永夜」這種分組的標題不算：底色比其他列深一點，字是灰的。"""
        if self.panel(view):
            return []
        lay, u = view.layout, view.layout.unit
        k = 1 if lay.name == "touch" else 1.5
        x1, x2 = lay._x("R", 866 * k), lay._x("R", 1256 * k)
        rows = [t for t in view.texts if x1 < t.x < x2 and 128 * u < t.y < 692 * u and t.h > 17 * u and len(fold(t.text)) >= 2
                and not W.WORLD_MAP.match(fold(t.text)) and not fold(t.text)[0].isdigit() and not W.TRAVEL.match(fold(t.text)) and not W.TRACK.match(fold(t.text))]
        paper = [float(np.median(self._edge(view, row))) if self._edge(view, row).size else 0.0 for row in rows]
        light = max(paper, default=0)
        return [replace(row, text=BULLET.sub("", row.text) or row.text) for row, back in zip(rows, paper)
                if not (90 < back < light - 12 and np.percentile(view.crop((row.x1, row.y1, row.x2, row.y2)).mean(2), 3) > 35)]

    @staticmethod
    def _edge(view, row):
        """那一列最右邊沒有字的一小塊，用來看底色。"""
        lay, u, k = view.layout, view.layout.unit, 1 if view.layout.name == "touch" else 1.5
        return view.crop((lay._x("R", 1226 * k), row.y - 14 * u, lay._x("R", 1246 * k), row.y + 14 * u)).reshape(-1, 3)

    def current(self, view):
        """清單上選到的那一列（就是現在的地區）：底色是黑的，和其他列不一樣。"""
        dark = []
        for row in self.areas(view):
            edge = self._edge(view, row)
            if len(edge) and (np.abs(edge.astype(int) - 40).max(1) < 32).mean() > .5:
                dark.append(row.text)
        return dark[0] if len(dark) == 1 else ""

    @staticmethod
    def world(view):
        """目前在哪個世界：先看左上角的標題，沒寫才看整頁。"""
        for whole in (view.title(), view.joined()):
            for name, keys in W.WORLDS.items():
                if any(k in whole for k in keys):
                    return name
        return ""

    def scroll(self):
        lay, u = self.body.layout, self.body.layout.unit
        x = lay._x("R", 1060 * (1 if lay.name == "touch" else 1.5))
        self.body.drag(x, 600 * u, x, 260 * u, .6)
        self.body.sleep(.8)


class Treasure:
    REST = 7                                       # 跑過的地區，幾天內不再去

    def __init__(self, body, quests, memo=None, maps=None):
        self.body, self.run, self.quests, self.respond = body, body.run, quests, quests.respond
        self.memo = memo if memo is not None else {}
        self.memo.setdefault("gadgets", {})        # 哪個世界的小道具在背包的哪裡
        self.areas = self.memo.setdefault("areas", {})       # 走過的地區
        self.worlds = self.memo.setdefault("worlds", {})     # 走過的世界
        self.chart = Chart(body, self.respond, self.memo)
        self.walker = Walker(body)
        self.opened, self.place = 0, ""            # 開了幾個、現在在哪一區
        self.counted = None                        # 地圖上寫的「開了幾個／全部幾個」
        self.losses = 0                            # 在這一區打輸幾次
        self.no_gadget = set()                     # 這次確認過沒有小道具的世界
        self.near = self.dead = None
        self.tour = Tour(self, maps) if maps else None      # 照官方互動地圖的座標走

    # ---- 總流程 ----

    def play(self, minutes, deep=True):
        """跑圖 minutes 分鐘，回傳開了幾個。一區一區來，這一區找完了就換下一區。
        deep：沒有官方地圖可以用、小道具也標完之後，再把整區走一遍找豐厚、貴重的。"""
        end = clock.now() + minutes * 60
        self.quests.untrack()                      # 畫面上就只會有寶箱的距離，不會跟錯
        while clock.now() < end:
            self.losses = 0
            aboard = self._aboard()
            view = self.chart.open()
            self.run.keep(view, "地圖")
            view = self.chart.list()
            self.run.keep(view, "地圖：地區清單")
            world, area, count = self.chart.world(view), self.chart.current(view) or self.place, self.chart.count(view)
            full = bool(count) and count[0] >= count[1]
            if aboard or full or self.barren(world, area):
                self.run.say("列車上沒有寶箱，換個地方" if aboard else f"{area or '這一區'}的戰利品都開完了（{count[0]}／{count[1]}）" if full
                             else f"{area}沒有寶箱，換下一區")
                self._done(area, count)
                if not self.next_area():
                    self.run.say("找不到下一個可以去的地區，先自己傳送到要開寶箱的地方再開始" if aboard else "這個帳號到得了的地區都跑過一輪了")
                    break
                continue
            self.run.say("找寶箱：" + (area or world or "這一區") + (f"（已經開了 {count[0]}／{count[1]}）" if count else ""))
            self.search(world, area, count, end, deep)
            if clock.now() >= end:
                break
            self._done(area, self.counted)
            if not self.next_area():
                self.run.say("這個帳號到得了的地區都跑過一輪了")
                break
        self.body.hands.release()
        return self.opened

    def search(self, world, area, count, end, deep):
        """在這一區找寶箱。大部分都開過了就先用小道具標還沒開的；不然照官方地圖一個一個去。"""
        going = lambda: clock.now() < end and self.losses < 2
        state, self.counted = "left", count
        few = bool(count) and count[0] > .6 * count[1]
        if few:
            state = self.hunt(world, end)
            if not going() or self._all_open():
                return
        if self.tour and self.tour.area(world, area, end):
            if not self._all_open() and going() and self.tour.again(world, area, end):
                self._all_open()
            return
        if not few and going():
            state = self.hunt(world, end)
        if (state == "left" or deep) and going() and not self._all_open():
            self.run.say("把這一區走過一遍，找" + ("寶箱" if state == "left" else "小道具標不出來的"))
            self.respond.home(40)
            left = self.counted[1] - self.counted[0] if self.counted else 0
            self.roam(min(12 * 60, end - clock.now()), left)

    def barren(self, world, area):
        """官方互動地圖上這一區一個寶箱都沒有，不用去。"""
        return bool(self.tour and area and self.tour.barren(world, area))

    def _done(self, area, count=None):
        self.areas[area or "?"] = {"day": int(clock.today()), "open": self.opened, **({"count": list(count)} if count else {})}

    def _all_open(self):
        """地圖上寫的數量是不是都開完了，開完就不用再走一遍。"""
        self.chart.open()
        count = self.chart.count(self.body.look())
        if count:
            self.counted = count
            self.run.say(f"這一區的戰利品 {count[0]}／{count[1]}")
        return bool(count) and count[0] >= count[1]

    def _aboard(self):
        """人在不在星穹列車上：小地圖上方會寫目前在哪個車廂。"""
        if not self.respond.home(40):
            return False
        lay, u, k = self.body.layout, self.body.layout.unit, 1 if self.body.layout.name == "touch" else 1.5
        view = self.body.look()
        return any(W.TRAIN.match(fold(t.text)) for t in view.read((lay._x("L", 20 * k), 0, lay._x("L", 330 * k), 44 * u)))

    # ---- 1 和 2：地圖上標得出來的 ----

    def hunt(self, world, end):
        """一個接一個開地圖上標出來的寶箱。回傳 done（這一區開完了）或 left（沒有小道具，或標出來的過不去）。"""
        missed = 0
        while clock.now() < end and missed < 3 and self.losses < 2:
            self.chart.open()
            learned = bool(self.memo.get("chest"))
            before = [] if learned else list(self.chart.survey())     # 還不知道圖示長什麼樣子，就比前後差在哪
            found = learned and not missed and self._look_for(before)
            if not found:
                way = self.mark(world)
                if way in ("none", "done"):
                    return "left" if way == "none" else "done"
                self.chart.open()
                found = self._look_for(before)
            if found and self._track(*found) and self.fetch():
                missed = 0
            else:
                missed += 1
                self.respond.home(40)
        return "left"

    def _look_for(self, before):
        """在地圖上找寶箱標記，回傳 (畫面, [位置])，畫面停在看得到它的地方。"""
        if self.body.button(self.body.look(), W.TRACK, .3):      # 用完小道具，說明欄已經打開了
            return self.body.view, []
        for number, view in enumerate(self.chart.survey()):
            spots = self.chart.known("chest", view)
            if not spots and number < len(before):
                spots = self.chart.fresh(before[number], view)
            if spots:
                return view, spots
        return None

    def _track(self, view, spots):
        """點地圖上的標記並追蹤，人會被傳送到附近。"""
        body = self.body
        if not spots:
            return self.chart.press(W.TRACK)
        for spot in spots:
            body.tap(spot)
            body.sleep(.9)
            seen = body.look()
            self.run.keep(seen, "地圖標記")
            if not body.button(seen, W.TRACK, .3):
                continue
            if seen.has(W.TREASURE):
                self.chart.learn("chest", view, spot)
            return self.chart.press(W.TRACK)
        return False

    def mark(self, world):
        """用尋寶小道具標一個。回傳 ok、done（這一區都開完了）、none（沒有小道具）。"""
        if world in self.no_gadget or not self._pick_gadget(world):
            self.no_gadget.add(world)
            self.respond.home(40)
            return "none"
        body = self.body
        button = body.button(body.look(), W.USE, .4)
        if not button:
            self.respond.home(40)
            return "none"
        body.tap(button)
        for _ in range(5):
            view = body.look()
            if view.has(W.NO_TREASURE):
                self.run.say("這一區的普通戰利品都開完了")
                self.respond.home(40)
                return "done"
            yes = body.button(view, W.CONFIRM)
            if yes and body.button(view, W.CANCEL):
                body.tap(yes)
            body.sleep(.35)
        return "ok"

    def _pick_gadget(self, world):
        """打開背包，選到這個世界的尋寶小道具。"""
        body = self.body
        for attempt in range(2):
            if world not in self.memo["gadgets"]:
                if attempt or self.memo.get("looked") == clock.today() or not self._open_bag():
                    return False
                try:
                    self._look_bag()
                except Stuck as problem:             # 找到一半背包被關掉：下次再從頭找
                    self.run.say(f"背包沒看完（{problem}）")
                    self.memo.pop("looked", None)
                    return False
                continue
            if not self._open_bag():
                return False
            try:
                for x, y in self.memo["gadgets"][world]:
                    body.aim((x * body.layout.w, y * body.layout.height))
                    body.sleep(.8)
            except Stuck:
                return False
            if world in self._gadget_of(body.look()):
                return True
            self.memo["gadgets"].clear()             # 背包多了東西，位置變了，重新找一次
            self.memo.pop("looked", None)
        return False

    def _open_bag(self):
        if not self.respond.home(40):
            return False
        self.body.hands.open("bag")
        if not self.body.until(lambda v: v.map is None and v.close is not None, 5):
            return False
        self.body.sleep(.8)
        return True

    @staticmethod
    def _gadget_of(view):
        """右邊說明欄寫的是哪個世界的尋寶小道具；不是小道具回傳空的。"""
        lay, k = view.layout, 1 if view.layout.name == "touch" else 1.5
        whole = "".join(fold(t.text) for t in view.read((lay._x("R", 862 * k), 70 * lay.unit, view.w, 600 * lay.unit)))
        # 說明寫「尋寶小道具，使用後可以在某世界的地圖中顯示 1 個普通戰利品」；辨識偶爾錯字，所以看幾個特徵
        if "战利品" not in whole or not ("小道具" in whole or "地图" in whole):
            return []
        return [name for name, keys in W.WORLDS.items() if any(key in whole for key in keys)]

    @staticmethod
    def _blank(view, x, y):
        """背包裡這一格是不是空的：沒有東西的地方只有模糊的底色。"""
        u = view.layout.unit
        part = view.crop((x - 34 * u, y - 34 * u, x + 34 * u, y + 46 * u)).astype(np.float32).mean(2)
        return part.size == 0 or float(part.std()) < 12

    def _look_bag(self):
        """把背包裡各世界的小道具在哪一頁、哪一格記下來。一天最多找一次，之後直接點。"""
        body, lay, u = self.body, self.body.layout, self.body.layout.unit
        k = 1 if lay.name == "touch" else 1.5
        self.run.say("在背包裡找尋寶小道具（只有第一次要找）")
        self.memo["looked"] = clock.today()
        # 手機的分頁在左邊一整排、電腦的在上面；位置不一定，逐格點點看頁名有沒有變
        if lay.name == "touch":
            tabs = [(lay._x("L", 58), (121 + 90 * n) * u) for n in range(7)]
            columns, rows = [lay._x("L", 199) + 104 * u * n for n in range(8)], range(148, 600, 124)
        else:
            tabs = [(lay._x("C", lay.width * (.32 + .037 * n)), 43 * u) for n in range(11)]
            left, right = lay._x("L", 96 * k), lay._x("R", 846 * k)
            columns, rows = [left + 80 * u * n for n in range(int((right - left) / (80 * u)) + 1)], range(140, 620, 88)
        titles = set()
        for tab in tabs:
            body.aim(tab)
            body.sleep(.6)
            name = fold(body.look().title())
            if name in titles or any(word in name for word in ("光锥", "遗器", "素材", "材料")):
                titles.add(name)
                continue
            titles.add(name)
            self.run.keep(body.view, "背包")
            last = None
            for y in rows:
                changed = False
                for x in columns:
                    if lay.name == "touch" and self._blank(body.view, x, y * u):
                        break                            # 這一格是空的，後面也不會有東西了
                    body.aim((x, y * u))
                    body.sleep(.3)
                    view = body.look()
                    for world in self._gadget_of(view):
                        # 點到空格時說明欄不會變，所以只記第一次看到的位置
                        self.memo["gadgets"].setdefault(world, [[round(float(v) / size, 4) for v, size in zip(p, (lay.w, lay.height))]
                                                                for p in (tab, (x, y * u))])
                    now = view.joined((lay._x("R", 862 * k), 70 * u, lay.w, 200 * u))
                    changed, last = changed or now != last, now
                if not changed:
                    break                                # 這一排都是空的
        self.run.say("找到的小道具：" + ("、".join(self.memo["gadgets"]) or "沒有"))

    # ---- 走過去開 ----

    def fetch(self, minutes=4):
        """跟著畫面上的距離走過去，把寶箱打開。"""
        body, quests, end = self.body, self.quests, clock.now() + minutes * 60
        self.walker.reset()
        quests.used.clear()
        spot, empty, near, opened = None, 0, 0, False
        while clock.now() < end:
            view = body.look()
            kind = self.respond.step(view)
            if kind is not None:
                if self._aside(kind, view):
                    return False
                continue
            if self.grab(view):
                opened, empty = True, 0
                continue
            mark = view.marker(spot)
            spot = mark[:2] if mark else None
            if not mark:
                body.hands.release()
                if opened:
                    return True
                empty += 1
                if empty > 5:
                    return False
                if empty == 3:
                    body.hands.turn(120)
                body.sleep(.6)
                continue
            empty = 0
            state = self.walker.step(view, mark)
            if state == "stuck":
                return opened
            if state == "near":
                near += 1
                if near % 4 == 1:
                    body.hands.press("attack")       # 有怪守著的話先打
                    body.sleep(1.2)
                else:
                    self.walker.nudge(near)
                if near > 10:
                    return opened
        return opened

    def _aside(self, kind, view):
        """路上跳出別的畫面。回傳 True 代表這一區先不要待了。"""
        if kind == "page":
            self.body.back(view)
            self.body.sleep(.8)
        elif kind == "terms":
            self.respond.leave_to_player()
        elif kind == "lost":
            self.losses += 1
            if self.losses >= 2:
                self.run.say("這一區的怪打不過，換下一區")
        return self.losses >= 2

    def grab(self, view):
        """右邊有寶箱可以開就開。"""
        for text in self.quests.prompts(view):
            key = fold(text.text)
            if W.TREASURE.match(key) or W.OPEN.match(key):
                running = getattr(self.body.hands, "sticking", False)
                self.body.hands.release()
                text = self.quests._stand_by(view, text, running)
                if not text:
                    return True                      # 跑過頭了，走回去也沒看到：不能算開了，下一輪再看
                before = self.quests.used.get(key, 0)
                self.quests._use(text)
                after = self.body.look()
                if after.map is None or not any(fold(t.text) == key and abs(t.y - text.y) < 8 for t in self.quests.prompts(after)):
                    self.opened += 1
                    self.quests.used[key] = before   # 真的開了，下一個同名的照樣可以開
                    self.run.say(f"開了 {self.opened} 個寶箱")
                return True
        return False

    # ---- 3：整區走一遍 ----

    def roam(self, seconds, left=0):
        """把走得到的地板都從旁邊經過一次。left 是地圖上寫還剩幾個，開夠了就不用再走。回傳 True 代表整區走完了。"""
        body, walker, atlas = self.body, self.walker, self.walker.atlas
        walker.reset()
        self.quests.used.clear()
        age, target, since, lost = None, None, 0, 0
        end, before = clock.now() + seconds, self.opened
        while clock.now() < end:
            if left and self.opened - before >= left:
                body.hands.release()
                self.run.say("這一區的寶箱都開完了")
                return True
            view = body.look()
            kind = self.respond.step(view)
            if kind is not None:
                if self._aside(kind, view):
                    return False
                continue
            atlas.follow(view.map)
            if atlas.age != age:                     # 第一次，或被傳到別的地方：重新開始記
                age, target = atlas.age, None
                self.near, self.dead = np.zeros_like(atlas.bump), np.zeros_like(atlas.bump)
            self._cover(atlas)
            if self.grab(view):
                continue
            # 走過了、發現那裡其實是牆外、或一直靠近不了，就換下一個
            stuck = target and (walker.fails > 5 or clock.now() - max(since, walker.since) > 9)
            if target is None or self.near[target[1], target[0]] or stuck or not self._floor(atlas, target):
                if stuck:
                    self._disc(self.dead, target, 8)
                target, since = self.frontier(atlas), clock.now()
                walker.best, walker.since, walker.fails, walker.point = 1e9, clock.now(), 0, None
                if target is None:
                    # 貼著牆站的時候小地圖會讀不出腳下的地板，所以先挪一步再看一次
                    lost += 1 if view.map.floor().sum() > 250 else .4
                    atlas.forget()
                    walker.nudge(int(clock.now() * 3))
                    if lost >= 3:
                        self.run.say("這一區走得到的地方都看過了")
                        return True
                    continue
                lost = 0
            state = walker.toward(view, target)
            if state == "stuck":
                self._disc(self.dead, target, 10)
                target = None
            elif state == "near":
                self._disc(self.near, target, 3)
                target = None
        body.hands.release()
        return False

    @staticmethod
    def _disc(mask, spot, radius):
        n = mask.shape[0]
        x, y = int(round(spot[0])), int(round(spot[1]))
        y1, y2, x1, x2 = max(0, y - radius), min(n, y + radius + 1), max(0, x - radius), min(n, x + radius + 1)
        ys, xs = np.mgrid[y1:y2, x1:x2]
        mask[y1:y2, x1:x2] |= (xs - x) ** 2 + (ys - y) ** 2 <= radius * radius

    @staticmethod
    def _floor(atlas, spot):
        x, y = spot
        return atlas.seen[y, x] < 3 or atlas.floor[y, x] > .5 * atlas.seen[y, x]

    def _cover(self, atlas):
        self._disc(self.near, (atlas.x, atlas.y), CLOSE_BY)

    def frontier(self, atlas, reach=230):
        """最近一個還沒從旁邊經過的地板。都走過了回傳 None。"""
        n = atlas.SIZE
        y1, y2, x1, x2 = max(1, atlas.y - reach), min(n - 1, atlas.y + reach), max(1, atlas.x - reach), min(n - 1, atlas.x + reach)
        part = slice(y1, y2), slice(x1, x2)
        floor = (atlas.floor[part] > .5 * np.maximum(atlas.seen[part], .5)) & ~atlas.bump[part]
        todo = floor & ~self.near[part] & ~self.dead[part]
        wave = np.zeros_like(floor)
        i, j = atlas.y - y1, atlas.x - x1
        wave[max(0, i - 1):i + 2, max(0, j - 1):j + 2] = True
        if not (wave & floor).any():                 # 貼著牆站、或位置差了幾格，腳下會讀成牆：改從最近的地板找起
            top, side = max(0, i - 9), max(0, j - 9)
            ys, xs = np.nonzero(floor[top:i + 10, side:j + 10])
            if len(ys):
                k = int(((ys + top - i) ** 2 + (xs + side - j) ** 2).argmin())
                wave[ys[k] + top, xs[k] + side] = True
        hits, more = None, 0
        while True:
            grown = wave.copy()
            grown[1:] |= wave[:-1]
            grown[:-1] |= wave[1:]
            grown[:, 1:] |= wave[:, :-1]
            grown[:, :-1] |= wave[:, 1:]
            grown &= floor | wave
            if hits is None and (grown & todo).any() or hits is not None:
                hits, more = grown & todo, more + 1
                if more > CLOSE_BY:                  # 再往裡面一點，免得只擦到邊
                    break
            if (grown == wave).all():
                break
            wave = grown
        if hits is None:
            return None
        ys, xs = np.nonzero(hits)
        # 零碎的一兩格是讀圖的誤差，不用特地去
        table = np.zeros((hits.shape[0] + 1, hits.shape[1] + 1), np.int32)
        table[1:, 1:] = todo.cumsum(0).cumsum(1)
        a, b = np.clip(ys - 4, 0, None), np.clip(ys + 5, None, hits.shape[0])
        c, d = np.clip(xs - 4, 0, None), np.clip(xs + 5, None, hits.shape[1])
        count = table[b, d] - table[a, d] - table[b, c] + table[a, c]
        best = int(count.argmax())
        if count[best] < 14:
            self.dead[part] |= hits
            return self.frontier(atlas, reach) if (todo & ~hits).any() else None
        return int(xs[best]) + x1, int(ys[best]) + y1

    # ---- 換地區 ----

    def next_area(self):
        """這個世界裡下一個還沒跑過的地區；都跑過就換世界。"""
        for attempt in range(3):
            self.chart.open()
            view = self.chart.list()
            world = self.chart.world(view)
            before = None
            for _ in range(5):
                rows = self.chart.areas(view)
                for row in rows:
                    if self._skip_area(row.text) or W.TRAIN.match(fold(row.text)):
                        continue
                    if self.barren(world, row.text):
                        self.areas[row.text] = {"day": int(clock.today()), "open": 0, "skip": True}
                        continue
                    self.body.tap(row)
                    self.body.sleep(1.2)
                    self.body.still(2)
                    if self.tour and self.tour.enter(world, row.text) or self.chart.teleport():
                        self.place = row.text
                        return True
                    self.areas[row.text] = {"day": int(clock.today()), "open": 0, "skip": True}
                    self.chart.open()
                    view = self.chart.list()
                now = [t.text for t in rows]
                if now == before:
                    break
                before = now
                self.chart.scroll()
                view = self.body.look()
            if not self._next_world(world):
                return False
        return False

    def _skip_area(self, name):
        """REST 天內跑過的地區先不跑；名字差一兩個字也算同一個。"""
        seen = self.areas.get(name) or next((v for k, v in self.areas.items() if fold(k) == fold(name)), None)
        return bool(seen) and clock.today() - seen.get("day", 0) < self.REST

    def _next_world(self, world):
        """打開星軌航圖，換到下一個還沒跑過的世界。"""
        body = self.body
        done = self.worlds
        if world:
            done[world] = int(clock.today())
        before = body.look()
        button = before.find(W.WORLD_MAP)
        if button:
            body.tap(button)
        else:
            body.tap("stars")                    # 沒有字的話，是地圖下面那顆星球圖示
        body.sleep(1.8)
        view = body.still(2)
        self.run.keep(view, "星軌航圖")
        if not button and near(view.joined(), before.joined()) > .9:
            return False                         # 沒有打開
        for name, keys in W.WORLDS.items():
            if clock.today() - done.get(name, -99) < self.REST:
                continue
            text = next((t for t in view.texts if any(k in fold(t.text) for k in keys)), None)
            if text:
                done[name] = int(clock.today())
                body.tap(text)
                body.sleep(2)
                view = body.look()
                enter = None if self.chart.here(view) else body.button(view, W.ENTER_WORLD, .4)
                if enter:                        # 選了世界可能還要再按一次才會打開它的地圖
                    body.tap(enter)
                    body.sleep(2)
                return True
        return False

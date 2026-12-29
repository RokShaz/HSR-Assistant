"""鋤大地：照官方互動地圖上敵人的位置，一群一群走過去打。

走路、換地區、把遊戲地圖對到官方地圖都和開寶箱共用，不一樣的只有要去哪些點、到了做什麼、多久可以再去一次。
大世界的敵人每天重新出現，打過的記到今天，明天再打一輪。靠近界域定錨會補滿生命，連打幾場之後就先傳送再走。
沒有官方地圖的地區不去，免得在裡面亂繞。
"""
import math

from . import clock
from .explore import Treasure
from .tour import Tour

TIRED = 4              # 連打幾場就先回傳送點補血
BROKEN = 7             # 走不到的那一群，幾天後再試


class Rounds(Tour):
    """這一區有哪些敵人、打過了沒。"""

    OTHERWISE = "，先跳過這一區"

    def goals(self, sheet):
        return sheet.foes

    def _seen(self, sheet):
        return self.hunt.beaten.setdefault(str(sheet.number), {})

    def todo(self, sheet):
        seen, found = self._seen(sheet), []
        for foe in sheet.foes:
            day, result = seen.get(str(foe["id"]), (-99, ""))
            if clock.today() - day < (BROKEN if result == "far" else 1):
                continue
            foe.update(task=False)
            found.append(foe)
        return found

    def barren(self, world, area):
        """官方地圖上這一區沒有敵人，或查不到：不用去。"""
        points = [self.maps.points(number) for number, _ in self.maps.floors(world, area)]
        return not any(one["kind"] == "敵" for p in points if p for one in p)

    def outline(self, sheets, left):
        total = sum(len(s.foes) for s in sheets)
        return f"官方地圖上這一區有 {total} 群敵人，" + (f"今天還有 {left} 群要打" if left else "今天都打過了")

    def tell(self, foe, left):
        return f"去打敵人（這一層還有 {left} 群）"

    def swing(self, foe):
        return True

    def cheer(self, foe):
        pass                                                 # 每一場都在 met 裡算過了

    def weary(self):
        """連打好幾場了：用傳送的比較好，順便補血。"""
        return 90 if self.hunt.streak >= TIRED else 0

    def ride(self, sheet, anchor, opened=False):
        there = super().ride(sheet, anchor, opened)
        if there:
            self.hunt.streak = 0
        return there

    def patience(self):
        return 8

    def _got(self, sheet, here, foe):
        return False                                         # 路上順手開的寶箱，記在開寶箱那邊就好

    def met(self, sheet, here, foe):
        """剛剛打贏一場（敵人會追過來，不一定是要去的那一群）：把最近、還沒打過的那一群記成打過了。回傳是不是本來要去的那一群。"""
        self.hunt.beat()
        left = [f for f in sheet.foes if self._seen(sheet).get(str(f["id"])) != [int(clock.today()), "open"]]
        near = min(left, key=lambda f: math.dist((f["x"], f["y"]), here) - 10 * (f is foe), default=None)
        if near is None or math.dist((near["x"], near["y"]), here) > 60:
            return False
        self._mark(sheet, near, "open")
        return near is foe


class Patrol(Treasure):
    """一區一區打過去。memo 和開寶箱共用（地圖的比例、認得的圖示）；book 記哪一群今天打過了。"""

    REST = 1

    def __init__(self, body, quests, memo, maps, book):
        super().__init__(body, quests, memo, maps)
        self.beaten = book.setdefault("foes", {})
        self.areas, self.worlds = book.setdefault("areas", {}), book.setdefault("worlds", {})
        self.tour = Rounds(self, maps) if maps else None
        self.streak, self.past = 0, self.respond.fights - self.respond.losses

    @property
    def wins(self):
        """這次打贏幾場，路上自己撞上來的也算。"""
        return self.respond.fights - self.respond.losses - self.past

    def beat(self):
        self.streak += 1
        self.run.say(f"打贏 {self.wins} 場")

    def play(self, minutes):
        """打 minutes 分鐘，回傳打贏幾場。"""
        end = clock.now() + minutes * 60
        if not self.tour or not self.tour.maps.worlds():
            self.run.say("連不到官方互動地圖，不知道敵人在哪裡，先不鋤大地")
            return 0
        self.quests.untrack()
        while clock.now() < end:
            self.losses = 0
            aboard = self._aboard()
            self.chart.open()
            view = self.chart.list()
            world, area = self.chart.world(view), self.chart.current(view) or self.place
            if not aboard and not self.barren(world, area):
                self.run.say("鋤大地：" + (area or world))
                self.tour.area(world, area, end)
                if clock.now() >= end:
                    break
            self._done(area)
            if not self.next_area():
                self.run.say("到得了的地區今天都打過一輪了")
                break
        self.body.hands.release()
        return self.wins

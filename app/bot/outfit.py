from . import bench
from .bench import Unit
from .words import Words, fold

LIST, MAKE = Words("可合成清單"), Words("合成")
MOST = 3                   # 一個人最多穿三件
TURN = 16                  # 一輪最多弄幾次


class Outfit:
    def __init__(self, body):
        self.body, self.run = body, body.run
        self.fresh()

    def fresh(self):
        """新的一輪。"""
        self.moves, self.dull, self.turned = 0, 0, 0

    def step(self, view, seats):
        """棋盤看得清楚的時候做一件事，回傳 True；沒有可以做的回傳 False。"""
        goods = bench.items(view)
        if not goods or self.moves >= TURN:
            return False
        simple = [item for item in goods if not item.grand]
        if len(simple) >= 2 and self.dull < min(4, len(simple)):
            self.moves += 1
            return self._fuse(simple[self.dull], len(goods))
        grand = next((item for item in goods if item.grand), None)
        people = self._people(view, seats)
        if not grand or self.turned >= min(3, len(people)):
            return False
        self.moves += 1
        seat = people[self.turned]
        if self.body.drag(*grand.spot, *seat.spot, .65):
            self.body.sleep(1.3)
            if len(bench.items(self.body.look())) < len(goods):
                self.run.say("幫場上的人穿上裝備")
                self.turned = 0
            else:
                self.turned += 1                     # 不滿足穿戴條件，或已經穿滿：換下一個人
        return True

    @staticmethod
    def _people(view, seats):
        """誰先穿：前台的、星星多的先，集中給同一個人，穿滿三件再換下一個。"""
        on = [(seat, bench.worn(view, seat)) for seat in seats if isinstance(seat.unit, Unit)]
        on = [(seat, n) for seat, n in on if n < MOST]
        return [seat for seat, n in sorted(on, key=lambda a: (a[0].side != "前", -a[0].unit.stars, -a[1], a[0].spot[0]))]

    def _fuse(self, item, count):
        """點一件簡易裝備，照白框的那一列合成。沒有能合的就記下來，換下一件。"""
        body = self.body
        if not body.tap(item.spot, expect=False):
            return True
        view = body.until(lambda v: v if v.find(LIST) else None, 4)
        title = view and view.find(LIST)
        rows = bench.recipes(view, title) if title else []
        if not rows:
            self.dull += 1
            self._close(view)
            return True
        body.tap((rows[0][0] + 50 * view.layout.unit, rows[0][1]), expect=False)
        made = body.until(lambda v: next((t for t in v.texts if MAKE.match(fold(t.text)) and t.y > v.h * .7), None), 4)
        if made and body.tap(made, expect=False):
            body.sleep(1.2)
            view = body.look()
            if not view.find(LIST) and len(bench.items(view)) < count:
                self.run.say("合成一件進階裝備")
                self.dull = 0
                return True
        self.dull += 1
        self._close(body.look())
        return True

    def _close(self, view):
        """點棋盤中間的空白處把說明收起來，那裡沒有格子也沒有按鈕。"""
        if view and view.find(LIST):
            self.body.tap((view.layout._x("C", 440), 345 * view.layout.unit), expect=False)
            self.body.sleep(.8)

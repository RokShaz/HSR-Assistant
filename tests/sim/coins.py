from hub import *


class CoinsHome(Page):
    """活動裡面的入口。有存著的進度就從那一輪接著打。"""
    def __init__(self, g, e): super().__init__(g); self.e = e; self.title = ('常時傳略', e.name)
    def draw(self, g):
        c = self.base(g); c.text(c.X('L', 200), 300, '組一隊人，一輪一輪打下去。', 20)
        c.button(c.X('R', 1100), 655, '開始挑戰', self.go); return c
    def go(self):
        g = self.g; old = getattr(g, 'match', None); g.note('續局' if old else '開局'); g.match = old or Board(g, self.e); g.scene = g.match


class Board:
    """前排四格、後排六格、候補九格。每一輪多一個上場名額，也多給一位候補。"""
    ROUNDS = 4
    def __init__(self, g, e):
        self.g, self.e, self.round, self.limit = g, e, 1, 3; self.field = {('前', 1), ('前', 2)}; self.bench = {3, 5}; self.shop = True; self.hero = False
    def spots(self, c): return {**{('前', i): (c.X('C', 640+(i-1.5)*101), 266) for i in range(4)}, **{('後', i): (c.X('C', 640+(i-2.5)*103), 450) for i in range(6)}}
    @staticmethod
    def face(c, x, y): c.d.rectangle((x-34, y-34, x+34, y+34), fill=(58, 46, 70)); c.d.rectangle((x-34, y-34, x, y+34), fill=(206, 196, 190))
    def draw(self, g):
        c = Canvas(g, '#252469'); m = g.w/2; self.c = c; need = self.round in g.halos and not self.hero
        c.text(m-349, 21, '備戰階段', 20, anchor='mm'); c.text(m, 385, '後台區域', 18, anchor='mm'); c.text(m-14, 162, f'{len(self.field)}/{self.limit}', 26, bold=True, anchor='mm')
        c.d.polygon([(c.X('L', 34), 37), (c.X('L', 54), 25), (c.X('L', 54), 49)], fill='white'); c.spot(c.X('L', 46), 37, 20, self.leave)      # 真手機：門的圖示在 (110, 37)，左邊留白 64
        for key, (x, y) in self.spots(c).items():
            c.d.rectangle((x-36, y-36, x+36, y+36), fill=(37, 36, 105), outline=(60, 62, 140))
            if key in self.field: self.face(c, x, y)
        for i in range(9):
            x = c.X('C', 206+104*i); c.d.rectangle((x-36, 560, x+36, 632), fill=(30, 30, 80))
            if i in self.bench:
                self.face(c, x, 596); c.d.rectangle((x+20, 552, x+43, 580), fill=(18, 18, 18)); c.d.rectangle((x+26, 556, x+35, 566), fill=(235, 235, 235))
                for k in range(2): c.d.rectangle((x-12+k*12, 626, x-5+k*12, 633), fill=(250, 210, 120))
        if self.shop:
            for k in range(5): x = c.X('R', 700+k*112); c.d.rectangle((x-50, 200, x+50, 330), fill='#3a3f86'); c.text(x, 236, str(k % 3+1), 20, anchor='mm', act=lambda: g.note('買了'))
            c.button(g.w-228, 656, '收起', lambda: setattr(self, 'shop', False), 110)
        else: c.button(g.w-225, 655, '商店', lambda: setattr(self, 'shop', True), 110)
        c.button(g.w-130, 480, '選擇主角' if need else '出戰', (lambda: setattr(g, 'scene', Hero(g, self))) if need else self.fight, 150)
        return c
    def drag(self, dx, dy, x, y):
        spots = self.spots(self.c); i = next((i for i in self.bench if abs(x-self.c.X('C', 206+104*i)) < 40 and abs(y-596) < 40), None)
        to = next((k for k, (a, b) in spots.items() if abs(x+dx-a) < 45 and abs(y+dy-b) < 45), None)
        if i is None or to is None or to in self.field or len(self.field) >= self.limit: self.g.note('拖空了'); return
        self.bench.discard(i); self.field.add(to); self.g.note('補位', len(self.field))
    def leave(self):
        g = self.g
        def away(what): g.popup = None; g.scene = None; g.note(what)
        g.popup = Popup('是否中斷挑戰並保存當前進度？', lambda: away('暫離'), lambda: (setattr(g, 'match', None), away('放棄')), ('暫時離開', '放棄並結算'))
    def fight(self):
        g = self.g
        if len(self.field) < self.limit: g.popup = Popup('可出戰角色人數未達上限，是否確認出戰？', lambda: (setattr(g, 'popup', None), g.note('缺人出戰'), self.go()), lambda: setattr(g, 'popup', None)); return
        self.go()
    def go(self): g = self.g; g.note('出戰', self.round); g.scene = Fight(g, 8, lambda: setattr(g, 'scene', Income(g, self))); g.scene.quiet = True
    def next(self):
        g = self.g; self.round += 1; self.hero = False; self.shop = self.round % 2 == 1; self.limit += 1; self.bench.add(min(set(range(9))-self.bench))
        if self.round > self.ROUNDS: self.e.left = 0; g.match = None; g.note('領', self.e.name, 0); g.scene = Got(g, None); return
        g.scene = Armory(g, self)


class Armory:

    def __init__(self, g, b): self.g, self.b = g, b
    def draw(self, g):
        c = Canvas(g, '#252469'); m = g.w/2
        c.d.rectangle((m-520, 5, m+520, 390), fill='#17364b', outline='#4d8ba1', width=2)
        # 真畫面中央面板半透明，背後的兩個備戰標記仍讀得到；假的色塊是實心，所以最後重畫一次。
        c.text(m-349, 38, '備戰階段', 20, anchor='mm'); c.text(m, 385, '後台區域', 18, anchor='mm')
        c.text(m, 34, '簡易武裝箱', 25, bold=True, anchor='mm'); c.text(m, 66, '請選擇1個', 20, anchor='mm')
        for x, name in zip((m-315, m-105, m+105, m+315), ('生命之花', '幸運星', '光能電池', '乙太鑽頭')):
            c.d.rectangle((x-82, 120, x+82, 285), fill='#2b8799', outline='#d4eee8', width=2)
            c.text(x, 245, name, 20, anchor='mm')
            c.text(x, 315, '查看詳情', 18, anchor='mm')
            c.spot(x, 202, 78, self.pick)
        return c
    def pick(self): self.g.note('免費武裝', 1); self.g.scene = self.b


class Income:
    def __init__(self, g, b): self.g, self.b = g, b
    def draw(self, g):
        c = Canvas(g, '#1a1c3c'); m = g.w/2; c.text(m, 105, '挑戰成功', 40, '#f0d9a0', True, 'mm'); c.text(m, 300, '金幣收入總覽', 24, anchor='mm'); c.button(m, 640, '繼續挑戰', self.b.next); return c


class Hero:
    """選主角和光環。沒有選之前「確認」按了沒用；只有玩家會選（pick）。"""
    def __init__(self, g, b): self.g, self.b, self.done, self.age = g, b, False, 0
    def draw(self, g):
        c = Canvas(g, '#20235a'); m = g.w/2; c.text(m, 55, '選擇一個角色獲得主角光環', 24, bold=True, anchor='mm'); c.text(g.w-187, 38, '返回備戰介面', 18, anchor='mm', act=lambda: setattr(g, 'scene', self.b))
        for x, y, t in ((m-450, 458, '適配角色'), (m+440, 458, '適配角色'), (m-410, 554, '重置'), (m+497, 556, '重置')): c.text(x, y, t, 18, anchor='mm', act=(lambda: g.note('重置')) if t == '重置' else None)
        if not self.done: c.text(m-7, 608, '尚未選擇主角角色和光環', 18, anchor='mm')
        c.button(m, 658, '確認', self.sure); return c
    def pick(self): self.done = True; self.g.note('玩家選好')
    def sure(self):
        if not self.done: self.g.note('亂按確認'); return
        self.b.hero = True; self.g.scene = self.b


def coins(g, *rounds, left=300, name='貨幣戰爭', timed=False):
    """rounds：第幾輪要選主角。timed：放在旅程焦點。真的遊戲裡，「星際和平盛典：成名之路」這種限時活動點進去就是貨幣戰爭。"""
    g.halos = set(rounds); g.match = None
    if timed: e = Limited(name, '5天8小時', left, kind='coins'); g.timed_all = [e, *g.timed_all]
    else: e = Event(name, '組隊經營，一路打到最後', '戰鬥|約1小時', left, kind='coins'); g.events_all = [e, *g.events_all]
    return e

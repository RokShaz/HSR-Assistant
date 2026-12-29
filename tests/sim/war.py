import zlib
from hub import *

POOL = {1: ('三月七（存護）', '娜塔莎', '黑塔', '桑博', '虎克', '艾絲妲', '青雀', '雪衣'), 2: ('白露', '停雲', '玲可', '素裳', '流螢', '知更鳥', '寒鴉'),
        3: ('鏡流', '姬子', '克拉拉', '布洛妮婭', '符玄', '羅剎'), 4: ('銀狼', '黃泉', '花火', '黑天鵝'), 5: ('景元', '阿格萊雅', '遐蝶')}
NEED = {3: 6, 4: 10, 5: 16, 6: 24, 7: 36, 8: 48, 9: 99}
bare = lambda name: name.split('（')[0]
SIMPLE = {'裝甲': '#7d74b8', '手槍': '#4a3f8c', '星星': '#f2d83a', '電池': '#9a95b0', '鑽頭': '#6fa8c9'}      # 簡易裝備；兩件合成一件進階的，名字寫成「裝甲+星星」


class Unit:
    """side：0 前後台都能站、1 只能前台、2 只能後台。wear：身上的裝備。"""
    def __init__(self, name, cost, star=1): self.name, self.cost, self.star, self.wear = name, cost, star, []
    @property
    def side(self): return zlib.crc32(self.name.encode()) % 3
    @property
    def power(self): return self.cost*3**(self.star-1)*(1+.3*len(self.wear))


class Coach:

    TEAL = (70, 240, 205)
    def __init__(self, g, under, at, say, then=None): self.g, self.under, self.at, self.say, self.then = g, under, at, say, then
    def draw(self, g):
        c = self.under.draw(g); hot, full = c.hot, c.im.copy(); c.im.paste(Image.fromarray((np.asarray(full)*.32).astype('uint8'))); c.hot = []; m = g.w/2
        x, y = (m, 177) if self.at is None else (m, 420 if self.at(c)[3] < 330 else 200)
        c.d.rectangle((x-270, y-35, x+270, y+35), fill='#0b1416', outline=(60, 190, 160), width=2); c.text(x, y, self.say, 18, '#57e0c0', anchor='mm')
        if self.at is None: c.hot.append(((0, 0, g.w, 720), self.done)); return c
        a, b, e, f = map(int, self.at(c)); c.im.paste(full.crop((a, b, e, f)), (a, b))
        for out, wide in ((4, 5), (12, 4)): c.d.rectangle((a-out, b-out, e+out, f+out), outline=self.TEAL, width=wide)
        act = next(act for (x1, y1, x2, y2), act in reversed(hot) if x1 <= (a+e)/2 <= x2 and y1 <= (b+f)/2 <= y2)
        c.hot.append(((a, b, e, f), lambda: (self.done(), act()))); return c
    def done(self): g = self.g; g.note('教學', self.say); g.scene = self.under; self.then and self.then()
    def __getattr__(self, n): return getattr(self.under, n)


def taught(g, scene, *steps):
    """第一次玩（g.lesson）才有教學，一步接一步；不是第一次就直接進那一頁。steps：(哪一塊, 說明)。"""
    if not g.__dict__.get('lesson'): return scene
    def chain(k): return Coach(g, scene, *steps[k], then=(lambda: setattr(g, 'scene', chain(k+1))) if k+1 < len(steps) else None)
    return chain(0)


class Odd:

    def __init__(self, g, then): self.g, self.then = g, then
    def draw(self, g):
        c = g.match.draw(g); m = g.w/2; c.hot = [((0, 0, g.w, 720), lambda: (g.note('收起奇遇'), setattr(g, 'scene', self.then)))]; c.d.rectangle((0, 282, g.w, 462), fill='#4a2f7a')
        c.text(m-106, 227, '繃帶貓敲敲打打中！', 17, anchor='mm'); c.text(m-121, 315, '本局奇遇', 18, anchor='mm'); c.text(m+74, 351, '繃帶貓把所有補給階段【角色獎勵】替換為【武裝箱】', 17, anchor='mm'); c.text(m, 498, '點選空白處繼續', 18, anchor='mm'); return c


class Cheer:
    """一輪打完先播一段動畫，點一下會快一點，沒有點的話幾秒之後才換成收入總覽。"""
    def __init__(self, g, win, then): self.g, self.win, self.then, self.age = g, win, then, 0
    def tick(self, dt): self.age += dt; self.age > 7 and setattr(self.g, 'scene', self.then)
    def draw(self, g):
        c = Canvas(g, '#3a2f1a'); m = g.w/2; c.text(m, 105, '挑戰成功' if self.win else '挑戰失敗', 40, '#f0d9a0', True, 'mm'); c.text(m, 160, '火熱連勝', 16, anchor='mm'); c.d.rectangle((m-150, 320, m+150, 520), fill='#c79a3c'); c.text(m, 590, '100', 30, anchor='mm')
        c.text(m, 655, '點選空白加速', 17, anchor='mm'); c.hot.append(((0, 0, g.w, 720), lambda: (g.note('加速'), setattr(g, 'scene', self.then)))); return c


class WarHome(Page):
    """開局前的頁面：有存著的進度就接著打，沒有的話先按「開始」，再進標準博弈。g.season：這一季第一次進來，蓋著更新說明。"""
    def __init__(self, g, e): super().__init__(g); self.e, self.step = e, 0; self.title = ('貨幣戰爭', '入畫奇航')
    def draw(self, g):
        c = self.base(g); old = getattr(g, 'match', None); pts = g.__dict__.get('points')
        if pts and self.step == 0:          # 首頁左下角的積分（照電腦版的位置），點了可以領獎
            c.text(c.X('L', 100), 640, '積分', 17, act=lambda: setattr(g, 'scene', Prize(g, self))); c.text(c.X('L', 150), 665, f'{pts[0]}/{pts[1]}', 18)
        if self.step == 0: c.text(c.X('L', 163), 137, '下次擴充時間44天23小時', 15, anchor='mm'); c.text(c.X('R', 1125), 35, '更新內容', 17, anchor='mm'); c.button(c.X('R', 1004), 648, '繼續進度' if old else '開始「貨幣戰爭」', (lambda: (g.note('續局'), setattr(g, 'scene', old))) if old else (lambda: setattr(self, 'step', 1)), 260)
        else:
            c.text(c.X('L', 128), 131, '標準博弈', 20, anchor='mm'); c.text(c.X('L', 128), 292, '超頻博弈', 20, anchor='mm'); c.text(c.X('C', 467), 111, '標準博弈', 18, anchor='mm'); c.text(c.X('C', 497), 181, '啟航測試', 26, anchor='mm')
            c.text(c.X('C', 501), 375, '完成可獲得積分', 17, anchor='mm'); c.text(c.X('R', 1152), 374, '18000', 18, anchor='mm'); c.button(c.X('R', 1046), 638, '進入標準博弈', self.go, 230)
        if g.__dict__.get('season'):        # 叉叉在小視窗自己的右上角，按別的地方沒有用
            m = g.w/2; c.im.paste('#272a52', (0, 0, g.w, 720)); c.d.rectangle((m-467, 102, m+467, 611), fill='#15161e'); c.d.rectangle((m-467, 102, m+467, 170), fill='#4a4de0'); c.text(m-200, 137, '「貨幣戰爭·入畫奇航」賽季更新說明', 19, anchor='mm'); c.text(m+305, 137, '詳情', 15, anchor='mm')
            for k, t in enumerate(('全新賽季帶來了全新主題玩法「奇遇」與「主角光環」。', '對羈絆進行了全量重製，員工們的羈絆和費用也重新製作。', '還有全新裝備、投資環境與策略等待你選擇！')): c.text(m, 240+60*k, t, 17, anchor='mm')
            c.under = '#4a4de0'; c.poly('close', m+416, 139, 30, 30, 'white'); c.hot = []; c.spot(m+416, 139, 22, lambda: (g.note('關掉說明'), setattr(g, 'season', False)))
        return c
    def go(self):
        g = self.g; g.note('開局'); g.match = War(g, self.e); m = g.w/2
        board = lambda: setattr(g, 'scene', Odd(g, taught(g, g.match, (None, '點選空白處繼續'), (lambda c: (g.w-284, 630, g.w-170, 680), '角色和經驗都在這裡買'))))
        g.scene = Boss(g, lambda: setattr(g, 'scene', taught(g, Pick(g, '投資環境', 1, board, talk=0 if g.__dict__.get('lesson') else 2), (lambda c: (m-180, 105, m+180, 608), '來試試【連擊概念股】吧！'))))


class Boss:
    def __init__(self, g, then): self.g, self.then = g, then
    def draw(self, g):
        c = Canvas(g, '#1d2048'); m = g.w/2; c.text(m-265, 77, '本場對局頭目', 24, bold=True, anchor='mm')
        for x, t in ((-497, '赤月狩獵集團'), (-265, '紛爭前線軍團'), (-33, '凜冬經貿共同體')): c.d.rectangle((m+x-100, 120, m+x+100, 600), fill='#2b3070'); c.text(m+x, 475, '陣營', 16, anchor='mm'); c.text(m+x, 524, t, 18, anchor='mm')
        c.text(m+207, 433, '本局奇遇', 17, anchor='mm'); c.text(m+247, 481, '繃帶貓', 18, anchor='mm'); c.text(m+299, 550, '繃帶貓敲敲打打中！', 17, anchor='mm'); c.button(m+366, 656, '下一步', self.then, 300, 40); return c


class Pick:
    """整頁的選擇：點一張卡，「確認」才有用。talk：開頭有人說話，講完之前按什麼都沒用。"""
    XS = {1: (0,), 3: (-371, 0, 373), 5: (-492, -244, 0, 248, 494)}
    TEXT = {'投資環境': ('連擊概念股',), '請選擇投資策略': ('市場活力', '加油站', '人才大禮包'), '補給階段': ('幸運星', '量產型裝甲', '乙太鑽頭', '光能電池', '和平手槍')}
    MORE = {'加油站': '立刻獲得8枚金幣', '市場活力': '商店有機率出現二星角色', '人才大禮包': '發放12金幣的角色', '連擊概念股': '開局獲得連擊角色'}
    def __init__(self, g, title, n, then, talk=0): self.g, self.title, self.n, self.then, self.talk, self.on, self.age = g, title, n, then, talk, None, 0
    def draw(self, g):
        c = Canvas(g, '#22265c'); m = g.w/2; y = {'補給階段': 111}.get(self.title, 66); c.text(m, y, self.title, 26, bold=True, anchor='mm')
        low, high = {1: (112, 602), 3: (112, 552), 5: (190, 529)}[self.n]; w = {1: 170, 3: 170, 5: 112}[self.n]
        for k, (x, t) in enumerate(zip(self.XS[self.n], self.TEXT[self.title])):
            c.d.rectangle((m+x-w, low, m+x+w, high), fill='#39409a' if self.on == k else '#2c3178', outline='#f0d9a0' if self.on == k else '#4a50a0', width=3)
            c.text(m+x, low+170, t, 20, bold=True, anchor='mm'); c.text(m+x, low+230, self.MORE.get(t, '裝備'), 16, anchor='mm')
            c.hot.append(((m+x-w, low, m+x+w, high), lambda k=k: self.tap_card(k)))
            if self.n == 3: c.text(m+x, 589, '重置次數1', 16, anchor='mm')
        if self.n == 5: c.text(m+526, 609, f'已選擇{int(self.on is not None)}/1', 16, anchor='mm')
        c.button(m+540 if self.n == 5 else m, 657, '確認', self.sure, 190, fill='#e6e2dc' if self.on is not None else '#777')
        if self.talk: c.hot = []; c.d.rectangle((0, 560, g.w, 720), fill='#0c0d1c'); c.text(m, 610, '歡迎來到貨幣戰爭！', 22, anchor='mm'); c.poly('next', m, 690, 18, 10, '#f0c45c'); c.hot.append(((0, 0, g.w, 720), lambda: setattr(self, 'talk', self.talk-1)))
        return c
    def tap_card(self, k): self.on = k
    def sure(self):
        if self.on is None: self.g.note('沒選就確認'); return
        t = self.TEXT[self.title][self.on]; self.g.note('選了', self.title, t)
        if t == '加油站': self.g.match.gold += 8
        self.then()


class Tips:
    """攻略頁：三個推薦的攻略，套用以後商店和候補席會有記號。右上角的箭頭回棋盤。"""
    def __init__(self, g, b): self.g, self.b = g, b
    def draw(self, g):
        c = Canvas(g, '#2a2a78'); L, R = lambda x: c.X('L', x), lambda x: c.X('R', x); c.text(L(119), 23, '貨幣戰爭', 14, anchor='mm'); c.text(L(108), 47, '攻略', 20, anchor='mm')
        for x, t in ((137, '推薦攻略'), (350, '熱門攻略'), (562, '收藏(0/20)')): c.text(L(x), 139, t, 18, anchor='mm')
        c.d.line((R(1219), 37, R(1243), 37), fill='white', width=4); c.spot(R(1231), 37, 24, lambda: setattr(g, 'scene', self.b))
        for k, t in enumerate(('【6連擊3奇獸花園】', '【7奇獸花園4連擊】', '【5小小巨人4連擊】')):
            y = 199+190*k; on = self.b.tips == k; c.d.rectangle((L(34), y-20, R(1238), y+152), fill='#3b3b9a' if on else '#1b1b33'); c.text(L(120), y, t, 18); c.text(R(1166), y, '套用中' if on else '8.6K', 15, anchor='mm')
            c.button(R(1026), y+98, '儲存陣容', lambda: g.note('存陣容'), 126, 34); c.button(R(1166), y+98, '取消套用' if on else '套用攻略', lambda k=k, on=on: (setattr(self.b, 'tips', None if on else k), g.note('取消攻略' if on else '套用攻略', k)), 126, 34, fill='#444' if on else '#e6e2dc')
        return c


class War:
    """前排四格、後排六格、候補九格。等級就是能上場的人數。打贏會掉晶礦，點了才收得到：金幣、角色或武裝箱。
    BOOK：第一個推薦攻略的角色（橘色記號）；KIN：羈絆對得上的（藍色記號）。"""
    BOOK, KIN = ('三月七（存護）', '雪衣', '知更鳥', '鏡流', '黃泉', '阿格萊雅'), ('娜塔莎', '白露', '符玄', '花火')
    GRID = [(x, y) for y in (209, 273, 337, 401) for x in (1218, 1152, 1086, 1020)]
    ORBS = ((1036, 252), (1013, 200), (1096, 208), (1135, 228), (1058, 252), (1104, 261), (1126, 192), (1186, 218), (1192, 244), (1030, 142), (1070, 88), (1180, 271))
    def __init__(self, g, e, rounds=0):
        self.g, self.e, self.last = g, e, rounds or g.__dict__.get('rounds', 6); self.round, self.level, self.exp, self.gold, self.hp = 1, 3, 0, 10, 100
        self.field, self.bench, self.shop, self.hero, self.box, self.rolls, self.orbs = {}, [None]*9, False, False, False, 1, []; self.deal()
        self.tips, self.goods, self.look = None, ['鑽頭'], None        # 套用了第幾個攻略；右邊格子裡的裝備；打開了哪一件的說明 (第幾件, 要合成的另一件)
    def deal(self):
        odds = [max(5, 75-self.level*9), 20+self.level*2, 5+self.level*3, self.level*2, max(0, self.level*2-8)]
        self.offers = [(lambda cost: (self.g.rng.choice(POOL[cost]), cost))(self.g.rng.choices((1, 2, 3, 4, 5), odds)[0]) for _ in range(5)]
    # ---- 位置 ----
    def seats(self, c): return {**{('前', i): (c.X('C', 640+(i-1.5)*101), 266) for i in range(4)}, **{('後', i): (c.X('C', 640+(i-2.5)*103), 450) for i in range(6)}}
    @staticmethod
    def face(c, x, y, unit=None):
        """每個人的頭像不一樣：九塊顏色照名字決定，左上一定有亮的。"""
        n = zlib.crc32((unit.name if unit else '').encode()); c.d.rectangle((x-34, y-34, x+34, y+34), fill=(58, 46, 70))
        for k in range(9):
            a, b = x-34+23*(k % 3), y-34+23*(k//3); v = (n >> (3*k)) & 7; c.d.rectangle((a, b, a+22, b+22), fill=(206, 196, 190) if k == 4 or v > 5 else (40+25*(v & 1), 40+30*(v >> 1 & 1), 60+40*(v >> 2)))
    @staticmethod
    def stars(c, x, y, n):
        for k in range(n): c.d.rectangle((x-3+12*k-6*(n-1), y, x+4+12*k-6*(n-1), y+7), fill=(250, 210, 120))
    def sign(self, name): return 0 if self.tips is None else 2 if name in self.BOOK else 1 if name in self.KIN else 0
    @staticmethod
    def badge(c, x, y, sign):
        """攻略的記號：深色的圓，中間橘色或藍色的書。"""
        if sign: c.d.ellipse((x-13, y-13, x+13, y+13), fill=(16, 18, 30), outline=(200, 120, 30) if sign == 2 else (50, 110, 200)); c.d.rectangle((x-6, y-6, x+6, y+6), fill=(235, 140, 30) if sign == 2 else (60, 130, 235))
    # ---- 畫面 ----
    def draw(self, g):
        c = Canvas(g, '#252469'); m = g.w/2; self.c = c; need = self.round in g.halos and not self.hero
        c.text(m-349, 21, '備戰階段', 20, anchor='mm'); c.text(m, 385, '後台區域', 18, anchor='mm'); c.text(m-14, 162, f'{len(self.field)}/{self.level}', 26, bold=True, anchor='mm')
        c.d.polygon([(c.X('L', 34), 37), (c.X('L', 54), 25), (c.X('L', 54), 49)], fill='white'); c.spot(c.X('L', 46), 37, 20, self.leave)
        for k in self.orbs:
            x, y = c.X('C', self.ORBS[k][0]-140), self.ORBS[k][1]; r = 13 if k > 5 else 22; c.d.ellipse((x-r, y-r, x+r, y+r), fill=(165, 165, 172) if k > 5 else (45, 125, 250), outline=(200, 225, 255)); c.spot(x, y, r, lambda k=k: self.pick(k))
        for k, x in enumerate((1022, 1086, 1150, 1215)): c.d.rectangle((c.X('R', x)-9, 26, c.X('R', x)+9, 46), outline='white', width=2)
        c.spot(c.X('R', 1022), 36, 22, lambda: (g.note('開攻略'), setattr(g, 'scene', Tips(g, self))))
        for key, (x, y) in self.seats(c).items():
            c.d.rectangle((x-36, y-36, x+36, y+36), fill=(37, 36, 105), outline=(60, 62, 140)); unit = self.field.get(key)
            if unit:
                self.face(c, x, y, unit); self.stars(c, x, y+27, unit.star)
                for k in range(len(unit.wear)): a = x-14+29*k-14.5*(len(unit.wear)-1); c.d.rectangle((a, y+41, a+27, y+69), fill=(205, 175, 120), outline=(120, 100, 70))
        for k, (x, y) in enumerate(self.GRID):
            if k >= len(self.goods): break
            x, t = c.X('R', x), self.goods[k]; big = '+' in t; r = 29 if big else 30
            c.d.rectangle((x-r, y-r, x+r, y+r), fill=SIMPLE[t.split('+')[0]] if big else (18, 18, 24), outline=(226, 204, 125) if big else (152, 147, 158), width=3); c.d.ellipse((x-14, y-14, x+14, y+14), fill=SIMPLE[t.split('+')[-1]]); c.spot(x, y, 30, lambda k=k: setattr(self, 'look', (k, None)))
        for k, x in enumerate((1218, 1152)): c.d.polygon([(c.X('R', x)-24, 137), (c.X('R', x), 113), (c.X('R', x)+24, 137), (c.X('R', x), 161)], fill=('#c8961e', '#b4551e')[k]); c.spot(c.X('R', x), 137, 24, lambda: g.note('動了消耗品'))
        for i, unit in enumerate(self.bench):
            x = c.X('C', 206+104*i); c.d.rectangle((x-36, 560, x+36, 632), fill=(30, 30, 80))
            if unit == '箱': c.d.rectangle((x-32, 564, x+32, 628), fill=(70, 190, 215)); c.text(x, 621, '開啟', 16, anchor='mm'); c.spot(x, 596, 36, lambda i=i: (self.bench.__setitem__(i, None), setattr(self, 'box', True)))
            elif unit:
                self.face(c, x, 596, unit); self.stars(c, x, 626, unit.star); c.d.rectangle((x+20, 548, x+43, 576), fill=(18, 18, 18)); self.badge(c, x-30, 559, 0 if any(u.name == unit.name for u in self.field.values()) else self.sign(unit.name))
                for k, no in enumerate((2, 1)): c.d.rectangle((x+28, 552+10*k, x+37, 560+10*k), fill=(250, 250, 250) if unit.side != no else (40, 40, 40), outline=(190, 190, 190))      # 上面亮：能站前台；下面亮：能站後台
        c.button(g.w-130, 480, '選擇主角' if need else '出戰', self.choose if need else self.fight, 150)
        if self.shop:
            for k, x in enumerate((-394, -168, 58, 283, 507)):
                c.d.rectangle((m+x-97, 33, m+x+97, 258), fill='#0b0b12' if self.offers[k] is None else '#3a3f86', outline='#565cb0')
                if self.offers[k]:
                    name, cost = self.offers[k]; have = sum(u.name == name and u.star == 1 for u in self.units); any_ = any(u.name == name for u in self.units)
                    if any_: c.d.rectangle((m+x-99, 31, m+x+99, 260), outline=(205, 150, 90) if have >= 2 else (165, 165, 168), width=6)
                    self.badge(c, m+x-75, 60, self.sign(name)); c.text(m+x-92, 236, bare(name), 18); c.text(m+x+78, 236, str(cost), 18, anchor='mm')
                    c.hot.append(((m+x-97, 33, m+x+97, 258), lambda k=k: self.buy(k)))
            c.text(m+170, 307, '45% 33% 20% 2% 0%', 14, anchor='mm')
            c.d.ellipse((g.w-268, 365, g.w-178, 455), outline='#ccd', width=3); c.text(g.w-223, 400, '免費重置' if self.rolls else '重置', 17, anchor='mm'); c.text(g.w-223, 425, str(self.rolls or 2), 15, anchor='mm'); c.spot(g.w-223, 410, 45, self.reroll)
            c.d.rectangle((c.X('L', 172-g.pad), 526, c.X('L', 284-g.pad), 651), fill='#4a4fa8'); c.text(c.X('L', 228-g.pad), 548, '購買經驗', 17, anchor='mm'); c.text(c.X('L', 228-g.pad), 590, f'Lv.{self.level}', 22, anchor='mm'); c.text(c.X('L', 228-g.pad), 630, f'{self.exp}/{NEED[self.level]}', 16, anchor='mm'); c.hot.append(((c.X('L', 172-g.pad), 526, c.X('L', 284-g.pad), 651), self.learn))
        c.text(g.w-205, 610, str(self.gold), 22, '#f0d070', True, 'mm'); c.button(g.w-227, 655, '收起' if self.shop else '商店', lambda: setattr(self, 'shop', not self.shop), 110)
        if self.box:
            c.hot = []; c.d.rectangle((m-440, 60, m+540, 325), fill='#15172e'); c.text(m, 31, '簡易武裝箱', 24, bold=True, anchor='mm'); c.text(m+130, 31, '請選擇1個', 18)
            for k, (x, t) in enumerate(zip((-306, -66, 178, 418), ('生命之花', '幸運星', '光能電池', '乙太鑽頭'))):
                c.d.rectangle((m+x-105, 93, m+x+105, 283), fill='#3a3f86'); c.text(m+x, 255, t, 18, anchor='mm'); c.text(m+x, 309, '查看詳情', 15, anchor='mm'); c.hot.append(((m+x-105, 93, m+x+105, 283), lambda t=t: (setattr(self, 'box', False), self.goods.append(g.rng.choice(list(SIMPLE))), g.note('選了', '武裝箱', t))))
        if self.look: self.panel(c)
        return c
    def panel(self, c):
        """點一件裝備跳出來的說明。簡易的有「可合成清單」，現在就能合的那一列有白框；點了左邊再開一張，按「合成」。點旁邊就收起來。"""
        g, (k, mate) = self.g, self.look; t = self.goods[k]; m = c.X('R', self.GRID[k][0])-211; c.hot.append(((0, 0, g.w, 720), lambda: setattr(self, 'look', None)))
        c.d.rectangle((m-171, 92, m+171, 622), fill=(16, 17, 20)); c.text(m-90, 117, t, 20); c.hot.append(((m-171, 92, m+171, 622), lambda: None))
        if '+' in t: c.text(m, 434, '適配角色', 15, anchor='mm'); c.text(m, 523, '合成公式', 15, anchor='mm'); return
        c.text(m, 255, '可合成清單', 16, anchor='mm')
        for n, other in enumerate(SIMPLE):
            y = 308+67*n; can = other in self.goods[:k]+self.goods[k+1:]; c.text(m+30, y, f'{t}{other}', 18, anchor='lm')
            if can: c.d.rectangle((m-161, y-30, m+161, y+30), outline='white', width=3)
            c.hot.append(((m-161, y-30, m+161, y+30), lambda other=other: setattr(self, 'look', (k, other))))
        if mate is None: return
        a = m-352; c.d.rectangle((a-171, 92, a+171, 622), fill=(16, 17, 20)); c.text(a, 484, '合成公式', 15, anchor='mm'); can = mate in self.goods[:k]+self.goods[k+1:]
        if can: c.d.rounded_rectangle((a-160, 582, a+160, 608), 13, outline='#999', width=2); c.text(a, 595, '合成', 16, anchor='mm'); c.hot.append(((a-160, 582, a+160, 608), lambda: self.fuse(k, mate)))
    def fuse(self, k, mate):
        t = self.goods.pop(k); self.goods.remove(mate); self.goods.append(f'{t}+{mate}'); self.look = None; self.g.note('合成', t, mate)
    # ---- 操作 ----
    def choose(self):
        g = self.g; m = g.w/2; page = Halo(g, self)
        g.scene = taught(g, page, (lambda c: (m-538, 522, m-342, 580), '這一個沒有合適的人選，重置試試。'), (lambda c: (m-595, 90, m-305, 520), '點選卡片，選擇契合當下陣容的光環。')); g.lesson = False
    def buy(self, k):
        g = self.g; name, cost = self.offers[k]
        if cost > self.gold: g.note('錢不夠'); return
        twins = [u for u in self.units if u.name == name and u.star == 1]
        if None not in self.bench and len(twins) < 2: g.note('候補滿了'); return
        self.gold -= cost; self.offers[k] = None; g.note('買了', name, cost)
        if None in self.bench: self.bench[self.bench.index(None)] = Unit(name, cost)
        else: twins[0].star = 2; self.drop(twins[1])
        self.merge(name)
    @property
    def units(self): return [u for u in (*self.field.values(), *self.bench) if isinstance(u, Unit)]
    def pick(self, k):
        """點晶礦：金幣一定收得到；角色和武裝箱要候補席有空位。"""
        g = self.g; what = ('金幣', '角色', '金幣', '武裝箱')[(k+self.round) % 4]
        if what != '金幣' and None not in self.bench: g.note('候補滿了收不了'); return
        self.orbs.remove(k); g.note('晶礦', what)
        if what == '金幣': self.gold += 2
        elif what == '武裝箱': self.bench[self.bench.index(None)] = '箱'
        else: n = g.rng.choice(POOL[1]); self.bench[self.bench.index(None)] = Unit(n, 1); self.merge(n)
    def drop(self, unit):
        self.field = {k: u for k, u in self.field.items() if u is not unit}; self.bench = [None if u is unit else u for u in self.bench]
    def merge(self, name):
        for star in (1, 2):
            same = [u for u in self.units if u.name == name and u.star == star]
            while len(same) >= 3: keep = same[0]; keep.star += 1; [self.drop(u) for u in same[1:3]]; same = same[3:]; self.g.note('升星', name, keep.star)
    def reroll(self):
        if self.rolls: self.rolls -= 1; self.g.note('免費重置')
        elif self.gold >= 2: self.gold -= 2; self.g.note('花錢重置')
        else: return
        self.deal()
    def learn(self):
        if self.gold < 4: self.g.note('錢不夠'); return
        self.gold -= 4; self.gain(4); self.g.note('買經驗', self.level)
    def gain(self, n):
        self.exp += n
        while self.level < 9 and self.exp >= NEED[self.level]: self.exp -= NEED[self.level]; self.level += 1
    def drag(self, dx, dy, x, y):
        g = self.g
        if self.shop or self.box or self.look: g.note('蓋著還拖'); return
        i = next((i for i, u in enumerate(self.bench) if isinstance(u, Unit) and abs(x-self.c.X('C', 206+104*i)) < 40 and abs(y-596) < 40), None)
        to = next((k for k, (a, b) in self.seats(self.c).items() if abs(x+dx-a) < 45 and abs(y+dy-b) < 45), None)
        k = next((k for k, (a, b) in enumerate(self.GRID[:len(self.goods)]) if abs(x-self.c.X('R', a)) < 30 and abs(y-b) < 30), None)
        if k is not None and to in self.field:
            unit = self.field[to]
            if len(unit.wear) >= 3: g.note('穿不下'); return
            unit.wear.append(self.goods.pop(k)); g.note('穿上', unit.name, unit.wear[-1]); return
        if i is not None and y+dy > 520 and (x+dx > g.w-230 or x+dx < 230):
            unit = self.bench[i]; self.bench[i] = None; self.gold += unit.cost*3**(unit.star-1); g.note('賣了', unit.name, unit.star, self.sign(unit.name)); return
        if i is None or to is None: g.note('拖空了'); return
        unit = self.bench[i]
        if unit.side == (2 if to[0] == '前' else 1): g.note('站不了', unit.name, to[0]); return
        if to in self.field:
            if g.__dict__.get('no_swap'): g.note('不能交換'); return
            self.field[to], self.bench[i] = unit, self.field[to]; g.note('換人', unit.name); return
        if len(self.field) >= self.level: g.note('拖空了'); return
        self.field[to], self.bench[i] = unit, None; g.note('補位', len(self.field))
    def leave(self):
        g = self.g
        def away(what): g.popup = None; g.scene = None; g.note(what)
        g.popup = Popup('是否中斷挑戰並保存當前進度？', lambda: away('暫離'), lambda: (setattr(g, 'match', None), away('放棄')), ('暫時離開', '放棄並結算'))
    def fight(self):
        g = self.g
        if len(self.field) < self.level: g.popup = Popup('可出戰角色人數未達上限，是否確認出戰？', lambda: (setattr(g, 'popup', None), g.note('缺人出戰', len(self.field), self.level), self.go()), lambda: setattr(g, 'popup', None)); return
        self.go()
    @property
    def power(self): return sum(u.power for u in self.field.values())
    def go(self):
        g = self.g; win = self.power >= self.round*2.2; g.note('出戰', self.round, '贏' if win else '輸', self.power)
        g.scene = Fight(g, 8, lambda: setattr(g, 'scene', Cheer(g, win, Income(g, self, win)))); g.scene.quiet = True
    def next(self, win):
        g = self.g; self.goods += [g.rng.choice(list(SIMPLE)) for _ in range(2 if win else 1)]; del self.goods[16:]; self.gold += 5+min(5, self.gold//10)+win; self.gain(2); self.hp -= 0 if win else 12; self.round += 1; self.hero = False; self.rolls = 1; self.deal(); self.shop = g.rng.random() < .6
        free = [k for k in range(len(self.ORBS)) if k not in self.orbs]; self.orbs += g.rng.sample(free, min(len(free), 3 if win else 1))
        if self.round > self.last or self.hp <= 0: g.scene = Over(g, self, self.hp > 0); return
        back = lambda: setattr(g, 'scene', self); kind = self.round % 4
        if kind == 2: self.box = True; back()
        elif kind == 3: g.scene = Pick(g, '請選擇投資策略', 3, back)
        elif kind == 0: g.scene = Pick(g, '補給階段', 5, back)
        else: back()


class Income:
    def __init__(self, g, b, win): self.g, self.b, self.win = g, b, win
    def draw(self, g):
        c = Canvas(g, '#1a1c3c'); m = g.w/2; c.text(m, 105, '挑戰成功' if self.win else '挑戰失敗', 40, '#f0d9a0', True, 'mm'); c.text(m-300, 386, '金幣收入總覽', 22, anchor='mm'); c.button(m, 655, '繼續挑戰', lambda: self.b.next(self.win)); return c


class Over:
    """整場打完。手機上沒有看過這一頁，按鈕的字照三月七小助手的原始碼。"""
    def __init__(self, g, b, win): self.g, self.b, self.win = g, b, win
    def draw(self, g):
        c = Canvas(g, '#1a1c3c'); m = g.w/2; c.text(m, 140, '對局結束', 40, '#f0d9a0', True, 'mm'); c.text(m, 300, f'抵達第 {self.b.round-1} 輪', 22, anchor='mm'); c.button(m, 655, '返回貨幣戰爭', self.out, 220); return c
    def out(self):
        g, e = self.g, self.b.e; g.match = None; g.note('打完', self.b.round-1, self.b.hp)
        if g.__dict__.get('points'): g.points[0] = min(g.points[1], g.points[0]+g.gain); g.scene = WarHome(g, e); return
        e.left = max(0, e.left-g.prize); g.scene = Got(g, None if not e.left else WarHome(g, e))


class Halo:
    """選主角和光環。照真手機：先點一張光環，才能把下面的角色拖到中間那一格；角色站的位置和棋盤上一樣。「重置」要花金幣。stuck：怎麼拖都沒用。"""
    def __init__(self, g, b): self.g, self.b, self.who, self.halo = g, b, None, None
    def at(self, c): return {k: (c.X('C', 640+(k[1]-1.5)*73), 432) if k[0] == '前' else (c.X('C', 640+(k[1]-2.5)*70), 532) for k in self.b.field}
    def draw(self, g):
        c = Canvas(g, '#20235a'); m = g.w/2; self.c = c; c.text(m, 55, '選擇一個角色獲得主角光環', 24, bold=True, anchor='mm'); c.text(m, 88, '1 重置還剩5次', 15, anchor='mm'); c.text(g.w-187, 38, '返回備戰介面', 18, anchor='mm', act=lambda: setattr(g, 'scene', self.b))
        for k, (x, t, s, s2) in enumerate(((-450, '社交達人', '羈絆', '輔助'), (449, '戰技菁英', '戰技', '輸出'))):
            c.d.rectangle((m+x-145, 90, m+x+145, 520), fill='#39409a' if self.halo == k else '#2c3178', outline='#f0d9a0' if self.halo == k else '#4a50a0', width=3); c.text(m+x, 270, t, 22, bold=True, anchor='mm'); c.text(m+x-22, 298, s, 16, anchor='mm'); c.text(m+x+22, 298, s2, 16, anchor='mm'); c.text(m+x, 458, '適配角色', 18, anchor='mm'); c.hot.append(((m+x-145, 90, m+x+145, 520), lambda k=k: setattr(self, 'halo', k)))
            c.text(m+x+30, 552, '重置', 18, anchor='mm', act=lambda: g.note('重置光環'))
        c.d.rectangle((m-42, 265, m+42, 349), outline='#f0d9a0', width=3)
        if self.who: War.face(c, m, 307, self.who)
        for i in range(4): x = c.X('C', 640+(i-1.5)*73); c.d.rectangle((x-32, 400, x+32, 464), outline='#4a50a0')
        for k, (x, y) in self.at(c).items():
            if self.b.field[k] is not self.who: c.d.rectangle((x-27, y-27, x+27, y+27), fill=(206, 196, 190))
        red = '尚未選擇主角角色和光環' if self.who is None and self.halo is None else '尚未選擇角色作為主角' if self.who is None else '尚未選擇光環' if self.halo is None else ''
        if red: c.text(m-8, 608, red, 18, '#ff8080', anchor='mm')
        c.button(m-7, 657, '確認', self.sure, fill='#777' if red else '#e6e2dc'); return c
    def drag(self, dx, dy, x, y):
        hit = next((self.b.field[k] for k, (a, b) in self.at(self.c).items() if abs(x-a) < 30 and abs(y-b) < 30), None); m = self.g.w/2
        if hit and self.halo is not None and not self.g.halo_stuck and abs(x+dx-m) < 50 and abs(y+dy-307) < 50: self.who = hit; self.g.note('主角', hit.name)
        else: self.g.note('拖不到' if self.halo is not None else '還沒選光環就拖')
    def sure(self):
        if self.who is None or self.halo is None: self.g.note('亂按確認'); return
        self.b.hero = True; self.g.note('光環', self.halo); self.g.scene = self.b


class Prize:
    """積分獎勵頁。"""
    def __init__(self, g, back): self.g, self.back = g, back
    def draw(self, g):
        c = Canvas(g, '#20235a'); c.text(c.X('L', 84), 36, '積分獎勵', 20, bold=True); c.poly('close', c.X('R', 1237), 39, 30, 30, 'white'); c.spot(c.X('R', 1237), 39, 26, lambda: setattr(g, 'scene', self.back))
        for k in range(5): y = 130+k*92; c.d.rounded_rectangle((g.w/2-420, y, g.w/2+420, y+78), 10, fill='#e6e3ee'); c.text(g.w/2-390, y+39, f'累積積分達到{(k+1)*2400}', 20, '#222'); c.text(g.w/2+330, y+39, '已領取' if g.got.get('points') else '可領取', 18, '#444')      # 真的頁面沒看過；至少不會是幾乎全黑的
        if not g.got.get('points'): c.button(g.w/2, 640, '一鍵領取', lambda: (g.got.__setitem__('points', 1), g.note('領', '積分'), setattr(g, 'scene', Got(g, self))), 200)
        return c


def weekly(g, now, most=12000, gain=4000, rounds=2, **k):
    """每期積分：從指南的「曠宇紛爭」進去。now：現在幾分；gain：打完一場加幾分；rounds：一場幾輪。"""
    e = war(g, **k); g.events_all.remove(e); g.points, g.gain, g.war_open, g.war_home = [now, most], gain, True, lambda: WarHome(g, e); g.rounds = rounds; return e


def war(g, *rounds, left=300, prize=300, stuck=False, lesson=False, name='貨幣戰爭'):
    """rounds：第幾輪要選主角。prize：打完一場拿到多少星瓊。"""
    g.halos, g.match, g.prize, g.halo_stuck, g.lesson = set(rounds), None, prize, stuck, lesson
    e = Event(name, '組隊經營，一路打到最後', '戰鬥|約1小時', left, kind='war'); g.events_all = [e, *g.events_all]; return e

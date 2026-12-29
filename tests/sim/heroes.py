"""假遊戲的角色頁：分頁、快速升級、晉階、行跡節點、智慧裝配。"""
from story import *
from bot.census import NODES
from bot.words import fold
SLOT = ('頭部', '手部', '軀幹', '腳部', '次元球', '連結繩')
MAIN = (('生命值', '705'), ('攻擊力', '352'), ('暴擊傷害', '64.8%'), ('速度', '25'), ('火屬性傷害提高', '38.8%'), ('擊破特攻', '64.8%'))
SUBS = [('暴擊率', '5.8%'), ('速度', '4'), ('擊破特攻', '11.6%'), ('效果抗性', '3.8%')]

class Hero:
    def __init__(self, path, name, level=60, top=70, skills=(3, 6, 6, 5), relics=(0, 3, 0, 0, 15, 0)): self.path, self.name, self.level, self.top, self.skills, self.relics, self.cone, self.worn = path, name, level, top, list(skills), list(relics), [50, 60], False; self.kinds = list(NODES[fold(path)]); self.skills += [4]*(len(self.kinds)-4)
    @property
    def stats(self):
        """詳情頁右邊的六個數值：等級、光錐、遺器有變就會跟著變。"""
        if self.level <= 5 and not self.cone and not self.relics: return '144', '88', '54', '103', '5.0%', '50.0%'
        r = random.Random(repr((self.name, self.level, self.top, self.cone, self.relics))); return str(r.randint(900, 8400)), str(r.randint(300, 3800)), str(r.randint(300, 1600)), str(r.randint(90, 180)), f'{r.randint(50, 800)/10:.1f}%', f'{r.randint(500, 1900)/10:.1f}%'


def garble(g, name):
    """blur：文字辨識偶爾認錯一個字、少一個字。"""
    if not getattr(g, 'blur', 0) or g.rng.random() >= g.blur: return name
    k = g.rng.randrange(len(name)); return name[:k]+(g.rng.choice('望頂晴鳥雨風一二三冶飲月流天') if g.rng.random() < .7 or len(name) == 1 else '')+name[k+1:]


class HeroPage:
    TABS = ('詳情', '光錐', '行跡', '遺器', '星魂')
    def __init__(self, g): self.g, self.i, self.tab, self.mode, self.quick, self.node, self.off, self.toast, self.filled, self.piece = g, 0, '詳情', None, False, None, 0, '', False, None; self.roll, self.slot, self.old, self.since = 0, 0, 0, -9; self.speed, self.goal = 0, None
    @property
    def h(self): return self.g.heroes[self.i]
    @property
    def said(self): return self.g.heroes[self.old if self.g.clock.t < self.since+self.g.slow else self.i]      # 名字和資料慢半拍才換
    def pick(self, n):
        if self.g.rng.random() < self.g.deaf: return
        if abs(self.speed) > 60: self.speed = 0; return               # 還在滑的時候點下去只會讓它停住
        if n != self.i: self.old, self.since = self.i, self.g.clock.t
        self.i = n; self.speed = 0
        if getattr(self.g, 'center', False): self.goal = max(0, min(self.most(), 112+n*78-self.g.center))
        if getattr(self.g, 'snap', False) and 112+n*78-self.roll+39 > 641: self.roll = 112+n*78-602      # 選到露出一半的人，清單自己挪上來
    def say(self, t): self.toast = t; self.until = self.g.clock.t+1.6; self.g.note('toast', t)
    def most(self): return max(0, len(self.g.heroes)*78-559)
    def tick(self, dt):
        if self.toast and self.g.clock.t > self.until: self.toast = ''
        g = self.g
        if not g.desk and abs(self.speed) > 4:                        # 慣性：放開之後還會慢慢滑一段
            self.roll = max(0, min(self.most(), self.roll+self.speed*dt)); self.speed *= g.slide**dt if g.slide else 0
        if self.goal is not None:                                     # 選到人之後清單自己挪動
            d = self.goal-self.roll; step = math.copysign(min(abs(d), 420*dt), d); self.roll += step
            if abs(d) < 1: self.goal = None
    def drag(self, dx, dy, x, y):
        if self.g.desk:
            if y < 80: self.off = max(0, min(max(0, len(self.g.heroes)-6), self.off-round(dx/78)))
        elif x < self.g.pad+110 and not self.mode:
            self.goal = None; self.roll = max(0, min(self.most(), self.roll-dy*self.g.ratio)); self.speed = -math.copysign(self.g.speed, dy)*self.g.ratio if self.g.hold < 100 or self.g.slide > .2 else 0      # 有的清單停一下再放開還是會滑
    def draw(self, g):
        c = Canvas(g, '#1b1e28'); h = self.h; R = lambda x: c.X('R', x)
        if self.mode == 'smart':
            c.text(c.X('L', 90), 38, '智慧配對遺器', 20, bold=True); X = R(1237); c.under = '#1b1e28'; c.poly('close', X, 39, 30, 30, 'white'); c.spot(X, 39, 26, self.leave)
            c.text(R(1000), 160, '目前搭配遺器', 18); c.button(R(1090), 655, '智慧裝配', self.smart); return self.toasted(c)
        if self.mode == 'swap': return self.swap(c)
        if g.desk: c.text(c.X('L', 90), 26, h.path, 15, '#bbb'); c.text(c.X('L', 90), 52, h.name, 21, bold=True)
        elif self.mode: c.text(c.X('L', 86), 24, {'遺器': '遺器著裝'}.get(self.tab, '角色'+self.tab), 15, '#e2c88a'); c.text(c.X('L', 108), 48, f'{h.path}／{h.name}', 21)
        X = R(1237); c.under = '#1b1e28'; c.poly('close', X, 39, 30, 30, 'white'); c.spot(X, 39, 26, self.leave)
        if self.mode in ('level', 'cone'):
            lv, top = (h.level, h.top) if self.mode == 'level' else h.cone; c.text(R(960), 140, f'等級 {lv}/{top}', 24); c.text(R(960), 200, '消耗素材', 18)
            c.text(R(960), 560, '快速升級', 18, act=self.flip); c.d.rounded_rectangle((R(1060), 548, R(1106), 572), 12, fill='#58d08a' if self.quick else '#555'); c.spot(R(1083), 560, 26, self.flip)
            if lv >= 80: c.text(R(1090), 655, '已達最大等級', 20, anchor='mm')
            else:
                if not self.quick: c.button(R(880), 655, '自動置入', self.fill)
                c.button(R(1090), 655, '晉階' if lv >= top and not self.quick else '升級', self.up)
            return self.toasted(c)
        if not g.desk: return self.tall(c)
        for k, o in enumerate(g.heroes[self.off:self.off+7]):
            x = g.w*.30+k*78; c.d.ellipse((x-30, 14, x+30, 74), fill='#4a5878', outline='white' if o is h else '#777', width=3); c.hot.append(((x-36, 10, x+36, 78), lambda n=self.off+k: setattr(self, 'i', n)))
        for k, t in enumerate(self.TABS): c.text(c.X('L', 110), 130+k*62, t, 21, '#ffd98a' if t == self.tab else 'white', act=lambda t=t: (setattr(self, 'tab', t), setattr(self, 'node', None), setattr(self, 'piece', None)))
        if self.tab == '詳情': c.text(R(960), 140, f'等級 {h.level}/{h.top}', 22); c.text(R(960), 200, '生命值 3021', 18); h.level < 80 and c.button(R(1090), 655, '晉階' if h.level >= h.top else '升級', lambda: setattr(self, 'mode', 'level'))
        elif self.tab == '光錐': c.text(R(960), 140, '記憶的質料', 22); c.text(R(960), 180, f'等級 {h.cone[0]}/{h.cone[1]}', 18); c.button(R(880), 655, '替換', lambda: g.note('換光錐')); c.button(R(1090), 655, '升級', lambda: setattr(self, 'mode', 'cone'))
        elif self.tab == '行跡':
            for k, (n, kind) in enumerate(zip(h.skills, h.kinds)):
                X, Y = NODES[fold(h.path)][kind]; x, y, top = g.w/2+(X-960)*2/3-80, Y*2/3, 6 if kind in ('普攻', '忆灵技', '忆灵天赋') else 10; c.d.ellipse((x-25, y-55, x+25, y-5), fill='#556'); c.spot(x, y-30, 26, lambda k=k: setattr(self, 'node', k)); c.text(x, y, f'{n}/{top}', 16, anchor='mm')
            if self.node is not None: c.text(R(960), 150, h.kinds[self.node], 22); c.button(R(1090), 655, '升級', self.skill)
        elif self.tab == '遺器':
            for k, n in enumerate(h.relics): x, y = g.w/2-200+(k % 3)*180, 250+(k//3)*210; c.d.ellipse((x-36, y-36, x+36, y+36), fill='#665'); c.spot(x, y, 36, lambda k=k: setattr(self, 'piece', k)); c.text(x, y+48, f'+{n}', 16, anchor='mm')
            if self.piece is not None:
                k = self.piece; c.text(R(980), 120, '某某的'+SLOT[k], 20, bold=True); c.text(R(980), 150, SLOT[k], 16); c.text(R(1200), 150, f'+{h.relics[k]}', 18)
                for j, (a, b) in enumerate([MAIN[k], *SUBS]): c.text(R(980), 190+j*30, a, 17); c.text(R(1210), 190+j*30, b, 17, anchor='rm')
                c.text(R(980), 370, ('劫火蓮燈鑄煉宮' if k > 3 else '蕩除蠹災的鐵騎')+'(4)', 17)
            c.button(R(1090), 655, '智慧裝配', lambda: setattr(self, 'mode', 'smart'))
        return self.toasted(c)
    def tall(self, c):
        """手機版：照真手機畫面的位置。頭像在左邊一直排，下面有全部角色的格子鈕；再過來是六個分頁。"""
        g, h = self.g, self.said; R = lambda x: c.X('R', x); L = lambda x: c.X('L', x)
        for k, o in enumerate(g.heroes):
            y = 112+k*78-self.roll; X = L(59)+(4 if k == self.i else 0)
            if not 20 < y < 690: continue
            # 每個人長得不一樣（髮色、髮型、衣服、飾品都亂數決定），相似度的分布和真畫面的頭像差不多
            rng = random.Random(o.name+(str(g.rng.random()) if getattr(g, 'shimmer', False) else '')); col = lambda: tuple(rng.randint(30, 235) for _ in range(3)); on = k == self.i
            c.d.ellipse((X-29, y-29, X+29, y+29), fill='#e8e8ee' if on else '#15161c', outline='#e8b45a', width=3)
            hx, hy, hw, hh = rng.randint(-5, 5), rng.randint(-12, -4), rng.randint(15, 24), rng.randint(14, 22); c.d.ellipse((X+hx-hw, y+hy-hh, X+hx+hw, y+hy+hh), fill=col()); c.d.ellipse((X+hx-9, y+hy-4, X+hx+9, y+hy+14), fill='#f3dcc8'); c.d.rectangle((X-rng.randint(8, 17), y+12, X+rng.randint(8, 17), y+22), fill=col())
            for _ in range(5): ax, ay, r = rng.randint(-17, 17), rng.randint(-17, 17), rng.randint(3, 7); c.d.ellipse((X+ax-r, y+ay-r, X+ax+r, y+ay+r), fill=col())
            if k == self.i and o.name not in getattr(g, 'noring', ()): c.d.ellipse((X-38, y-38, X+38, y+38), outline='white', width=2)
            if o.name in getattr(g, 'lent', ()): c.d.rectangle((L(16), y-40, L(62), y-21), fill=(66, 106, 206)); c.text(L(39), y-30, '協助', 18, anchor='mm')      # 遊戲借的角色：藍底的字
            if 66 < y+20 and y-20 < 641: c.hot.append(((L(59)-30, max(66, y-30), L(59)+30, min(641, y+30)), lambda n=k: self.pick(n)))
        c.d.rectangle((L(59)-45, 0, L(59)+45, 66), fill='#1b1e28'); c.d.rectangle((L(59)-45, 641, L(59)+45, 720), fill='#1b1e28'); c.d.ellipse((L(52)-20, 656, L(52)+20, 696), fill='#dddddd'); c.spot(L(52), 676, 22, lambda: g.note('全部角色'))
        c.text(L(86), 24, {'遺器': '遺器著裝'}.get(self.tab, '角色'+self.tab), 15, '#e2c88a'); c.text(L(108), 48, f"{h.path}／{garble(g, getattr(g, 'mis', {}).get(h.name, h.name))}", 21)       # mis：左上角的字每次都認錯
        lent = h.name in getattr(g, 'lent', ())
        if not lent: c.text(R(1088), 36, '角色攻略', 20)
        for k, t in enumerate(self.TABS if lent else (*self.TABS, "資訊")): c.text(L(178), 110+k*78, t, 24, '#ffd98a' if t == self.tab else 'white', act=lambda t=t: (setattr(self, 'tab', t), setattr(self, 'node', None)))
        if self.tab == '詳情':
            c.text(R(952), 100, garble(g, getattr(g, 'misp', {}).get(h.name, h.name)), 30); c.text(R(955), 134, h.path, 19, '#cfd3de'); c.text(R(922), 196, '等級', 20); c.text(R(963), 196, str(h.level), 25, bold=True); c.text(R(963)+(32 if h.level > 9 else 18), 197, f'/{h.top}', 22, '#8a90a0'); c.d.rounded_rectangle((R(922), 235, R(1084), 263), 14, fill='#e8e8ec'); c.text(R(1003), 249, '屬性', 18, '#222', anchor='mm'); c.text(R(1166), 249, '技能', 18, anchor='mm')
            for k, (a, b) in enumerate(zip(('生命值', '攻擊力', '防禦力', '速度', '暴擊率', '暴擊傷害'), h.stats)): c.text(R(956), 292+k*30, a, 18); c.text(R(1245), 292+k*30, b, 18, anchor='rm')
            c.d.rounded_rectangle((R(1069), 463, R(1246), 489), 13, outline='#aab'); c.text(R(1158), 476, '屬性詳情', 17, anchor='mm'); c.d.rectangle((R(922), 512, R(1250), 614), fill='#4a4458', outline='#889'); self.card(c, R, h); h.level < 80 and c.button(R(1085), 663, '晉階' if h.level >= h.top else '升級', lambda: setattr(self, 'mode', 'level'), 324)
        elif self.tab == '光錐':
            c.text(R(922), 100, '記憶的質料' if h.cone else '未裝備', 27); lv, top = h.cone or (0, 0); c.text(R(922), 196, '等級', 20); c.text(R(963), 196, str(lv), 25, bold=True); c.text(R(963)+(32 if lv > 9 else 18), 197, f'/{top}', 22, '#8a90a0')
            if h.cone: c.text(R(955), 134, h.path, 19, '#cfd3de'); c.button(R(999), 663, '替換', lambda: g.note('換光錐'), 155); c.button(R(1171), 663, '強化', lambda: setattr(self, 'mode', 'cone'), 155)
            else: c.text(R(1085), 528, '未裝備光錐', 18, '#889', anchor='mm'); c.button(R(1085), 663, '裝備', lambda: g.note('亂按', '裝光錐'), 320)
        elif self.tab == '行跡':
            for k, (n, kind) in enumerate(zip(h.skills, h.kinds)):
                X, Y = NODES[fold(h.path)][kind]; x, y, top = g.w/2+156+(X-1150)*.835, 452+(Y-650)*.835, 6 if kind in ('普攻', '忆灵技', '忆灵天赋') else 10; c.d.ellipse((x-28, y-70, x+28, y-14), fill='#556'); c.spot(x, y-42, 30, lambda k=k: setattr(self, 'node', k)); c.d.rounded_rectangle((x-28, y-13, x+28, y+13), 12, fill='#15181f'); c.text(x, y, f'{n}/{top}', 20, '#58e0d0' if k % 3 == 0 else 'white', anchor='mm')
            if len(h.kinds) == 4: c.text(g.w/2+156, 581, '1/1', 20, anchor='mm')
            if self.node is not None: c.text(R(930), 150, h.kinds[self.node], 22); c.button(R(1090), 663, '升級', self.skill)
        elif self.tab == '遺器':
            for n, (a, y) in zip(h.relics, ((459, 227), (401, 575), (743, 627), (794, 285), (638, 510), (561, 292))): x = c.X('C', a); c.d.ellipse((x-40, y-118, x+40, y-38), fill='#665544', outline='#e8b45a', width=3); c.d.ellipse((x-36, y-9, x-18, y+9), outline='#e8b45a', width=2); c.text(x+10, y, f'+{n}', 22, bold=True, anchor='mm')
            if not h.relics:
                for a, y in ((457, 149), (562, 239), (793, 207), (400, 497), (649, 442), (741, 548)): x = c.X('C', a); c.d.ellipse((x-52, y-52, x+52, y+52), outline='#5fe0ff', width=4); c.d.line((x-12, y, x+12, y), fill='white', width=2); c.d.line((x, y-12, x, y+12), fill='white', width=2)
                c.text(R(1084), 540, '無生效中的套裝效果', 18, '#889', anchor='mm')
            for k, (a, b) in enumerate((('生命值', '8343'), ('攻擊力', '1516'), ('防禦力', '1163'))): c.text(R(922), 104+k*27, a, 18); c.text(R(1244), 104+k*27, b, 18, anchor='rm')
            if not lent: c.button(R(978), 663, '智慧裝配', lambda: setattr(self, 'mode', 'smart'), 155); c.button(R(1160), 663, '替換', lambda: (setattr(self, 'mode', 'swap'), setattr(self, 'slot', 0)), 155)
        return self.toasted(c)
    def card(self, c, R, h):
        """詳情頁右下的光錐欄：有裝是一張花花的圖，沒裝只有一個「+」。"""
        x1, x2 = R(924), R(1249)
        if not h.cone: x = (x1+x2)/2; c.d.line((x-10, 562, x+10, 562), fill='white', width=2); c.d.line((x, 552, x, 572), fill='white', width=2); return
        r = random.Random(h.name)
        for _ in range(40): x, y = r.uniform(x1, x2-60), r.uniform(513, 590); c.d.rectangle((x, y, min(x2, x+r.uniform(20, 90)), min(613, y+r.uniform(10, 50))), fill=tuple(r.randint(0, 255) for _ in range(3)))
    def swap(self, c):
        """遺器替換：上面六個部位、左邊背包、右邊詳細詞條。屬性前面的圖示長得像對話選項。"""
        g, h = self.g, self.h; R = lambda x: c.X('R', x); L = lambda x: c.X('L', x); k = self.slot; worn = not (h.name in getattr(g, 'bare', ()) and k == 5)
        c.text(L(86), 24, '遺器替換', 15, '#e2c88a'); c.text(L(108), 48, f'{h.path}／{h.name}', 21); c.under = '#1b1e28'; c.poly('back', R(1237), 37, 32, 29, 'white'); c.spot(R(1237), 37, 26, self.leave)
        for n, x in enumerate((59, 136, 212, 288, 364, 441)): c.d.ellipse((L(x)-15, 86, L(x)+15, 116), outline='white' if n == k else '#777', width=3); c.spot(L(x), 101, 26, lambda n=n: setattr(self, 'slot', n))
        for n in range(12): x, y = L(83)+(n % 4)*104, 205+(n//4)*124; c.d.rectangle((x-48, y-58, x+48, y+52), fill='#8a6a4a'); c.text(x, y+42, f'+{h.relics[k] if not n else 0}', 18, anchor='mm')
        c.text(R(923), 133, '某某的'+SLOT[k], 22, bold=True); c.text(R(923), 175, SLOT[k], 18, '#b4b6c0'); c.text(R(923), 202, f'+{h.relics[k]}', 22)
        for j, (a, b) in enumerate([MAIN[k], *SUBS]):
            y = 279+(j-1)*32 if j else 243; c.poly('go', R(936), y, 26, 24, 'white'); c.text(R(960), y, a, 20, '#f0a040' if not j else 'white'); c.text(R(1245) if not j else R(1225), y, b, 20, anchor='rm')
            if j in (1, 3): c.d.ellipse((R(1227), y-10, R(1247), y+10), fill='#5fe0b0'); c.text(R(1237), y, '2', 15, '#123', anchor='mm')
        c.text(R(923), 426, '套裝效果', 18); c.text(R(923), 457, ('劫火蓮燈鑄煉宮' if k > 3 else '蕩除蠹災的鐵騎')+'(4)', 20, '#f0a040'); c.text(R(952), 488, '兩件套裝：擊破特攻提高16%。', 18)
        c.button(R(999), 663, '卸下' if worn else '裝備', lambda: g.note('亂按', '卸下'), 155); c.button(R(1171), 663, '重擲', lambda: g.note('亂按', '重擲'), 155); return c
    def toasted(self, c):
        if self.toast: c.d.rounded_rectangle((c.w/2-180, 330, c.w/2+180, 384), 10, fill='#000'); c.text(c.w/2, 357, self.toast, 21, anchor='mm')
        return c
    def flip(self): self.quick = not self.quick; self.g.note('快速', self.quick)
    def fill(self): self.filled = True
    def leave(self):
        if self.mode: self.mode = None; self.filled = False
        else: self.g.scene = None
    def up(self):
        h = self.h; cone = self.mode == 'cone'; lv, top = h.cone if cone else (h.level, h.top)
        if self.quick:
            if self.g.mats <= 0: self.say('素材不足'); return
            got = min(80, lv+20); self.g.mats -= 1; new = [got, 80]
        elif lv >= top:
            if self.g.mats <= 0: self.say('素材不足'); return
            self.g.mats -= 1; new = [lv, min(80, top+10)]
        else:
            if not self.filled: self.say('請選擇素材'); return
            new = [top, top]; self.filled = False
        if cone: h.cone = new
        else: h.level, h.top = new
        self.g.note('升', h.name, '光錐' if cone else '等級', new); back = self; self.g.scene = Up(self.g, back)
    def skill(self):
        h, k = self.h, self.node
        if self.g.tmats <= 0: self.say('素材不足'); return
        self.g.tmats -= 1; h.skills[k] += 1; self.g.note('行跡', h.name, k, h.skills[k])
    def smart(self):
        def yes(): self.g.popup = None; self.h.worn = True; self.g.note('裝配', self.h.name); self.say('方案套用成功')
        if not self.h.worn: self.g.popup = Popup('是否套用目前方案？', yes, lambda: setattr(self.g, 'popup', None))


class Up:
    def __init__(self, g, back): self.g, self.back = g, back
    def draw(self, g): c = Canvas(g, '#0d0f16'); c.text(g.w/2, 200, '等級提升', 34, '#f0d9a0', True, 'mm'); c.text(g.w/2, 662, '點選空白處繼續', 20, anchor='mm'); return c
    def tap(self, x, y): self.g.scene = self.back


def heroes(g, mats=9, tmats=6):
    demo(g); g.mats, g.tmats = mats, tmats
    g.heroes = [Hero('毀滅', '流螢', 80, 80, (5, 8, 8, 8)), Hero('同諧', '阮•梅'), Hero('虛無', '椒丘'), Hero('豐饒', '藿藿', 50, 60), Hero('智識', '姬子'), Hero('巡獵', '飛霄'), Hero('存護', '砂金'), Hero('虛無', '忘歸人', 60, 60), Hero('豐饒', '加拉赫', 79, 80), Hero('記憶', '小星星', 70, 70, (4, 5, 6, 7)), Hero('歡愉', '爻光', 80, 80, (6, 9, 8, 7)), Hero('巡獵', '三月七', 20, 20, (1, 1, 1, 1))]
    g.pages['character'] = HeroPage

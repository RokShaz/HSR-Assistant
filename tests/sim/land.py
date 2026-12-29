"""假遊戲的地圖頁、背包裡的尋寶小道具、寶箱、換地區。圖示是色塊畫的，不是遊戲素材。"""
from guide import *
from charts import picture, spot, Q

CITY = ["####################", "#.....#............#", "#.....#............#", "#.....#...####.....#", "#.........#..#.....#", "#.....#...#..#.....#", "###.###...#..###.###", "#.........#........#", "#.........#........#", "####################"]
ROAD = ["################", "#....#.........#", "#....#.........#", "#..............#", "####.####..#####", "#..............#", "#..............#", "################"]


class Land:
    """一個地區：地圖、傳送點、寶箱、敵人（foes：哪一格，打不打得贏）。"""
    def __init__(self, name, rows, anchors, chests, world='雅利洛-Ⅵ', storey=None, foes=()):
        self.foes = [{'spot': s, 'at': [s[0]*3+1.5, s[1]*3+1.5], 'open': False, 'win': not weak} for s, *rest in foes for weak in (rest or [False])]
        self.name, self.rows, self.anchors, self.world, self.storey = name, rows, anchors, world, storey; self.chests = [{'spot': s, 'open': False, 'shown': False, 'kind': k, **(more[0] if more else {})} for s, k, *more in chests]; self.zoom = 1.5 if len(rows[0]) >= 34 else 5.94
    @property
    def paper(self):
        """地圖頁上的樣子：官方圖疊在紙上，再照縮放放大。"""
        if not hasattr(self, '_paper'): p = picture(self.rows); b = Image.new('RGBA', p.size, (216, 215, 213, 255)); b.alpha_composite(p); self._paper = b.convert('RGB').resize((round(p.width*self.zoom), round(p.height*self.zoom)), Image.BILINEAR)
        return self._paper


class Hunt:
    """畫面上的寶箱：追蹤中的距離標記，以及靠近才出現的互動。"""
    def __init__(self, g): self.g, self.target = g, None
    def dist(self, s): w = self.g.world; return math.hypot(s[0]*3+1.5-w.x, s[1]*3+1.5-w.y)
    def hud(self, c):
        g = self.g; w = g.world; X = c.X; t = self.target
        if t and (t['open'] or self.dist(t['spot']) < 1): self.target = t = None if t['open'] else t
        if t:
            dx, dy = t['spot'][0]*3+1.5-w.x, t['spot'][1]*3+1.5-w.y; d = math.hypot(dx, dy); rel = (math.degrees(math.atan2(dx, -dy))-w.yaw+180) % 360-180
            mx = g.w/2+math.tan(math.radians(rel))*835 if abs(rel) < 80 else 1e6      # 在視野外就只剩一個圖示貼在旁邊，沒有字
            if 60 < mx < g.w-60: c.d.rectangle((mx-14, 208, mx+14, 232), fill='#8ad0ff'); c.text(mx, 249, f'{max(1, round(d))}公尺', 16, anchor='mm')
            else: mx = g.w*(.82 if rel > 0 else .18); c.d.rectangle((mx-14, 348, mx+14, 372), fill='#8ad0ff')
        n = 0
        for b in g.land.chests:
            if not b['open'] and b.get('how') != '解謎' and b['kind'] != '次元撲滿' and self.dist(b['spot']) < 3.2:
                y = 429-n*46; n += 1; o = 32 if self.g.desk else 0; c.d.rounded_rectangle((X('R', 706)+o, y-19, X('R', 1060), y+19), 19, fill='#26333b'); c.under = '#26333b'; c.poly('go', X('R', 730)+o, y, 26, 22, 'white'); c.text(X('R', 760)+o, y, b['kind'], 20, act=lambda b=b: self.take(b))
    def attack(self):
        """次元撲滿、敵人：走到旁邊揮到才會開打。"""
        near = min((f for f in self.g.land.foes if not f['open']), key=lambda f: math.dist(f['at'], (self.g.world.x, self.g.world.y)), default=None)
        if near and self.g.scene is None and math.dist(near['at'], (self.g.world.x, self.g.world.y)) < 4: self.clash(near); return
        for b in self.g.land.chests:
            if b['kind'] == '次元撲滿' and not b['open'] and self.dist(b['spot']) < 4 and self.g.scene is None: self.g.scene = Fight(self.g, 10, lambda b=b: (setattr(self.g, 'scene', None), self.take(b)))
    def chase(self, dt):
        """敵人：看到人就追過來，碰到就開打；被揮到也會開打。打輸會被送回最近的傳送點。"""
        g = self.g; w = g.world
        if g.scene is not None or g.popup is not None: return
        for f in g.land.foes:
            if f['open']: continue
            dx, dy = w.x-f['at'][0], w.y-f['at'][1]; d = math.hypot(dx, dy)
            if d < 1.6: self.clash(f); return
            if d < 9:
                x, y = f['at'][0]+dx/d*4.5*dt, f['at'][1]+dy/d*4.5*dt
                if w.free(x, y): f['at'] = [x, y]
    def clash(self, f):
        g = self.g; g.stick = None; l = g.land; g.note('開打', f['spot'], l.name)
        def over():
            g.scene = None
            if f['win']: f['open'] = True; g.note('打贏', f['spot'], l.name)
            else: g.note('打輸', f['spot'], l.name); g.travel(l, min(l.anchors, key=lambda a: math.dist(a, f['spot'])))
        g.scene = Fight(g, 10, over, f['win'])
    def take(self, b): b['open'] = True; b['shown'] = False; self.g.note('開箱', b['kind'], b['spot'], self.g.land.name)


class MapPage(Page):
    K = 13
    def __init__(self, g): super().__init__(g); self.look, self.pick, self.stars, self.off = g.land, None, False, [0, 0]
    def drag(self, dx, dy, x, y):
        if x < self.g.w-self.g.pad-420: self.off = [max(-500, min(500, self.off[0]+dx)), max(-300, min(300, self.off[1]+dy))]
    @property
    def title(self): return ('導航', self.look.world)
    def place(self, s):
        g = self.g; w = g.world; here = (w.x/3, w.y/3) if self.look is g.land else (len(self.look.rows[0])/2, len(self.look.rows)/2); z = self.look.zoom*Q
        return self.mid+(s[0]+.5-here[0])*z+self.off[0], 356+(s[1]+.5-here[1])*z+self.off[1]
    @property
    def mid(self): g = self.g; return (92+g.pad+g.w-g.pad-418)/2      # 打開地圖時自己在正中間（真畫面 1560 寬時是 617, 356）
    def draw(self, g):
        c = self.base(g); c.d.rectangle((0, 64, g.w, 720), fill='#3a4350')
        if self.stars:
            for k, n in enumerate(dict.fromkeys(l.world for l in g.lands if l.world != '星穹列車')): c.text(g.w/2-300+k*320, 300, n, 24, act=lambda n=n: self.fly(n), pad=40)
            return c
        p = self.look.paper; x, y = self.place((-.5, -.5)); z = self.look.zoom; c.d.rectangle((0, 64, g.w, 720), fill=(216, 215, 213)); c.im.paste(p, (round(x-spot((-.5, -.5))[0]*z), round(y-spot((-.5, -.5))[1]*z))); c.d = ImageDraw.Draw(c.im); c.d.rectangle((0, 0, g.w, 70), fill=(176, 176, 174)); c.d.rectangle((0, 648, g.w, 720), fill=(216, 215, 213)); c.text(c.X('L', 87), 25, '導航', 16, '#222'); c.text(c.X('L', 87), 51, self.look.world, 20, '#333'); c.under = '#b0b0ae'; c.poly('close', c.X('R', 1237), 39, 30, 30, 'white')
        self.icons = []
        for a in self.look.anchors: x, y = self.place(a); c.d.polygon([(x, y-15), (x+13, y), (x, y+15), (x-13, y)], fill='#3fa9f5', outline='white'); self.icons.append((x, y, '界域定錨', a))
        for b in self.look.chests:
            if b['shown'] and not b['open']: x, y = self.place(b['spot']); c.d.rectangle((x-14, y-11, x+14, y+11), fill='#e9b949', outline='#5a3d10', width=3); c.d.rectangle((x-3, y-4, x+3, y+4), fill='#5a3d10'); self.icons.append((x, y, b['kind'], b))
        if self.look is g.land: x, y = self.mid+self.off[0], 356+self.off[1]; c.d.polygon([(x, y-11), (x+9, y+9), (x, y+4), (x-9, y+9)], fill=(8, 200, 238))
        for x, y, n, o in self.icons: c.spot(x, y, 18, lambda n=n, o=o: setattr(self, 'pick', (n, o)))
        c.d.rectangle((c.X('R', 866), 64, g.w, 720), fill='#2a2f38'); n = [b['open'] for b in self.look.chests]; k = 1.5 if g.desk else 1
        floors = [l for l in g.lands if (l.world, l.name) == (self.look.world, self.look.name)] if self.look.storey else []
        if floors: n = [b['open'] for l in floors for b in l.chests]
        for i, l in enumerate(sorted(floors, key=lambda l: (l.storey[0] == 'F', int(l.storey[1:])*(1 if l.storey[0] == 'F' else -1)))):
            x, y = c.X('L', 54), 620-71*i; c.d.rounded_rectangle((x-18, y-18, x+18, y+18), 6, fill=(233, 233, 233) if l is self.look else (117, 117, 117)); c.text(x, y, l.storey, 19, '#222' if l is self.look else 'white', anchor='mm', act=lambda l=l: (setattr(self, 'look', l), setattr(self, 'off', [0, 0])))
        if n: c.d.rounded_rectangle((c.X('L', 138), 95, c.X('L', 364), 135), 20, fill='#222'); c.text(c.X('L', 200), 115, f'{sum(n)} / {len(n)}', 20, '#ddd')
        if getattr(g, 'planet', False): c.d.ellipse((c.X('R', 810)-24, 634, c.X('R', 810)+24, 682), fill='#222'); c.d.ellipse((c.X('R', 810)-9, 649, c.X('R', 810)+9, 667), fill='white'); c.spot(c.X('R', 810), 658, 24, lambda: setattr(self, 'stars', True))
        if getattr(g, 'told', False) and not self.pick and not self.stars:      # 打開時停在追蹤中的任務說明，點空的地方才回到清單
            c.text(c.X('R', 890), 150, '任務名稱', 24); c.text(c.X('R', 890), 351, '獎勵預覽', 19); c.button(c.X('R', 964), 648, '停止追蹤', lambda: g.note('亂按'), 170); c.button(c.X('R', 1151), 648, '前往', lambda: g.note('亂按'), 170)
        elif self.pick:
            n, o = self.pick; c.text(c.X('R', 890), 150, n, 24); c.text(c.X('R', 890), 200, '位置說明', 18, '#bbb'); c.button(c.X('R', 1150), 648, '傳送' if n == '界域定錨' else '追蹤', lambda: self.go(n, o))
        else:
            getattr(g, 'planet', False) or c.text(c.X('R', 1000), 98, '星軌航圖', 22, act=lambda: setattr(self, 'stars', True))
            y = 98
            for l in [l for i, l in enumerate(g.lands) if l.world == self.look.world and not any(o.name == l.name and o.world == l.world for o in g.lands[:i])]:
                if l.name in getattr(g, 'groups', {}): y += 64; c.d.rectangle((c.X('R', 872), y-20, c.X('R', 1250), y+20), fill='#a4a4a4'); c.text(c.X('R', 900), y, g.groups[l.name], 22, '#3e3e3e'); y -= 16      # 分組的標題（真畫面：翁法羅斯的「黎明」「永夜」）
                y += 80; c.d.rectangle((c.X('R', 872), y-36, c.X('R', 1250), y+36), fill='#282828' if l.name == self.look.name else '#c9ccd2'); c.text(c.X('R', 900), y, l.name, 23, 'white' if l.name == self.look.name else '#222'); c.hot.append(((c.X('R', 872), y-36, c.X('R', 1250), y+36), lambda l=l: (setattr(self, 'look', l), setattr(self, 'off', [0, 0]))))
        return c
    def tap(self, x, y):
        if x < self.g.w-self.g.pad-420: self.g.told = False
    def fly(self, n): self.stars = False; self.look = next(l for l in self.g.lands if l.world == n); self.g.note('換世界', n)
    def go(self, n, o):
        g = self.g
        if n == '界域定錨': g.travel(self.look, o); return
        g.hunt.target = o; near = min(self.look.anchors, key=lambda a: math.dist(a, o['spot'])); land = self.look
        g.popup = Popup('已開始追蹤，是否傳送至附近？', lambda: (setattr(g, 'popup', None), g.travel(land, near)), lambda: setattr(g, 'popup', None))


class QuestMap(MapPage):

    def __init__(self, g, q): super().__init__(g); self.q, self.born, self.look = q, g.clock.t, q.step.get('land') or g.land
    @property
    def busy(self): return self.g.clock.t-self.born < 2.2
    def place(self, s):
        if self.busy: return super().place(s)
        z = self.look.zoom*Q; here = self.q.step['spot']; return self.mid+(s[0]-here[0])*z+self.off[0], 356+(s[1]-here[1])*z+self.off[1]
    def draw(self, g):
        c = super().draw(g)
        if self.busy: c.text(self.mid, 356, '導航中……', 22, '#111', True, 'mm'); return c
        R = lambda x: c.X('R', x); x, y = self.mid+self.off[0], 356+self.off[1]; c.hot = [h for h in c.hot if h[0][2] < R(860)]; q = self.q
        c.d.ellipse((x-13, y-13, x+13, y+13), fill='#4a3c12', outline='#f0c050', width=4); c.d.line((x-30, y, x+30, y), fill='#f0c050', width=3); c.d.line((x, y-30, x, y+30), fill='#f0c050', width=3); c.d.ellipse((x-5, y-5, x+5, y+5), fill='#f0c050')
        c.d.rectangle((R(860), 70, g.w, 720), fill='#d4d4d4'); c.d.rectangle((R(864), 96, R(1252), 162), fill='#1b1b1b'); c.text(R(934), 128, q.name, 26, '#e0b878'); c.d.rectangle((R(864), 162, R(1252), 688), fill='#e4e4e4'); c.text(R(878), 187, q.goal(), 20, '#111'); c.text(R(882), 351, '獎勵預覽', 19, '#333')
        c.button(R(964), 647, '停止追蹤', lambda: g.note('停止追蹤'), 170); c.button(R(1151), 647, '前往', self.ask, 170); return c
    def ask(self):
        g, q = self.g, self.q; l = self.look; s = q.step['spot']; door = min(l.anchors, key=lambda a: math.dist(a, s))
        def down(): g.scene = None; g.land = l; g.world = World(l.rows, door, 90); g.place = l.name; q.shown = True
        g.popup = Popup('是否傳送至附近', lambda: (setattr(g, 'popup', None), g.note('傳送', l.name, door), setattr(g, 'scene', Loading(g, 2, down))), lambda: setattr(g, 'popup', None))


class Bag(Page):
    """上面一排分頁；貴重物裡有各世界的尋寶小道具。"""
    TABS = ['升級素材', '光錐', '遺器', '其他素材', '消耗品', '任務', '貴重物']
    def __init__(self, g): super().__init__(g); self.t, self.pick = 0, 0
    @property
    def title(self): return ('背包', self.TABS[self.t])
    def items(self):
        if self.t == 6: return [('車票存根', '紀念用的車票。', 0)]*3+[(f'指南針{k}', f'可無限使用的尋寶小道具，使用後可以在「{w}」相關的地圖中顯示1個普通戰利品的位置。', w) for k, w in enumerate(self.g.gadgets)]
        return [(f'東西{k}', '普通的東西。', 0) for k in range(9)]
    def draw(self, g):
        c = self.base(g); it = self.items()
        for k in range(7): x, y = (c.X('C', 470+k*62), 45) if g.desk else (c.X('L', 58), 121+90*k); c.d.ellipse((x-13, y-13, x+13, y+13), outline='#f0aa58' if k == self.t else 'white', width=3); c.spot(x, y, 28, lambda k=k: (setattr(self, 't', k), setattr(self, 'pick', 0)))
        for k in range(len(it)): x, y = (c.X('L', 130+(k % 7)*100), 160+(k//7)*120) if g.desk else (c.X('L', 199)+(k % 8)*104, 148+(k//8)*124); c.d.rectangle((x-42, y-50, x+42, y+46), fill='#59627a' if k == self.pick else '#3a4152'); c.d.ellipse((x-26, y-40, x+26, y+12), fill='#c9a45c'); c.d.ellipse((x-12, y-30, x+8, y-8), fill='#2a3040'); c.text(x, y+33, '1' if it[k][2] else str(12+k), 16, anchor='mm'); c.hot.append(((x-42, y-50, x+42, y+46), lambda k=k: setattr(self, 'pick', k)))
        n, d, w = it[self.pick]; c.text(c.X('R', 890), 120, n, 24)
        for i in range(0, len(d), 16): c.text(c.X('R', 890), 220+i/16*28, d[i:i+16], 18)
        if w: c.button(c.X('R', 1080), 655, '使用', lambda: self.use(w))
        else: c.button(c.X('R', 840), 692, '銷毀', lambda: g.note('亂按', '銷毀'), 150)
        return c
    def use(self, w):
        g = self.g; left = [b for b in g.land.chests if not b['open'] and not b['shown'] and b['kind'] == '普通戰利品']
        if w != g.land.world: g.toast = '目前區域沒有普通戰利品'; g.scene = Toast(g, '目前區域沒有普通戰利品', self); return
        if not left: g.scene = Toast(g, '目前區域的普通戰利品已全部開啟', self); return
        left[0]['shown'] = True; g.note('標記', left[0]['spot']); g.scene = None


class Toast:
    def __init__(self, g, text, back): self.g, self.text, self.back, self.left = g, text, back, 2.0
    def tick(self, dt):
        self.left -= dt
        if self.left <= 0: self.g.scene = self.back
    def draw(self, g): c = self.back.draw(g); c.d.rectangle((g.w/2-260, 340, g.w/2+260, 380), fill='#111'); c.text(g.w/2, 360, self.text, 20, anchor='mm'); return c


def land(g, gadgets=('雅利洛-Ⅵ',)):
    g.lands = [Land('磐岩鎮', CITY, [(2, 2), (16, 2)], [((4, 4), '普通戰利品'), ((17, 8), '普通戰利品'), ((12, 5), '豐厚戰利品')]), Land('鉚釘鎮', ROAD, [(2, 2)], [((13, 1), '普通戰利品'), ((1, 6), '普通戰利品')])]
    g.land = g.lands[0]; g.gadgets = list(gadgets); g.hunt = Hunt(g); g.quest = None
    def travel(l, cell):
        g.popup = None; g.note('傳送', l.name, cell)
        def down():
            g.scene = None; g.land = l; g.world = World(l.rows, cell, 90); g.place = l.name
            if hasattr(l, 'free'): g.world.free = l.free
        g.scene = Loading(g, 2, down)
    g.navigate = lambda q: setattr(g, 'scene', QuestMap(g, q))
    g.travel = travel; g.world = World(CITY, (1, 1), 90); g.pages = {**getattr(g, 'pages', {}), 'map': MapPage, 'bag': Bag}

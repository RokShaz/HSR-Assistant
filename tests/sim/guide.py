"""假遊戲的指南、副本、選單、委託、郵件與高難關卡。"""
from story import *
TABS = ['行動摘要', '每日實訓', '生存索引', '逐光撿金', '曠宇紛爭', '開拓歷程']
KINDS = ['培養目標', '飾品提取', '擬造花萼（金）', '擬造花萼（赤）', '凝滯虛影', '侵蝕隧洞', '歷戰餘響']
PLACES = {'飾品提取': ['戲劇中人', '蟲蟲來襲', '鎏金追憶', '西風叢中', '月下朱殷', '紛爭不休', '蠹役飢腸', '永恆笑劇', '伴你入眠', '天劍如雨', '孽果盤生', '百年凍土', '溫柔話語', '浴火鋼心', '堅城不倒'], '擬造花萼（金）': ['回憶之蕾', '以太之蕾', '藏珍之蕾'], '侵蝕隧洞': ['霜風之徑', '迅拳之徑', '漂泊之徑', '睿治之徑', '聖頌之徑', '野焰之徑', '藥使之徑', '幽冥之徑', '夢潛之徑', '迷識之徑'], '歷戰餘響': ['寒潮的落幕', '毀滅的開端', '不死的神實']}


class Page:
    title = ('', '')
    def __init__(self, g): self.g = g
    def base(self, g):
        c = Canvas(g, '#20232c'); c.text(c.X('L', 84), 24, self.title[0], 15, '#e2c88a'); c.text(c.X('L', 84), 48, self.title[1], 20, bold=True); X = c.X('R', 1237); c.under = '#20232c'; c.poly('close', X, 39, 30, 30, 'white'); c.spot(X, 39, 26, self.leave)
        c.d.rounded_rectangle((c.X('C', 560), 6, c.X('C', 720), 62), 10, fill='#e7e2d6'); return c      # 真的頁面都有頭像、圖示這些亮的東西（2,400 多張真畫面，只有讀取中的會整頁都暗）；沒有的話會被當成讀取中
    def leave(self): self.g.scene = None


class Guide(Page):
    def __init__(self, g): super().__init__(g); self.t, self.kind, self.top, self.ktop = g.__dict__.get('gtab', 0), '培養目標', 0, 0
    @property
    def title(self): return ('星際和平指南', TABS[self.t])
    def set(self, i): self.t = self.g.gtab = i
    def drag(self, dx, dy, x, y):
        if self.t != 2: return
        if x < self.g.w*.42: self.ktop = max(0, min(3, self.ktop-round(dy/70)))
        else: self.top = max(0, min(max(0, len(PLACES.get(self.kind, []))-4), self.top-round(dy/95)))
    def draw(self, g):
        c = self.base(g)
        for i in range(6): x = c.X('L', 150+i*150); c.d.ellipse((x-16, 98, x+16, 130), outline='white', width=3); c.hot.append(((x-45, 84, x+45, 144), lambda i=i: self.set(i)))
        if self.t == 0:
            left = g.__dict__.setdefault('tasks', [0, 2, 2, 2]); done = all(s == 2 for s in left)       # 0 還沒做、1 做完沒領、2 領過了
            c.text(c.X('L', 220), 150, '行動摘要（九）', 18); c.text(c.X('L', 220), 300, f'{sum(s > 0 for s in left)}/4', 26, anchor='mm')
            for i, s in enumerate(left):
                y = 200+i*110; c.text(c.X('L', 440), y, f'行動目標{i+1}', 18)
                if s == 2: c.text(c.X('R', 1110), y, '✓', 24, anchor='mm')
                else: c.button(c.X('R', 1110), y, '領取' if s else '前往', (lambda i=i: (left.__setitem__(i, 2), g.note('領', '行動目標', i), setattr(g, 'scene', Got(g, self)))) if s else (lambda: None), 130, 40)
            if done: c.button(c.X('L', 220), 620, '領取', lambda: (g.note('領', '行動摘要'), g.__setattr__('tasks', [0, 0, 0, 0]), setattr(g, 'scene', Got(g, self))), 180)
            else: c.text(c.X('L', 220), 620, '完成目前階段所有任務後領取額外獎勵', 13, anchor='mm')
        elif self.t == 1:
            for i, s in enumerate(g.train):
                x = c.X('L', 180+i*230); c.d.rectangle((x, 260, x+210, 620), fill='#39404f'); c.text(x+105, 330, f'任務{i+1}', 18, anchor='mm')
                if s == 1: c.button(x+105, 580, '領取', lambda i=i: g.claim(i), 150)
                else: c.text(x+105, 580, '已領取' if s == 2 else '前往', 18, anchor='mm')
            for i in range(1, 6): x = g.w/2-428+184.4*i; c.d.ellipse((x-22, 166, x+22, 210), outline='#ddd', width=2); c.text(x, 223, f'{i}00', 17, anchor='mm'); c.spot(x, 188, 22, lambda i=i: g.chest(i))      # 12/18 真手機量的：寬螢幕的間隔是 184
        elif self.t == 2:
            if getattr(g, 'free', None) is None: c.text(c.X('R', 1090), 39, f'{g.power}/300', 18)
            else: c.text(c.X('R', 946), 39, f'{g.power}/300 +', 18); c.text(c.X('R', 1088), 39, f'{g.free}/12 +', 18)      # 照真畫面：加號貼在數字後面，會一起讀進來
            for k, n in enumerate(KINDS[self.ktop:self.ktop+4]): c.d.rectangle((c.X('L', 120), 190+k*90, c.X('L', 400), 265+k*90), fill='#5a6480' if n == self.kind else '#333a48'); c.text(c.X('L', 140), 228+k*90, n, 20); c.hot.append(((c.X('L', 120), 190+k*90, c.X('L', 400), 265+k*90), lambda n=n: (setattr(self, 'kind', n), setattr(self, 'top', 0))))
            if self.kind == '歷戰餘響':             # 真手機：一列 150 高，「進入」在名稱下面 75
                for k, n in enumerate(PLACES[self.kind][self.top:self.top+3]): y = 196+k*150; c.text(c.X('L', 667), y, n, 21); c.text(c.X('L', 680), y+25, '禁閉艙段', 15, '#aaa'); c.text(c.X('R', 1004), y+15, '30', 18); c.button(c.X('R', 1034), y+75, '進入', lambda n=n: self.enter(n), 110, 38)
            else:
              for k, n in enumerate(PLACES.get(self.kind, [])[self.top:self.top+4]): y = 215+k*100; c.d.rectangle((c.X('L', 440), y-40, c.X('R', 1200), y+40), fill='#2d3340'); c.text(c.X('L', 470), y-12, n, 21); c.text(c.X('L', 470), y+18, '可能獲得', 14, '#aaa'); c.button(c.X('R', 1110), y, '進入', lambda n=n: self.enter(n), 130, 40)
        elif self.t == 3:
            for k, n in enumerate(('忘卻之庭', '虛構敘事', '末日幻影')): c.text(c.X('L', 180), 230+k*90, n, 24, act=lambda n=n: setattr(self, 'pick', n))
            done, ship = g.__dict__.get('memory', 15), g.__dict__.get('ship', 6); pick = getattr(self, 'pick', None); shut = done < 15      # 「回憶」過了第 15 關才解鎖混沌回憶
            def go(what, ship=False): return lambda: (g.note('傳送', '天艟' if ship else what), setattr(g, 'scene', Loading(g, 2, lambda: setattr(g, 'scene', Tower(g, what, ship)))))
            if pick == '忘卻之庭' and shut:           # 真手機：點了「忘卻之庭」，右邊是「回憶」的清單，每一座各有「傳送」
                c.text(c.X('C', 620), 223, '回憶', 24)
                for k, (n, a, b) in enumerate((('永屹之城遺秘', done, 15), ('天艟求仙迷航錄', ship, 6))):
                    y = 394+k*178; c.text(c.X('C', 618), y, n, 21); c.text(c.X('C', 652), y+42, '進度', 17); c.text(c.X('C', 932), y+42, f'{a}/{b}', 17); c.text(c.X('C', 652), y+74, '星數', 17); c.text(c.X('C', 916), y+74, f'{a*3}/{b*3}', 17); c.button(c.X('C', 1085), y+61, '傳送', go('回憶', k == 1), 130, 40)
            elif pick or shut:
                c.text(c.X('R', 700), 220, '混沌回憶・漆黑殘響' if pick in (None, '忘卻之庭') else pick, 24)
                if pick is None: c.text(c.X('R', 700), 516, f'完成「永屹之城遺秘」解鎖混沌回憶（{done}/15）', 18)
                c.button(c.X('R', 1100), 600 if pick is None else 655, '傳送', go('回憶' if pick is None else pick))
        elif self.t == 4:
            pick = getattr(self, 'pick', None) or '貨幣戰爭'; shut = pick == '貨幣戰爭' and not g.__dict__.get('war_open'); pts = g.__dict__.get('points')
            for k, n in enumerate(('貨幣戰爭', '差分宇宙')): c.text(c.X('C', 152), 211+k*101, n, 22, act=lambda n=n: setattr(self, 'pick', n))
            if pick == '貨幣戰爭': c.text(c.X('C', 1055), 259, '入畫奇航', 18)
            if shut: c.text(c.X('C', 594), 386, '未解鎖', 20, anchor='mm')
            c.text(c.X('C', 120), 602, '剩餘時間', 17); c.text(c.X('C', 290), 602, '2天21小時', 17); c.text(c.X('C', 120), 631, '週期積分', 17)
            if pts: c.text(c.X('C', 322), 631, f'{pts[0]}/{pts[1]}', 17)
            c.button(c.X('C', 1042), 618, '前往參與', lambda: (g.note('參與', pick), setattr(g, 'scene', Loading(g, 2, lambda: setattr(g, 'scene', g.war_home() if pick == '貨幣戰爭' and not shut else None)))), 190, 40)
        elif self.t == 5 and not g.got.get('journey'): c.button(c.X('R', 1100), 300, '領取', lambda: (g.got.__setitem__('journey', 1), g.note('領', 'journey'), setattr(g, 'scene', Got(g, self))), 150)
        return c
    def enter(self, n): self.g.note('進入', n); self.g.scene = Loading(self.g, 2, lambda: setattr(self.g, 'scene', (Extract if self.kind == '飾品提取' else Domain)(self.g, self.kind, n)))


class Domain(Page):
    def __init__(self, g, kind, name): super().__init__(g); self.kind, self.name, self.n = kind, name, 1; self.title = ('', kind.split('（')[0])
    @property
    def cost(self): return (10 if '花萼' in self.kind else 40)*self.n
    def draw(self, g):
        c = self.base(g); c.text(c.X('R', 860), 130, self.name, 24); c.text(c.X('R', 1090), 39, f'{g.power}/300', 18)
        if '花萼' in self.kind: c.text(c.X('R', 970), 548, f'挑戰次數 {self.n}', 18); c.text(c.X('R', 1214), 577, '+', 26, anchor='mm'); c.spot(c.X('R', 1214), 577, 24, lambda: setattr(self, 'n', min(6, self.n+1)))
        c.button(c.X('R', 1085), 655, '挑戰', self.go); return c
    def go(self):
        if self.kind == '歷戰餘響' and self.g.__dict__.get('echo', 9) <= 0: self.g.popup = Popup('歷戰餘響次數已耗盡，繼續挑戰將無法獲得獎勵，是否繼續？', lambda: self.g.note('白打'), lambda: setattr(self.g, 'popup', None)); return
        if self.g.power < self.cost: self.g.popup = Popup('開拓力不足，是否使用燃料補充開拓力？', lambda: self.g.note('用燃料'), lambda: setattr(self.g, 'popup', None)); return
        self.g.scene = Team(self.g, self)


class Team(Page):
    title = ('', '隊伍')
    def __init__(self, g, back): super().__init__(g); self.b = back
    def draw(self, g): c = self.base(g); c.text(g.w/2, 300, '隊伍1', 20, anchor='mm'); c.button(c.X('R', 1080), 655, '開始挑戰', self.go); return c
    def go(self):
        def over(): self.g.power -= self.b.cost; self.g.note('打完', self.b.name, self.b.n); self.g.scene = Again(self.g, self.b, self.go)
        f = Fight(self.g, 8, over); f.quick = True; self.g.scene = f


class Extract(Page):
    """飾品提取：按「開始挑戰」就進場，沒有「挑戰」那一步；隊伍在中間，空的時候要先選預設編隊。"""
    title = ('差分宇宙', '飾品提取')
    def __init__(self, g, kind, name): super().__init__(g); self.name, self.n, self.panel, self.toast = name, 1, False, 0
    def tick(self, dt): self.toast = max(0, self.toast-dt)
    def draw(self, g):
        c = self.base(g); team = g.__dict__.setdefault('squad', 4)
        if self.panel:
            c.text(c.X('L', 350), 57, '預設編隊', 18, act=lambda: setattr(self, 'panel', 'list'))
            if self.panel == 'list':
                for i in range(3): c.text(c.X('L', 60), 110+i*110, f'隊伍{i+1}', 18); c.hot.append(((c.X('L', 40), 98+i*110, c.X('L', 456), 180+i*110), lambda i=i: (g.note('選隊', i+1), setattr(g, 'squad', 4))))
            c.spot(c.X('R', 1237), 39, 26, lambda: setattr(self, 'panel', False)); return c
        c.text(c.X('C', 695), 93, self.name, 24, anchor='mm')
        for i in range(4): x = c.X('C', 548+i*78); c.d.ellipse((x-30, 487, x+30, 547), fill='#8a93a8' if i < team else '#e9e9e9'); i < team or c.text(x, 517, '+', 26, '#333', anchor='mm'); c.spot(x, 517, 30, lambda: setattr(self, 'panel', True))
        c.button(c.X('R', 1080), 655, '開始挑戰', self.go)
        if self.toast: c.text(g.w/2, 330, '請配置出戰隊伍', 22, '#ffd58a', anchor='mm')
        return c
    def go(self, asked=()):
        g = self.g; close = lambda: setattr(g, 'popup', None)
        if not g.squad: self.toast = 2.5; return
        if g.squad < 4 and 1 not in asked: g.popup = Popup('仍有角色位空缺，是否繼續？', lambda: (close(), self.go((*asked, 1))), close); return
        if g.__dict__.get('no_save') and 2 not in asked: g.popup = Popup('當前不存在任何存檔，是否直接開始戰鬥？', lambda: (close(), self.go((*asked, 2))), close); return
        if not g.free and g.power < 40: g.popup = Popup('開拓力不足，是否使用燃料補充開拓力？', lambda: g.note('用燃料'), close); return
        g.scene = Loading(g, 3, lambda: setattr(g, 'scene', Arena(g, self)))
    @property
    def cost(self): return 0 if self.g.free else 40
    def fight(self):
        g = self.g
        def over():
            if g.__dict__.get('weak'): g.note('打輸', self.name); g.scene = Again(g, self, self.fight, '挑戰失敗'); return
            g.note('打完', self.name, '沉浸器' if g.free else '體力')
            if g.free: g.free -= 1
            else: g.power -= 40
            g.scene = Again(g, self, self.fight)
        f = Fight(g, 8, over); f.quick = True; g.scene = f


class Arena(Page):
    """首領的場地：首領在正前方 far 公尺，走過去揮到才會開打。左上角是離開的箭頭。"""
    def __init__(self, g, b): super().__init__(g); self.b, self.far, self.map = b, g.__dict__.get('arena', 12.0), World(['#######', '#.....#', '#.....#', '#.....#', '#.....#', '#######'], (3, 4))
    def tick(self, dt):
        if self.g.stick and abs(self.g.stick[0]) < 20: self.far = max(1.0, self.far-self.g.SPEED*self.g.stick[1]*dt)
    def draw(self, g):
        c = Canvas(g, '#000'); c.im.paste(g.background((40, 30, 60), (80, 60, 90))); c.d = ImageDraw.Draw(c.im)
        w, g.world = g.world, self.map; g.minimap(c); g.world = w
        c.text(c.X('L', 45), 22, '差分宇宙', 17); c.text(g.w/2, 42, '等級80', 16, '#d8d8d8', anchor='mm'); c.text(g.w/2, 64, '蟲群之母', 18, anchor='mm')
        x = c.X('L', 54); c.d.rectangle((x-14, 55, x+14, 84), outline='white', width=3); c.d.polygon([(x-10, 70), (x, 61), (x, 79)], fill='white'); c.d.rectangle((x, 67, x+9, 73), fill='white')
        c.spot(x, 70, 16, lambda: setattr(g, 'popup', Popup('是否離開？本次挑戰不會消耗沉浸器和開拓力。', lambda: (setattr(g, 'popup', None), g.note('離開場地'), setattr(g, 'scene', Loading(g, 2, g.close))), lambda: setattr(g, 'popup', None))))
        c.d.ellipse((c.X('L', 248)-70, 490, c.X('L', 248)+70, 630), outline='#cfd6dd', width=3); x = c.X('R', 1053); c.d.ellipse((x-40, 511, x+40, 591), outline='white', width=3); c.spot(x, 551, 40, self.hit); return c
    def hit(self): self.g.note('揮', round(self.far, 1)); self.far < 3.5 and self.b.fight()


class Again(Page):
    def __init__(self, g, b, go, result='挑戰成功'): super().__init__(g); self.b, self.go, self.result = b, go, result
    def draw(self, g):
        c = Canvas(g, '#14161d'); c.text(g.w/2, 120, self.result, 40, '#f0d9a0', True, 'mm'); c.button(g.w/2-205, 610, '退出關卡', lambda: setattr(g, 'scene', None), 250); c.button(g.w/2+205, 610, '再來一次', self.more, 250); return c
    def more(self):
        if self.g.power < self.b.cost: self.g.popup = Popup('開拓力不足，是否使用燃料補充開拓力？', lambda: self.g.note('用燃料'), lambda: setattr(self.g, 'popup', None))
        else: self.go()


class Menu(Page):
    def __init__(self, g): super().__init__(g); self.top = 0
    def drag(self, dx, dy, x, y): self.top = max(0, min(2, self.top-round(dy/90)))
    def draw(self, g):
        c = Canvas(g, '#0f1218'); X = c.X('R', 1237); c.under = '#0f1218'; c.poly('close', X, 39, 30, 30, 'white'); c.spot(X, 39, 26, self.leave); c.spot(X, 227, 24, lambda: setattr(g, 'scene', Claim(g, '郵箱', '全部領取', 'mail')))
        items = [('短信', None), ('委託', lambda: setattr(g, 'scene', Dispatch(g))), ('合成', None), ('好友', None), ('旅情事記', lambda: g.open('event_menu')), ('成就', lambda: setattr(g, 'scene', Claim(g, '成就', '一鍵領取', 'ach'))), ('商店', None), ('無名勳禮', lambda: setattr(g, 'scene', Pass(g)))]
        for k, (n, a) in enumerate(items[self.top*2:self.top*2+6]):
            x, y = c.X('R', 820+(k % 3)*140), 330+(k//3)*130; c.d.rounded_rectangle((x-24, y-66, x+24, y-18), 10, fill='#e3e8f0')      # 真的選單有一整排亮亮的圖示（54 張真畫面最暗的也有 173），不會被當成讀取中
            c.text(x, y, n, 18, anchor='mm', act=a or (lambda: None), pad=30)
        return c


class Dispatch(Page):
    title = ('', '委託')
    def draw(self, g):
        c = self.base(g); n = g.jobs; old = g.__dict__.get('old_dispatch')
        if n: c.button(c.X('R', 1010), 633, '領取獎勵', lambda: setattr(g, 'scene', Sent(g)) if old else self.take(), 300)
        else: c.text(c.X('R', 1010), 360, '委託正在進行中' if old else '委託派遣中，每小時可持續獲得獎勵帕！', 18, anchor='mm')
        return c


    def take(self): g = self.g; g.jobs = 0; g.note('領', 'dispatch'); g.scene = Loading(g, g.__dict__.get('lag', .3), lambda: setattr(g, 'scene', Got(g, self)))      # 現在的委託會一直派著，領完就好


class Sent(Page):
    """舊版：領完要按「再次派遣」。"""
    def draw(self, g): c = Canvas(g, '#101218'); c.text(g.w/2, 150, '獲得物品', 30, '#f0d9a0', True, 'mm'); c.button(g.w/2+200, 600, '再次派遣', self.go, 220); c.text(g.w/2, 668, '點選空白處關閉', 18, anchor='mm'); return c
    def go(self): self.g.jobs -= 1; self.g.note('派遣'); self.g.scene = Dispatch(self.g)


class Claim(Page):
    def __init__(self, g, name, label, key): super().__init__(g); self.title = ('', name); self.label, self.key = label, key
    def draw(self, g):
        c = self.base(g); done = g.got.get(self.key)
        if self.key == 'mail': c.button(c.X('L', 360), 655, self.label, (lambda: g.note('按了灰的')) if done else self.go, 240, fill='#8d8f96' if done else '#deb874')      # 信箱的按鈕一直都在，沒有附件就變灰
        elif not done: c.button(c.X('L', 360), 655, self.label, self.go, 240)
        return c
    def go(self): g = self.g; g.got[self.key] = 1; g.note('領', self.key); g.scene = Loading(g, g.__dict__.get('lag', .3), lambda: setattr(g, 'scene', Got(g, self)))


class Pass(Page):
    def __init__(self, g): super().__init__(g); self.t = 0; self.title = ('無名勳禮', '獎勵')
    def draw(self, g):
        self.title = ('無名勳禮', ('獎勵', '任務')[self.t]); c = self.base(g); k = f'pass{self.t}'
        for i, y in ((0, 120), (1, 211)): c.d.ellipse((c.X('L', 40), y-18, c.X('L', 76), y+18), outline='white', width=3); c.spot(c.X('L', 58), y, 26, lambda i=i: setattr(self, 't', i))
        g.got.get(k) or c.button(c.X('R', 900), 670, '一鍵領取', lambda: (g.got.__setitem__(k, 1), g.note('領', k), setattr(g, 'scene', Got(g, self))), 240); return c


class Tower(Page):
    """關卡列表：編號下面是星數，前一關沒過就還沒解鎖。過關的星瓊要自己點角落有驚嘆號的獎勵圖示去領。
    末日幻影的編號在最下面、星星在右邊，選好之後按中間的「前往挑戰」。"""
    def __init__(self, g, name, ship=False):
        super().__init__(g); self.name, self.key = name, '天艟' if ship else name; self.title = ('忘卻之庭', '回憶') if name == '回憶' else ('逐光撿金', name); self.sel = None; past = g.__dict__.get('ship', 6) if ship else g.memory
        if self.key not in g.stars: g.stars[self.key] = [3]*past+[0]*((6 if ship else 15)-past) if name == '回憶' else [3, 0, 0, 0]
        self.off = max(0, min(len(g.stars[self.key])-3, past-1)) if name == '回憶' else 0      # 「回憶」打開時停在打到的地方
    def drag(self, dx, dy, x, y): self.off = max(0, min(max(0, len(self.g.stars[self.key])-3), self.off-round(dx/300)))
    def stars(self, c, x, y, n):
        for j in range(3): X = x+8+j*20; c.d.polygon([(X, y-8), (X+8, y), (X, y+8), (X-8, y)], fill=(255, 200, 112) if j < n else (100, 109, 134))
    def draw(self, g):
        c = self.base(g); s = g.stars[self.key]; shadow = self.name == '末日幻影'
        if shadow:
            for k in range(len(s)): x = c.X('C', 340+k*190); c.text(x, 650, f'{k+1:02d}', 26, bold=True, act=lambda k=k: setattr(self, 'sel', k), pad=20); self.stars(c, x+50, 650, s[k])
            if self.sel is not None: c.text(c.X('C', 640), 300, f'難度 {self.sel+1}', 24, anchor='mm'); c.button(c.X('C', 640), 560, '前往挑戰', lambda: self.enter(self.sel), 240)
        else:
            for k in range(self.off, min(len(s), self.off+3)): x, y = c.X('L', 260+(k-self.off)*300), 330; c.text(x, y, f'{k+1:02d}', 34, bold=True, act=lambda k=k: self.enter(k), pad=30); self.stars(c, x, y+34, s[k])
        x, y = (c.X('L', 80), 566) if shadow else (c.X('R', 1212), 648); c.d.rounded_rectangle((x-22, y-18, x+22, y+22), 6, outline='white', width=3); c.spot(x, y, 34, lambda: setattr(g, 'scene', Prizes(g, self)))
        if g.prizes.get(self.name): X, Y = x+20, y-18; c.d.ellipse((X-10, Y-10, X+10, Y+10), fill=(196, 30, 52)); c.d.rectangle((X-1, Y-6, X+1, Y+1), fill='white'); c.d.rectangle((X-1, Y+4, X+1, Y+6), fill='white')
        return c
    def enter(self, k):
        if k and not self.g.stars[self.key][k-1]: self.g.note('還沒解鎖', k+1); return
        self.g.scene = Boss(self.g, self, k) if self.name == '末日幻影' else Lineup(self.g, self, k)


class Prizes(Page):
    """星數獎勵：一列一列按「領取」，每按一次跳一次「獲得物品」。"""
    title = ('', '挑戰獎勵')
    def __init__(self, g, back): super().__init__(g); self.b = back
    def leave(self): self.g.scene = self.b
    def draw(self, g):
        c = self.base(g); n = g.prizes.get(self.b.name, 0)
        for i in range(4):
            y = 180+i*100; c.d.rectangle((c.X('C', 400), y-38, c.X('C', 1060), y+38), fill='#39404f'); c.text(c.X('C', 420), y, f'累計獲得 {(i+1)*3} 顆星', 18)
            if i < n: c.button(c.X('C', 980), y, '領取', self.take, 120, 40, fill='#f8be42')
            else: c.text(c.X('C', 980), y, '已領取', 18, anchor='mm')
        return c
    def take(self): g = self.g; g.prizes[self.b.name] -= 1; g.note('領', '星數獎勵', self.b.name); g.scene = Got(g, self)


class Boss(Page):
    """末日幻影開打之前先介紹首領。"""
    title = ('末日幻影', '首領資訊')
    def __init__(self, g, back, k): super().__init__(g); self.b, self.k = back, k
    def draw(self, g): c = self.base(g); c.text(g.w/2, 300, '節點一的首領', 22, anchor='mm'); c.button(c.X('R', 1110), 655, '下一步', lambda: setattr(g, 'scene', Lineup(g, self.b, self.k))); return c


class Lineup(Page):
    title = ('', '編隊')
    def __init__(self, g, back, k): super().__init__(g); self.b, self.k, self.sure = back, k, False
    def draw(self, g):
        c = self.base(g); shadow = self.b.name == '末日幻影'
        if getattr(g, 'empty_team', False) and not shadow:      # 左邊是角色列表，點一下就排進去
            for k in range(16): x, y = c.X('L', 80+112*(k % 4)), 174+132*(k//4); c.d.rectangle((x-48, y-44, x+48, y+44), fill='#59627a'); c.spot(x, y, 40, lambda k=k: self.seat(k))      # 真手機：一列四個
            for i, y in enumerate((467, 561)): c.d.rounded_rectangle((c.X('R', 376), y-38, c.X('R', 1248), y+38), 8, outline='white' if i == getattr(g, 'row', 0) else '#777', width=2); c.spot(c.X('R', 900), y, 34, lambda i=i: setattr(g, 'row', i))
        if self.sure: c.text(c.X('R', 900), 530, '目前隊伍', 18); c.button(c.X('R', 1120), 590, '前往挑戰', self.ask, 220); return c
        if shadow: c.text(c.X('L', 60), 100, '角色列表', 18)
        c.text(c.X('R', 900), 200, '節點一', 18); c.text(c.X('R', 900), 360, '節點二', 18)
        c.button(c.X('R', 1126), 660, '確認' if shadow else {'忘卻之庭': '「混沌回憶」', '虛構敘事': '進入故事', '回憶': '「回憶」'}[self.b.name], self.agree if shadow else self.go, 220); return c
    def seat(self, k):
        g = self.g; g.note('選人', k); teams = g.__dict__.setdefault('teams', [[], []]); row = teams[g.__dict__.get('row', 0)]
        if k in teams[0]+teams[1] or len(row) >= 4: g.note('排不進去', k); return
        row.append(k)
        if all(len(t) == 4 for t in teams) and not g.__dict__.get('stubborn'): g.empty_team = False
    def agree(self): self.g.note('隊伍沒排') if getattr(self.g, 'empty_team', False) else setattr(self, 'sure', True)
    def ask(self): self.g.popup = Popup('繼續挑戰將清空當前挑戰隊伍和對應節點積分，是否繼續？', lambda: (setattr(self.g, 'popup', None), self.go()), lambda: setattr(self.g, 'popup', None))
    def go(self):
        g = self.g; g.node = 0; shadow = self.b.name == '末日幻影'; nodes = g.__dict__.get('nodes', 1 if self.b.name == '回憶' else 2)
        if getattr(g, 'empty_team', False): g.note('隊伍沒排'); return
        win = (self.b.name, self.k+1) != g.hard
        def node():
            g.give_up = lambda: setattr(g, 'popup', Popup('是否終止挑戰？', lambda: (setattr(g, 'popup', None), g.note('終止挑戰'), setattr(g, 'turns', None), setattr(g, 'quest', None), setattr(g, 'scene', self.b)), lambda: setattr(g, 'popup', None)))
            g.node += 1; g.turns = 30; g.world = World(MAP, at(1, 7), 90); g.quest = Enemy(g, at(5, 7), after, win) if not g.__dict__.get('nobody') else None; g.scene = Note(g) if g.node == 1 else None
        def after():
            g.quest = g.turns = None
            if not win: g.note('沒過', self.b.name, self.k+1); g.scene = Won(g, self.b, False)
            elif g.node < nodes: g.scene = Between(g, self.b, node) if shadow or nodes > 2 else Loading(g, 2, node)
            else:
                g.stars[self.b.key][self.k] = 3; g.prizes[self.b.name] = g.prizes.get(self.b.name, 0)+1; g.note('過關', self.b.name, self.k+1); g.scene = Won(g, self.b, True)
                if self.b.key == '天艟': g.ship = max(g.ship, self.k+1)
                elif self.b.name == '回憶': g.memory = max(g.memory, self.k+1)
        g.scene = Loading(g, 2, node)


class Note:
    """進場時的本期說明，點空白處關掉。"""
    def __init__(self, g): self.g = g
    def draw(self, g): c = Canvas(g, '#1a1d28'); c.text(g.w/2, 260, '本期效果說明', 26, anchor='mm'); c.text(g.w/2, 660, '點選空白處關閉', 20, anchor='mm'); return c
    def tap(self, x, y): self.g.scene = None


class Between(Page):
    """末日幻影、星啟模式：一個節點打完，要自己按「前往節點二」；旁邊就是「返回」，按錯就白打了。"""
    def __init__(self, g, b, go): super().__init__(g); self.b, self.go = b, go
    def draw(self, g):
        c = Canvas(g, '#14161d'); c.text(g.w/2, 120, '挑戰結束', 40, '#f0d9a0', True, 'mm'); c.button(g.w/2-200, 640, '返回'+self.b.name, lambda: (g.note('中途離開', self.b.name), setattr(g, 'scene', self.b)), 300)
        c.button(g.w/2+200, 640, '前往節點'+'一二三四'[g.node], lambda: (g.note('下一個節點', g.node+1), setattr(g, 'scene', Loading(g, 2, self.go))), 300); return c


class Enemy(Quest):
    def __init__(self, g, at, done, win): super().__init__(g, '', [dict(goal='', spot=at, enemy=True, win=win)]); self.done = done
    def beat(self): self.g.quest = None; self.done()
    lose = beat


class Won(Page):
    """結算。末日幻影第一下只會把詳細積分展開，要再按一次才離開。"""
    def __init__(self, g, b, win): super().__init__(g); self.b, self.win, self.open = b, win, b.name != '末日幻影'
    def draw(self, g):
        c = Canvas(g, '#14161d'); c.text(g.w/2, 120, '挑戰成功' if self.win else '挑戰失敗', 40, '#f0d9a0', True, 'mm')
        if self.open and self.b.name == '末日幻影': c.text(g.w/2, 300, '詳細積分', 24, anchor='mm')
        c.button(g.w/2, 640, '返回'+('忘卻之庭' if self.b.name == '回憶' else self.b.name), self.leave, 300); return c
    def leave(self):
        if not self.open: self.open = True
        else: self.g.scene = self.b


def chores(g, power=157):
    demo(g); g.power, g.jobs, g.got, g.train, g.chests, g.floor = power, 3, {}, [1, 0, 1, 2], set(), 2; g.stars, g.hard = {}, ('末日幻影', 3); g.prizes, g.memory = {}, 15
    def claim(i): g.train[i] = 2; g.note('實訓', i)
    def chest(i):
        if i <= 3 and i not in g.chests: g.chests.add(i); g.scene = Got(g, g.scene); g.gtab = 1
    g.claim, g.chest = claim, chest; g.pages.update(guide=Guide, menu=Menu)
    g.open_menu = True

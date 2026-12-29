"""假遊戲的「常時傳略」清單與幾種活動。版面位置照玩家真手機截圖量的，圖案都是色塊。"""
from guide import *


class Event:
    def __init__(self, name, note, tags, left, state='可開啟', kind='fight'): self.name, self.note, self.tags, self.left, self.state, self.kind = name, note, tags, left, state, kind; self.full = self.start = left; self.done = 0


class Limited(Event):
    """旅程焦點上的限時活動：名稱、剩多久、一共多少、已經拿了多少、星瓊還是車票、在哪一區。"""
    def __init__(self, name, rest, full, got=0, unit='星瓊', kind='fight', part='進行中'): super().__init__(name, rest, '', full-got, kind=kind); self.full, self.unit, self.part = full, unit, part


class Hub(Page):
    """左邊深色分頁、右邊兩欄卡片；第一個分頁是旅程焦點（限時活動）。"""
    LIST, FOCUS = (130, 611), (263, 658)
    def __init__(self, g): super().__init__(g); self.top = self.ltop = 0; self.tab = g.__dict__.get('hubtab', '旅程焦點')
    def long(self):
        """整份清單有多高。"""
        if self.tab == '旅程焦點': return 90+16+sum(44+101*sum(e.part == p for e in self.g.timed_all) for p in self.parts())+20
        return 222*((len(self.items())+1)//2)+20
    def drag(self, dx, dy, x, y):
        if getattr(self, 'veil', 0): return
        if x < self.g.pad+326: self.ltop = max(0, min(60, self.ltop-dy)); return
        a, b = self.FOCUS if self.tab == '旅程焦點' else self.LIST
        if not a <= y <= b+30: self.g.note('捲空了', round(y)); return
        self.top = max(0, min(max(0, self.long()-(b-a)), self.top-dy))
    def items(self): return [e for e in self.g.events_all if e.left > 0]
    def parts(self): return list(dict.fromkeys(e.part for e in self.g.timed_all))
    def bar(self, c):
        a, b = self.FOCUS if self.tab == '旅程焦點' else self.LIST; long = self.long()
        if long <= b-a or self.tab not in ('旅程焦點', '常時傳略') or getattr(self.g, 'no_bar', False): return
        x = c.X('R', 1225); size = (b-a)*(b-a)/long; at = a+(b-a-size)*self.top/(long-(b-a)); c.d.rectangle((x, a, x+2, b), fill='#a4a7b4'); c.d.rectangle((x, at, x+2, at+size), fill='#3c3c44')
    def focus(self, c, g):
        mid = g.w/2; y = 263-self.top; c.d.rectangle((mid-404, y, mid+642, y+90), fill='#4f86a6'); c.text(mid-271, y+43, '特殊獎勵', 24, bold=True); y += 106
        for part in self.parts():
            c.d.rectangle((mid-405, y, mid+644, y+27), fill='#5a9bd8'); c.d.rectangle((mid-400, y+5, mid-396, y+22), fill='white'); c.text(mid-386, y+13, part, 17); y += 34
            for e in (e for e in g.timed_all if e.part == part):
                m = y+51; y += 101
                if m < 200 or m > 740: continue
                c.d.rectangle((mid-405, m-46, mid+644, m+46), fill='#ecedf2'); c.d.rectangle((mid-397, m-34, mid-222, m+30), fill=(150, 90+len(e.name)*9 % 120, 120)); c.text(mid-212, m-14, e.name, 22, '#222', True)
                if e.note: c.d.rounded_rectangle((mid-212, m+5, mid-90, m+29), 11, fill='#2b2b30'); c.d.ellipse((mid-208, m+9, mid-192, m+25), outline='#f0c45c', width=2); c.text(mid-185, m+17, e.note, 18, '#f0c45c')
                c.d.ellipse((mid+244, m-34, mid+312, m+34), fill='#dcd2bd')
                if e.unit == '星瓊': c.d.polygon([(mid+278, m-24), (mid+300, m), (mid+278, m+24), (mid+256, m)], fill='#8fb8f0')
                else: c.d.rectangle((mid+262, m-20, mid+294, m+20), fill='#a8703c')
                c.text(mid+330, m, '進度：', 19, '#333', True); c.text(mid+511, m, f'{e.full-e.left}/{e.full}', 21, '#555', True, 'rm'); c.d.ellipse((mid+560, m-30, mid+620, m+30), outline='#c8cad2', width=5); c.d.polygon([(mid+582, m-10), (mid+602, m), (mid+582, m+10)], fill='#222')
                if 250 < m < 675: c.hot.append(((mid+556, m-34, mid+624, m+34), lambda e=e: self.enter(e)))
        c.d.rectangle((0, 0, g.w, 256), fill='#a5a8b8'); c.d.rectangle((mid-405, 103, mid+643, 132), fill='#e9983a'); c.text(mid-387, 118, '本期獎勵進度', 20, bold=True); c.d.rectangle((mid-405, 133, mid+643, 246), fill='#eeeef2')
        for x, unit, right in ((mid-275, '星瓊', mid+81), (mid+257, '星軌專票', mid+626)):
            mine = [e for e in g.timed_all if e.unit == unit]
            if mine: c.text(x, 195, unit, 22, '#222', True); c.text(right, 192, f'{sum(e.full-e.left for e in mine)}/{sum(e.full for e in mine)}', 30, '#444', True, 'rm')
        c.d.rectangle((0, 672, g.w, 720), fill='#c9cbd6')
    def draw(self, g):
        c = Canvas(g, '#b9bccb'); L = lambda x: c.X('L', x-70+0); mid = g.w/2
        items = self.items() if self.tab == '常時傳略' else []
        for k, e in enumerate(items):
            x = mid-320 if k % 2 == 0 else mid+124; y = 147+(k//2)*222-self.top
            if y < 60 or y > 700: continue
            hue = (120+k*37 % 120, 90+k*53 % 130, 150); c.d.rectangle((x, y-17, x+410, y+106), fill=hue); c.d.rectangle((x, y-9, x+14+len(e.tags)*15, y+13), fill='#26262c'); c.text(x+10, y+2, e.tags, 16)
            if e.state in ('可開啟', '暫不可開啟'): c.d.rectangle((x, y+21, x+100, y+43), fill='#f2efe9'); c.text(x+10, y+32, e.state, 16, '#8a6d3b')
            c.d.rectangle((x, y+106, x+410, y+171), fill='#f6f6f7' if e.state != '暫不可開啟' else '#d4d4d6'); c.text(x+10, y+126, e.name, 22, '#111', True); c.text(x+10, y+152, e.note, 18, '#777'); c.text(x+354, y+90, '剩餘', 15, '#111', anchor='mm'); c.text(x+354, y+155, str(e.left), 17, '#111', True, 'mm')
            if e.state not in ('可開啟', '暫不可開啟'): c.d.rectangle((x, y+171, x+410, y+183), fill='#444'); c.text(x+205, y+177, e.state, 16, anchor='mm')
            c.hot.append(((x, y-17, x+410, y+171), lambda e=e: self.enter(e)))
        if self.tab == '旅程焦點' and g.timed_all: self.focus(c, g)
        else: c.d.rectangle((0, 0, g.w, 118), fill='#a5a8b8'); c.d.rectangle((0, 632, g.w, 720), fill='#c9cbd6')
        self.bar(c)
        c.d.rectangle((0, 0, L(326), 720), fill='#212229'); c.text(L(150), 24, '循星歸程', 17, '#e8c98a'); c.text(L(174), 48, '21天21小時', 19, '#e8c98a')
        for k, n in enumerate(('旅程焦點', '常時傳略', '金裝自選', '三日簽到', '星瓊加倍', '歸程福利')):
            y = 118+k*90-self.ltop
            if y > 575: continue
            if n == self.tab: c.d.rectangle((0, y-44, L(326), y+46), fill='#f0aa58')
            c.text(L(155), y, n, 21, '#111' if n == self.tab else '#bbb', bold=n == self.tab); c.hot.append(((0, y-44, L(326), y+45), lambda n=n: self.pick(n)))
        if self.tab != '旅程焦點':
            for k, n in enumerate(('全部', '劇情', '休閒', '戰鬥')): c.text(mid-120+k*163, 89, n, 21, '#222', anchor='mm')
        if self.tab == '常時傳略': c.text(mid-345, 664, '版本順序', 20, '#222'); c.text(mid+450, 664, '顯示已完成', 20, '#444')
        if self.tab == '三日簽到' and not g.got.get('sign'): c.button(mid+300, 600, '領取', lambda: (g.got.__setitem__('sign', 1), g.note('領', '簽到'), setattr(g, 'scene', Got(g, self))))
        if self.tab == '歸程福利' and not g.got.get('gift'): c.button(mid+300, 600, '領取', lambda: (g.got.__setitem__('gift', 1), g.note('領', '福利'), setattr(g, 'scene', Got(g, self))))
        if self.tab == '金裝自選': c.button(mid+300, 600, '領取', lambda: g.note('亂選', '金裝自選'))
        c.d.rounded_rectangle((0, 586, L(290), 630), 20, fill='#f7a63a'); c.text(L(152), 606, '「重逢簽到」禮包', 17, '#111'); c.hot.append(((0, 586, L(290), 630), lambda: g.note('買禮包')))
        c.text(c.w-c.g.pad-190, 35, '回歸問卷', 19, '#ddd'); X = c.X('R', 1237); c.under = '#a5a8b8'; c.poly('close', X, 37, 30, 30, 'white'); c.spot(X, 37, 26, self.leave)
        if getattr(self, 'veil', 0) > g.clock.t:      # 切回遊戲時重新連線：整頁變暗、轉圈圈，點和捲都沒有用
            c.im = Image.blend(c.im, Image.new('RGB', c.im.size, 'black'), .72); c.d = ImageDraw.Draw(c.im); c.hot = []; a = g.clock.t*3; c.d.ellipse((mid+30*math.cos(a)-5, 355+30*math.sin(a), mid+30*math.cos(a)+5, 365+30*math.sin(a)), fill='white')
        else: self.veil = 0
        return c
    def pick(self, n): self.tab = self.g.hubtab = n; self.top = 0
    def enter(self, e):
        g = self.g; g.note('開', e.name)
        if e.state == '暫不可開啟': g.note('還沒解鎖', e.name); return
        if e.state == '可開啟': e.state = '0%'
        if e.kind == 'coins': from coins import CoinsHome as page
        elif e.kind == 'war': from war import WarHome as page
        else: page = {'fight': Stages, 'story': Intro, 'game': Puzzle, 'arcade': Arcade, 'trap': Trap, 'dead': Dead}[e.kind]
        g.scene = page(g, e)


class Stages(Page):
    """戰鬥型：三關，打完要領獎；編隊頁是空的，要先按快速編隊。"""
    def __init__(self, g, e): super().__init__(g); self.e = e; self.title = ('常時傳略', e.name)
    def draw(self, g):
        c = self.base(g); e = self.e
        for k in range(3): c.text(c.X('L', 200), 200+k*90, f'第{k+1}回  ' + ('已完成' if k < e.done else '未完成'), 22)
        c.text(c.X('R', 1000), 90, '活動商店', 18, act=lambda: g.note('商店'))
        if e.done and e.left == e.start-(e.done-1)*e.start//3: c.button(c.X('R', 900), 655, '領取', self.claim)
        elif e.done < 3: c.button(c.X('R', 1100), 655, '開始挑戰', lambda: setattr(g, 'scene', Pick(g, self)))
        return c
    def claim(self): e = self.e; e.left = e.start-e.done*e.start//3 if e.done < 3 else 0; self.g.note('領', e.name, e.left); self.g.scene = Got(self.g, self if e.left else None)


class Pick(Page):
    title = ('', '編隊')
    def __init__(self, g, b): super().__init__(g); self.b, self.ready = b, False
    def draw(self, g):
        c = self.base(g); c.text(g.w/2, 300, '流螢　阮•梅' if self.ready else '尚未選擇角色', 22, anchor='mm'); c.button(c.X('R', 860), 655, '快速編隊', lambda: setattr(self, 'ready', True)); c.button(c.X('R', 1100), 655, '開始戰鬥', self.go); return c
    def go(self):
        if not self.ready: self.g.note('沒人'); return
        def over(): self.b.e.done += 1; self.g.note('過關', self.b.e.name, self.b.e.done); self.g.scene = self.b
        self.g.scene = Fight(self.g, 8, over)


class Intro(Page):
    """劇情型：活動頁有「前往參與」，傳送過去做一個任務。"""
    def __init__(self, g, e): super().__init__(g); self.e = e; self.title = ('常時傳略', e.name)
    def draw(self, g): c = self.base(g); c.text(c.X('L', 200), 300, '在廣場上幫忙尋找走失的小狗。', 20); c.button(c.X('R', 1100), 655, '前往參與', self.ask); return c
    def ask(self): self.g.popup = Popup('是否傳送至活動所在地圖？', self.go, lambda: setattr(self.g, 'popup', None))
    def go(self):
        g, e = self.g, self.e; g.popup = None
        def finish(q): e.left = 0; g.note('領', e.name, 0); q.next()
        q = Quest(g, '小狗去哪了', [dict(goal='向居民打聽小狗', spot=at(8, 3), prompt='居民', do=lambda q: setattr(g, 'scene', Talk(g, ['剛剛還在這裡。', '往廣場跑了。'], q.next))),
                                  dict(goal='帶回小狗', spot=at(2, 7), prompt='帶走小狗', kind='go', do=lambda q: finish(q))])
        def land(): g.scene = None; g.world = World(MAP, at(1, 1), 90); q.tracked = True; g.quest = q; g.clock.hooks.append(lambda dt: q.over or q.check(dt))
        g.scene = Loading(g, 2, land)


class Puzzle(Page):
    """小遊戲：要照順序點三個色塊，沒有字可以看。"""
    def __init__(self, g, e): super().__init__(g); self.e, self.i = e, 0; self.title = ('常時傳略', e.name)
    def draw(self, g):
        c = self.base(g)
        for k, (x, col) in enumerate(((300, '#e05a5a'), (640, '#58b368'), (980, '#4f7fe0'))):
            X = c.X('C', x); c.d.rectangle((X-70, 260, X+70, 400), fill=col if k >= self.i else '#444'); c.hot.append(((X-70, 260, X+70, 400), lambda k=k: self.hit(k)))
        return c
    def hit(self, k):
        if k == self.i: self.i += 1
        else: self.i = 0
        if self.i == 3: self.e.left = 0; self.g.note('領', self.e.name, 0); self.g.scene = Got(self.g, None)


class Arcade:
    """像戰鬥的小遊戲：右上角只有暫停鈕、幾乎沒有字，要一直點紅球。"""
    def __init__(self, g, e): self.g, self.e, self.i = g, e, 0
    def draw(self, g):
        c = Canvas(g, '#2b3350'); c.under = '#2b3350'; c.poly('pause', c.X('R', 1232), 40, 13, 16, 'white'); c.text(c.X('L', 100), 60, f'第{self.i+1}球', 22); x = c.X('C', 500+self.i*140); c.d.ellipse((x-40, 320, x+40, 400), fill='#e05a5a'); c.spot(x, 360, 40, self.hit); c.spot(c.X('R', 1232), 40, 24, lambda: setattr(g, 'popup', Popup('遊戲暫停中', lambda: (setattr(g, 'popup', None), setattr(g, 'scene', None), g.note('離開')), lambda: setattr(g, 'popup', None), ('離開', '繼續')))); return c
    def hit(self):
        self.i += 1
        if self.i == 3: self.e.left = 0; self.g.note('領', self.e.name, 0); self.g.scene = Got(self.g, None)


class Trap(Page):
    """進去以後變成活動專用的地圖：沒有活動圖示可以按，要從選單離開。"""
    def __init__(self, g, e): super().__init__(g); self.e = e; self.title = ('常時傳略', e.name)
    def draw(self, g): c = self.base(g); c.button(c.X('R', 1100), 655, '開始挑戰', self.go); return c
    def go(self):
        g = self.g; old = g.pages; w = g.world
        def out(): g.scene = None; g.popup = None; g.pages = old; g.world = w; g.note('離開')
        class Exit(Page):
            title = ('', '選單')
            def draw(s, g): c = s.base(g); c.text(c.X('R', 1000), 400, '離開挑戰', 22, act=lambda: setattr(g, 'popup', Popup('是否離開？進度會保留', out, lambda: setattr(g, 'popup', None)))); return c
        g.scene = None; g.world = World(MAP, at(8, 6), 0); g.pages = {'menu': Exit}


class Dead(Page):
    """按鈕按了沒有反應（還沒解鎖、伺服器沒回應）：畫面一點變化都沒有。"""
    def __init__(self, g, e): super().__init__(g); self.e = e; self.title = ('常時傳略', e.name)
    def draw(self, g): c = self.base(g); c.text(c.X('L', 200), 300, '打敗強敵，拿回失物。', 20); c.button(c.X('R', 1100), 655, '開始挑戰', lambda: g.note('沒反應')); return c


class Events(Page):
    """活動頁：左邊一欄活動名稱，右邊內容；上面的「獎勵進度」通到獎勵指南。"""
    title = ('旅情事記', '活動札記')
    TABS = ['五星角色試用', '巡光之禮', '花藏繁生', '泡泡大作戰', '重逢簽到禮包']
    banner = False
    def __init__(self, g): super().__init__(g); self.t = g.__dict__.get('evtab', 0)
    def draw(self, g):
        c = self.base(g); c.d.ellipse((c.X('L', 41), 21, c.X('L', 73), 53), outline='white', width=3); c.d.rounded_rectangle((c.X('L', 284), 20, c.X('L', 464), 58), 18, fill='#2c2433'); c.text(c.X('L', 326), 39, '獎勵進度：3%', 17, act=lambda: setattr(g, 'scene', Hub(g)))
        for k, n in enumerate(self.TABS): y = 110+k*86; c.d.rectangle((c.X('L', 30), y-38, c.X('L', 186), y+38), fill='#5d6b86' if k == self.t else '#2e3440'); c.text(c.X('L', 108), y, n, 18, anchor='mm'); c.hot.append(((c.X('L', 30), y-38, c.X('L', 186), y+38), lambda k=k: self.pick(k)))
        if g.__dict__.get('gifts'): c.d.rectangle((c.X('L', 20), 560, c.X('L', 196), 620), fill='#b3222c'); c.text(c.X('L', 108), 590, '開場好禮先抱走', 17, anchor='mm'); c.hot.append(((c.X('L', 20), 560, c.X('L', 196), 620), lambda: setattr(g, 'scene', Gifts(g))))
        n = self.TABS[self.t]; key = 'ev'+str(self.t); X = c.X('R', 1100); c.text(c.X('R', 1000), 172, n, 42, bold=True, anchor='mm')
        if self.t == 0:
            done = g.got.get('trial', 0)
            if done and not g.got.get(key): c.button(X, 655, '領取', lambda: self.claim(key))
            elif not done: c.button(X, 655, '前往試用', self.trial)
            else: c.text(X, 655, '已領取', 18, anchor='mm')
        elif self.t == 1 and not g.got.get(key): c.button(X, 560, '領取', lambda: self.claim(key))
        elif self.t == 2: c.text(X, 400, '獎勵剩餘次數 12/12', 18, anchor='mm'); c.button(X, 655, '前往參與', lambda: g.note('亂點', n))
        elif self.t == 3: c.button(X, 655, '前往參與', lambda: setattr(g, 'scene', Puzzle(g, self.e)))
        elif self.t == 4: c.button(X, 655, 'NT$ 170', lambda: g.note('買禮包'))
        return c
    def pick(self, k): self.t = self.g.evtab = k
    def claim(self, key): self.g.got[key] = 1; self.g.note('領', key); self.g.scene = Got(self.g, self)
    def trial(self): self.g.scene = Fight(self.g, 6, lambda: (self.g.got.__setitem__('trial', 1), self.g.note('試用完'), setattr(self.g, 'scene', self)))


class Gifts(Page):
    """「開場好禮先抱走」：活動頁左上的橫幅會打開的另一頁，左邊有自己的分頁，標題也不一樣。"""
    TABS = ['阿哈覺得你需要', '魔術請柬', '奇緣星幕', '快遞請查收']
    def __init__(self, g): super().__init__(g); self.t = 0
    def draw(self, g):
        c = Canvas(g, '#7a1c22'); c.text(c.X('L', 87), 37, '開場好禮先抱走', 17); X = c.X('R', 1237); c.under = '#7a1c22'; c.poly('close', X, 37, 30, 30, 'white'); c.spot(X, 37, 26, lambda: setattr(g, 'scene', Events(g)))
        for k, n in enumerate(self.TABS): y = 122+k*86; c.d.rectangle((0, y-34, c.X('L', 242), y+34), fill='#f4ece6' if k == self.t else '#2b2f38'); c.text(c.X('L', 168), y, n, 18, '#333' if k == self.t else 'white', anchor='mm'); c.hot.append(((0, y-34, c.X('L', 242), y+34), lambda k=k: setattr(self, 't', k)))
        c.text(c.X('R', 1000), 172, self.TABS[self.t], 42, bold=True, anchor='mm')
        if self.t == 0:
            for d in range(7): c.text(c.X('C', 280+d*150), 617, '已領取' if d == 0 else '待簽到', 17, '#ccc', anchor='mm')
        if self.t in (1, 3) and not g.got.get(f'gift{self.t}'): c.button(c.X('R', 1000), 655, '領取', lambda k=self.t: (g.got.__setitem__(f'gift{k}', 1), g.note('領', f'gift{k}'), setattr(g, 'scene', Got(g, self))))
        if self.t == 2: c.button(c.X('R', 900), 655, '查看奇緣星魂', lambda: g.note('亂點', '查看'))
        return c


class CodeBox(Page):
    """兌換碼視窗：貼上圖示、確認；結果有成功和用過兩種。"""
    def __init__(self, g, menu): super().__init__(g); self.m, self.text, self.error = menu, '', ''; self.busy = 0
    def draw(self, g):
        c = self.m.draw(g); c.hot = []; c.d.rectangle((0, 0, g.w, 720), fill='#15171c'); m = g.w/2; c.d.rounded_rectangle((m-440, 220, m+440, 560), 14, fill='#ece8e1'); c.text(m, 260, '兌換碼', 24, '#222', True, 'mm'); c.d.rectangle((m-395, 325, m+395, 377), fill='#cfcac2')
        c.text(m-380, 351, self.text or '請輸入兌換碼', 22, '#222' if self.text else '#888'); c.d.rectangle((m+355, 338, m+381, 364), fill='#555'); c.spot(m+368, 351, 22, lambda: setattr(self, 'text', g.clip))
        if self.error: c.text(m, 405, self.error, 18, '#b33', anchor='mm')
        c.button(m-175, 485, '取消', lambda: setattr(g, 'scene', self.m), 250, fill='#d6d2cb'); c.button(m+175, 485, '確認', self.go, 250, fill='#f7f5f1')
        if self.busy > g.clock.t: c.im = Image.blend(c.im, Image.new('RGB', c.im.size, 'black'), .74); c.d = ImageDraw.Draw(c.im); c.hot = []
        elif self.busy:
            self.busy = 0; self.error = '網路異常，請稍後重試'
            if g.__dict__.get('late', 0) > 0: g.late -= 1; self.after = g.clock.t+5, self.text      # 其實換到了，「兌換成功」晚 5 秒才跳出來
        if getattr(self, 'after', None) and g.clock.t > self.after[0]: self.after[1] in g.codes and g.codes.remove(self.after[1]); self.after = None; g.popup = Popup('兌換成功，請前往信箱領取獎勵', lambda: (setattr(g, 'popup', None), setattr(g, 'scene', None)))
        return c
    def go(self):
        g = self.g; g.note('兌換', self.text)
        if g.__dict__.get('flaky', 0) > 0 or g.__dict__.get('late', 0) > 0 and self.text == 'omega': g.flaky = max(0, g.__dict__.get('flaky', 0)-1); self.error = ''; self.busy = g.clock.t+9; return      # 連線不穩：轉圈 9 秒之後說網路異常
        if self.text in g.codes: g.codes.remove(self.text); g.popup = Popup('兌換成功，獎勵已經寄到信箱', lambda: (setattr(g, 'popup', None), setattr(g, 'scene', None)))
        else: self.error = '兌換碼已被使用'


def extras(g):
    """活動頁、選單的「…」與成就、開拓歷程。"""
    g.clip = ''; g.codes = ['STARRAILGIFT', 'omega']; Events.e = Event('泡泡大作戰', '', '', 1, kind='game'); g.pages = {**g.pages, 'event': Events}
    old = Menu.draw
    def draw(self, g):
        c = old(self, g); x = c.X('R', 1140)
        for k in range(3): c.d.ellipse((x-14+k*11, 83, x-8+k*11, 89), fill='white')
        c.spot(x, 86, 22, lambda: setattr(self, 'more', True))
        if getattr(self, 'more', False): c.d.rectangle((x-120, 110, x+60, 250), fill='#333a48'); c.text(x-100, 140, '個人資訊', 18, act=lambda: None); c.text(x-100, 190, '兌換碼', 18, act=lambda: setattr(g, 'scene', CodeBox(g, self)))
        return c
    if not getattr(Menu, 'plus', False): Menu.draw = draw; Menu.plus = True


def hub(g):
    g.timed_all = []
    g.events_all = [Event('評書奇譚', '沉浸評書演繹今古傳奇', '戰鬥|約1小時', 300), Event('數字方塊', '照順序點亮方塊', '休閒|約1小時', 100, kind='game'), Event('不可知域', '探索權杖元件', '戰鬥', 2440, '暫不可開啟'),
                    Event('小狗去哪了', '幫居民找回小狗', '劇情|休閒|約1.5小時', 200, kind='story'), Event('餘暉殘卷', '挑戰史詩裡的強敵', '戰鬥|約1小時', 250, '0%'), Event('杯中逸事', '調製杯中飲，招待驚夢客', '休閒|約1小時', 400, kind='game')]
    g.pages = {**getattr(g, 'pages', {}), 'event': Hub}

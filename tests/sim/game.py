"""測試用的假遊戲：照觸控介面的位置畫出類似的畫面，對點按、搖桿、滑動有反應。沒有用到任何遊戲素材。"""
import math, os, random
import numpy as np
from PIL import Image, ImageDraw, ImageFont

# 要有繁體中文的字型。Ubuntu：apt install fonts-noto-cjk；也可以用環境變數 HSR_FONT、HSR_FONT_BOLD 指定。換字型的話認字結果會有一點不同
FONTS = [('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc', 3),
         ('C:/Windows/Fonts/msjh.ttc', 'C:/Windows/Fonts/msjhbd.ttc', 0), ('/System/Library/Fonts/PingFang.ttc', '/System/Library/Fonts/PingFang.ttc', 0)]
if os.environ.get('HSR_FONT'): FONTS.insert(0, (os.environ['HSR_FONT'], os.environ.get('HSR_FONT_BOLD') or os.environ['HSR_FONT'], int(os.environ.get('HSR_FONT_INDEX', 0))))
_f = {}
def font(size, bold=False):
    if (size, bold) not in _f:
        regular, heavy, index = next((f for f in FONTS if os.path.exists(f[0])), (None, None, 0))
        if not regular: raise RuntimeError('找不到中文字型，請裝 fonts-noto-cjk 或設定 HSR_FONT')
        _f[size, bold] = ImageFont.truetype(heavy if bold else regular, size, index=index)
    return _f[size, bold]


GOLD, TEAL = ((250, 252, 215), (58, 42, 0), (217, 189, 83)), ((180, 240, 245), (5, 50, 55), (125, 178, 180))      # 任務圖示由裡到外三層的顏色（真畫面量的）：主線、支線
_b = {}
def emblem(scale, look):
    """任務圖示：自己畫的三層菱形，帶尖角和深色細框；主線多四個小光芒。大小照真畫面，從中心到尖端是 11 的 scale 倍。"""
    if (scale, look) not in _b:
        k, n = 8, 2*math.ceil(13*scale)+1; im = Image.new('RGBA', (n*k, n*k), (0, 0, 0, 0)); d = ImageDraw.Draw(im); c = n*k/2; s = scale*k; core, dark, ring = look
        star = lambda r, w: [(c+x*s, c+y*s) for x, y in ((0, -r), (w, -w), (r, 0), (w, w), (0, r), (-w, w), (-r, 0), (-w, -w))]
        if look is GOLD:
            for a in (45, 135, 225, 315): x, y = math.sin(math.radians(a)), -math.cos(math.radians(a)); d.polygon([(c+(x*11-y*2)*s, c+(y*11+x*2)*s), (c+(x*11+y*2)*s, c+(y*11-x*2)*s), (c+x*7.5*s, c+y*7.5*s)], fill=ring)
        d.polygon(star(12, 5.6), fill=dark); d.polygon(star(11, 5), fill=ring); d.polygon(star(5.6, 2.8), fill=dark); d.polygon(star(2.9, 1.45), fill=core); _b[scale, look] = im.resize((n, n), Image.BOX)
    return _b[scale, look]


class Clock:
    def __init__(self): self.t = 1000.0; self.hooks = []
    def now(self): return self.t
    def wait(self, s):
        end = self.t+s
        while self.t < end-1e-6:
            d = min(.05, end-self.t); self.t += d
            for h in self.hooks: h(d)
        self.t = max(self.t, end)


class Canvas:
    def __init__(self, game, bg):
        self.g, self.w, self.h = game, game.w, 720
        self.im = Image.new('RGB', (self.w, 720), bg); self.d = ImageDraw.Draw(self.im); self.hot = []
    # 位置換算與 App 的版面相同：L 靠左、R 靠右、C 置中
    def X(self, side, x): return x + self.g.pad if side == 'L' else self.w - self.g.pad - (1280 - x) if side == 'R' else self.w / 2 + x - 640
    def text(self, x, y, s, size=20, fill='white', bold=False, anchor='lm', act=None, pad=14):
        self.d.text((x, y), s, font=font(size, bold), fill=fill, anchor=anchor)
        if act:
            b = self.d.textbbox((x, y), s, font=font(size, bold), anchor=anchor); self.hot.append(((b[0]-pad, b[1]-pad, b[2]+pad, b[3]+pad), act))
    def button(self, x, y, s, act, w=190, h=46, fill='#e6e2dc', ink='#222', mark=None):
        self.d.rounded_rectangle((x-w/2, y-h/2, x+w/2, y+h/2), 22, fill=fill)
        if mark: self.d.ellipse((x-w/2+8, y-14, x-w/2+36, y+14), fill='#111', outline='#c9a45c', width=2)
        self.d.text((x+(14 if mark else 0), y), s, font=font(21, True), fill=ink, anchor='mm'); self.hot.append(((x-w/2, y-h/2, x+w/2, y+h/2), act))
    def spot(self, x, y, r, act): self.hot.append(((x-r, y-r, x+r, y+r), act))
    def stamp(self, im, x, y): self.im.paste(im, (round(x-im.width/2), round(y-im.height/2)), im); self.d = ImageDraw.Draw(self.im)
    def target(self, rel, dist, look):

        x = self.w/2+math.tan(math.radians(rel))*835 if abs(rel) < 80 else 1e6
        if abs(x-self.w/2) < self.w*.38: self.stamp(emblem(1.1, look), x, 220); self.text(x, 249, f'{max(1, round(dist))}公尺', 16, anchor='mm'); return
        way = math.radians(math.copysign(max(90, abs(rel)), rel)); x, y = self.w/2+math.sin(way)*self.w*.32, 360-math.cos(way)*252; self.stamp(emblem(1.1, look), x, y)
        x, y = x+math.sin(way)*23, y-math.cos(way)*23; a = [(x+math.sin(way+t)*r, y-math.cos(way+t)*r) for t, r in ((0, 6), (2.4, 6.5), (math.pi, 2), (-2.4, 6.5))]; self.d.polygon(a, fill=(250, 235, 190))
    def poly(self, name, x, y, w, h, fill):
        from bot.shapes import SHAPES
        for p, solid in SHAPES[name]:
            self.d.polygon([(x-w/2+a*w, y-h/2+b*h) for a, b in p], fill=fill if solid else self.under)
    under = '#203038'


class World:
    """grid：# 是牆，. 是地板，每格 3 公尺。"""
    def __init__(self, rows, start, yaw=0):
        self.rows, self.x, self.y, self.yaw, self.face = rows, start[0]*3+1.5, start[1]*3+1.5, yaw, yaw
    def free(self, x, y):
        c, r = int(x//3), int(y//3); return 0 <= r < len(self.rows) and 0 <= c < len(self.rows[r]) and self.rows[r][c] != '#'
    def move(self, angle, meters):
        a = math.radians(self.yaw+angle); self.face = (self.yaw+angle) % 360
        dx, dy = math.sin(a)*meters, -math.cos(a)*meters
        if self.free(self.x+dx*1.0, self.y): self.x += dx
        if self.free(self.x, self.y+dy*1.0): self.y += dy


class Game:
    SPEED, ZOOM = 10.0, True
    LOOK, RIM = 44/564, False
    map_at, opt_dx, desk = (117, 126, 78), 0, False
    slide, ratio = .02, 1.0                       # 放開之後每秒剩下多少速度、手指滑一格清單走幾格
    hold, speed, deaf, slow = 250, 0, 0, 0        # 放開前停多久、滑多快、點了沒反應的機率、換人後資料慢幾秒出來
    def __init__(self, clock, w=1600, pad=60, zh='tw', seed=1):
        self.clock, self.w, self.pad, self.zh = clock, w, pad, zh
        self.rng = random.Random(seed); self.noise = np.random.default_rng(seed)
        clock.hooks.append(self.tick)
        self.scene, self.stack = None, []
        self.stick = None; self.log = []; self.events = []
        self.world = None; self.quest = None; self.popup = None
        self.taps = 0; self.sight, self.idle = 36.0, 9.0      # 小地圖看得到幾公尺：真的遊戲跑起來會拉遠（比例 .76 → .60），站一陣子才拉回來
    def note(self, *a): self.log.append((round(self.clock.t-1000, 1), *a))
    # ---- 時間 ----
    def tick(self, dt):
        s = self.scene
        if s and hasattr(s, 'tick'): s.tick(dt)
        if self.stick is not None and self.scene is None and self.popup is None and self.world:
            angle, power = self.stick; self.world.move(angle, self.SPEED*power*dt); self.idle = 0
        elif self.world: self.idle += dt
        self.sight += ((45.6 if self.idle < 4 and self.ZOOM else 36)-self.sight)*min(1, 1.3*dt)
    # ---- 輸入（座標是 720 高的畫面） ----
    def touch(self, pts, ms):
        (x1, y1), (x2, y2) = pts[0], pts[-1]; self.held = ms/1000          # 這一下按了多久
        if math.hypot(x2-x1, y2-y1) > 25:
            if self.popup is None and self.scene is None and self.world: self.world.yaw = (self.world.yaw + (x2-x1)*self.LOOK) % 360
            elif self.scene and hasattr(self.scene, 'drag'): self.speed = math.hypot(x2-x1, y2-y1)/max(.05, ms/1000); self.scene.drag(x2-x1, y2-y1, x1, y1)
            return
        self.taps += 1
        c = self.draw()
        for (a, b, e, f), act in reversed(c.hot):
            if a <= x1 <= e and b <= y1 <= f: act(); return
        if self.scene and hasattr(self.scene, 'tap'): self.scene.tap(x1, y1)
    def push(self, cx, cy, x, y):
        power = min(1, math.hypot(x-cx, y-cy)/100); self.stick = (math.degrees(math.atan2(x-cx, cy-y)), 1 if power > .6 else .45)
    def let_go(self): self.stick = None
    # ---- 畫面 ----
    def frame(self): return np.array(self.draw().im)
    def draw(self):
        if self.scene: c = self.scene.draw(self)
        else: c = self.hud()
        if self.popup: self.popup.draw(self, c)
        return c
    def background(self, a=(60, 78, 96), b=(98, 92, 88)):
        g = np.linspace(0, 1, 720)[:, None, None]; arr = np.array(a)*(1-g)+np.array(b)*g; arr = np.repeat(arr, self.w, 1)
        blob = self.noise.integers(-14, 14, (45, self.w//16+1, 1)).repeat(16, 0).repeat(16, 1)[:720, :self.w]
        return Image.fromarray(np.clip(arr+blob, 0, 255).astype(np.uint8))
    def hud(self):
        c = Canvas(self, '#000'); c.im.paste(self.background()); c.d = ImageDraw.Draw(c.im); X = c.X
        turns = getattr(self, 'turns', None)            # 高難的場地沒有小地圖，左上角是離開的箭頭和剩餘輪次
        if turns is None: self.minimap(c)
        else: c.d.polygon([(X('L', 24), 60), (X('L', 36), 48), (X('L', 36), 72)], fill='white'); c.text(X('L', 60), 130, '剩餘輪次', 16); c.text(X('L', 60), 160, str(turns), 24, bold=True)
        w = self.world
        c.text(X('L', 48), 23, getattr(self, 'place', '測試車站') if self.zh == 'tw' else '测试车站', 18)
        for x, name in ((1219, 'character'), (1150, 'team'), (1081, 'bag'), (1012, 'guide'), (943, 'gacha'), (874, 'pass'), (800, 'event')):
            c.d.rounded_rectangle((X('R', x)-13, 28, X('R', x)+13, 54), 5, outline='white', width=3); c.spot(X('R', x), 42, 24, lambda n=name: self.open(n))
        if getattr(self, 'comeback', None):      # 回歸玩家多的圖示：藍色圓框，左半邊被白色列車蓋住，框斷成好幾截
            x = X('R', 667); c.d.ellipse((x-24, 16, x+24, 64), outline=(35, 70, 95), width=3); c.d.ellipse((x-22, 18, x+22, 62), outline=(148, 222, 239), width=4)      # 照真畫面量的：半徑 18～21、外面一圈深色
            for a, b in ((-60, -52), (-12, -5), (36, 44)): c.d.arc((x-22, 18, x+22, 62), a, b, fill='#10141c', width=5)
            c.d.polygon([(x-28, 48), (x-20, 24), (x-4, 22), (x+10, 46), (x-10, 52)], fill='#e8e8ea'); c.spot(X('R', 667), 40, 24, lambda: (self.note('藍圈'), setattr(self, 'scene', self.comeback(self))))
        c.spot(X('L', 117), 126, 70, lambda: self.open('map'))
        if turns is None: c.spot(X('L', 36), 70, 18, lambda: self.open('menu'))
        else: c.spot(X('L', 36), 60, 18, self.give_up)
        c.spot(X('L', 36), 200, 22, lambda: self.open('quest'))
        c.d.rounded_rectangle((X('L', 22), 182, X('L', 50), 218), 4, outline='white', width=3)
        if 'message' in getattr(self, 'pages', {}): c.d.rounded_rectangle((X('L', 184), 184, X('L', 219), 208), 4, fill='white'); c.spot(X('L', 201), 198, 22, lambda: self.open('message'))
        if self.quest and self.quest.tracked:
            y = 205 if self.desk else 246; q = self.quest      # 手機版的位置照真畫面
            c.stamp(emblem(1.0, q.look), X('L', 47.4), y+1); c.text(X('L', 64), y, q.name, 20, act=q.ping); c.text(X('L', 66), y+31, q.goal(), 18, act=q.ping)
            away = getattr(q, 'far', None) or (f"{q.step['land'].world}-{q.step['land'].name}" if q.step and q.step.get('land') and q.step['land'] is not self.land else None)
            other = q.step and getattr(q, 'steps', None) and q.step.get('other')      # 目標在另一個時空：沒有標記，這一行寫要切換
            if away or q.spot or other: c.text(X('L', 64), y+60, '切換時空以顯示任務目標' if other else '請前往'+away if away else '前往任務目標', 18, '#f3d98a', act=q.ping)
        c.text(X('R', 1203), 79, '103ms', 14, '#58e0d0')
        c.d.ellipse((X('L', 248)-70, 490, X('L', 248)+70, 630), outline='#cfd6dd', width=3)
        for x, y, r in ((1053, 551, 40), (922, 617, 28), (1171, 615, 30)): c.d.ellipse((X('R', x)-r, y-r, X('R', x)+r, y+r), outline='white', width=3)
        c.spot(X('R', 1053), 551, 40, self.attack); c.spot(X('R', 922), 617, 28, lambda: self.note('skill'))
        for i, n in enumerate(('流螢', '阮•梅', '忘歸人', '加拉赫')): c.text(X('R', 1130), 165+i*70, n, 17, anchor='rm')
        c.text(self.w-self.pad-10, 706, 'UID 800000000', 13, '#dddddd', anchor='rm')
        q = self.quest
        thing = q and q.step and q.step.get('thing')      # 要互動的東西不在標記上，或這一步沒有標記
        if q and q.tracked and (q.spot or thing) and w:
            def off(s): dx, dy = s[0]*3+1.5-w.x, s[1]*3+1.5-w.y; return math.hypot(dx, dy), (math.degrees(math.atan2(dx, -dy))-w.yaw+180) % 360-180
            if q.spot: dist, rel = off(q.spot); c.target(rel, dist, q.look)
            for i, (label, act, kind) in enumerate(q.prompts(off(thing or q.spot)[0])):
                y = 429-i*46; o = 32 if self.desk else 0      # 手機版的位置照真畫面；電腦版左邊多一個 F 鍵，字比較右邊
                c.d.rounded_rectangle((X('R', 706)+o, y-19, X('R', 1060), y+19), 19, fill='#26333b'); c.under = '#26333b'; c.poly(kind, X('R', 730)+o, y, 26, 22, 'white'); c.text(X('R', 760)+o, y, label, 20, act=act)
        if getattr(self, 'hunt', None) and w: self.hunt.hud(c)
        return c
    def minimap(self, c):
        w = self.world; mx, my, R = self.map_at; cx, cy = c.X('L', mx), my; bare = getattr(self, 'bare', None)      # none：沒有小地圖；blank：有小地圖，但是什麼線都沒有
        if not w or bare == 'none': return
        big = Image.new('RGB', (2*R+1, 2*R+1), (68, 69, 72)); d = ImageDraw.Draw(big); s = R/self.sight
        for r, row in enumerate(w.rows):
            for k, ch in enumerate(row):
                if ch == '#': continue
                x0, y0 = R+(k*3-w.x)*s, R+(r*3-w.y)*s; x1, y1 = x0+3*s, y0+3*s
                if x1 < 0 or y1 < 0 or x0 > 2*R or y0 > 2*R: continue
                d.rectangle((x0, y0, x1, y1), fill=(50, 50, 52))
        cone = Image.new('L', big.size, 0); a = w.yaw-90; ImageDraw.Draw(cone).pieslice((R-48, R-48, R+48, R+48), a-45, a+45, fill=110)
        big.paste(Image.new('RGB', big.size, (90, 190, 205)), mask=cone); d = ImageDraw.Draw(big)
        for r, row in enumerate(() if bare else w.rows):
            for k, ch in enumerate(row):
                if ch == '#': continue
                x0, y0 = R+(k*3-w.x)*s, R+(r*3-w.y)*s; x1, y1 = x0+3*s, y0+3*s
                def wall(i, j): return not (0 <= j < len(w.rows) and 0 <= i < len(w.rows[j])) or w.rows[j][i] == '#'
                for cond, line in ((wall(k-1, r), (x0, y0, x0, y1)), (wall(k+1, r), (x1, y0, x1, y1)), (wall(k, r-1), (x0, y0, x1, y0)), (wall(k, r+1), (x0, y1, x1, y1))):
                    if cond: d.line(line, fill=(232, 232, 232), width=2)
        q = self.quest
        if q and q.tracked and q.spot:                  # 小地圖上的任務圖示，畫在目標真正的位置，壓在自己的箭頭下面
            x, y = (q.spot[0]*3+1.5-w.x)*s, (q.spot[1]*3+1.5-w.y)*s; far = math.hypot(x, y); e = emblem(1.2*R/78 if self.desk else 1.2, q.look)
            if far > R and self.RIM: x, y = x*R/far, y*R/far
            if far <= R or self.RIM: big.paste(e, (round(R+x-e.width/2), round(R+y-e.height/2)), e); d = ImageDraw.Draw(big)
        t = math.radians(w.face); pts = [(x*R/78, y*R/78) for x, y in ((0, -14.5), (9, 5.5), (0, .5), (-9, 5.5))]
        d.polygon([(R+x*math.cos(t)-y*math.sin(t), R+x*math.sin(t)+y*math.cos(t)) for x, y in pts], fill=(2, 199, 255))
        m = Image.new('L', big.size, 0); ImageDraw.Draw(m).ellipse((0, 0, 2*R, 2*R), fill=255); c.im.paste(big, (int(cx-R), int(cy-R)), m); c.d = ImageDraw.Draw(c.im)
        c.d.ellipse((cx-R, cy-R, cx+R, cy+R), outline=(150, 150, 150))
    # ---- 動作 ----
    def open(self, name):
        self.note('open', name); page = self.pages.get(name) if hasattr(self, 'pages') else None
        if page: self.scene = page(self)
    def attack(self):
        self.note('attack')
        if self.quest: self.quest.attack()
        elif getattr(self, 'hunt', None): self.hunt.attack()
    def close(self): self.scene = None


# ---- 場景 ----

class Loading:
    def __init__(self, g, seconds, then): self.left, self.then = seconds, then
    def tick(self, dt):
        self.left -= dt
        if self.left <= 0 and self.then: t, self.then = self.then, None; t()
    def draw(self, g): return Canvas(g, '#050507')


class Talk:
    """lines 是字串或選項清單 [(文字, 圖示, 動作)]。skip：有沒有跳過鈕。"""
    def __init__(self, g, lines, done, skip=False): self.g, self.lines, self.i, self.done, self.skip, self.age = g, lines, 0, done, skip, 0
    def tick(self, dt): self.age += dt
    def next(self):
        self.i += 1; self.age = 0
        if self.i >= len(self.lines): self.g.scene = None; self.done()
    def tap(self, x, y):
        if isinstance(self.lines[self.i], str):
            if self.age < .35: self.age = 1
            else: self.next()
    def pick(self, text, act):
        self.g.note('pick', text)
        if act: act()
        else: self.next()
    def draw(self, g):
        c = Canvas(g, '#000'); c.im.paste(g.background((30, 34, 50), (60, 50, 60))); c.d = ImageDraw.Draw(c.im); line = self.lines[self.i]; mid = g.w/2
        if self.skip:
            c.under = '#222638'; x = c.X('R', 993 if g.desk else 960); c.d.rectangle((x-33, 32, x+37, 68), fill='#222638'); c.poly('skip' if g.desk else 'skip_thin', x, 50, 17 if g.desk else 22, 18, '#c9ced8'); c.spot(x, 50, 24, self.ask)      # 位置和樣子照真畫面
        if isinstance(line, str):
            c.text(mid, 566, '艾絲妲', 22, '#e8cf9a', True, 'mm'); c.text(mid, 610, line if self.age > .3 else line[:3], 22, anchor='mm')
            if self.age > .3: c.poly('next', mid, 678, 18, 10, '#dfcc96')
        else:
            for k, (t, kind, act) in enumerate(line):
                y = 560-(len(line)-1-k)*58; o = g.opt_dx; c.d.rounded_rectangle((c.X('R', 762)+o, y-22, c.X('R', 1180)+o, y+22), 8, fill='#1d3a45'); c.under = '#1d3a45'
                c.poly(kind, c.X('R', 784)+o, y, 26 if kind != 'leave' else 24, 24 if kind != 'leave' else 22, 'white'); c.text(c.X('R', 813)+o, y, t, 20, act=lambda t=t, a=act: self.pick(t, a))
        return c
    def ask(self):
        def yes(): self.g.popup = None; self.g.note('skip'); self.g.scene = None; self.done()
        self.g.popup = Popup('是否跳過這段劇情?', yes, lambda: setattr(self.g, 'popup', None))


class Popup:
    def __init__(self, text, yes, no=None, labels=('確認', '取消')): self.text, self.yes, self.no, self.labels = text, yes, no, labels
    def draw(self, g, c):
        c.hot = []; shade = Image.blend(c.im, Image.new('RGB', c.im.size, '#000'), .55); c.im.paste(shade); c.d = ImageDraw.Draw(c.im); m = g.w/2
        c.d.rounded_rectangle((m-330, 220, m+330, 600), 18, fill='#e9e6e1'); c.text(m, 260, '提示', 22, '#333', True, 'mm')
        for i in range(0, len(self.text), 22): c.text(m, 360+i/22*34, self.text[i:i+22], 22, '#222', anchor='mm')
        if self.no: c.button(m-175, 549, self.labels[1], self.no, 250, fill='#d6d2cb', mark=1); c.button(m+175, 549, self.labels[0], self.yes, 250, fill='#f7f5f1', mark=1)
        else: c.button(m, 549, self.labels[0], self.yes, 250, fill='#f7f5f1', mark=1)


class Fight:
    quiet = False       # 打完直接回到地圖，沒有「戰鬥勝利」
    locked = False      # 新帳號的教學戰：還沒有自動戰鬥，要自己按右下角的普通攻擊（位置照 StarRailCopilot 的資料，沒有真畫面），一下算 2 秒
    def __init__(self, g, seconds, done, win=True): self.g, self.left, self.done, self.win, self.auto, self.speed, self.age, self.hits = g, seconds, done, win, False, False, 0, 0
    def strike(self): self.hits += 1; self.left -= 2; self.g.note('hit', self.hits)
    def tick(self, dt):
        self.age += dt
        if self.auto: self.left -= dt*(2 if self.speed else 1)
        if self.left <= 0: self.done() if self.quiet else setattr(self.g, 'scene', Result(self.g, self.win, self.done))
    def flip(self, n): setattr(self, n, not getattr(self, n)); self.g.note(n, getattr(self, n))
    def draw(self, g):
        c = Canvas(g, '#000'); c.im.paste(g.background((24, 26, 60), (70, 30, 50))); c.d = ImageDraw.Draw(c.im)
        if g.desk:
            if not self.auto: c.text(50, 640, 'C', 16, '#f0d79a', True, 'mm')
            return c
        c.d.line((c.X('R', 1000), 22, g.w, 22), fill='#777d8a'); c.d.line((c.X('R', 1000), 57, g.w, 57), fill='#777d8a')
        if self.locked:
            X = c.X('R', 1067); c.d.ellipse((X-30, 579, X+30, 639), outline='#dfe3ea', width=3); c.spot(X, 609, 34, self.strike)
        for n, x in (('speed', 1064), ('auto', 1148))[:1 if self.locked else 2]:
            on = getattr(self, n); X = c.X('R', x); c.under = '#2a2440'
            if on: c.d.rectangle((X-31, 25, X+31, 54), outline='#dfe3ea', width=2)
            if n == 'speed': c.d.line((X-14, 32, X-14, 48), fill='#aab'); c.poly('fast', X, 40, 29, 17, '#b9bec8')
            else: c.d.line((X-14, 31, X+14, 48), fill='#ffd24a' if on else '#b9bec8', width=2); c.d.line((X-14, 48, X+14, 31), fill='#ffd24a' if on else '#b9bec8', width=2)
            c.spot(X, 40, 30, lambda n=n: self.flip(n))
        c.poly('pause', c.X('R', 1232), 40, 13, 16, 'white')
        if not self.locked: c.text(c.X('R', 1160), 650, '敵方行動中', 18, anchor='mm')
        return c


class Result:
    def __init__(self, g, win, done): self.g, self.win, self.done = g, win, done
    def draw(self, g):
        c = Canvas(g, '#15151c'); c.text(g.w/2, 200, '戰鬥勝利' if self.win else '戰鬥失敗', 46, '#f0d9a0', True, 'mm'); c.text(g.w/2, 668, '點選空白處繼續', 20, anchor='mm'); return c
    def tap(self, x, y): self.g.scene = None; self.done()


class Lesson:
    def __init__(self, g, pages, done): self.g, self.n, self.i, self.done = g, pages, 0, done
    def draw(self, g):
        c = Canvas(g, '#17191f'); m = g.w/2; c.d.polygon([(m-22, 36), (m-2, 46), (m-2, 78), (m-22, 66)], fill='#7df7dc'); c.d.polygon([(m+22, 36), (m+2, 46), (m+2, 78), (m+22, 66)], fill='#7df7dc')
        c.text(m, 120, '新手教學', 26, bold=True, anchor='mm'); c.text(m, 560, f'這是第 {self.i+1} 頁說明文字', 20, anchor='mm')
        if self.i < self.n-1: c.poly('right', c.X('R', 1222), 334, 27, 62, 'white'); c.spot(c.X('R', 1215), 334, 34, self.more)
        else: c.button(m, 651, '關閉', self.finish, 130, 36)
        return c
    def more(self): self.i += 1
    def finish(self): self.g.scene = None; self.g.note('lesson'); self.done()


def closer(g, c):
    X = c.X('R', 1237); c.under = '#14161c'; c.poly('close', X, 39, 30, 30, 'white'); c.spot(X, 39, 26, g.close)

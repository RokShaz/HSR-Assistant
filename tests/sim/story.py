"""假遊戲的任務劇本，以及假的 App 窗口（和 Android 的 Bridge 同樣介面）。"""
import os, sys; HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))      # tests/sim → 專案根目錄
import json
import math, sys
sys.path.insert(0, ROOT+'/app'); sys.path.insert(0, HERE)
import numpy as np
from PIL import Image
from game import *

ROWS = ["##############", "#....#.......#", "#....#.####..#", "#....#.#..#..#", "#......#..#..#", "#####.##..#..#", "#.........#..#", "#.........#..#", "##############"]
MAP = [''.join(c*2 for c in row) for row in ROWS for _ in range(2)]          # 真的地圖走道至少 6 公尺寬（小地圖上 10 格），所以放大一倍
at = lambda x, y: (2*x+.5, 2*y+.5)


class Quest:
    def __init__(self, g, name, steps, look=TEAL): self.g, self.name, self.steps, self.i, self.tracked, self.over, self.look = g, name, steps, 0, False, False, look; self.enemy = None
    @property
    def step(self): return self.steps[self.i] if self.i < len(self.steps) else None
    @property
    def spot(self): return self.step and self.step.get('spot') if self.shown else None
    shown = True
    def goal(self): return self.step['goal'] if self.step else ''
    def prompts(self, dist):
        s = self.step
        if s and s.get('prompt') and dist < 3.5: return [(s['prompt'], lambda: self.use(s), s.get('kind', 'talk'))]
        return []
    def use(self, s): self.g.note('use', s['prompt']); s['do'](self)
    def attack(self):
        s = self.step; w = self.g.world
        if s and s.get('enemy') and math.hypot(s['spot'][0]*3+1.5-w.x, s['spot'][1]*3+1.5-w.y) < 5: self.g.scene = Fight(self.g, 12, self.beat if s.get('win', True) else self.lose, s.get('win', True))
    def beat(self): self.next()
    def lose(self): self.g.note('lost')
    @property
    def far(self): return self.step and self.step.get('far')
    def ping(self):
        self.g.note('ping')
        if self.far: self.g.scene = FarMap(self.g, self)
        elif self.step and self.step.get('land') and self.step['land'] is not self.g.land: self.g.navigate(self)
        else: self.shown = True
    def next(self):
        self.i += 1; self.g.note('goal', self.i)
        s = self.step
        if s is None: self.over = True; self.tracked = False; self.g.quest = None; self.g.note('done', self.name); self.g.popup = None; self.g.scene = Got(self.g)
        elif s.get('start'): s['start'](self)
        self.shown = not (s and (s.get('hidden') or s.get('far')))
    def check(self, dt):
        s = self.step; w = self.g.world
        if s and s.get('reach') and self.tracked and self.g.scene is None and w and math.hypot(s['spot'][0]*3+1.5-w.x, s['spot'][1]*3+1.5-w.y) < s['reach']: self.next()


class Got:
    def __init__(self, g, back=None): self.g, self.back = g, back
    def draw(self, g): c = Canvas(g, '#101218'); c.text(g.w/2, 200, '獲得物品', 34, '#f0d9a0', True, 'mm'); c.text(g.w/2, 660, '點選空白處關閉', 20, anchor='mm'); return c
    def tap(self, x, y): self.g.scene = self.back


class FarMap:
    """目標在別的地圖：點任務會打開地圖，右邊是任務說明，按「前往」才會傳送（照真畫面的位置）。"""
    def __init__(self, g, q): self.g, self.q = g, q
    def draw(self, g):
        c = Canvas(g, '#cfcfcf'); q = self.q; R = lambda x: c.X('R', x); c.under = '#cfcfcf'
        c.text(c.X('L', 88), 24, '導航', 17, '#111'); c.text(c.X('L', 88), 50, '翁法羅斯', 20, '#333'); c.poly('close', R(1232), 37, 30, 30, 'white'); c.spot(R(1232), 37, 26, g.close); c.d.rounded_rectangle((c.X('L', 138), 95, c.X('L', 364), 135), 20, fill='#222'); c.text(c.X('L', 200), 115, '4 / 39', 20, '#ddd')
        c.d.rectangle((R(864), 96, R(1252), 162), fill='#1b1b1b'); c.text(R(934), 128, q.name, 26, '#e0b878'); c.d.rectangle((R(864), 162, R(1252), 688), fill='#e4e4e4'); c.text(R(878), 187, q.goal(), 20, '#111'); c.text(R(878), 230, '任務的說明文字寫在這裡。', 19, '#777'); c.text(R(882), 351, '獎勵預覽', 19, '#333')
        c.button(R(964), 647, '停止追蹤', lambda: g.note('停止追蹤'), 170); c.button(R(1151), 647, '前往', self.go, 170); return c
    def go(self):
        def land(): self.q.step.pop('far'); self.g.scene = None; s = self.q.step; self.g.world = World(s.get('map', MAP), s.get('from', at(1, 1)), 90); self.q.shown = True; self.g.note('前往了')
        self.g.scene = Loading(self.g, 2, land)


class QuestPage:

    CHAPTER = {'開拓任務': ('第四幕·第二節', '門扉之啟，王座之終'), '開拓續聞': ('第三幕·續聞一', '蕉惡非道，無忍義之戰'), '冒險任務': ('', '星海拾遺'), '同行任務': ('', '爐前百態')}
    def __init__(self, g): self.g, self.roll, self.rows = g, 0, g.quests; self.pick = next((q for _, i in g.quests for q in i if isinstance(q, Quest) and q.tracked and not q.over), None)
    def drag(self, dx, dy, x, y):
        if x < self.g.w*.4: self.roll = max(0, min(self.deep, self.roll-dy))
    def draw(self, g):
        c = Canvas(g, '#3a3f4c'); y = 100-self.roll; L = lambda x: c.X('L', x); hot = []
        for head, items in self.rows:
            c.d.rectangle((L(118), y-12, L(502), y+12), fill='#8d8f94'); c.text(L(141), y, head, 19, '#16181d'); y += 50; small, title = self.CHAPTER.get(head, ('', head)); chapter = ('章節', title)
            c.d.rectangle((L(118), y-20, L(502), y+44), fill='white' if self.pick == chapter else '#8a6a2a' if small else '#6a4a86'); ink = '#222' if self.pick == chapter else '#eee2cf'
            if small: c.text(L(138), y-8, small, 17, '#ffe0a0'); c.text(L(138), y+17, title, 20, ink)
            else: c.text(L(138), y+10, title, 21, ink)
            hot.append((y-20, y+44, chapter)); y += 80
            for q in items:
                if isinstance(q, Quest) and q.over: continue
                name, on = q.name if isinstance(q, Quest) else q[0], self.pick is q; x = L(179 if on else 163) if head in ('開拓任務', '開拓續聞') else L(143)      # 真畫面：主線的名稱比較裡面，支線的和章節標題差不多靠左
                c.d.rectangle((L(124), y-30, L(502), y+32), fill='#f2f2f2' if on else '#2b2f39'); c.text(x, y-13, name, 20, '#222' if on else 'white'); c.d.ellipse((x+1, y+10, x+12, y+22), fill='#b08a3a' if on else '#e2c070'); c.text(x+17, y+16, '翁法羅斯-「永恆聖城」奧赫瑪' if isinstance(q, Quest) else '流螢：萬火歸一', 16, '#b08a3a' if on else '#e2c070'); hot.append((y-30, y+32, q)); y += 72
        self.deep = max(0, y+self.roll-560)
        for y1, y2, q in hot:
            if y2 > 74 and y1 < 600: c.hot.append(((L(118), max(74, y1), L(502), min(600, y2)), lambda q=q: setattr(self, 'pick', q)))
        c.d.rectangle((0, 0, L(530), 70), fill='#3a3f4c'); c.d.rectangle((0, 604, L(530), 720), fill='#3a3f4c'); c.text(L(86), 27, '任務', 16); c.text(L(86), 50, '全部任務', 20); closer(g, c); q = self.pick
        for k in range(5): c.d.ellipse((L(58)-12, 108+90*k, L(58)+12, 132+90*k), outline='white', width=3)
        if q is not None:
            if isinstance(q, Quest):
                c.text(L(549), 92, f"{q.step['land'].world}-{q.step['land'].name}" if q.step.get('land') else '翁法羅斯-「永恆聖城」奧赫瑪', 18, '#e2c070'); c.text(L(550), 125, q.name, 26, bold=True); c.text(L(560), 184, q.goal(), 19); c.text(L(553), 232, '任務的說明文字寫在這裡，會有好幾行。', 18); c.text(L(551), 522, '獎勵預覽', 16)
                if q.tracked and q.step.get('land'): c.button(L(922), 659, '停止追蹤', lambda: self.toggle(q), 282, 46); c.button(L(1244), 659, '前往', lambda: g.navigate(q), 282, 46)
                else: c.button(L(935), 659, '停止追蹤' if q.tracked else '開始追蹤', lambda: self.toggle(q), 282, 46)
            elif q[0] == '章節': c.text(L(978), 247, '雅利洛-VI', 18, anchor='mm'); c.text(L(978), 278, q[1], 26, bold=True, anchor='mm'); c.text(L(561), 335, '巨大的爐心俯瞰著被冬城拋棄的子民。在日漸惡劣的生存條件下，', 19)
            else: c.text(L(550), 125, q[0], 26, bold=True); c.text(L(553), 232, q[1], 19)
        if g.clock.t < self.told: c.d.rectangle((g.w/2-220, 332, g.w/2+220, 388), fill='#101010'); c.text(g.w/2, 360, '現在不能切換追蹤中的任務', 22, anchor='mm')
        return c
    told = -9
    def toggle(self, q):
        g = self.g
        if getattr(g, 'bound', None) and not g.bound.over and q is not g.bound: self.told = g.clock.t+2.5; g.note('不能換'); return      # 劇情做到一半，遊戲不讓你換任務
        if q.tracked: q.tracked = False; g.note('untrack'); return
        if q.step.get('land'): g.note('track'); q.tracked = True; g.quest = q; q.shown = q.step['land'] is g.land; g.navigate(q); return
        def go():
            g.popup = None; g.note('travel'); q.tracked = True; g.quest = q; q.shown = True; s = q.step
            def land():
                g.scene = None; g.world = World(s.get('map', MAP), s.get('from', at(1, 1)), s.get('yaw', 90))
            g.scene = Loading(g, 2.5, land)
        g.popup = Popup('目前未身處該區域，是否傳送至附近並追蹤目標？', go, lambda: setattr(g, 'popup', None))


class FrameObj:
    def __init__(self, a, real): self.a, self.real = a, real
    def getWidth(self): return self.a.shape[1]
    def getHeight(self): return self.a.shape[0]
    def getRealWidth(self): return round(self.a.shape[1]*self.real)
    def getRealHeight(self): return round(self.a.shape[0]*self.real)
    def getPixels(self): return np.dstack([self.a, np.full(self.a.shape[:2], 255, np.uint8)]).tobytes()


class FakeBridge:
    """和 Kotlin 的 Bridge 同介面；座標是真正螢幕的像素（1080 高）。"""
    REAL = 1.5
    def __init__(self, game, clock): self.g, self.c, self.stop, self.shown = game, clock, False, ''
    def installed(self, n): return n.endswith('oversea')
    def ready(self): return True
    def foreground(self): return 'com.HoYoverse.hkrpgoversea'
    def launch(self, n): return True
    def failure(self): return ''
    def signBox(self): return [0, 1050, 260, 1080]
    bars, finger, person = 0, 0, None            # 系統列蓋到什麼時候、玩家的手指按到什麼時候、玩家上次碰螢幕的時間
    def grab(self, h):
        self.c.wait(.34); a = self.g.frame().copy(); a[700:720, 0:173] = (191, 50, 41)
        if self.c.t < self.bars:                 # 照真畫面：上面 60、下面 30 變暗，下面中間一條橫條，左上角時間蓋住名字
            from PIL import ImageDraw
            a[:60] = a[:60]//3; a[690:] = a[690:]//2; m = a.shape[1]//2+32; a[701:709, m-126:m+126] = (a[701:709, m-126:m+126]//2+120).astype(np.uint8); im = Image.fromarray(a); d = ImageDraw.Draw(im); d.text((self.g.pad+48, 36), '12:05', font=font(24, True), fill='white', anchor='lm'); d.ellipse((self.g.pad+110, 24, self.g.pad+134, 48), fill='white'); d.ellipse((self.g.w-self.g.pad-60, 26, self.g.w-self.g.pad-20, 46), fill='white'); a = np.array(im)
        return FrameObj(a, self.REAL)
    def touch(self, pts, ms, hold=0):
        p = [(pts[i]/self.REAL, pts[i+1]/self.REAL) for i in range(0, len(pts), 2)]; self.c.wait((ms+hold)/1000)
        if self.c.t < self.finger: return False
        self.g.hold = hold; self.g.touch(p, ms); return True
    def personAgo(self): return -1 if self.person is None else (self.c.t-self.person)*1000
    def stick(self, a, b, x, y): self.g.push(a/self.REAL, b/self.REAL, x/self.REAL, y/self.REAL)
    def letGo(self): self.g.let_go()
    def show(self, t, waiting=False): self.shown, self.waiting = t, waiting
    def hide(self): self.shown = ''
    def home(self): self.went_home = True
    def copy(self, t): self.g.clip = t; return True
    enabled = lambda self: True
    device = lambda self: '測試機'
    ends = ()                                    # 系統記的上次為什麼結束
    def exits(self): return json.dumps(list(self.ends))
    memory = lambda self: 'java 7/256 native 80 free 3000'
    stop_now = resume_now = waiting = went_home = False
    clock, shut, woken, kept = '', False, 0, 0      # 定時開跑：鬧鐘時間、手機鎖著嗎、叫醒過幾次、不要睡著幾秒
    def alarm(self, t): self.clock = t
    def locked(self): return self.shut
    def wake(self): self.woken += 1
    def awake(self, s): self.kept = s
    def takeStop(self): v, self.stop_now = self.stop_now, False; return v
    def takeResume(self): v, self.resume_now = self.resume_now, False; return v
    def openSettings(self, w): self.opened = w
    def share(self, p): self.shared = p


def patch(clk):
    import bot.clock as k; clk.held = 0.0; k.now, k.wait, k.skip = (lambda: clk.now()-clk.held), clk.wait, (lambda d: setattr(clk, 'held', clk.held+max(0.0, d)))


def demo(g):
    talk = lambda lines, skip=False: (lambda q: setattr(g, 'scene', Talk(g, lines, q.next, skip)))
    opts = [('發生了什麼事？', 'go', None), ('先不聊了', 'leave', lambda: (g.note('left'), setattr(g, 'scene', None)))]
    main = Quest(g, '「測試之章」', [
        dict(goal='與艾絲妲交談', spot=at(8, 3), map=MAP, **{'from': at(1, 1)}, prompt='艾絲妲', do=talk(['你來得正好。', '車站的系統出了狀況。', opts, '有敵人闖進來了，拜託你去看看。'])),
        dict(goal='擊敗入侵的敵人', spot=at(12, 6), enemy=True),
        dict(goal='前往控制室', spot=at(11, 1), reach=3.2, start=lambda q: setattr(g, 'scene', Lesson(g, 3, lambda: None))),
        dict(goal='啟動機關', spot=at(6, 1), puzzle=True),
        dict(goal='與艾絲妲回報', spot=at(6, 4), prompt='艾絲妲', do=talk(['辛苦了！', '這段劇情可以跳過。'], True)),
    ], GOLD)
    cat = Quest(g, '尋找走失的貓', [dict(goal='在廣場尋找貓的蹤跡', spot=at(2, 7), prompt='調查', kind='go', do=talk(['找到一撮貓毛。']))])
    g.quests = [('開拓任務', [main, ('「銀河深處」', '開拓等級達到60級後解鎖')]), ('冒險任務', [cat])]
    g.pages = {'quest': QuestPage}; g.world = World(MAP, at(1, 1), 0)
    g.clock.hooks.append(lambda dt: g.quest and g.quest.check(dt))
    return main, cat

"""電腦版的假遊戲：同一個假遊戲，換成鍵盤滑鼠操作、1920×1080 的畫面，小地圖和選項放在電腦版的位置。"""
from story import *
from bot.ocr import resize
from bot.shapes import draw


class FakeWindow:
    """和 bot/win.py 的 Window 同介面。"""
    PER_DEGREE = 11.0      # 和程式預設的 16.5 不同，用來看會不會自己校正
    def __init__(self, g, clk): self.g, self.c, self.reason, self.away, self.stop, self.downs = g, clk, '', False, False, set(); g.map_at, g.opt_dx, g.desk = (85.33, 96.67, 62), 70, True
    def front(self): return not self.away
    def bring(self): return True
    def pressed_stop(self): return self.stop
    def grab(self):
        self.c.wait(.12)
        if self.away: self.reason = '遊戲不在最前面，切回遊戲就會繼續'; return None
        a = resize(self.g.frame(), 1920, 1080)
        if isinstance(self.g.scene, Fight) and not self.g.popup:
            a = a.copy()
            for name, x, y, w, h in (('fast', 1634, 53, 34, 20), ('pause', 1848, 53, 14, 18)):
                m = draw(name, w, h, 0)[..., None]; y0, x0 = y-h//2, x-w//2; a[y0:y0+h, x0:x0+w] = (a[y0:y0+h, x0:x0+w]*(1-m)+m*235).astype(np.uint8)
        return a
    def click(self, x, y, s=.07):
        self.c.wait(s)
        if x is None: self.g.attack(); return
        self.g.touch([(x/1.5, y/1.5)], 70)
    def drag(self, a, b, x, y, s=.5): self.c.wait(s); self.g.touch([(a/1.5, b/1.5), (x/1.5, y/1.5)], s*1000)
    def move(self, dx, dy):
        if self.g.scene is None and self.g.world: self.g.world.yaw = (self.g.world.yaw + dx/self.PER_DEGREE) % 360
    def scroll(self, n): self.g.note('scroll', n)
    def key(self, k, down):
        (self.downs.add if down else self.downs.discard)(k)
        x, y = ('d' in self.downs)-('a' in self.downs), ('w' in self.downs)-('s' in self.downs); self.g.stick = (math.degrees(math.atan2(x, y)), 1) if x or y else None
    def tap_key(self, k, s=.06):
        self.c.wait(s); g = self.g; sc = g.scene; g.note('key', k)
        if g.popup: return
        if k == 'esc':
            if sc is None: g.open('menu')
            elif hasattr(sc, 'leave'): sc.leave()
            elif not isinstance(sc, (Fight, Talk, Loading)): g.scene = None
        elif isinstance(sc, Fight) and k == 'v': sc.flip('auto')
        elif sc is None:
            if k in ('j', 'c', 'f4', 'm', 'b', 'f1'): g.open({'j': 'quest', 'c': 'character', 'f4': 'guide', 'm': 'map', 'b': 'bag', 'f1': 'event'}[k])
            elif k == 'v' and g.quest: g.quest.ping()
            elif k == 'f' and g.quest and g.world and g.quest.spot:
                q, w = g.quest, g.world; near = q.prompts(math.hypot(q.spot[0]*3+1.5-w.x, q.spot[1]*3+1.5-w.y))
                if near: near[0][1]()
            elif k == 'f' and getattr(g, 'hunt', None):
                near = [b for b in g.land.chests if not b['open'] and g.hunt.dist(b['spot']) < 3.2]
                if near: g.hunt.take(near[0])
    moved = None                  # 玩家上次動滑鼠的時間
    def strayed(self): return None if self.moved is None else self.c.t-self.moved
    def copy(self, t): self.g.clip = t; return True

"""只測走到任務目標：隨機地圖、隨機起點終點，看走得到幾成。用的是真的找目標流程（畫面標記、畫面外的指示、小地圖圖示），不認字，所以很快。
python maze.py 幾張 [種子] [hard] [rim]。rim：目標比小地圖還遠時圖示貼在小地圖邊上。"""
import random, sys, time
from story import *
from bot.body import Stuck
from bot.layout import Touch
from bot.quest import Quests
from bot.view import Sign, View


def build(rng, w=22, h=15):
    """房間加走廊：一定連通，有死路和繞路。"""
    m = [['#']*w for _ in range(h)]; rooms = []
    for _ in range(rng.randint(5, 8)):
        a, b = rng.randint(1, w-6), rng.randint(1, h-5); c, d = a+rng.randint(2, 4), b+rng.randint(1, 3)
        for y in range(b, min(h-1, d+1)):
            for x in range(a, min(w-1, c+1)): m[y][x] = '.'
        rooms.append(((a+c)//2, (b+d)//2))
    for (a, b), (c, d) in zip(rooms, rooms[1:]+[rooms[0]]):
        if rng.random() < .25 and (a, b) == rooms[-1]: continue
        for x in range(min(a, c), max(a, c)+1):
            m[b][x] = '.'
            if w > 30 and b+1 < h-1: m[b+1][x] = '.'
        for y in range(min(b, d), max(b, d)+1):
            m[y][c] = '.'
            if w > 30 and c+1 < w-1: m[y][c+1] = '.'
    return [''.join(r) for r in m], rooms


class Run0:
    waiting = False
    def trace(self, *a): pass
    def say(self, *a): pass


class Body0:
    def __init__(self, hands, clk, see): self.hands, self.clk, self.run, self.look0 = hands, clk, Run0(), see
    def sleep(self, s): self.clk.wait(s)
    def look(self, after=0): self.clk.wait(after); return self.look0()


def passable(free, start, goal, k=2):
    a, b = (round((start[0]*3+1.5)*k), round((start[1]*3+1.5)*k)), (round((goal[0]*3+1.5)*k), round((goal[1]*3+1.5)*k)); todo, seen = [a], {a}
    while todo:
        x, y = todo.pop()
        if abs(x-b[0])+abs(y-b[1]) < 3: return True
        for n in ((x+1, y), (x-1, y), (x, y+1), (x, y-1)):
            if n not in seen and free(n[0]/k, n[1]/k): seen.add(n); todo.append(n)
    return False


class Lost(Exception): pass


HARD = False
def trip(seed, limit=240, rim=False, trace=None):
    rng = random.Random(seed); rows, rooms = build(rng, 34, 22) if HARD else build(rng); clk = Clock(); patch(clk); g = Game(clk, w=1600, pad=60, seed=seed); g.RIM = rim
    start, goal = rng.sample(rooms, 2) if rooms[0] != rooms[-1] else (rooms[0], rooms[1])
    if HARD: start, goal = max(((a, b) for a in rooms for b in rooms), key=lambda p: abs(p[0][0]-p[1][0])+abs(p[0][1]-p[1][1]))
    if start == goal: return 0
    g.world = World(rows, start, rng.randrange(360)); still = g.background(); g.background = lambda *a, **k: still.copy()
    if HARD:      # 小地圖上看不到的箱子、欄杆
        crates = [(rng.uniform(3, 99), rng.uniform(3, 63), rng.uniform(.5, 1.0)) for _ in range(70)]; crates = [c for c in crates if all(math.hypot(c[0]-p[0]*3-1.5, c[1]-p[1]*3-1.5) > 3.5 for p in (start, goal))]
        old = g.world.free; free = lambda x, y: old(x, y) and all(math.hypot(x-a, y-b) > r+.35 for a, b, r in crates)
        while crates and not passable(free, start, goal): crates.pop()
        g.world.free = free
    task = Quest(g, '走過去', [dict(goal='走到目標', spot=goal)], rng.choice((GOLD, TEAL))); g.quest, task.tracked = task, True
    from bot.hands_phone import PhoneHands; hands = PhoneHands(FakeBridge(g, clk)); lay = hands.layout = Touch(1600); lay.left = lay.right = 60; lay.sure = True
    left = lambda: math.hypot(goal[0]*3+1.5-g.world.x, goal[1]*3+1.5-g.world.y)
    class Eyes(View):
        def _sign(self, x, y): way = self._pointing(x, y); return Sign(x, y, None if way is not None or rng.random() < .1 else max(1, round(left())), way)      # 一成的時候數字讀不出來
    def see():
        while True:
            v = Eyes(hands.grab()[0], lay, None)
            if v.map is not None: return v
    q = Quests(Body0(hands, clk, see)); q.prompts = lambda v: []; q._read_goal = lambda v: None; q._no_mark = q._help = lambda *a: (_ for _ in ()).throw(Lost(a[-1]))
    t = clk.t
    while clk.t-t < limit:
        v = see()
        if trace: trace(clk.t-t, g, q, v)
        if left() < 3.5: return clk.t-t
        try: q._world(v)
        except Lost as lost: return None if not trace else print('放棄：', lost)
    return None


if __name__ == '__main__':
    HARD, rim = 'hard' in sys.argv, 'rim' in sys.argv; args = [a for a in sys.argv[1:] if a.isdigit()]
    n, first = int(args[0]), int(args[1]) if len(args) > 1 else 0; good, times, bad = 0, [], []; t = time.time()
    for k in range(first, first+n):
        r = trip(k, rim=rim)
        if r is not None: good += 1; times.append(r)
        else: bad.append(k)
    print(f'{good}/{n} 走到，平均 {sum(times)/max(1,len(times)):.0f} 秒，失敗 {bad}，實際 {time.time()-t:.0f} 秒')

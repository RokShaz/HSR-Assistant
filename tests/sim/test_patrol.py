"""鋤大地：照官方互動地圖上敵人的位置一群一群打。"""
import os, sys; HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))      # tests/sim → 專案根目錄
import random, tempfile; sys.path.insert(0, HERE)
from land import *
from charts import Official
from maze import build
from test_quest import make, limit
from test_tour import corner, show
from bot import clock
from bot.quest import Quests
from bot.patrol import Patrol, TIRED
from bot.guidemap import GuideMap


def field(seed, name='基座艙段', world='太空站「黑塔」', foes=6, size=(48, 32), weak=0):
    rng = random.Random(seed); rows, rooms = build(rng, *size); taken = [rooms[0], rooms[-1], rooms[len(rooms)//2]]; anchors = list(dict.fromkeys(taken))
    return Land(name, rows, anchors, [], world, foes=[(corner(rng, rows, taken), k < weak) for k in range(foes)])


def start(lands, seconds=7200, memo=None, book=None, off=False):
    clk, g, run, body, said = make(); chores(g); land(g, ()); g.lands = lands; g.land = lands[0]; g.world = World(lands[0].rows, lands[0].anchors[0], 90); g.place = lands[0].name; clk.hooks.append(g.hunt.chase)
    o = Official(lands); o.off = off; run.stopped = limit(clk, seconds); maps = GuideMap(tempfile.mkdtemp(prefix='maps-'), run.say, o); return clk, g, run, body, said, Patrol(body, Quests(body), {} if memo is None else memo, maps, {} if book is None else book), o


def won(g): return [x[2] for x in g.log if x[1] == '打贏']


def test_patrol(monkeypatch):
    """兩區的敵人都打過一輪；同一天不會再打，隔天再來一輪。連打幾場會先傳送回去補血。"""
    a, b, c = field(21, '基座艙段', foes=7), field(22, '主控艙段', foes=0, size=(30, 22)), field(23, '收容艙段', foes=3, size=(36, 26)); day = [clock.today()]; monkeypatch.setattr(clock, 'today', lambda: day[0])
    clk, g, run, body, said, p, o = start([a, b, c])
    try: n = p.play(60)
    finally: show(said); print([x for x in g.log if x[1] in ('開打', '打贏', '傳送')], round(clk.t-1000))
    assert n == 10 and len(won(g)) == 10 and not any(x[1] == '傳送' and x[2] == '主控艙段' for x in g.log)
    row = most = 0
    for x in g.log: row = 0 if x[1] == '傳送' else row+(x[1] == '打贏'); most = max(most, row)
    assert most <= TIRED+1, most
    book = {'foes': p.beaten, 'areas': p.areas, 'worlds': p.worlds}; t = clk.t; run.stopped = limit(clk, 900); again = Patrol(body, Quests(body), p.memo, p.tour.maps, book); assert again.play(10) == 0 and clk.t-t < 240
    day[0] += 1; [f.update(open=False, at=[f['spot'][0]*3+1.5, f['spot'][1]*3+1.5]) for l in (a, c) for f in l.foes]; run.stopped = limit(clk, 3600); more = Patrol(body, Quests(body), p.memo, p.tour.maps, book).play(30); print('隔天', more); assert more == 10


def test_too_strong():
    """打輸兩次就換下一區，不會一直打。"""
    a, b = field(31, '基座艙段', foes=4, size=(48, 32), weak=4), field(32, '收容艙段', foes=2, size=(48, 32)); clk, g, run, body, said, p, o = start([a, b])
    try: n = p.play(30)
    finally: show(said); print([x for x in g.log if x[1] in ('開打', '打贏', '打輸', '傳送')], round(clk.t-1000))
    assert n == 2 and sum(x[1] == '打輸' for x in g.log) == 2


def test_no_map():
    """連不到官方地圖：說一聲就結束，不會亂走。"""
    clk, g, run, body, said, p, o = start([field(41, foes=2, size=(30, 22))], off=True); t = clk.t; assert p.play(30) == 0 and clk.t-t < 5 and any('連不到官方互動地圖' in b for _, b in said)

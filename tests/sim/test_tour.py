"""照官方互動地圖的座標開寶箱：假的官方資料＋假遊戲。"""
import os, sys; HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))      # tests/sim → 專案根目錄
import sys, tempfile, random, time; sys.path.insert(0, HERE)
from land import *
from charts import Official
from maze import build
from test_quest import make, limit
from bot.quest import Quests
from bot.explore import Treasure
from bot.guidemap import GuideMap
KINDS = ['普通戰利品']*7+['豐厚戰利品']*2+['貴重戰利品']


def show(said): print('\n'.join(f'{a:4d}s {b}' for a, b in said))


def corner(rng, rows, taken):
    """房間角落、牆邊的一格：寶箱通常放在這種地方。"""
    for walls, gap in ((2, 7), (1, 7), (1, 4), (0, 2)):
        spots = [(i, j) for j, r in enumerate(rows) for i, ch in enumerate(r) if ch == '.' and sum(rows[j+b][i+a] == '#' for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))) >= walls and all(abs(i-a)+abs(j-b) > gap for a, b in taken)]
        if spots: s = rng.choice(spots); taken.append(s); return s


def wide(seed, name='基座艙段', world='太空站「黑塔」', chests=10, size=(64, 40), storey=None, more=()):
    rng = random.Random(seed); rows, rooms = build(rng, *size); taken = [rooms[0], rooms[-1], rooms[len(rooms)//2]]
    return Land(name, rows, list(dict.fromkeys(taken)), [(corner(rng, rows, taken), KINDS[k % 10]) for k in range(chests)]+[(corner(rng, rows, taken), k, m) for k, m in more], world, storey)


def start(lands, gadgets=(), seconds=7200, memo=None, off=False, wrong=5):
    clk, g, run, body, said = make(); chores(g); land(g, gadgets); g.lands = lands; g.land = lands[0]; g.world = World(lands[0].rows, lands[0].anchors[0], 90); g.place = lands[0].name
    o = Official(lands, wrong); o.off = off; run.stopped = limit(clk, seconds); maps = GuideMap(tempfile.mkdtemp(prefix='maps-'), run.say, o); return clk, g, run, body, said, Treasure(body, Quests(body), {} if memo is None else memo, maps), o


def opened(g): return [x for x in g.log if x[1] == '開箱']


def test_route():
    """一大區 10 個寶箱＋1 個要解謎的：照座標全部開完，解謎的不去，之後不會再跑一次。"""
    clk, g, run, body, said, t, o = start([wide(3, more=[('普通戰利品', {'how': '解謎'})])])
    try: n = t.play(30)
    finally: show(said); print(opened(g), [x for x in g.log if x[1] == '傳送'], round(clk.t-1000), o.asked[:12])
    assert n == 10 and len(opened(g)) == 10 and '1 個要先解謎' in ''.join(b for _, b in said); took = opened(g)[-1][0]; print('全部開完', took, '秒'); assert took < 900
    memo = t.memo; began = clk.t; t2 = Treasure(body, Quests(body), memo, t.tour.maps); memo['areas'].clear(); memo.get('worlds', {}).clear(); run.stopped = limit(clk, 7200); t2.play(10); assert clk.t-began < 200, clk.t-began


def test_opened_before():
    """大部分以前就開過了：經過看一眼就走，不會卡在那裡；去過的下次不再去。"""
    l = wide(5); [b.update(open=True) for b in l.chests[:5]]; clk, g, run, body, said, t, o = start([l])
    try: n = t.play(30)
    finally: show(said); print(opened(g), round(clk.t-1000))
    assert n == 5 and all(b['open'] for b in l.chests) and clk.t-1000 < 420


def test_storeys():
    """兩層樓：這一層開完，切到另一層的地圖、傳送過去接著開。"""
    a, b = wide(7, chests=3, storey='F1', size=(44, 30)), wide(8, chests=3, storey='F2', size=(44, 30)); clk, g, run, body, said, t, o = start([a, b])
    try: n = t.play(30)
    finally: show(said); print(opened(g), [x for x in g.log if x[1] == '傳送'], round(clk.t-1000))
    assert n == 6 and all(c['open'] for l in (a, b) for c in l.chests)


def test_next_area():
    """沒有寶箱的地區直接跳過，下一區照官方座標傳送過去。"""
    a, b, c = wide(11, '基座艙段', chests=2, size=(40, 28)), wide(12, '主控艙段', chests=0, size=(40, 28)), wide(13, '收容艙段', chests=3, size=(40, 28)); clk, g, run, body, said, t, o = start([a, b, c])
    try: n = t.play(30)
    finally: show(said); print(opened(g), [x for x in g.log if x[1] == '傳送'], round(clk.t-1000))
    assert n == 5 and not any(x[1] == '傳送' and x[2] == '主控艙段' for x in g.log)


def test_shut_door():
    """路上有一扇打不開的門（地圖上看不出來）：門後面的走不到就放棄，其他的照樣開完，不會一直撞。"""
    l = wide(3); clk, g, run, body, said, t, o = start([l]); w = g.world; old = w.free; far = max(l.chests, key=lambda b: abs(b['spot'][0]-l.anchors[0][0])+abs(b['spot'][1]-l.anchors[0][1]))['spot']
    l.free = lambda x, y: old(x, y) and not 4 < math.hypot(x-far[0]*3-1.5, y-far[1]*3-1.5) < 7; w.free = l.free
    try: n = t.play(30)
    finally: show(said); print(far, opened(g), round(clk.t-1000), [x for x in run.events if x[1] == '走不過去'])
    assert n == 9 and clk.t-1000 < 700 and sum(x[1] == '走不過去' for x in run.events) < 6 and any('走不到' in b or '9／10' in b for _, b in said)


def test_guard():
    """寶箱旁邊有怪：走近就開打，打完接著開。"""
    l = wide(6, chests=5); clk, g, run, body, said, t, o = start([l]); met = []
    def near(dt):
        if g.scene is None and g.popup is None and g.land is l:
            for b in l.chests[:3]:
                if not b['open'] and id(b) not in met and g.hunt.dist(b['spot']) < 9: met.append(id(b)); g.stick = None; g.scene = Fight(g, 14, lambda: setattr(g, 'scene', None)); g.note('開打')
    clk.hooks.append(near)
    try: n = t.play(30)
    finally: show(said); print(opened(g), round(clk.t-1000), len(met))
    assert n == 5 and len(met) == 3


def test_offline():
    """連不到官方互動地圖：說一聲，改用小道具和走一遍的老辦法。"""
    clk = make()[0]; from test_treasure import CITY as C; l = Land('磐岩鎮', C, [(2, 2), (16, 2)], [((4, 4), '普通戰利品'), ((17, 8), '普通戰利品'), ((12, 5), '豐厚戰利品')]); clk, g, run, body, said, t, o = start([l], ('雅利洛-Ⅵ',), off=True)
    try: n = t.play(12)
    finally: show(said); print(opened(g), round(clk.t-1000), o.asked)
    assert n == 3 and any('連不到官方互動地圖' in b for _, b in said)


def test_most_done():
    """大部分都開過、又有小道具：先標還沒開的，不用每個都走一遍。"""
    l = wide(9, name='磐岩鎮', world='雅利洛-Ⅵ', size=(48, 30)); [b.update(open=True) for b in l.chests[1:]]; clk, g, run, body, said, t, o = start([l], ('雅利洛-Ⅵ',))
    try: n = t.play(12)
    finally: show(said); print(opened(g), round(clk.t-1000), [x for x in g.log if x[1] in ('標記', '亂按')])
    assert n == 1 and any(x[1] == '標記' for x in g.log) and not any(x[1] == '亂按' for x in g.log)


def test_piggy():
    """次元撲滿（一隻 60 星瓊）：走到旁邊一直揮，開打之後打贏就算。以前打過的繞一下就走。"""
    l = wide(14, chests=2, size=(44, 30), more=[('次元撲滿', {}), ('次元撲滿', {'open': True})]); clk, g, run, body, said, t, o = start([l])
    try: n = t.play(30)
    finally: show(said); print(opened(g), round(clk.t-1000))
    assert n == 2 and all(b['open'] for b in l.chests) and sum('打贏一隻次元撲滿' in b for _, b in said) == 1


def test_find_me():
    """地圖已經開著、而且拖開過：要重新打開再看，不能把畫面正中間當成自己。"""
    l = wide(3); clk, g, run, body, said, t, o = start([l]); sheets = [t.tour.maps.sheet(n, name) for n, name in t.tour.maps.floors(l.world, l.name)]; t.chart.open(); g.scene.off = [250, -200]
    _, spots = t.tour.find_me(sheets); real = [70+v/3*7 for v in (g.world.x, g.world.y)]; print(spots, real); assert math.dist(spots[0], real) < 12

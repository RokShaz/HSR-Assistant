import os, sys; HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))      # tests/sim → 專案根目錄
import sys; sys.path.insert(0, HERE)
from land import *
from test_quest import make, limit
from bot.quest import Quests
from bot.explore import Treasure


def show(said): print('\n'.join(f'{a:4d}s {b}' for a, b in said))


def start(gadgets=('雅利洛-Ⅵ',), seconds=6000):
    clk, g, run, body, said = make(); chores(g); land(g, gadgets); run.stopped = limit(clk, seconds); return clk, g, run, body, said, Treasure(body, Quests(body), {})


def test_gadget():
    """有尋寶小道具：一個一個標、追蹤、傳送、開；這一區開完換下一區。"""
    clk, g, run, body, said, t = start()
    try: n = t.play(15)
    finally: show(said); log = [x for x in g.log if x[1] in ('標記', '開箱', '傳送', '換世界')]; print(log)
    took = [x[3] for x in log if x[1] == '開箱']; assert n >= 4 and {(4, 4), (17, 8), (13, 1), (1, 6)} <= set(took); assert t.memo['gadgets'] and t.memo.get('chest')


def test_train():
    """人在列車上：地圖停在任務說明、星軌航圖只有圖示，也要知道先換到別的世界再找。"""
    clk, g, run, body, said, t = start(); train = Land('觀景車廂', CITY, [(2, 2)], [], '星穹列車'); g.lands.insert(0, train); g.land = train; g.place = '觀景車廂'; g.planet = g.told = True
    try: n = t.play(9)
    finally: show(said); print([x for x in g.log if x[1] in ('開箱', '傳送', '換世界', '亂按')], round(clk.t-1000), [p[1] for p in run.album])
    assert n >= 2 and not any(x[1] == '亂按' for x in g.log) and any('2／3' in b or '1／3' in b or '0／3' in b for _, b in said)


def test_roam():
    """沒有小道具：把整區走過一遍，經過就開。"""
    clk, g, run, body, said, t = start(())
    try: n = t.play(14)
    finally: show(said); print([x for x in g.log if x[1] in ('開箱', '傳送')], round(clk.t-1000))
    assert n >= 4


def test_map_arrow():
    """地圖拖開之後，自己的箭頭剛好在上面中間，不要當成教學頁去按「下一頁」。"""
    clk, g, run, body, said, t = start(); view = t.chart.open(); me = t.chart.middle(view); g.scene.off = [view.w/2-me[0], 54-me[1]]; view = body.look()
    assert view.lesson and t.chart.here(view) and t.respond.step(view) == 'page' and g.scene is not None and not any(x[1] == 'tutorial' for x in run.events)


def test_groups():
    """地區清單裡的分組標題不是地區，不要去點。"""
    clk, g, run, body, said, t = start(); g.groups = {'磐岩鎮': '黎明', '鉚釘鎮': '永夜'}; tapped = []
    view = t.chart.open(); names = [r.text for r in t.chart.areas(view)]; run.keep(view, '清單'); print(names); assert names == ['磐岩鎮', '鉚釘鎮'] and t.chart.current(view) == '磐岩鎮'
    t.place = '磐岩鎮'; t._done('磐岩鎮'); tap = body.tap; body.tap = lambda spot, *a, **k: (tapped.append(getattr(spot, 'text', '')), tap(spot, *a, **k))[1]
    assert t.next_area() and t.place == '鉚釘鎮' and not {'黎明', '永夜'} & set(tapped), tapped

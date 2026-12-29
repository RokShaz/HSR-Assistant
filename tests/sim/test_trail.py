"""任務照官方互動地圖走：大地圖、隔很多房間、目標在別的地區、沒有網路。"""
import os, sys; HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))      # tests/sim → 專案根目錄
import sys, tempfile, random; sys.path.insert(0, HERE)
from land import *
from charts import Official
from test_quest import make, limit
from test_tour import wide, corner, show
from bot.quest import Quests
from bot.guidemap import GuideMap
from bot.trail import Guide


def begin(lands, goals, seconds=1500, off=False, guided=True, kind='冒險任務'):
    """goals：[(第幾個地區, 位置)]，一個接一個走到、互動。"""
    clk, g, run, body, said = make(w=1560, pad=64); chores(g); land(g, ()); g.lands = lands; g.land = lands[0]; g.world = World(lands[0].rows, lands[0].anchors[0], 90); g.place = lands[0].name; run.stopped = limit(clk, seconds)
    q = Quest(g, '尋找失物', [dict(goal=f'調查第{k+1}個地點', spot=s, land=lands[n], prompt='調查', kind='go', do=lambda q: q.next()) for k, (n, s) in enumerate(goals)]); g.quests = [('開拓任務', []), (kind, [q])]
    o = Official(lands); o.off = off; maps = GuideMap(tempfile.mkdtemp(prefix='maps-'), run.say, o); quests = Quests(body)
    if guided: quests.guide = Guide(quests, maps, {})
    return clk, g, run, body, said, quests, q


def rooms(l, seed, n):
    rng = random.Random(seed); taken = list(l.anchors); return [corner(rng, l.rows, taken) for _ in range(n)]


def test_far_rooms():
    """目標隔了很多房間：傳送到附近、照官方地圖走到，再接著做下一個目標。"""
    l = wide(3, chests=0); clk, g, run, body, said, quests, q = begin([l], [(0, s) for s in rooms(l, 1, 3)])
    try: quests.play('side')
    finally: show(said); print([x for x in g.log if x[1] in ('傳送', 'use', 'goal', 'done', '停止追蹤')], round(clk.t-1000))
    assert q.over and any('照官方地圖走過去' in b for _, b in said) and not any('等你幫忙' in b for _, b in said) and clk.t-1000 < 400


def test_other_area():
    """目標在另一個地區：導航頁上是那個地區的地圖，傳送過去再走。"""
    a, b = wide(3, chests=0), wide(5, '收容艙段', chests=0); clk, g, run, body, said, quests, q = begin([a, b], [(1, rooms(b, 2, 1)[0]), (0, rooms(a, 3, 1)[0])])
    try: quests.play('side')
    finally: show(said); print([x for x in g.log if x[1] in ('傳送', 'use', 'goal', 'done', '停止追蹤')], round(clk.t-1000))
    assert q.over and sum('照官方地圖走過去' in b for _, b in said) >= 2


def test_no_network():
    """下載不到官方地圖：照原本的辦法跟著標記走。"""
    l = wide(3, chests=0, size=(34, 24)); clk, g, run, body, said, quests, q = begin([l], [(0, rooms(l, 1, 1)[0])], off=True)
    try: quests.play('side')
    finally: show(said); print(round(clk.t-1000))
    assert q.over and not any('照官方地圖走過去' in b for _, b in said)

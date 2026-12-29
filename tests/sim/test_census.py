import os, sys; HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))      # tests/sim → 專案根目錄
import json
from test_quest import make, limit
from heroes import *
from bot.census import Census
from bot import words as W
from bot.body import Stuck
import pytest
import sys; sys.path.insert(0, ROOT+'/app')
import planner as P
guide = json.load(open(ROOT+'/data/guide.json', encoding='utf-8')); table = json.load(open(ROOT+'/data/domains.json', encoding='utf-8'))


def check(g, out, n=None):
    """每個人的等級、光錐、行跡都要對。"""
    got = {c['seen']: c for c in out['characters']}
    for h in g.heroes[:n]:
        c = got[fold(h.name)]; s = {x['type']: x['level'] for x in c['skills']}
        assert (c['level'], c['max_level']) == (h.level, h.top) and ((c['light_cone']['level'], c['light_cone']['name']) == (h.cone[0], '记忆的质料') if h.cone else c['light_cone'] is None), (h.name, c)
        assert s == dict(zip(h.kinds, h.skills)), (h.name, s, h.skills)
    assert not out['failed'] and not any(c.get('unread') for c in out['characters'])
    return got


NAMES = [('同諧', '知更鳥'), ('毀滅', '雪衣'), ('豐饒', '白露'), ('虛無', '黑天鵝'), ('智識', '黑塔'), ('存護', '符玄'), ('巡獵', '素裳'), ('虛無', '銀狼'), ('豐饒', '娜塔莎'), ('毀滅', '丹恆•飲月'), ('巡獵', '丹恆'), ('虛無', '千冶・刃'), ('毀滅', '刃')]
def more(g):
    """加到 25 人，每個人的數字都不一樣，漏讀或張冠李戴都看得出來。"""
    for k, (p, n) in enumerate(NAMES): h = Hero(p, n, 20+k*4, 20+10*-(-k*4//10), (1+k % 6, 1+k % 10, 1+(k*3) % 10, 1+(k*7) % 10)); h.cone = [21+k, 30 if k < 10 else 40]; g.heroes.append(h)


def test_disturbed():
    """讀的時候有人碰螢幕：系統列蓋住名字、頁面被關掉、點到別人、點了沒反應、清單會多滑，最後還是要全部讀對。"""
    clk, g, run, body, said = make(w=1560, pad=64); heroes(g); more(g); g.deaf, g.slow, g.snap = .06, .5, True; run.stopped = limit(clk, 4000); b = body.hands.bridge
    def bars(): b.bars = clk.t+3
    def close(): b.bars = clk.t+3; g.scene = None; g.popup = None; g.note('玩家', '返回')
    def poke():                                   # 玩家自己捲清單、點了別人
        b.person, b.finger = clk.t, clk.t+1.5; p = g.scene
        if isinstance(p, HeroPage) and not p.mode: p.roll = min(p.roll+300, len(g.heroes)*78-559); p.pick(min(len(g.heroes)-1, int((p.roll+500)//78))); g.note('玩家', '點了', g.heroes[p.i].name)
    plan = [(1012, bars), (1020, close), (1034, poke), (1047, bars), (1060, poke), (1075, close), (1120, poke), (1145, close), (1160, bars), (1172, poke)]
    def tick(dt):
        while plan and clk.t > plan[0][0]: plan.pop(0)[1]()
    clk.hooks.append(tick); saved = []
    try: out = Census(body, guide).read(relics={'1310'}, keep=saved.append)
    finally: print('\n'.join(f'{a:4d}s {b}' for a, b in said)); print([x for x in g.log if x[1] in ('玩家', 'open', '亂按')])
    print('沒讀到', out['failed'], [(c['seen'], c['unread']) for c in out['characters'] if c.get('unread')], set(fold(h.name) for h in g.heroes)-{c['seen'] for c in out['characters']})
    check(g, out); assert not plan and len(saved) >= 4 and not saved[0]['done'] and out['done'] and len(out['characters']) == 25
    assert not any(x[1] == 'open' and x[2] != 'character' for x in g.log) and not any(x[1] in ('亂按', '全部角色') for x in g.log)       # 一次都沒點到小地圖


WAYS = {'照手指走': {}, '停住再放還是會滑很遠': dict(slide=.45), '慢慢滑停不太下來': dict(slide=.75, ratio=.7), '滑一格走兩格': dict(ratio=2.0), '選到人會挪到中間': dict(center=350), '選到人會挪到上面又會滑': dict(center=190, slide=.4), '只露一半的會挪上來': dict(snap=True, slide=.3, deaf=.08)}


@pytest.mark.parametrize('way', WAYS)
def test_never_skip(way):
    """不管清單怎麼滑，一個人都不能漏。"""
    clk, g, run, body, said = make(w=1560, pad=64); heroes(g); more(g); more(g); vars(g).update(WAYS[way]); run.stopped = limit(clk, 1500)
    for k, h in enumerate(g.heroes): h.level, h.top = 20+k, 80
    g.heroes = [h for k, h in enumerate(g.heroes) if h.name not in [x.name for x in g.heroes[:k]]]; met, c = [], Census(body, guide); c.grow.open(); c.grow.tab(W.TAB_INFO)
    try: seen = c.each(lambda cid, name, view: met.append(name))
    finally: print(way, round(clk.t-1000), '秒', len(met), '/', len(g.heroes), '漏掉', [h.name for h in g.heroes if fold(h.name) not in met], [b for _, b in said][-4:])
    assert met == [fold(h.name) for h in g.heroes]


ODD = {'有幾個人看不出選取框': dict(noring=('知更鳥', '雪衣', '黑塔', '素裳'), slide=.3), '頭像每次看都不一樣': dict(shimmer=True), '頭像每次看都不一樣又會滑': dict(shimmer=True, slide=.3), '都看不出選取框': dict(noring=[n for _, n in NAMES], slide=.2)}


@pytest.mark.parametrize('way', ODD)
def test_safety_net(way):
    """認頭像的辦法行不通的時候，也還是要把每個人讀到。"""
    clk, g, run, body, said = make(w=1560, pad=64); heroes(g); more(g); vars(g).update(ODD[way]); run.stopped = limit(clk, 1500); met, c = [], Census(body, guide); c.grow.open(); c.grow.tab(W.TAB_INFO)
    try: c.each(lambda cid, name, view: met.append(name))
    finally: print(way, round(clk.t-1000), '秒', len(met), '/', len(g.heroes), '漏掉', [h.name for h in g.heroes if fold(h.name) not in met], c.strip.blind, [b for _, b in said][-4:])
    assert sorted(met) == sorted(fold(h.name) for h in g.heroes)


MIS = [([('毀滅', '鏡流'), ('毀滅', '流螢')], {'流螢': '流望'}), ([('毀滅', '流螢'), ('毀滅', '鏡流')], {'流螢': '流望'}), ([('毀滅', '流螢'), ('毀滅', '鏡流')], {'鏡流': '鏡螢'}),
       ([('毀滅', '鏡流'), ('毀滅', '流螢')], {'鏡流': '鏡螢'}), ([('毀滅', '刃'), ('虛無', '千冶・刃')], {'千冶・刃': '刃'}), ([('虛無', '千冶・刃'), ('毀滅', '刃')], {'千冶・刃': '刃'}),
       ([('智識', '黑塔'), ('智識', '大黑塔')], {'大黑塔': '黑塔'}), ([('智識', '大黑塔'), ('智識', '黑塔')], {'大黑塔': '黑塔'}), ([('巡獵', '丹恆'), ('毀滅', '丹恆・飲月'), ('存護', '丹恆・騰荒')], {'丹恆・飲月': '丹恆', '丹恆・騰荒': '丹恆'})]


@pytest.mark.parametrize('case, both', [*((k, False) for k in range(len(MIS))), *((k, True) for k in (0, 2, 5, 6))])
def test_misread(case, both):
    """名字認錯字、少認幾個字，也不能把兩個人當成同一個而漏掉。both：右邊大字也一樣認錯。"""
    pair, mis = MIS[case]; clk, g, run, body, said = make(w=1560, pad=64); heroes(g); g.heroes = [h for h in g.heroes if h.name not in [n for _, n in pair]]; g.mis, g.misp = mis, mis if both else {}; run.stopped = limit(clk, 3000)
    for k, (p, n) in enumerate(pair): h = Hero(p, n, 41+k*7, 80, (2+k, 3+k, 4+k, 5+k)); h.cone = [33+k, 40]; g.heroes.insert(4+k*9, h)
    c = Census(body, guide); out = c.read(); got = {x['name']+x['path']: x for x in out['characters']}
    for h in g.heroes:
        cid = next(k for k, v in guide['characters'].items() if fold(v['tw'].split('（')[0]) == fold(h.name) and v['path'] == fold(h.path)) if h.name != '小星星' else None
        x = got[guide['characters'][cid]['cn']+fold(h.path)] if cid else None
        if x: assert (x['level'], x['light_cone']['level'], {s['type']: s['level'] for s in x['skills']}) == (h.level, h.cone[0], dict(zip(h.kinds, h.skills))), (h.name, x)
    print(mis, '兩邊都錯' if both else '', round(clk.t-1000), '秒', len(out['characters']), '/', len(g.heroes), out['failed'], [e for e in run.events if e[1] == '認錯'])
    assert len(out['characters']) == len(g.heroes) and not out['failed']


def test_long_list():
    """七十個人：換到下一頁時要從最後面一路捲回最前面，每一頁都不能漏。"""
    import re; names, TWP = [], {'毁灭': '毀滅', '巡猎': '巡獵', '智识': '智識', '同谐': '同諧', '虚无': '虛無', '存护': '存護', '丰饶': '豐饒', '记忆': '記憶', '欢愉': '歡愉'}
    for c in guide['characters'].values():
        n = re.sub(r'（.*?）', '', c['tw'])
        if n not in [x[1] for x in names] and not n.startswith('開拓者'): names.append((TWP[c['path']], n))
    clk, g, run, body, said = make(w=1560, pad=64); heroes(g); g.slide = .2; g.heroes = [Hero(p, n, 20+k % 60, 80) for k, (p, n) in enumerate(names[:70])]; run.stopped = limit(clk, 3000); c = Census(body, guide); c.grow.open()
    for tab in (W.TAB_INFO, W.TAB_CONE):
        met, t = [], clk.t; c._turn(tab, '測試'); c.each(lambda cid, name, view: met.append(cid)); print(len(met), '人', round(clk.t-t), '秒', '點不到', c.strip.missed); assert len(set(met)) == 70 and not c.strip.missed


def test_no_relics():
    """身上沒裝遺器的人很快看過就好，其他人六件都要讀到。"""
    clk, g, run, body, said = make(w=1560, pad=64); heroes(g); run.stopped = limit(clk, 1500)
    for h in g.heroes[2:9]: h.relics = []
    c = Census(body, guide); out = c.read(); t = clk.t; c.more([x for x in c.heroes]); print('遺器', round(clk.t-t), '秒'); got = {x['seen']: x['relics'] for x in c.export(True)['characters']}
    assert {n: len(r['pieces']) for n, r in got.items()} == {fold(h.name): len(h.relics) for h in g.heroes} and clk.t-t < 130, got


def alike_mine(g):
    """照玩家真帳號的樣子：31 人，前面 11 個有練，後面大多是 1 級、沒光錐也沒遺器。"""
    heroes(g); more(g); extra = [('記憶', '遐蝶'), ('同諧', '花火'), ('虛無', '桑博'), ('毀滅', '虎克'), ('同諧', '艾絲妲'), ('智識', '青雀'), ('豐饒', '玲可'), ('同諧', '馭空')]; g.heroes += [Hero(p, n) for p, n in extra]
    g.heroes = [h for k, h in enumerate(g.heroes) if h.name not in [x.name for x in g.heroes[:k]]][:31]
    for k, h in enumerate(g.heroes):
        if k < 11: h.level, h.top, h.relics, h.cone = 80-k*3, 80, [15, 15, 12, k, 15, 9], [80-k, 80]
        else: h.level, h.top, h.skills, h.cone, h.relics = (5 if k == 14 else 1), 20, [1]*len(h.kinds), None, []


def test_fast():
    """像玩家那樣的帳號：第一次讀要快，第二次只重讀有變的人，結果都要對。"""
    clk, g, run, body, said = make(w=1560, pad=64); alike_mine(g); run.stopped = limit(clk, 3000); looks = [0]; grab = body.hands.grab
    def count(): looks[0] += 1; return grab()
    body.hands.grab = count; t = clk.t; c = Census(body, guide); out = c.read(); c.more(list(c.heroes)); first = c.export(True); one = clk.t-t, looks[0]; got = check(g, first)
    for h in g.heroes: assert [p['level'] for p in got[fold(h.name)]['relics']['pieces']] == ([h.relics[k] for k in range(6)] if h.relics else []), (h.name, got[fold(h.name)]['relics'])
    assert all(len(p['sub_stats']) == 4 for h in g.heroes[:11] for p in got[fold(h.name)]['relics']['pieces']) and got[fold('流螢')]['stats'][0] == float(g.heroes[0].stats[0])
    a, b = g.heroes[3], g.heroes[20]; a.relics[2] = 15; b.level, b.top, b.cone = 30, 30, [20, 20]; b.skills = [2]*len(b.kinds); g.scene = None; t, looks[0] = clk.t, 0; said.clear()
    c = Census(body, guide); c.remember(json.loads(json.dumps(first['characters']))); c.read(); c.more(list(c.heroes)); again = c.export(True); two = clk.t-t, looks[0]; got = check(g, again); print('\n'.join(f'{x:4d}s {y}' for x, y in said))
    assert [p['level'] for p in got[fold(a.name)]['relics']['pieces']][2] == 15 and len(c.kept) == 29 and all(x['relics'] is not None for x in again['characters']) and not any(x[1] in ('亂按', '全部角色') for x in g.log)
    print('第一次', round(one[0]), '秒、看', one[1], '次；第二次', round(two[0]), '秒、看', two[1], '次'); assert one[0] < 300 and two[0] < 200          # 照真手機的速度讀字；只算截圖的話是 200 和 130


def test_lent():
    """遊戲借的「協助」角色（頭像上有藍底的字）：不算自己的，光錐、行跡、遺器都不去讀，也不會一直重試。"""
    clk, g, run, body, said = make(w=1560, pad=64); alike_mine(g); g.lent = {g.heroes[4].name, g.heroes[5].name}; run.stopped = limit(clk, 3000); t = clk.t
    c = Census(body, guide); c.read(); c.more(list(c.heroes)); out = c.export(True); print('\n'.join(f'{x:4d}s {y}' for x, y in said)); names = {h['seen'] for h in out['characters']}; print(round(clk.t-t), len(names), c.lent)
    assert len(out['characters']) == len(g.heroes)-2 and not g.lent & names and set(c.lent.values()) == g.lent and out['complete'] and not any('沒讀到' in b for _, b in said) and any('協助角色，不算' in b for _, b in said)
    assert all(x['relics'] is not None for x in out['characters'])


def test_partial():
    """角色頁一直被關掉：停下來說清楚，讀到的先交出去。"""
    clk, g, run, body, said = make(w=1560, pad=64); heroes(g); more(g); run.stopped = limit(clk, 4000); saved = []; n = [0]
    def tick(dt):
        if clk.t > 1090: n[0] += dt
        if n[0] > 4: n[0] = 0; g.scene = None
    clk.hooks.append(tick)
    with pytest.raises(Stuck): Census(body, guide).read(keep=saved.append)
    print('\n'.join(f'{a:4d}s {b}' for a, b in said)); print(len(saved), [(len(s['characters']), sum(bool(c.get('unread')) for c in s['characters'])) for s in saved]); assert saved[-1]['characters'] and not saved[-1]['done']


def test_census():
    clk, g, run, body, said = make(); heroes(g); run.stopped = limit(clk, 3000)
    g.heroes += [Hero('虛無', '千冶・刃', 80, 80), Hero('毀滅', '刃', 70, 70)]; g.bare = ('爻光',); by = {h.name: h for h in g.heroes}; out = Census(body, guide).read(relics={'1310', '1502'})
    print('\n'.join(f'{a:4d}s {b}' for a, b in said)); got = {c['seen']: c for c in out['characters']}
    for n, h in by.items():
        c = got[fold(n)]; s = {x['type']: x['level'] for x in c['skills']}
        assert (c['level'], c['max_level'], c['light_cone']['level']) == (h.level, h.top, h.cone[0]) and c['light_cone']['name'] == '记忆的质料', (n, c)
        assert s == dict(zip(h.kinds, h.skills)), (n, s, h.skills)
    assert got['小星星']['is_trailblazer'] and got['三月七']['path'] == '巡猎' and not out['failed']
    a = {p['slot']: p for p in got[fold('流螢')]['relics']['pieces']}; print(json.dumps(a['躯干'], ensure_ascii=False)); assert len(a) == 6 and a['躯干']['set'] == '荡除蠹灾的铁骑' and a['躯干']['main_stat'] == {'stat': 'crit_dmg', 'value': 64.8, 'percent': True} and a['位面球']['set'] == '劫火莲灯铸炼宫' and len(a['头部']['sub_stats']) == 4
    assert got[fold('阮•梅')]['relics'] is None and len(got['爻光']['relics']['pieces']) == 5 and not any(x[1] in ('亂按', '全部角色') for x in g.log)
    assert a['头部']['sub_stats'][0] == {'stat': 'crit_rate', 'value': 5.8, 'percent': True} and run.album
    plan = P.make_plan(guide, out, P.Domains(table['drops'], table['names'])); print([x['cid'] for x in plan['queue']], plan['ready'], [(i['kind'], i['domain'], i['runs']) for i in plan['farm']['plan']], plan['farm']['cavern'], plan['unknown'])
    assert len(plan['queue']) == len(g.heroes) and plan['farm']['plan']

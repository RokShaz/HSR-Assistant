import os, sys; HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))      # tests/sim → 專案根目錄
from test_quest import make, limit
from heroes import *
from bot.grow import Grow


def test_grow():
    clk, g, run, body, said = make(); heroes(g); run.stopped = limit(clk, 1500)
    out = Grow(body).play([(['忘歸人', '忘归人'], '忘歸人'), (['阮•梅', '阮•梅'], '阮•梅'), (['沒有這個人'], '沒有這個人')])
    print('\n'.join(f'{a:4d}s {b}' for a, b in said)); print([x for x in g.log if x[1] in ('升', '行跡', '裝配', '快速', 'toast')])
    by = {h.name: h for h in g.heroes}
    assert by['忘歸人'].level == 80 and by['忘歸人'].cone[0] == 80 and by['忘歸人'].worn and by['忘歸人'].skills[0] == 5
    assert by['流螢'].skills == [5, 8, 8, 8] and g.scene is None and g.tmats == 0


def test_find_misread():
    """名字認錯字也找得到要養的人，而且不會找到別人；找過一遍之後直接去點。"""
    import json; from bot.who import Who; guide = json.load(open(ROOT+'/data/guide.json', encoding='utf-8'))
    clk, g, run, body, said = make(w=1560, pad=64); heroes(g); g.heroes[0].name = '鏡流'; g.heroes[7:7] = [Hero('毀滅', '流螢'), Hero('毀滅', '丹恆・飲月'), Hero('巡獵', '丹恆')]; g.mis = g.misp = {'流螢': '流望', '丹恆・飲月': '丹恆欧月'}; run.stopped = limit(clk, 900)
    w = Grow(body, who=Who(guide)); w.open()
    for tw in ('流螢', '丹恆', '鏡流', '丹恆・飲月', '流螢', '小星星', '三月七'):
        t = clk.t; assert w.select([tw]), tw; assert g.scene.h.name == tw, (tw, g.scene.h.name); print(tw, round(clk.t-t, 1), '秒')
    assert not w.select(['符玄'])


def test_wrong_person():
    """強化到一半玩家點了別人：要點回來，不能養錯人。"""
    import json; from bot.who import Who; guide = json.load(open(ROOT+'/data/guide.json', encoding='utf-8'))
    clk, g, run, body, said = make(w=1560, pad=64); heroes(g); g.slow = .6; run.stopped = limit(clk, 1500); b, done = body.hands.bridge, []
    def poke(dt):
        p = g.scene
        if isinstance(p, HeroPage) and not p.mode and p.h.name in ('忘歸人', '阮•梅') and len(done) < 5 and clk.t > (done[-1] if done else 1012)+9: done.append(clk.t); b.person, b.finger = clk.t, clk.t+1; p.roll = 0; p.pick(len(done) % 4)
    clk.hooks.append(poke); before = {h.name: (h.level, tuple(h.cone), tuple(h.skills), h.worn) for h in g.heroes}
    out = Grow(body, who=Who(guide)).play([(['忘歸人', '忘归人'], '忘歸人'), (['阮•梅', '阮•梅'], '阮•梅')]); print('\n'.join(f'{a:4d}s {b}' for a, b in said)); print(out, len(done))
    changed = {h.name for h in g.heroes if before[h.name] != (h.level, tuple(h.cone), tuple(h.skills), h.worn)}; assert changed == {'忘歸人', '阮•梅'} and len(done) == 5, changed

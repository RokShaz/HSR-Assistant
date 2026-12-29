import os, sys; HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))      # tests/sim → 專案根目錄
import sys; sys.path.insert(0, HERE)
from guide import *
from test_quest import make, limit
from bot.chores import Chores
from bot.body import Stuck
import pytest


def show(said): print('\n'.join(f'{a:4d}s {b}' for a, b in said))


def test_rewards():
    clk, g, run, body, said = make(); chores(g); run.stopped = limit(clk, 900); out = Chores(body).rewards(); show(said)
    assert out == [] and g.jobs == 0 and g.got == {'mail': 1, 'pass0': 1, 'pass1': 1} and g.train == [2, 0, 2, 2] and g.chests == {1, 2, 3} and g.scene is None, (out, g.jobs, g.got, g.train, g.chests)


def test_rewards_again():
    """再跑一次：什麼都領過了，信箱的按鈕是灰的，都不能算成沒領到。"""
    clk, g, run, body, said = make(); chores(g); g.jobs, g.train, g.got = 0, [2, 0, 2, 2], {'mail': 1, 'pass0': 1, 'pass1': 1}; g.chests = {1, 2, 3}; run.stopped = limit(clk, 900)
    out = Chores(body).rewards(); show(said); assert out == [] and g.scene is None and any(x[1] == '按了灰的' for x in g.log)


def test_rewards_slow():
    """網路慢，領獎畫面 6 秒後才出來；舊版的委託要按「再次派遣」。"""
    clk, g, run, body, said = make(); chores(g); g.lag = 6; g.old_dispatch = True; run.stopped = limit(clk, 900); out = Chores(body).rewards(); show(said)
    assert out == [] and g.jobs == 0 and g.got == {'mail': 1, 'pass0': 1, 'pass1': 1} and any('重新派了 3 個' in b for _, b in said)


def test_power():
    clk, g, run, body, said = make(); chores(g, 215); run.stopped = limit(clk, 1500)
    out = Chores(body).spend([('歷戰餘響', '不死的神實', 1), ('擬造花萼（金）', '藏珍之蕾', 8), ('侵蝕隧洞', '迷識之徑', 0)]); show(said); print(out, g.power, [x for x in g.log if x[1] in ('進入', '打完', '用燃料')])
    assert out[0][2] == 1 and out[1][2] == 8 and out[2][2] == 2 and not any(x[1] == "用燃料" for x in g.log) and g.power < 40 and g.scene is None


def test_tower():
    """第 1 關已經滿星，從第 2 關打到最後；中間要往右捲才看得到第 4 關。"""
    clk, g, run, body, said = make(); chores(g); run.stopped = limit(clk, 2500)
    clk.hooks.append(lambda dt: run.waiting and setattr(run, 'resume', True))
    n = Chores(body).challenge('moc', [['流螢', '阮•梅'], ['黃泉', '椒丘']]); show(said)
    assert n == 3 and g.stars['忘卻之庭'] == [3, 3, 3, 3] and g.scene is None and sum('等你幫忙' in b for _, b in said) == 1
    assert g.prizes['忘卻之庭'] == 0 and sum(x[1:3] == ('領', '星數獎勵') for x in g.log) == 3      # 星瓊要自己點開來領


@pytest.mark.parametrize('beside', [None, '神秘的人偶', '末日幻影'])
def test_quest_asks_for_one_stage(beside):
    """支線「完成一場末日幻影挑戰」：過一關，回來接著做。沒有標記就走指南；和旁邊的人偶說話會打開，或旁邊就有入口，就從那裡進去（指南要任務做完才解鎖）。"""
    from bot.quest import Quests
    clk, g, run, body, said = make(); chores(g); g.stars['末日幻影'] = [3, 0, 0, 0]; g.hard = ('', 0); run.stopped = limit(clk, 2500); clk.hooks.append(lambda dt: run.waiting and setattr(run, 'resume', True))
    talk = lambda: dict(goal='與神秘的人偶對話', spot=at(2, 7), prompt='神秘的人偶', do=lambda q: q.next())
    fight = dict(goal='完成一場末日幻影挑戰', spot=at(2, 7), **(dict(prompt=beside, do=lambda q: setattr(g, 'scene', Tower(g, '末日幻影'))) if beside else dict(hidden=True)))
    doll = Quest(g, '終末鼻菸膠捲', [talk(), fight, talk()]); cat = g.quests[1][1][0]; g.quests[1][1].append(doll)
    clk.hooks.append(lambda dt: doll.i == 1 and g.scene is None and sum(g.stars['末日幻影']) > 3 and doll.next())
    q = Quests(body); q.games = {'末日幻影': lambda: '' if Chores(body).stage('as', [[], []], q.prompts) else '這次沒有打過'}; q.play('side'); show(said); print(g.stars, [x for x in g.log if x[1] in ('done', '傳送', 'use')])
    assert doll.over and cat.over and g.stars['末日幻影'].count(0) == 2 and [x[2] for x in g.log if x[1] == 'done'] == ['終末鼻菸膠捲', '尋找走失的貓'] and any(x[1] == '傳送' for x in g.log) == (beside is None)


def test_tower_lost():
    clk, g, run, body, said = make(); chores(g); run.stopped = limit(clk, 2500)
    clk.hooks.append(lambda dt: run.waiting and setattr(run, 'resume', True))
    n = Chores(body).challenge('as', [[], []]); show(said); assert n == 1 and g.stars['末日幻影'] == [3, 3, 0, 0] and any('兩次都沒過' in b for _, b in said) and g.scene is None
    assert not any(x[1] == '中途離開' for x in g.log) and sum(x[1] == '下一個節點' for x in g.log) == 1 and g.prizes['末日幻影'] == 0


def test_tower_nobody():
    """沒有人在旁邊：等 5 分鐘就用目前的隊伍打；下一種只等 1 分鐘。"""
    clk, g, run, body, said = make(); chores(g); run.stopped = limit(clk, 4000); g.stars['忘卻之庭'] = [3, 3, 3, 0]; g.stars['虛構敘事'] = [3, 3, 3, 0]; c = Chores(body)
    a = c.challenge('moc', [['流螢'], ['黃泉']]); b = c.challenge('pf', [[], []]); show(said)
    waits = [x for x, t in said if '等你幫忙' in t]; gone = [x for x, t in said if '沒等到你' in t]
    assert (a, b) == (1, 1) and 295 < gone[0]-waits[0] < 310 and 55 < gone[1]-waits[1] < 70


def test_tower_empty_team():
    """隊伍沒排就按開始：遊戲沒反應。先點列表最前面的人補上；還是不行就停下來，不能一直等下去。"""
    clk, g, run, body, said = make(); chores(g); g.empty_team = True; run.stopped = limit(clk, 2500); clk.hooks.append(lambda dt: run.waiting and setattr(run, 'resume', True))
    assert Chores(body).challenge('moc', [['流螢'], ['黃泉']]) == 3 and [x[2] for x in g.log if x[1] == '選人'] == list(range(8)); show(said)
    clk, g, run, body, said = make(); chores(g); g.empty_team = g.stubborn = True; run.stopped = limit(clk, 2500); clk.hooks.append(lambda dt: run.waiting and setattr(run, 'resume', True)); t = clk.t
    with pytest.raises(Stuck) as e: Chores(body).challenge('moc', [['流螢'], ['黃泉']])
    print(e.value, round(clk.t-t)); assert '隊伍' in str(e.value) and clk.t-t < 120 and sum(x[1] == '隊伍沒排' for x in g.log) >= 2


def test_echo_used_up():
    """這週的歷戰餘響打完了：取消提示、不白打，繼續刷下一項。"""
    clk, g, run, body, said = make(); chores(g, 100); g.echo = 0; run.stopped = limit(clk, 900); c = Chores(body)
    out = c.spend([('歷戰餘響', ('不死的神实', '不死的神實'), 3), ('擬造花萼（金）', ('以太之蕾', '以太之蕾'), 6)]); show(said)
    assert [o[2] for o in out] == [0, 6] and c.used_up == {'歷戰餘響'} and not any(x[1] == '白打' for x in g.log)


DONE = lambda g: [x[1:] for x in g.log if x[1] in ('打完', '打輸', '選隊', '用燃料')]


def test_extract():
    """飾品提取：直接開始，走過去打；沉浸器先用完才花體力，「再來一次」直接開打。"""
    clk, g, run, body, said = make(); chores(g, 95); g.free = 2; g.no_save = True; run.stopped = limit(clk, 1500); c = Chores(body)
    out = c.spend([('飾品提取', ('永恒笑剧', '永恆笑劇'), 0)]); show(said); print(out, g.power, g.free, DONE(g))
    assert out[0][2] == 4 and DONE(g) == [('打完', '永恆笑劇', '沉浸器')]*2+[('打完', '永恆笑劇', '體力')]*2 and (g.power, g.free) == (15, 0) and g.scene is None


def test_extract_free_only():
    """-1：只用沉浸器，用完就換下一項，體力留給後面；一個都沒有就不進去。"""
    clk, g, run, body, said = make(); chores(g, 85); g.free = 1; run.stopped = limit(clk, 1500); c = Chores(body)
    out = c.spend([('飾品提取', ('虫虫来袭', '蟲蟲來襲'), -1), ('侵蝕隧洞', ('霜风之径', '霜風之徑'), 0)]); show(said); print(out, DONE(g))
    assert [o[2] for o in out] == [1, 2] and DONE(g)[0] == ('打完', '蟲蟲來襲', '沉浸器') and g.power == 5
    g.free, g.power, n = 0, 4, len(g.log); out = Chores(body).spend([('飾品提取', ('虫虫来袭', '蟲蟲來襲'), -1)]); assert out[0][2] == 0 and not any(x[1] == '進入' for x in g.log[n:])


def test_extract_team():
    """從來沒排過隊伍：用預設編隊的第一隊；只有三個人也可以打。"""
    clk, g, run, body, said = make(); chores(g, 45); g.free = 0; g.squad = 0; run.stopped = limit(clk, 900)
    out = Chores(body).spend([('飾品提取', ('坚城不倒', '堅城不倒'), 0)]); show(said); print(out, DONE(g)); assert out[0][2] == 1 and DONE(g) == [('選隊', 1), ('打完', '堅城不倒', '體力')]
    clk, g, run, body, said = make(); chores(g, 45); g.free = 0; g.squad = 3; run.stopped = limit(clk, 900)
    out = Chores(body).spend([('飾品提取', ('坚城不倒', '堅城不倒'), 0)]); assert out[0][2] == 1 and g.scene is None


def test_extract_trouble():
    """打輸了不一直重打；走不到首領就停下來，不會亂按。"""
    clk, g, run, body, said = make(); chores(g, 200); g.free = 3; g.weak = True; run.stopped = limit(clk, 900)
    out = Chores(body).spend([('飾品提取', ('天剑如雨', '天劍如雨'), 0)]); show(said); assert out[0][2] == 0 and DONE(g) == [('打輸', '天劍如雨')]
    clk, g, run, body, said = make(); chores(g, 200); g.free = 0; g.arena = 500.0; run.stopped = limit(clk, 900)
    out = Chores(body).spend([('飾品提取', ('天剑如雨', '天劍如雨'), 0)]); show(said); assert out[0][2] == 0 and g.power == 200 and any('沒有打起來' in b for _, b in said) and g.scene is None and any(x[1] == '離開場地' for x in g.log)      # 沒有走出來的話，後面的工作全部做不了


def test_memory():
    """混沌回憶還沒解鎖：先打「回憶」，從第一個沒有星星的打到第 15 關。"""
    clk, g, run, body, said = make(); chores(g); g.memory = 11; run.stopped = limit(clk, 4000); clk.hooks.append(lambda dt: run.waiting and setattr(run, 'resume', True)); c = Chores(body)
    assert c.challenge('moc', [[], []]) is None and not any(x[1] == '傳送' for x in g.log)
    n = c.memory([['流螢'], ['黃泉']]); show(said); print([x for x in g.log if x[1] in ('傳送', '過關', '領')]); assert n == 4 and g.memory == 15 and g.scene is None and [x[3] for x in g.log if x[1] == '過關'] == [12, 13, 14, 15] and g.prizes['回憶'] == 0
    assert c.memory([[], []]) is None and g.scene is None and c.challenge('moc', [[], []]) == 3


def test_memory_second_place():
    """「回憶」有兩座。15 關的先打，打完解鎖混沌回憶就停；另一座也有星瓊，前面那座打不過的時候接著打。"""
    clk, g, run, body, said = make(); chores(g); g.memory, g.ship = 11, 4; g.hard = ('回憶', 12); g.hard_key = '回憶'; run.stopped = limit(clk, 6000); clk.hooks.append(lambda dt: run.waiting and setattr(run, 'resume', True)); c = Chores(body)
    n = c.memory([[], []]); show(said); print([x for x in g.log if x[1] in ('傳送', '過關', '沒過')]); assert n == 2 and g.ship == 6 and g.memory == 11 and g.scene is None and [x[2] for x in g.log if x[1] == '傳送'] == ['回憶', '天艟'] and not c.opened


def test_memory_lost():
    """打不過就停，不會一直重打。"""
    clk, g, run, body, said = make(); chores(g); g.memory = 10; g.hard = ('回憶', 12); run.stopped = limit(clk, 4000); clk.hooks.append(lambda dt: run.waiting and setattr(run, 'resume', True))
    assert Chores(body).memory([[], []]) == 1 and g.memory == 11 and g.scene is None and sum(x[1] == '沒過' for x in g.log) == 2; show(said)


def test_three_nodes():
    """星啟模式最後一關有三個節點，每打完一個要自己按下一個。"""
    clk, g, run, body, said = make(); chores(g); g.nodes = 3; g.stars['忘卻之庭'] = [3, 3, 3, 0]; run.stopped = limit(clk, 2500); clk.hooks.append(lambda dt: run.waiting and setattr(run, 'resume', True))
    assert Chores(body).challenge('moc', [[], []]) == 1 and [x[2] for x in g.log if x[1] == '下一個節點'] == [2, 3] and not any(x[1] == '中途離開' for x in g.log); show(said)


def test_tower_no_enemy():
    """場地裡一直找不到敵人：從左上角的門離開，不能留在裡面讓後面的工作全部做不了。"""
    clk, g, run, body, said = make(); chores(g); g.nobody = True; run.stopped = limit(clk, 2500); clk.hooks.append(lambda dt: run.waiting and setattr(run, 'resume', True)); c = Chores(body)
    with pytest.raises(Stuck) as e: c.challenge('moc', [[], []])
    show(said); assert '找不到敵人' in str(e.value) and any(x[1] == '終止挑戰' for x in g.log); c.home(); assert g.scene is None

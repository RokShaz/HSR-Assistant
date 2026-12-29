import os, sys; HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))      # tests/sim → 專案根目錄
import sys, time
sys.path.insert(0, HERE)
from story import *
from pace import Phone as Reader
from bot.body import Body, Stuck, Stop
from bot.run import Run
from bot.quest import Quests
from bot.hands_phone import PhoneHands
import pytest

reader = Reader(ROOT+'/data/ocr')


def make(**kw):
    clk = Clock(); patch(clk); g = Game(clk, **kw); said = []
    run = Run(lambda t: (said.append((round(clk.t-1000), t)))); hands = PhoneHands(FakeBridge(g, clk)); body = Body(hands, reader, run); return clk, g, run, body, said


def limit(clk, seconds):
    end = clk.t+seconds
    return lambda: clk.t > end


def test_story():
    clk, g, run, body, said = make(); main, cat = demo(g); run.stopped = limit(clk, 900)
    def solve(dt):   # 假裝玩家：機關那一步等 8 秒後解開
        if run.waiting and main.step and main.step.get('puzzle'):
            g.wait = getattr(g, 'wait', 0)+dt
            if g.wait > 8: main.next()
    clk.hooks.append(solve)
    t = time.time(); q = Quests(body); out = q.play('main')
    print('\n'.join(f'{a:4d}s {b}' for a, b in said)); print('模擬 %.0f 秒，實際 %.0f 秒，點 %d 下' % (clk.t-1000, time.time()-t, g.taps)); print(g.log[-12:])
    assert main.over and not any(x[1] == 'left' for x in g.log)
    assert ('pick', '發生了什麼事？') in [x[1:] for x in g.log] and any(x[1] == 'skip' for x in g.log) and any(x[1] == 'lesson' for x in g.log)
    assert any('等你幫忙' in b for _, b in said) and any('還沒解鎖' in b for _, b in said)


def test_side():
    clk, g, run, body, said = make(pad=0, w=1280); main, cat = demo(g); run.stopped = limit(clk, 400)
    Quests(body).play('side'); print('\n'.join(f'{a:4d}s {b}' for a, b in said)); assert cat.over and not main.tracked


def test_side_skips_blocked():
    """一個支線卡機關、一個打不贏，都跳過，後面的照樣做完。"""
    clk, g, run, body, said = make(); main, cat = demo(g); run.stopped = limit(clk, 2400)
    maze = Quest(g, '失落的機關盒', [dict(goal='解開機關盒', spot=at(8, 3), puzzle=True)]); foe = Quest(g, '強敵當前', [dict(goal='擊敗強敵', spot=at(8, 3), enemy=True, win=False)])
    g.quests[1][1][:0] = [maze, foe]; t = clk.t
    with pytest.raises(Stuck) as e: Quests(body).play('side')
    print('\n'.join(f'{a:4d}s {b}' for a, b in said)); print(e.value, '模擬 %.0f 秒' % (clk.t-t))
    assert cat.over and not maze.over and not foe.over and '失落的機關盒' in str(e.value) and '強敵當前' in str(e.value) and clk.t-t < 1500


def test_far():
    """任務目標在別的世界：點左上角的任務、按地圖上的「前往」傳送過去，再照標記走。"""
    clk, g, run, body, said = make(w=1560, pad=64); main, cat = demo(g); main.steps = [dict(goal='向阿格萊雅覆命', spot=at(8, 3), prompt='阿格萊雅', far='翁法羅斯-「永恆聖城」奧赫瑪', do=lambda q: setattr(g, 'scene', Talk(g, ['你來了。'], q.next)))]; run.stopped = limit(clk, 600)
    g.quest, main.tracked, main.shown = main, True, False; g.place = '觀景車廂'
    class Follow(Quests):
        def track(self, kind, again=False): self.name = main.name; return not main.over           # 任務頁另外測，這裡只看點任務之後
    q = Follow(body); q.play('main', 5) if not main.over else None; print('\n'.join(f'{a:4d}s {b}' for a, b in said)); print([x for x in g.log if x[1] in ('ping', '前往了', '停止追蹤', 'use', 'done')])
    assert main.over and any(x[1] == '前往了' for x in g.log) and not any(x[1] == '停止追蹤' for x in g.log)


def test_first_fights_without_auto():

    from bot.respond import Responder
    clk, g, run, body, said = make(); demo(g); r = Responder(body); r.home()
    g.scene = Fight(g, 12, lambda: setattr(g, 'scene', None)); g.scene.quiet = g.scene.locked = True; kinds, began = [], clk.t
    while (kind := r.step(body.look())) is not None: kinds.append(kind); assert len(kinds) < 120
    hits = [x for x in g.log if x[1] == 'hit']; print(round(clk.t-began), len(hits), [b for _, b in said])
    assert clk.t-began < 90 and len(hits) == 6 and [b for _, b in said].count('這場戰鬥開不了自動，自己按普通攻擊') == 1
    g.scene = Fight(g, 10, lambda: setattr(g, 'scene', None)); g.scene.quiet = True
    while (kind := r.step(body.look())) is not None: kinds.append(kind); assert len(kinds) < 240
    assert len([x for x in g.log if x[1] == 'hit']) == 6 and [b for _, b in said].count('戰鬥結束') == 2 and r.fights == 2


def test_quiet_fight():
    """大世界的戰鬥打完直接回到地圖，沒有勝利畫面：隔很久的下一場不會被當成同一場打太久。"""
    from bot.respond import Responder
    clk, g, run, body, said = make(); demo(g); r = Responder(body); r.home()
    for _ in range(2):
        g.scene = Fight(g, 10, lambda: setattr(g, 'scene', None)); g.scene.quiet = True; kinds = []
        while (kind := r.step(body.look())) is not None: kinds.append(kind); assert len(kinds) < 60
        assert 'fight' in kinds; clk.wait(26*60)
    assert [b for _, b in said].count('戰鬥結束') == 2

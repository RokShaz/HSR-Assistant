"""電腦版的操作員：強化、支線、主線一次跑完，走 desk_runner 的正式流程。"""
import os, sys; HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))      # tests/sim → 專案根目錄
import json, sys, tempfile, threading, time
from pathlib import Path
sys.path[:0] = [HERE, ROOT+'/app', ROOT+'/app/vendor']
from desk import *
import heroes as H
from test_quest import reader
import desk_runner as D, core


def ready(tmp, count):
    clk = Clock(); patch(clk); g = Game(clk, w=1280, pad=0); H.heroes(g); g.pages['character'] = H.HeroPage; win = FakeWindow(g, clk); post = D.Post(tmp, 'x', count); return clk, g, win, post


def test_desk(tmp_path):
    clk, g, win, post = ready(tmp_path, 3); main, cat = g.quests[0][1][0], g.quests[1][1][0]; s = {k: core.DEFAULTS[k] for k in ('story', 'grow', 'ai')}; t = time.time()
    def player():
        while post.data['state'] == 'running' and time.time()-t < 3000:
            if post.data['waiting']:
                if main.step and main.step.get('puzzle'): main.next()
                post.run.resume = True
            if clk.t > 4000: post.stop = True
            time.sleep(.05)
    threading.Thread(target=player, daemon=True).start(); clk.hooks.append(lambda dt: 1030 < clk.t < 1034 and setattr(win, 'moved', clk.t))      # 中途玩家動了幾秒滑鼠
    out = D.work(post, [dict(kind='grow', settings=s, queue=[(['忘歸人', '忘归人'], '忘歸人'), (['阮•梅'], '阮•梅')]), dict(kind='side', settings=s), dict(kind='main', settings=s)], win, reader); post.data['state'] = 'x'
    print('\n'.join(x for _, x in post.data['log'])); print(out, post.data['steps'], '模擬 %.0f 秒 實際 %.0f 秒' % (clk.t-1000, time.time()-t), [x for x in g.log if x[1] in ('key',)][:30])
    assert any('你在操作' in x for _, x in post.data['log']) or len(post.data['log']) > 140
    by = {h.name: h for h in g.heroes}; assert out[0] == 'done' and post.data['steps'] == ['success'] * 3 and main.over and cat.over and by['忘歸人'].level == 80 and not win.downs


def test_desk_stop(tmp_path):
    clk, g, win, post = ready(tmp_path, 1); s = {k: core.DEFAULTS[k] for k in ('story', 'grow', 'ai')}; clk.hooks.append(lambda dt: clk.t > 1020 and setattr(win, 'stop', True))
    assert D.work(post, [dict(kind='main', settings=s)], win, reader)[0] == 'stopped' and not win.downs


def test_desk_jade(tmp_path, monkeypatch):
    """電腦版：讀清單、領星瓊、玩活動、開寶箱，用滑鼠鍵盤走同一套程式。"""
    import shutil, hub as U, land as N, bot.claims
    monkeypatch.setattr(bot.claims, 'fetch_codes', lambda: [dict(server='global', expires_at='2099-12-31T23:59:59+08:00', code=c) for c in ('STARRAILGIFT', 'farewell')])
    (tmp_path/'data').mkdir(); shutil.copy(ROOT+'/data/guide.json', tmp_path/'data'/'guide.json'); shutil.copy(ROOT+'/data/events.json', tmp_path/'data'/'events.json'); monkeypatch.setattr(D, 'ROOT', tmp_path)
    clk, g, win, post = ready(tmp_path, 4); N.chores(g); U.hub(g); U.extras(g); N.land(g); g.timed_all = [U.Limited('阿哈覺得你需要', '5天10小時', 20, 2, '星軌專票'), U.Limited('星際和平盛典：成名之路', '5天8小時', 600), U.Limited('無名客的假期', '', 900, part='即將開啟')]; s = {k: core.DEFAULTS[k] for k in ('story', 'grow', 'ai', 'jade')}; s['jade'] = {**s['jade'], 'chest_minutes': 12}; t = time.time()
    clk.hooks.append(lambda dt: clk.t > 9000 and setattr(win, 'stop', True))
    out = D.work(post, [dict(kind=k, settings=s) for k in ('peek', 'claims', 'events', 'chests')], win, reader); post.data['state'] = 'x'
    print('\n'.join(x for _, x in post.data['log'])); print(out, post.data['steps'], '模擬 %.0f 秒 實際 %.0f 秒' % (clk.t-1000, time.time()-t)); log = [x[1:] for x in g.log]
    assert out[0] == 'done' and post.data['steps'] == ['success'] * 4 and post.data['report'] and not win.downs
    assert out[2][:2] == ['限時活動 2 個：還有 1,500 星瓊、18 張星軌專票，最早的 5 天後結束', '常時傳略 6 個：可以玩的還有 1,250 星瓊，另外 2,440 要先解鎖'] and any('1350' in h for h in out[2]), out[2]
    assert ('領', 'ach') in log and sum(x[0] == '開箱' for x in log) >= 4 and not any(x[0] in ('買禮包', '亂選', '亂點', '商店') for x in log) and (tmp_path/'userdata'/'jade.json').exists()

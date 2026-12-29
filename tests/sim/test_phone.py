"""手機版整個後端：總管＋假 App 窗口＋假遊戲，從網頁介面下指令。"""
import os, sys; HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))      # tests/sim → 專案根目錄
import http.client, json, shutil, sys, tempfile, time
from pathlib import Path
sys.path[:0] = [HERE, ROOT+'/app', ROOT+'/android/python']
from guide import *
import heroes as H, hub as U, land as N
from test_quest import reader, limit
import pytest, phone, phone_engine, core


@pytest.fixture
def app():
    root = Path(tempfile.mkdtemp(prefix='phone-')); (root/'data').mkdir(); (root/'web').mkdir(); (root/'web'/'index.html').write_text('<p>畫面')
    shutil.copy(ROOT+'/data/guide.json', root/'data'/'guide.json'); shutil.copy(ROOT+'/data/domains.json', root/'data'/'domains.json'); shutil.copy(ROOT+'/data/events.json', root/'data'/'events.json')
    clk = Clock(); patch(clk); g = Game(clk); H.heroes(g); chores(g, 215); g.pages['character'] = H.HeroPage; main, cat = g.quests[0][1][0], g.quests[1][1][0]
    def player(dt):   # 假裝玩家：機關解開、隊伍排好就按「繼續」
        if b.waiting and getattr(g, 'helpful', True):
            if main.step and main.step.get('puzzle'): main.next()
            b.resume_now = True
    clk.hooks.append(player)
    g.floor = 2; b = FakeBridge(g, clk); e = phone_engine.PhoneEngine(root, b, reader=reader); url, server = phone.open_door(e, root/'web'); yield e, g, b, clk, url, root, main, cat
    server.shutdown(); server.server_close(); shutil.rmtree(root)


def ask(url, path, body=None, cookie=None):
    host = url.split('/')[2]; c = http.client.HTTPConnection(host, timeout=20); h = {'Cookie': cookie} if cookie else {}
    if body is not None: h['X-HSR'] = '1'
    c.request('POST' if body is not None else 'GET', path, None if body is None else json.dumps(body), h); r = c.getresponse(); d = r.read(); c.close(); return r.status, dict(r.getheaders()), d


def finish(e, b, clk, g=None, main=None, real=1800):
    """假裝玩家：要幫忙就解開機關，或按牌子上的「繼續」。"""
    end = time.time()+real
    while e.busy() and time.time() < end:
        time.sleep(.05)
    if e.busy(): print('\n'.join(list(e.log)[-40:])); print([(s['name'], s['state']) for s in e.job.steps], clk.t-1000, type(g and g.scene).__name__)
    assert not e.busy(); return e.job


def test_door(app):
    e, g, b, clk, url, root, *_ = app
    assert ask(url, '/')[0] == 403 and ask(url, '/api/state')[0] == 403 and ask(url, '/api/start', {'task': 'all'})[0] == 403
    code, head, _ = ask(url, url[url.index('/?'):]); cookie = head['Set-Cookie'].split(';')[0]; assert code == 303
    s = json.loads(ask(url, '/api/state', cookie=cookie)[2]); assert s['kind'] == 'phone' and s['env']['code'] == 'ok' and s['phone'] is None and not s['plan'] and 'key' in s['settings']['ai']
    assert ask(url, '/api/open', {'what': 'hands'}, cookie)[0] == 200 and b.opened == 'hands' and ask(url, '/api/open', {'what': 'x'}, cookie)[0] == 409
    (root/'reports').mkdir(); name = 'hsr-report-20261217-214312.zip'; (root/'reports'/name).write_bytes(b'z'); (root/'secret.txt').write_text('s')
    info = json.loads(ask(url, '/api/report?name='+name, cookie=cookie)[2]); assert info['summary'] is None and [r['name'] for r in json.loads(ask(url, '/api/reports', cookie=cookie)[2])['reports']] == [name]
    share = lambda **more: ask(url, '/api/share', {'name': name, 'revision': info['revision'], **more}, cookie)[0]
    assert share(mode='full') == 409 and share(mode='summary') == 409 and share(mode='full', confirmed=True, name='../secret.txt') == 409 and share(mode='full', confirmed=True) == 200 and b.shared.endswith('reports/'+name)
    b.ready = lambda: False; assert json.loads(ask(url, '/api/state', cookie=cookie)[2])['env'] == {'code': 'hands', 'waiting': True}
    e.start('power'); assert finish(e, b, clk).state == 'failed' and 'Shizuku' in e.job.error


def test_everything(app):
    """一鍵全自動：讀角色 → 規劃 → 強化 → 體力 → 獎勵 → 高難 → 支線 → 主線。"""
    e, g, b, clk, url, root, main, cat = app; t = time.time(); e.settings['modes'].update(claims=False, events=False, chests=False, currencywars=False); g.free = 2; e.start('all'); job = finish(e, b, clk, g, main)
    print('\n'.join(list(e.log)[-60:])); print(job.state, job.error, job.hints, [(s['name'], s['state']) for s in job.steps]); print('模擬 %.0f 秒，實際 %.0f 秒' % (clk.t-1000, time.time()-t))
    assert job.state == 'done' and all(s['state'] == 'success' for s in job.steps), job.hints
    assert main.over and cat.over and g.got.get('mail') and b.went_home and b.shown == '' and e.plan and (root/'userdata'/'characters.json').exists()
    by = {h.name: h for h in g.heroes}; assert any(x[1] == '升' for x in g.log) and any(x[1] == '打完' for x in g.log) and not any(x[1] == '用燃料' for x in g.log)
    assert not e.stale(); farmed = [x for x in g.log if x[1] == '打完']; print(farmed, e.state.get('spare')); assert sum(x[-1] == '沉浸器' for x in farmed) == 2 and g.free == 0


def test_hero_page_does_not_block_the_rest(app):
    """一鍵全自動，沒有人在旁邊：貨幣戰爭停在選主角的時候，進度存著先離開，後面的日常、支線照樣做完。"""
    import coins as C; e, g, b, clk, url, root, main, cat = app; U.hub(g); U.extras(g); g.helpful = False; g.hubtab = '旅程焦點'; g.events_all = g.events_all[:1]; C.coins(g, 1, left=600, name='星際和平盛典：成名之路', timed=True)
    e.settings['read']['relics'] = False; e.settings['modes'].update({k: k in ('events', 'daily', 'side') for k in e.settings['modes']}); e.start('all'); job = finish(e, b, clk); print('\n'.join(list(e.log)[-45:])); states = {s['name']: s['state'] for s in job.steps}; print(states, job.hints); log = [x[1:] for x in g.log]
    assert job.state == 'done' and set(states.values()) == {'success'} and ('暫離',) in log and ('放棄',) not in log and ('亂按確認',) not in log and cat.over and g.got.get('mail') and any('主角和光環' in h for h in job.hints)


def test_stop_and_stuck(app):
    e, g, b, clk, url, root, main, cat = app
    e.start('moc'); job = finish(e, b, clk); assert job.state == 'failed' and '讀取角色' in job.error
    def halt(dt):                      # 讀到三個人的時候按「停止」。不看秒數：照真手機的速度讀，同樣的秒數讀到的人比較少
        got = root/'userdata'/'census.json'
        if not getattr(g, 'halted', 0) and e.busy() and got.exists() and len(json.loads(got.read_text(encoding='utf-8'))['got'].get('level', ())) >= 3: g.halted = 1; b.stop_now = True
    clk.hooks.append(halt)
    e.start('export'); job = finish(e, b, clk); print('\n'.join(e.log)); assert job.state == 'stopped' and job.error is None
    # 讀到一半停下來：讀到的先存起來排一份，之後還是會重讀
    people = e.roster['characters']; assert 2 <= len(people) <= len(g.heroes) and all(c['unread'] == ['cone', 'trace'] for c in people) and e.plan['half'] and e.stale(), len(people)
    import views; v = views.plan_view(e) if hasattr(views, 'plan_view') else None; print(v and (v['half'], len(v['cards']), v['cards'][0]['gaps'])); assert all('光錐' not in gap for x in e.plan['builds'].values() for gap in [y['text'] for y in x['gaps']])
    g.quests[0][1][0].name = '（空的）'; g.pages.pop('quest'); e.start('main'); job = finish(e, b, clk)
    assert job.state == 'failed' and '任務頁' in job.error and job.report and (root/'reports'/job.report).stat().st_size > 1000; print(job.error, job.report)


def test_read_relics(app):
    """讀取角色：等級、光錐、行跡只走一遍，遺器接著讀每個人；關掉設定就只讀隊伍會用到的。讀到一半頁面被關掉也要讀完。"""
    e, g, b, clk, url, root, main, cat = app; code, head, _ = ask(url, url[url.index('/?'):]); cookie = head['Set-Cookie'].split(';')[0]; t, shut = clk.t, []
    def close(dt):                     # 細讀到一半，頁面被關掉兩次
        if any('接著細讀每個人' in x for x in e.log) and len(shut) < 2 and isinstance(g.scene, H.HeroPage) and g.scene.tab == '遺器' and clk.t > (shut[-1] if shut else t)+40: shut.append(clk.t); g.scene = None
    clk.hooks.append(close); assert e.settings['read'] == {'relics': True, 'quick': True}; e.start('export'); job = finish(e, b, clk); print('\n'.join(e.log)); assert job.state == 'done' and len(shut) == 2, (job.error, shut)
    print('模擬 %.0f 秒' % (clk.t-t)); people = e.roster['characters']; assert len(people) == len(g.heroes) and all(c['relics'] and len(c['relics']['pieces']) == 6 for c in people)
    assert sum('讀角色的等級' in line for line in e.log) == 1
    (root/'userdata'/'characters.json').unlink(); e.roster = None; e.plan = None
    assert ask(url, '/api/settings', {'read': {'relics': False, 'x': 1}}, cookie)[0] == 200 and e.settings['read'] == {'relics': False, 'quick': True}
    t = clk.t; e.start('export'); job = finish(e, b, clk); print('\n'.join(e.log)); assert job.state == 'done', job.error
    first, want = e.roster['characters'], {x['cid'] for x in e.plan['queue'] if x['reason'] != 'later'}; import planner as P
    read = {P.identify(e.guide, c) for c in first if c['relics']}; print('模擬 %.0f 秒' % (clk.t-t), len(first), '名，細讀遺器', len(read), '想要', len(want)); assert len(first) == len(g.heroes) and want <= read and len(read) < len(first)


def test_catch_up(app):
    """讀到一半 App 整個被關掉：重開之後照已經存好的角色重新規劃，畫面才不會還是舊的。"""
    e, g, b, clk, url, root, *_ = app; e.start('export'); finish(e, b, clk); import os, views; full = json.loads((root/'userdata'/'characters.json').read_text(encoding='utf-8'))
    plan = json.loads((root/'userdata'/'plan.json').read_text(encoding='utf-8')); old = dict(full, characters=full['characters'][:1]); e._keep(old); e.replan(); assert len(views.plan_view(e)['cards']) == 1 if hasattr(views, 'plan_view') else True
    (root/'userdata'/'characters.json').write_text(json.dumps(dict(full, done=False, exported_at=None), ensure_ascii=False), encoding='utf-8'); now = time.time(); os.utime(root/'userdata'/'characters.json', (now+30, now+30))
    again = phone_engine.PhoneEngine(root, b, reader=reader); end = time.time()+20
    while time.time() < end and not (again.plan and again.plan.get('half')): time.sleep(.1)
    assert again.plan['half'] and len(again.plan['builds']) == len(plan['builds']) > 1, (len(again.plan['builds']), len(plan['builds']))


def killed(e, b, clk, root, when):
    """App 整個被系統關掉：那一刻手機裡的檔案留著，程式什麼收尾都來不及做。回傳那一刻的資料夾。"""
    copy = Path(tempfile.mkdtemp(prefix='phone-')); shutil.rmtree(copy); done = []
    def hook(dt):
        if not done and when(): done.append(clk.t); shutil.copytree(root, copy); b.stop_now = True
    clk.hooks.append(hook); finish(e, b, clk); assert done, '沒有等到要關掉的時候'; b.ends = [{'at': time.time()*1000+50, 'reason': 4, 'status': 0, 'pss': 1, 'rss': 1, 'about': 'crash'}]; return copy


def wait_for(test, seconds=30):
    end = time.time()+seconds
    while time.time() < end and not test(): time.sleep(.05)
    assert test()


def test_cut_off(app):
    """讀角色讀到一半 App 閃退：系統把它叫回來之後自己接著讀，讀過的不重讀，最後每個人都要齊。"""
    import zipfile; e, g, b, clk, url, root, *_ = app; heroes = lambda en: {c['seen']: c for c in en.roster['characters']}
    e.start('export'); kept = lambda f: json.loads((f/'userdata'/'census.json').read_text(encoding='utf-8'))['got']['cone'] if (f/'userdata'/'census.json').exists() else []; cones = lambda: len(kept(root)) >= 5
    (root/'userdata').mkdir(exist_ok=True); copy = killed(e, b, clk, root, cones); (copy/'userdata'/'crash.txt').write_text('1\neyes\njava.lang.OutOfMemoryError: Failed to allocate\n\tat x', encoding='utf-8')
    going = json.loads((copy/'userdata'/'going.json').read_text(encoding='utf-8')); print(going['task'], [s['state'] for s in going['steps']], going['memory'], len(kept(copy)))
    two = phone_engine.PhoneEngine(copy, b, reader=reader); two.recover(); wait_for(two.busy); t = clk.t; job = finish(two, b, clk); print('\n'.join(two.log)); print('接著跑 %.0f 秒' % (clk.t-t), two.fell)
    lines = list(two.log); at = next(i for i, x in enumerate(lines) if '接著跑' in x); after = lines[at:]; assert job.state == 'done' and two.fell['auto'] and '閃退' in two.fell['why'] and 'OutOfMemory' in two.fell['why'], (job.error, two.fell)
    assert not any('讀角色的等級' in x for x in after) and any('讀角色的光錐，' in x for x in after) and any('讀角色的行跡' in x for x in after)
    for h in g.heroes:
        c = heroes(two)[H.fold(h.name)]; assert (c['level'], c['light_cone']['level'], {s['type']: s['level'] for s in c['skills']}) == (h.level, h.cone[0], dict(zip(h.kinds, h.skills))) and len(c['relics']['pieces']) == 6 and not c.get('unread'), c
    assert not (copy/'userdata'/'going.json').exists() and not (copy/'userdata'/'census.json').exists(); names = zipfile.ZipFile(copy/'reports'/two.fell['report']).namelist(); assert {'going.json', 'exits.json', 'crash.txt', 'diary.txt', 'about.json'} <= set(names), names


def test_cut_off_rules(app):
    """玩家自己關掉的不要自己跑起來，按「接著跑」才跑；連續閃退太多次就停；一鍵全自動做完的步驟不重做。"""
    e, g, b, clk, url, root, *_ = app; e.settings['modes'].update({k: k in ('power', 'daily') for k in e.settings['modes']}); e.start('all'); copy = killed(e, b, clk, root, lambda: any('清體力' == s['name'] and s['state'] == 'running' for s in (e.job.steps if e.job else ()))); going = (copy/'userdata'/'going.json').read_text(encoding='utf-8')
    b.ends = [{**b.ends[0], 'reason': 10}]; two = phone_engine.PhoneEngine(copy, b, reader=reader); two.recover(); time.sleep(2.5); assert not two.busy() and not two.fell['auto'] and '手動' in two.fell['why']
    two.forget(); assert two.fell is None and not (copy/'userdata'/'going.json').exists()
    many = json.loads(going); many['tries'] = 3; b.ends = [{**b.ends[0], 'reason': 3}]; (copy/'userdata'/'going.json').write_text(json.dumps(many), encoding='utf-8'); two.recover(); time.sleep(2.5); assert not two.busy() and '記憶體不夠' in two.fell['why']
    url2, server = phone.open_door(two, root/'web'); code, head, _ = ask(url2, url2[url2.index('/?'):]); cookie = head['Set-Cookie'].split(';')[0]; s = json.loads(ask(url2, '/api/state', cookie=cookie)[2]); assert s['fell']['why'] and s['fell']['report']
    assert ask(url2, '/api/control', {'action': 'again'}, cookie)[0] == 200; assert two.busy(); assert two.fell is None; job = finish(two, b, clk); print('\n'.join(two.log)); print([(s['name'], s['state']) for s in job.steps]); server.shutdown(); server.server_close()
    after = list(two.log)[next(i for i, x in enumerate(two.log) if '接著跑' in x):]; assert job.state == 'done' and all(s['state'] == 'success' for s in job.steps) and not any('讀角色的' in x for x in after) and g.got.get('mail')


def test_tower_weekly(app):
    """高難每週一輪：打過就不重打，隊伍變強才再打；單獨按開始一定會打。"""
    e, g, b, clk, url, root, *_ = app; calls = []
    class Pilot:
        class chores:
            opened = False
            challenge = staticmethod(lambda mode, teams: calls.append((mode, teams)) or 2)
            memory = staticmethod(lambda teams: asked.append(teams))          # 混沌回憶早就解鎖了，不用打「回憶」
    asked = []; cid = next(iter(e.guide['characters'])); e.plan = {'teams': {'moc': [{'members': [cid], 'ready': .7}, {'members': [cid], 'ready': .8}]}, 'ready': {'moc': True, 'pf': False}}
    job = core.Job('all', 'x', ['混沌回憶']); e._tower(job, Pilot, 'moc'); e._tower(job, Pilot, 'moc'); assert len(calls) == 1 and e.state['tower']['moc']['strength'] == .7
    assert len(asked) == 1 and e.state['tower']['memory'] == {'open': True}          # 看過一次就記住，之後不用再問
    e.plan['teams']['moc'][0]['ready'] = .76; e._tower(job, Pilot, 'moc'); assert len(calls) == 2
    e._tower(core.Job('moc', 'x', ['混沌回憶']), Pilot, 'moc'); assert len(calls) == 3
    e.state['tower']['moc']['week'] = '2020-1'; e._tower(job, Pilot, 'moc'); assert len(calls) == 4
    e._tower(job, Pilot, 'pf'); assert len(calls) == 4 and json.loads((root/'userdata'/'state.json').read_text(encoding='utf-8'))['tower']['moc']['strength'] == .76


def test_jade(app, monkeypatch):
    """從介面按「讀清單」「領星瓊」「玩活動」「開寶箱」，帳本和紀錄檔都要對。"""
    import bot.claims; monkeypatch.setattr(bot.claims, 'fetch_codes', lambda: [dict(server='global', expires_at='2099-12-31T23:59:59+08:00', code=c) for c in ('STARRAILGIFT', 'farewell')])
    e, g, b, clk, url, root, main, cat = app; U.hub(g); U.extras(g); N.land(g); g.helpful = False; g.hubtab = '旅程焦點'; g.timed_all = [U.Limited('阿哈覺得你需要', '5天10小時', 20, 2, '星軌專票'), U.Limited('星際和平盛典：成名之路', '5天8小時', 600), U.Limited('無名客的假期', '', 900, part='即將開啟')]
    code, head, _ = ask(url, url[url.index('/?'):]); cookie = head['Set-Cookie'].split(';')[0]; jade = lambda: json.loads(ask(url, '/api/jade', cookie=cookie)[2]); assert jade()['cards'] == [] and jade()['read_at'] == ''
    e.start('peek'); job = finish(e, b, clk); print(job.state, job.error, job.hints); assert job.state == 'done' and job.hints == ['限時活動 2 個：還有 1,500 星瓊、18 張星軌專票，最早的 5 天後結束', '常時傳略 6 個：可以玩的還有 1,250 星瓊，另外 2,440 要先解鎖'] and len(jade()['cards']) == 6 and [(t['title'], t['left'], t['state']) for t in jade()['timed']] == [('星際和平盛典：成名之路', 600, 'open'), ('阿哈覺得你需要', 18, 'open'), ('無名客的假期', 900, 'locked')]
    assert ask(url, '/api/settings', {'jade': {'skip': ['餘暉殘卷'], 'event_minutes': 60, 'chest_minutes': 15}}, cookie)[0] == 200
    for task in ('claims', 'events', 'chests'):
        e.start(task); job = finish(e, b, clk); print('\n'.join(list(e.log)[-70:])); print(task, job.state, job.error, job.hints, job.report); assert job.state == 'done'
    view = jade(); print(json.dumps(view, ensure_ascii=False)[:1500]); log = [x[1:] for x in g.log]; assert [t['title'] for t in view['timed']] == ['阿哈覺得你需要', '無名客的假期'] and not any(x[0] == '開' and x[1] in ('阿哈覺得你需要', '無名客的假期') for x in log)
    assert {c['title'] for c in view['cards']} == {'數字方塊', '不可知域', '餘暉殘卷', '杯中逸事'} and [c['skip'] for c in view['cards'] if c['title'] == '餘暉殘卷'] == [True] and [c['why'] for c in view['cards'] if c['title'] == '數字方塊'] == ['有小遊戲要你玩']
    assert ('領', 'ach') in log and sum(x[0] == '開箱' for x in log) >= 4 and not any(x[0] in ('買禮包', '亂選', '亂點', '商店') for x in log) and not any(x[0] == '開' and x[1] == '餘暉殘卷' for x in log)
    import zipfile; names = zipfile.ZipFile(root/'reports'/job.report).namelist(); assert 'pages/pages.json' in names and 'pages/01.png' in names; print(len(names), (root/'reports'/job.report).stat().st_size)

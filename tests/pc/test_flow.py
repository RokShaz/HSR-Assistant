import json, time, shutil, pytest
from pathlib import Path
import world, samples
import engine as E, m7a, planner as P, views
from ruamel.yaml import YAML


def wait(e, limit=20):
    end = time.time() + limit
    while e.busy() and time.time() < end: time.sleep(.02)
    assert not e.busy(), '沒有結束'
    return e.job


@pytest.fixture
def made(request):
    base, march, root = world.build(**getattr(request, 'param', {}))
    e = E.Engine(root); e.settings['m7a_path'] = str(march); e.sent = []
    def operate(orders, job, say, steps):
        e.sent.append(orders); say('操作員：' + '、'.join(o['kind'] for o in orders))
        for st in steps: st['state'] = 'success'
    e.operator.run = operate
    yield e, march
    shutil.rmtree(base)


def cfg(march): return YAML().load((march / 'userdata' / 'config.yaml').read_text(encoding='utf-8'))


def test_full_run(made):
    e, march = made
    e.update({'trailblazer': 'stelle'})
    example = (march / 'assets/config/config.example.yaml').read_text(encoding='utf-8')
    e.start('all'); job = wait(e)
    assert job.state == 'done', job.error
    assert [s['state'] for s in job.steps] == ['success'] * 11 and [o['kind'] for o in e.sent[0]] == ['grow', 'claims', 'events', 'chests', 'side', 'main'] and e.sent[0][2]['settings']['jade']['event_minutes'] == 120
    grow = e.sent[0][0]; assert len(e.sent) == 1 and grow['queue'] and all(names and label for names, label in grow['queue']) and grow['settings']['grow']['enhance'] is False
    assert e.stale(e.march), '強化過之後要重新讀角色'
    c = cfg(march)
    names, drops = json.loads((march / 'assets/config/instance_names.json').read_text()), None
    assert c['forgottenhall_enable'] and c['purefiction_enable'] and c['apocalyptic_enable']
    for prefix in ('forgottenhall', 'purefiction', 'apocalyptic'):
        seen = []
        for team in (c[f'{prefix}_team1'], c[f'{prefix}_team2']):
            assert len(team) == 4 and sum(n == -1 for _, n in team) == 1
            for key, n in team:
                assert (march / f'assets/images/share/character/{key}.png').exists(), key
                assert n in (-1, 0, 1); seen.append(key)
        assert len(set(seen)) == 8
    assert c['instance_type'] == '侵蚀隧洞'
    for kind, name in c['instance_names'].items(): assert name in names[kind]
    for kind, name, runs in c['power_plan']: assert name in names[kind] and isinstance(runs, int) and runs > 0
    # 其他設定與註解保留
    before = YAML().load(example)
    changed = {k for k in before if before[k] != c[k]}
    assert changed <= set(m7a.settings_for(e.plan, e.march, e.guide, e.settings)[0]) | {'power_plan'}, changed
    text = (march / 'userdata/config.yaml').read_text(encoding='utf-8')
    assert text.count('#') > example.count('#') * .95 and set(before) == set(c)


def test_ledger_and_upgrade(made):
    e, march = made
    e.start('all'); wait(e)
    first = e.plan['farm']['plan'][0]; cid = first['for'][0]['cid']
    e.start('plan'); wait(e)
    again = next(i for i in e.plan['farm']['plan'] if i['domain'] == first['domain'])
    assert again['runs'] == first['runs'] - 5, '刷掉的次數沒有扣掉'
    data = json.loads((march / 'userdata/exports/characters.json').read_text())
    hero = next(h for h in data['characters'] if P.identify(e.guide, h) == cid); hero['level'], hero['max_level'] = 80, 80
    (march / 'userdata/exports/characters.json').write_text(json.dumps(data, ensure_ascii=False))
    e.start('plan'); wait(e)
    assert all(i['domain'] != first['domain'] or all(f['cid'] != cid for f in i['for']) for i in e.plan['farm']['plan']), '升級後還在刷突破素材'


def test_backup_restore(made):
    e, march = made; path = march / 'userdata/config.yaml'
    original, text = cfg(march), path.read_text(encoding='utf-8')
    with pytest.raises(E.Problem): e.restore()
    e.start('all'); wait(e); assert cfg(march) != original
    e.start('plan'); wait(e)
    keep = path.read_bytes(); e.start('plan'); wait(e); assert path.read_bytes() == keep, '沒有變更時不該重寫'
    # 玩家後來自己在三月七改的設定，還原時要留著
    other = path.read_text(encoding='utf-8').replace('log_retention_days: ', 'log_retention_days: 9 #', 1); path.write_text(other, encoding='utf-8')
    e.restore(); after = cfg(march)
    assert after['log_retention_days'] == 9
    assert {k for k in original if original[k] != after[k]} <= {'log_retention_days'} and list(after) == list(original)
    assert path.read_text(encoding='utf-8').count('#') >= text.count('#') * .95
    with pytest.raises(E.Problem): e.restore()


@pytest.mark.parametrize('made,word', [({'consent': False}, '免責聲明'), ({'game': False}, '找不到遊戲')], indirect=['made'])
def test_blockers(made, word):
    e, march = made
    e.start('all'); job = wait(e)
    assert job.state == 'failed' and word in job.error and not (march / 'userdata/exports/characters.json').exists()


@pytest.mark.parametrize('made', [{'fail': 'forgottenhall'}], indirect=True)
def test_failure_is_reported(made):
    e, march = made; e.update({'modes': dict.fromkeys(('main', 'side', 'grow', 'claims', 'events', 'chests'), False)})
    e.start('all'); job = wait(e)
    assert job.state == 'failed' and '角色列表未找到' in job.error and job.shot
    v = views.job_view(e)
    assert [s for s in v['progress']['steps'] if s['state'] == 'failed'] == [{'name': '混沌回憶', 'state': 'failed'}]


@pytest.mark.parametrize('made', [{'ticks': 400, 'tick': .02}], indirect=True)
def test_stop(made):
    e, march = made
    e.start('daily'); time.sleep(.8)
    with pytest.raises(E.Problem): e.start('power')
    e.control('stop'); job = wait(e)
    assert job.state == 'stopped' and job.error is None
    with pytest.raises(E.Problem): e.control('stop')


def test_trailblazer_question(made):
    e, march = made
    e.start('all', ); wait(e)
    used = any(c.startswith('80') for p in e.plan['teams'].values() for t in p for c in t['members'])
    if used: assert any('開拓者' in h for h in e.job.hints)


@pytest.mark.parametrize('made', [{'account': '新手'}], indirect=True)
def test_new_account_single(made):
    e, march = made
    e.start('forgottenhall'); job = wait(e)
    assert job.state == 'failed' and '角色資料' in job.error      # 還沒讀過角色
    e.start('export'); wait(e)
    e.start('forgottenhall'); job = wait(e)
    assert job.state == 'failed' and '穹還是星' in job.error     # 隊伍有開拓者但沒說是誰
    e.update({'trailblazer': 'caelus'}); e.start('forgottenhall'); job = wait(e)
    assert job.state == 'done', job.error
    assert any(k.startswith('Caelum') for t in (1, 2) for k, _ in cfg(march)[f'forgottenhall_team{t}'])


def test_own_tasks(made):
    """主線、支線、強化可以單獨跑；強化要先有養成順序。"""
    e, march = made
    e.start('grow'); job = wait(e); assert job.state == 'failed' and '讀取角色' in job.error and not e.sent
    for task in ('main', 'side', 'peek', 'claims', 'events', 'chests'):
        e.start(task); job = wait(e); assert job.state == 'done' and e.sent[-1][0]['kind'] == task and [s['state'] for s in job.steps] == ['success'] * 2
    e.start('export'); wait(e); e.start('grow'); job = wait(e); assert job.state == 'done' and e.sent[-1][0]['queue']
    team = len(e.sent[-1][0]['queue']); e.update({'grow': {'scope': 'all'}}); assert len(e.growth()) > team


def test_all_goes_on_after_trouble(made):
    """三月七有一項沒過，強化和主線照樣跑，最後會說明。"""
    e, march = made; world.control(march, fail='forgottenhall')
    e.start('all'); job = wait(e)
    assert job.state == 'done' and e.sent and job.steps[4]['state'] == 'failed' and any('角色列表未找到' in h for h in job.hints), (job.state, job.error, job.hints)
    v = views.job_view(e); assert v['inner'] == 4 and {'name': '混沌回憶', 'state': 'failed'} in v['progress']['steps']


def test_toggle_own(made):
    e, march = made; e.update({'modes': dict.fromkeys(('main', 'side', 'grow', 'claims', 'events', 'chests'), False)})
    e.start('all'); job = wait(e); assert job.state == 'done' and len(job.steps) == 5 and not e.sent


def test_ai_settings(made):
    e, march = made
    e.update({'ai': {'on': True, 'key': ' sk-secret ', 'model': '', 'url': ''}}); s = views.snapshot(e, True, None)
    assert e.settings['ai']['key'] == 'sk-secret' and e.settings['ai']['model'] == 'claude-haiku-5-5' and 'sk-secret' not in json.dumps(s) and s['settings']['ai']['has_key']
    with pytest.raises(E.Problem): e.update({'ai': {'url': 'http://example.com/v1'}})
    e.update({'ai': {'url': 'http://192.168.1.5:11434/v1'}}); e.update({'ai': {'on': False}}); assert e.settings['ai']['key'] == 'sk-secret'
    e.update({'ai': {'key': ''}}); assert not views.snapshot(e, True, None)['settings']['ai']['has_key']


def test_target_mode_and_toggles(made):
    e, march = made
    e.update({'farm': 'target', 'modes': {'divergent': False, 'as': False, 'nonsense': True}, 'schedule': '25:99', 'export_days': 999})
    e.start('all'); wait(e); c = cfg(march)
    assert c['build_target_enable'] and list(c['power_plan']) == [] and not c['weekly_divergent_enable'] and not c['apocalyptic_enable'] and c['forgottenhall_enable']
    assert e.settings['schedule'] is None and e.settings['export_days'] == 7 and 'nonsense' not in e.settings['modes']


def test_pinned_banned(made):
    e, march = made
    e.start('all'); wait(e)
    carry = e.plan['teams']['moc'][0]['carry']; e.update({'banned': [carry]})
    assert all(carry not in t['members'] for p in e.plan['teams'].values() for t in p)
    e.update({'banned': [], 'pinned': ['1204']}); assert e.plan['queue'][0]['cid'] == '1204'


def test_view_is_serializable(made):
    e, march = made
    e.start('all'); wait(e); v = views.plan_view(e); json.dumps(v, ensure_ascii=False)
    assert all(c['sets'] and c['subs'] for c in v['cards']) and v['farm']['rest'] and len(v['modes']) == 3
    json.dumps(views.snapshot(e, True, {'on': False, 'links': []}), ensure_ascii=False)

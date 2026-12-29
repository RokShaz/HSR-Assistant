"""手機連線入口與安裝程式的安全測試。三月七是自己寫的替身，安裝用的是假的壓縮檔。"""
import hashlib, http.client, io, json, shutil, zipfile
from pathlib import Path
import pytest
import world
import engine as E, m7a, server as S


@pytest.fixture
def up():
    base, march, root = world.build('中期', export_now=True)
    e = E.Engine(root); e.settings['m7a_path'] = str(march); e.connect()
    ph = S.Phone(e); local = S._serve(e, ph, '127.0.0.1', S.LOCAL_PORT); ph.sync()
    assert ph.server is None, '沒按「用手機開」之前不該開放連線'
    assert ask(S.LOCAL_PORT, '/api/settings', 'POST', {'phone': True}, X_HSR='1')[0] == 200
    assert ph.server is not None, ph.error
    yield e, ph, march
    local.shutdown(); local.server_close()
    if ph.server: ph.server.shutdown(); ph.server.server_close()
    shutil.rmtree(base)


def ask(port, path, method='GET', body=None, **headers):
    c = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
    h = {k.replace('_', '-'): v for k, v in headers.items()}
    c.request(method, path, None if body is None else json.dumps(body), h)
    r = c.getresponse(); data = r.read(); out = (r.status, dict(r.getheaders()), data); c.close(); return out


def phone(e, path, method='GET', body=None, **h):
    return ask(S.PHONE_PORT, path, method, body, Cookie=f"hsr={e.state['token']}", **h)


def test_key_needed(up):
    e, ph, _ = up
    for path in ('/', '/api/state', '/api/plan', '/api/shot', '/avatar/1001', '/icon.svg', '/?k=', '/?k=wrong', '/api/state?k=wrong'):
        assert ask(S.PHONE_PORT, path)[0] == 403, path
    assert ask(S.PHONE_PORT, '/api/state', Cookie='hsr=wrong')[0] == 403
    assert ask(S.PHONE_PORT, '/api/start', 'POST', {'task': 'all'}, X_HSR='1')[0] == 403
    assert e.job is None


def test_key_to_cookie(up):
    e, ph, _ = up
    code, head, _ = ask(S.PHONE_PORT, f"/?k={e.state['token']}")
    assert code == 303 and head['Location'] == '/' and 'HttpOnly' in head['Set-Cookie'] and 'SameSite=Lax' in head['Set-Cookie']
    assert ask(S.PHONE_PORT, '/', Cookie=head['Set-Cookie'].split(';')[0])[0] == 200
    old = e.state['token']; e.new_token()
    assert ask(S.PHONE_PORT, '/api/state', Cookie=f'hsr={old}')[0] == 403
    assert phone(e, '/api/state')[0] == 200


def test_local_host_check(up):
    e, ph, _ = up
    assert ask(S.LOCAL_PORT, '/api/state')[0] == 200
    assert ask(S.LOCAL_PORT, '/api/state', Host='evil.example')[0] == 403
    assert ask(S.PHONE_PORT, '/api/state', Host='127.0.0.1:8720')[0] in (200, 403)


def test_post_checks(up):
    e, ph, _ = up
    body = {'export_days': 9}
    assert ask(S.LOCAL_PORT, '/api/settings', 'POST', body)[0] == 403
    assert ask(S.LOCAL_PORT, '/api/settings', 'POST', body, X_HSR='1', Origin='http://evil.example')[0] == 403
    assert ask(S.LOCAL_PORT, '/api/settings', 'OPTIONS')[0] == 501
    assert e.settings['export_days'] == 7
    assert ask(S.LOCAL_PORT, '/api/settings', 'POST', body, X_HSR='1', Origin='http://127.0.0.1:8720')[0] == 200
    assert e.settings['export_days'] == 9
    assert phone(e, '/api/settings', 'POST', {'x': 'a' * 70000}, X_HSR='1')[0] == 403
    assert phone(e, '/api/settings', 'POST', [1], X_HSR='1')[0] == 400


def test_phone_cannot_do_local_things(up):
    e, ph, march = up
    for path, body in (('/api/open', {}), ('/api/newkey', {}), ('/api/start', {'task': 'install'})):
        assert phone(e, path, 'POST', body, X_HSR='1')[0] == 409, path
    assert phone(e, '/api/qr.svg')[0] == 404 and ask(S.LOCAL_PORT, '/api/qr.svg?n=x')[0] == 404
    before = e.settings['m7a_path']
    assert phone(e, '/api/settings', 'POST', {'m7a_path': '/tmp/evil', 'phone': False, 'export_days': 5}, X_HSR='1')[0] == 200
    assert e.settings['m7a_path'] == before and e.settings['phone'] is True and e.settings['export_days'] == 5
    state = json.loads(phone(e, '/api/state')[2])
    assert state['local'] is False and state['phone'] is None and 'm7a_path' not in state['settings'] and 'folder' not in state['env']
    assert e.state['token'] not in json.dumps(state)


def test_phone_switch(up):
    e, ph, _ = up
    assert ask(S.LOCAL_PORT, '/api/settings', 'POST', {'phone': False}, X_HSR='1')[0] == 200
    with pytest.raises(OSError): phone(e, '/api/state')
    assert ask(S.LOCAL_PORT, '/api/settings', 'POST', {'phone': True}, X_HSR='1')[0] == 200
    assert phone(e, '/api/state')[0] == 200


def test_errors_are_answers(up):
    e, ph, march = up
    e.plan = {'teams': 'broken'}
    code, _, data = ask(S.LOCAL_PORT, '/api/plan'); assert code == 500 and '程式出錯' in json.loads(data)['error']


def test_paths(up):
    e, ph, march = up
    for path in ('/avatar/../../config.yaml', '/avatar/..%2f..%2fconfig', '/../data/guide.json', '/app/server.py', '/userdata/state.json', '//etc/passwd'):
        assert phone(e, path)[0] == 404, path
    job = e.job = E.Job('plan', 'x', ['x']); job.state = 'failed'
    outside = march.parent / 'secret.png'; outside.write_bytes(b'x')
    for shot in (str(outside), '../secret.png', str(march / 'userdata' / 'config.yaml'), '/etc/passwd'):
        job.shot = shot; assert phone(e, '/api/shot')[0] == 404, shot
    good = march / 'userdata' / 'logs' / 'a.png'; good.write_bytes(b'img'); job.shot = str(good)
    assert phone(e, '/api/shot')[2] == b'img'


# ---- 安裝：全部用假的壓縮檔，不連網、不執行任何東西 ----

def archive(extra=()):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        z.writestr('M7A/March7th Launcher.exe', 'dummy'); z.writestr('M7A/m7a.exe', 'dummy')
        z.writestr('M7A/assets/config/config.example.yaml', 'a: 1\n')
        for name in extra: z.writestr(name, 'bad')
    return out.getvalue()


def opener(data, digest=None, **more):
    digest = digest if digest is not None else 'sha256:' + hashlib.sha256(data).hexdigest()
    release = {'tag_name': 'vTest', 'assets': [{'name': 'March7thAssistant_full.zip', 'digest': digest, 'size': len(data), 'browser_download_url': 'https://example.invalid/full.zip'}], **more}
    return lambda request, timeout=0: io.BytesIO(json.dumps(release).encode() if 'api.github.com' in request.full_url else data)


def test_install_ok(tmp_path):
    target = tmp_path / 'Games' / 'M7A'
    assert m7a.install(target, lambda t: None, opener(archive())) == target
    assert (target / 'm7a.exe').is_file() and [p.name for p in target.parent.iterdir()] == ['M7A']


@pytest.mark.parametrize('bad', [
    lambda: opener(archive(), 'sha256:' + '0' * 64), lambda: opener(archive(), ''),
    lambda: opener(archive(('../../escaped.txt',))), lambda: opener(archive(), prerelease=True),
    lambda: opener(archive(('Other/March7th Launcher.exe', 'Other/assets/config/config.example.yaml')))])
def test_install_refuses(tmp_path, bad):
    target = tmp_path / 'Games' / 'M7A'
    with pytest.raises(m7a.Problem): m7a.install(target, lambda t: None, bad())
    assert not target.exists() and not list(tmp_path.rglob('escaped.txt'))


def test_install_keeps_existing(tmp_path):
    (tmp_path / 'M7A').mkdir(); (tmp_path / 'M7A' / 'mine.txt').write_text('keep')
    with pytest.raises(m7a.Problem): m7a.install(tmp_path / 'M7A', lambda t: None, opener(archive()))
    assert (tmp_path / 'M7A' / 'mine.txt').read_text() == 'keep'

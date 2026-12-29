"""操作員連線：用一個假的操作員程式，走真的另外開程式、檔案互通訊息。"""
import json, sys, time, threading
from pathlib import Path
import pytest, world
import core, operator_link as O

FAKE = '''
import json, os, sys, time
from pathlib import Path
d = Path(sys.argv[1]); mode = sys.argv[2]; sheet = json.loads((d/'orders.json').read_text()); st = dict(id=sheet['id'], state='running', index=0, note='', waiting='', log=[], steps=['waiting']*len(sheet['orders']), hints=[], beat=time.time())
def put(**k): st.update(k, beat=time.time()); t = d/'s.tmp'; t.write_text(json.dumps(st)); os.replace(t, d/'status.json')
def told():
    try: c = json.loads((d/'control.json').read_text()); return c['action'] if c['id'] == sheet['id'] else None
    except Exception: return None
put()
if mode == 'die': time.sleep(.3); sys.exit(1)
for i, o in enumerate(sheet['orders']):
    st['steps'][i] = 'running'; st['log'].append([i+1, '開始'+o['kind']]); put(index=i, note='做'+o['kind']); time.sleep(.6)
    if mode == 'wait' and i == 0:
        put(waiting='請解機關')
        while told() != 'resume': time.sleep(.05)
        put(waiting='')
    while mode == 'slow' and told() != 'stop': put(); time.sleep(.05)
    if mode == 'slow': put(state='stopped'); sys.exit()
    st['steps'][i] = 'failed' if mode == 'half' and i == 0 else 'success'; put()
put(state='failed' if mode == 'bad' else 'done', error='走不到' if mode == 'bad' else None, hints=['強化沒做完'] if mode == 'half' else [], report='r.zip' if mode == 'half' else None)
'''


def go(tmp_path, mode, during=None):
    (tmp_path/'fake.py').write_text(FAKE); op = O.Operator(tmp_path); op.command = lambda: [sys.executable, '-I', str(tmp_path/'fake.py'), str(op.folder), mode]
    job = core.Job('all', 'x', ['a', '強化角色', '主線']); said, out = [], {}
    def run():
        try: op.run([{'kind': 'grow'}, {'kind': 'main'}], job, said.append, job.steps[1:])
        except core.Problem as e: out['error'] = str(e)
    t = threading.Thread(target=run); t.start()
    if during: during(op, job)
    t.join(30); assert not t.is_alive() and not op.running; return job, said, out


def test_done(tmp_path):
    job, said, out = go(tmp_path, 'ok'); assert said == ['開始grow', '開始main'] and not out and [s['state'] for s in job.steps] == ['success'] * 3


def test_half(tmp_path):
    job, said, out = go(tmp_path, 'half'); assert not out and [s['state'] for s in job.steps[1:]] == ['failed', 'success'] and job.hints == ['強化沒做完'] and job.report == 'r.zip'


def test_wait_and_resume(tmp_path):
    def during(op, job):
        end = time.time()+10
        while not job.waiting and time.time() < end: time.sleep(.05)
        assert job.waiting == '請解機關'; op.control('resume')
    job, said, out = go(tmp_path, 'wait', during); assert not out and not job.waiting


def test_stop(tmp_path):
    def during(op, job): time.sleep(1.2); job.stopping = True; op.control('stop')
    job, said, out = go(tmp_path, 'slow', during); assert out['error'] == '已停止'


@pytest.mark.parametrize('mode,word', [('die', '突然關掉'), ('bad', '走不到')])
def test_trouble(tmp_path, mode, word): assert word in go(tmp_path, mode)[2]['error']

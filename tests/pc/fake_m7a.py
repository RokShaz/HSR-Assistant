#!/usr/bin/env python3
"""假的三月七：照它公開文件寫的介面回應，用來測試調度台的流程（不含任何真的遊戲操作）。"""
import json, os, secrets, sys, time
from datetime import datetime
from pathlib import Path
HERE = Path(__file__).resolve().parent
DATA = HERE / 'userdata'; RUNS = DATA / 'logs' / 'runs'; RUNS.mkdir(parents=True, exist_ok=True)
CTRL = json.loads((HERE / 'fake.json').read_text())
args = sys.argv[1:]
say = lambda t: (sys.stdout.write(t + '\n'), sys.stdout.flush())
active = RUNS / 'active.json'
if '--status' in args:
    say('正在读取…')
    print(json.dumps({'schema': 1, 'version': 'v2026.12.12', 'install_dir': str(HERE), 'elevation': CTRL.get('elevation', 'uac'), 'data_dir': str(DATA),
        'characters_file': str(DATA / 'exports' / 'characters.json'), 'config_file': str(DATA / 'config.yaml'), 'first_run_completed': CTRL.get('consent', True),
        'cloud_game_enable': False, 'game_path': 'x', 'game_path_exists': CTRL.get('game', True), 'gui_running': False,
        'active_run': json.loads(active.read_text()) if active.exists() else None, 'recent_runs': [], 'runs_dir': str(RUNS), 'logs_dir': str(DATA / 'logs')}, ensure_ascii=True, indent=2))
    sys.exit(0)
if '--control' in args:
    (RUNS / 'stop').write_text('1'); say('任务已收到停止指令'); sys.exit(0)
task = args[0]; assert args[1:] == ['--after-finish', 'None'], args
rid = f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"
say(f'[m7a] 运行任务需要管理员权限，请在 UAC 弹窗中选择「是」。运行编号 {rid}')
plan = {'main': ['redemption', 'activity', 'echo', 'power', 'weekly_currencywars', 'weekly_divergent', 'forgottenhall', 'purefiction', 'apocalyptic', 'reward', 'daily']}.get(task, [task])
rec = {'run_id': rid, 'task': task, 'status': 'running', 'plan': plan, 'steps': [], 'current_step': None}
out = RUNS / f'{rid}.json'
def save(): tmp = out.with_suffix('.tmp'); tmp.write_text(json.dumps(rec)); os.replace(tmp, out)
save(); active.write_text(json.dumps({'run_id': rid, 'task': task})); (RUNS / 'stop').unlink(missing_ok=True)
code = 0
try:
    for step in plan:
        rec['current_step'] = step; rec['steps'].append({'id': step, 'status': 'running'})
        rec['detail'] = {'msgid': '第 {level} 层', 'args': {'level': 12}} if step == 'forgottenhall' else None
        save(); say(f'INFO | 准备{step}，开始挑战')
        for _ in range(int(CTRL.get('ticks', 1))):
            time.sleep(CTRL.get('tick', .02))
            if (RUNS / 'stop').exists(): code = 6; break
        if code: rec['steps'][-1]['status'] = 'interrupted'; break
        if step == CTRL.get('fail'):
            shot = DATA / 'logs' / 'shot.png'; shot.write_bytes(b'\x89PNG\r\n\x1a\nfake')
            rec['steps'][-1]['status'] = 'failed'; rec['error'] = '角色列表未找到：DanHeng'; rec['screenshot'] = str(shot); code = 1
        else: rec['steps'][-1]['status'] = 'success'
        rec['current_step'] = None; save()
    if task == 'character_export' and not code:
        (DATA / 'exports').mkdir(exist_ok=True)
        data = json.loads((HERE / 'next_export.json').read_text()); data['exported_at'] = datetime.now().astimezone().isoformat(timespec='seconds')
        (DATA / 'exports' / 'characters.json').write_text(json.dumps(data, ensure_ascii=False))
    if task in ('main', 'power') and not code:   # 照文件：刷完的體力計劃會從設定移除
        sys.path.insert(0, os.environ.get('HSR_VENDOR', '')); from ruamel.yaml import YAML
        y = YAML(); cfg = y.load((DATA / 'config.yaml').read_text()); row = cfg['power_plan'][:1]
        if row: row[0][2] -= CTRL.get('consume', 5); cfg['power_plan'] = [r for r in cfg['power_plan'] if r[2] > 0]
        with open(DATA / 'config.yaml', 'w') as f: y.dump(cfg, f)
finally:
    rec['status'] = 'done'; rec['exit_code'] = code; save(); active.unlink(missing_ok=True)
say('运行结束'); sys.exit(code)

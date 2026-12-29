"""建一個暫存的假環境：假三月七＋調度台資料夾。"""
import json, os, shutil, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; APP = ROOT / 'app'
VENDOR = Path(os.environ.get('M7A_ASSETS') or ROOT.parent / 'March7thAssistant' / 'assets')      # 三月七小助手原始碼裡的 assets（只讀設定範本和名稱表）
os.environ.setdefault('HSR_VENDOR', str(APP / 'vendor'))
sys.path[:0] = [str(APP), str(APP / 'vendor'), str(Path(__file__).parent)]
import samples


def build(account='中期', export_now=False, **control):
    base = Path(tempfile.mkdtemp(prefix='hsr-')); march = base / 'March7thAssistant'; root = base / 'tool'
    (march / 'assets' / 'config').mkdir(parents=True); (march / 'userdata' / 'exports').mkdir(parents=True)
    for name in ('instance_names.json', 'instance_drops.json', 'character_names.json', 'config.example.yaml'):
        shutil.copy(VENDOR / 'config' / name, march / 'assets' / 'config' / name)
    shutil.copy(VENDOR / 'config' / 'config.example.yaml', march / 'userdata' / 'config.yaml')
    avatars = march / 'assets' / 'images' / 'share' / 'character'; avatars.mkdir(parents=True)
    for f in (VENDOR / 'images' / 'share' / 'character').glob('*.png'): (avatars / f.name).write_bytes(b'')
    shutil.copy(Path(__file__).parent / 'fake_m7a.py', march / 'm7a.exe'); os.chmod(march / 'm7a.exe', 0o755)
    (march / 'fake.json').write_text(json.dumps(control))
    data = samples.ACCOUNTS[account]()
    (march / 'next_export.json').write_text(json.dumps(data, ensure_ascii=False))
    if export_now: (march / 'userdata' / 'exports' / 'characters.json').write_text(json.dumps(data, ensure_ascii=False))
    (root / 'data').mkdir(parents=True); shutil.copy(ROOT / 'data' / 'guide.json', root / 'data' / 'guide.json')
    return base, march, root


def control(march, **values):
    path = march / 'fake.json'; data = json.loads(path.read_text()); data.update(values); path.write_text(json.dumps(data))

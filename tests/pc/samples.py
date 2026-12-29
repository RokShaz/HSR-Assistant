"""造出和三月七「角色面板匯出」同格式的假帳號，用來測試規劃結果。"""
import json, random, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / 'app'))
import planner as P

GUIDE = json.load(open(ROOT / 'data' / 'guide.json', encoding='utf-8'))
C = GUIDE['characters']
BY_TW = {c['tw']: cid for cid, c in C.items()}
SKILLS = ['普攻', '战技', '终结技', '天赋']


def relic(guide_char, slot, set_cn, level, good, rng, right_main=True):
    accepted = guide_char['main'].get(P.SLOT_MAIN.get(slot), [])
    if slot == '头部': main = ('hp', False, 705)
    elif slot == '手部': main = ('atk', False, 352)
    else:
        stat = accepted[0] if accepted and right_main else 'DEF%'
        key, pct = P.STAT_KEY[stat]; main = (key, pct, 43.2)
    subs = [s for s, w in guide_char['subs'] if w >= .5] or ['SPD']
    junk = [s for s in P.ROLL if s not in subs]
    chosen = (subs * 2)[:4] if good > .8 else (subs[:2] + rng.sample(junk, 2) if good > .4 else subs[:1] + rng.sample(junk, 3))
    chosen = list(dict.fromkeys(chosen))
    while len(chosen) < 4: chosen.append(rng.choice([j for j in junk if j not in chosen]))
    out = []
    for i, s in enumerate(chosen):
        key, pct = P.STAT_KEY[s]
        rolls = (3 if i == 0 else 2) if good > .6 else 1.4
        out.append({'stat': key, 'value': round(P.ROLL[s] * rolls * .9, 1) if pct else int(P.ROLL[s] * rolls * .9), 'percent': pct})
    return {'slot': slot, 'level': level, 'set': set_cn, 'main_stat': {'stat': main[0], 'value': main[2], 'percent': main[1]}, 'sub_stats': out}


def hero(tw, level=80, trace=8, quality=.7, cone=80, seed=0, eidolon=0, own_cone=True, sets=True):
    cid = BY_TW[tw]; c = C[cid]; rng = random.Random(f'{tw}{seed}')
    outer, planar = P.relic_sets(GUIDE, cid)
    cn = lambda i: GUIDE['relics'][i]['cn']
    combo = outer[0] if sets else ['101', '102']
    orna = planar[0] if sets else '301'
    pieces = []
    if quality > 0:
        for i, slot in enumerate(P.OUTER): pieces.append(relic(c, slot, cn(combo[i % 2]), 15 if quality >= .5 else 9, quality, rng, quality >= .3))
        for slot in P.PLANAR: pieces.append(relic(c, slot, cn(orna), 15 if quality >= .5 else 9, quality, rng, quality >= .3))
    skills = [{'type': s, 'level': min(trace, 6) if s == '普攻' else trace, 'max_level': 6 if s == '普攻' else 10} for s in SKILLS]
    if c['path'] == '记忆': skills += [{'type': s, 'level': min(trace, 6), 'max_level': 6} for s in ('忆灵技', '忆灵天赋')]
    if c['path'] == '欢愉': skills += [{'type': '欢愉技', 'level': trace, 'max_level': 10}]
    lc = GUIDE['cones'][c['cones'][0]] if own_cone and c['cones'] else next(v for v in GUIDE['cones'].values() if v['path'] == c['path'] and v['rarity'] == 4)
    mx = next(m for m in (20, 30, 40, 50, 60, 70, 80) if level <= m)
    name = '阿旅' if cid.startswith('80') else c['cn'].replace('•', '·')
    return {'name': name, 'is_trailblazer': cid.startswith('80'), 'path_switchable': cid.startswith('80') or cid in ('1001', '1224'),
            'path': c['path'], 'element': c['element'], 'level': level, 'max_level': mx, 'eidolon': eidolon,
            'stats': {'base': {}, 'advanced': {}, 'damage': {}, 'other': {}},
            'light_cone': {'name': lc['cn'], 'path': lc['path'], 'level': cone, 'max_level': 80, 'superimposition': 1, 'stats': {}} if cone else None,
            'skills': skills, 'relics': {'sets': [], 'pieces': pieces}, 'warnings': []}


def export(heroes, complete=True):
    return {'schema_version': 1, 'exported_at': '2026-12-16T17:40:00+08:00', 'complete': complete, 'characters': heroes, 'failed': []}


def new_account():
    h = lambda n, **k: hero(n, **{**dict(level=60, trace=5, quality=.35, cone=60, own_cone=False), **k})
    return export([h('開拓者（同諧）'), h('三月七（存護）', level=50, quality=.2), h('丹恆', level=50), h('艾絲妲', level=50), h('娜塔莎', level=50, quality=.2),
                   h('希露瓦'), h('虎克', level=40, trace=3, quality=0), h('佩拉', level=40, trace=3, quality=0), h('黑塔'), h('停雲', level=50),
                   h('加拉赫', level=60), h('姬子', level=70, trace=6), h('阿蘭', level=20, trace=1, quality=0, cone=20)])


def mid_account():
    h = lambda n, **k: hero(n, **{**dict(level=80, trace=8, quality=.6), **k})
    return export([h('開拓者（記憶）', trace=6), h('黃泉', trace=10, quality=.9), h('椒丘'), h('佩拉', own_cone=False), h('砂金'), h('流螢', quality=.8), h('阮•梅'),
                   h('加拉赫', own_cone=False, quality=.5), h('知更鳥', trace=7), h('停雲', own_cone=False, level=70, quality=.4), h('藿藿', quality=.4), h('飛霄', quality=.7), h('三月七（巡獵）', quality=.5),
                   h('緹寶', level=70, trace=6, quality=.4), h('風堇', level=60, trace=4, quality=.2), h('星期日', level=80), h('景元', level=60, trace=4, quality=.3), h('銀狼'), h('布洛妮婭', level=60, trace=4, quality=.3),
                   h('忘歸人', level=60, trace=3, quality=.3), h('大黑塔', level=1, trace=1, quality=0, cone=0), h('姬子', level=60, quality=.3), h('克拉拉', level=40, trace=2, quality=0)])


def whale_account():
    out = []
    for i, (cid, c) in enumerate(C.items()):
        if not c['live'] or (cid.startswith('80') and cid != '8007') or cid == '1001': continue
        q = .9 if c['rarity'] == 5 and int(cid[:2]) >= 13 else .5 if c['rarity'] == 5 else .3
        out.append(hero(c['tw'], level=80 if q > .4 else 60, trace=10 if q > .8 else 6, quality=q))
    return export(out)


ACCOUNTS = {'新手': new_account, '中期': mid_account, '全角色': whale_account}
if __name__ == '__main__':
    for n, f in ACCOUNTS.items(): json.dump(f(), open(Path(__file__).with_name(f'{n}.json'), 'w'), ensure_ascii=False, indent=1)

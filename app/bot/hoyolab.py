"""繁中官方戰績頁的可見資料。只接受白名單欄位，不處理登入資訊。"""
from datetime import datetime, timezone, timedelta
import re

import planner as P
from core import Problem, load_json, save_json

SLOTS = list(P.SLOT_TW.values())
NAMES = {v: k for k, v in P.SLOT_TW.items()}
STATS = {v: P.STAT_KEY[k] for k, v in P.STAT_TW.items() if k in P.STAT_KEY}
STATS.update({v.replace("傷害", "屬性傷害提高"): P.STAT_KEY[k]
              for k, v in P.STAT_TW.items() if k.endswith(" DMG Boost")})
STATS["治療量加成"] = ("outgoing_healing", True)


def number(text, top, low=0):
    if not re.fullmatch(r"[0-9]{1,6}", str(text)) or not low <= int(text) <= top:
        raise ValueError
    return int(text)


def stat(name, value):
    if name not in STATS or not re.fullmatch(r"\d{1,5}(?:\.\d{1,3})?%?", value):
        raise ValueError
    return dict(stat=STATS[name][0], percent=value.endswith("%"), value=float(value.rstrip("%")))


def pieces(panel):
    if "遺器屬性" not in panel and "暫未裝備遺器" not in panel:
        return None
    if not any(s in panel for s in SLOTS):
        return {"pieces": []} if "暫未裝備遺器" in panel else None
    starts = [i for i, t in enumerate(panel) if t in SLOTS or t == "暫未裝備遺器"]
    if len(starts) != 6 or len(set(t for t in panel if t in SLOTS)) != sum(t in SLOTS for t in panel):
        return None
    out = []
    for start, end in zip(starts, starts[1:] + [len(panel)]):
        slot, *values = panel[start:end]
        if slot not in NAMES:
            continue
        level = number(values.pop(0)[1:], 15) if values[0].startswith("+") else None
        attrs = []
        while values:
            label = values.pop(0)
            if attrs and len(values) > 1 and values[0].isdigit() and values[1][:1].isdigit():
                values.pop(0)  # 副詞條命中次數
            attrs.append(stat(label, values.pop(0)))
        if not 1 <= len(attrs) <= 5:
            return None
        out.append(dict(slot=NAMES[slot], level=level, main_stat=attrs[0], sub_stats=attrs[1:], set=None))
    return {"pieces": out}


def totals(panel):
    fields = ("生命值", "攻擊力", "防禦力", "速度", "暴擊率", "暴擊傷害")
    result = []
    for i, key in enumerate(fields):
        j = panel.index(key) + 1
        if i >= 4:
            result.append(stat(key, panel[j])["value"])
            continue
        values = panel[j:panel.index(fields[i+1], j)]
        if len(values) not in (2, 3):
            raise ValueError
        base, *extra, total = [number(x.lstrip("+"), 999999) for x in values]
        if abs(base + sum(extra) - total) > 1:
            raise ValueError
        result.append(total)
    return result


def parse(guide, data, choices):
    uid = data["uid"]
    if data["format"] != "hsr-lab-1" or not isinstance(uid, str) or not re.fullmatch("[0-9]{9,10}", uid):
        raise ValueError
    when = datetime.fromisoformat(data["at"].replace("Z", "+00:00"))
    age = datetime.now(timezone.utc) - when
    if not -timedelta(minutes=5) <= age <= timedelta(hours=24):
        raise Problem("戰績已過期或時間異常，請重新讀取。")
    rows = data["rows"]
    if number(data["count"], 300, 1) != len(rows):
        raise Problem("清單不完整，保留原本角色資料。")
    characters, ids, warnings = [], set(), []
    for row in rows:
        a = row["panel"]
        if not isinstance(a, list) or len(a)>400 or any(not isinstance(v,str) or len(v)>120 for v in a):
            raise ValueError
        name = a[0]
        candidates = [(cid,c) for cid,c in guide["characters"].items()
                      if name in (c["tw"], c["tw"].split("（")[0], c["cn"])]
        if len(candidates)>1:
            candidates = [(i,c) for i,c in candidates if P.PATH_TW.get(c["path"]) == choices.get(name)]
        if len(candidates)!=1:
            raise Problem("無法唯一辨識角色。請核對開拓者與三月七的命途，並更新攻略。")
        cid,c = candidates[0]
        if cid in ids or not a[1].endswith("級") or a[2]!="光錐":
            raise ValueError
        ids.add(cid)
        h = dict(name=c["cn"], seen=name, path=c["path"], is_trailblazer=cid.startswith("80"),
                 level=number(a[1][:-1],90,1), eidolon=number(row["rank"],6), light_cone=None,
                 skills=[], partial=True, unread=[], relics=None, source="hoyolab")
        if a[3]!="暫未裝備光錐":
            cone=next((v for v in guide["cones"].values() if a[3] in (v["tw"],v["cn"])),None)
            if cone and a[4].endswith("級") and re.fullmatch(r"疊影\s*[1-5]階",a[5]):
                h["light_cone"]=dict(name=cone["cn"],tw=cone["tw"],path=cone["path"],rarity=cone["rarity"],
                                     level=number(a[4][:-1],90,1),superimposition=int(a[5][-2]))
            else:
                h["unread"].append("cone")
                warnings.append(c["tw"]+"光錐待確認")
        levels=a[a.index("行跡")+1:a.index("角色屬性")]
        kinds=["普攻","战技","终结技","天赋"] + (["欢愉技"] if c["path"]=="欢愉" else [])
        h["trace_display"]=[number(v,20,1) for v in levels]
        if c["path"]=="记忆" and len(levels)==6:
            h["skills"]=P.memory_skills(h["trace_display"])
        elif len(levels)==len(kinds) and c["path"]!="记忆":
            h["skills"]=[dict(type=k,level=v) for k,v in zip(kinds,h["trace_display"])]
        else:
            h["unread"].append("trace")
            warnings.append(c["tw"]+"行跡待確認")
        try:
            h["stats"]=totals(a)
        except (IndexError,ValueError):
            warnings.append(c["tw"]+"屬性總值待核對")
        try:
            h["relics"]=pieces(a)
        except (IndexError,ValueError):
            pass
        if h["relics"] is None:
            warnings.append(c["tw"]+"遺器待補讀")
        characters.append(h)
    notes = data.get("notes", [])
    daily = {}
    if isinstance(notes,list):
        for key, i in [("開拓力",0),("每日實訓",notes.index("每日實訓")+1 if "每日實訓" in notes else -1)]:
            if 0<=i<len(notes) and re.fullmatch(r"\d{1,5}/\d{1,5}", str(notes[i])):
                daily[key]=str(notes[i])
    return dict(source="hoyolab",uid=uid,exported_at=when.isoformat(),complete=not warnings,
                done=True,characters=characters,warnings=warnings,notes=daily,failed=[])


def check_switch(engine, uid):
    if (engine.busy() or getattr(engine, "fell", None) or getattr(engine, "rung", False)
            or getattr(engine, "installing", False)):
        raise Problem("請先停止任務、倒數或結束待續工作。")
    if engine.state.get("lab_uid") != uid and engine.settings.get("schedule"):
        raise Problem("切換帳號前請先關閉每日排程。")


def profile(value):
    if type(value) is not int or not 1 <= value <= 5:
        raise Problem("請選擇登入位置 1 到 5。")
    return value


def saved_accounts(engine):
    result = []
    with engine.lock:
        for path in sorted((engine.user/"hoyolab").glob("*.json")):
            if not re.fullmatch(r"[0-9]{9,10}", path.stem) or path.is_symlink():
                continue
            r = load_json(path, {})
            if not isinstance(r,dict) or r.get("uid") != path.stem or not r.get("done"):
                continue
            if not isinstance(r.get("characters"),list) or not isinstance(r.get("exported_at"),str):
                continue
            result.append(dict(suffix=path.stem[-4:], count=len(r["characters"]), at=r["exported_at"],
                               slot=r.get("slot",1), active=path.stem==engine.state.get("lab_uid")))
    return result


def switch_account(engine, uid):
    if not isinstance(uid,str) or not re.fullmatch(r"[0-9]{9,10}",uid):
        raise Problem("請輸入目前遊戲的完整 UID。")
    with engine.lock:
        check_switch(engine, uid)
        path=engine.user/"hoyolab"/(uid+".json")
        record=load_json(path, {}) if not path.is_symlink() else {}
        if (not isinstance(record,dict) or record.get("uid")!=uid or record.get("source")!="hoyolab"
                or not record.get("done") or not record.get("characters")):
            raise Problem("找不到這個 UID 的完整戰績，請登入後重新讀取。")
        try:
            age=datetime.now(timezone.utc)-datetime.fromisoformat(record["exported_at"])
            if not -timedelta(minutes=5)<=age<=timedelta(hours=24):
                raise Problem("戰績超過 24 小時或時間異常，請登入後重新讀取。")
            heroes,unknown=P.load_roster(engine.guide,record)
            if unknown or len(heroes)!=len(record["characters"]):
                raise ValueError
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError, IndexError):
            raise Problem("戰績格式異常，請重新讀取。") from None
        engine.activate_lab(record,path)


def import_data(engine,data):
    try:
        record=parse(engine.guide,data["snapshot"],data.get("paths",{}))
    except (KeyError,ValueError,IndexError,TypeError,AttributeError,OverflowError):
        raise Problem("無法核對戰績欄位，請在繁中完整面板重新讀取。") from None
    if data.get("confirm")!=record["uid"]:
        raise Problem("請輸入遊戲目前顯示的 UID 核對帳號。")
    with engine.lock:
        check_switch(engine,record["uid"])
        record["slot"]=profile(data["snapshot"].get("slot",1))
        path=engine.user/"hoyolab"/(record["uid"]+".json")
        old=load_json(path,{})
        if old and old["exported_at"]>record["exported_at"]:
            raise Problem("已經有較新的戰績。")
        previous,_=P.load_roster(engine.guide,old)
        for h in record["characters"]:
            past=previous.get(P.identify(engine.guide,h))
            if past and (past["level"]>h["level"] or past["eidolon"]>h["eidolon"]):
                raise Problem("同一角色的等級或星魂倒退，請確認帳號及命途。")
        engine.activate_lab(record,path)


def summary(hero):
    """Only the fields for the role cards, never the account or login data."""
    weapon=hero.get("light_cone")
    cone="光錐待確認" if "cone" in hero.get("unread",[]) else "未裝光錐"
    if weapon:
        cone=f"{weapon.get('tw') or weapon.get('name','光錐')} {weapon.get('level','?')} 級 · 疊影 {weapon.get('superimposition','?')}"
    stats=hero.get("stats")
    display="屬性待核對"
    if isinstance(stats,list) and len(stats)==6:
        display=" · ".join(f"{k} {v if v is not None else '?'}" for k,v in zip(("生命","攻擊","防禦","速度","暴率%","暴傷%"),stats))
    relics=hero.get("relics")
    worn="遺器待補讀"
    if relics is not None:
        levels={p.get("slot"):p.get("level") for p in relics.get("pieces",[])}
        def show(k):
            return "空" if k not in levels else "?" if levels[k] is None else f"+{levels[k]}"
        worn=" · ".join(f"{name} {show(k)}" for k,name in P.SLOT_TW.items())
    traces=hero.get("trace_display") or [s.get("level") for s in hero.get("skills",[])]
    details=[]
    def attr(a):
        label = P.KEY_STAT.get((a.get("stat"), bool(a.get("percent"))))
        name = P.STAT_TW.get(label, a.get("stat") or "未知").rstrip("%")
        return f"{name} {a.get('value','?')}" + ("%" if a.get("percent") else "")
    for piece in (relics or {}).get("pieces", []):
        if piece.get("main_stat") and piece.get("slot") in P.SLOT_TW:
            details.append(P.SLOT_TW[piece["slot"]] + "　主 " + attr(piece["main_stat"]) +
                           "　副 " + "、".join(map(attr,piece.get("sub_stats") or [])))
    return dict(details=details,rank=hero.get("eidolon"),stats=display,cone=cone,slots=worn,
                traces="行跡 "+" / ".join(map(str,traces)) if traces else "行跡待補讀")


def advice(guide, lab, plan, now=None):
    """Only local guide names and bounded numeric fields may reach Lumine."""
    if not lab or not plan:
        return {}
    now = now or datetime.now(timezone.utc)
    try:
        age = now - datetime.fromisoformat(lab["exported_at"])
    except (ValueError, TypeError, KeyError):
        return {}
    if age < -timedelta(minutes=5) or age > timedelta(hours=24):
        return {}
    heroes,_=P.load_roster(guide,lab)
    result={}
    for item in plan.get("queue",[]):
        cid=item["cid"]
        if cid not in heroes or cid not in plan["builds"]:
            continue
        h=heroes[cid]
        build=plan["builds"][cid]
        name=guide["characters"][cid]["tw"].split("（")[0]
        pieces=(h.get("relics") or {}).get("pieces")
        result[name]=dict(level=int(h["level"]),score=round(build["score"]*100),
                          missing=None if pieces is None else max(0,6-len(pieces)))
    return result


def hint(roles):
    if not roles:
        return ""
    short=[]
    for name, row in list(roles.items())[:8]:
        lack=row["missing"]
        short.append(f"{name}{row['level']}級" + (f"缺{lack}件" if lack else ""))
    return " 戰績養成順序供參考，實際上陣以畫面為準。"+"、".join(short)+"。"

"""把規劃結果整理成畫面要用的文字。電腦版和手機版拿到的是同一份。"""
import planner as P
from core import VERSION

SLOT = {"body": "軀幹", "feet": "腳部", "sphere": "次元球", "rope": "連結繩"}
REASON = {"pinned": "優先", "team": "隊伍成員", "later": "之後"}


def _role(planner_role, carry):
    return "主力" if carry else {"S": "生存", "A": "輔助", "D": "副輸出", "C": "輸出"}[planner_role]


def _sets(guide, combos):
    name = lambda i: guide["relics"][i]["tw"]
    return [name(a) + " 4 件" if a == b else f"{name(a)} 2 件＋{name(b)} 2 件" for a, b in combos]


def _subs(entry):
    """副詞條依權重分組：同一組用／隔開，前面的比較重要。固定值不列，免得誤導。"""
    groups = {}
    for stat, weight in entry["subs"]:
        if stat not in P.FLAT and weight >= .3:
            groups.setdefault(weight, []).append(P.STAT_TW[stat])
    return ["／".join(groups[w]) for w in sorted(groups, reverse=True)]


def _common_cones(guide):
    """各命途常見的四星光錐：取攻略裡四星角色的預設光錐。"""
    table = {}
    for c in guide["characters"].values():
        for i in c["cones"]:
            cone = guide["cones"][i]
            if cone["rarity"] == 4 and cone["tw"] not in table.setdefault(c["path"], []):
                table[c["path"]].append(cone["tw"])
    return table


def plan_view(engine):
    plan, guide, to_tw = engine.plan, engine.guide, engine.label
    if not plan:
        return None
    chars, common = guide["characters"], _common_cones(guide)
    planner = P.Planner(guide, {})
    names = lambda ids: [chars[i]["tw"] for i in ids if i in chars]
    skins = engine.skins()

    def member(cid, team):
        c = chars[cid]
        return {"id": cid, "name": c["tw"], "element": P.ELEMENT_TW[c["element"]], "path": P.PATH_TW[c["path"]],
                "role": _role(planner.role(cid), cid == team["carry"]),
                "score": round(plan["builds"][cid]["score"] * 100), "tech": team["techniques"][cid]}

    modes = []
    for mode, title in P.MODES.items():
        modes.append({"mode": mode, "title": title, "ready": plan["ready"].get(mode, False), "teams": [
            {"members": [member(cid, team) for cid in team["members"] if cid in chars],
             "issues": team.get("issues", []), "ready": round(team["ready"] * 100), "wish": names(team["wish"])}
            for team in plan["teams"].get(mode, ())]})

    in_team = {cid for pair in plan["teams"].values() for team in pair for cid in team["members"]}
    carries = {team["carry"] for pair in plan["teams"].values() for team in pair}
    cards = []
    panel = plan.get("panel", {})
    for item in plan["queue"]:
        cid = item["cid"]
        if cid not in chars:
            continue
        c, build = chars[cid], plan["builds"][cid]
        cards.append({
            "id": cid, "name": c["tw"], "element": P.ELEMENT_TW[c["element"]], "path": P.PATH_TW[c["path"]],
            "rarity": c["rarity"], "role": _role(planner.role(cid), cid in carries or planner.is_carry(cid) and cid not in in_team),
            "score": round(build["score"] * 100), "reason": REASON[item["reason"]], "level": build["level"],
            "gaps": [g["text"] for g in build["gaps"]], "panel": panel.get(cid),
            "sets": _sets(guide, c["relics"][:3] or c["relics_alt"][:3]), "generic": c["generic"],
            "planars": names_of(guide, c["planars"][:3] or c["planars_alt"][:3]),
            "mains": [{"slot": SLOT[s], "stats": "／".join(P.STAT_TW[x] for x in c["main"][s][:3])}
                      for s in SLOT if c["main"][s]],
            "subs": _subs(c), "cones": [guide["cones"][i]["tw"] for i in c["cones"]][:2],
            "cones4": [n for n in common.get(c["path"], []) if n not in [guide["cones"][i]["tw"] for i in c["cones"]]][:3],
            "skins": [{"key": k, "name": to_tw(v)} for k, v in skins.get(cid, ())],
        })

    farm, lines, waiting = plan.get("farm") or {}, [], []
    for item in farm.get("plan") or ():
        lines.append({"kind": to_tw(item["kind"]), "domain": to_tw(item["domain"]), "runs": item["runs"],
                      "why": "、".join(f"{chars[s['cid']]['tw']}（{s['why']}）" for s in item["for"] if s["cid"] in chars)})
    for item in farm.get("waiting") or ():
        if item["cid"] in chars:
            waiting.append(f"{chars[item['cid']]['tw']}的{item['why']}素材")
    rest = []
    phone = engine.kind == "phone"
    for key, kind, how in (("cavern", "侵蝕隧洞", "和飾品輪流" if phone else "剩下的體力"),
                           ("ornament", "飾品提取", "和遺器輪流" if phone else "每週領的沉浸器")):
        entry = farm.get(key)
        if entry:
            rest.append({"kind": kind, "domain": to_tw(entry["domain"]), "how": how,
                         "why": "、".join(guide["relics"][i]["tw"] for i in entry["sets"][:2])})
    echo = farm.get("echo")
    return {
        "made_at": plan.get("made_at"), "exported_at": (plan.get("exported_at") or "")[:16].replace("T", " "),
        "half": bool(plan.get("half")), "complete": plan.get("complete", True), "failed": [to_tw(n) for n in plan.get("failed") or () if n],
        "unknown": [to_tw(n) for n in plan.get("unknown") or ()], "modes": modes, "cards": cards,
        "farm": {"plan": lines, "rest": rest, "waiting": waiting,
                 "echo": {"domain": to_tw(echo["domain"]), "why": chars[echo["cid"]]["tw"]} if echo and echo["cid"] in chars else None},
        "trailblazer": any(cid.startswith("80") for cid in in_team),
    }


def names_of(guide, ids):
    return [guide["relics"][i]["tw"] for i in ids]


def job_view(engine):
    job = engine.job
    if job is None:
        return None
    return {"id": job.id, "task": job.task, "title": job.title, "state": job.state, "steps": job.steps, "note": job.note,
            "error": job.error, "hints": job.hints, "started": job.started, "ended": job.ended, "progress": engine.progress(job),
            "shot": bool(job.shot), "waiting": job.waiting, "report": job.report, "inner": job.inner}


def snapshot(engine, local, phone):
    ai = engine.settings["ai"]
    settings = {**engine.settings, "ai": {**ai, "key": "", "has_key": bool(ai["key"])}}     # 金鑰只進不出
    if not local:
        settings.pop("m7a_path", None)
    environment = dict(engine.environment)
    if not local:
        environment.pop("folder", None)
    with engine.lock:
        count, lines = engine.log_count, list(engine.log)[-120:]
    guide = engine.guide
    return {
        "app": VERSION, "kind": engine.kind, "local": local, "env": environment, "job": job_view(engine), "log": {"count": count, "lines": lines},
        "settings": settings, "plan": (engine.plan or {}).get("made_at"), "jade": engine.jade_stamp(),
        "guide": {"built_at": guide["built_at"], "game": guide["game_version"], "count": len(guide["characters"])},
        "tasks": engine.tasks(),
        "elements": [{"id": k, "name": v} for k, v in P.ELEMENT_TW.items()],
        "can_restore": engine.can_restore(), "phone": phone if local else None, "fell": getattr(engine, "fell", None),
    }

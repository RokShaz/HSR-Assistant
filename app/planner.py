"""養成與配隊：只做計算，不碰遊戲、不碰檔案。

輸入是攻略資料（guide.json）和三月七小助手匯出的角色面板（characters.json），
輸出是每個角色的練度缺口、三種高難的隊伍，以及體力該刷哪裡。
"""
import math
import re
import unicodedata

# ---------- 名稱 ----------

STAT_TW = {
    "HP": "生命值", "HP%": "生命值%", "ATK": "攻擊力", "ATK%": "攻擊力%", "DEF": "防禦力", "DEF%": "防禦力%",
    "SPD": "速度", "CRIT Rate": "暴擊率", "CRIT DMG": "暴擊傷害", "Effect Hit Rate": "效果命中",
    "Effect RES": "效果抗性", "Break Effect": "擊破特攻", "Energy Regeneration Rate": "能量恢復效率",
    "Outgoing Healing Boost": "治療量", "Physical DMG Boost": "物理傷害", "Fire DMG Boost": "火傷害",
    "Ice DMG Boost": "冰傷害", "Lightning DMG Boost": "雷傷害", "Wind DMG Boost": "風傷害",
    "Quantum DMG Boost": "量子傷害", "Imaginary DMG Boost": "虛數傷害",
}
# 攻略資料的詞條 → 匯出檔的 (stat, percent)
STAT_KEY = {
    "HP": ("hp", False), "HP%": ("hp", True), "ATK": ("atk", False), "ATK%": ("atk", True),
    "DEF": ("def", False), "DEF%": ("def", True), "SPD": ("spd", False), "CRIT Rate": ("crit_rate", True),
    "CRIT DMG": ("crit_dmg", True), "Effect Hit Rate": ("effect_hit_rate", True), "Effect RES": ("effect_res", True),
    "Break Effect": ("break_effect", True), "Energy Regeneration Rate": ("energy_regen", True),
    "Outgoing Healing Boost": ("outgoing_healing", True), "Physical DMG Boost": ("physical_dmg", True),
    "Fire DMG Boost": ("fire_dmg", True), "Ice DMG Boost": ("ice_dmg", True),
    "Lightning DMG Boost": ("lightning_dmg", True), "Wind DMG Boost": ("wind_dmg", True),
    "Quantum DMG Boost": ("quantum_dmg", True), "Imaginary DMG Boost": ("imaginary_dmg", True),
}
KEY_STAT = {value: key for key, value in STAT_KEY.items()}
# 五星遺器副詞條一次強化的最大值
ROLL = {"HP": 42.34, "HP%": 4.32, "ATK": 21.17, "ATK%": 4.32, "DEF": 21.17, "DEF%": 5.4, "SPD": 2.6,
        "CRIT Rate": 3.24, "CRIT DMG": 6.48, "Effect Hit Rate": 4.32, "Effect RES": 4.32, "Break Effect": 6.48}
FLAT = {"HP", "ATK", "DEF"}

SLOT_TW = {"头部": "頭部", "手部": "手部", "躯干": "軀幹", "脚部": "腳部", "位面球": "次元球", "连结绳": "連結繩"}
SLOT_MAIN = {"躯干": "body", "脚部": "feet", "位面球": "sphere", "连结绳": "rope"}
OUTER = ("头部", "手部", "躯干", "脚部")
PLANAR = ("位面球", "连结绳")
SKILL_TW = {"普攻": "普攻", "战技": "戰技", "终结技": "終結技", "天赋": "天賦", "欢愉技": "歡愉技",
            "忆灵技": "憶靈技", "忆灵天赋": "憶靈天賦"}
BASIC = ("普攻", "忆灵技", "忆灵天赋")
PATH_TW = {"毁灭": "毀滅", "巡猎": "巡獵", "智识": "智識", "同谐": "同諧", "虚无": "虛無", "存护": "存護",
           "丰饶": "豐饒", "记忆": "記憶", "欢愉": "歡愉"}
ELEMENT_TW = {"物理": "物理", "火": "火", "冰": "冰", "雷": "雷", "风": "風", "量子": "量子", "虚数": "虛數"}
MODES = {"moc": "混沌回憶", "pf": "虛構敘事", "as": "末日幻影"}

# ---------- 隊友定位 ----------
# 攻略來源只列最頂的隊友；這張表補上其他輔助與生存角色，用來替沒有的角色找替補。
# 編號: (定位, 泛用強度, {隊伍類型: 在該類隊伍的強度})
# 定位 A 增傷輔助、D 削弱或副輸出、S 生存；類型見 team_type()。新角色不在表裡也能用，會依攻略資料推估。
SUPPORTS = {
    "1512": ("A", .95, {}), "1515": ("A", .90, {}), "1313": ("A", .86, {"memo": .92}), "1306": ("A", .86, {}),
    "1403": ("A", .86, {}), "1415": ("A", .84, {"memo": .97}), "1412": ("A", .82, {"dot": .6}),
    "1309": ("A", .80, {"fua": .9}), "8007": ("A", .72, {"memo": .85}), "1303": ("A", .68, {"break": .88, "dot": .75}),
    "1101": ("A", .62, {}), "1202": ("A", .55, {}), "1215": ("A", .45, {}), "1009": ("A", .45, {}),
    "1207": ("A", .42, {}), "8005": ("A", .35, {"break": .82}), "8009": ("A", .35, {"elation": .8}),
    "1502": ("A", .35, {"elation": .97}), "1511": ("A", .35, {"elation": .97}),
    "1507": ("D", .88, {"fua": .95, "elation": .3, "break": .4}), "1406": ("D", .84, {"elation": .4, "break": .5}),
    "1218": ("D", .62, {"dot": .75}), "1004": ("D", .60, {}), "1006": ("D", .58, {}), "1106": ("D", .52, {}),
    "1210": ("D", .40, {"dot": .55}), "1225": ("D", .40, {"break": .95}), "1321": ("D", .35, {"break": .95}),
    "1307": ("D", .38, {"dot": .92}), "1005": ("D", .38, {"dot": .92}), "1410": ("D", .42, {"dot": .95}),
    "1108": ("D", .28, {"dot": .55}), "1111": ("D", .22, {"dot": .45}),
    "1112": ("D", .34, {"fua": .75}), "1504": ("D", .42, {"fua": .92}), "1223": ("D", .28, {"fua": .6}),
    "1414": ("S", .95, {"break": .8}), "1409": ("S", .86, {"memo": .98, "break": .75}), "1217": ("S", .84, {"break": .78}),
    "1222": ("S", .74, {"break": .95, "fua": .8}), "1304": ("S", .74, {"fua": .85}), "1503": ("S", .70, {"elation": .98}),
    "1208": ("S", .62, {}), "1203": ("S", .58, {}), "1301": ("S", .56, {"break": .82}), "1211": ("S", .42, {}),
    "1104": ("S", .42, {}), "1110": ("S", .40, {}), "1105": ("S", .36, {}), "8003": ("S", .34, {}), "1001": ("S", .30, {}),
}
# 表裡沒有特別寫的增傷輔助，在這些類型的隊伍裡效果打折（例如暴擊增傷對擊破隊沒用）
OFF_TYPE = {"break": {"A": .5, "D": .85}, "dot": {"A": .72, "D": .9}, "elation": {"A": .5, "D": .6}}
# 角色自己的行跡會看隊友命途：隊裡有 0、1、2 位該命途隊友時能發揮的比例
WANTS = {"1308": ("虚无", (.63, .72, 1.0)), "1401": ("智识", (.74, 1.0))}
# 有輸出面板但在隊伍裡主要負責輔助的角色，不當主力輸出
NOT_CARRY = {"1512", "1515", "1415", "1403", "1406", "1225", "1321", "1502", "1511", "1409", "1004", "8009"}
# 編號看不出登場時間的角色：換算成同期的世代
ERA = {"1014": 14.4, "1015": 14.4, "1321": 14.9, "1313": 13.8, "1317": 13.7, "1225": 13.7, "1220": 13.5, "1221": 13.4,
       "1222": 13.5, "1218": 13.3}
MODE_BIAS = {
    "moc": {},
    "pf": {"智识": 1.25, "记忆": 1.08, "欢愉": 1.06, "巡猎": .82, "dot": 1.12},
    "as": {"巡猎": 1.10, "毁灭": 1.08, "智识": .92, "break": 1.18},
}
TARGET = {"basic": 5, "other": 8}   # 自動刷素材的目標等級；再往上要命運的足跡，留給玩家決定


def norm(text):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text or "")).lower()


# ---------- 角色面板 ----------

def identify(guide, exported):
    """匯出檔的一個角色 → 攻略編號。三月七與開拓者靠命途分辨。"""
    if exported.get("is_trailblazer"):
        return next((cid for cid, c in guide["characters"].items()
                     if cid.startswith("80") and c["path"] == exported.get("path")), None)
    name = norm(exported.get("name"))
    found = [cid for cid, c in guide["characters"].items() if not cid.startswith("80") and norm(c["cn"]) == name]
    if len(found) > 1:
        found = [cid for cid in found if guide["characters"][cid]["path"] == exported.get("path")]
    return found[0] if found else None


def memory_skills(levels):
    kinds = ("普攻", "战技", "终结技", "天赋", "忆灵技", "忆灵天赋")
    if len(levels) != 6 or not all(type(v) is int and 1 <= v <= 20 for v in levels):
        return []
    return [dict(type=k, level=v) for k, v in zip(kinds, levels)]


def load_roster(guide, export):
    """回傳 ({編號: 面板}, [認不出的名字])。"""
    heroes, unknown = {}, []
    for item in (export or {}).get("characters", ()):
        cid = identify(guide, item)
        if cid is None:
            unknown.append(item.get("name") or "？")
        else:
            if item.get("source") == "hoyolab" and item.get("path") == "记忆" and not item.get("skills"):
                skills = memory_skills(item.get("trace_display") or [])
                if skills:
                    item = dict(item, skills=skills, unread=[v for v in item.get("unread", []) if v != "trace"])
            heroes[cid] = item
    return heroes, unknown


def base_level(skill):
    """扣掉星魂加成的技能等級。"""
    level, top = skill.get("level") or 1, skill.get("max_level")
    usual = 6 if skill.get("type") in BASIC else 10
    return max(1, level - max(0, (top or usual) - usual)) if top else min(level, usual)


def piece_quality(piece, subs):
    """副詞條有效強化次數（依角色權重），固定值詞條打四折。"""
    total = 0.0
    for sub in piece.get("sub_stats") or ():
        stat = KEY_STAT.get((sub.get("stat"), bool(sub.get("percent"))))
        if stat in ROLL and stat in subs:
            total += subs[stat] * (0.4 if stat in FLAT else 1) * sub.get("value", 0) / ROLL[stat]
    return total


def relic_sets(guide, cid):
    c = guide["characters"][cid]
    return c["relics"] + c["relics_alt"], c["planars"] + c["planars_alt"]


def evaluate(guide, cid, hero):
    """練度 0–1 與缺口清單。"""
    c = guide["characters"][cid]
    gaps, subs = [], {stat: weight for stat, weight in c["subs"]}
    level, cap = hero.get("level") or 1, hero.get("max_level") or 80
    level_part = (min(level, 80) / 80) ** 2
    if level < 80:
        gaps.append({"kind": "level", "text": f"等級 {level} → 80", "size": 1 - level_part})

    cone, unread = hero.get("light_cone"), hero.get("unread") or ()     # 手機版讀到一半停下來，還沒讀到的先當作中等，不列缺口
    if "cone" in unread:
        cone_part = .5
    elif not cone:
        cone_part = 0.0
        gaps.append({"kind": "cone", "text": "還沒裝光錐", "size": 1})
    elif cone.get("path") and cone["path"] != c["path"]:
        cone_part = 0.25 * (cone.get("level") or 1) / 80
        gaps.append({"kind": "cone", "text": f"光錐命途不符（要{PATH_TW[c['path']]}），技能沒有生效", "size": .9})
    else:
        known = next((v for v in guide["cones"].values() if norm(v["cn"]) == norm(cone.get("name"))), None)
        rarity = {5: 1.0, 4: .88, 3: .7}.get((known or {}).get("rarity"), .88)
        cone_part = rarity * (min(cone.get("level") or 1, 80) / 80) ** 1.5
        if (cone.get("level") or 1) < 80:
            gaps.append({"kind": "cone", "text": f"光錐 {cone.get('level')} → 80", "size": 1 - cone_part})

    shares, missing = [], []
    for skill in hero.get("skills") or ():
        kind, now = skill.get("type"), base_level(skill)
        basic = kind in BASIC
        goal = 6 if basic else 10
        shares.append((min(now, goal) / goal, .4 if basic else 1))
        want = TARGET["basic"] if basic else TARGET["other"]
        if now < want:
            missing.append(f"{SKILL_TW.get(kind, kind)} {now}→{want}")
    trace_part = sum(v * w for v, w in shares) / sum(w for _, w in shares) if shares else .1
    if "trace" in unread:
        trace_part, missing = .5, []
    if missing:
        gaps.append({"kind": "trace", "text": "行跡 " + "、".join(missing), "size": 1 - trace_part})

    relic_part, relic_gaps, slots = _relics(guide, cid, hero, subs)
    gaps += relic_gaps
    score = .20 * level_part + .15 * cone_part + .25 * trace_part + .40 * relic_part
    return {"score": round(score, 3), "gaps": sorted(gaps, key=lambda g: -g["size"]), "level": level, "cap": cap,
            "parts": {"level": level_part, "cone": cone_part, "trace": trace_part, "relic": relic_part}, "slots": slots}


def _relics(guide, cid, hero, subs):
    c, gaps, slots = guide["characters"][cid], [], {}
    if hero.get("partial") and hero.get("relics") is None:   # 手機版還沒讀到這位的遺器：當作中等，不列缺口
        slots = {slot: {"score": .5, "set": None} for slot in OUTER + PLANAR}
        return .5, [], {**slots, "four": False, "planar": False}
    sets = {norm(v["cn"]): i for i, v in guide["relics"].items()}
    outer_sets, planar_sets = relic_sets(guide, cid)
    pieces = {p.get("slot"): p for p in (hero.get("relics") or {}).get("pieces", ())}
    unknown_sets = any(not p.get("set") for p in pieces.values())
    wrong, low, empty, weak = [], [], [], []
    for slot in OUTER + PLANAR:
        piece = pieces.get(slot)
        if piece is None:
            slots[slot] = {"score": 0, "set": None}
            empty.append(SLOT_TW[slot])
            continue
        accepted = c["main"].get(SLOT_MAIN.get(slot), [])
        main = piece.get("main_stat") or {}
        stat = KEY_STAT.get((main.get("stat"), bool(main.get("percent"))))
        fits = slot not in SLOT_MAIN or not accepted or stat in accepted
        level = min(piece["level"], 15) if piece.get("level") is not None else None
        quality = piece_quality(piece, subs)
        slots[slot] = {"score": .35 * (level / 15 if level is not None else .5) + (.35 if fits else 0) + .30 * min(1, quality / 5),
                       "set": sets.get(norm(piece.get("set"))), "fits": fits}
        if not fits:
            wrong.append(f"{SLOT_TW[slot]}要{'／'.join(STAT_TW[s] for s in accepted[:3])}")
        elif level is None:
            continue
        elif level < 15:
            low.append(SLOT_TW[slot])
        elif quality < 2.5:
            weak.append(SLOT_TW[slot])
    worn = [slots[s]["set"] for s in OUTER]
    four = any(worn.count(a) >= 4 if a == b else worn.count(a) >= 2 and worn.count(b) >= 2 for a, b in outer_sets)
    two = any(worn.count(i) >= 2 for combo in outer_sets for i in combo)
    planar = any([slots[s]["set"] for s in PLANAR].count(i) == 2 for i in planar_sets)
    factor = (1 if four else .88 if two else .78) * (1 if planar else .93)
    if unknown_sets:
        factor = 1.0
    if empty:
        gaps.append({"kind": "relic", "text": "缺遺器：" + "、".join(empty), "size": len(empty) / 6})
    if wrong:
        gaps.append({"kind": "relic", "text": "主詞條不對：" + "；".join(wrong), "size": .35 + len(wrong) / 8})
    if not unknown_sets and not four and len(empty) < 4:
        gaps.append({"kind": "relic", "text": "四件套沒湊齊", "size": .3})
    if not unknown_sets and not planar and len(empty) < 6:
        gaps.append({"kind": "planar", "text": "位面套裝沒湊齊", "size": .18})
    if low:
        label = "先確認遺器星級與強化上限：" if hero.get("source") == "hoyolab" else "遺器沒滿 +15："
        gaps.append({"kind": "relic", "text": label + "、".join(low), "size": .1 + len(low) / 12})
    if weak:
        gaps.append({"kind": "relic", "text": "副詞條偏弱：" + "、".join(weak), "size": .05 + len(weak) / 20})
    total = sum(v["score"] for v in slots.values()) / 6 * factor
    slots["four"], slots["planar"] = four, planar
    return total, gaps, slots


# ---------- 配隊 ----------

class Planner:
    def __init__(self, guide, heroes, pinned=(), banned=(), weakness=None):
        self.guide, self.c = guide, guide["characters"]
        self.heroes = {cid: hero for cid, hero in heroes.items() if cid not in set(banned)}
        self.builds = {cid: evaluate(guide, cid, hero) for cid, hero in heroes.items()}
        self.pinned = set(pinned)
        self.weakness = weakness or {}
        self.newest = max(int(cid[:2]) for cid, c in self.c.items() if c["live"] and not cid.startswith("80"))
        self.templates = {}
        seen = set()
        for c in self.c.values():
            for team in c["teams"]:
                key = frozenset(team)
                if key not in seen:
                    seen.add(key)
                    for cid in team:
                        self.templates.setdefault(cid, []).append(list(team))
        self.types = {cid: self.team_type(cid) for cid in self.c}

    # ---- 角色定位 ----

    def role(self, cid):
        if cid in SUPPORTS:
            return SUPPORTS[cid][0]
        c = self.c[cid]
        if c["path"] in ("存护", "丰饶") or {"heal", "shield"} & set(c["kinds"]):
            return "S"
        if "support" in c["kinds"] or not c["kinds"]:
            return "D" if c["path"] == "虚无" else "A"
        return "C"

    def is_carry(self, cid):
        c = self.c[cid]
        return "dps" in c["kinds"] and cid not in NOT_CARRY and self.role(cid) != "S"

    def team_type(self, cid):
        c = self.c[cid]
        mates = {m for team in self.templates.get(cid, ()) for m in team}
        if c["path"] == "欢愉":
            return "elation"
        if mates & {"1225", "1321", "8005"}:
            return "break"
        if c["damage"] == "DOT":
            return "dot"
        if c["path"] == "记忆":
            return "memo"
        return "fua" if c["damage"] == "FUA" else "crit"

    def era(self, cid):
        """越新、加強過的角色基準越高；只在練度相近時左右選擇。"""
        c = self.c[cid]
        born = ERA.get(cid, 13.0 if cid.startswith("80") else int(cid[:2]) + .5)
        value = max(.25, min(1.0, 1 - .15 * (self.newest + .5 - born)))
        if c.get("buffed"):
            value = min(1.0, value + .18)
        return value * (1 if c["rarity"] >= 5 else .7)

    def fit(self, mate, carry):
        """隊友放進這個主力的隊伍有多合。"""
        kind = self.types[carry]
        listed = any(mate in team for team in self.templates.get(carry, ()))
        if mate in SUPPORTS:
            role, general, special = SUPPORTS[mate]
            value = special.get(kind, general * OFF_TYPE.get(kind, {}).get(role, 1))
        elif self.role(mate) in ("A", "D", "S") and not self.is_carry(mate):
            value = .35 + .5 * self.era(mate)
        else:
            value = .18
        if listed:
            value = max(value, .88)
        return value * (.96 + .04 * self.era(mate))   # 一樣合適時選比較新的

    # ---- 隊伍價值 ----

    def power(self, cid, mode=None, half=None):
        c, build = self.c[cid], self.builds[cid]["score"]
        value = (.12 + .88 * build) ** 1.4 * (.35 + .65 * self.era(cid))
        if mode:
            bias = MODE_BIAS[mode]
            value *= bias.get(c["path"], 1) * bias.get(self.types[cid], 1)
            weak = (self.weakness.get(mode) or [None, None])[half or 0]
            if weak:
                value *= 1.3 if c["element"] in weak else .85
        if cid in self.pinned:
            value *= 1.25
        return value

    def value(self, carry, mates, mode=None, half=None):
        boost, sustain = 0.0, None
        for mate in mates:
            worth = self.fit(mate, carry) * (.35 + .65 * self.builds[mate]["score"])
            if self.role(mate) == "S":
                sustain = max(sustain or 0, worth)
            else:
                boost += worth
        safety = .68 if sustain is None else .78 + .22 * min(1, sustain)
        if carry in WANTS:
            path, scale = WANTS[carry]
            safety *= scale[min(len(scale) - 1, sum(self.c[m]["path"] == path for m in mates))]
        # 流螢只有泛用增傷隊友時，優先比較帳號中已有完整搭配的主力。
        if carry == "1310" and not BREAK_PARTNERS.intersection(mates):
            safety *= .65
        return self.power(carry, mode, half) * (1 + .62 * boost) * safety

    def assemble(self, carry, available, mode=None, half=None):
        """替一個主力挑最好的三位隊友。回傳 (價值, 隊友)。"""
        others = [cid for cid in available if cid != carry]
        worth = {m: self.fit(m, carry) * (.35 + .65 * self.builds[m]["score"]) for m in others}
        ranked = sorted(others, key=lambda m: -worth[m])
        sustains = [m for m in ranked if self.role(m) == "S"]
        boosters = [m for m in ranked if self.role(m) in ("A", "D")]
        rest = [m for m in ranked if self.role(m) == "C"]

        def fill(members, count=3):
            """先補一位生存，再補輔助；真的沒人才放其他輸出。"""
            members = list(members)
            if not any(self.role(m) == "S" for m in members) and sustains:
                if len(members) >= count:
                    members.remove(min(members, key=lambda m: worth[m]))
                members.append(sustains[0])
            for m in boosters + rest + sustains[1:]:
                if len(members) >= count:
                    break
                if m not in members:
                    members.append(m)
            return members

        plans = [fill(boosters[:2])]
        if carry == "1310":
            plans.extend(fill([m]) for m in boosters if m in BREAK_PARTNERS)
        for team in self.templates.get(carry, ()):
            plans.append(fill([m for m in team if m in worth]))
        if carry in WANTS:
            path, scale = WANTS[carry]
            plans.append(fill([m for m in boosters + rest if self.c[m]["path"] == path][:len(scale) - 1]))
        members = max(plans, key=lambda plan: self.value(carry, plan, mode, half))
        return self.value(carry, members, mode, half), members

    def wishlist(self, carry, mates):
        """沒有、但比現在的隊友更合適的角色，最多兩位。"""
        floor = {"S": 1.0, "B": 1.0}
        for m in mates:
            slot = "S" if self.role(m) == "S" else "B"
            floor[slot] = min(floor[slot], self.fit(m, carry))
        pool = [cid for cid, c in self.c.items() if c["live"] and cid not in self.heroes and not cid.startswith("80")
                and self.role(cid) != "C" and self.fit(cid, carry) > floor["S" if self.role(cid) == "S" else "B"] + .08]
        return sorted(pool, key=lambda cid: -self.fit(cid, carry))[:2]

    def choose(self, mode):
        """選兩支不重複的隊伍。兩隊都要能過關，所以弱的那隊比較重要。"""
        everyone = list(self.heroes)
        carries = [cid for cid in everyone if self.is_carry(cid)]
        if not carries:
            carries = [cid for cid in everyone if self.c[cid]["kinds"]]
        solo = sorted(carries, key=lambda cid: -self.assemble(cid, everyone, mode)[0])[:12]
        best = None
        for first in solo:
            for second in solo:
                if first == second:
                    continue
                one = self.assemble(first, [m for m in everyone if m != second], mode, 0)
                rest = [m for m in everyone if m != first and m not in one[1]]
                two = self.assemble(second, rest, mode, 1)
                total = 1.6 * min(one[0], two[0]) + .6 * max(one[0], two[0])
                if len(one[1]) < 3 or len(two[1]) < 3:
                    total *= .5   # 角色不夠組滿兩隊
                if best is None or total > best[0]:
                    best = (total, (first, one), (second, two))
        if best is None:
            teams = [(solo[0], self.assemble(solo[0], everyone, mode))] if solo else []
        else:
            teams = [best[1], best[2]]
        return [self._team(carry, plan) for carry, plan in teams]

    def _team(self, carry, plan):
        value, mates = plan
        order = {"A": 0, "D": 1, "C": 2, "S": 3}
        members = [carry] + sorted(mates, key=lambda m: order[self.role(m)])
        ready = sum(self.builds[m]["score"] for m in members) / 4   # 人數不足時自然偏低
        issues = []
        for cid in members:
            hero = self.heroes[cid]
            if hero.get("source") != "hoyolab":
                continue
            missing = equipment_issues(hero, self.role(cid) == "S")
            if missing:
                issues.append(self.c[cid]["tw"] + "　" + "、".join(missing))
        if carry == "1310" and not BREAK_PARTNERS.intersection(mates):
            issues.append("流螢缺少擊破支援，請核對同諧開拓者、忘歸人或大理花")
        return {"issues": issues, "members": members, "carry": carry, "value": round(value, 3), "ready": round(ready, 3),
                "wish": self.wishlist(carry, mates), "techniques": self.techniques(members, carry)}

    def techniques(self, members, carry):
        """秘技次數：-1 是最後開怪的人。會直接開戰的秘技只留給開怪的人用。"""
        openers = [m for m in members if self.c[m].get("opener")]
        last = carry if carry in openers or not openers else openers[0]
        return {m: -1 if m == last else 0 if m in openers else 1 for m in members}

    # ---- 養成順序 ----

    def queue(self, teams):
        """先補已選進隊伍的人（主力、生存、輔助），再排其他角色。回傳 [(編號, 分量, 理由)]。"""
        share = {}
        for mode, pair in teams.items():
            for index, team in enumerate(pair):
                for cid in team["members"]:
                    base = 1.0 if cid == team["carry"] else .82 if self.role(cid) == "S" else .72
                    share[cid] = max(share.get(cid, 0), base * (1 if mode == "moc" else .9) * (1 if index == 0 else .95))
        ranked = []
        for cid in self.heroes:
            lack = 1 - self.builds[cid]["score"]
            if cid in share:
                # 練得差不多的往後放，讓還有明顯缺口的先來；完全沒缺口的排在隊伍成員最後
                worth = .5 * lack if lack >= .15 else -.5 if self.builds[cid]["gaps"] else -1.5
                order, reason = 3 + share[cid] + worth, "team"
            else:
                order, reason = self.potential(cid), "later"
            if cid in self.pinned:
                order, reason = order + 5, "pinned"
            ranked.append((order, cid, share.get(cid, .6 if cid in self.pinned else 0), reason))
        return [(cid, weight, reason) for _, cid, weight, reason in sorted(ranked, key=lambda item: -item[0])]

    def potential(self, cid):
        """練滿之後在這個帳號裡能派上多少用場（0–1）。"""
        if self.is_carry(cid):
            return .35 + .55 * self.era(cid)
        if cid in SUPPORTS:
            return .25 + .7 * max(SUPPORTS[cid][1], *SUPPORTS[cid][2].values(), 0)
        return .3 + .4 * self.era(cid)


# ---------- 體力 ----------

GOLD, CRIMSON, SHADOW = "拟造花萼（金）", "拟造花萼（赤）", "凝滞虚影"
CAVERN, ORNAMENT, ECHO = "侵蚀隧洞", "饰品提取", "历战余响"
COST = {GOLD: 10, CRIMSON: 10, SHADOW: 30, CAVERN: 40, ORNAMENT: 40, ECHO: 30}
GREEN_PER_WAVE = 10   # 均衡 6 的赤色花萼一波約等於 10 個綠色素材（估計值，用來抓次數）
BOSS_PER_RUN = 5      # 凝滯虛影一次約 5 個
PLAN_BUDGET = 720     # 一次最多排三天份體力，之後照新的角色面板重排


class Domains:
    """三月七小助手的副本表：素材或套裝名稱 → (副本類型, 副本名稱)。"""

    def __init__(self, drops, names):
        self.drops, self.names = drops or {}, names or {}
        self.where = {}
        for kind, table in self.drops.items():
            for domain, items in table.items():
                if domain in self.names.get(kind, {}):
                    for item in items:
                        self.where.setdefault(item, (kind, domain))

    def find(self, kind, items):
        return next((self.where[i] for i in items if i in self.where and self.where[i][0] == kind), None)

    def label(self, kind, domain):
        return domain


def needs(guide, cid, hero, build, domains):
    """這個角色還缺的「有限量」素材，換算成要打幾次。"""
    c, result = guide["characters"][cid], []
    if "traces" not in c:
        return result
    level, cap = build["level"], min(build["cap"], 80)
    if cap < 80:
        lack = sum(c["boss"][max(0, (cap - 20) // 10):])
        spot = domains.find(SHADOW, c["mats"])
        if lack and spot:
            result.append({"kind": SHADOW, "domain": spot[1], "runs": math.ceil(lack / BOSS_PER_RUN), "why": "突破等級上限"})
    if level < 80 and "回忆之蕾" in domains.names.get(GOLD, {}):
        result.append({"kind": GOLD, "domain": "回忆之蕾", "runs": 24 if level < 70 else 12, "why": "角色經驗"})
    green, fresh = 0, "trace" not in (hero.get("unread") or ())
    for skill in hero.get("skills") or ():
        kind, now = skill.get("type"), base_level(skill)
        costs = c["traces"].get(kind) or []
        want = TARGET["basic"] if kind in BASIC else TARGET["other"]
        green += sum(costs[now:want])
        fresh = fresh and now <= 3
    if fresh:
        green += c["traces_extra"]
    spot = domains.find(CRIMSON, c["mats"])
    if green and spot:
        result.append({"kind": CRIMSON, "domain": spot[1], "runs": math.ceil(green / GREEN_PER_WAVE), "why": "行跡"})
    cone = hero.get("light_cone")
    if cone and cone.get("path") == c["path"] and (cone.get("level") or 1) < 80 and "以太之蕾" in domains.names.get(GOLD, {}):
        result.append({"kind": GOLD, "domain": "以太之蕾", "runs": 12, "why": "光錐經驗"})
    return result


def signature(hero):
    """角色有沒有被升級過：等級、突破、行跡、光錐任何一項變了就不同。"""
    cone = hero.get("light_cone") or {}
    skills = ",".join(str(s.get("level")) for s in hero.get("skills") or ())
    return f"{hero.get('level')}/{hero.get('max_level')}|{skills}|{cone.get('name')}{cone.get('level')}"


def farm(planner, queue, domains, farmed=None):
    """體力計劃：先把隊伍成員缺的素材刷夠（有次數），剩下的體力刷遺器（沒有上限）。"""
    guide, farmed = planner.guide, farmed or {}
    plan, budget, waiting = [], PLAN_BUDGET, []
    for cid, _, reason in queue:
        if reason == "later" and plan:
            break
        hero, build = planner.heroes[cid], planner.builds[cid]
        record = farmed.get(cid) or {}
        done = record.get("done", {}) if record.get("sig") == signature(hero) else {}
        for need in needs(guide, cid, hero, build, domains):
            left = need["runs"] - done.get(need["domain"], 0)
            if left <= 0:
                waiting.append({"cid": cid, "why": need["why"]})   # 次數刷滿了，等玩家進遊戲升級
                continue
            runs = min(left, budget // COST[need["kind"]])
            if runs > 0:
                budget -= runs * COST[need["kind"]]
                plan.append({**need, "runs": runs, "total": need["runs"], "cid": cid})
    merged = []
    for item in plan:
        same = next((m for m in merged if (m["kind"], m["domain"]) == (item["kind"], item["domain"])), None)
        if same is None:
            merged.append({"kind": item["kind"], "domain": item["domain"], "runs": item["runs"],
                           "for": [{"cid": item["cid"], "why": item["why"], "runs": item["runs"]}]})
        else:
            same["runs"] += item["runs"]
            same["for"].append({"cid": item["cid"], "why": item["why"], "runs": item["runs"]})

    cavern, ornament = {}, {}
    for cid, weight, reason in queue:
        if reason == "later":
            continue
        slots, c = planner.builds[cid]["slots"], guide["characters"][cid]
        _vote(cavern, guide, domains, CAVERN, [c["relics"], c["relics_alt"]], slots, OUTER, slots["four"], weight, cid)
        _vote(ornament, guide, domains, ORNAMENT, [[[i, i] for i in c["planars"]], [[i, i] for i in c["planars_alt"]]],
              slots, PLANAR, slots["planar"], weight, cid)
    echo = None
    for cid, _, reason in queue:
        spot = domains.find(ECHO, guide["characters"][cid].get("mats", ()))
        if spot and reason != "later" and any(g["kind"] == "trace" for g in planner.builds[cid]["gaps"]):
            echo = {"domain": spot[1], "cid": cid}
            break
    if echo is None and queue:
        spot = domains.find(ECHO, guide["characters"][queue[0][0]].get("mats", ()))
        echo = {"domain": spot[1], "cid": queue[0][0]} if spot else None
    return {"plan": merged, "cavern": _winner(cavern), "ornament": _winner(ornament), "echo": echo, "waiting": waiting}


def _vote(table, guide, domains, kind, groups, slots, parts, complete, weight, cid):
    """每個角色把票投給自己最推薦的套裝；套裝已湊齊就只為了更好的副詞條投少一點。"""
    lack = sum(1 - slots[s]["score"] for s in parts) / len(parts)
    strength = weight * (lack + (0 if complete else .5))
    preferred = groups[0] or groups[1]
    if not groups[0]:
        strength *= .4   # 沒有專屬推薦套裝的輔助，穿什麼都行，不該左右刷本
    for place, combo in enumerate(preferred[:2]):
        for set_id in set(combo):
            spot = domains.find(kind, [guide["relics"][set_id]["cn"]])
            if spot:
                entry = table.setdefault(spot[1], {"score": 0, "cids": [], "sets": []})
                entry["score"] += strength * (1, .6)[place] / len(set(combo))
                if cid not in entry["cids"]:
                    entry["cids"].append(cid)
                if set_id not in entry["sets"]:
                    entry["sets"].append(set_id)


def _winner(table):
    if not table:
        return None
    domain, entry = max(table.items(), key=lambda item: item[1]["score"])
    return {"domain": domain, "cids": entry["cids"], "sets": entry["sets"], "score": round(entry["score"], 3)}


# ---------- 總表 ----------

BREAK_PARTNERS = {"8005", "1225", "1321"}


def equipment_issues(hero, sustain):
    issues = []
    cone = hero.get("light_cone")
    if "cone" in (hero.get("unread") or []):
        issues.append("光錐待確認")
    elif not cone:
        issues.append("缺光錐")
    elif cone.get("path") and cone["path"] != hero.get("path"):
        issues.append("光錐命途不符")
    pieces = (hero.get("relics") or {}).get("pieces")
    if pieces is None:
        issues.append("遺器待補讀")
    else:
        slots = {p.get("slot") for p in pieces}
        absent = [name for slot, name in SLOT_TW.items() if slot not in slots]
        if absent:
            issues.append("未裝遺器" if len(absent) == 6 else "缺" + "、".join(absent))
    if sustain:
        if (hero.get("level") or 0) < 60:
            issues.append("生存位未達 60 級")
        levels = [s["level"] for s in hero.get("skills") or [] if s["type"] in ("战技", "终结技", "天赋")]
        if len(levels) != 3:
            issues.append("生存行跡待確認")
        elif max(levels) < 4:
            issues.append("戰技、終結技與天賦皆低於 4 級")
    return issues


MIN_READY = .42   # 兩隊平均練度低於這個就先不打該模式，免得每天白跑


def make_plan(guide, export, domains, settings=None, farmed=None):
    settings = settings or {}
    heroes, unknown = load_roster(guide, export)
    if not heroes:
        return {"teams": {}, "queue": [], "farm": None, "unknown": unknown, "builds": {}}
    planner = Planner(guide, heroes, settings.get("pinned", ()), settings.get("banned", ()), settings.get("weakness"))
    teams = {mode: planner.choose(mode) for mode in MODES}
    queue = planner.queue(teams)
    ready = {}
    for mode, pair in teams.items():
        full = len(pair) == 2 and all(len(t["members"]) == 4 for t in pair)
        ready[mode] = full and not any(t.get("issues") for t in pair) and min(t["ready"] for t in pair) >= MIN_READY
    return {
        "teams": teams, "ready": ready, "unknown": unknown, "builds": planner.builds,
        "queue": [{"cid": cid, "reason": reason} for cid, _, reason in queue],
        "farm": farm(planner, queue, domains, farmed),
    }

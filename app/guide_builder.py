"""攻略資料：下載並整理成 data/guide.json。

來源（都是公開專案，只下載文字檔、不執行其中的程式）：
- fribbels/hsr-optimizer（MIT）：每個角色的推薦主詞條、副詞條權重、遺器套裝、光錐與配隊
- Mar-7th/StarRailRes（AGPL-3.0）：角色 / 光錐 / 遺器的繁簡名稱與養成素材表
"""
import collections
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import tsliteral as ts

SCHEMA = 1
OPTIMIZER = "fribbels/hsr-optimizer"
RESOURCES = "Mar-7th/StarRailRes"
CHARACTER_DIR = "src/lib/conditionals/character/"
CONSTANTS = "src/lib/constants/constants.ts"
SCORING = "src/lib/scoring/scoringConstants.ts"
GAME_DATA = "src/data/game_data.json"
LOCALES = {"tw": "public/locales/zh_TW/gameData.yaml", "cn": "public/locales/zh_CN/gameData.yaml"}
RES_FILES = {
    "trees": "index_new/cn/character_skill_trees.json",
    "promotions": "index_new/cn/character_promotions.json",
    "characters": "index_new/cn/characters.json",
    "items_cn": "index_new/cn/items.json",
    "skills_cn": "index_new/cn/character_skills.json",
    "skills_en": "index_new/en/character_skills.json",
    "characters_tw": "index_new/cht/characters.json",
    "sets_tw": "index_new/cht/relic_sets.json",
    "cones_tw": "index_new/cht/light_cones.json",
    "info": "info.json",
}

PATHS = {
    "Destruction": ("毁灭", "毀滅"), "Hunt": ("巡猎", "巡獵"), "Erudition": ("智识", "智識"),
    "Harmony": ("同谐", "同諧"), "Nihility": ("虚无", "虛無"), "Preservation": ("存护", "存護"),
    "Abundance": ("丰饶", "豐饒"), "Remembrance": ("记忆", "記憶"), "Elation": ("欢愉", "歡愉"),
}
ELEMENTS = {
    "Physical": ("物理", "物理"), "Fire": ("火", "火"), "Ice": ("冰", "冰"), "Lightning": ("雷", "雷"),
    "Wind": ("风", "風"), "Quantum": ("量子", "量子"), "Imaginary": ("虚数", "虛數"),
}
PARTS = {"Body": "body", "Feet": "feet", "PlanarSphere": "sphere", "LinkRope": "rope"}
# 來源還沒有中文名的新角色（簡體, 繁體），等來源更新後自動改用來源的名稱
UPCOMING = {"1514": ("艾莲", "艾蓮"), "1515": ("耀嘉音", "耀嘉音")}
SIMULATIONS = {"simulation": "dps", "supportSimulation": "support", "healSimulation": "heal", "shieldSimulation": "shield"}


class GuideError(RuntimeError):
    pass


# ---------- 下載 ----------

class Web:
    """依序嘗試 GitHub 與 jsDelivr；任何一個成功就用。"""

    def __init__(self, timeout=30):
        self.timeout = timeout

    def _open(self, url):
        request = urllib.request.Request(url, headers={"User-Agent": "hsr-auto-planner"})
        with urllib.request.urlopen(request, timeout=self.timeout) as response:
            return response.read()

    def text(self, repo, branch, path):
        quoted = urllib.parse.quote(path)
        error = None
        for url in (f"https://raw.githubusercontent.com/{repo}/{branch}/{quoted}",
                    f"https://cdn.jsdelivr.net/gh/{repo}@{branch}/{quoted}"):
            for wait in (0, 1.5):
                time.sleep(wait)
                try:
                    return self._open(url).decode("utf-8")
                except (OSError, UnicodeDecodeError) as problem:
                    error = problem
                    if isinstance(problem, urllib.error.HTTPError) and problem.code == 404:
                        break
        raise GuideError(f"下載失敗：{repo}/{path}（{error}）")

    def listing(self, repo, branch, prefix):
        try:
            tree = json.loads(self._open(f"https://api.github.com/repos/{repo}/git/trees/{branch}?recursive=1"))
            names = [item["path"] for item in tree["tree"] if item.get("type") == "blob"]
        except (OSError, ValueError, KeyError):
            flat = json.loads(self._open(f"https://data.jsdelivr.com/v1/packages/gh/{repo}@{branch}?structure=flat"))
            names = [item["name"].lstrip("/") for item in flat["files"]]
        return sorted(name for name in names if name.startswith(prefix))


class Folder:
    """從本機資料夾讀取（開發與測試用），介面和 Web 相同。"""

    def __init__(self, roots):
        self.roots = {repo: Path(path) for repo, path in roots.items()}

    def text(self, repo, _branch, path):
        return (self.roots[repo] / path).read_text(encoding="utf-8")

    def listing(self, repo, _branch, prefix):
        root = self.roots[repo]
        return sorted(str(p.relative_to(root)).replace("\\", "/") for p in (root / prefix).rglob("*") if p.is_file())


# ---------- 解析 ----------

def parse_locale(source):
    """gameData.yaml 的結構固定為 區段 → 編號 → Name，不需要完整的 YAML 解析器。"""
    table, section, key = collections.defaultdict(dict), None, None
    for line in source.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if re.match(r"^\S", line):
            section, key = line.split(":")[0].strip().strip('"'), None
            continue
        match = re.match(r'^  "?([^":]+)"?:\s*(.*)$', line)
        if match and not line.startswith("   "):
            key = match.group(1)
            if match.group(2):
                table[section][key] = match.group(2).strip().strip('"\'')
            continue
        match = re.match(r"^\s{4}Name:\s*(.+)$", line)
        if match and key and key not in table[section]:
            value = match.group(1).strip()
            if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1].replace("''", "'")
            table[section][key] = value.replace("⚰️", "").strip()
    return table


def _pascal(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


class Builder:
    def __init__(self, source, branch_optimizer="main", branch_resources="master", say=lambda text: None):
        self.source, self.say = source, say
        self.branch_optimizer, self.branch_resources = branch_optimizer, branch_resources
        self.problems = []

    def _optimizer(self, path):
        return self.source.text(OPTIMIZER, self.branch_optimizer, path)

    def _resource(self, path):
        return json.loads(self.source.text(RESOURCES, self.branch_resources, path))

    def build(self, known=()):
        self.say("列出攻略檔案…")
        try:
            paths = self.source.listing(OPTIMIZER, self.branch_optimizer, CHARACTER_DIR)
        except (OSError, ValueError, KeyError, GuideError) as problem:
            if not known:
                raise GuideError(f"拿不到攻略檔案清單：{problem}") from problem
            self.say("拿不到檔案清單，改用內建清單再沿著配隊補齊")
            paths = list(known)
        paths = [p for p in paths if p.endswith(".ts") and not p.endswith(".test.ts")]
        sources = {}
        with ThreadPoolExecutor(12) as pool:
            while paths:
                self.say(f"下載 {len(paths)} 個角色的攻略…")
                sources.update(zip(paths, pool.map(self._optimizer, paths)))
                # 角色檔案會引用隊友的檔案，沿著引用就能找到清單裡沒有的新角色。
                linked = {f"src/{m}.ts" for text in sources.values() for m in ts.imports(text).values()
                          if m.startswith(CHARACTER_DIR[4:])}
                paths = sorted(linked - sources.keys())
            base = dict(zip(("constants", "scoring", "game", "tw", "cn"), pool.map(
                self._optimizer, (CONSTANTS, SCORING, GAME_DATA, LOCALES["tw"], LOCALES["cn"]))))
            self.say("下載養成素材表…")
            res = dict(zip(RES_FILES, pool.map(self._resource, RES_FILES.values())))
        if len(sources) < 60:
            raise GuideError(f"攻略檔案只找到 {len(sources)} 個，來源可能改版了")
        self.say("整理資料…")
        guide = self.assemble(sources, base, res)
        guide["files"] = sorted(sources)
        return guide

    # ---- 整理 ----

    def assemble(self, sources, base, res):
        common = ts.constants(base["constants"])
        self.sets = {key: value for key, value in common["Sets"] if isinstance(value, str)}
        self.stats = {key: value for key, value in common["Stats"] if isinstance(value, str)}
        self.spreads = {name: value for name, value in ts.constants(base["scoring"]).items() if isinstance(value, list)}
        game = json.loads(base["game"])
        self.set_ids = {item["name"]: item["id"] for item in game["relics"]}
        self.cone_ids = {_pascal(item["name"]): key for key, item in game["lightCones"].items()}
        self.cone_files = {name: f"src/{module}.ts" for text in sources.values()
                           for name, module in ts.imports(text).items() if "/lightcone/" in module}
        tw, cn = parse_locale(base["tw"]), parse_locale(base["cn"])
        # 已上線的內容以遊戲內的繁中名稱為準，還沒上線的才用攻略來源的譯名。
        for section, table in (("Characters", "characters_tw"), ("RelicSets", "sets_tw"), ("Lightcones", "cones_tw")):
            for key, item in res[table].items():
                if item.get("name") and not item["name"].startswith("{"):
                    tw[section][key] = item["name"]

        # 第一輪：認出每個檔案裡的角色設定，配隊會互相引用。
        files, self.character_ids, self.default_cones = [], {}, {}
        for source in sources.values():
            values = ts.constants(source)
            configs = {name: value for name, value in values.items()
                       if isinstance(value, ts.Pairs) and value.get("id") and value.get("defaultLightCone") is not None}
            files.append((values, configs))
            for name, value in configs.items():
                self.character_ids[name] = value.get("id")
                self.default_cones[name] = self._cone(value.get("defaultLightCone"))
        # 加強過的角色另有 b1 版本，遊戲裡現在就是那個版本，取代舊資料。
        replaced = {cid[:-2] for cid in self.character_ids.values() if cid.endswith("b1")}

        self.mate_cones = collections.defaultdict(collections.Counter)
        characters = {}
        for values, configs in files:
            for name, config in configs.items():
                cid = config.get("id")
                if cid in replaced:
                    continue
                entry = self._character(_base(cid), name, config, values, game["characters"][cid])
                if entry:
                    characters[_base(cid)] = entry
        for cid, entry in characters.items():
            entry["tw"] = tw["Characters"].get(cid) or UPCOMING.get(cid, ("", entry["en"]))[1]
            entry["cn"] = cn["Characters"].get(cid) or UPCOMING.get(cid, (entry["en"], ""))[0]
            entry["cones"] = [entry.pop("cone")] + [i for i, _ in self.mate_cones[cid].most_common()]
            entry["cones"] = [i for i in dict.fromkeys(entry["cones"]) if i][:4]
            entry["teams"] = [team for team in entry["teams"] if all(member in characters for member in team)]
        self._trailblazers(characters)
        self._classify_items(res)
        self._materials(characters, res)
        self._techniques(characters, res)

        relics = {i: {"tw": tw["RelicSets"].get(i, i), "cn": cn["RelicSets"].get(i, i), "planar": int(i) >= 300}
                  for i in self.set_ids.values()}
        cones = {i: {"tw": tw["Lightcones"].get(i, item["name"]), "cn": cn["Lightcones"].get(i, item["name"]),
                     "path": PATHS[item["path"]][0], "rarity": item["rarity"]}
                 for i, item in game["lightCones"].items()}
        if len(characters) < 60 or sum(len(c["teams"]) for c in characters.values()) < 100:
            raise GuideError("攻略內容不完整，來源可能改版了")
        return {
            "schema": SCHEMA,
            "built_at": time.strftime("%Y-%m-%d"),
            "game_version": str(res["info"].get("version", "")),
            "sources": {OPTIMIZER: "MIT", RESOURCES: "AGPL-3.0"},
            "characters": dict(sorted(characters.items())),
            "relics": relics,
            "cones": cones,
            "problems": list(dict.fromkeys(self.problems)),
        }

    def _stat(self, value):
        if isinstance(value, ts.Ref) and value.startswith("Stats."):
            return self.stats.get(value[6:])
        return None

    def _set(self, value):
        if isinstance(value, ts.Ref) and value.startswith("Sets."):
            return self.set_ids.get(self.sets.get(value[5:]))
        return None

    def _cone(self, value):
        if not isinstance(value, ts.Ref):
            return None
        owner = value.rsplit(".", 1)[0]
        if value.endswith(".defaultLightCone"):
            return self.default_cones.get(owner)
        key = _pascal(owner)
        if key not in self.cone_ids:
            # 程式裡的名稱和遊戲名稱不同（少數光錐改過譯名），直接讀它自己的檔案拿編號。
            found = None
            if owner in self.cone_files:
                for value in ts.constants(self._optimizer(self.cone_files[owner])).values():
                    if isinstance(value, ts.Pairs) and isinstance(value.get("id"), str):
                        found = value.get("id")
            if found is None:
                self.problems.append(f"找不到光錐 {owner}")
            self.cone_ids[key] = found
        return self.cone_ids[key]

    def _expand(self, values):
        """展開 ...SPREAD_X，回傳 [(值, 是否為共用清單)]。"""
        result = []
        for value in values if isinstance(values, list) else ():
            if isinstance(value, ts.Spread):
                inner = value.value
                inner = self.spreads.get(inner, []) if isinstance(inner, ts.Ref) else inner
                result += [(item, True) for item, _ in self._expand(inner)]
            else:
                result.append((value, False))
        return result

    def _team(self, owner, teammates):
        team, cones = [owner], {}
        for mate in teammates if isinstance(teammates, list) else ():
            if not isinstance(mate, ts.Pairs):
                return None, {}
            ref = mate.get("characterId")
            cid = self.character_ids.get(ref.rsplit(".", 1)[0]) if isinstance(ref, ts.Ref) else None
            if cid is None:
                self.problems.append(f"配隊裡有看不懂的角色：{ref}")
                return None, {}
            team.append(_base(cid))
            listed = mate.get("lightCones") or [mate.get("lightCone")]
            cones[_base(cid)] = [c for c in (self._cone(v) for v in listed) if c]
        return (team, cones) if len(set(team)) == 4 else (None, {})

    def _character(self, cid, name, config, values, game):
        scoring = values.get("scoring")
        if not isinstance(scoring, ts.Pairs) or not isinstance(scoring.get("parts"), ts.Pairs):
            self.problems.append(f"{name} 沒有評分資料")
            return None
        simulations = {kind: values[key] for key, kind in SIMULATIONS.items() if isinstance(values.get(key), ts.Pairs)}
        path_cn, _ = PATHS[game["path"]]
        element_cn, _ = ELEMENTS[game["element"]]

        # 主詞條：評分資料列出全部可用的，模擬資料列出的排前面。
        main = {}
        for part, slot in PARTS.items():
            listed = []
            for simulation in simulations.values():
                parts = simulation.get("parts")
                listed += (parts.get(f"Parts.{part}") if isinstance(parts, ts.Pairs) else None) or []
            listed += scoring.get("parts").get(f"Parts.{part}") or []
            main[slot] = list(dict.fromkeys(s for s in (self._stat(v) for v in listed) if s))

        preferred = []
        for simulation in simulations.values():
            preferred += [self._stat(v) for v, _ in self._expand(simulation.get("substats"))]
        weights = {self._stat(k): v for k, v in scoring.get("stats") if self._stat(k) and isinstance(v, (int, float))}
        order = {stat: index for index, stat in reversed(list(enumerate(preferred)))}
        subs = sorted(([s, w] for s, w in weights.items() if w > 0), key=lambda item: (-item[1], order.get(item[0], 99)))

        relics, spare_relics, planars, spare_planars = [], [], [], []
        for simulation in simulations.values():
            for combo, shared in self._expand(simulation.get("relicSets")):
                ids = [self._set(v) for v in combo] if isinstance(combo, list) else []
                if len(ids) == 2 and all(ids):
                    (spare_relics if shared else relics).append(ids)
            for value, shared in self._expand(simulation.get("ornamentSets")):
                if self._set(value):
                    (spare_planars if shared else planars).append(self._set(value))
        generic = not (relics or spare_relics)
        if generic:
            # 來源沒有替這些輔助 / 生存角色做模擬，改用來源裡同定位角色共用的套裝清單。
            kind = {"丰饶": "HEAL", "存护": "SHIELD"}.get(path_cn, "SUPPORT")
            combos = self.spreads.get(f"SPREAD_RELICS_4P_{kind}") or []
            ornaments = self.spreads.get("SPREAD_ORNAMENTS_2P_HEAL" if kind == "HEAL" else "SPREAD_ORNAMENTS_2P_SUPPORT") or []
            spare_relics = [[self._set(v) for v in combo] for combo, _ in self._expand(combos)]
            spare_planars = [self._set(v) for v, _ in self._expand(ornaments)]
        relics, spare_relics = _unique(relics), _unique(spare_relics)

        teams = []
        for simulation in simulations.values():
            listed = [simulation.get("teammates")]
            listed += [t.get("teammates") for t in simulation.get("leaderboardTeams") or [] if isinstance(t, ts.Pairs)]
            for mates in listed:
                team, cones = self._team(cid, mates)
                if team and sorted(team) not in [sorted(t) for t in teams]:
                    teams.append(team)
                for mate, ids in cones.items():
                    self.mate_cones[mate].update(ids)
        return {
            "key": name, "en": game["name"], "path": path_cn, "element": element_cn, "rarity": game["rarity"],
            "live": not game.get("unreleased", False), "kinds": list(simulations), "main": main, "subs": subs,
            "relics": relics, "relics_alt": [c for c in spare_relics if c not in relics],
            "planars": list(dict.fromkeys(planars)),
            "planars_alt": [i for i in dict.fromkeys(spare_planars) if i not in planars],
            "generic": generic, "cone": self.default_cones[name], "teams": teams,
            "damage": str(scoring.get("sortOption") or "").rsplit(".", 1)[-1], "buffed": config.get("id").endswith("b1"),
        }

    def _trailblazers(self, characters):
        """開拓者男女數值相同，只保留一份；配隊裡的編號一併換掉。"""
        same = {str(n): str(n - 1) for n in range(8002, 8100, 2)}
        for old in [cid for cid in characters if cid in same]:
            characters.pop(old)
        for cid, entry in characters.items():
            entry["teams"] = _unique([[same.get(m, m) for m in team] for team in entry["teams"]])
            if cid.startswith("80"):
                tw_path = next(t for c, t in PATHS.values() if c == entry["path"])
                entry["cn"], entry["tw"] = "开拓者", f"開拓者（{tw_path}）"
            elif cid in ("1001", "1224"):
                tw_path = next(t for c, t in PATHS.values() if c == entry["path"])
                entry["tw"] = f"三月七（{tw_path}）"

    def _classify_items(self, res):
        """命途素材（赤色花萼）與突破的首領素材（凝滯虛影）在物品表裡各有自己的類別。"""
        items = res["items_cn"]
        self.trace_items = {i for i, item in items.items() if item.get("sub_type") == "TracePath"}
        self.boss_items = {i for i, item in items.items() if item.get("sub_type") == "AvatarRank"}

    def _materials(self, characters, res):
        """要刷的素材名稱（簡中，和三月七小助手的副本掉落表同名），以及每一級要多少。"""
        names, skills, trees = res["items_cn"], res["skills_cn"], res["trees"]
        for cid, entry in characters.items():
            source = res["characters"].get(cid)
            if source is None:
                continue
            traces, extra, used = {}, 0, set()
            for tree_id in source["skill_trees"]:
                tree = trees[tree_id]
                costs = []
                for level in tree["levels"]:
                    cost = 0
                    for item in level["materials"]:
                        used.add(item["id"])
                        if item["id"] in self.trace_items:
                            cost += item["num"] * 3 ** (names[item["id"]]["rarity"] - 2)
                    costs.append(cost)
                if tree["max_level"] > 1 and tree["level_up_skills"]:
                    kind = skills[tree["level_up_skills"][0]["id"]]["type_text"]
                    traces[kind] = costs
                else:
                    extra += sum(costs)
            boss = []
            for step in res["promotions"][cid]["materials"]:
                own = [i for i in step if i["id"] in self.boss_items]
                used.update(i["id"] for i in step)
                boss.append(sum(i["num"] for i in own))
            entry["mats"] = sorted(names[i]["name"] for i in used if i != "2")
            entry["traces"], entry["traces_extra"], entry["boss"] = traces, extra, boss[:6]

    def _techniques(self, characters, res):
        """秘技會不會直接開戰。會開戰的只能留給最後開怪的人，否則其他人的秘技放不出來。"""
        skills = res["skills_en"]
        for cid, entry in characters.items():
            source = res["characters"].get(cid)
            texts = [skills[s]["desc"] for s in (source or {}).get("skills", ()) if skills.get(s, {}).get("type") == "Maze"]
            entry["opener"] = any(OPENER.search(re.sub(r"<[^>]+>", "", text)) for text in texts)


OPENER = re.compile(r"^Immediately attacks|immediately attacks all enemies|launches a forward joint attack|"
                    r"^Moves forward rapidly for a set distance, attacking", re.I)


def _base(cid):
    return cid[:-2] if cid.endswith("b1") else cid


def _unique(items):
    result = []
    for item in items:
        if item not in result:
            result.append(item)
    return result

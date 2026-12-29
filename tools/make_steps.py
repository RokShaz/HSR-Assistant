"""從公開整理的遊戲資料產生 app/bot/steps_data.py：任務追蹤的那一句話的指紋 → 這一步是哪一類。

用法：python tools/make_steps.py 資料夾 [版本]
資料夾照 TurnBasedGameData 的排法：ExcelOutput/SubMission.json、ExcelOutput/MazeFloor.json、
Config/Level/Mission/<編號>/MissionInfo_<編號>.partial.json，和 TextMap/TextMapCHT.json。
遊戲資料不放進這個專案。產生出來的對照表裡也沒有遊戲的句子：只有每一句的指紋（SHA-256 的前幾個位元組）和類別代號，
另外每一句「少任何一個字」的樣子也各放一個指紋，用來認差一個字的。App 執行時不讀遊戲的任何檔案。
那份資料是社群從遊戲客戶端整理出來的，內容的權利是遊戲公司的；這裡只拿來算「這一步是哪一類」。
"""
import base64
import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from bot.steps import FINISH, NEAR_FROM, SIZE, key, mark      # noqa: E402


def build(folder):
    folder = Path(folder)
    text = json.loads((folder / "TextMap/TextMapCHT.json").read_text(encoding="utf-8"))
    said = {}
    for row in json.loads((folder / "ExcelOutput/SubMission.json").read_text(encoding="utf-8")):
        mark = row.get("TargetText")
        said[row["SubMissionID"]] = text.get(str(mark.get("Hash") if isinstance(mark, dict) else mark)) or ""
    indoor = {row["FloorID"] for row in json.loads((folder / "ExcelOutput/MazeFloor.json").read_text(encoding="utf-8"))
              if row.get("FloorType") == "Indoor"}
    votes, steps = collections.defaultdict(collections.Counter), 0
    for path in sorted(folder.glob("Config/Level/Mission/*/MissionInfo_*.partial.json")):
        for step in json.loads(path.read_text(encoding="utf-8-sig")).get("SubMissionList", []):
            steps += 1
            words = key(said.get(step["ID"], ""))
            kind = FINISH.get(step.get("FinishType"))
            if len(words) < 3 or not kind:
                continue
            walk = "w" if step.get("WayPointType") in ("NPC", "Prop", "Monster", "Anchor") and kind != "n" else ""
            inside = "i" if (step.get("WayPointFloorID") or step.get("LevelFloorID")) in indoor else ""
            votes[words][walk + kind + inside] += 1
    table = {}
    for words, count in votes.items():
        best, times = count.most_common(1)[0]
        if times >= .7 * sum(count.values()):          # 同一句話在不同任務裡是不同類的，就不收，交給關鍵字判斷
            table[words] = best
    return table, steps, len(votes)


def prints(table):
    """對照表 → (種類, 整句的指紋, 少一個字的指紋, 丟掉幾筆)。兩份都是排好的位元組：一筆是指紋加一個位元組的類別編號。
    少一個字的樣子如果好幾句都有、類別又不一樣，就不收（查到了也不知道是哪一類）。指紋剛好撞在一起、類別不一樣的也不收。"""
    kinds = sorted(set(table.values()))
    exact, short = {}, collections.defaultdict(set)
    for words, kind in table.items():
        exact[words] = kind
        if len(words) >= NEAR_FROM:
            for at in range(len(words)):
                short[words[:at] + words[at + 1:]].add(kind)
    dropped = 0

    def pack(rows, less):
        nonlocal dropped
        signs = collections.defaultdict(set)
        for words, kind in rows:
            signs[mark(words, less)].add(kind)
        dropped += sum(len(found) > 1 for found in signs.values())
        return b"".join(sign + bytes([kinds.index(next(iter(found)))]) for sign, found in sorted(signs.items()) if len(found) == 1)
    whole = pack(exact.items(), False)
    near = pack(((words, next(iter(found))) for words, found in short.items() if len(found) == 1), True)
    return kinds, whole, near, dropped + sum(len(found) > 1 for found in short.values())


def lines(name, data):
    text = base64.b64encode(data).decode("ascii")
    return [f"{name} = ("] + [f'    "{text[at:at + 120]}"' for at in range(0, len(text), 120)] + [")"]


if __name__ == "__main__":
    table, steps, seen = build(sys.argv[1])
    version = sys.argv[2] if len(sys.argv) > 2 else "?"
    kinds, whole, near, dropped = prints(table)
    out = ['"""自動產生，不要手改（tools/make_steps.py）。來源：公開整理的遊戲資料 TurnBasedGameData，版本 ' + version + '。',
           "任務追蹤的那一句話 → 這一步是哪一類（代號的意思寫在 steps.py）。這裡沒有遊戲的句子，只有每一句的指紋和類別編號：",
           "EXACT 是整句的，NEAR 是每一句少任何一個字的樣子的（用來認差一個字的）。一筆是 SIZE 個位元組的指紋加一個位元組的編號，照指紋排好，base64。",
           'App 執行時不讀遊戲的檔案。', '"""',
           f'VERSION = "{version}"', f"SIZE = {SIZE}", f"KINDS = {tuple(kinds)!r}", f"COUNT = {len(whole) // (SIZE + 1)}"]
    out += lines("EXACT", whole) + lines("NEAR", near)
    target = ROOT / "app/bot/steps_data.py"
    target.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"{steps} 個小步驟，{seen} 種寫法，收了 {len(table)} 種；整句的指紋 {len(whole) // (SIZE + 1)} 筆、少一個字的 {len(near) // (SIZE + 1)} 筆，"
          f"分不出類別丟掉 {dropped} 筆 → {target}（{target.stat().st_size} bytes）")

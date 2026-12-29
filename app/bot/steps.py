import base64
import hashlib
import re

from .words import fold

WALK, TALK, FIGHT, PANEL, PROP, GROUP, OTHER = "走路", "對話", "戰鬥", "介面", "機關", "多步", "其他"
ORDER = (WALK, TALK, FIGHT, PANEL, PROP, GROUP, OTHER)


# 已驗證＝認得出左上角換成同一個任務的下一步，這一步的類別是對照表查到的，而且這一步裡程式自己做過這個類別對得上的事；
# 玩家接手＝請玩家動過手，或遊戲問了要玩家決定的事；失敗＝卡住、跳過；換了任務＝左上角變成別的任務（這一步有沒有做完不知道）；
# 其他都是不確定：追蹤欄整個空了、認不出任務名稱、類別只是照動詞猜的（沒有對照表時全部都是）、做過的事對不上。
# 不確定的步驟裡程式有沒有操作過，另外記一筆（run.count 的 acted），不算進已驗證
DONE, GIVEN, FAILED, UNKNOWN, SWITCHED = "已驗證", "玩家接手", "失敗", "不確定", "換了任務"
OUTCOMES = (DONE, GIVEN, FAILED, UNKNOWN, SWITCHED)
# 程式在這一步裡自己做過、看得到的事（quest.py 的 self.proof）
TALKED, FOUGHT, ARRIVED, USED, PAGED, SOLVED = "對話", "戰鬥", "走到標記旁邊", "互動有反應", "操作頁面", "AI 操作"
# 每一類要看到哪一種才算對得上：走路的要走到標記旁邊，對話的要對話或互動過，打贏的要打過，介面的要操作過那一頁，機關的要互動過或解過。
# 「多步」（底下還有好幾個小步驟）和「其他」沒有對得上的東西，永遠不算。
# 這些都是程式自己看到自己做了什麼，不是遊戲說這一步完成的原因；走到 12 公尺內也不等於進了那張地圖
NEEDS = {WALK: {ARRIVED}, TALK: {TALKED, USED}, FIGHT: {FOUGHT}, PANEL: {PAGED}, PROP: {USED, SOLVED}}


def proven(kind, proof, known):

    return bool(known and proof & NEEDS.get(kind, set()))


def ready():
    """有沒有對照表可以查。沒有的話類別全部是照動詞猜的，沒有一步能算已驗證。"""
    _load()
    return bool(_exact)

# 遊戲資料裡「怎樣算完成」→ 一個字的代號。n 到某張圖、d 對話或互動、c 打贏、p 機關的狀態、u 介面（訊息、交付、換人）、g 底下還有好幾個小步驟
FINISH = {"Talk": "d", "FinishFirstTalkPerformance": "d", "HeartDialDialoguePerformanceFinish": "d", "HeartDialScriptListStep": "d",
          "EnterFloor": "n", "LeaveFloor": "n", "LeavePlane": "n", "NotInFloor": "n", "NotInPlane": "n", "EnterMapByEntrance": "n", "EnterRaidScene": "n",
          "StageWin": "c", "KillMonster": "c", "KillMonsterList": "c", "KillMonsterGroupList": "c", "BattleWinWithCustomValue": "c",
          "RaidFinishCnt": "c", "RaidFinishedAndTransfer": "c",
          "PropState": "p", "PropDestruct": "p", "FloorSavedValue": "p", "GroupState": "p", "GroupPropertyValue": "p", "GroupPropertyValueIgnoreVerse": "p",
          "MessagePerformSectionFinish": "u", "MessageSectionFinish": "u", "ConsumeMissionItem": "u", "GetItem": "u", "ItemNum": "u", "UseSelectedItem": "u",
          "GetTrialAvatar": "u", "GetTrialAvatarList": "u", "DelTrialAvatar": "u", "TeamLeaderChange": "u", "CreateCharacter": "u", "PlayerLevel": "u",
          "SubMissionFinishCnt": "g", "FinishMission": "g", "FinishQuest": "g"}
NAMES = {"n": WALK, "d": TALK, "c": FIGHT, "p": PROP, "u": PANEL, "g": GROUP}

# 一直在大世界、任務卻沒有往前，幾秒就不再自己試。Gamer 給每個里程碑的時限：走路多半 60～120 秒、對話 60～120、戰鬥 120～180、
# 介面 30～90、解謎 180（電腦上每秒看 5 張）。手機走路一步 0.6～1 秒，差四倍左右，所以用它的上限乘四；沒有在真手機上調過。
# 對話和戰鬥進行中不算時間（quest.py 會把時間歸零），這裡管的是「人在大世界卻一直找不到、走不到」。分不出來的照舊 900 秒
LIMIT = {WALK: 480, TALK: 480, FIGHT: 600, PANEL: 360, PROP: 720, GROUP: 900, OTHER: 900}

_TAG = re.compile(r"<[^>]*>|\{[^}]*\}|#\d+(\[[a-z]\d*\])?")
_CJK = re.compile(r"[^\u3400-\u9fff]")
# 查不到表的時候看動詞（已折成簡體）。前面的先比對：「前往…並擊敗」算戰鬥
_VERBS = ((FIGHT, re.compile(r"击败|战胜|消灭|打倒|击退|迎战|应战|讨伐|清除敌|与.{1,8}战斗|战斗")),
          (PANEL, re.compile(r"短信|简讯|短讯|讯息|消息|回复|回覆|手机|提交|交给|交付|上交|装备|编队|查看.{0,6}(界面|页面|图鉴|背包)")),
          (PROP, re.compile(r"调查|解开|解谜|修复|修理|启动|开启|关闭|操作|操控|破解|拼图|机关|装置|使用|摧毁|破坏|收集|搜集|拾取|采集")),
          (TALK, re.compile(r"对话|交谈|谈谈|询问|问问|聊聊|告知|告诉|汇报|回报|报告|商量|商议|打招呼|倾听|听.{0,6}说|会面|碰面|见面|会合|说明")),
          (WALK, re.compile(r"前往|回到|返回|进入|离开|跟随|跟着|来到|抵达|到达|去往|寻找|找到|追上|追踪|穿过|通过|逃离|探索")))

NEAR_FROM = 7          # 幾個字以上才認「差一個字」的。六個字的句子太像（「與某人交談」），拿表自己驗，猜到的三成多是別的類別
SIZE = 5               # 指紋幾個位元組。表裡五萬多筆，40 個位元夠分；剛好撞在一起的，產生的時候會丟掉
_exact = _near = None
_kinds = ()
_found = {}


def key(text):
    """任務追蹤上的一句話 → 查表用的樣子：拿掉標籤和代入的數字，折成簡體，只留中文字。"""
    return _CJK.sub("", fold(_TAG.sub("", text or "")))


def mark(words, short=False):
    """折好的一句話（key() 的結果）→ 指紋。short：這是某一句少了一個字的樣子，和完整的句子分開算，不會互相撞到。"""
    return hashlib.sha256((("-" if short else "=") + words).encode("utf-8")).digest()[:SIZE]


def _load():
    global _exact, _near, _kinds
    if _exact is None:
        try:
            from . import steps_data as data
            if data.SIZE != SIZE:
                raise ImportError("指紋長度不一樣，要重新產生對照表")
            _exact, _near, _kinds = base64.b64decode("".join(data.EXACT)), base64.b64decode("".join(data.NEAR)), data.KINDS
        except (ImportError, AttributeError):          # 沒有對照表（或是舊格式）也能跑，只是都用動詞判斷
            _exact, _near, _kinds = b"", b"", ()


def _find(rows, sign):
    """在排好的指紋裡用二分法找（一筆是 SIZE 個位元組的指紋加一個位元組的類別編號），找不到是空字串。不展開成字典：五萬多筆會多佔好幾 MB。"""
    low, high, width = 0, len(rows) // (SIZE + 1), SIZE + 1
    while low < high:
        middle = (low + high) // 2
        got = rows[middle * width:middle * width + SIZE]
        if got == sign:
            return _kinds[rows[middle * width + SIZE]]
        if got < sign:
            low = middle + 1
        else:
            high = middle
    return ""


def code(goal):

    words = key(goal)
    if words in _found:
        return _found[words]
    _load()
    answer = _find(_exact, mark(words))
    if not answer and len(words) >= NEAR_FROM:
        close = {_find(_near, mark(words, True))}                              # 少讀一個字：它就是某一句少一個字的樣子
        for at in range(len(words)):
            short = words[:at] + words[at + 1:]
            close.add(_find(_exact, mark(short)))                              # 多讀一個字：拿掉它就是原句
            close.add(_find(_near, mark(short, True)))                         # 讀錯一個字：兩邊拿掉同一個位置就一樣了
        close.discard("")
        answer = close.pop() if len(close) == 1 else ""
    if len(_found) > 400:
        _found.clear()
    _found[words] = answer
    return answer


def sort(goal):
    """這一步是哪一類（照「最後要做到什麼」分：走到對話的人旁邊再對話，算對話）。goal 是任務追蹤上這一步的字，可以還沒折過。
    對照表查不到的看動詞，只是照字面猜：拿整張對照表來驗，動詞猜的只有兩成多和遊戲資料一樣，所以猜的不拿來縮短時限。"""
    found = code(goal)
    if found:
        return NAMES[found.lstrip("w")[0]]
    words = key(goal)
    for kind, verbs in _VERBS:
        if verbs.search(words):
            return kind
    return OTHER


def indoor(goal):
    """對照表說這一步的目標在室內（博物館、飯店這種）：遊戲的「前往」常常送不進去。查不到是 False。"""
    return code(goal).endswith("i")


def limit(goal):
    """這一步在大世界多久沒進展算卡住（秒）。對照表查得到才照類別；有標記要先走過去的，至少給走路的時間。查不到的照舊。"""
    found = code(goal)
    if not found:
        return LIMIT[OTHER]
    seconds = LIMIT[NAMES[found.lstrip("w")[0]]]
    return max(seconds, LIMIT[WALK]) if found.startswith("w") else seconds

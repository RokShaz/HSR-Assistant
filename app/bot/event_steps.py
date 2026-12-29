"""共用的活動畫面判斷。只用 OCR 的實際位置，沒有固定的關卡或按鈕座標。"""
import re
import unicodedata

from . import words as W
from .words import fold


LOCKED = W.Words("未解鎖", "尚未解鎖", "未開放", "尚未開放", "即將開放", "已結束", "不可挑戰", "已鎖定")
NOT_READY = W.Words("已領取", "已領完", "未達成", "未完成", "不可領取", "未通關", "未解鎖")
CLEARED = W.Words("已通關", "已達成", "已完成", "已領取", "已挑戰")
CLOCK = re.compile(r"(?<!\d)\d{1,3}:\d{2}(?::\d{2})?(?!\d)")
BIRDS = fold("摺紙小鳥對對碰")
STEPS = re.compile(r"^(?:剩余|可用)?步数:?([1-9][0-9]?)$")
PAUSED = W.Words("對手回合", "對方回合", "等待對手", "匹配中", "暫停", "操作說明", "教學", "商店", part=True)
ALIASES = {
    fold("上骰了！戰力黨！"): fold("擲骰吧！戰力黨！"),
    fold("又上骰了！戰力黨！"): fold("繼續擲骰！戰力黨！"),
}


def canonical(title):
    """只有明確的地區譯名才共用攻略及不玩設定。"""
    key = fold(title or "")
    exact = ALIASES.get(key)
    if exact:
        return exact
    # 清單會在正式活動名後接「新賽季／常駐挑戰」等字樣。別名也要保留後綴，
    # 否則只要換區服譯名再加賽季，專屬回合防護就會退回通用試按。
    for alias, name in sorted(ALIASES.items(), key=lambda item: len(item[0]), reverse=True):
        if key.startswith(alias):
            return name + key[len(alias):]
    return key


def is_birds(title):
    """清單可在正式活動名後附復刻或賽季名稱，仍須使用小鳥棋盤防護。"""
    return canonical(title).startswith(BIRDS)


def excluded(title, names):
    """使用者排除正式活動名時，同一活動的賽季後綴也排除；相似續篇仍分開。"""
    key = canonical(title)
    return any((name := canonical(known)) and (key == name or key.startswith(name)) for known in names)


def bird_steps(view):
    counts = [int(hit[1]) for t in view.texts if (hit := STEPS.fullmatch(fold(t.text)))]
    return counts[0] if len(counts) == 1 else None


# 只接受該活動內同時看到的階段和動作。不能將「擲骰」套用到其他棋盤或重擲。
_DICE = (re.compile("我方回合|你的回合|我的回合"), {"掷骰", "投骰"})
_BAR = (re.compile("调酒|调制饮品|惊梦酒吧"), {"接待客人"})
_FARM = (re.compile("农田|成熟作物"), {"收成", "收获作物"})
_ROUND = re.compile(r"第[1-4一二三四]场(?:战斗)?")
_LEAGUE = (_ROUND, {"抽选对手", "下一场挑战"})
_FINAL = (re.compile("预热(?:阶段|赛)?(?:完成|结束|成功)"), {"进入决赛", "前往决赛"})
TURNS = {
    fold("擲骰吧！戰力黨！"): _DICE,
    fold("繼續擲骰！戰力黨！"): _DICE,
    fold("杯中逸事"): _BAR,
    fold("黃金迷境大飯店"): _FARM,
    fold("磐岩鎮超級聯賽"): _LEAGUE,
    fold("星際和平盛典：成名之路"): _FINAL,
}


def turn_rule(title):
    """活動清單可能在正式名稱後附上賽季；選最長的已知活動名，不能退回通用試按。"""
    key = canonical(title)
    exact = TURNS.get(key)
    if exact:
        return exact
    matches = [(len(name), rule) for name, rule in TURNS.items() if name in key]
    return max(matches, default=(0, None))[1]


_DICE_OTHER = {"对手回合", "对方回合"}


def dice_phase(view, rule):
    """只有擲骰活動的單一精確回合標記可作為轉移證據。"""
    if rule is not _DICE:
        return None
    marks = [fold(t.text) for t in view.texts
             if _DICE[0].fullmatch(fold(t.text)) or fold(t.text) in _DICE_OTHER]
    if len(marks) != 1:
        return None
    return "other" if marks[0] in _DICE_OTHER else "own"


def is_dice_rule(rule):
    return rule is _DICE


def is_latched_rule(rule):
    """接待與收成要等按鈕清楚消失後才能再做；聯賽、決賽有自己的階段證據。"""
    return rule in (_BAR, _FARM)


def league_phase(view, rule):
    """聯賽只以唯一場次標記換場；中文與數字場次要視為同一場。"""
    if rule is not _LEAGUE:
        return None
    marks = [fold(t.text) for t in view.texts if _ROUND.fullmatch(fold(t.text))]
    if len(marks) != 1:
        return None
    number = marks[0][1]
    return int(number) if number.isdigit() else {"一": 1, "二": 2, "三": 3, "四": 4}[number]


def is_league_rule(rule):
    return rule is _LEAGUE


def is_final_rule(rule):
    return rule is _FINAL


def turn_button(view, rule):
    marker, buttons = rule
    marks = [fold(t.text) for t in view.texts if marker.fullmatch(fold(t.text))]
    hits = [t for t in view.texts if t.h > 13 * view.layout.unit and fold(t.text) in buttons
            and t.x > view.w * .5 and t.y > view.h * .5]
    if len(marks) != 1 or len(hits) != 1:
        return None
    if marker is _ROUND and fold(hits[0].text) == "下一场挑战" and marks[0][1] in "4四":
        return None
    return hits[0]


def page_key(view):
    """倒數不重設重試次數，保留關卡編號、回合和分數。"""
    words = (fold(CLOCK.sub("", unicodedata.normalize("NFKC", t.text))) for t in view.texts)
    return "".join(sorted(key for key in words if len(key) >= 3))[:160]


def unavailable(view, button):
    """只看這顆鈕左邊同列的狀態。已通關仍可領獎，未達成仍可挑戰。"""
    key = fold(button.text)
    claim = W.takes(key)
    if not claim and not W.starts(key):
        return False
    disallow = NOT_READY if claim else CLEARED
    u = view.layout.unit
    for t in view.texts:
        if not (0 < button.x - t.x < 390 * u and abs(t.y - button.y) <= 18 * u):
            continue
        status = fold(t.text)
        if not (LOCKED.match(status) or disallow.match(status)):
            continue
        if not any(t.x < other.x < button.x and abs(other.y - button.y) <= 18 * u
                   and (W.takes(fold(other.text)) or W.starts(fold(other.text))) for other in view.texts):
            return True
    return False

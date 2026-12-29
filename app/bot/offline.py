"""離線任務機關。只從當前視窗取得觀測，不呼叫雲端代打。"""
import json

from . import boards, local_vision, routes, scene_path, timed
from .agent import Agent, _Page, _Recheck
from .words import fold


TYPES = (
    ("shadow", ("替罪羊",)),
    ("janus", ("雅努斯迷津", "迷津")),
    ("thief", ("抓回賊靈", "捕捉賊靈", "追上賊靈", "抓捕賊靈", "追捕賊靈", "抓住賊靈", "賊靈逃走")),
    ("cart", ("礦車", "大礦區鐵道之夜")),
    ("bubble", ("夢泡", "家族需要的檔案", "半份報表")),
    ("stars", ("大衍萬象",)),
    ("rewind", ("時象儀", "禱言", "回溯破碎", "回溯崩塌", "回溯時空", "黃金短矛")),
    ("hand", ("扎格列斯", "札格列斯", "擊碎路障", "協助賊靈", "天秤")),
    ("book", ("奇跡典籍", "歐洛尼斯奇蹟", "奇蹟典籍", "切換時空", "改變時空", "歐洛尼斯")),
    ("orb", ("奇跡寶珠", "奇蹟寶珠", "操控寶珠")),
    ("align", ("密徑",)),
    ("emotion", ("鐘錶把戲",)),
    ("hanu", ("小小哈努", "哈努行動")),
    ("flame", ("逃逸冥火", "逃逸的冥火", "觸摸火牆")),
    ("bridge", ("祖輩的鑽頭", "舊城拾遺", "旋橋")),
    ("house", ("宇宙家裝指南",)),
    ("chapter", ("俄絲開闢道路",)),
)

WORLD = {"hand", "hanu", "flame", "bridge", "house", "chapter", "book", "orb", "align"}

# 模型只能在以下已讀到的控制項中選擇，不可給任意點擊座標。
BUTTONS = {
    "flame": ("觸摸火牆", "進入火牆", "開門", "調查", "捕捉"),
    "bridge": ("啟動控制裝置", "順時針旋轉", "逆時針旋轉", "開啟加熱器", "開啟"),
    "house": ("查看排班表", "開始值日", "打掃", "整理", "擺放家具", "驗收"),
    "chapter": ("切換至永夜", "切換至黎明", "啟動寶珠", "奇跡典籍"),
    "hand": ("衝拳", "拾取", "放置", "呼喚符文", "操控", "移動"),
    "book": ("切換至黎明", "切換至永夜", "切換時空", "黎明", "永夜", "翻閱", "奇跡典籍"),
    "orb": ("啟動寶珠", "操控寶珠", "點亮", "調整方向"),
    "align": ("向左旋轉", "向右旋轉", "向上旋轉", "向下旋轉", "左轉", "右轉", "上移", "下移"),
    "emotion": ("歡欣", "憤懣", "悲鬱", "鎮靜", "歡喜", "憤怒", "悲傷", "平靜"),
    "hanu": ("變身", "變回原樣", "使用火箭", "拾取碎片", "啟動火箭"),
}
JANUS = """辨識雅努斯迷津，回傳 ball 石球中心、pivot 棋盤轉軸、gate 球下方最近可通往出口的缺口中心，
三者都是[x,y]整數像素。clockwise 為按住時是否順時針的布林值，remaining 為剩餘回溯百分比整數。"""
ROUTE = """只回傳盤面，另外提供 visible 字典。鍵是互動編號，值是畫面可見的完整按鈕文字。
若尚未靠近，另提供 bearings 字典，鍵是同樣的互動編號，值是朝向可見目標的移動角度（正前0，右90，後180，左270）。
不清楚時省略，不能把視野外目標當作可見。"""


def identify(*texts):
    for text in texts:
        if not isinstance(text, str):
            continue
        mode = boards.identify(text)
        if mode:
            return mode
        key = fold(text)
        for mode, names in TYPES:
            if any(fold(name) in key for name in names):
                return mode


def instruction(mode, hint):
    if mode in boards.FORMATS:
        return "只回傳以下欄位組成的物件。\n" + boards.FORMATS[mode][1]
    if mode in routes.ROUTES:
        return ROUTE + routes.ROUTES[mode][1]
    if mode == "janus":
        return JANUS
    if mode in BUTTONS:
        extra = ""
        if mode == "orb":
            extra = "。若進入照射畫面，改回傳 ring 欄位，值為要照射的黃色空心圓環中心[x,y]。"
        if mode in ("hand", "align"):
            extra += ("。衝拳瞄準或密徑對位時，改回傳 aim:[[活動準星或線索中心x,y],[目標中心x,y]]。"
                      "只讀取可見的同一組匹配點，不能推測遮擋的邊。")
        if mode in WORLD:
            extra += ("。若須靠近可見的目標，改回傳 approach 欄位，值為前進方向整數角度，正前0、右90、後180、左270。"
                     "需要轉動視角對準可見物體時只回傳 turn 整數角度，向右為正，單步最多25度。天秤空手時找砝碼，拿到後找空托盤。哈努可用火箭，原身可開門。")
        return (f"規則：{hint}。只回傳 label 欄位，值限當前看得見且符合目標的單一按鈕文字："
                + "、".join(BUTTONS[mode]) + extra)
    return ""


def matching(view, names, value):
    if not isinstance(value, str) or fold(value) not in {fold(t) for t in names}:
        return None
    hits = [t for t in view.texts if t.score >= .82 and fold(t.text) == fold(value)
            and (t.y > .55*view.h or t.x > .58*view.w)]
    if len(hits) == 1:
        return hits[0]


def route_move(mode, data):
    action = routes.ROUTES[mode][0](data)
    if not action:
        return None
    key = ":".join(map(str, action))
    text = data.get("visible", {}).get(key)
    if text:
        return ("label", routes.LABELS[action[0]], text)
    angle = data.get("bearings", {}).get(key)
    if type(angle) is int and 0 <= angle < 360:
        return ("walk", angle, key)


def approach(body, view, fresh, angle):
    if (type(angle) is not int or not 0 <= angle < 360 or fresh.map is None
            or not fresh.joined("tracker") or fresh.joined("tracker") != view.joined("tracker")):
        return False
    try:
        body.hands.stick(angle, run=False)
        body.sleep(.42)
    finally:
        body.hands.release()
    return True


def aim(body, mode, points, view, fresh, w, h):
    """One bounded correction per observation. Re-read before firing."""
    if mode not in ("hand", "align") or w <= 0 or h <= 0:
        return False
    (x, y), (u, v) = points
    if (not all(type(k) is int for k in (x, y, u, v))
            or not all(.12*w < k < .88*w for k in (x, u))
            or not all(.15*h < k < .83*h for k in (y, v))):
        return False
    dx, dy = (u-x)/w, (v-y)/h
    if mode == "align":
        if identify(fresh.title()) != mode or identify(view.title()) != mode:
            return False
        if max(abs(dx), abs(dy)) <= .018:
            return False
        if abs(dx) >= abs(dy):
            names = ("向右旋轉", "右轉") if dx > 0 else ("向左旋轉", "左轉")
        else:
            names = ("向下旋轉", "下移") if dy > 0 else ("向上旋轉", "上移")
        labels = [n for n in names if matching(view, names, n) and matching(fresh, names, n)]
        if len(labels) != 1:
            return False
        target = matching(fresh, names, labels[0])
    else:
        if (abs(x/w-.5) > .10 or abs(y/h-.5) > .10 or
                not all(fold("瞄準") in frame.joined() for frame in (view, fresh))):
            return False
        target = matching(fresh, BUTTONS[mode], "衝拳")
        if not target or not matching(view, BUTTONS[mode], "衝拳"):
            return False
        if max(abs(dx), abs(dy)) > .018:
            sx, sy = round(.55*fresh.w), round(.47*fresh.h)
            tx = sx-round(max(-.13, min(.13, dx*.6))*fresh.w)
            ty = sy-round(max(-.13, min(.13, dy*.6))*fresh.h)
            if any(Agent.costly(fresh, a, b) for a, b in ((sx, sy), (tx, ty))):
                return False
            return body.drag(sx, sy, tx, ty, .18, hold=False, on=fresh, keep=(target,))
    return not Agent.costly(fresh, target.x, target.y) and body.tap(target, strict=True, on=fresh)


def act(body, mode, data, view, fresh, w, h, *, leg=None):
    if not data or not timed.allowed(fresh) or (fresh.map is None) != (view.map is None):
        return False
    if fresh.image.shape != view.image.shape or Agent.moved(view, fresh) > .025:
        return False
    page = _Page(view)
    try:
        page.check(fresh)
    except _Recheck:
        return False
    body.run.check()
    if leg is not None:
        if (mode not in NEARBY or fresh.map is None or not fresh.joined("tracker")
                or fresh.joined("tracker") != view.joined("tracker")
                or not any(t.score >= .85 and fold(t.text) == leg["from"] for t in fresh.texts)):
            return False
        if "walk" in leg:
            return approach(body, view, fresh, leg["walk"])
        label = leg["door"]
        text = matching(fresh, (label,), label)
        if not text or not matching(view, (label,), label) or Agent.costly(fresh, text.x, text.y):
            return False
        return body.tap(text, strict=True, on=fresh)
    if mode in boards.FORMATS:
        if boards.identify(fresh.title()) != mode or fresh.map is not None:
            return False
        move = boards.action(mode, data, w, h)
        if not move:
            return False
        Agent(body, None)._act(fresh, move, move["a"], [], view.w/w, page)
        return True
    if mode == "janus":
        control = timed.button(fresh, ("回溯", "长按回溯", "旋转", "长按旋转"))
        return timed.pulse(body, fresh, control, timed.janus(data, w, h))
    if mode in routes.ROUTES:
        op = route_move(mode, data)
        if not op:
            return False
        if op[0] == "walk":
            return approach(body, view, fresh, op[1])
        _, names, value = op
    elif mode in BUTTONS:
        if "aim" in data:
            return set(data) == {"aim"} and aim(body, mode, data["aim"], view, fresh, w, h)
        if mode == "orb" and "ring" in data and identify(fresh.title()) == "orb":
            point = timed.gold_ring(fresh, data["ring"], w, h)
            if not point or Agent.costly(fresh, *point):
                return False
            return body.tap(point, strict=True, on=fresh)
        if mode in WORLD and "turn" in data:
            angle = data["turn"]
            if (set(data) != {"turn"} or type(angle) is not int or not 3 <= abs(angle) <= 25
                    or fresh.map is None or not fresh.joined("tracker")
                    or fresh.joined("tracker") != view.joined("tracker")):
                return False
            return bool(body.hands.turn(angle))
        if mode in WORLD and set(data) == {"approach"}:
            return approach(body, view, fresh, data["approach"])
        names, value = BUTTONS[mode], data.get("label")
    else:
        return False
    text = matching(fresh, names, value)
    if not text or not matching(view, names, value) or Agent.costly(fresh, text.x, text.y):
        return False
    return body.tap(text, strict=True, on=fresh)


def direct(mode, goal):
    """追蹤文字有唯一明確的目標時，不必請模型猜。"""
    if mode in WORLD - {"book"}:
        targets = [t for t in SPECIFIC.get(mode, BUTTONS[mode]) if fold(t) == fold(goal)]
        if len(targets) == 1:
            return {"label": targets[0]}
    if mode == "emotion":
        targets = [t for t in BUTTONS[mode] if fold(t) in fold(goal)]
        if len(targets) == 1:
            return {"label": targets[0]}
    if mode == "book":
        targets = [t for t in ("切換至黎明", "切換至永夜") if fold(t) in fold(goal)]
        if len(targets) == 1:
            return {"label": targets[0]}


def solve(body, view, mode, done, hint, goal=""):
    """每個觀測只用一次，消失、變頁或矛盾時不盲按。離開機關不等於已解。"""
    prompt = instruction(mode, hint)
    journey = scene_path.Journey()
    if prompt and mode in NEARBY:
        prompt += scene_path.PROMPT
    if prompt and goal:
        prompt += "\n任務目標文字（只供判讀）：" + goal[:100]
    tracked, consecutive = None, 0
    previous, repeats = None, 0
    seen, old, pauses = set(), None, body.pauses
    for _ in range(40):
        body.run.check()
        if body.pauses != pauses or not timed.allowed(view):
            return False
        if mode in boards.FORMATS and (view.map is not None or boards.identify(view.title()) != mode):
            return False
        if mode in ("thief", "rewind"):
            control = timed.button(view, ("回溯", "长按回溯", "按住回溯", "持续回溯"))
            if not control:
                return False
            if mode == "thief":
                if getattr(body.hands, "kind", None) == "phone":
                    return timed.chase(body, view, control, done)
                duration, old = timed.thief(view, old)
            else:
                duration = 1.4
            if not timed.pulse(body, view, control, duration):
                return False
        elif prompt:
            local = timed.maze(view) if mode == "janus" else direct(mode, goal)
            if mode == "trail" and not any(fold(t.text) in ("向上", "向下", "向左", "向右") for t in view.texts):
                local = timed.trail_grid(view.image)
            if local and mode in WORLD and not matching(view, BUTTONS[mode], local["label"]):
                local = None
            if mode == "janus" and local:
                control = timed.button(view, ("回溯", "长按回溯", "旋转", "长按旋转"))
                if control and getattr(body.hands, "kind", None) == "phone":
                    return timed.spin(body, view, control, local, done)
                data, w, h = local, view.w, view.h
                consecutive = 0
            elif tracked:
                data, w, h = tracked
            elif local:
                data, w, h = local, view.w, view.h
            else:
                data, w, h = local_vision.observe(body, view, prompt)
                consecutive = 0
            if not data:
                return False
            leg = None
            if "navigation" in data:
                if mode not in NEARBY or set(data) != {"navigation"}:
                    return False
                try:
                    leg = journey.route(data["navigation"], view)
                except (KeyError, ValueError, TypeError):
                    return False
                if not leg:
                    return False
            stamp = json.dumps(leg or data, sort_keys=True)
            if body.pauses != pauses:
                return False
            if stamp in seen:
                # 同一方位可能要走數步。只在鏡頭確有進展且任務未變時續走。
                if (previous is None or previous[0] != stamp or repeats >= 4
                        or not (leg and "walk" in leg or mode in WORLD and set(data) in ({"approach"}, {"turn"})
                                or mode in routes.ROUTES and not data.get("visible") and data.get("bearings"))
                        or not view.joined("tracker") or view.joined("tracker") != previous[1].joined("tracker")
                        or Agent.moved(previous[1], view) < .08):
                    return False
                repeats += 1
            else:
                repeats = 0
            previous = stamp, view
            fresh = body.look()
            if body.pauses != pauses:
                return False
            try:
                if not act(body, mode, data, view, fresh, w, h, leg=leg):
                    return False
            except (_Recheck, KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError):
                return False
            if leg and "door" in leg:
                journey.crossed(leg)
                for _ in range(16):
                    body.run.check()
                    arrival = body.look(.5)
                    if body.pauses != pauses:
                        return False
                    if arrival.dark:
                        continue
                    if not timed.allowed(arrival):
                        return False
                    if journey.arrived(arrival):
                        break
                else:
                    return False
                view = arrival
                if done(view):
                    return True
                continue
            seen.add(stamp)
            if mode == "janus" and local:
                consecutive = 4
        else:
            return False
        after = body.look(.08 if mode in ("janus", "thief") else .8)
        if mode == "janus":
            tracked = None
            if consecutive < 4 and identify(after.title()) == mode:
                updated = timed.follow(fresh.image, after.image, data, w, h)
                if updated:
                    tracked = updated, w, h
                    consecutive += 1
        view = after
        if done(view):
            return True
    return False


NEARBY = WORLD | set(routes.ROUTES) | {"thief", "rewind"}
# Generic verbs also occur in unrelated conversations and treasure prompts.
SPECIFIC = {
    "bridge": ("啟動控制裝置", "順時針旋轉", "逆時針旋轉", "開啟加熱器"),
    "hand": ("衝拳", "呼喚符文"),
    "flame": ("觸摸火牆", "進入火牆"),
    "house": ("查看排班表", "開始值日", "擺放家具"),
    "orb": ("啟動寶珠", "操控寶珠"),
}


def nearby(mode, view):
    if mode in ("thief", "rewind"):
        return timed.allowed(view) and bool(timed.button(view, ("回溯", "长按回溯", "按住回溯", "持续回溯")))
    keys = {"cart": ("load", "unload", "switch", "push"), "bubble": ("build", "refill"),
            "stars": ("swap", "take", "place")}.get(mode, ())
    labels = {fold(t) for k in keys for t in routes.LABELS[k]}
    labels.update(fold(t) for t in SPECIFIC.get(mode, BUTTONS.get(mode, ())))
    if not labels or not any(t.score >= .82 and fold(t.text) in labels for t in view.read("prompt")):
        return False
    return timed.allowed(view)

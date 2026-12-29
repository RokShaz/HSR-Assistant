from collections import deque

import numpy as np

from . import words as W
from .body import PlayerDecision
from .words import fold

# 同時符合題幹所有線索才作答。選項順序會變，不能記位置。
QUIZ = (
    (("質數", "自然數"), ("一樣多", "兩者一樣多")),
    (("幾輛", "輪子"), ("14輛", "14", "十四輛")),
    (("初雪", "牡丹", "太陽花"), ("162",)),
    (("誰", "偷", "車輪"), ("埃里克", "埃裏克")),
    (("三人", "誰是騙子"), ("菲利普",)),
    (("8848",), ("6",)),
    (("紙花", "猜", "誰"), ("尤利安",)),
    (("桑博", "哪扇門"), ("打開金門", "金門")),
    (("藻類", "蓄水池", "一半"), ("第二十九天", "第29天", "29天", "二十九天")),
)


def answer(view, safe):
    taken = {id(t) for t, _ in view.options}
    prompt = "".join(fold(t.text) for t in view.texts if id(t) not in taken and t.score >= .75)
    matches = [answers for clues, answers in QUIZ if all(fold(c) in prompt for c in clues)]
    if not matches:
        return None
    if len(matches) == 1:
        keys = {fold(a) for a in matches[0]}
        found = [t for t, kind in safe if kind != "leave" and fold(t.text) in keys]
        if len(found) == 1 and found[0].score >= .8:
            return found[0]
    raise PlayerDecision("認到教育部的題目，但無法確認唯一答案，請你選")


ZERO = (0, 0, 0)


def add(state, step):
    return tuple((a + b) % 6 for a, b in zip(state, step))


def plan(state, modes, selected):
    """廣度優先搜尋，切換也是一步。最多 216 種角度 × 3 種選圈。"""
    queue = deque([(state, selected, "")])
    seen = {(state, selected)}
    while queue:
        angles, i, path = queue.popleft()
        if angles == ZERO:
            return path
        for new, k, action in ((add(angles, modes[i]), i, "R"),
                               (angles, (i + 1) % len(modes), "S")):
            if (new, k) not in seen:
                seen.add((new, k))
                queue.append((new, k, path + action))
    return None


def axes(image):
    """正視置中的三圈，從九點鐘開始每隔 60 度取樣。每圈只接受一條連續亮軸。"""
    h, w = image.shape[:2]
    angles = np.arange(6)[:, None, None] * np.pi / 3
    radius = np.linspace(.105, .375, 90)[None, :, None] * h
    offset = np.arange(-3, 4)[None, None, :] * h / 720
    x = w / 2 - radius * np.cos(angles) + offset * np.sin(angles)
    y = h / 2 - radius * np.sin(angles) - offset * np.cos(angles)
    if x.min() < 0 or x.max() >= w - 1:
        return None
    r, g, b = image[np.rint(y).astype(int), np.rint(x).astype(int)].astype(np.int16).transpose(3, 0, 1, 2)
    lit = (r > 175) & (r > g + 22) & (g > b + 35)
    lit[0] = (b[0] > 165) & (b[0] > r[0] + 50) & (g[0] > r[0] + 25)
    lines = (lit.sum(axis=2) >= 3).reshape(6, 3, 30)
    votes = lines.sum(axis=2)
    result = []
    for ring, counts in enumerate(votes.T):
        best = int(counts.argmax())
        if counts[best] < 10 or np.sort(counts)[-2] > 5:
            return None
        if np.convolve(lines[best, ring], np.ones(10), mode="valid").max() < 8:
            return None
        result.append(best)
    return tuple(result)


def blocked(view):
    if view.map is not None or view.fighting or view.dark or view.dim or view.more or view.options:
        return True
    whole = view.joined()
    return (view.lesson
            or W.priced(view.texts) or W.consent(whole, "") or W.event_cost(whole, view.texts)
            or W.RESTRICTED.match(whole) or W.asks_to_pay("".join(t.text for t in view.texts))
            or any(s in whole for s in ("确认", "确定", "取消", "重置", "退出", "购买", "消耗")))


def panel(view):
    if blocked(view) or "引航罗盘" not in view.title():
        return None
    buttons = {}
    for key, labels in (("R", ("旋转", "转动")), ("S", ("切换", "切换转盘", "切换罗盘"))):
        hits = [t for t in view.texts if t.y > .55 * view.h and fold(t.text) in labels]
        if len(hits) != 1 or hits[0].score < .82:
            return None
        buttons[key] = hits[0]
    return buttons


def solve_compass(body, view):
    """先各轉一次量出連動方向與步長。點擊後核對預期，失配立即丟掉計畫。"""
    modes, selected = [], 0
    state = axes(view.image)
    for _ in range(24):
        buttons = panel(view)
        if not buttons or state is None or state == ZERO:
            return
        if selected == len(modes):
            action = "R"
        elif len(modes) < 3:
            action = "S"
        else:
            route = plan(state, modes, selected)
            if not route:
                return
            action = route[0]
        check = body.look(.25)
        fresh = panel(check)
        if not fresh or axes(check.image) != state:
            return
        body.run.check()
        if not body.tap(fresh[action], strict=True, on=check, keep=(fresh["S" if action == "R" else "R"],)):
            return
        view = body.look(1.1)
        if not panel(view):
            return
        after = axes(view.image)
        if after is None:
            return
        if action == "S":
            if after != state:
                return
            selected = (selected + 1) % 3
        elif after == state:
            return
        elif selected == len(modes):
            modes.append(tuple((b - a) % 6 for a, b in zip(state, after)))
        elif after != add(state, modes[selected]):
            return
        state = after

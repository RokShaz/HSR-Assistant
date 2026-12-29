"""Single-quest route memory. A plan never authorizes a tap on its own."""
from collections import deque
from .words import fold


PROMPT = """
跨房間、樓層或時空時，可只回傳 navigation 物件。欄位 scene 為目前可讀的地名，goal 為任務目的地名，
links 為地圖明示的單向連結 [[起點名,終點名],...]，exits 為當前可見出口
[[通往地名,完整互動文字或null,朝向整數角度或null],...]。朝向正前0、右90、後180、左270。
已靠近時只填互動文字，未靠近時只填朝向。不可推測看不到的路。抵達目的地後改回傳原機關觀測。
"""
DOORS = ("進入", "前往", "通過", "開門", "乘坐電梯", "上樓", "下樓", "搭乘升降梯",
         "穿過", "穿過鏡子", "通過夢泡橋", "進入火牆", "使用火箭", "切換至黎明", "切換至永夜")


def name(value):
    if not isinstance(value, str) or not 2 <= len(value) <= 32 or not fold(value):
        raise ValueError("地點不完整")
    return fold(value)


class Journey:
    def __init__(self):
        self.links = {}
        self.goal = self.scene = self.pending = None
        self.visits = {}

    def route(self, raw, view):
        if not isinstance(raw, dict) or view.map is None:
            return None
        here, goal = name(raw["scene"]), name(raw["goal"])
        if here == goal or self.goal not in (None, goal) or not view.joined("tracker"):
            return None
        if not any(t.score >= .85 and here == fold(t.text) for t in view.texts):
            return None
        if self.pending and here != self.pending:
            return None
        if self.scene and not self.pending and here != self.scene:
            return None
        self.scene, self.goal, self.pending = here, goal, None
        links, exits = raw["links"], raw["exits"]
        if not isinstance(links, list) or len(links) > 96 or not isinstance(exits, list) or len(exits) > 12:
            return None
        for edge in links:
            if not isinstance(edge, list) or len(edge) != 2:
                return None
            a, b = map(name, edge)
            self.links.setdefault(a, set()).add(b)
        visible = {}
        for target, label, angle in exits:
            dest = name(target)
            if dest in visible or dest == here:
                return None
            self.links.setdefault(here, set()).add(dest)
            visible[dest] = label, angle
        if len(self.links) > 64:
            return None
        # Only visible first edges may initiate movement. A route is re-planned
        # after every crossing, including return paths through a previous room.
        queue = deque([(here, None)])
        seen = {here}
        while queue:
            node, first = queue.popleft()
            if node == goal:
                label, angle = visible[first]
                if label is None and type(angle) is int and 0 <= angle < 360:
                    return {"walk": angle, "from": here, "to": first}
                if angle is not None or not isinstance(label, str):
                    return None
                allowed = {fold(t) for t in DOORS} | {fold(t)+first for t in ("前往", "進入", "通往")}
                if fold(label) not in allowed or self.visits.get((here, first), 0) >= 2:
                    return None
                return {"door": label, "from": here, "to": first}
            for nxt in sorted(visible if node == here else self.links.get(node, ())):
                if nxt not in seen:
                    seen.add(nxt)
                    queue.append((nxt, first or nxt))
        return None

    def crossed(self, move):
        edge = move["from"], move["to"]
        self.visits[edge] = self.visits.get(edge, 0) + 1
        self.pending = move["to"]

    def arrived(self, view):
        return bool(self.pending and view.map is not None and any(
            t.score >= .85 and self.pending == fold(t.text) for t in view.texts))

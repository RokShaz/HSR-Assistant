"""從本機盤面觀測找下一次互動。所有搜尋有界，數字是觀測內的編號。"""
from .boards import check, number, search, seq, cells


def carts(data):
    """軌道用有向邊表示。每條路線包含沿途必須空著的站點及道岔設定。"""
    size = number(data["size"], 33)
    switches = tuple(number(k, 2) for k in seq(data["switches"], 10, 0))
    carts = tuple(sorted((number(node, size), number(full, 2)) for node, full in seq(data["carts"], 4)))
    check(len({i for i, _ in carts}) == len(carts))
    destinations = tuple(sorted((number(node, size), number(full, 2)) for node, full in seq(data["goal"], 4)))
    check(len(carts) == len(destinations) == len({i for i, _ in destinations}))
    ore = cells(data["ore"], size, 0)
    tracks = {}
    for a, b, positions, through in seq(data["tracks"], 64):
        conditions = tuple((number(k, len(switches)), number(v, 2))
                           for k, v in seq(positions, len(switches), 0))
        check(a != b)
        tracks.setdefault(number(a, size), []).append((number(b, size), conditions, cells(through, size, 0)))

    def expand(state):
        vehicles, settings = state
        for k, setting in enumerate(settings):
            yield (vehicles, settings[:k]+(1-setting,)+settings[k+1:]), ("switch", k)
        occupied = {i for i, _ in vehicles}
        for k, (a, full) in enumerate(vehicles):
            rest = vehicles[:k]+vehicles[k+1:]
            if a in ore:
                yield (tuple(sorted(rest+((a, 1-full),))), settings), ("unload" if full else "load", a)
            for b, required, through in tracks.get(a, []):
                if b in occupied or through & occupied or any(settings[i] != v for i, v in required):
                    continue
                yield (tuple(sorted(rest+((b, full),))), settings), ("push", a, b)
    return search((carts, switches), lambda state: state[0] == destinations, expand, 8000)


def bubbles(data):
    """樓面、牆面及天花板分開編號。酒塔補充充能，也會收回已放置的橋。"""
    start, target = number(data["start"], 64), number(data["goal"], 64)
    limit = number(data["limit"], 9)
    initial = number(data["charge"], limit+1)
    towers = cells(data["towers"], 64, 0)
    bridges = cells(data["active"], 16, 0)
    graph = {}
    for a, b, bridge in seq(data["edges"], 128):
        check(bridge is None or type(bridge) is int and 0 <= bridge < 16)
        graph.setdefault(number(a, 64), []).append((number(b, 64), bridge))

    def expand(state):
        here, charge, built = state
        if here in towers and (charge < limit or built):
            yield (here, limit, frozenset()), ("refill", here)
        for there, bridge in graph.get(here, ()):
            if bridge is None or bridge in built:
                yield (there, charge, built), ("cross", here, there)
            elif charge:
                yield (there, charge-1, built | {bridge}), ("build", bridge)
    return search((start, initial, bridges), lambda state: state[0] == target, expand, 6000)


def constellation(data):
    """以交換與空位排列陣基。每次重新讀取玩家手上的物件。"""
    positions = tuple(number(i, 10) for i in seq(data["positions"], 9))
    goal = tuple(number(i, 10) for i in seq(data["goal"], len(positions), len(positions)))
    held = number(data["held"], 10)
    check(sorted(positions+(held,)) == sorted(goal+(0,)))

    def expand(state):
        slots, hand = state
        for k, item in enumerate(slots):
            if item == hand or item == goal[k] and not hand:
                continue
            kind = "swap" if item and hand else "place" if hand else "take"
            yield (slots[:k]+(hand,)+slots[k+1:], item), (kind, k)
    return search((positions, held), lambda state: state == (goal, 0), expand, 12000)


ROUTES = {
    "cart": (carts, """size站點數。carts目前和goal目標皆為[[站號,空0滿1],...]。藍停空車，黃停滿車。
switches逐一道岔的0或1狀態。ore能裝卸的站號陣列。tracks每項為[出發站,停止站,[[道岔號,所需狀態],...],途中必須空的站號陣列]，雙向分開列。
互動編號 switch:道岔號、push:出發站:停止站、load:站號、unload:站號。推車只標站在車後且方向正確的按鈕。"""),
    "bubble": (bubbles, """各牆面分開編號。start目前節點、goal目標、charge剩餘充能、limit上限、
towers酒塔節點陣列、active現有橋號陣列。edges為[起點,終點,橋號或null]陣列，雙向分開列。
互動編號 refill:節點、build:橋號、cross:起點:終點。"""),
    "stars": (constellation, """positions目前各位置陣基編號陣列，goal目標排列，held手上的陣基。陣基從1編號，空位0。
互動編號 take:位置、swap:位置、place:位置。"""),
}

LABELS = {
    "switch": ("切換軌道", "切換道岔", "操作軌道變軌器", "操作變軌器", "切換軌道方向"),
    "push": ("推動礦車", "推動", "推礦車"), "load": ("裝載礦石", "裝載", "裝載礦物"),
    "unload": ("卸載礦石", "卸載", "卸載礦物"),
    "refill": ("取得夢泡", "獲取夢泡", "夢泡酒塔", "獲取夢泡充能", "補充夢泡"),
    "build": ("夢泡聚攏", "凝聚夢泡", "搭建夢泡橋"), "cross": ("通過夢泡橋", "通過"),
    "take": ("拾取", "拿起", "拾取陣基"), "swap": ("交換", "交換陣基"), "place": ("放置", "放置陣基"),
}

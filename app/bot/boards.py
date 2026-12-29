"""任務機關的有限盤面搜尋。輸入是觀測，不是可直接執行的動作。"""
from collections import deque

from .words import fold


def check(ok):
    if not ok:
        raise ValueError("盤面資料不足")


def number(n, end):
    check(type(n) is int and 0 <= n < end)
    return n


def seq(items, limit, least=1):
    check(isinstance(items, list) and least <= len(items) <= limit)
    return items


def cells(items, end, least=1):
    result = frozenset(number(i, end) for i in seq(items, end, least))
    check(len(result) == len(items))
    return result


def search(start, solved, expand, limit=12000):
    """只保留最短解第一步，重新觀測後再走。"""
    queue = deque([(start, None)])
    seen = {start}
    while queue:
        state, first = queue.popleft()
        if solved(state):
            return first
        for new, command in expand(state):
            if new not in seen:
                if len(seen) >= limit:
                    return None
                seen.add(new)
                queue.append((new, first or command))
    return None


def projection(blocks, n):
    return (frozenset(i % n + (i // (n*n))*n for i in blocks),
            frozenset(i // n for i in blocks))


def twist(blocks, layer, sign):
    """軸依序 x,y,z。花紋用 ±1,±2,±3 表示法向量，0 表示素面。"""
    axis, side = divmod(layer, 2)
    a, b = (axis+1) % 3, (axis+2) % 3
    out = []
    for i, normal in blocks:
        p = [i & 1, (i >> 1) & 1, i >> 2]
        if p[axis] == side:
            p[a], p[b] = (1-p[b], p[a]) if sign == 1 else (p[b], 1-p[a])
            if normal and abs(normal)-1 in (a, b):
                normal = (1 if normal > 0 else -1)*sign*((b+1) if abs(normal)-1 == a else -(a+1))
        out.append((p[0]+2*p[1]+4*p[2], normal))
    return tuple(sorted(out))


def targets(data, n):
    return cells(data["xz"], n*n), cells(data["yz"], n*n)


def cube(data):
    goal = targets(data, 2)
    blocks = cells(data["blocks"], 8)
    def marks(key):
        pairs = seq(data[key], len(blocks), 0)
        result = {number(i, 8): number(v+3, 7)-3 for i, v in pairs if type(v) is int and v}
        check(len(result) == len(pairs))
        return result
    initial, final = marks("marks"), marks("goalMarks")
    check(initial.keys() <= blocks and len(initial) == len(final))
    start = tuple(sorted((i, initial.get(i, 0)) for i in blocks))
    knobs = seq(data["layers"], 6, 6)
    selected = number(data["selected"], 6)
    plus = seq(data["plus"], 6, 6)
    check(all(type(v) is int and v in (-1, 1) for v in plus))

    def solved(state):
        return (projection([i for i, _ in state], 2) == goal
                and {i: v for i, v in state if v} == final)

    def expand(state):
        for layer in [selected] + [k for k in range(6) if k != selected]:
            for sign in (1, -1):
                button = knobs[layer] if selected != layer else data["right" if sign == plus[layer] else "left"]
                yield twist(state, layer, sign), (button,)
    return search(start, solved, expand, 5000)


def stack(data):
    n = number(data["n"], 5)
    check(n >= 2)
    goal = targets(data, n)
    start = cells(data["blocks"], n**3)
    count = number(data["remaining"], 13)
    # 只擴充已存在方塊的鄰面。虛影尚未出現時先點起點。
    def expand(state):
        if len(state)-len(start) >= count:
            return
        for i in sorted(state):
            for step in (1, n, n*n):
                for j in (i-step, i+step):
                    if (0 <= j < n**3 and i//(n*step) == j//(n*step) and j not in state
                            and j % n + j//(n*n)*n in goal[0] and j//n in goal[1]):
                        yield state | {j}, (i, j)
    edge = search(start, lambda s: projection(s, n) == goal, expand, 3000)
    if edge:
        i, j = edge
        if data["selected"] == i:
            return (data["ghost"][str(j)],)
        return (data["centres"][str(i)],)


def tablet(data, exact=False):
    """每個微小格是一個位元。算碑用異或，築夢拼圖不可重疊。"""
    def bits(items):
        return sum(1 << i for i in cells(items, 256, 0))
    goal, base = bits(data["goal"]), bits(data["base"])
    pieces = []
    for piece in seq(data["pieces"], 10):
        options = [(bits(mask), point) for mask, point in seq(piece["options"], 64)]
        check(all(mask for mask, _ in options))
        pieces.append((piece["from"], options))
    pieces.sort(key=lambda p: len(p[1]))
    union = [0] * (len(pieces)+1)
    for i in reversed(range(len(pieces))):
        union[i] = union[i+1]
        for mask, _ in pieces[i][1]:
            union[i] |= mask
    failed = set()
    budget = 80000

    def solve(i, state, first):
        nonlocal budget
        if (state ^ goal) & ~union[i] or (i, state) in failed:
            return None
        if i == len(pieces):
            return first
        start, options = pieces[i]
        for mask, end in options:
            budget -= 1
            if budget < 0:
                return None
            if exact and (state & mask or mask & ~goal):
                continue
            found = solve(i+1, state ^ mask, first or (start, end))
            if found:
                return found
        failed.add((i, state))
    return solve(0, base, None)


def path(tiles, start, end, width):
    if start not in tiles or end not in tiles:
        return False
    seen, todo = {start}, [start]
    while todo:
        i = todo.pop()
        if i == end:
            return True
        for j in (i-width, i+width, i-1, i+1):
            if j in tiles and j not in seen and (abs(j-i) == width or i//width == j//width):
                seen.add(j)
                todo.append(j)
    return False


def clock(data):
    """在等角畫面展平後的方格上連通鐘錶小子與當前齒輪。"""
    w = number(data["width"], 17)
    check(w >= 2)
    end = 16*w
    start, gear = number(data["start"], end), number(data["gear"], end)
    fixed = cells(data["fixed"], end, 0)
    parts = []
    for part in seq(data["parts"], 8):
        kind = part["kind"]
        check(kind in ("turn", "slide", "mirror"))
        states = seq(part["states"], 12, 2)
        current = number(part["at"], len(states))
        if kind == "mirror":
            check(not any(p[0] == kind for p in parts))
            # 每個鏡位列出 被取代的格 → 實景格，-1 表示空白。
            values = [{number(int(k), end): number(v+1, end+1)-1 for k, v in s.items()} for s in states]
        else:
            values = [cells(s, end) for s in states]
        parts.append((kind, values, current, part["points"]))

    def solved(state):
        tiles = set(fixed)
        mirror = {}
        for k, (kind, values, _, _) in zip(state, parts):
            if kind == "mirror":
                mirror = values[k]
            else:
                tiles.update(values[k])
        visible = (tiles - mirror.keys()) | {k for k, v in mirror.items() if v in tiles}
        return path(visible, start, gear, w)

    def expand(state):
        for i, (kind, values, _, points) in enumerate(parts):
            k = state[i]
            for j in ([(k+1) % len(values)] if kind == "turn" else range(len(values))):
                if j != k:
                    move = (points[0],) if kind == "turn" else (points[k], points[j])
                    yield state[:i]+(j,)+state[i+1:], move
    return search(tuple(p[2] for p in parts), solved, expand, 4096)


def rings(data):
    """機巧鳥、玉兆等共用的環形換位。"""
    start = tuple(number(i, 64) for i in seq(data["tiles"], 32))
    target = seq(data["goal"], len(start), len(start))
    check(all(type(i) is int and -1 <= i < 64 for i in target))
    moves = []
    for cycle, button in seq(data["cycles"], 16):
        cells(cycle, len(start), 2)
        moves.append((cycle, button))

    def expand(state):
        for cycle, button in moves:
            nxt = list(state)
            for i, j in zip(cycle, cycle[1:]+cycle[:1]):
                nxt[j] = state[i]
            yield tuple(nxt), (button,)
    return search(start, lambda s: all(b == -1 or a == b for a, b in zip(s, target)), expand)


def grid(data):
    """把逐列符號轉成編號。box 只用於正視且能直接點格的盤面。"""
    return _grid(data)[0]


def _grid(data):
    rows = seq(data["rows"], 16, 2)
    check(all(isinstance(row, str) for row in rows))
    w, h = len(rows[0]), len(rows)
    check(2 <= w <= 16 and all(len(row) == w for row in rows))
    tiles = "".join(rows)
    check(set(tiles) <= set("SE.#ABCD") and tiles.count("S") == tiles.count("E") == 1)
    remaining = [i for i, t in enumerate(tiles) if t not in "#S"]
    portals = {}
    for label in "ABCD":
        pair = [i for i, t in enumerate(tiles) if t == label]
        if pair:
            check(len(pair) == 2)
            a, b = pair
            portals[a], portals[b] = b, a
    walls = set()
    for edge in seq(data.get("walls", []), 512, 0):
        a, b = (number(i, len(tiles)) for i in seq(edge, 2, 2))
        check(abs(a-b) == w or (abs(a-b) == 1 and a//w == b//w))
        walls.update(((a, b), (b, a)))
    start = tiles.index("S")
    if "directions" in data:
        buttons = data["directions"]
        points = {str(start+delta): buttons[key] for key, delta in zip("UDLR", (-w, w, -1, 1)) if key in buttons}
    else:
        x, y, u, v = seq(data["box"], 4, 4)
        check(all(type(a) is int for a in (x, y, u, v)) and 0 <= x < u <= 8192 and 0 <= y < v <= 8192)
        points = {str(i): [round(x+(i%w+.5)*(u-x)/w), round(y+(i//w+.5)*(v-y)/h)] for i in remaining}
    result = dict(width=w, start=start, end=tiles.index("E"), remaining=remaining, points=points)
    if portals or walls:
        result.update(rows=rows, walls=data.get("walls", []))
        key = "directions" if "directions" in data else "box"
        result[key] = data[key]
    return result, portals, walls


def trail_route(data):
    """回傳每步要踏入的格號。傳送出口自動消耗，不另送一次輸入。"""
    return _route(*_board(data))


def _board(data):
    if "rows" in data:
        return _grid(data)
    check(not {"portals", "walls"}.intersection(data))
    return data, {}, set()


def _route(data, portals, walls):
    width = number(data["width"], 17)
    check(width >= 2)
    start, end = number(data["start"], 256), number(data["end"], 256)
    remaining = cells(data["remaining"], 256)
    check(start not in remaining and end in remaining and len(remaining) <= 48)
    budget = 10000

    def visit(i, left):
        nonlocal budget
        budget -= 1
        if budget < 0:
            return None
        if i == end:
            return () if not left else None
        # 尚可傳送時，兩塊不相鄰的區域也可能相通。
        if not left.intersection(portals) and not path(left | {i}, i, end, width):
            return None
        for j in (i-1, i+1, i-width, i+width):
            if j not in left or (i, j) in walls or (abs(j-i) == 1 and i//width != j//width):
                continue
            landing = portals.get(j, j)
            if landing in left:
                rest = visit(landing, left-{j, landing})
                if rest is not None:
                    return (j,) + rest
        return None
    return visit(start, remaining)


def trail(data):
    data, portals, walls = _board(data)
    route = _route(data, portals, walls)
    if route:
        return (data["points"][str(route[0])],)


def shadow(data):
    """替罪羊。時間展開圖，踩住開關才打開相應的邊。影子走完留在末格。"""
    start, end = number(data["start"], 128), number(data["end"], 128)
    echo = seq(data["echo"], 65)
    echo = [None if i is None else number(i, 128) for i in echo]
    limit = number(data["steps"], 65)
    buttons = data["buttons"]
    graph = {}
    for a, b, direction, switch in seq(data["links"], 384):
        check(direction in ("U", "D", "L", "R"))
        check(switch is None or type(switch) is int and 0 <= switch < 128)
        edges = graph.setdefault(number(a, 128), {})
        check(direction not in edges)
        edges[direction] = (number(b, 128), switch)

    def expand(state):
        i, t = state
        if t >= limit:
            return
        before, after = echo[min(t, len(echo)-1)], echo[min(t+1, len(echo)-1)]
        for direction, (j, switch) in graph.get(i, {}).items():
            if j == after or (i == after and j == before):
                continue
            if switch is None or switch in (i, before):
                yield (j, t+1), (buttons[direction],)
    if echo[0] != start:
        return search((start, 0), lambda state: state[0] == end, expand)


def beam(data):
    """在發射器、轉向板、終點組成的有向圖找路。狀態是光束到達的入口編號。"""
    start, goal = number(data["start"], 128), number(data["end"], 128)
    required = cells(data["required"], 128)
    devices = seq(data["devices"], 12)
    tables = []
    for item in devices:
        table = []
        for routes in seq(item["states"], 6):
            check(isinstance(routes, dict) and len(routes) <= 16)
            table.append({number(int(k), 128): number(v, 128) for k, v in routes.items()})
        tables.append(table)
    state = tuple(number(d["at"], len(table)) for d, table in zip(devices, tables))
    def solved(state):
        route = {}
        for i, t in zip(state, tables):
            if route.keys() & t[i].keys():
                return False
            route.update(t[i])
        node, seen = start, set()
        while node in route and node not in seen and node != goal:
            seen.add(node)
            node = route[node]
        return node == goal and required <= seen | {goal}

    def expand(state):
        for i, table in enumerate(tables):
            if len(table) > 1:
                nxt = (state[i]+1) % len(table)
                yield state[:i]+(nxt,)+state[i+1:], (devices[i]["point"],)
    if solved(state):
        return (data["fire"],)
    return search(state, solved, expand, 4096)


# 只接收本機結構化觀測。所有點都是所附縮圖的像素座標。
FORMATS = {
    "shadow": (shadow, """把可站點編號0至127。start 羊目前位置，end 祭壇格，steps 剩餘步數。
echo 為影子現在和未來逐步位置陣列，未出現填null。links 列出 [起點,落腳點,方向,開路所需踏板格或null] 的有向邊，包含落下後位置。
buttons 字典用 U,D,L,R 對應上下左右按鍵座標。只在影子路線已知時填。"""),
    "beam": (beam, """將光線入射點依方向編號0至127。start 光源出口編號，end 光路終點編號。required 為全部必經枝條或燈籠的編號陣列，fire 激發器按鍵座標。
devices 裝置陣列，每件有 at 當前狀態索引、point 旋轉鍵座標、states 依點擊循環排列的狀態陣列。
每個狀態是一個字典，鍵是入射編號字串，值是下一個入射點編號，無出路用空字典。固定件只有一個狀態。"""),
    "cube": (cube, """2×2×2 魔方。右手座標 x,y,z 從0起，z向上。格號 x+2y+4z。
blocks 為實心格號陣列，xz 和 yz 為兩板投影亮格號陣列，編號 x+2z 和 y+2z。
marks 和 goalMarks 為目前及目標花紋 [格號,有向面] 的陣列，面用±1,±2,±3表示±x,±y,±z，無花紋均填[]。
layers 依 x0,x1,y0,y1,z0,z1 排列六個選層按鈕座標，selected 是當前層索引。
left 和 right 是兩轉向鍵座標。plus 陣列表示每層按 right 是否為右手正轉，正轉1反轉-1。"""),
    "stack": (stack, """堆疊版。n 是立方邊長，格號 x+n*y+n*n*z，z向上。blocks 為已有方塊格號陣列，
xz 和 yz 為投影目標格號陣列，編號 x+n*z 和 y+n*z。remaining 為剩餘塊數。
selected 目前選擇格號或null，centres 和 ghost 分別是實塊及可放虛影的格號字串到座標的字典。"""),
    "tablet": (tablet, """將目標和盤面細分成相同小三角，逐一編號0至255。goal 是目標亮格號陣列，base 是目前盤面亮格號陣列。
pieces 為未放碎片陣列，每件 {"from":[x,y],"options":[[[格號,...],[落點x,落點y]],...]}。
列出各個合法平移落點和它覆蓋的全部格號。重合會抵消，不旋轉。"""),
    "jigsaw": (lambda d: tablet(d, True), """依缺口分格編號0至255，goal 全部格號陣列，base 已填格號陣列。
pieces 為剩餘拼片陣列，每件 {"from":[x,y],"options":[[[格號,...],[落點x,落點y]],...]}，只列圖案和邊緣相符的落點。"""),
    "clock": (clock, """把透視道路展成方格，width 每列格數，左上0向右逐行編號，最多16×16。
start 小子格號，gear 當前齒輪格號，fixed 固定路格號陣列。parts 為活動件陣列，每件有 kind,at,states,points。
橙藍轉塊 kind=turn，states 依點擊順序列出各狀態占用的路格號陣列，points=[點擊座標]。
黃滑塊 kind=slide，states 同上但按滑軌順序，points 是各位置拖曳座標陣列。
鏡子 kind=mirror，points 同滑塊，states 每一鏡位一個字典，鍵是被鏡遮住的格號字串，值是反射來源格號，空白填-1。
at 是此件當前狀態索引。小子走動中等它停下，重新讀本階段齒輪。"""),
    "rings": (rings, """tiles 是依固定位置編號排列的目前圖案編碼陣列，goal 為目標陣列，不限格填-1。
cycles 陣列每項為 [[沿旋轉依序經過的格號,...],按鈕座標]，只列一次點擊就能完成的循環置換。"""),
    "trail": (trail, """請逐列抄錄方格，不要求解或計算格號。rows 為字串陣列，由上到下、每列由左到右。
S目前位置、E終點、.未走格、#障礙或已走格。未使用的傳送格每對用同一個字母 A 到 D，出口與入口都須標出。
格間有阻擋時填 walls，每項是兩格編號的陣列，左上為0，逐列往右編號。看不全時不要猜。
另填 directions 字典，鍵UDLR分別對應上下左右控制鍵座標。
若可直接點選正視矩形格，改填 box [左,上,右,下] 外框像素。"""),
}
NAMES = (
    ("shadow", ("黃金替罪羊", "替罪羔羊", "黃金替罪羔羊")),
    ("beam", ("匣裡流光", "匣里流光")),
    ("stack", ("枘鑿六合remake", "枘鑿六合重製", "枘鑿六合重制")),
    ("cube", ("枘鑿六合",)),
    ("tablet", ("預言算碑",)),
    ("clock", ("迷鐘", "心境空間")),
    ("jigsaw", ("築夢拼圖",)),
    ("rings", ("玉兆", "機巧鳥修復", "解鎖機巧")),
    ("trail", ("不世之材", "光學通路")),
)


def identify(title):
    text = fold(title)
    for name, labels in NAMES:
        if any(fold(label) in text for label in labels):
            return name


def action(name, data, w, h):
    """拒絕不完整觀測、非法資料和邊界外落點，不執行助手附帶的其他動作。"""
    try:
        points = FORMATS[name][0](data)
        if not points:
            return None
        for point in points:
            x, y = seq(point, 2, 2)
            check(number(x, w) > 2 and number(y, h) > h*.1 and x < w-3 and y < h-3)
        x, y = points[0]
        if len(points) == 1:
            return {"a": "tap", "x": x, "y": y}
        x2, y2 = points[1]
        check((x, y) != (x2, y2))
        return {"a": "drag", "x": x, "y": y, "x2": x2, "y2": y2, "s": .65}
    except (KeyError, IndexError, ValueError, TypeError, AttributeError, OverflowError):
        return None

"""預言算碑的本機辨識。只接受兩個有框、同方向的方形盤面和右側分離的碎片。"""
import numpy as np

from . import boards, puzzles


def boxes(mask):
    """在低解析遮罩找連通區。回傳左上、右下（不含）及面積。"""
    rows, cols = mask.shape
    seen = mask.copy()
    result = []
    for y, x in zip(*np.where(mask)):
        if not seen[y, x]:
            continue
        todo = [(int(x), int(y))]
        seen[y, x] = False
        xs, ys = [], []
        while todo:
            u, v = todo.pop()
            xs.append(u)
            ys.append(v)
            for i, j in ((u-1, v), (u+1, v), (u, v-1), (u, v+1)):
                if 0 <= j < rows and 0 <= i < cols and seen[j, i]:
                    seen[j, i] = False
                    todo.append((i, j))
        if len(xs) >= 12:
            result.append((min(xs), min(ys), max(xs)+1, max(ys)+1, len(xs)))
    return result


def sample(mask, rect, nx, ny):
    """每方格分成上右下左四個三角，避開邊框取樣。"""
    x, y, right, bottom = rect[:4]
    result = []
    for j in range(ny):
        for i in range(nx):
            for d, (u, v) in enumerate(((.5, .2), (.8, .5), (.5, .8), (.2, .5))):
                px, py = x + int((i+u)*(right-x)/nx), y + int((j+v)*(bottom-y)/ny)
                if mask[py, px]:
                    result.append(4*(j*nx+i)+d)
    return result


def read(view):
    if boards.identify(view.title()) != "tablet" or puzzles.blocked(view):
        return None
    step = max(1, round(view.h/240))
    r, g, b = view.image[::step, ::step].astype(np.int16).transpose(2, 0, 1)
    h, w = r.shape
    frame = (r > 155) & (g > 105) & (r > b+50) & (g > b+20)
    fill = (b > 145) & (g > 115) & (b > r+42) & (g > r+20)
    panels = []
    for box in boxes(frame):
        x, y, u, v, area = box
        if (.14*h <= u-x <= .8*h and .94 < (u-x)/(v-y) < 1.06 and y > .1*h
                and area < (u-x)*(v-y)*.36 and frame[y:v, x:u].any(0).all()
                and min(frame[y:v, x:u].sum(0).max()/(v-y), frame[y:v, x:u].sum(1).max()/(u-x)) > .8):
            panels.append(box)
    if len(panels) != 2:
        return None
    target, field = sorted(panels)
    x, y, u, v, _ = field
    if target[2] >= x or not x < w/2 < u or target[2]-target[0] > u-x:
        return None
    tray = fill.copy()
    tray[:, :u+2] = False
    tray[:int(.13*h)] = tray[int(.91*h):] = False
    shapes = [b for b in boxes(tray) if b[4] > 40]
    if not 1 <= len(shapes) <= 8:
        return None
    for n in range(2, 9):
        pitch = (u-x)/n
        pieces = []
        for a, c, e, f, area in shapes:
            nx, ny = round((e-a)/pitch), round((f-c)/pitch)
            if (not 1 <= nx <= n or not 1 <= ny <= n
                    or max(abs(nx*pitch-e+a), abs(ny*pitch-f+c)) > .11*pitch):
                break
            local = sample(fill, (a, c, e, f), nx, ny)
            if not local or abs(area/(pitch*pitch) - len(local)/4) > .16:
                break
            # 從碎片內實際有顏色的點拖，落點使用相同的相對偏移。
            j, i = np.where(fill[c:f, a:e])
            k = int(np.argmin((j-j.mean())**2 + (i-i.mean())**2))
            dx, dy = int(i[k]), int(j[k])
            options = []
            for row in range(n-ny+1):
                for col in range(n-nx+1):
                    cells = [4*((row+t//(4*nx))*n+col+(t//4)%nx)+t%4 for t in local]
                    options.append([cells, [round((x+col*pitch+dx)*step), round((y+row*pitch+dy)*step)]])
            pieces.append({"from": [(a+dx)*step, (c+dy)*step], "options": options})
        if len(pieces) != len(shapes):
            continue
        goal, base = sample(fill, target, n, n), sample(fill, field, n, n)
        if not goal or goal == base:
            return None
        for box, bits in ((target, goal), (field, base)):
            a, c, e, f = box[:4]
            if abs(fill[c:f, a:e].mean() - len(bits)/(4*n*n)) > .04:
                break
        else:
            return dict(goal=goal, base=base, pieces=pieces)
    return None


def play(body, view, data):
    """每次只走一步。碎片數和盤面都必須符合預期才繼續。"""
    for _ in range(8):
        move = boards.action("tablet", data, view.w, view.h)
        if not move:
            return
        a, b = [move["x"], move["y"]], [move["x2"], move["y2"]]
        masks = [mask for p in data["pieces"] if p["from"] == a for mask, end in p["options"] if end == b]
        if len(masks) != 1:
            return
        fresh = body.look(.25)
        if read(fresh) != data or not body.same(fresh, tuple(a), tuple(b)):
            return
        if not body.drag(*a, *b, .65, on=fresh):
            return
        view = body.look(1)
        after = read(view)
        if (not after or after["goal"] != data["goal"] or len(after["pieces"]) != len(data["pieces"])-1
                or set(after["base"]) != set(data["base"]) ^ set(masks[0])):
            return
        data = after

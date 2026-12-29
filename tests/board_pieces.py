import numpy as np

from test_video_recovery import screen

MID = 780                                                     # 1560 寬的畫面中間
BOARD, EMPTY, DARK = (40, 37, 105), (30, 30, 80), (18, 18, 18)


def phone(view_or_body):
    """玩家的手機：1560 寬，左右各留 64。"""
    layout = view_or_body.layout
    layout.left = layout.right = 64
    layout.sure = True
    return view_or_body


def box(view, x, y, half, color):
    view.image[int(y - half):int(y + half), int(x - half):int(x + half)] = color


def portrait(view, x, y, who):
    """每個人的頭像不一樣：九塊顏色照 who 決定，中間和左邊一定有亮的。"""
    rng = np.random.default_rng(who)
    box(view, x, y, 33, (58, 46, 70))
    for k in range(9):
        a, b = int(x - 33 + 22 * (k % 3)), int(y - 33 + 22 * (k // 3))
        view.image[b:b + 22, a:a + 22] = (206, 196, 190) if k in (3, 4) else rng.integers(20, 200, 3)


def stars(view, x, y, n):
    for k in range(n):
        a = int(x - 3 + 12 * k - 6 * (n - 1))
        view.image[int(y):int(y) + 7, a:a + 7] = (250, 210, 120)


def badge(view, x, y, sign):
    """攻略的記號：深色的圓，中間橘色（2）或藍色（1）。"""
    if sign:
        ys, xs = np.mgrid[:720, :view.w]
        view.image[np.hypot(ys - y, xs - x) <= 13.4] = (16, 18, 30)
        box(view, x, y, 6.5, (235, 140, 30) if sign == 2 else (60, 130, 235))


def seat_spot(side, i):
    return (MID + (i - 1.5) * 101, 266) if side == "前" else (MID + (i - 2.5) * 103, 450)


def stage(people=(), bench=(), count=None, limit=None, go="出戰", goods=(), labels=()):
    """people：{(前/後, 第幾格): (誰, 幾顆星, 穿幾件)}；bench：{第幾格: (誰, 幾顆星, 前/後/都, 記號) 或 "箱"}；goods：裝備，1 是進階的、0 是簡易的。"""
    people, bench = dict(people), dict(bench)
    used = len(people) if count is None else count
    view = screen(("備戰階段", MID - 349, 21), ("後台區域", MID, 385), (f"{used}/{limit or used}", MID - 14, 162), (go, 1430, 480), ("商店", 1335, 655), *labels)
    phone(view).image[:] = BOARD
    for side, n in (("前", 4), ("後", 6)):
        for i in range(n):
            x, y = seat_spot(side, i)
            if (side, i) not in people:
                box(view, x, y, 34, (37, 36, 85))
                continue
            who, n_star, *wear = people[side, i]
            portrait(view, x, y, who)
            stars(view, x, y + 26, n_star)
            worn = wear[0] if wear else 0
            for k in range(worn):
                a = int(x - 14 + 29 * k - 14.5 * (worn - 1))
                view.image[int(y) + 41:int(y) + 69, a:a + 28] = (205, 175, 120)
    for i in range(9):
        x = MID - 434 + 104 * i
        box(view, x, 596, 36, EMPTY)
        one = bench.get(i)
        if one == "箱":
            portrait(view, x, 596, 99)
            view.texts += screen(("開啟", x, 621)).texts
        elif one:
            who, n_star, side, sign = one
            portrait(view, x, 596, who)
            view.image[548:576, x + 20:x + 43] = DARK
            for k, word in enumerate("前後"):
                view.image[552 + 10 * k:561 + 10 * k, x + 28:x + 38] = (250, 250, 250) if side in (word, "都") else (44, 44, 44)
            stars(view, x, 627, n_star)
            badge(view, x - 30, 559, sign)
    for k, grand in enumerate(goods):
        x, y = 1434 - 66 * (k % 4), (209, 273, 337, 401)[k // 4]
        r = 29 if grand else 30
        box(view, x, y, r + 1, (226, 204, 125) if grand else (152, 147, 158))
        box(view, x, y, r - 2, (120, 40, 160) if grand else DARK)
        box(view, x, y, 12, (90, 200, 80))
    return view

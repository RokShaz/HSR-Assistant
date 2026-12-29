"""遊戲畫面上固定位置的東西。手機版是觸控介面，電腦版是鍵盤滑鼠介面，兩邊位置不同。

座標先以 16:9 的標準畫面記錄，再依實際寬度換算：L 靠左、R 靠右、C 置中。
手機兩側可能有瀏海留白，看到小地圖箭頭、右上角圖示、叉叉或角色頁的分頁時會自動校正。
觸控介面的位置參考 StarRailCopilot 與三月七小助手（皆為 GPL-3.0）的公開資料。
"""


class Layout:
    name, width, height = "", 0, 0
    spots, areas = {}, {}
    map_radius = 0
    past = {}             # 以前量好的：{畫面寬: (留白, 介面大小)}

    def __init__(self, width=None):
        self.w = width or self.width
        self.left = self.right = 0.0
        self.zoom = 1.0
        self.votes, self.sure, self.seen = {}, False, False      # 各種東西量到的留白；定案了沒有；這次真的在畫面上量到兩種一致
        self.heart = 0, 0.0, 0.0                                 # 小地圖的圓心：看過幾次、平均在哪裡
        self.bare = False                                        # 現在這個地方沒有小地圖
        self.times = 0, 0.0                                      # 只看到箭頭、沒有別的可以對照時，同一個位置連續看到幾次
        if self.w in self.past:                                  # 上次在同一支手機量好的：先照它，看到一種一致就定案
            self.left = self.right = self.past[self.w][0]
            self.zoom = self.past[self.w][1]
            self.votes["past"] = self.left, self.zoom

    @property
    def unit(self):
        """和 720 高的畫面相比放大幾倍，用來換算字高、圖示大小與距離。"""
        return self.height / 720 * self.zoom

    def _x(self, side, x):
        if side == "L":
            return self.left + x * self.zoom
        if side == "R":
            return self.w - self.right - (self.width - x) * self.zoom
        return self.w / 2 + (x - self.width / 2) * self.zoom

    def _y(self, y):
        """上半部的東西靠上、下半部的靠下。"""
        if self.zoom == 1:
            return y
        return y * self.zoom if y < self.height / 2 else self.height - (self.height - y) * self.zoom

    def at(self, name):
        side, x, y = self.spots[name]
        return self._x(side, x), self._y(y)

    def box(self, name):
        side, x1, y1, x2, y2 = self.areas[name]
        return self._x(side, x1), self._y(y1), self._x(side, x2), self._y(y2)

    # ---- 量左右留白 ----

    def _vote(self, kind, margin, zoom):
        """看到一個位置固定的東西，就知道留白多寬、介面多大。單獨一種可能認錯（登入畫面的背景剛好有一塊藍色），
        兩種量出來一致才定案；定案之後不一樣的就不理。回傳採不採用。"""
        most = self.w * .12
        if not -6 <= margin <= most + 6:
            return False
        margin = min(most, max(0.0, margin))
        agree = lambda other: abs(other[0] - margin) <= 6 and abs(other[1] - zoom) <= .04
        if self.sure:
            return agree((self.left, self.zoom))
        self.votes[kind] = margin, zoom
        kinds = [k for k, v in self.votes.items() if k != kind and agree(v)]
        self.sure = self.name != "touch" or bool(kinds)
        self.seen = self.sure and kinds != ["past"]
        self.left = self.right = margin
        self.zoom = zoom
        return True

    def learn(self, x, y):
        """用小地圖箭頭的真實位置量。高度不合理就不是小地圖的箭頭。"""
        _, rx, ry = self.spots["map"]
        zoom, wide = y / ry, self.w > self.height * 1.7               # 比 16:9 寬的畫面，介面大小都一樣；平板那種比較方的才會縮小
        if abs(zoom - 1) < (.09 if wide else .045):                   # 箭頭不是對稱的，朝上和朝下時中心會差幾個像素
            zoom = 1.0
        elif wide or not .7 < zoom < 1.2:
            return False
        return self._vote("map", x - rx * zoom, zoom)

    def steady(self, x, y):
        """小地圖的圓心其實不會動，但是箭頭轉來轉去時，藍色那塊的中心會跟著偏幾個像素：用看到過的平均。差很多就是版面變了，重新算。"""
        count, ox, oy = self.heart
        if not count or abs(x - ox) + abs(y - oy) > 12 * self.unit:
            count, ox, oy = 0, x, y
        count = min(count + 1, 60)
        self.heart = count, ox + (x - ox) / count, oy + (y - oy) / count
        return self.heart[1:]

    def learn_rail(self, margin):
        """用大世界右上角那一排圖示量。"""
        return self._vote("rail", margin, 1.0)

    def learn_close(self, x, y):
        """用右上角叉叉的真實位置量（兩邊一樣寬）。"""
        _, cx, cy = self.spots["close"]
        return abs(y - cy * self.zoom) <= 6 * self.unit and self._vote("close", self.w - (self.width - cx) * self.zoom - x, self.zoom)

    def fix(self, margin, zoom=1.0):
        """用認得的文字量到的，最準：直接照它。回傳有沒有改。"""
        changed = abs(margin - self.left) > 5 or abs(zoom - self.zoom) > .03
        if changed:
            self.left = self.right = min(self.w * .12, max(0.0, margin))
            self.zoom = zoom
        self.sure = self.seen = True
        return changed


class Touch(Layout):
    name, width, height, map_radius = "touch", 1280, 720, 78
    spots = {
        "map": ("L", 117, 126), "menu": ("L", 36, 70), "quest": ("L", 36, 205), "tracker": ("L", 90, 260), "badge": ("L", 47.4, 247.4),
        "character": ("R", 1219, 38), "team": ("R", 1150, 50), "bag": ("R", 1081, 47), "guide": ("R", 1012, 46),
        "pass": ("R", 874, 46), "event": ("R", 803, 42), "stars": ("R", 810, 658), "message": ("L", 193, 197), "all_quests": ("L", 57, 120), "lessons": ("L", 201, 70), "header": ("L", 57, 37), "stick": ("L", 248, 560), "attack": ("R", 1053, 551), "skill": ("R", 922, 617),
        "run": ("R", 1171, 615), "next": ("C", 640, 678), "advance": ("R", 1073, 650), "blank": ("C", 640, 668),
        "close": ("R", 1232, 38), "speed": ("R", 1064, 40), "auto": ("R", 1148, 40), "pause": ("R", 1232, 40),
        "chat_close": ("R", 1130, 111), "page_next": ("R", 1215, 334), "center": ("C", 640, 360),
        "camera": ("R", 1237, 480), "shutter": ("R", 1140, 359),       # 手機選單右邊的相機圖示（真畫面）；拍照頁的快門（照 StarRailCopilot 量的，沒有真畫面）
        # 戰鬥裡輪到自己時右下角的普通攻擊（照 StarRailCopilot 的資料：普通攻擊 1037～1097、579～639，終結技瞄準後的施放 1074～1174、521～621。

        "hit": ("R", 1088, 598),
    }
    areas = {
        "title": ("L", 70, 8, 470, 66), "tracker": ("L", 60, 228, 460, 322),
        # 真畫面：互動文字從 749 到 762 開始（26 次），圖示在 714；以前從 764 才算，真的遊戲裡一個都認不到
        "prompt": ("R", 700, 296, 1120, 566), "prompt_from": ("R", 706, 296, 846, 566),
        "option": ("R", 746, 226, 1262, 640), "skip": ("R", 856, 28, 1036, 72), "party": ("R", 1030, 136, 1280, 440),
        "look": ("C", 300, 110, 960, 300), "fight": ("R", 1029, 20, 1250, 60), "tabs": ("L", 90, 84, 1198, 144),
    }
    stick_run, stick_walk = 110, 34


class Desk(Layout):
    name, width, height, map_radius = "desk", 1920, 1080, 93
    spots = {
        "map": ("L", 128, 145), "quest": ("L", 60, 260), "tracker": ("L", 240, 290), "next": ("C", 960, 1012),
        "advance": ("C", 960, 1008), "blank": ("C", 960, 1000), "close": ("R", 1848, 55), "character": ("R", 1800, 60),
        "guide": ("R", 1500, 60), "team": ("R", 1700, 60), "speed": ("R", 1634, 53), "auto": ("R", 1735, 53),
        "pause": ("R", 1848, 53), "chat_close": ("R", 1671, 229), "page_next": ("R", 1822, 501), "center": ("C", 960, 540),
        "menu": ("L", 45, 70), "header": ("L", 70, 55), "event": ("R", 1300, 60), "stars": ("R", 1215, 987),
        "camera": ("R", 1855, 720),
    }
    areas = {
        "title": ("L", 90, 10, 560, 105), "tracker": ("L", 20, 226, 620, 420), "prompt": ("R", 1110, 420, 1640, 800), "prompt_from": ("R", 1140, 420, 1320, 800),
        "option": ("R", 1290, 400, 1890, 860), "skip": ("R", 1400, 36, 1800, 83), "party": ("R", 1600, 250, 1920, 660),
        "look": ("C", 450, 160, 1440, 460), "fight": ("R", 1545, 19, 1900, 86), "tabs": ("L", 300, 120, 1700, 230),
    }

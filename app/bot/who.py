"""角色頁左上角寫的名字是誰。

字會認錯（「流螢」認成「流望」）、也會被切掉一截，所以每一種可能都給分數、挑最像的；
分數不到 1 表示有字對不上或命途不合，呼叫的人最好多看一眼再決定。
"""
import re

from .strip import alike, same
from .words import fold


def bare(name):
    """拿掉「（存護）」這種用來分辨命途的附註。"""
    return fold(re.sub(r"（.*?）|\(.*?\)", "", name or ""))


def plain(name):
    """只留文字和數字：「丹恆・飲月」中間的點會被讀成冒號之類的。"""
    return re.sub(r"\W", "", name or "")


class Who:
    def __init__(self, guide):
        self.known = [(cid, {plain(bare(c["tw"])), plain(bare(c["cn"]))} - {""}, c["path"]) for cid, c in guide["characters"].items()]
        self.mine = {}                # 開拓者叫什麼名字：遊戲顯示的是玩家自己取的

    def names(self, cid):
        return next((names for c, names, _ in self.known if c == cid), set())

    def rank(self, path, name, without=()):
        """[(分數, 編號)]，最像的在前面。一字不差而且命途也對是 1.25。"""
        best, cut = {}, {}
        for cid, names, p in self.known:
            if cid in without:
                continue
            for n in names:
                like = alike(n, name)
                score = like + (.25 if p == path else -.6 if path else 0)
                if same(n, name, p == path):
                    best[cid] = max(score, best.get(cid, -9))
                elif p == path and (name in n or len(n) >= 2 and n in name or like >= .5):
                    cut[cid] = max(score, cut.get(cid, -9))
        # 「虛無／刃」多半是「千冶・刃」少認了前面幾個字，不是毀滅的刃；「7停雲」是把旁邊的圖示也讀進來了
        if max(best.values(), default=0) < .5:
            best = {**best, **cut}
        return sorted(((s, c) for c, s in best.items()), key=lambda item: (-item[0], item[1]))

    def match(self, path, name, without=(), taken=()):
        """(編號, 分數)，認不出來是 (None, 0)。without：已經確定不是的人；taken：別的位置已經有的人，兩個一樣像的時候先不選。"""
        name = plain(name)
        if not name:
            return None, 0
        ranks = self.rank(path, name, without)
        if ranks:
            top = [cid for score, cid in ranks if score == ranks[0][0]]
            return next((cid for cid in top if cid not in taken), top[0]), ranks[0][0] - .3 * (len(top) > 1)
        # 開拓者：命途對得上就算。同一個命途又出現另一個不認得的名字，那是攻略資料還沒有的新角色
        mine = next((cid for cid, _, p in self.known if cid.startswith("80") and p == path and cid not in without), None)
        if mine is None or mine in self.mine and alike(self.mine[mine], name) < .6:
            return None, 0
        return mine, 1 if mine in self.mine else .7

    def learn(self, cid, name):
        if cid and cid.startswith("80"):
            self.mine.setdefault(cid, name)

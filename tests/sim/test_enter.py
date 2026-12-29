import os, sys; HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))      # tests/sim → 專案根目錄
import sys; sys.path.insert(0, HERE)
from guide import *
from test_quest import make, limit, reader
from bot.hands_phone import PhoneHands
from bot.pilot import Pilot


class Terms(Page):
    title = ('', '')
    def draw(self, g):
        c = Canvas(g, '#39414f'); c.box(c.X('C', 340), 180, c.X('C', 940), 520, '#f3f3f5') if hasattr(c, 'box') else c.d.rectangle([g.w/2-300, 180, g.w/2+300, 520], fill='#f3f3f5')
        c.text(g.w/2, 220, '協議更新', 26, '#222', True, 'mm'); c.text(g.w/2, 300, '我們更新了《使用者協議》與《隱私政策》，', 20, '#333', False, 'mm'); c.text(g.w/2, 335, '請閱讀後再繼續使用。', 20, '#333', False, 'mm')
        c.button(g.w/2-150, 470, '拒絕', lambda: g.note('條款', '拒絕')); c.button(g.w/2+150, 470, '同意', lambda: g.note('條款', '同意')); return c


def test_terms():
    """條款彈窗不能代替玩家按；玩家處理完自己接著跑。"""
    clk, g, run, body, said = make(); chores(g); g.scene = Terms(g); run.stopped = limit(clk, 600); left = [9]
    def player(dt):
        if run.waiting:
            left[0] -= dt
            if left[0] < 0: g.scene = None
    clk.hooks.append(player)
    view = Pilot(body.hands, reader, run, {}, {'characters': {}}).enter(); print('\n'.join(f'{a:4d}s {b}' for a, b in said))
    assert view.map is not None and not any(x[1] == '條款' for x in g.log) and sum('條款' in b for _, b in said) == 1


class Login(Page):
    """從登入畫面開始：背景有一塊跟小地圖箭頭一樣的藍色（blobs）、右上角可能有位置不一樣的叉叉。先按「開始遊戲」，再按「點選進入」，黑一下才進大世界。"""
    title = ('', '')
    def __init__(self, g, blobs, cross=None, sky=(40, 52, 88)): self.g, self.blobs, self.cross, self.sky, self.part, self.at = g, blobs, cross, sky, 0, g.clock.t
    def go(self): self.part += 1; self.at = self.g.clock.t
    def draw(self, g):
        c = Canvas(g, '#000'); w = self.g.clock.t-self.at
        if self.part == 2:
            if w > 4: g.scene = None
            return c
        c.im.paste(g.background(self.sky, self.sky)); c.d = ImageDraw.Draw(c.im)
        for x, y in self.blobs: c.d.polygon([(x, y-9), (x+7, y+8), (x, y+4), (x-7, y+8)], fill=(2, 199, 255))
        if self.cross and self.part == 0: c.under = '#28344f'; c.poly('close', *self.cross, 30, 30, 'white')
        if w > 5: c.button(g.w/2, 517 if not self.part else 665, '開始遊戲' if not self.part else '點選進入', self.go)
        return c


import pytest
@pytest.mark.parametrize('blobs, cross, sky', [([(163, 154)], None, (40, 52, 88)), ([(150, 126)], None, (40, 52, 88)), ([(163, 154), (230, 127)], (1406, 38), (40, 52, 88)), ([(128, 124)], (1490, 36), (205, 215, 225))])
def test_login_fit(blobs, cross, sky):
    """登入畫面上長得像小地圖箭頭、像叉叉的東西，不能把左右留白量錯；進角色頁之後每個人都要讀到。"""
    import heroes as H; from test_census import more, Census, guide; from bot import words as W
    clk, g, run, body, said = make(w=1560, pad=64); H.heroes(g); more(g); g.pages['character'] = H.HeroPage; g.scene = Login(g, blobs, cross, sky); run.stopped = limit(clk, 900)
    view = Pilot(body.hands, reader, run, {}, {'characters': {}}).enter(); lay = body.hands.layout; print('進到大世界', round(clk.t-1000), '秒', round(lay.left, 1), lay.zoom, lay.sure, lay.votes); assert g.scene is None, '還在登入畫面就以為到了'
    body.layout = lay; c, met = Census(body, guide), []; c.grow.open(); c.grow.tab(W.TAB_INFO); c.each(lambda cid, name, v: met.append(name)); lay = body.layout; print(len(met), '/', len(g.heroes), round(lay.left, 1), lay.zoom)
    assert len(met) == len(g.heroes) and abs(lay.left-64) < 5 and lay.zoom == 1


if __name__ == '__main__': test_terms()

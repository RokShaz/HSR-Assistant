"""貨幣戰爭：補位、出戰、選主角，還有沒有人在旁邊的時候怎麼離開。"""
import os, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_events import show, start
from coins import *
from bot.respond import Responder


def picker(clk, g, run, after):
    """假裝玩家：程式開口請他幫忙之後，過幾秒選好主角並在遊戲裡按確認。"""
    since = []
    def tick(dt):
        if isinstance(g.scene, Hero) and run.waiting:
            since[:1] = [since[0] if since else clk.t]
            if clk.t-since[0] > after: g.scene.pick(); g.scene.sure(); since.clear()
    clk.hooks.append(tick)


def test_fill_and_fight():
    """不用選主角的時候：收商店、補滿人、領免費武裝、出戰、按繼續，一路打完。"""
    clk, g, run, body, said, play = start(); coins(g); t = clk.t; out = play.event(play.read_list()[0]); show(said); log = [x[1:] for x in g.log]; print(out, round(clk.t-t), log[-12:])
    assert out[:2] == (300, 0) and [x[1] for x in log if x[0] == '出戰'] == [1, 2, 3, 4] and log.count(('免費武裝', 1)) == 3 and not any(x[0] in ('買了', '缺人出戰', '放棄', '暫離') for x in log)


def test_player_picks():
    """玩家在旁邊：等他選好，回到備戰就自己接著打，不用再按什麼。"""
    clk, g, run, body, said, play = start(); coins(g, 2, 4); picker(clk, g, run, 25); out = play.event(play.read_list()[0]); show(said); log = [x[1:] for x in g.log]; print(out)
    assert out[:2] == (300, 0) and log.count(('玩家選好',)) == 2 and not any(x[0] in ('亂按確認', '重置', '暫離', '放棄') for x in log)


def test_alone():
    """沒有人在旁邊：等兩分鐘就先離開，進度存著；後面的活動照樣玩，也回得了大世界。"""
    clk, g, run, body, said, play = start(); coins(g, 2); cards = play.read_list(); out = [play.event(c) for c in cards[:2]]; show(said); log = [x[1:] for x in g.log]; print(out, round(clk.t-1000))
    assert ('暫離',) in log and not any(x[0] in ('放棄', '亂按確認', '重置', '缺人出戰') for x in log) and g.match is not None and out[0][:2] == (0, 300) and out[1][:2] == (300, 0) and Responder(body).home(40)


def test_home_from_the_board():
    """時間到了或玩家自己停在備戰：下一項工作要回得了大世界，不能整排都失敗。"""
    for at in ('備戰', '光環', '商店'):
        clk, g, run, body, said, play = start(); e = coins(g, 1); g.match = g.scene = Board(g, e); g.scene.shop = at == '商店'
        if at == '光環': g.scene = Hero(g, g.match)
        t = clk.t; view = Responder(body).home(60); show(said); log = [x[1:] for x in g.log]; print(at, round(clk.t-t), log); assert view is not None and g.scene is None and log.count(('暫離',)) == 1 and ('放棄',) not in log and ('亂按確認',) not in log

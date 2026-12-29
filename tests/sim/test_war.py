import os, sys; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import json
from test_events import show, start
from war import *
from bot.chores import Chores
from bot.market import Market
from bot.respond import Responder

NAMES = [c[k] for c in json.load(open(ROOT+'/data/guide.json', encoding='utf-8'))['characters'].values() for k in ('tw', 'cn')]
BAD = ('亂按確認', '重置光環', '花錢重置', '放棄', '沒選就確認', '蓋著還拖', '還沒選光環就拖', '取消攻略', '存陣容', '動了消耗品')


def begin(*rounds, **k):
    clk, g, run, body, said, play = start(); play.names = NAMES; e = war(g, *rounds, **k); return clk, g, run, body, said, play, e


def notes(g): return [x[1:] for x in g.log]


def test_whole_match():
    """沒有人在旁邊，從開局打到整場結束，拿到星瓊。"""
    clk, g, run, body, said, play, e = begin(2, 4); t = clk.t; out = play.event(play.read_list()[0]); show(said); log = notes(g)
    print(out, round(clk.t-t), '秒', len([x for x in log if x[0] == '買了']), '個', [x for x in log if x[0] in ('出戰', '升星', '主角', '光環', '選了', '買經驗', '錢不夠', '候補滿了', '缺人出戰', '打完')])
    assert out[:2] == (300, 0) and ('打完', 6) == next(x[:2] for x in log if x[0] == '打完') and not any(x[0] in BAD for x in log)
    assert sum(x[0] == '主角' for x in log) == 2 and sum(x[0] == '買了' for x in log) >= 5 and {x[1] for x in log if x[0] == '選了'} == {'投資環境', '武裝箱', '請選擇投資策略', '補給階段'}
    assert sum(x[0] == '晶礦' for x in log) >= 10 and [x for x in log if x[0] == '套用攻略'] == [('套用攻略', 0)] and [x for x in log if x[0] == '收起奇遇'] == [('收起奇遇',)] and sum(x[0] == '加速' for x in log) >= 4
    assert any(x[0] == '合成' for x in log) and any(x[0] == '穿上' for x in log) and not any(x[0] in ('站不了', '穿不下') for x in log)
    assert not run.waiting and clk.t-t < 1800


def test_first_time_tutorial():
    """第一次玩的教學：只有亮著的那一塊按得動。不用 AI，照著按完再自己打。"""
    clk, g, run, body, said, play, e = begin(1, lesson=True); t = clk.t; g.rounds = 1; out = play.event(play.read_list()[0]); show(said); log = notes(g); print(out, round(clk.t-t), '秒', log)
    assert out[:2] == (300, 0) and sum(x[0] == '教學' for x in log) == 5 and ('打完', 1) == next(x[:2] for x in log if x[0] == '打完') and not run.waiting
    assert sum(x[0] == '重置光環' for x in log) == 1 and not any(x[0] in BAD for x in log if x[0] != '重置光環')      # 那一次重置是教學要按的


def test_hero_wherever_they_stand():
    """角色在光環頁站的位置和棋盤上一樣：前排空著幾格、只有後排有人，都要選得到，而且不會亂按確認或重置。"""
    from bot.deployment import hero_choice
    for seats in ((('前', 0), ('前', 1), ('前', 2), ('前', 3)), (('前', 0), ('後', 2)), (('前', 3),), (('後', 0), ('後', 1)), (('後', 5),)):
        clk, g, run, body, said, play, e = begin(1); g.match = War(g, e); g.match.field = {k: Unit(x, 1) for k, x in zip(seats, ('娜塔莎', '黑塔', '桑博', '虎克'))}; g.scene = Halo(g, g.match)
        t = clk.t; ok = Market(body, NAMES).hero(hero_choice); log = notes(g); print(seats, ok, round(clk.t-t, 1), '秒', log); assert ok and g.match.hero and not any(x[0] in BAD for x in log)
        assert ('光環', 1) in log                  # 寫著「輸出」的那一張


def test_hero_cannot_be_picked():
    """拖了都沒有用的話：請玩家選，沒有人理就先離開、進度存著，後面的活動照樣玩。"""
    clk, g, run, body, said, play, e = begin(1, stuck=True); cards = play.read_list(); out = [play.event(c) for c in cards[:2]]; show(said); log = notes(g); print(out, round(clk.t-1000))
    assert ('暫離',) in log and g.match is not None and not any(x[0] in BAD for x in log) and out[0][:2] == (0, 300) and out[1][:2] == (300, 0)


def test_goes_on_from_where_it_was():
    """進度存著的那一場：從「繼續進度」接著打，不重新開局。"""
    clk, g, run, body, said, play, e = begin(); g.match = War(g, e, rounds=3); g.match.round = 3; out = play.event(play.read_list()[0]); show(said); log = notes(g); print(out, log[-6:])
    assert out[:2] == (300, 0) and ('續局',) in log and not any(x[0] == '開局' for x in log) and not any(x[0] in BAD for x in log)


def test_no_money_no_people():
    """買不起、候補也沒有人：不卡在備戰，用現在的人打下去；輸了一輪也接著打。"""
    clk, g, run, body, said, play, e = begin(); g.match = w = War(g, e, rounds=3); w.gold = 0; w.round = 2; w.level = 5; w.field = {('前', 1): Unit('娜塔莎', 1)}; out = play.event(play.read_list()[0]); show(said); log = notes(g); print(out, log)
    assert out[:2] == (300, 0) and any(x[0] == '缺人出戰' for x in log) and any(x[0] == '出戰' and x[2] == '輸' for x in log) and not any(x[0] in BAD for x in log)


def begin_weekly(now, **k):
    from bot.weekly import Weekly
    clk, g, run, body, said, play = start(); play.names = NAMES; weekly(g, now, **k); return clk, g, run, body, said, Weekly(Chores(body), play)


def test_weekly_points():
    """從指南進去打到積分滿，領積分獎勵，回到大世界。"""
    clk, g, run, body, said, piece = begin_weekly(4000); t = clk.t; out = piece.play_out(90); show(said); log = notes(g); print(out, round(clk.t-t), '秒', [x for x in log if x[0] in ('參與', '開局', '打完', '領')])
    assert out == (2, True, '') and sum(x[0] == '打完' for x in log) == 2 and ('領', '積分') in log and g.scene is None and not any(x[0] in BAD for x in log)


def test_weekly_already_full():
    clk, g, run, body, said, piece = begin_weekly(12000); out = piece.play_out(90); print(out, notes(g)); assert out == (0, True, '') and not any(x[0] in ('開局', '續局') for x in notes(g)) and g.scene is None


def test_weekly_out_of_time():
    """時間到了停在一場中間：進度存著，回到大世界，下次從那裡接著打。"""
    clk, g, run, body, said, piece = begin_weekly(0, rounds=30); out = piece.play_out(4); show(said); log = notes(g); print(out, round(clk.t-1000), log[-5:])
    assert out[:2] == (0, False) and '時間' in out[2] or '先玩到這裡' in out[2]
    assert ('暫離',) in log and g.match is not None and g.scene is None and not any(x[0] in BAD for x in log)


def test_weekly_locked():
    """還沒解鎖（沒有「前往參與」）：講清楚，不亂按。"""
    from bot.body import Stuck
    clk, g, run, body, said, piece = begin_weekly(0); g.war_open = False
    try: piece.play_out(90); assert False
    except Stuck as e: print(e); assert '還沒解鎖' in str(e)
    assert not any(x[0] == '參與' for x in notes(g))


def test_quest_asks_for_a_match():
    """支線「真珠的委託」：做到「試用貨幣戰爭新系統」要打一場。指南那裡還鎖著，從真珠旁邊進去，打完回來把任務做完。"""
    from bot.pilot import Pilot
    from test_steps import Quest, Talk, at, side
    talk = lambda *lines: (lambda q: setattr(q.g, 'scene', Talk(q.g, list(lines), q.next)))
    clk, g, run, body, said, q = side([dict(goal='真珠的委託', spot=at(2, 7), prompt='真珠', do=talk('歡迎。', '來試試新系統吧！')),
                                       dict(goal='試用貨幣戰爭新系統', spot=at(2, 7), prompt='貨幣戰爭', do=lambda q: setattr(q.g, 'scene', q.g.war_home())),
                                       dict(goal='與真珠對話', spot=at(2, 7), prompt='真珠', do=talk('玩得開心嗎？'))], name='貨幣戰爭·入畫奇航', seconds=2500)
    hub(g); weekly(g, 0, rounds=2); g.war_open = False; g.season = True          # 這一季第一次進去，先蓋著更新說明
    clk.hooks.append(lambda dt: q.i == 1 and g.scene is None and any(x[1] == '打完' for x in g.log) and q.next())      # 打完一場、回到大世界，任務才往下走
    guide = json.load(open(ROOT+'/data/guide.json', encoding='utf-8')); t = clk.t
    pilot = Pilot(body.hands, body.reader, run, {'jade': {'war_minutes': 60}}, guide); pilot.quest('side'); show(said); log = notes(g)
    print(round(clk.t-t), '秒', [x for x in log if x[0] in ('use', '開局', '打完', 'done', 'goal')])
    assert q.over and sum(x[0] == '打完' for x in log) == 1 and not any(x[0] in BAD for x in log) and not any(x[0] == '參與' for x in log) and g.scene is None and ('關掉說明',) in log

import os, sys; HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))      # tests/sim → 專案根目錄
import json, sys; sys.path.insert(0, HERE)
from hub import *
from test_quest import make, limit, reader
from bot.quest import Quests
from bot.play import Play
from bot.ai import Helper
from bot import archive


def show(said): print('\n'.join(f'{a:4d}s {b}' for a, b in said))


def start(ai=None, **k):
    clk, g, run, body, said = make(); chores(g); hub(g); run.stopped = limit(clk, 5000)
    helper = Helper('k', send=ai) if ai else Helper('')
    return clk, g, run, body, said, Play(body, Quests(body, helper), helper, {})


def test_read():
    clk, g, run, body, said, play = start(); cards = play.read_list(); show(said)
    print([(c.title, c.left, c.state, c.kinds, c.hours) for c in cards])
    assert [(c.title, c.left) for c in cards] == [(e.name, e.left) for e in g.events_all] and cards[2].state == 'locked' and cards[4].state == 'going' and cards[3].kinds == ('劇情', '休閒') and cards[3].hours == 1.5


def test_unreadable():
    """清單打開了但卡片的位置全部對不上（3.4 量錯畫面大小時就是這樣）：要說讀不出來，不能說成 0 星瓊。真的沒有活動時才是 0。"""
    from bot.body import Stuck
    clk, g, run, body, said, play = start(); real = archive.read; where = lambda: [b for _, b in said]
    archive.read = lambda view: []
    try:
        play.read_list(); raise AssertionError('應該要說讀不出來')
    except Stuck as e: print(e); assert '讀不出來' in str(e)
    finally: archive.read = real
    g.events_all = []; assert play.read_list() == [] and '常時傳略還有 0 個活動，共 0 星瓊' in where()


def test_back_in_front():
    """遊戲被切到後面再切回來：牌子不能一直停在「遊戲不在最前面」。"""
    clk, g, run, body, said, play = start(); grab, left = body.hands.grab, [3]
    def away():
        if left[0]: left[0] -= 1; body.hands.reason = '遊戲不在最前面，切回遊戲就會繼續'; return None, None
        return grab()
    body.hands.grab = away; body.look(); words = [b for _, b in said]; print(words); assert words == ['遊戲不在最前面，切回遊戲就會繼續', '看到遊戲了，接著跑']


def timed(g, *more):
    g.timed_all = [Limited('阿哈覺得你需要', '5天10小時', 20, 2, '星軌專票'), Limited('劇場版絨絨號：歡鬧廚房', '5天8小時', 1200, kind='game'), Limited('星際和平盛典：成名之路', '5天8小時', 600),
                   Limited('泡泡大作戰', '12天3小時', 800, 200), Limited('巡星之禮', '19小時40分', 600, 600), *more, Limited('無名客的假期', '', 900, part='即將開啟')]


def test_focus_read():
    """旅程焦點：每一個限時活動的剩餘、期限、是星瓊還是車票、開始了沒有都要對，加起來和上面的總數一樣。"""
    clk, g, run, body, said, play = start(); timed(g, *[Limited(f'第{n}號{w}的委託', f'{n}天{n}小時', 100+n*10) for n, w in zip(range(2, 9), '紅橙黃綠藍靛紫')]); t = clk.t
    rows, sums, why = play.read_focus(); show(said); assert not why; print(sums, [(r.title, r.left, r.full, r.unit, r.state, round(r.days, 2)) for r in rows], round(clk.t-t))
    assert [(r.title.replace('：', ':'), r.left, r.full, r.unit, r.state) for r in rows] == [(e.name.replace('：', ':'), e.left, e.full, e.unit, 'open' if e.part == '進行中' else 'locked') for e in g.timed_all]
    assert sums == {'星瓊': (800, 200*4+1200+600+600+900+sum(100+n*10 for n in range(2, 9))), '星軌專票': (2, 20)} and abs(rows[1].days-5.33) < .05 and abs(rows[4].days-.82) < .02 and not any(x[1] in ('開', '捲空了') for x in g.log)


def test_focus_play():
    """先玩限時的：兩個戰鬥型做完，小遊戲沒有 AI 也沒有人就跳過；還沒開始的、車票的不碰；進度記進帳本。"""
    from bot.pilot import Pilot; from bot.ledger import Ledger; import bot.pilot as P
    clk, g, run, body, said, play = start(); timed(g); g.events_all = g.events_all[:1]; pilot = Pilot(body.hands, body.reader, run, {'jade': {'event_minutes': 200}}, {'characters': {}}, Ledger()); pilot.body = body; pilot._play = lambda: play
    total, rest = pilot.events(); show(said); print(total, rest, pilot.ledger['timed'], pilot.ledger['tries']); opened = [x[2] for x in g.log if x[1] == '開']
    assert total == 600+600+300 and opened.index('星際和平盛典：成名之路') < opened.index('泡泡大作戰') < opened.index('評書奇譚') and '無名客的假期' not in opened and '阿哈覺得你需要' not in opened
    assert len(rest) == 1 and '歡鬧廚房' in rest[0] and {c['title'][:2]: c['left'] for c in pilot.ledger['timed']}['星際'] == 0
    words = pilot.peek(); print(words); assert words == ['限時活動 1 個：還有 1,200 星瓊、18 張星軌專票，最早的 5 天後結束', '「常時傳略」裡沒有還能拿星瓊的活動了'] or words[0].startswith('限時活動')


def test_veil():
    """一開始頁面上蓋著轉圈圈的讀取，點和捲都沒有用：等它過去再讀，清單不能少。"""
    clk, g, run, body, said, play = start(); many(g, 24); g.hubtab = '常時傳略'; g.scene = Hub(g); g.scene.top = 900; g.scene.veil = clk.t+9
    cards = play.read_list(); show(said); assert [c.left for c in cards] == [e.left for e in g.events_all]


def many(g, n): g.events_all = [Event(f'{"甲乙丙丁戊己庚辛壬癸"[k % 10]}{"子丑寅卯辰巳午未"[k % 8]}的第{k+1}次考驗', f'第{k+1}段說明', ('戰鬥|約1小時', '劇情|休閒|約1.5小時')[k % 2], 100+k*10) for k in range(n)]


def test_whole_list():
    """四十個活動：有捲軸和沒有捲軸都要從頭讀到尾，一個不少。"""
    for no_bar in (False, True):
        clk, g, run, body, said, play = start(); many(g, 41); g.no_bar = no_bar; t = clk.t; cards = play.read_list(); print('沒有捲軸' if no_bar else '有捲軸', len(cards), round(clk.t-t), '秒')
        assert [c.left for c in cards] == [e.left for e in g.events_all] and not any(x[1] == '捲空了' for x in g.log)


def test_stuck_list():
    """怎麼捲都不動：要說捲不動，不能把讀到的一小段當成全部。"""
    from bot.body import Stuck
    clk, g, run, body, said, play = start(); many(g, 20); play.open_list(); drag = body.hands.drag; body.hands.drag = lambda *a, **k: clk.wait(.6)
    try: play.read_list(); raise AssertionError('應該要說捲不動')
    except Stuck as e: print(e); assert '捲不動' in str(e)


def test_find():
    """清單上有很像的名字：要找到對的那一張；做完消失的要說沒有；讀錯兩個字的還是找得到。"""
    from dataclasses import replace
    clk, g, run, body, said, play = start(); many(g, 30); cards = play.read_list(); log = []
    for k in (29, 0, 14, 22, 7): t = clk.t; hit = play.find(cards[k]); log.append((k, hit.title, round(clk.t-t))); assert hit.title == cards[k].title and hit.left == cards[k].left
    gone = cards[17]; g.events_all[17].left = 0; t = clk.t; assert play.find(gone) is None; log.append(('消失的', round(clk.t-t)))
    g.events_all[5] = Event('星際幻寵樂園大冒險', '蒐集幻寵，贏下碰碰挑戰賽', '休閒|約1小時', 500); play._top(); card = next(c for v, cs in play._glide(archive.read) for c in cs if c.left == 500); wrong = replace(card, title=card.title.replace('險', '臉'), note=card.note.replace('幻', '幼').replace('贏', '嬴')); hit = play.find(wrong); log.append((wrong.title, hit and hit.title)); print(log); assert hit and hit.left == 500


def test_fight_and_story():
    """沒有 AI、也沒有人在旁邊：戰鬥型和劇情型自己做完，小遊戲跳過。"""
    clk, g, run, body, said, play = start(); cards = {c.title: c for c in play.read_list()}
    out = {n: play.event(cards[n]) for n in ('評書奇譚', '小狗去哪了', '數字方塊', '杯中逸事')}; show(said); print(out); log = [x[1:] for x in g.log]
    assert out['評書奇譚'][:2] == (300, 0) and out['小狗去哪了'][:2] == (200, 0) and out['數字方塊'][:2] == (0, 100) and out['杯中逸事'][0] == 0
    assert not any(x[0] in ('買禮包', '商店', '亂選') for x in log)


def test_ai_game():
    """小遊戲交給 AI：看圖點三個色塊；第一次點錯會被告知畫面沒變。"""
    seen = []
    def ai(url, headers, body):
        text = body['messages'][0]['content'][1]['text']; seen.append(text); X = lambda x: round((1600/2+x-640)*1120/1600); n = len(seen)
        do = [[dict(a='tap', x=5, y=5)], [dict(a='tap', x=X(300), y=231), dict(a='tap', x=X(640), y=231)], [dict(a='tap', x=X(980), y=231)]]
        return {'content': [{'type': 'text', 'text': json.dumps(dict(see='三個色塊', do=do[min(n-1, 2)], memo='要照紅綠藍的順序'), ensure_ascii=False)}], 'usage': dict(input_tokens=1500, output_tokens=80)}
    clk, g, run, body, said, play = start(ai); card = next(c for c in play.read_list() if c.title == '數字方塊'); out = play.event(card); show(said); print(out, play.agent.notes, play.agent.helper.tokens); print(seen[-1][:700])
    assert out[:2] == (100, 0) and play.agent.notes == {'數字方塊': '要照紅綠藍的順序'} and len(seen) <= 4 and play.agent.helper.tokens[0] >= 3000 and '畫面沒變' in seen[1]


CODES = [dict(server=s, expires_at=e, code=c) for s, e, c in (('cn', '2099-12-31T23:59:59+08:00', 'SR8888'), ('global', '2026-01-01T00:00:00+08:00', 'old1'), ('global', '2099-12-31T23:59:59+08:00', 'STARRAILGIFT'), ('global', '2099-12-31T23:59:59+08:00', 'farewell'), ('global', '2099-12-31T23:59:59+08:00', 'omega'))]


def test_claims():
    from bot.chores import Chores; from bot.claims import Claims
    clk, g, run, body, said, play = start(); extras(g); g.tasks = [1, 2, 2, 1]; memo = {}; c = Claims(body, Chores(body), play, memo, get=lambda: CODES); done = dict(c.all()); show(said); print(done, memo); log = [x[1:] for x in g.log]
    assert memo['codes'] == {'starrailgift': 'ok', 'farewell': 'no', 'omega': 'ok'} and [x[1] for x in log if x[0] == '兌換'] == ['STARRAILGIFT', 'farewell', 'omega']
    assert {('領', '行動目標', 0), ('領', '行動目標', 3), ('領', '行動摘要'), ('領', 'mail'), ('領', 'ach'), ('領', 'journey'), ('領', '簽到'), ('領', '福利'), ('領', 'ev0'), ('領', 'ev1'), ('試用完',)} <= set(log) and not any(x[0] in ('買禮包', '亂選', '亂點') for x in log)


def test_claims_with_only_used_codes():
    """所有兌換碼都用過了，手機仍要領既有郵件和回歸簽到，各領一次。"""
    from bot.chores import Chores
    from bot.claims import Claims
    _, g, run, body, _, play = start()
    extras(g)
    g.codes.clear()
    done = dict(Claims(body, Chores(body), play, get=lambda: CODES[2:4]).all())
    log = [x[1:] for x in g.log]
    assert [x[1] for x in log if x[0] == '兌換'] == ['STARRAILGIFT', 'farewell']
    assert '已使用 2 個' in done['兌換碼']
    assert log.count(('領', '簽到')) == 1
    assert '三日簽到：已領取' in done['回歸活動']
    assert log.count(('領', 'mail')) == 1
    assert done['信箱'] == '領完了'
    assert not any(x[0] in ('買禮包', '亂選', '亂點') for x in log)


def test_claims_while_the_player_touches():
    """領獎的時候玩家每隔一陣子碰一下螢幕：先讓他用，放開 4 秒接著領，一樣都不能少，也不能整個停掉。"""
    from bot.chores import Chores; from bot.claims import Claims
    clk, g, run, body, said, play = start(); extras(g); g.tasks = [1, 2, 2, 1]; bridge = body.hands.bridge; memo = {}; last = [clk.t]
    def touch(dt):
        if clk.t-last[0] > 17: bridge.person = last[0] = clk.t
    clk.hooks.append(touch); c = Claims(body, Chores(body), play, memo, get=lambda: CODES[2:3]); done = dict(c.all()); show(said); print(done); log = [x[1:] for x in g.log]; waited = sum('先讓你用' in b for _, b in said)
    assert waited >= 5 and {('領', 'mail'), ('領', 'ach'), ('領', 'journey'), ('領', '簽到'), ('領', '福利'), ('領', 'ev0'), ('領', 'ev1'), ('試用完',)} <= set(log) and not any(x[0] in ('買禮包', '亂選', '亂點') for x in log)


def test_gift_page():
    """活動頁左邊有一個橫幅會打開另一頁（標題不一樣、有自己的分頁）：裡面領完要回來，後面的活動一個都不能漏。兌換碼遇到網路異常會再試。"""
    from bot.chores import Chores; from bot.claims import Claims
    clk, g, run, body, said, play = start(); extras(g); g.gifts = True; g.flaky = 1; memo = {}; Events.TABS = ['五星角色試用', '巡光之禮', '花藏繁生', '泡泡大作戰', '重逢簽到禮包']
    c = Claims(body, Chores(body), play, memo, get=lambda: CODES[2:4], listed=['泡泡大作戰']); done = dict(c.all(only=('codes', 'events'))); show(said); print(done, memo); log = [x[1:] for x in g.log]
    assert {('領', 'gift1'), ('領', 'gift3'), ('領', 'ev0'), ('領', 'ev1'), ('試用完',)} <= set(log) and not any(x[0] in ('買禮包', '亂選', '亂點') for x in log) and '看了 5 個活動' in done['活動頁'] and '「重逢簽到禮包」付費分頁' in done['活動頁'] and '泡泡大作戰' not in memo['events']
    assert memo['codes'] == {'starrailgift': 'ok', 'farewell': 'no'} and [x[1] for x in log if x[0] == '兌換'] == ['STARRAILGIFT', 'STARRAILGIFT', 'farewell']


def test_lookalike():
    """右上角有暫停鈕、看起來像戰鬥的小遊戲，也要交給 AI，不能一直等它打完。"""
    seen = []
    def ai(url, headers, body):
        n = len(seen); seen.append(1); return {'content': [{'type': 'text', 'text': json.dumps(dict(see='點紅球', do=[dict(a='tap', x=round((800+500+min(n, 2)*140-640)*1120/1600), y=252)]), ensure_ascii=False)}]}
    clk, g, run, body, said, play = start(ai); g.events_all = [Event('紅球大賽', '點紅球', '休閒|約1小時', 120, kind='arcade')]; t = clk.t; out = play.event(play.read_list()[0]); show(said); print(out, len(seen), clk.t-t); assert out[:2] == (120, 0) and len(seen) <= 5 and clk.t-t < 300          # 照真手機的速度讀字大約 200 秒


def test_trapped():
    """被留在活動專用的場景裡：從選單離開，後面的活動照樣玩。"""
    clk, g, run, body, said, play = start(); g.events_all = [Event('迷宮挑戰', '走不出去', '戰鬥|約1小時', 90, kind='trap'), Event('評書奇譚', '沉浸評書演繹今古傳奇', '戰鬥|約1小時', 300)]
    cards = play.read_list(); out = [play.event(c) for c in cards]; show(said); print(out); assert out[0][:2] == (0, 90) and out[1][:2] == (300, 0) and any(x[1] == '離開' for x in g.log)


def test_arcade_alone():
    """同一個小遊戲，沒有 AI 也沒有人：從暫停離開，接著玩下一個活動。"""
    clk, g, run, body, said, play = start(); g.events_all = [Event('紅球大賽', '點紅球', '休閒|約1小時', 120, kind='arcade'), Event('評書奇譚', '沉浸評書演繹今古傳奇', '戰鬥|約1小時', 300)]
    cards = play.read_list(); out = [play.event(c) for c in cards]; show(said); print(out, round(clk.t-1000)); assert out[0][0] == 0 and out[1][:2] == (300, 0) and any(x[1] == '離開' for x in g.log) and clk.t-1000 < 900


def test_dead_button():
    """按鈕按了沒有反應，也沒有人在旁邊：只跳過這一個活動，後面的照樣玩。"""
    clk, g, run, body, said, play = start(); g.events_all = [Event('失物招領處', '拿回被搶走的東西', '戰鬥|約1小時', 120, kind='dead'), Event('評書奇譚', '沉浸評書演繹今古傳奇', '戰鬥|約1小時', 300)]
    cards = play.read_list(); t = clk.t; out = [play.event(c) for c in cards]; show(said); print(out, round(clk.t-t), sum(x[1] == '沒反應' for x in g.log)); assert out[0][:2] == (0, 120) and out[1][:2] == (300, 0) and sum(x[1] == '沒反應' for x in g.log) <= 4


def test_words():
    from bot import words as W; f = W.fold
    assert all(W.takes(f(x)) for x in ('領取', '一鍵領取', '領取全部獎勵', '領取獎勵', '可領取')) and not any(W.takes(f(x)) for x in ('已領取', '領取記錄', '未領取'))
    assert all(W.starts(f(x)) for x in ('開始培育', '前往聽書', '進入下一個經營日', '開始挑戰', '進入第2關', '前往參與', '繼續賽程')) and not any(W.starts(f(x)) for x in ('前往商店', '前往兌換', '前往儲值', '前往躍遷', '開始日期', '前往問卷', '前往編輯隊伍', '已開始'))


def test_comeback_icon():
    """回歸玩家主畫面的藍圈圖示：斷成好幾截也要認得，直接打開清單，不用繞活動頁。"""
    clk, g, run, body, said, play = start(); extras(g); g.comeback = Hub; timed(g); cards = play.read_list(); rows, sums, why = play.read_focus(); show(said); log = [x[1:] for x in g.log]; print(log)
    assert len(cards) == 6 and len(rows) == 6 and ('藍圈',) in log and ('open', 'event') not in log


def test_event_icon_moved():
    """上方的活動圖示換了位置（按了沒反應）：改從手機選單的「旅情事記」進去。"""
    clk, g, run, body, said, play = start(); extras(g); g.pages['event_menu'] = g.pages.pop('event'); cards = play.read_list(); show(said); assert len(cards) == 6 and not any('等你幫忙' in b for _, b in said)


def ring(g):
    """上方那排圖示多一個回歸活動的藍圈，點了通到「循星歸程」；旁邊那格是限時商店。"""
    g.comeback = Hub; g.pages = {**g.pages, 'event': Events}; Events.e = Event('泡泡大作戰', '', '', 1, kind='game')


def test_entrance():

    clk, g, run, body, said, play = start(); ring(g); sky = g.background; teal = Image.new('RGB', (150, 110), (38, 128, 148))
    def back(*a): im = sky(*a); im.paste(teal, (round(g.w-g.pad-(1280-667))-75, 0)); return im
    g.background = back; v = body.look(); assert v.map is not None and play._comeback(v) == 667; t = clk.t; assert play.reach() and clk.t-t < 20 and play.book == {'回歸入口': 667} and not any(x[1] == 'open' and x[2] == 'event' for x in g.log), (clk.t-t, play.book)
    g.scene = None; seen = play._comeback; Play._comeback = staticmethod(lambda v: None); play.book.clear()
    try:
        t = clk.t; assert play.reach() and clk.t-t < 15 and play.book == {'回歸入口': 667}; print('一格一格試 %.0f 秒' % (clk.t-t))
        # 兩個入口都沒有：從活動頁上面的「獎勵進度」進去
        g.scene = None; g.comeback = None; play.book.clear(); t = clk.t; assert play.reach() and clk.t-t < 45 and '回歸入口' not in play.book; print('從獎勵進度進去 %.0f 秒' % (clk.t-t))
        # 活動頁也通不到，玩家自己打開了那一頁
        g.scene = None; Events.draw, old = (lambda self, g, d=Events.draw: no_pill(d(self, g))), Events.draw
        def no_pill(c): c.d.rectangle((c.X('L', 270), 10, c.X('L', 480), 66), fill='#20232c'); c.hot = [h for h in c.hot if not c.X('L', 300) < (h[0][0]+h[0][2])/2 < c.X('L', 470) or h[0][3] > 70]; return c
        t = clk.t; helped = []
        def help(dt):
            if clk.t-t > 14 and not helped: helped.append(1); g.scene = Hub(g)
        clk.hooks.append(help); assert play.reach() and clk.t-t < 26, clk.t-t
    finally: Play._comeback = staticmethod(seen); Events.draw = old


def test_late_code():
    """兌換碼先跳「網路異常」、晚幾秒才跳「兌換成功」：要算成功、把通知關掉、去領信箱。"""
    from bot.chores import Chores; from bot.claims import Claims
    clk, g, run, body, said, play = start(); extras(g); g.late = 1; memo = {}; done = dict(Claims(body, Chores(body), play, memo, get=lambda: CODES).all(only=('codes',))); show(said); print(done, memo)
    assert memo['codes'] == {'starrailgift': 'ok', 'farewell': 'no', 'omega': 'ok'} and '信箱也領了' in done['兌換碼'] and [x[2] for x in g.log if x[1] == '兌換'] == ['STARRAILGIFT', 'farewell', 'omega'] and g.popup is None


def test_notice():
    """只有一顆「確認」的通知（裡面有「兌換」兩個字）：按掉就好，不要一直點叉叉的位置。真的要花東西的照樣取消。"""
    clk, g, run, body, said, play = start(); g.popup = Popup('兌換成功，請前往信箱領取獎勵', lambda: setattr(g, 'popup', None)); assert play.respond.home(20) and g.popup is None
    out = []; g.popup = Popup('是否消耗160星瓊兌換1張星軌專票？', lambda: out.append('花了'), lambda: (out.append('取消'), setattr(g, 'popup', None))); assert play.respond.home(20) and out == ['取消']

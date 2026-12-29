import os, sys; HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_quest import *


class Paper:
    """看完關掉就好的整頁畫面（信、公告）。"""
    def __init__(self, g, text, done): self.g, self.text, self.done = g, text, done
    def draw(self, g): c = Canvas(g, '#2c2a26'); c.text(g.w/2, 130, '緹安找到的信件', 28, bold=True, anchor='mm'); c.text(g.w/2, 300, self.text, 22, anchor='mm'); c.text(g.w/2, 340, '信紙的背面還有幾行字。', 22, anchor='mm'); closer(g, c); X = c.X('R', 1237); c.spot(X, 39, 26, self.shut); return c
    def shut(self): self.g.note('看完'); self.g.scene = None; self.done()


class Lock(Paper):
    """要解的機關：關掉之後任務沒有往前。"""
    def draw(self, g):
        c = Canvas(g, '#20242c'); c.text(c.X('L', 88), 25, '解開謎題', 20); closer(g, c); X = c.X('R', 1237); c.spot(X, 39, 26, self.shut)
        for k in range(9): x, y = g.w/2-90+k % 3*90, 270+k//3*90; c.d.rectangle((x-38, y-38, x+38, y+38), fill='#3d4a63'); c.text(x, y, str((k*4+3) % 9+1), 26, anchor='mm')
        return c


class HandIn:
    """交付頁：要先選交哪一個，選了「交付」才有用。picked：不用選，已經放好了。"""
    def __init__(self, g, things, done, picked=False): self.g, self.things, self.done, self.picked = g, things, done, 0 if picked else None
    def draw(self, g):
        c = Canvas(g, '#3a3f4c'); c.text(c.X('L', 88), 25, '交付道具', 20); closer(g, c)
        for k, n in enumerate(self.things): x = g.w/2+k*120; c.d.rectangle((x-50, 252, x+50, 352), fill='#59627a' if self.picked == k else '#2b2f39'); c.text(x, 335, n, 18, anchor='mm'); c.spot(x, 302, 50, lambda k=k: setattr(self, 'picked', k))
        c.button(g.w/2, 640, '交付', self.give, 250); return c
    def give(self):
        self.g.note('交付', self.picked)
        if self.picked is not None: self.g.scene = None; self.done()


class Chat:
    """訊息頁：左邊是聯絡人，右邊是對話；對方隔一下才說下一句，輪到自己時下面有幾個選項。"""
    LINES = [['在嗎？'], ['我在太空站找到一個奇怪的東西！'], ('那是什麼？', '先別碰它。'), ['好，我拍給你看。'], ('我馬上過去。',), ['等你喔！']]
    def __init__(self, g, done): self.g, self.done, self.i, self.age = g, done, 0, 0
    def tick(self, dt):
        self.age += dt
        if self.i < len(self.LINES)-1 and isinstance(self.LINES[self.i], list) and self.age > 1.6: self.i += 1; self.age = 0
    def draw(self, g):
        c = Canvas(g, '#e9e9ee'); c.text(c.X('L', 88), 25, '訊息', 20, '#222'); closer(g, c); c.poly('close', c.X('R', 1237), 39, 30, 30, '#333'); c.spot(c.X('R', 1237), 39, 26, self.leave)
        for k, n in enumerate(('三月七', '丹恆', '姬子')): c.d.rectangle((c.X('L', 60), 90+k*90, c.X('L', 360), 170+k*90), fill='#d5d7de' if k else 'white'); c.text(c.X('L', 130), 130+k*90, n, 22, '#222')
        y = 120
        for line in self.LINES[:self.i+1]:
            if isinstance(line, list): c.d.rounded_rectangle((g.w*.42, y-20, g.w*.42+40+22*len(line[0]), y+20), 12, fill='white'); c.text(g.w*.42+20, y, line[0], 20, '#222'); y += 62
        if isinstance(self.LINES[self.i], tuple):
            for k, t in enumerate(self.LINES[self.i]): c.button(g.w*.7, 560+k*62, t, lambda t=t: self.say(t), 420, 46, '#ffffff')
        return c
    def say(self, t): self.g.note('回訊息', t); self.i += 1; self.age = 0
    def leave(self):
        self.g.scene = None
        if self.i >= len(self.LINES)-1: self.g.note('看完訊息'); self.done()


class Camera:
    """相機：右邊中間白色圓鈕、上面一台灰色的相機（大小和位置照 StarRailCopilot 量的，其他都是猜的）。按了會跳出照片，關掉才回來。
    aim：要對著哪個方向（差 25 度以內）才算數，沒有寫就是隨便拍一張都行。"""
    def __init__(self, g, done, aim=None): self.g, self.done, self.aim, self.shown = g, done, aim, False; self.yaw = g.world.yaw if g.world else 0
    def draw(self, g):
        c = Canvas(g, '#000'); c.im.paste(g.background((90, 110, 130), (120, 100, 80))); c.d = ImageDraw.Draw(c.im); c.poly('close', c.X('R', 1232), 38, 30, 30, 'white')
        if self.shown:
            c.d.rectangle((g.w/2-420, 90, g.w/2+420, 560), fill='#c8d4dc'); c.button(g.w/2-160, 640, '編輯', lambda: g.note('編輯')); c.button(g.w/2+160, 640, '儲存', lambda: g.note('儲存')); c.spot(c.X('R', 1232), 38, 26, self.look); return c
        x, y = c.X('R', 1140), 359; c.d.ellipse((x-40, y-40, x+40, y+40), fill='#f2f2f2'); c.under = '#f2f2f2'; c.poly('shutter', x, y, 40, 31, '#969b96'); c.spot(x, y, 40, self.shoot)
        c.spot(c.X('R', 1232), 38, 26, self.leave); c.text(c.X('L', 88), 40, '請在前方拍攝目標對象', 18); return c
    def drag(self, dx, dy, x, y): self.yaw = (self.yaw+dx*self.g.LOOK) % 360
    def shoot(self): self.shown = True; self.g.note('拍', round(self.yaw)); self.good = self.aim is None or abs((self.yaw-self.aim+180) % 360-180) < 25
    def look(self):
        self.shown = False
        if self.good: self.g.scene = None; self.done()
    def leave(self): self.g.note('離開相機'); self.g.scene = None


class Phone:
    """手機選單：右邊一排圖示沒有字，相機是第四個（真畫面的位置）。"""
    def __init__(self, g, camera): self.g, self.camera = g, camera
    def draw(self, g):
        c = Canvas(g, '#16324a'); closer(g, c)
        for k, n in enumerate(('商店', '好友', '委託', '旅情事記', '合成', '成就', '訊息', '無名勳禮', '躍遷', '角色', '指南', '導航')): c.text(c.X('R', 760)+k % 4*108, 340+k//4*108, n, 18)
        x = c.X('R', 1237); c.d.rounded_rectangle((x-16, 468, x+16, 493), 4, outline='#b9bec8', width=3); c.d.ellipse((x-7, 474, x+7, 488), outline='#b9bec8', width=3); c.spot(x, 480, 24, self.camera); return c


class Jump:
    """「二次元JUMP！」：沒有小地圖，右上角的叉叉會離開。玩了一陣子才出現「快速開拓」。"""
    def __init__(self, g, done): self.g, self.done, self.age = g, done, 0
    def tick(self, dt): self.age += dt
    def draw(self, g):
        c = Canvas(g, '#2d4a3a'); closer(g, c); c.spot(c.X('R', 1237), 39, 26, self.leave); c.d.rectangle((0, 560, g.w, 720), fill='#6a4a2a'); c.text(c.X('L', 88), 40, '抵達終點', 20)
        if self.age > 90: c.button(c.X('R', 1130), 120, '快速開拓', self.ask, 180)
        return c
    def ask(self):
        def yes(): self.g.popup = None; self.g.scene = None; self.g.note('快速開拓'); self.done()
        self.g.popup = Popup('您將跳過部分玩法體驗，直接傳送到目標點。是否繼續？', yes, lambda: setattr(self.g, 'popup', None))
    def leave(self): self.g.note('離開關卡'); self.g.scene = None


class Vow:
    """劇情演到一半要你動手（字是官方文字表上的，按鈕長什麼樣子、在哪裡沒有真畫面）：在圈圈上按住兩秒，或往右滑一下。點一下沒有用。"""
    def __init__(self, g, text, done, ring=(0, -75), slide=False): self.g, self.text, self.done, self.ring, self.slide = g, text, done, ring, slide
    def draw(self, g):
        c = Canvas(g, '#000'); c.im.paste(g.background((40, 30, 60), (70, 50, 40))); c.d = ImageDraw.Draw(c.im); c.text(g.w/2, 600, self.text, 22, anchor='mm')
        if not self.slide: x, y = self.at(); c.d.ellipse((x-34, y-34, x+34, y+34), outline='#f0dca0', width=5)
        return c
    def at(self): return (self.g.w/2, 360) if self.ring is None else (self.g.w/2+self.ring[0], 600+self.ring[1])
    def tap(self, x, y):
        a, b = self.at(); self.g.note('按', round(self.g.held, 1))
        if not self.slide and self.g.held >= 2 and math.hypot(x-a, y-b) < 40: self.go()
    def drag(self, dx, dy, x, y):
        self.g.note('滑', round(dx), round(dy))
        if self.slide and dx > 200: self.go()
    def go(self): self.g.note('動手'); self.g.scene = None; self.done()


class Choice:
    """程式看不懂的劇情畫面：兩塊圖，沒有對話選項的圖示，點旁邊沒有用。"""
    def __init__(self, g, done): self.g, self.done = g, done
    def draw(self, g):
        c = Canvas(g, '#1c2030'); c.text(g.w/2, 120, '選擇你要相信的人', 28, bold=True, anchor='mm')
        for k, n in enumerate(('來古士', '昔漣')): c.d.rectangle((g.w/2-320+k*340, 200, g.w/2-40+k*340, 520), fill='#3d4a63'); c.text(g.w/2-180+k*340, 480, n, 22, anchor='mm')
        return c
    def go(self): self.g.scene = None; self.done()


def side(steps, seconds=600, name='尋找失物', **kw):
    clk, g, run, body, said = make(w=1560, pad=64, **kw); demo(g); q = Quest(g, name, steps); g.quests = [('開拓任務', []), ('冒險任務', [q])]; run.stopped = limit(clk, seconds)
    return clk, g, run, body, said, q


def play(clk, g, body, said, error=None):
    try: Quests(body).play('side')
    except Stuck as stuck: error = str(stuck)
    print('\n'.join(f'{a:4d}s {b}' for a, b in said)); print('模擬 %.0f 秒' % (clk.t-1000), error); return error


def test_three_clues():
    """找線索 0/3：三個都寫著「調查」，步驟的字只差一個數字；第二個和第三個在背後。"""
    use = dict(prompt='調查', kind='go', do=lambda q: q.next())
    clk, g, run, body, said, q = side([dict(goal=f'尋找線索 {k}/3', spot=s, **use) for k, s in enumerate((at(2, 7), at(8, 7), at(1, 1)))])
    assert not play(clk, g, body, said) and q.over and [x[1] for x in g.log].count('use') == 3 and clk.t-1000 < 260


def test_same_words_every_step():
    """每一步寫的字都一樣（主線常這樣），同一個人要找三次，中間都是對話。"""
    talk = lambda q: setattr(q.g, 'scene', Talk(q.g, ['嗯……', '再陪我走一段吧。'], q.next))
    clk, g, run, body, said, q = side([dict(goal='跟緹寧四處轉轉', spot=at(x, y), prompt='緹寧', do=talk) for x, y in ((2, 7), (2, 7), (7, 7), (7, 7), (2, 6))])
    assert not play(clk, g, body, said) and q.over and [x[1] for x in g.log].count('use') == 5


def test_hand_in():
    """交東西：一次已經放好，一次要自己選。"""
    give = lambda *a, **k: (lambda q: setattr(q.g, 'scene', HandIn(q.g, a, q.next, **k)))
    clk, g, run, body, said, q = side([dict(goal='將零件交給鋮傑', spot=at(2, 7), prompt='鋮傑', do=give('機巧零件', picked=True)), dict(goal='交付「特調配方」', spot=at(2, 7), prompt='調飲機', kind='go', do=give('特調配方', '舊照片'))])
    assert not play(clk, g, body, said) and q.over and any('交出去' in b for _, b in said)


def test_hand_in_precious():
    """要交的是專票：不替玩家決定，關掉、記下來，後面的支線照樣做。"""
    clk, g, run, body, said, q = side([dict(goal='交付信物', spot=at(2, 7), prompt='信使', do=lambda q: setattr(q.g, 'scene', HandIn(q.g, ['星軌專票'], q.next, picked=True)))]); other = Quest(g, '尋找走失的貓', [dict(goal='在廣場尋找貓的蹤跡', spot=at(2, 7), prompt='調查', kind='go', do=lambda q: q.next())]); g.quests[1][1].append(other)
    assert '尋找失物' in play(clk, g, body, said) and any('珍貴' in b for _, b in said) and other.over and not any(x[1] == '交付' for x in g.log)


def test_letter():
    """點開一封信：看完關掉，任務就往前了，不用找玩家。"""
    clk, g, run, body, said, q = side([dict(goal='閱讀緹安找到的信件', spot=at(2, 7), prompt='信件', kind='go', do=lambda q: setattr(q.g, 'scene', Paper(q.g, '給未來的你', q.next)))])
    assert not play(clk, g, body, said) and q.over and not any('等你幫忙' in b for _, b in said)


def test_lock_asks_for_help():
    """點開是機關：關掉一次沒有用，第二次打開就請玩家解，解開之後接著跑。"""
    clk, g, run, body, said, q = side([dict(goal='解開房間裡的謎題', spot=at(2, 7), prompt='機關', kind='go', do=lambda q: setattr(q.g, 'scene', Lock(q.g, '', lambda: None)))])
    def solve(dt):
        if run.waiting and isinstance(g.scene, Lock):
            g.waited = getattr(g, 'waited', 0)+dt
            if g.waited > 6: g.scene = None; q.next()
    clk.hooks.append(solve)
    assert not play(clk, g, body, said) and q.over and any('要解的機關' in b for _, b in said) and clk.t-1000 < 200


def test_messages():
    """要回訊息：打開訊息、一句一句回完再關掉。"""
    clk, g, run, body, said, q = side([dict(goal='回覆三月七的訊息', spot=None), dict(goal='與三月七交談', spot=at(2, 7), prompt='三月七', do=lambda q: q.next())])
    g.pages['message'] = lambda g: Chat(g, q.next if q.i == 0 else lambda: None)
    assert not play(clk, g, body, said) and q.over and [x[1] for x in g.log].count('回訊息') == 2


def test_wait_for_tomorrow():
    """要等現實時間的步驟：不要在那裡轉圈圈，先跳過。"""
    clk, g, run, body, said, q = side([dict(goal='等待青鏃的進一步聯絡', spot=None)])
    assert '尋找失物' in play(clk, g, body, said) and not any('等你幫忙' in b for _, b in said) and clk.t-1000 < 120


def test_borrowed_by_another_quest():
    """角色被別的任務佔用：開始追蹤會問要不要換過去，答應就好。"""
    clk, g, run, body, said, q = side([dict(goal='與三月七交談', spot=at(2, 7), prompt='三月七', do=lambda q: q.next())])
    class Page(QuestPage):
        def toggle(self, one):
            if one.tracked or getattr(one, 'freed', False): super().toggle(one); return
            def yes(): g.popup = None; one.freed = True; g.note('換過去'); self.toggle(one)
            g.popup = Popup('切換追蹤中的任務將會更改任務相關角色的佔用狀態。確定要切換追蹤嗎？', yes, lambda: setattr(g, 'popup', None))
    g.pages['quest'] = Page
    assert not play(clk, g, body, said) and q.over and any(x[1] == '換過去' for x in g.log)


def test_far_target_behind():
    """目標比小地圖還遠、又在背後：畫面上只有一個小箭頭，要會轉過去。小地圖邊上有沒有圖示都要行。"""
    for rim in (False, True):
        clk, g, run, body, said, q = side([{'goal': '與三月七交談', 'spot': at(12, 6), 'from': at(1, 1), 'yaw': 270, 'prompt': '三月七', 'do': lambda q: q.next()}]); g.RIM = rim
        assert not play(clk, g, body, said) and q.over and clk.t-1000 < 200


def test_thing_is_a_few_steps_from_the_marker():
    """要找的東西離標記還有十公尺左右：在附近走一圈就會看到，不用馬上找人幫忙。"""
    clk, g, run, body, said, q = side([dict(goal='在廣場尋找線索', spot=at(4, 7), thing=at(2, 6), prompt='調查', kind='go', do=lambda q: q.next())])
    assert not play(clk, g, body, said) and q.over and any('附近走一圈' in b for _, b in said) and not any('等你幫忙' in b for _, b in said)


def test_no_marker_at_all():
    """這一步沒有標記：點過任務、重新追蹤都沒有，就在附近走一圈。"""
    clk, g, run, body, said, q = side([{'goal': '和周圍的人聊聊', 'spot': None, 'thing': at(5, 6), 'from': at(2, 7), 'prompt': '迷路的旅客', 'do': lambda q: setattr(q.g, 'scene', Talk(q.g, ['你也迷路了嗎？'], q.next))}])
    assert not play(clk, g, body, said) and q.over and not any('等你幫忙' in b for _, b in said)


def test_nothing_to_find_still_asks():
    """走過一圈還是什麼都沒有：才請玩家幫忙，而且只走一圈。"""
    clk, g, run, body, said, q = side([dict(goal='在廣場尋找線索', spot=at(4, 7), prompt=None)], 1200)
    assert '尋找失物' in play(clk, g, body, said) and [b for _, b in said].count('在附近走一圈找找看') == 1


def test_photo_taken_by_the_quest():
    """對話完遊戲自己打開相機要合影：按一下快門、關掉照片，任務就往前。"""
    clk, g, run, body, said, q = side([dict(goal='告別開拓者和丹恆', spot=at(2, 7), prompt='丹恆', do=lambda q: (q.next(), setattr(q.g, 'scene', Camera(q.g, q.next)))), dict(goal='與開拓者和丹恆合影留念', spot=None)])
    assert not play(clk, g, body, said) and q.over and [x[1] for x in g.log].count('拍') == 1 and not any(x[1] in ('編輯', '儲存') for x in g.log)


def test_photo_has_to_find_the_target():
    """要拍雕像：自己從手機選單打開相機，轉一圈找到它。"""
    clk, g, run, body, said, q = side([dict(goal='拍攝雕像的照片', spot=at(2, 7), prompt=None), dict(goal='與三月七交談', spot=at(2, 7), prompt='三月七', do=lambda q: q.next())])
    g.pages['menu'] = lambda g: Phone(g, lambda: setattr(g, 'scene', Camera(g, q.next, 200)))
    assert not play(clk, g, body, said) and q.over and 2 <= [x[1] for x in g.log].count('拍') <= 9 and not any('等你幫忙' in b for _, b in said)


def test_puzzle_can_be_skipped_by_talking():
    """打開是機關：先問旁邊的人，有「（跳過解謎）」就選那一句，不用找玩家。"""
    clk, g, run, body, said, q = side([dict(goal='前往鑄魂區，打開大門', spot=at(2, 7), prompt='機關', kind='go', do=lambda q: setattr(q.g, 'scene', Lock(q.g, '', lambda: None)))]); plain = q.prompts
    talk = lambda: setattr(g, 'scene', Talk(g, ['這扇門有點麻煩。', [('讓我再試試。', 'go', lambda: setattr(g, 'scene', None)), ('用更懸鋒的方式前進！（跳過解謎）', 'go', lambda: (setattr(g, 'scene', None), q.next()))]], lambda: None))
    def prompts(dist):
        w, (x, y) = g.world, at(3.5, 7)
        return plain(dist)+([('格奈烏斯', talk, 'talk')] if math.hypot(x*3+1.5-w.x, y*3+1.5-w.y) < 3.5 else [])
    q.prompts = prompts
    assert not play(clk, g, body, said) and q.over and not any('等你幫忙' in b for _, b in said) and any(x[1] == 'pick' and '跳過解謎' in x[2] for x in g.log)


def test_jump_stage_waits_for_the_shortcut():
    """橫向跳躍的關卡：等「快速開拓」出來再按，不會自己把關卡關掉。"""
    clk, g, run, body, said, q = side([dict(goal='利用「二次元JUMP！」離開塔頂', spot=at(2, 7), prompt='二次元JUMP！', kind='go', do=lambda q: setattr(q.g, 'scene', Jump(q.g, q.next)))])
    assert not play(clk, g, body, said) and q.over and any(x[1] == '快速開拓' for x in g.log) and not any(x[1] == '離開關卡' for x in g.log)


def test_other_mode_is_passed_on_the_list():
    """任務停在「試用貨幣戰爭新系統」：在清單上就看得出來，不用傳送過去。"""
    clk, g, run, body, said, q = side([dict(goal='試用貨幣戰爭新系統', spot=at(2, 7), prompt='貨幣戰爭', do=lambda q: g.note('進去了'))], name='入畫奇航'); cat = Quest(g, '尋找走失的貓', [dict(goal='在廣場尋找貓的蹤跡', spot=at(2, 7), prompt='調查', kind='go', do=lambda q: q.next())]); g.quests[1][1].append(cat)
    assert not play(clk, g, body, said) and cat.over and not q.tracked and not any(x[1] == '進去了' for x in g.log) and any('先玩過別的玩法' in b for _, b in said)


def test_unlocking_quests_go_first():
    """清單很長，會開新玩法的支線排在最下面：先捲下去做完它，再做一般的，整段都在解謎的放最後。"""
    walk = lambda name: [dict(goal=f'在廣場尋找{name}的線索', spot=at(2, 7), prompt='調查', kind='go', do=lambda q: q.next())]
    clk, g, run, body, said, q = side(walk('外包工'), name='外包工'); rest = ['零片酬導演', '百變帕姆', '迷城追贓', '熱砂假日', '終末鼻菸膠捲']; g.quests[1][1].extend(Quest(g, n, walk(n)) for n in rest)
    assert not play(clk, g, body, said) and [x[2] for x in g.log if x[1] == 'done'] == ['終末鼻菸膠捲', '百變帕姆', '外包工', '零片酬導演', '迷城追贓', '熱砂假日']


def test_main_goes_on_with_the_next_one():
    """主線第一條要玩家決定（要交專票）：先做下一條，最後再告訴玩家第一條為什麼停。"""
    clk, g, run, body, said, q = side([dict(goal='交付信物', spot=at(2, 7), prompt='信使', do=lambda q: setattr(q.g, 'scene', HandIn(q.g, ['星軌專票'], q.next, picked=True)))], name='仇寇啊，且領受金血燒灼'); other = Quest(g, '不存在的鐵騎', [dict(goal='前往銀狼所說的房間', spot=at(2, 7), prompt='銀狼', do=lambda q: q.next())]); g.quests = [('開拓任務', [q]), ('開拓續聞', [other])]; error = None
    try: Quests(body).play('main')
    except Stuck as stuck: error = str(stuck)
    print('\n'.join(f'{a:4d}s {b}' for a, b in said)); print(error)
    assert error and '珍貴' in error and other.over and not any(x[1] == '交付' for x in g.log)


def test_hold_and_swipe_in_the_story():
    """劇情停在「長按交付火種」「滑動撕開封條」：照寫的做，圈圈在字的上面、正中間、左邊都按得到。"""
    for text, how in (('長按交付火種，完成你的使命。', {}), ('長按點亮星空', dict(ring=None)), ('長按尋回記憶', dict(ring=(-110, 0))), ('滑動撕開封條', dict(slide=True))):
        clk, g, run, body, said, q = side([dict(goal='交付火種', spot=at(2, 7), prompt='創世渦心', kind='go', do=lambda q: setattr(q.g, 'scene', Vow(q.g, text, q.next, **how)))])
        assert not play(clk, g, body, said) and q.over and any(x[1] == '動手' for x in g.log) and not any('等你幫忙' in b for _, b in said), text


def test_rewind_is_held():
    """「歐洛尼斯禱言」要按住三秒，點一下會變回去；「禱言神龕」點一下就好。"""
    rewind = lambda q: q.next() if q.g.held >= 3 else q.g.note('放開了')
    clk, g, run, body, said, q = side([dict(goal='利用禱言神龕，強化禱言', spot=at(2, 7), prompt='禱言神龕', kind='go', do=lambda q: q.next() if q.g.held < 1 else q.g.note('按太久')), dict(goal='用歐洛尼斯禱言移開碎石', spot=at(2, 7), prompt='歐洛尼斯禱言', kind='go', do=rewind)])
    assert not play(clk, g, body, said) and q.over and not any(x[1] in ('放開了', '按太久') for x in g.log)


def test_story_that_never_moves():
    """劇情停在程式看不懂的畫面：不會一直點下去，一兩分鐘就請玩家幫忙；玩家按了之後接著做。"""
    clk, g, run, body, said, q = side([dict(goal='見證結局', spot=at(2, 7), prompt='昔漣', do=lambda q: setattr(q.g, 'scene', Choice(q.g, q.next))), dict(goal='與三月七交談', spot=at(2, 7), prompt='三月七', do=lambda q: q.next())], 900); asked = []
    def person(dt):
        if isinstance(g.scene, Choice) and run.waiting and not asked: asked.append(clk.t)
        if asked and clk.t > asked[0]+20 and isinstance(g.scene, Choice): g.scene.go()
    g.clock.hooks.append(person)
    assert not play(clk, g, body, said) and q.over and asked and any('劇情停在' in b for _, b in said)


def middle(seconds=600):
    """劇情做到一半：清單上第一個主線是別的，正在追蹤第二個。"""
    clk, g, run, body, said, q = side([dict(goal='向阿格萊雅覆命', spot=at(2, 7), prompt='阿格萊雅', do=lambda q: q.next())], seconds, '仇寇啊，且領受金血燒灼'); q.look = GOLD
    now = Quest(g, '不存在的鐵騎', [dict(goal='前往銀狼所說的房間', spot=at(2, 7), prompt='銀狼', do=lambda q: q.next()), {'goal': '和周圍的人聊聊', 'spot': None, 'thing': at(5, 6), 'prompt': '迷路的旅客', 'do': lambda q: q.next()}], GOLD); now.tracked = True
    g.quests = [('開拓任務', [q]), ('開拓續聞', [now])]; g.quest = now; return clk, g, body, said, q, now


def main(clk, body, said, error=None):
    try: Quests(body).play('main')
    except Stuck as stuck: error = str(stuck)
    print('\n'.join(f'{a:4d}s {b}' for a, b in said)); print('模擬 %.0f 秒' % (clk.t-1000), error); return error


def test_quest_page_is_locked_in_the_middle():
    """「在目前的狀態下無法開啟」：任務頁打不開，也沒有標記。接著做正在追蹤的，做完打得開了再做清單上的。"""
    clk, g, body, said, q, now = middle(); g.pages['quest'] = lambda g: QuestPage(g) if now.over else g.note('打不開')
    assert not main(clk, body, said) and now.over and q.over and any('接著做正在追蹤的' in b for _, b in said) and not any('等你幫忙' in b for _, b in said)


def test_cannot_switch_in_the_middle():
    """「現在不能切換追蹤中的任務」：先把正在追蹤的做完，不會以為清單上的第一個壞掉了。"""
    clk, g, body, said, q, now = middle(); g.bound = now
    assert not main(clk, body, said) and now.over and q.over and [x[1] for x in g.log].count('不能換') <= 3 and not any('先跳過' in b for _, b in said)


def test_side_quests_say_which_main_quest_is_in_the_way():
    """要做支線，可是主線做到一半不能離開：說清楚是哪一個，不會亂做主線。"""
    clk, g, body, said, q, now = middle(); g.pages['quest'] = lambda g: g.note('打不開')
    g.quests.append(('冒險任務', [Quest(g, '尋找失物', [dict(goal='交談', spot=at(2, 7), prompt='三月七', do=lambda q: q.next())])]))
    assert '不存在的鐵騎' in play(clk, g, body, said) and not any(x[1] == 'use' for x in g.log)


def test_takes_the_lift_when_the_way_is_blocked():
    """標記在牆的另一邊，重新傳送也走不到：附近有升降梯，搭上去就走得到了。"""
    wide = lambda rows: [''.join(c*2 for c in row) for row in rows for _ in range(2)]
    low, high = wide(['############', '#....##....#', '#....##....#', '#....##....#', '#....##....#', '############']), wide(['############', *['#..........#']*4, '############'])
    clk, g, run, body, said, q = side([dict(goal='前往上層控制室', spot=at(9, 3), map=low, prompt='三月七', do=lambda q: q.next(), **{'from': at(1, 4)})], 900); plain = q.prompts
    def up(): g.note('升降梯'); w = g.world; g.scene = Loading(g, 2, lambda: (setattr(g, 'scene', None), setattr(g, 'world', World(high, at(3, 1), w.yaw))))
    def prompts(dist):
        w, (x, y) = g.world, at(3, 1)
        return plain(dist)+([('啟動升降梯', up, 'go')] if w.rows is low and math.hypot(x*3+1.5-w.x, y*3+1.5-w.y) < 3.5 else [])
    q.prompts = prompts
    assert not play(clk, g, body, said) and q.over and [x[1] for x in g.log].count('升降梯') == 1 and not any('等你幫忙' in b for _, b in said)


def test_shopping_is_left_to_the_player():
    """「幫帕姆買蘇打豆汁」打開商店：不買，馬上換下一個支線，不用等六分鐘。"""
    class Shop(Paper):
        def draw(self, g): c = Canvas(g, '#23262e'); c.text(c.X('L', 88), 25, '杜氏茶莊商店', 20); closer(g, c); c.spot(c.X('R', 1237), 39, 26, g.close); [c.text(c.X('L', 300+k*200), 300, n, 20) for k, n in enumerate(('蘇打豆汁', '熱浮羊奶', '仙人快樂茶'))]; c.button(c.X('R', 1100), 650, '購買', lambda: g.note('買了')); return c
    clk, g, run, body, said, q = side([dict(goal='前往星槎海，幫帕姆買蘇打豆汁', spot=at(2, 7), prompt='店主', do=lambda q: setattr(q.g, 'scene', Shop(q.g, '', None)))]); cat = Quest(g, '尋找走失的貓', [dict(goal='在廣場尋找貓的蹤跡', spot=at(2, 7), prompt='調查', kind='go', do=lambda q: q.next())]); g.quests[1][1].append(cat)
    assert '尋找失物' in play(clk, g, body, said) and any('買東西' in b for _, b in said) and cat.over and not any(x[1] == '買了' for x in g.log) and clk.t-1000 < 200


def test_puzzle_without_a_close_button():
    """雅努斯迷津這種機關，畫面上可能沒有認得出來的叉叉：停了一分多鐘就離開，去問旁邊的人，選「（跳過解謎）」。"""
    class Maze(Choice):
        def draw(self, g): c = super().draw(g); c.spot(c.X('R', 1237), 39, 26, lambda: (g.note('離開迷津'), setattr(g, 'scene', None))); return c
    clk, g, run, body, said, q = side([dict(goal='完成第一次「雅努斯迷津」', spot=at(2, 7), prompt='雅努斯迷津', kind='go', do=lambda q: setattr(q.g, 'scene', Maze(q.g, q.next)))]); plain = q.prompts
    talk = lambda: setattr(g, 'scene', Talk(g, ['這個迷津有點難呢。', [('讓我再試試。', 'go', lambda: setattr(g, 'scene', None)), ('沒有頭緒，該怎麼辦？（跳過解謎）', 'go', lambda: (setattr(g, 'scene', None), q.next()))]], lambda: None))
    def prompts(dist):
        w, (x, y) = g.world, at(3.5, 7)
        return plain(dist)+([('緹寧', talk, 'talk')] if math.hypot(x*3+1.5-w.x, y*3+1.5-w.y) < 3.5 else [])
    q.prompts = prompts
    assert not play(clk, g, body, said) and q.over and any(x[1] == '離開迷津' for x in g.log) and any(x[1] == 'pick' and '跳過解謎' in x[2] for x in g.log) and not any('等你幫忙' in b for _, b in said)


def test_target_is_in_the_other_time():
    """左上角寫「切換時空以顯示任務目標」：在附近找到奇跡典籍互動一次，標記出來了就走過去。典籍就在目標旁邊，再按一次會切回去。"""
    book, there = at(3.5, 6.5), at(4.5, 7)
    clk, g, run, body, said, q = side([dict(goal='尋找前進的道路', spot=None, thing=book, other=True, prompt='三月七', do=lambda q: q.next(), **{'from': at(1, 7)})]); plain = q.prompts
    off = lambda s: math.hypot(s[0]*3+1.5-g.world.x, s[1]*3+1.5-g.world.y)
    def turn(): s = q.step; g.note('典籍'); s['other'] = not s['other']; s['spot'] = None if s['other'] else there
    q.prompts = lambda dist: ([] if not q.step or q.step['other'] else plain(off(there)))+([('奇跡典籍', turn, 'go')] if off(book) < 4 else [])
    assert not play(clk, g, body, said) and q.over and [x[1] for x in g.log].count('典籍') == 1 and not any('等你幫忙' in b for _, b in said)


def test_places_without_a_minimap():
    """有些劇情裡的地方沒有小地圖，或小地圖上什麼都沒有：照標記的方向和公尺數走，被柱子擋住就繞一下。"""
    hall = ['############', '#..........#', '#..........#', '#...##.....#', '#..........#', '#......##..#', '#..........#', '#..........#', '############']
    for bare in ('none', 'blank'):
        def enter(q):
            def there(): q.g.scene = None; q.g.world = World(hall, (2, 1), 40); q.g.bare = bare; q.next()
            q.g.scene = Loading(q.g, 2, there)
        clk, g, run, body, said, q = side([dict(goal='前往「神話之外」', spot=at(2, 7), prompt='識刻錨', do=enter, **{'from': at(1, 7)}),
                                           dict(goal='尋找出口', spot=(9, 7), prompt='三月七', do=lambda q: (setattr(q.g, 'bare', None), q.next()))], 400)
        assert not play(clk, g, body, said) and q.over and not any('等你幫忙' in b or '走不到' in b for _, b in said) and clk.t-1000 < 150


def test_door_on_the_way():
    """半路有一扇門擋著，小地圖上看不出來：撞到了就用旁邊的「開門」，不用等到確定走不到、重新傳送。"""
    rows = ['#'*18, *['#'+'.'*16+'#']*2, '#'*18]; shut = [True]
    class Hall(World):
        def free(self, x, y): return super().free(x, y) and not (shut[0] and 26 <= x < 28)
    clk, g, run, body, said, q = side([dict(goal='前往神諭聖殿', spot=(16, 1), map=rows, prompt='緹寶', do=lambda q: q.next(), **{'from': (1, 1)})], 400)
    plain = q.prompts
    q.prompts = lambda dist: plain(dist)+([('開門', lambda: (g.note('開門'), shut.__setitem__(0, False)), 'go')] if shut[0] and abs(g.world.x-26) < 4 else [])
    import story
    story.World = Hall                                 # 傳送過去的也是有門的那張地圖
    try: error = play(clk, g, body, said)
    finally: story.World = World
    assert not error and q.over and [x[1] for x in g.log].count('開門') == 1 and not any('走不到' in b for _, b in said) and clk.t-1000 < 120


def test_new_account_unlocks_one_by_one():
    """從零開始：一開始只有第一章。做完第一章才有第二章和第一個支線，第三章要開拓等級。一個接一個做，鎖著的不算做完，也不會停下來求助。"""
    clk, g, run, body, said, _ = side([dict(goal='交談', spot=at(2, 7), prompt='三月七', do=lambda q: q.next())], 1500)
    talk = lambda *lines: (lambda q: setattr(g, 'scene', Talk(g, list(lines), q.next, True)))
    one = Quest(g, '「混亂行至深處」', [dict(goal='與艾絲妲交談', spot=at(8, 3), **{'from': at(1, 1)}, prompt='艾絲妲', do=talk('你醒了。')), dict(goal='擊敗入侵的敵人', spot=at(12, 6), enemy=True)], GOLD)
    two = Quest(g, '「在嚴冬降臨前」', [dict(goal='前往行政區', spot=at(2, 7), reach=3.2), dict(goal='與布洛妮婭交談', spot=at(8, 3), prompt='布洛妮婭', do=talk('跟我來。'))], GOLD)
    lost = Quest(g, '尋找失物', [dict(goal='在廣場尋找失物的線索', spot=at(2, 7), prompt='調查', kind='go', do=lambda q: q.next())])
    main, extra = [one, ('「在嚴冬降臨前」', '完成「混亂行至深處」後解鎖'), ('「於微光中成長」', '開拓等級達到21級後解鎖')], [('尋找失物', '完成「混亂行至深處」後解鎖')]
    g.quests = [('開拓任務', main), ('冒險任務', extra)]
    def unlock(dt):
        if one.over and main[1] is not two: main[1], extra[0] = two, lost; g.note('解鎖')
    clk.hooks.append(unlock); quests = Quests(body)
    assert quests.play('side') is False and not any(x[1] in ('use', 'done') for x in g.log)          # 支線還鎖著：沒有可以做的，不能去做主線
    quests.play('main'); done = [x[2] for x in g.log if x[1] == 'done']; print('\n'.join(f'{a:4d}s {b}' for a, b in said)); assert done == ['「混亂行至深處」', '「在嚴冬降臨前」'], done
    assert '還沒解鎖' in said[-1][1] and not any('等你幫忙' in b or '先跳過' in b for _, b in said)                 # 第三章鎖著：說還沒解鎖，不能說做完了
    quests.play('side'); print(round(clk.t-1000)); assert lost.over and [x[2] for x in g.log if x[1] == 'done'][-1] == '尋找失物'


def test_locked_chapter_is_looked_at_again():
    """清單最上面那一章要先做完別的才會開：先做下面的，做完再回頭看，開了就接著做。一直鎖著的只再看一次，不會一直重複。"""
    step = lambda who: [dict(goal=f'與{who}交談', spot=at(2, 7), prompt=who, do=lambda q: q.next())]
    clk, g, run, body, said, _ = side(step('三月七'), 900); chapter, story = Quest(g, '仇寇啊，且領受金血燒灼', step('阿格萊雅'), GOLD), Quest(g, '不存在的鐵騎', step('銀狼'), GOLD)
    top = [('仇寇啊，且領受金血燒灼', '完成「不存在的鐵騎」後解鎖'), ('「於微光中成長」', '開拓等級達到60級後解鎖')]; g.quests = [('開拓任務', top), ('開拓續聞', [story])]
    clk.hooks.append(lambda dt: story.over and top[0] is not chapter and (top.__setitem__(0, chapter), g.note('解鎖'))); Quests(body).play('main'); print('\n'.join(f'{a:4d}s {b}' for a, b in said)); print(round(clk.t-1000))
    assert [x[2] for x in g.log if x[1] == 'done'] == ['不存在的鐵騎', '仇寇啊，且領受金血燒灼'] and sum('於微光中成長' in b for _, b in said) <= 2 and '還沒解鎖' in said[-1][1]

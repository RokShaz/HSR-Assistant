"""把眼睛和手接在一起：看一張圖、點一個字、等畫面變化。所有玩法都透過這裡動作。"""
import time

from . import clock
from .feedback import Screen, count_changed, same_place, same_window
from .ocr import Text
from .view import View
from .words import CANCEL, CONFIRM, consent, fold, payment, unsafe_confirmation

REPEAT_WINDOW = 10  # 高難關卡等了 12 秒才重新檢查隊伍，和短時間內的連點分開處理


class Stop(Exception):
    """玩家按了停止。"""


class Stuck(Exception):
    """這一步做不下去，訊息會直接給玩家看。"""


class PlayerDecision(Stuck):
    """等玩家決定。上層不能試按、回清單或自動換到下一個活動。"""


def redo(body, work, title):
    """做一件很短、每次都從大世界開始的事。做到一半玩家碰了螢幕才失敗的話，從頭再做一次；自己失敗的、要玩家決定的不重來。"""
    pauses = body.pauses
    try:
        return work()
    except PlayerDecision:
        raise
    except Stuck as problem:
        if body.pauses == pauses:
            raise
        body.run.say(f"{title}做到一半你在操作（{problem}），再做一次")
    return work()


class Body:
    """hands 要有 grab/tap/drag/stick/release/look/press/front；run 負責紀錄與停止。"""

    def __init__(self, hands, reader, run):
        self.hands, self.reader, self.run = hands, reader, run
        self.layout = hands.layout
        self.view = None
        self.touched, self.recalled = 0.0, 0
        self._can_return_from_web = False
        self.pauses = 0            # 停下來等過幾次（玩家在操作、切出遊戲）：變了就代表畫面可能不是原來那一頁
        self.framed = False        # 系統列一直都在的手機，不用等它收起來
        self.seen_at = -9.0        # 最近一次看畫面的時間
        self.echoes = 0            # 連續幾次「玩家在操作」都緊跟在自己出手之後：多半是把自己當成玩家了
        self._pending = self._missed = None
        self._dead = None          # 上一顆連按兩次、又等了 5 秒都沒反應的按鈕
        self.alone = False         # 按鈕沒反應時問過玩家、沒有人理，這次就不要再等
        self.gone = False          # 上一次沒有點出去，是因為要點的東西已經換掉了（tap 的 on）

    # ---- 看 ----

    def look(self, after=0.0):
        """等 after 秒後截一張新的圖。遊戲被切到後面、玩家自己在操作、或系統列蓋住畫面時，會停下來等。"""
        before, self._pending = self._pending, None
        pauses, previous = self.pauses, self.view
        view = self._capture(after)
        if before is None and self._missed is None:
            return view
        if (self.pauses != pauses or self.run.waiting or clock.now() - self.touched > REPEAT_WINDOW
                or (before or self._missed).changed(view)):
            self._missed = None
            return view
        if before is None:
            return view
        # 剛出手就回看的話，多等一張圖。上層本來就有等換頁時不重複等。
        # 只點位置的（讀角色時一格一格點頭像、遺器）換頁慢一點很正常，多等會讓讀角色慢四分之一，只記著就好。
        if self._missed is None or not before.same_button(self._missed):
            if before.label and clock.now() - self.touched < 1.2:
                self.run.trace("重看", before.point, "點按後畫面沒變")
                view = self._capture(.45)
            self._missed = before if self.pauses == pauses and not before.changed(view) else None
            return view
        self._missed = None
        if count_changed(previous, view):
            return view
        return self._recover(before)

    def _recover(self, before):
        """連續兩次點按都沒有進展：放開，等 5 秒看會不會更新。還是一樣就交回原流程，由它換別的按鈕或跳過。
        交回去之後同一頁同一顆又連按兩次沒反應，才請玩家幫忙。沒有人在旁邊就算這一項做不下去（Stuck），
        不能停掉整個工作：一鍵全自動常常沒有人看著，而且下一項會先回大世界，不會接著在這一頁亂按。"""
        again = self._dead is not None and before.same_button(self._dead) and not self._dead.changed(self.view)
        self._dead = None
        self.hands.release()
        self._can_return_from_web = False
        self.run.say("連點兩次都沒反應，先等畫面更新")

        def changed(view):
            return not view.dark and not view.dim and before.changed(view)

        def settled():
            return changed(self._capture(.45)) and changed(self._capture(.35))

        end = clock.now() + 5
        while clock.now() < end:
            if settled():
                self.run.say("畫面已更新，重新判斷下一步")
                return self.view
        if not again:
            self._dead = before
            return self.view
        if not self.alone:
            try:
                self.run.ask("按鈕仍沒反應，請協助切到下一步，畫面更新後會自動繼續", settled, minutes=2)
                # 玩家可以提早按「繼續」。收起浮窗後必須重看，不能把浮窗本身當成進展。
                self.pauses += 1
                if settled():
                    return self.view
            except Stuck as problem:
                self.alone = True
                self.run.say(str(problem))
        raise Stuck("按鈕一直沒有反應，這一項先跳過")

    def _capture(self, after=0.0):
        if after:
            self.sleep(after)
        self.give_way()
        began, waited, covered = clock.now(), 0, None
        while True:
            self.run.check()
            captured = time.monotonic()
            image, cover = self.hands.grab()
            if image is not None:
                if image.shape[1] != self.layout.w:
                    self.layout = self.hands.layout = type(self.layout)(image.shape[1])
                view = View(image, self.layout, self.reader, cover)
                view.captured_at = captured
                if not view.bars:
                    self.framed = False
                elif not self.framed:
                    if covered is None:
                        covered = clock.now()
                        self.run.trace("等", "系統列", "")
                    self.run.seen(view)
                    if clock.now() - covered < 6:
                        self.sleep(.5)
                        continue
                    self.framed = True
                if self.view is not None:
                    self.run.passed(self.view)
                self.view = view
                self.seen_at = clock.now()
                self.run.seen(view)
                if waited:
                    self.run.say("看到遊戲了，接著跑")       # 不然牌子會一直停在「遊戲不在最前面」
                if waited or covered is not None:
                    clock.skip(clock.now() - began)
                    self.seen_at = clock.now()
                    self.pauses += 1
                return view
            if waited == 0:
                self.run.say(self.hands.reason or "看不到遊戲畫面，等它回到最前面")
            waited += 1
            # 自己點到會打開網頁的按鈕：把遊戲叫回來，不然沒有人在旁邊的時候會一直停在這裡。玩家自己切出去的不會搶回來
            if (waited == 1 and self._can_return_from_web and self.recalled < 3
                    and clock.now() - self.touched < 6 and not self._player_moved()
                    and getattr(self.hands, "lost_to_web", lambda: False)()):
                self._can_return_from_web = False
                self.recalled += 1
                self.hands.launch()
            if waited > 450:      # 等 15 分鐘，玩家可能只是切出去回個訊息
                raise Stuck(self.hands.reason or "一直看不到遊戲畫面")
            self.sleep(2)

    def _player_moved(self):
        """自己最後一次出手之後，玩家有沒有碰過螢幕。"""
        person = getattr(self.hands, "person", None)
        ago = person() if person else None
        return ago is not None and ago < clock.now() - self.touched

    def give_way(self):
        """玩家正在操作：停下來讓他用，幾秒沒動靜再接著跑。回傳剛才有沒有停過。"""
        person = getattr(self.hands, "person", None)
        ago = person() if person and not self.run.waiting and self.echoes < 6 else None      # 請玩家幫忙的時候本來就在等他
        if ago is None or ago > 3:
            return False
        # 任務計時會扣除等待，手機的觸控時間不會。玩家一接手就作廢先前的自動點按。
        self._can_return_from_web = False
        self._pending = self._missed = None
        began = clock.now()
        self.echoes = self.echoes + 1 if -1 < began - ago - self.touched < .8 else 0
        if self.echoes >= 6:
            self.run.say("分不出是誰在操作，之後不再停下來等")
            return False
        self.hands.release()               # 搖桿或 W 還按著的話先放開
        self.run.say("你在操作，先讓你用；停下來 4 秒就接著跑")
        while ago is not None and ago < 4:
            self.run.check()
            clock.wait(.3)
            ago = person()
        clock.skip(clock.now() - began)
        self.pauses += 1
        self.run.say("接著跑")
        return True

    def sleep(self, seconds):
        end = clock.now() + seconds
        while (left := end - clock.now()) > .001:
            self.run.check()
            clock.wait(min(left, .25))

    def until(self, test, seconds, every=.35):
        """一直看到 test(view) 成立為止，逾時回傳 None。"""
        end = clock.now() + seconds
        while True:
            view = self.look()
            value = test(view)
            if value:
                return value
            if clock.now() > end:
                return None
            self.sleep(every)

    def still(self, seconds=2.5):
        """等畫面停下來（轉場動畫跑完）。"""
        import numpy as np
        before, end = None, clock.now() + seconds
        while clock.now() < end:
            view = self.look()
            small = view.image[::12, ::12].astype(np.int16)
            if before is not None and before.shape == small.shape and np.abs(small - before).mean() < 3.5:
                return view
            before = small
            self.sleep(.15)
        return self.view

    # ---- 做 ----

    def _disturbed(self, seen, point=None):
        """玩家剛才碰過螢幕：畫面、或要按的地方，跟他碰之前不一樣了沒有。"""
        return seen is None or Screen(seen, point).changed(self._capture())

    def same(self, on, *spots, window=()):
        """on 這張畫面上的這幾個地方，現在還在不在。讀完一頁字在真手機上要兩三秒，這段時間畫面可能已經換掉，所以再截一張來比。
        不能看「幾秒前截的」：手機上永遠超過。也不能比整張圖：活動頁的背景一直在動。玩家這段時間碰過螢幕也算變了。
        window：要按「確認」的時候給按鈕和問的那幾行字，它們旁邊也不能多出別的字。"""
        pauses, title = self.pauses, max(on.known("title"), key=lambda t: t.h, default=None)
        spots = (*spots, *([title] if title else ()))
        now = self._capture()
        # 一個可以認的地方都沒有（沒有標題、也沒有指定），就不能說是同一頁
        if (self.pauses != pauses or not spots or not all(same_place(on, now, spot) for spot in spots)
                or window and not same_window(on, now, window)):
            return False
        self.view = on                 # 字都讀好了，後面接著用這一張，不用把一樣的畫面再讀一遍
        return True

    def tap(self, where, dx=0, dy=0, strict=False, expect=True, on=None, keep=()):
        """點一個位置：版面名稱、文字，或 (x, y)。玩家剛好在操作的話等他放開：畫面沒變就接著點，變了就不點，回傳 False。
        strict：會用掉素材的按鈕。玩家可能換選了別的東西，畫面只差一點點，所以碰過就不點，回去重新確認。
        expect=False：點了本來就可能沒有變化（再點一次已經選著的頭像），不算「按鈕沒反應」。
        on：where 是在哪一張畫面上看到的。點之前再看一眼，標題和要點的字都還在才點；換掉了就不點，回傳 False。
        keep：還要一起在的字。要點的地方沒有字（空白處、圖示）時就靠它認，不比那一塊圖——那裡可能是會動的背景。"""
        if isinstance(where, str):
            x, y = self.layout.at(where)
        elif isinstance(where, Text):
            x, y = where.x, where.y
        else:
            x, y = where[0], where[1]
        x, y = x + dx, y + dy
        self.run.check()               # 剛按了停止的話，這一下就不要再點出去
        spot = (where,) if isinstance(where, Text) else () if keep else ((x, y),)
        agree = isinstance(where, Text) and fold(where.text) in ("确认", "确定")        # 答應之前多看一眼：旁邊有沒有冒出價錢
        self.gone = on is not None and not self.same(on, *spot, *keep, window=(*spot, *keep) if agree else ())
        if self.gone:
            self.run.trace("換頁", (round(x), round(y)), where.text if isinstance(where, Text) else "")
            return False
        seen = self.view
        if self.give_way() and (strict or self._disturbed(seen, (round(x), round(y)))):
            return False
        # 對話快進和戰鬥開關有自己的節奏。只在手機上追蹤一般的點按。
        label = where.text if isinstance(where, Text) else where if isinstance(where, str) else ""
        if clock.now() - self.touched > REPEAT_WINDOW:
            self._missed = None
        if (getattr(self.hands, "kind", None) == "phone" and self.view is not None and not self.run.waiting
                and expect and where not in ("advance", "auto", "speed") and not self.hands.sticking):
            # 教學可能只換一個頁碼，箭頭和背景完全一樣。
            key = self.view.joined() if label == "page_next" else fold(label)
            self._pending = Screen(self.view, (round(x), round(y)), key)
        else:
            self._pending = self._missed = None
        self.run.check()               # 再看一眼、等玩家放開都要時間，中間按了停止就不要點出去。電腦版的手自己不會再查
        self.run.trace("點", (round(x), round(y)), label)
        return self._did(self.hands.tap(x, y))

    def aim(self, spot):
        """點頁面上沒有字的位置（圖示、格子）：先確定還在那一頁。頁面被關掉、人在大世界的話不點，免得亂開別的東西。"""
        view = self.view if clock.now() - self.seen_at < .9 else self.look()
        if view.map is not None:
            raise Stuck("這一頁剛才被關掉了")
        return self.tap(spot)

    def drag(self, x1, y1, x2, y2, seconds=.5, hold=True, on=None, keep=()):
        """hold：滑到定點先停一下再放開，清單不會因為慣性多滑一段。on：還在這一頁（標題沒變）才滑，換掉了回傳 False。"""
        self._pending = self._missed = None
        self.run.check()
        self.gone = on is not None and not self.same(on, *keep)
        if self.gone:
            return False
        seen = self.view
        if self.give_way() and self._disturbed(seen):
            return False
        self.run.check()
        self.run.trace("滑", (round(x1), round(y1), round(x2), round(y2)), "")
        return self._did(self.hands.drag(x1, y1, x2, y2, seconds, hold))

    def _did(self, done):
        self.touched = clock.now()
        self._can_return_from_web = done is not False
        if done is False:              # 手勢被系統或玩家的手指打斷：沒有點出去，不能算「按了沒反應」
            self._pending = self._missed = None
            reason = getattr(self.hands, "reason", "")
            self.run.trace("沒點到", "", reason if isinstance(reason, str) else "")
        return done is not False

    def hit(self, words, area=None, seconds=4.0, last=False, must=None):
        """等到某個字出現再點它。must 是找不到時要給玩家看的訊息。"""
        for attempt in range(3):
            found = self.until(lambda v: v.find(words, area, last), seconds)
            if not found:
                break
            if self.tap(found):
                return found                                 # 沒點到（玩家剛好在操作）就重新找一次再點
        if must:
            raise Stuck(must)
        return None

    def back(self, view=None):
        """關掉目前這一頁。手機上看得到叉叉就點它真正的位置。"""
        view = view or self.view
        spot = (view.close or view.window_close) if view is not None and self.layout.name == "touch" else None
        if spot:
            self.tap(spot)
            return
        self.run.check()
        if not self.give_way():
            self.hands.back()

    def button(self, view, words, lower=.35):
        """畫面下半部的按鈕（彈窗的按鈕都在下面，避免點到標題）。"""
        return next((t for t in reversed(view.texts) if t.y > view.h * lower and words.match(fold(t.text))), None)

    def confirm(self, view=None):
        """按確認。問的是要花東西、要同意條款的不按（PlayerDecision）。按之前再看一眼：讀字的這幾秒裡，同一顆按鈕後面問的事可能已經換了，
        或旁邊多了一行價錢。換掉了就不按，回傳 None（body.gone 是 True），由呼叫的人重新看畫面。"""
        view = view or self.view
        found = self.button(view, CONFIRM)
        if not found:
            return None
        whole = view.joined()
        if consent(whole, fold(found.text)) or payment(view.texts) or unsafe_confirmation(whole):
            raise PlayerDecision("這個選擇需要你決定，沒有按確認")
        return found if self.tap(found, on=view, keep=self.asked(view, found)) else None

    def asked(self, view, yes):
        """確認視窗裡問的那幾行和另一顆按鈕。視窗的標題「提示」、左下角的 UID、右下角的延遲，和視窗後面會跳的數字都不算。"""
        u, no = view.layout.unit, self.button(view, CANCEL)
        if no is yes or no and abs(no.y - yes.y) > 14 * u:
            no = None
        left, right = (min(yes.x1, no.x1), max(yes.x2, no.x2)) if no else (yes.x - 230 * u, yes.x + 230 * u)
        lines = [t for t in view.texts if t is not yes and t is not no and left - 120 * u < t.x < right + 120 * u
                 and yes.y - 300 * u < t.y < yes.y1 and fold(t.text) != "提示"]
        return (*([no] if no else []), *lines)

    def cancel(self, view=None):
        view = view or self.view
        found = self.button(view, CANCEL)
        return found if found and self.tap(found) else None

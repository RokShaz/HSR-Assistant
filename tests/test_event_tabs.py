"""活動頁左邊的分頁：玩家碰了螢幕、清單捲動過、換了一頁、圖片載入慢，都不能按到舊的位置，也不能把沒看過的當成看過。
只有手機那一層（截圖、觸控、文字）是替身，判斷用的都是真正的程式。"""
import unittest
import zlib
from unittest.mock import Mock, patch

import numpy as np

from test_video_recovery import screen        # 順便把 app 加進路徑
from bot import clock, words as W
from bot.body import Body, PlayerDecision, Stuck, redo
from bot.claims import Claims
from bot.layout import Touch
from bot.ocr import Text
from bot.run import Run


class Phone:
    """一頁活動頁。tabs 是 {名稱: y}；touch(第幾次) 在玩家碰螢幕的那一刻執行，可以改清單或換頁。"""
    kind, reason, sticking = "phone", "", False

    def __init__(self, tabs, slow=0.0):
        self.layout, self.tabs, self.slow = Touch(1560), dict(tabs), slow
        self.title, self.shown, self.next, self.at = "旅情事記", next(iter(tabs)), None, 0.0
        self.taps, self.drags, self.finger, self.touched, self.touch = [], 0, 0, None, lambda: None
        self.claims, self.map = [], None
        self.lit, self.titled = False, None            # 亮著的分頁要不要畫橘底；右邊寫著分頁名稱的有哪些（None 是全部）

    # ---- 手 ----

    def person(self):
        """快要點出去的時候玩家剛好碰了一下；過幾秒就放開了。"""
        if self.finger and self.armed:
            self.finger, self.armed, self.touched = self.finger - 1, False, clock.now()
            self.touch()
        return None if self.touched is None else clock.now() - self.touched

    armed = False

    def grab(self):
        if self.next and clock.now() >= self.at:
            self.shown, self.next = self.next, None
        # 畫面跟著頁面內容變：分頁移動、換頁、換活動都看得出來
        draw = lambda text, size: np.random.default_rng(zlib.crc32(text.encode())).integers(0, 255, (*size, 3), dtype=np.uint8)
        image = draw(self.title, (720, 1560))
        image[100:700, 300:] = draw(self.shown, (600, 1260))
        for name, y in self.tabs.items():
            image[y - 24:y + 24, 60:240] = draw(name, (48, 180))
            if self.lit:
                image[y - 44:y + 44, :326] = (240, 171, 93) if name == self.shown else (34, 34, 36)
        return image, None

    def tap(self, x, y, seconds=.07):
        self.taps.append((round(x), round(y)))
        for name, where in self.tabs.items():
            if abs(y - where) < 25 and x < 260 and self.title in ("旅情事記", "循星歸程"):
                self.next, self.at = name, clock.now() + self.slow
        return True

    def drag(self, *args):
        self.drags += 1
        return True

    def release(self): pass

    # ---- 讀到的字 ----

    def read(self, image, box=None, shrink=1):
        texts = [Text(self.title, 120, 14, 240, 38)]
        if self.title in ("旅情事記", "循星歸程"):
            texts += [Text(name, 110, y - 12, 190, y + 12) for name, y in self.tabs.items()]
            texts += [Text(self.shown if self.titled is None or self.shown in self.titled else "歸程謝禮", 900, 130, 1300, 180)]
        return [t for t in texts if box is None or box[0] <= t.x <= box[2] and box[1] <= t.y <= box[3]]

    def line(self, crop):
        """圖變了才會重認那一行。這個替身的圖一變就是換成別的東西，認不出原來那幾個字。"""
        return "", 0.0


class EventTabs(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.enterContext(patch.object(clock, "now", lambda: self.now))
        self.enterContext(patch.object(clock, "wait", self.wait))
        self.enterContext(patch("bot.view.View.map", None))
        self.enterContext(patch("bot.view.View.close", (1450, 36)))

    def wait(self, seconds):
        self.now += seconds
        if self.now > 900:
            self.fail("超過等待上限")

    def make(self, tabs, **options):
        self.phone = phone = Phone(tabs, **options)
        self.body = body = Body(phone, phone, Run(lambda text: None))
        tap = body.tap

        def arm(*args, **options):
            phone.armed = True                 # 這一下正要點出去
            try:
                return tap(*args, **options)
            finally:
                phone.armed = False
        body.tap = arm
        self.claims = Claims(body, Mock(), Mock(respond=Mock(), gains=0))
        for used in (body, body.run, self.claims):
            self.addCleanup(vars(used).clear)      # 整張的畫面不要留到全部測試跑完，幾百個測試會用掉好幾 GB
        self.claims.swept = []
        self.claims.sweep = lambda limit=12, **kwargs: self.claims.swept.append(phone.shown) or 0
        self.claims._open_events = lambda: None
        return phone

    TABS = {"繁花夢境": 220, "星海巡航": 320, "夏日慶典": 420}

    def test_after_the_player_touched_it_is_found_again_by_name(self):

        phone = self.make(self.TABS)
        self.body.look()
        phone.finger, phone.touch = 1, lambda: phone.tabs.update({"繁花夢境": 520, "限時簽到": 220})
        self.assertTrue(self.claims._tab(self.claims._named("繁花夢境", "旅情事記")))
        self.assertEqual(phone.taps, [(150, 520)])

    def test_tab_rechecks_after_player_touch_even_when_pixels_barely_change(self):
        phone = self.make(self.TABS)
        original, _ = phone.grab()

        def nearly_same():
            image = original.copy()
            if phone.touched is not None:
                image[216:224, 146:154] ^= 1  # 合成低對比變化，不足以觸發畫面差異門檻
            return image, None

        phone.grab = nearly_same
        self.body.look()
        phone.finger, phone.touch = 1, lambda: phone.tabs.update({"繁花夢境": 520, "限時簽到": 220})
        self.assertTrue(self.claims._tab(self.claims._named("繁花夢境", "旅情事記")))
        self.assertEqual(phone.taps, [(150, 520)])

    def test_slow_reading_alone_still_reaches_the_tab(self):
        """真手機讀完一頁字要 2～4 秒：畫面沒變的話照樣要點得到，右邊的背景一直在動也一樣。"""
        phone = self.make(self.TABS)
        grab, read, count = phone.grab, phone.read, [0]
        def moving():
            image, cover = grab()
            count[0] += 1
            image[200:700, 400:] = np.random.default_rng(count[0]).integers(0, 255, (500, 1160, 3), dtype=np.uint8)
            return image, cover
        def slow(*args, **kwargs):
            self.now += 3.5
            return read(*args, **kwargs)
        phone.grab, phone.read = moving, slow
        self.body.look()
        self.assertTrue(self.claims._tab(self.claims._named("星海巡航", "旅情事記")))
        self.assertEqual(phone.taps, [(150, 320)])

    def test_slow_tab_recognition_rechecks_position_instead_of_aiming_at_old_point(self):
        phone = self.make(self.TABS)
        self.body.look()
        named = self.claims._named("繁花夢境", "旅情事記")
        changed = False

        def find(view):
            nonlocal changed
            spot = named(view)
            if not changed:
                changed = True
                self.now += 1.1
                phone.tabs.update({"繁花夢境": 520, "限時簽到": 220})
            return spot

        self.assertTrue(self.claims._tab(find))
        self.assertEqual(phone.taps, [(150, 520)])

    def test_claim_rechecks_page_after_player_touch_even_when_pixels_barely_change(self):
        phone = self.make(self.TABS)
        original, _ = phone.grab()
        read = phone.read
        phone.grab = lambda: (original.copy(), None)
        phone.read = lambda *a, **k: read(*a, **k) + (
            [Text("領取", 1080, 500, 1160, 530)] if phone.title == "旅情事記" else [])
        self.claims.play.agent.costly.return_value = False
        self.body.look()
        phone.finger, phone.touch = 1, lambda: setattr(phone, "title", "星際和平指南")
        self.assertEqual(Claims.sweep(self.claims, 3, on_page=lambda v: v.title() == W.fold("旅情事記")), 0)
        self.assertEqual(phone.taps, [])

    def test_slow_claim_recognition_never_taps_another_page(self):
        phone = self.make(self.TABS)
        read = phone.read
        phone.read = lambda *a, **k: read(*a, **k) + (
            [Text("領取", 1080, 500, 1160, 530)] if phone.title == "旅情事記" else [])

        def costly(*args):
            self.now += 1.1
            phone.title = "星際和平指南"
            return False

        self.claims.play.agent.costly.side_effect = costly
        self.body.look()
        self.assertEqual(Claims.sweep(self.claims, 3, on_page=lambda v: v.title() == W.fold("旅情事記")), 0)
        self.assertEqual(phone.taps, [])

    def test_slow_claim_recognition_rechecks_new_position(self):
        phone = self.make(self.TABS)
        read = phone.read
        point = [1120]
        phone.read = lambda *a, **k: read(*a, **k) + (
            [Text("領取", point[0]-40, 500, point[0]+40, 530)] if point else [])
        grab = phone.grab
        def drawn():
            image, cover = grab()
            if point:
                image[490:540, point[0]-50:point[0]+50] = 240
            return image, cover
        phone.grab = drawn
        costly_calls = []

        def costly(*args):
            costly_calls.append(args)
            if len(costly_calls) == 1:
                self.now += 1.1
                point[0] = 920
            return False

        self.claims.play.agent.costly.side_effect = costly
        tap = phone.tap
        def claim(x, y, *args):
            result = tap(x, y, *args)
            point.clear()
            return result
        phone.tap = claim
        self.body.look()
        self.assertEqual(Claims.sweep(self.claims, 3, on_page=lambda v: v.title() == W.fold("旅情事記")), 0)
        self.assertEqual(phone.taps, [(920, 515)])

    def test_a_touch_that_changed_nothing_does_not_cost_the_tap(self):
        """玩家只是碰了一下，畫面沒變：等他放開就接著點，不用整段重來。會用掉素材的按鈕（strict）還是要回去重新確認。"""
        for strict, sent in ((False, [(150, 220)]), (True, [])):
            phone = self.make(self.TABS)
            self.body.look()
            phone.finger = 1
            self.assertEqual(self.body.tap((150, 220), strict=strict), bool(sent))
            self.assertEqual(phone.taps, sent)
            self.assertGreater(self.now, 104)             # 有等他放開
            self.assertEqual(self.body.pauses, 1)

    def test_scrolling_also_waits_then_goes_on(self):
        for moved in (False, True):
            phone = self.make(self.TABS)
            self.body.look()
            phone.finger, phone.armed = 1, True
            phone.touch = lambda: moved and phone.tabs.update({"繁花夢境": 520})
            self.assertEqual(self.body.drag(100, 560, 100, 260), not moved)
            self.assertEqual(phone.drags, 0 if moved else 1)

    def test_expired_activity_scroll_rechecks_before_dragging(self):
        for moved in (False, True):
            with self.subTest(moved=moved):
                phone = self.make(self.TABS)
                original = phone.read
                delayed = False
                def read(*args, **kwargs):
                    nonlocal delayed
                    result = original(*args, **kwargs)
                    if not delayed:
                        delayed = True
                        self.now += 1.1
                        if moved:
                            phone.title = "商店"
                    return result
                phone.read = read
                self.assertEqual(self.claims._scroll_events(), not moved)
                self.assertEqual(phone.drags, int(not moved))

    def test_expired_comeback_scroll_rechecks_before_dragging(self):
        phone = self.make({"三日簽到": 220})
        phone.title = "循星歸程"
        self.claims.play.reach.return_value = True
        original = phone.read
        changed = False
        def read(*args, **kwargs):
            nonlocal changed
            result = original(*args, **kwargs)
            if self.claims.swept and not changed:
                changed = True
                self.now += 1.1
                phone.title = "商店"
            return result
        phone.read = read
        with self.assertRaises(Stuck):
            self.claims.comeback()
        self.assertEqual(phone.drags, 0)

    def test_unsent_comeback_scroll_cannot_finish_scan(self):
        phone = self.make({"三日簽到": 220})
        phone.title = "循星歸程"
        self.claims.play.reach.return_value = True
        phone.drag = Mock(return_value=False)
        self.assertIn("尚未確認", self.claims.comeback())
        self.assertEqual(phone.drag.call_count, 3)

    def test_another_page_is_never_tapped_with_old_positions(self):
        for changed in ("商店", "星際和平指南"):
            phone = self.make(self.TABS)
            self.body.look()
            phone.finger, phone.touch = 1, lambda: setattr(phone, "title", changed)
            self.assertFalse(self.claims._tab(self.claims._named("繁花夢境", "旅情事記")))
            self.assertEqual(phone.taps, [])

    def test_back_in_the_world_stops_this_item(self):
        phone = self.make(self.TABS)
        self.body.look()
        with patch("bot.view.View.map", object()), self.assertRaisesRegex(Stuck, "關掉"):
            self.body.look()
            self.claims._tab(self.claims._named("繁花夢境", "旅情事記"))
        self.assertEqual(phone.taps, [])

    def test_entering_an_event_needs_a_tap_that_went_out(self):

        self.make(self.TABS)
        self.body.tap = Mock(return_value=False)
        self.claims._headline = lambda view: ""
        self.assertFalse(self.claims._enter_event("夏日慶典"))
        self.assertEqual(self.claims.swept, [])

    def test_entering_checks_the_page_after_the_tap(self):
        phone = self.make(self.TABS)
        self.claims._headline = lambda view: ""           # 大標題讀不到：還在活動頁、點的是這個分頁就算
        self.assertTrue(self.claims._enter_event("夏日慶典"))
        self.assertEqual((phone.taps, self.claims.swept), ([(150, 420)], ["夏日慶典"]))
        phone = self.make(self.TABS)
        tap = phone.tap
        phone.tap = lambda *a: (tap(*a), setattr(phone, "title", "另一頁"))[0]       # 點了之後跑到別頁
        self.claims._headline = lambda view: ""
        self.assertFalse(self.claims._enter_event("夏日慶典"))
        self.assertEqual(self.claims.swept, [])

    def test_every_event_is_seen_even_if_the_player_keeps_touching(self):
        for touches in (1, 3, 4):
            phone = self.make(self.TABS)
            phone.finger = touches
            result = self.claims.events()
            self.assertEqual(sorted(self.claims.swept), sorted(self.TABS), touches)
            self.assertTrue(result.startswith("看了 3 個活動") and "點不到" not in result, result)

    def test_says_so_when_a_tab_could_not_be_tapped(self):
        phone = self.make(self.TABS)
        phone.tap = lambda *a: False                      # 系統一直回報觸控中斷
        self.assertIn("有分頁點不到", self.claims.events())
        self.assertEqual((self.claims.swept, phone.taps), ([], []))

    def test_slow_page_is_not_mistaken_for_the_last_one(self):
        """圖片載入比較慢：點了第二個，右邊還是第一個的標題。多等一下，不能把第二個當成看過了。"""
        self.make(self.TABS, slow=2.0)
        self.claims.events()
        self.assertEqual(self.claims.swept, list(self.TABS))

    def test_the_event_already_on_screen_is_claimed_too(self):
        """打開活動頁時本來就停在某一個活動。左邊的小字認錯、和右邊的大標題對不起來，點了標題當然不會變，不能當成沒換頁就跳過。"""
        for first in ("賀戰爭", "夏日慶典"):
            phone = self.make({"賀戰爭": 220, "夏日慶典": 320})
            phone.shown = first
            title = {"賀戰爭": "貨幣戰爭入畫奇航", "夏日慶典": "夏日慶典"}
            self.claims._headline = lambda view, title=title: title[phone.shown]
            self.claims.events()
            self.assertEqual(sorted(set(self.claims.swept)), sorted(title), first)

    def test_comeback_tabs_are_found_again_too(self):
        phone = self.make({"三日簽到": 220, "歸程福利": 320})
        phone.title = "循星歸程"
        self.claims.play.reach.return_value = True
        moved = []

        def move():
            moved.append(1)
            phone.tabs = {"三日簽到": 320, "歸程福利": 420, "金裝自選": 220}
        phone.finger, phone.touch = 1, move
        self.claims.comeback()
        self.assertEqual(phone.taps, [(150, 320), (150, 420)])
        self.assertTrue(moved)

    def test_comeback_waits_for_the_actual_new_tab(self):
        phone = self.make({"三日簽到": 220, "歸程福利": 320}, slow=3.5)
        phone.title = "循星歸程"
        self.claims.play.reach.return_value = True
        self.claims.comeback()
        self.assertEqual(self.claims.swept, ["三日簽到", "歸程福利"])

    def test_comeback_pages_without_their_own_name(self):
        """真畫面：只有「星瓊加倍」右邊寫著分頁的名稱，「歸程福利」那一頁寫的是「歸程謝禮」。照左邊亮著的分頁認，後面的不能漏掉。"""
        for slow in (0, 2.5):
            with self.subTest(slow=slow):
                phone = self.make({"三日簽到": 220, "星瓊加倍": 320, "歸程福利": 420}, slow=slow)
                phone.title, phone.lit, phone.titled = "循星歸程", True, ("星瓊加倍",)
                self.claims.play.reach.return_value = True
                self.claims.comeback()
                self.assertEqual(self.claims.swept, ["三日簽到", "星瓊加倍", "歸程福利"])

    def test_comeback_tab_that_stays_dark_is_not_swept(self):
        phone = self.make({"三日簽到": 220, "歸程福利": 320})
        phone.title, phone.lit, phone.titled = "循星歸程", True, ()
        self.claims.play.reach.return_value = True
        phone.tap = lambda *a: True
        self.assertIn("有分頁點不到", self.claims.comeback())
        self.assertEqual(self.claims.swept, ["三日簽到"])

    def test_comeback_lost_highlight_cannot_confirm_another_tab(self):
        phone = self.make({"三日簽到": 220, "歸程福利": 320})
        phone.title, phone.lit, phone.titled = "循星歸程", True, ()
        self.claims.play.reach.return_value = True
        phone.tap = lambda *a: True

        def sweep(*args, **kwargs):
            self.claims.swept.append(phone.shown)
            phone.lit = False
            self.assertFalse(kwargs["on_page"](self.body.look()))
            return 0

        self.claims.sweep = sweep
        self.assertIn("有分頁點不到", self.claims.comeback())
        self.assertEqual(self.claims.swept, ["三日簽到"])

    def test_comeback_highlight_and_old_heading_must_not_disagree(self):
        phone = self.make({"星瓊加倍": 220, "歸程福利": 320})
        phone.title, phone.lit, phone.titled = "循星歸程", True, ("星瓊加倍",)
        self.claims.play.reach.return_value = True
        read = phone.read

        def lagging(*args, **kwargs):
            return [Text("星瓊加倍", t.x1, t.y1, t.x2, t.y2) if t.x > 780 else t
                    for t in read(*args, **kwargs)]

        phone.read = lagging
        self.assertIn("有分頁點不到", self.claims.comeback())
        self.assertEqual(self.claims.swept, ["星瓊加倍"])

    def test_comeback_two_highlights_do_not_prove_a_page(self):
        phone = self.make({"三日簽到": 220, "歸程福利": 320})
        phone.title, phone.lit, phone.titled = "循星歸程", True, ()
        self.claims.play.reach.return_value = True
        grab = phone.grab

        def both():
            image, _ = grab()
            for y in phone.tabs.values():
                image[y - 44:y + 44, :326] = (240, 171, 93)
            return image, None

        phone.grab = both
        self.assertIn("有分頁點不到", self.claims.comeback())
        self.assertEqual(self.claims.swept, [])

    def test_comeback_reports_a_tab_that_never_loaded(self):
        phone = self.make({"三日簽到": 220, "歸程福利": 320})
        phone.title = "循星歸程"
        self.claims.play.reach.return_value = True
        phone.tap = lambda *a: True
        self.assertIn("有分頁點不到", self.claims.comeback())
        self.assertEqual(self.claims.swept, ["三日簽到"])

    def test_comeback_cannot_treat_a_disappearing_heading_as_success(self):
        phone = self.make({"三日簽到": 220, "歸程福利": 320})
        phone.title = "循星歸程"
        self.claims.play.reach.return_value = True
        read = phone.read
        phone.tap = lambda *a: True
        phone.read = lambda *a, **k: [t for t in read(*a, **k)
                                     if not self.claims.swept or t.x < 780]
        self.assertIn("有分頁點不到", self.claims.comeback())
        self.assertEqual(self.claims.swept, ["三日簽到"])

    def test_comeback_gives_up_without_claiming_it_was_seen(self):
        phone = self.make({"三日簽到": 220})
        phone.title = "循星歸程"
        self.claims.play.reach.return_value = True
        phone.tap = lambda *a: False
        self.assertIn("點不到", self.claims.comeback())
        self.assertEqual((self.claims.swept, phone.taps), ([], []))

    def test_comeback_never_scrolls_after_the_player_left(self):
        phone = self.make({"三日簽到": 220})
        self.claims.play.reach.return_value = True
        phone.title = "備戰"
        with self.assertRaises(Stuck):
            self.claims.comeback()
        self.assertEqual((phone.taps, self.claims.swept, phone.drags), ([], [], 0))

    def test_comeback_overlay_never_taps_or_scrolls_the_background(self):
        for labels in ((Text("未知問句", 680, 300, 880, 340), Text("確認", 740, 470, 820, 510)),
                       (Text("獲得物品", 680, 170, 880, 210), Text("點選空白處關閉", 680, 630, 880, 670))):
            with self.subTest(labels=labels):
                phone = self.make({"三日簽到": 220})
                phone.title = "循星歸程"
                self.claims.play.reach.return_value = True
                read = phone.read
                phone.read = lambda *a, **k: read(*a, **k) + list(labels)
                with self.assertRaises(PlayerDecision):
                    self.claims.comeback()
                self.assertEqual((phone.taps, self.claims.swept, phone.drags), ([], [], 0))

    def test_comeback_late_receipt_stops_before_scrolling(self):
        phone = self.make({"三日簽到": 220})
        phone.title = "循星歸程"
        self.claims.play.reach.return_value = True
        read = phone.read
        phone.read = lambda *a, **k: read(*a, **k) + ([Text("獲得物品", 680, 170, 880, 210),
            Text("點選空白處關閉", 680, 630, 880, 670)] if self.claims.swept else [])
        with self.assertRaises(PlayerDecision):
            self.claims.comeback()
        self.assertEqual((phone.taps, self.claims.swept, phone.drags), ([(150, 220)], ["三日簽到"], 0))

    def test_tab_retry_on_activity_subpage_rechecks_unknown_overlay(self):
        phone = self.make({"三日簽到": 220})
        phone.title = "開場好禮"
        read = phone.read
        aims = []

        def tap(spot, **kwargs):
            self.assertTrue(kwargs.get("strict"))
            aims.append(spot)
            return len(aims) > 1  # 第一次手勢被打斷，下一幀出現不明詢問

        phone.read = lambda *a, **k: read(*a, **k) + ([Text("確認", 740, 470, 820, 510)] if aims else [])
        self.body.tap = tap
        with self.assertRaises(PlayerDecision):
            self.claims._tab(lambda v: (150, 220) if v.title() == "开场好礼" else None)
        self.assertEqual(aims, [(150, 220)])

    def test_comeback_confirms_the_page_after_a_tab_tap(self):
        phone = self.make({"三日簽到": 220})
        phone.title = "循星歸程"
        self.claims.play.reach.return_value = True
        tap = phone.tap

        def leave(*args):
            sent = tap(*args)
            phone.title = "備戰"
            return sent

        phone.tap = leave
        with self.assertRaises(Stuck):
            self.claims.comeback()
        self.assertEqual((phone.taps, self.claims.swept, phone.drags), ([(150, 220)], [], 0))

    def test_activity_tab_waits_for_battle_or_dialogue_to_clear(self):
        for attr in ("fighting", "more"):
            with self.subTest(attr=attr):
                phone = self.make(self.TABS)
                self.body.look()
                with patch("bot.view.View." + attr, True):
                    self.body.look()
                    self.assertFalse(self.claims._tab(self.claims._named("繁花夢境", "旅情事記")))
                self.assertEqual(phone.taps, [])
                self.assertTrue(self.claims._tab(self.claims._named("繁花夢境", "旅情事記")))
                self.assertEqual(phone.taps, [(150, 220)])

    def test_activity_hub_conflicting_frame_never_scrolls_or_confirms_tab(self):
        for attr in ("fighting", "more"):
            with self.subTest(attr=attr):
                phone = self.make(self.TABS)
                self.body.look()
                with patch("bot.view.View." + attr, True):
                    self.assertIsNone(self.claims._hub_view())
                    self.assertFalse(self.claims._scroll_events())
                    self.assertIsNone(self.claims._turned(phone.shown))
                    self.assertFalse(self.claims._same_event(self.body.look(), phone.shown))
                self.assertEqual((phone.taps, phone.drags, self.claims.swept), ([], 0, []))

    def test_comeback_stale_page_never_taps_or_scrolls_during_battle_dialogue(self):
        for attr in ("fighting", "more"):
            with self.subTest(attr=attr):
                phone = self.make({"三日簽到": 220})
                phone.title = "循星歸程"
                self.claims.play.reach.return_value = True
                with patch("bot.view.View." + attr, True), self.assertRaises(Stuck):
                    self.claims.comeback()
                self.assertEqual((phone.taps, self.claims.swept, phone.drags), ([], [], 0))

    def test_activity_subpage_stale_title_never_sweeps_or_backs(self):
        for attr in ("fighting", "more"):
            with self.subTest(attr=attr):
                phone = self.make({"三日簽到": 220})
                phone.title = "開場好禮"
                self.body.look()
                with patch("bot.view.View." + attr, True), self.assertRaises(Stuck):
                    self.claims._other_page(phone.title)
                self.assertEqual((phone.taps, phone.drags, self.claims.swept), ([], 0, []))

    def test_comeback_rechecks_a_short_title_gap_without_another_tap(self):
        phone = self.make({"三日簽到": 220})
        phone.title = "循星歸程"
        self.claims.play.reach.return_value = True
        read = phone.read
        phone.read = lambda *a, **k: [] if phone.taps and self.now < 102. else read(*a, **k)
        self.claims.sweep = Mock(side_effect=lambda *a, **k: self.assertTrue(self.body.view.title()) or 0)
        self.claims.comeback()
        self.assertEqual(phone.taps, [(150, 220)])
        self.claims.sweep.assert_called_once()
        self.assertEqual(phone.drags, 2)


class RedoTests(unittest.TestCase):
    """一件短的事做到一半玩家碰了螢幕才失敗：再做一次。"""

    def work(self, body, *outcomes):
        steps = iter(outcomes)

        def once():
            touched, result = next(steps)
            body.pauses += touched
            if isinstance(result, Exception):
                raise result
            return result
        return once

    def test_only_what_the_player_interrupted_is_done_again(self):
        body = Mock(pauses=0)
        self.assertEqual(redo(body, self.work(body, (1, Stuck("觸控中斷")), (0, "領完了")), "委託"), "領完了")
        for outcome in ((0, Stuck("找不到")), (1, PlayerDecision("請你決定"))):
            with self.assertRaises(type(outcome[1])):
                redo(body, self.work(body, outcome, (0, "領完了")), "委託")
        with self.assertRaisesRegex(Stuck, "第二次"):                     # 最多再做一次
            redo(body, self.work(body, (1, Stuck("第一次")), (1, Stuck("第二次")), (0, "領完了")), "委託")


if __name__ == "__main__":
    unittest.main()

"""逐一檢查活動攻略、跨頁辨識、排程和「不玩」設定。"""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from bot import archive, focus
from bot.event_steps import canonical
from bot.ledger import Ledger
from bot.pilot import Pilot
from bot.play import Play, load_tips
from bot.words import fold
from core import Base
from test_video_recovery import screen


class EventCatalog(unittest.TestCase):
    def setUp(self):
        self.tips = load_tips(ROOT / "data")
        self.play = Play(Mock(), Mock(), tips=self.tips)
        self.pilot = Pilot(Mock(), Mock(), Mock(), {}, {})

    def test_every_guide_and_archive_priority(self):
        self.assertTrue(self.tips)
        self.assertEqual(len({fold(t["name"]) for t in self.tips}), len(self.tips))
        cards, easy, games = [], [], []
        for tip in self.tips:
            title = tip["name"]
            with self.subTest(title=title):
                self.assertEqual(self.play.tip(title), tip)
                self.assertEqual(self.play.tip(fold(title)), tip)
                self.assertIn(tip["type"], ("長期", "戰鬥", "劇情", "小遊戲"))
            cards.append(archive.Card(title, state="open", left=100))
            if tip["type"] != "長期":
                (games if tip["type"] == "小遊戲" else easy).append(title)
        self.assertEqual([c.title for c in self.pilot.order(cards, self.play)], easy + games)

    def test_catalog_names_do_not_overlap_exclusion_prefixes(self):
        # 排除設定接受正式名稱＋賽季後綴；若未來收錄同名開頭的續篇，
        # 必須先明確區分兩個活動，不能讓舊設定隱藏新活動。
        for first in self.tips:
            for second in self.tips:
                if first is not second:
                    with self.subTest(first=first["name"], second=second["name"]):
                        self.assertFalse(canonical(second["name"]).startswith(canonical(first["name"])))

    def test_distinct_titles_with_equal_rewards_across_pages(self):
        # 各放在不同頁，避免同頁的去重保護掩蓋誤合併。
        cards, timed = [], []
        for tip in self.tips:
            title = tip["name"]
            archive.merge(cards, [archive.Card(title, note="活動說明", left=100)])
            focus.merge(timed, [focus.Timed(title, left=100, full=300)])
        titles = [t["name"] for t in self.tips]
        self.assertEqual([c.title for c in cards], titles)
        self.assertEqual([c.title for c in timed], titles)

    def test_partial_sequel_title_beats_earlier_guide(self):
        self.assertEqual(self.play.tip("續擲骰！戰力黨！").get("name"), "繼續擲骰！戰力黨！")

    def test_distinct_dice_localizations_keep_separate_exclusions(self):
        names = ["上骰了！战力党！", "又上骰了！战力党！"]
        self.pilot.settings = {"jade": {"skip": ["擲骰吧！戰力黨！"]}}
        self.assertEqual([self.play.tip(t).get("name") for t in names], ["擲骰吧！戰力黨！", "繼續擲骰！戰力黨！"])
        self.assertEqual([t.title for t in self.pilot.order([archive.Card(n, left=10) for n in names], self.play)], names[1:])
        self.assertEqual([t.title for t in self.pilot.order_timed([focus.Timed(n, full=10, left=10) for n in names])], names[1:])

    def test_gameplay_hints_fit_the_activity(self):
        for title, terms in (("「星際幻寵」樂園", ("禮券", "登入")), ("金人舊巷市廛喧", ("物流", "貨運")),
                             ("摺紙小鳥對對碰", ("水果",)), ("地宮迷蹤", ("黃金替罪羊", "預言算碑")),
                             ("點心糕餅向前衝", ("消耗點心",)), ("磐岩鎮超級聯賽", ("四場",)),
                             ("劇場版絨絨號：歡鬧廚房", ("甜品", "訂單")),
                             ("星際和平盛典：成名之路", ("預熱", "決賽"))):
            with self.subTest(title=title):
                hint = self.play.tip(title).get("how", "")
                for term in terms:
                    self.assertIn(term, hint)
        self.assertEqual(self.play.activity_type("美夢與聖杯"), "劇情")

    def test_each_event_title_is_inert_on_the_list_and_in_details(self):
        for tip in self.tips:
            title = tip["name"]
            for name in (title, fold(title)):
                with self.subTest(title=name):
                    self.play.tried = {}
                    self.play.agent.start(title, "測試")
                    banner = (name, 1009, 422)
                    for sign in ("清單", "活動內頁"):
                        self.assertIsNone(self.play._button(screen(banner), sign))
                        view = screen(banner, ("前往參與", 1100, 540))
                        self.assertEqual(self.play._button(view, sign).text, "前往參與")
                    view = screen(banner, ("領取", 920, 582), ("前往挑戰", 1150, 600))
                    self.assertEqual(self.play._button(view, "活動內頁").text, "領取")

    def test_all_eligible_events_can_be_dispatched_when_enabled(self):
        self.pilot.settings = {"jade": {"long": True}}
        self.pilot.helper = Mock(ready=True)
        cards = [archive.Card(t["name"], left=120) for t in self.tips]
        self.assertCountEqual(self.pilot.order(cards, self.play), cards)
        for card in cards:
            self.pilot.settings["jade"]["skip"] = [fold(card.title)]
            with self.subTest(title=card.title):
                todo = self.pilot.order(cards, self.play)
                self.assertNotIn(card, todo)
                self.assertEqual(len(todo), len(cards) - 1)

    def test_focus_checks_the_long_setting_and_ai_for_all_guides(self):
        self.pilot.data = ROOT / "data"
        for title in (str, fold):
            rows = [focus.Timed(title(t["name"]), left=50, full=100) for t in self.tips]
            short = [row for row, t in zip(rows, self.tips) if t["type"] != "長期"]
            for enabled, ready in ((False, False), (True, False), (False, True), (True, True)):
                self.pilot.settings = {"jade": {"long": enabled}}
                self.pilot.helper = Mock(ready=ready)
                with self.subTest(enabled=enabled, ready=ready, script=title):
                    self.assertEqual(self.pilot.order_timed(rows), rows if enabled and ready else short)

    def test_mobile_dispatch_respects_each_modes_switch_in_both_lists(self):
        self.pilot.body.layout.name = "touch"
        for name in (str, fold):
            for long, ready, war in ((False, False, False), (False, False, True), (True, False, True),
                                     (False, True, True), (True, True, True), (True, True, False)):
                self.pilot.settings = {"jade": {"long": long}, "modes": {"currencywars": war}}
                self.pilot.helper = Mock(ready=ready)
                for timed in (False, True):
                    with self.subTest(long=long, ready=ready, war=war, timed=timed, name=name):
                        rows = [focus.Timed(name(t["name"]), left=100, full=100) if timed
                                else archive.Card(name(t["name"]), left=100) for t in self.tips]
                        expect = [r.title for r, t in zip(rows, self.tips)
                                  if (war if t["name"] == "貨幣戰爭" else t["type"] != "長期" or long and ready)]
                        self.pilot._look_list = Mock(return_value=[] if timed else rows)
                        self.pilot._look_focus = Mock(return_value=(rows if timed else [], {}, ""))
                        self.pilot.ledger["timed" if timed else "cards"] = [r.plain() for r in rows]
                        self.pilot.ledger["tries"] = {}
                        self.pilot._play = Mock(return_value=self.play)
                        self.play.unverified = False
                        self.play.event = Mock(return_value=(0, 100, ""))
                        self.pilot.events()
                        self.assertCountEqual([call.args[0].title for call in self.play.event.call_args_list], expect)

    def test_disabled_mobile_mode_cannot_enter_through_season_title(self):
        self.pilot.body.layout.name = "touch"
        self.pilot.settings = {"jade": {"long": True}, "modes": {"currencywars": False}}
        self.pilot.helper = Mock(ready=True)
        rows = [focus.Timed(t, left=50, full=100) for t in ("貨幣戰爭·入畫奇航", "差分宇宙", "星際和平盛典：成名之路")]
        self.assertEqual(self.pilot.order_timed(rows, self.play), rows[1:])
        self.pilot.settings["modes"]["currencywars"] = True
        self.pilot.helper.ready = False
        self.assertEqual(self.pilot.order_timed(rows, self.play), [rows[0], rows[2]])

    def test_long_activity_is_rechecked_after_ai_is_used_up(self):
        self.pilot.settings = {"jade": {"long": True}}
        self.pilot.helper = Mock(ready=True)
        rows = [focus.Timed(name, left=100, full=100) for name in ("評書奇譚", "貨幣戰爭", "杯中逸事")]
        self.pilot._play = Mock(return_value=self.play)
        self.pilot._look_list = Mock(return_value=[])
        self.pilot._look_focus = Mock(return_value=(rows, {}, ""))
        self.pilot.ledger["timed"] = [row.plain() for row in rows]

        def play(card, minutes):
            self.pilot.helper.ready = False
            return 0, card.left, ""

        self.play.event = Mock(side_effect=play)
        self.pilot.events()
        self.assertEqual([c.args[0].title for c in self.play.event.call_args_list], ["評書奇譚", "杯中逸事"])
        self.assertNotIn(rows[1].key, self.pilot.ledger["tries"])

    def test_missing_guides_cannot_enable_known_long_games(self):
        names = [tip["name"] for tip in self.tips if tip["type"] == "長期"]
        rows = [focus.Timed(fold(name) + "新賽季", left=90, full=100) for name in names]
        self.assertEqual(self.pilot.order_timed(rows), [])
        self.assertEqual(self.pilot.order([archive.Card(t.title, left=90) for t in rows], self.pilot._play()), [])

    def test_find_never_substitutes_a_different_timed_row(self):
        target = focus.Timed("擲骰吧！戰力黨！", full=300, left=200)
        self.play.open_home = Mock()
        self.play._list_view = Mock()
        self.play._top = Mock()
        for other in (focus.Timed("繼續擲骰！戰力黨！", full=300, left=200),
                      focus.Timed(target.title, full=300, left=200, unit=focus.PASS),
                      focus.Timed(target.title, full=400, left=300)):
            with self.subTest(row=other), patch.object(focus, "read", return_value=[other]):
                self.play._glide = Mock(return_value=[(None, [other])])
                self.assertIsNone(self.play.find(target))

    def test_duplicate_rows_that_did_not_move_are_not_scroll_progress(self):
        def rows(delta):
            return [focus.Timed("週期積分獎勵", full=225, left=225, y=y + delta)
                    for y in (170, 300, 430, 560)]
        self.assertFalse(self.play._slid(rows(0), rows(2), 1))
        self.assertTrue(self.play._slid(rows(0), rows(-40), 1))

    def test_do_not_follow_a_repeat_without_its_section(self):
        def row(state):
            return focus.Timed("週期積分獎勵", state=state, full=225, left=225)
        target, expired = row("open"), row("locked")
        self.play.known[focus] = [target, expired]
        self.play.open_home = Mock()
        self.play._list_view = Mock()
        self.play._top = Mock()
        self.play._glide = Mock(return_value=[(None, [expired]), (None, [target])])
        with patch.object(focus, "read", return_value=[row("")]):
            self.assertIs(self.play.find(target), target)

    def test_result_does_not_overwrite_expired_reward(self):
        rows = [focus.Timed("週期積分獎勵", state=s, left=225, full=225) for s in ("open", "locked")]
        self.pilot._play = Mock(return_value=self.play)
        self.pilot._look_list = Mock(return_value=[])
        self.pilot._look_focus = Mock(return_value=(rows, {}, ""))
        self.pilot.ledger["timed"] = [row.plain() for row in rows]
        self.play.event = Mock(return_value=(225, 0, ""))
        self.pilot.events()
        self.assertEqual([t["left"] for t in self.pilot.ledger["timed"]], [0, 225])

    def test_split_row_may_inherit_open_section_only_from_top_scan(self):
        def row(name, state=""):
            return focus.Timed(name, state=state, full=225, left=225)
        target = row("週期積分獎勵", "open")
        self.play.known[focus] = [target, row(target.title, "locked")]
        self.play.open_home = self.play._list_view = self.play._top = Mock()
        fresh = row(target.title)
        self.play._glide = Mock(return_value=[(None, [row("其他活動", "open")]), (None, [fresh])])
        with patch.object(focus, "read", return_value=[row(target.title)]):
            self.assertIs(self.play.find(target), fresh)
        self.assertEqual(fresh.state, "open")

    def test_timed_overlap_respects_unit_and_explicit_state(self):
        rows = []
        focus.merge(rows, [focus.Timed("評書奇譚", full=100, left=80)])
        focus.merge(rows, [focus.Timed("评书奇谭", full=100, left=70, state="locked")])
        self.assertEqual([(t.state, t.left) for t in rows], [("locked", 70)])
        focus.merge(rows, [focus.Timed("評書奇譚", full=100, left=40, unit=focus.PASS)])
        self.assertEqual([(t.unit, t.left) for t in rows], [(focus.JADE, 70), (focus.PASS, 40)])

    def test_exclusion_survives_ocr_spelling_but_keeps_sequel(self):
        self.pilot.settings = {"jade": {"skip": ["擲骰吧！戰力黨！"]}}
        names = ["掷骰吧战力党", "继续掷骰战力党"]
        cards = [archive.Card(t, left=100) for t in names]
        timed = [focus.Timed(t, full=100, left=100) for t in names]
        with self.subTest("常時傳略"):
            self.assertEqual(self.pilot.order(cards, self.play), cards[1:])
        with self.subTest("旅程焦點"):
            self.assertEqual(self.pilot.order_timed(timed), timed[1:])

    def test_exclusion_survives_season_suffix_but_keeps_sequel(self):
        self.pilot.settings = {"jade": {"skip": ["擲骰吧！戰力黨！"]}}
        names = ["上骰了！战力党！・新赛季", "又上骰了！战力党！・新赛季"]
        cards = [archive.Card(t, left=100) for t in names]
        timed = [focus.Timed(t, full=100, left=100) for t in names]
        self.assertEqual(self.pilot.order(cards, self.play), cards[1:])
        self.assertEqual(self.pilot.order_timed(timed), timed[1:])
        with TemporaryDirectory() as folder:
            book = Ledger(Path(folder) / "jade.json")
            book["cards"] = [{"title": name, "left": 100} for name in names]
            book.save()
            base = Base.__new__(Base)
            base.root, base.user = ROOT, Path(folder)
            base.settings = self.pilot.settings
            self.assertEqual([row["skip"] for row in base.jade()["cards"]], [True, False])

    def test_jade_page_displays_same_exclusions(self):
        with TemporaryDirectory() as folder:
            book = Ledger(Path(folder) / "jade.json")
            for key in ("cards", "timed"):
                book[key] = [{"title": t, "left": 100} for t in ("掷骰吧战力党", "继续掷骰战力党")]
            book.save()
            base = Base.__new__(Base)
            base.root, base.user = ROOT, Path(folder)
            base.settings = {"jade": {"skip": ["擲骰吧！戰力黨！"]}}
            page = base.jade()
            for key in ("cards", "timed"):
                with self.subTest(key=key):
                    self.assertEqual([c["skip"] for c in page[key]], [True, False])

    def test_jade_page_does_not_share_timed_attempts(self):
        with TemporaryDirectory() as folder:
            book = Ledger(Path(folder) / "jade.json")
            rows = [focus.Timed("鋒芒嶄露", full=n, left=n, state=state)
                    for n, state in ((60, "open"), (20, "open"), (60, "locked"))]
            book["timed"] = [row.plain() for row in rows]
            book["tries"][rows[0].key] = {"why": "第一列"}
            book.save()
            base = Base.__new__(Base)
            base.root, base.user = ROOT, Path(folder)
            base.settings = {"jade": {"skip": []}}
            self.assertEqual([c["why"] for c in base.jade()["timed"]], ["第一列", "", ""])

"""合成星際和平指南畫面，核對跨頁與觸控中斷。"""
import unittest
from unittest.mock import Mock

from test_daily_results import screen
from bot.body import PlayerDecision, Stuck
from bot.chores import Chores
from bot.layout import Touch, Desk
from bot.view import View
from bot.ocr import Text
import numpy as np


def desktop(*labels, world=False):
    v = View(np.zeros((1080, 1920, 3), dtype=np.uint8), Desk(1920), None)
    v.texts = [Text(word, x - 50, y - 12, x + 50, y + 12) for word, x, y in labels]
    v.dark = v.dim = v.fighting = v.more = False
    v.map = object() if world else None
    return v


def world(*extra):
    v = screen(*extra)
    v.map = object()
    return v


def guide(tab="行動摘要", *extra):
    return screen(("星際和平指南", 100, 12), (tab, 100, 40), *extra)


class GuideTransition(unittest.TestCase):
    def setUp(self):
        self.body = Mock()
        self.body.tap.return_value = self.body.aim.return_value = True
        self.body.hands.open.return_value = True
        self.chores = Chores(self.body)
        self.chores.home = Mock()

    def frames(self, *views):
        it = iter(views)
        self.body.look.side_effect = lambda: next(it, views[-1])

        def until(test, seconds):
            for _ in range(5):
                if value := test(self.body.look()):
                    return value
            return None
        self.body.until.side_effect = until

    def test_world_modal_blocks_opening_guide(self):
        for overlay in (("確認", 570, 485), ("請選擇獎勵", 580, 100),
                        ("獲得物品", 590, 137), ("NT$330", 570, 380)):
            with self.subTest(overlay=overlay):
                self.body.reset_mock()
                self.frames(world(overlay), guide("每日實訓"))
                with self.assertRaises(PlayerDecision):
                    self.chores.guide("daily")
                self.body.hands.open.assert_not_called()
                self.body.tap.assert_not_called()

    def test_faded_guide_waits_for_fresh_target(self):
        faded = guide()
        faded.dim = True
        target = guide("每日實訓")
        self.frames(world(), faded, target)
        self.assertIs(self.chores.guide("daily"), target)
        self.body.aim.assert_not_called()
        self.body.tap.assert_called_once_with(world().layout.at("guide"), strict=True, expect=False)

    def test_reported_guide_title_aliases_are_accepted_in_fresh_page(self):
        for tab, label in (("daily", "每日賓訓"), ("worlds", "喷宇紛爭"), ("worlds", "喷宇紛事")):
            with self.subTest(tab=tab, label=label):
                self.body.reset_mock()
                target = guide(label)
                self.frames(world(), target)
                self.assertIs(self.chores.guide(tab), target)
                self.assertEqual(self.body.tap.call_count, 1)

    def test_alias_cannot_hide_conflicting_tab_or_modal(self):
        for extra in (("曠宇紛爭", 260, 40), ("確認", 570, 485)):
            self.body.reset_mock()
            target = guide("每日賓訓", extra)
            self.frames(world(), target)
            with self.assertRaises((Stuck, PlayerDecision)):
                self.chores.guide("daily")
            self.assertNotIn("daily", self.chores.tab_at)

    def test_after_tab_unknown_modal_does_not_return_or_cache(self):
        for overlay in (("確認", 570, 485), ("請選擇獎勵", 580, 100),
                        ("獲得物品", 590, 137), ("是否前往儲值", 570, 380)):
            with self.subTest(overlay=overlay):
                self.body.reset_mock()
                self.chores.tab_at.clear()
                self.frames(world(), guide(), guide("每日實訓", overlay), guide("每日實訓"))
                with self.assertRaises(PlayerDecision):
                    self.chores.guide("daily")
                self.assertNotIn("daily", self.chores.tab_at)
                self.assertEqual(self.body.tap.call_count, 2)
                self.body.aim.assert_not_called()

    def test_late_wrong_page_never_returns_unverified_target(self):
        self.frames(world(), guide(), guide("每日實訓"), screen(("商店", 110, 24)))
        with self.assertRaises(Stuck):
            self.chores.guide("daily")
        self.assertNotIn("daily", self.chores.tab_at)
        self.assertEqual(self.body.tap.call_count, 2)

    def test_faded_guide_after_tap_never_pokes_background(self):
        faded = guide()
        faded.dark = True
        self.frames(world(), guide(), faded)
        with self.assertRaises(Stuck):
            self.chores.guide("daily")
        self.assertEqual(self.body.tap.call_count, 2)
        self.body.aim.assert_not_called()

    def test_unsent_open_does_not_cache_or_scan(self):
        self.body.tap.side_effect = [False]
        self.frames(world(), guide(), guide("每日實訓"))
        with self.assertRaises(Stuck):
            self.chores.guide("daily")
        self.assertNotIn("daily", self.chores.tab_at)
        self.assertEqual(self.body.tap.call_count, 1)

    def test_unsent_tab_is_pressed_again_at_the_same_place(self):
        """切分頁的那一刻玩家剛好碰了螢幕：放開之後還在指南，就再按同一格，不往下一格掃，也不放棄這一項。"""
        target = guide("每日實訓")
        self.body.tap.side_effect = [True, False, True]
        self.frames(world(), guide(), guide(), target, target)
        self.assertIs(self.chores.guide("daily"), target)
        opened, first, second = (c.args[0] for c in self.body.tap.call_args_list)
        self.assertEqual(first, second)
        self.assertEqual(self.chores.tab_at["daily"], 0)

    def test_tab_the_player_opened_is_used_but_not_remembered(self):
        target = guide("每日實訓")
        self.body.tap.side_effect = [True, False]
        self.frames(world(), guide(), target)
        self.assertIs(self.chores.guide("daily"), target)
        self.assertNotIn("daily", self.chores.tab_at)                  # 不知道是按哪一格過來的

    def test_tab_that_never_goes_out_stops(self):
        self.body.tap.side_effect = [True, False, False, False]
        self.frames(world(), guide())
        with self.assertRaises(Stuck):
            self.chores.guide("daily")
        self.assertEqual(self.body.tap.call_count, 4)
        self.assertNotIn("daily", self.chores.tab_at)

    def test_good_tab_refreshes_and_caches_only_on_fresh_success(self):
        target = guide("每日實訓")
        final = guide("每日實訓")
        self.frames(world(), guide(), target, final)
        self.assertIs(self.chores.guide("daily"), final)
        self.assertEqual(self.chores.tab_at["daily"], 0)
        self.assertEqual(self.body.tap.call_count, 2)
        self.assertTrue(all(c.kwargs.get("strict") for c in self.body.tap.call_args_list))

    def test_desktop_keeps_guide_keyboard_entry(self):
        self.body.hands.open.return_value = None
        self.body.give_way.return_value = False
        target = desktop(("星際和平指南", 180, 24), ("行動摘要", 180, 70))
        self.frames(desktop(world=True), target)
        self.assertIs(self.chores.guide("summary"), target)
        self.body.hands.open.assert_called_once_with("guide")
        self.body.tap.assert_not_called()

    def test_desktop_player_takeover_does_not_send_keyboard(self):
        self.body.give_way.return_value = True
        self.frames(desktop(world=True), desktop(("星際和平指南", 180, 24), ("行動摘要", 180, 70)))
        with self.assertRaises(Stuck):
            self.chores.guide("summary")
        self.body.hands.open.assert_not_called()
        self.body.tap.assert_not_called()

    def test_cached_icon_index_uses_current_layout(self):
        self.chores.tab_at["daily"] = 3
        wider = guide()
        wider.layout = Touch(1560)
        wider.image = np.zeros((720, 1560, 3), dtype=np.uint8)
        wider.w = 1560
        target = guide("每日實訓")
        target.layout = wider.layout
        target.image = wider.image.copy()
        target.w = 1560
        self.frames(world(), wider, target, target)
        self.assertIs(self.chores.guide("daily"), target)
        x1, y1, x2, y2 = wider.layout.box("tabs")
        self.assertEqual(self.body.tap.call_args.args[0], (x1 + (x2 - x1) * 3.5 / 14, (y1 + y2) / 2))

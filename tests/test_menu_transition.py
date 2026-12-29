"""用合成手機主選單確認日常入口、OCR 歧義和失敗手勢。"""
import unittest
from unittest.mock import Mock

from test_daily_results import screen
from test_guide_transition import desktop
from bot import words as W
from bot.body import PlayerDecision, Stuck
from bot.chores import Chores


def world(*extra):
    v = screen(*extra)
    v.map = object()
    return v


def menu(*extra, lower=False):
    labels = (("版本重點", 1010, 550), ("帳號設定", 810, 550)) if lower else (
        ("好友", 810, 320), ("合成", 950, 320))
    return screen(*labels, *extra)


class MenuTransition(unittest.TestCase):
    def setUp(self):
        self.body = Mock()
        self.body.tap.return_value = self.body.drag.return_value = True
        self.body.hands.open.return_value = True
        self.chores = Chores(self.body)
        self.chores.home = Mock()

    def frames(self, *views):
        it = iter(views)
        self.body.look.side_effect = lambda *a: next(it, views[-1])

        def until(test, seconds):
            for _ in range(5):
                if value := test(self.body.look()):
                    return value
            return None
        self.body.until.side_effect = until

    def dispatch(self):
        return self.chores.menu(W.DISPATCH, "委託")

    def test_world_overlay_never_opens(self):
        self.frames(world(("確認", 570, 485)), menu(("委託", 950, 470)))
        with self.assertRaises(PlayerDecision):
            self.dispatch()
        self.body.hands.open.assert_not_called()
        self.body.tap.assert_not_called()
        self.body.drag.assert_not_called()

    def test_background_dispatch_text_is_not_menu(self):
        wrong = screen(("委託", 110, 24), ("領取", 950, 600))
        self.frames(world(), wrong)
        with self.assertRaises(Stuck):
            self.dispatch()
        self.assertEqual(self.body.tap.call_count, 1)
        self.body.drag.assert_not_called()

    def test_faded_menu_waits_and_finds_only_inside_right_grid(self):
        dim = menu(("委託", 1010, 480))
        dim.dim = True
        valid = menu(("委託", 100, 410), ("委託", 1010, 480))
        self.frames(world(), dim, valid)
        self.assertTrue(self.dispatch())
        self.assertEqual(self.body.tap.call_count, 2)
        button = self.body.tap.call_args.args[0]
        self.assertGreater(button.x, 1000)
        self.assertTrue(self.body.tap.call_args.kwargs["strict"])
        self.body.drag.assert_not_called()

    def test_late_modal_blocks_scroll_and_tap(self):
        self.frames(world(), menu(), menu(("委託", 1010, 480), ("取消", 575, 485)))
        with self.assertRaises(PlayerDecision):
            self.dispatch()
        self.assertEqual(self.body.tap.call_count, 1)
        self.body.drag.assert_not_called()

    def test_ambiguous_targets_do_not_click(self):
        self.frames(world(), menu(("委託", 1010, 480), ("委託", 810, 480)))
        with self.assertRaises(Stuck):
            self.dispatch()
        self.assertEqual(self.body.tap.call_count, 1)
        self.body.drag.assert_not_called()

    def test_unsent_drag_does_not_count_as_scan(self):
        self.body.drag.return_value = False
        self.frames(world(), menu(lower=True))
        with self.assertRaises(Stuck):
            self.dispatch()
        self.assertEqual(self.body.drag.call_count, 1)
        self.assertEqual(self.body.tap.call_count, 1)

    def test_unsent_open_stops(self):
        self.body.tap.return_value = False
        self.frames(world(), menu(("委託", 1010, 480)))
        with self.assertRaises(Stuck):
            self.dispatch()
        self.body.tap.assert_called_once()
        self.body.drag.assert_not_called()

    def test_desktop_menu_uses_keyboard_and_scaled_grid(self):
        self.body.hands.open.return_value = None
        self.body.give_way.return_value = False
        self.frames(desktop(world=True), desktop(("好友", 1250, 480), ("合成", 1400, 480),
                                                ("委託", 1680, 650)))
        self.assertTrue(self.dispatch())
        self.body.hands.open.assert_called_once_with("menu")
        self.body.tap.assert_called_once()
        self.assertEqual(self.body.tap.call_args.args[0].x, 1680)

    def test_lower_page_scroll_revalidated_before_entry(self):
        self.frames(world(), menu(lower=True), menu(("委託", 1010, 480)))
        self.assertTrue(self.dispatch())
        d = self.body.drag.call_args.args
        self.assertGreater(d[3], d[1])
        self.assertEqual(self.body.tap.call_count, 2)


if __name__ == "__main__":
    unittest.main()

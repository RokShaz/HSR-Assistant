"""免費成就與指南獎勵必須在原本確認的頁面，不能跨頁領取。"""
from unittest.mock import Mock

from test_video_recovery import Session, screen
from bot.body import PlayerDecision, Stuck


def achievement(*extra):
    return screen(("成就", 180, 35), *extra)


def guide(tab, *extra):
    return screen(("星際和平指南", 180, 20), (tab, 180, 50), *extra)


def receipt():
    return screen(("獲得物品", 780, 150), ("點選空白處關閉", 780, 660))


class NamedClaims(Session):
    def setUp(self):
        super().setUp()
        self.claims.chores.menu = Mock(return_value=True)
        self.claims.chores.guide = Mock()
        self.body.until = Mock(side_effect=self.until)

    def until(self, predicate, seconds):
        for _ in range(4):
            if value := predicate(self.body.look()):
                return value
        return None

    def frames(self, *views):
        it = iter(views)
        self.body.look.side_effect = lambda: next(it, views[-1])

    def test_achievements_wrong_destination_is_not_scanned(self):
        self.frames(screen(("信箱", 180, 35), ("領取", 1100, 525)))
        with self.assertRaises(Stuck):
            self.claims.achievements()
        self.body.tap.assert_not_called()

    def test_guide_sibling_tab_with_claim_does_not_count_as_target(self):
        for task in ("summary", "journey"):
            with self.subTest(task=task):
                self.frames(guide("每日實訓", ("領取", 1100, 525)))
                self.body.tap.reset_mock()
                with self.assertRaises(Stuck):
                    getattr(self.claims, task)()
                self.body.tap.assert_not_called()

    def test_target_and_sibling_same_frame_is_ambiguous(self):
        self.frames(guide("行動摘要", ("每日實訓", 350, 50), ("領取", 1100, 525)))
        with self.assertRaises(Stuck):
            self.claims.summary()
        self.body.tap.assert_not_called()

    def test_faded_entry_waits_until_actual_empty_target(self):
        faded = achievement(("領取", 1100, 525))
        faded.dim = True
        self.frames(faded, achievement())
        self.assertEqual(self.claims.achievements(), "沒有新的")
        self.body.tap.assert_not_called()

    def test_persistently_dark_page_is_not_reported_nothing_new(self):
        dark = achievement()
        dark.dark = True
        self.frames(dark)
        with self.assertRaises(Stuck):
            self.claims.achievements()
        self.body.tap.assert_not_called()

    def test_preexisting_receipt_is_not_owned_by_named_claim(self):
        self.frames(receipt())
        with self.assertRaises(PlayerDecision):
            self.claims.achievements()
        self.body.tap.assert_not_called()

    def test_late_wrong_page_does_not_claim_from_another_screen(self):
        target = achievement(("領取", 1100, 525))
        self.frames(target, target, receipt(), receipt(), screen(("信箱", 180, 35), ("領取", 1150, 560)))
        with self.assertRaises(Stuck):
            self.claims.achievements()
        self.assertEqual(self.actions(), ["領取", "blank"])

    def test_empty_page_must_still_be_the_target_on_final_frame(self):
        self.frames(achievement(), achievement(), screen(("信箱", 180, 35)))
        with self.assertRaises(Stuck):
            self.claims.achievements()
        self.body.tap.assert_not_called()

    def test_confirmed_claim_returns_to_same_target(self):
        target = guide("行動摘要", ("領取", 1100, 525))
        final = guide("行動摘要")
        self.frames(target, target, receipt(), receipt(), final, final)
        self.assertEqual(self.claims.summary(), "領完了")
        self.assertEqual(self.actions(), ["領取", "blank"])

"""用合成的生存索引檢查歷戰次數與開拓力，沒有真實操作。"""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from bot.body import Stuck
from bot.chores import Chores
from bot.ocr import Text


def page(*labels, scale=1):
    words = [Text(text, x * scale, y * scale, (x + 85) * scale, (y + 22) * scale) for text, x, y in labels]
    return SimpleNamespace(w=1280 * scale, h=720 * scale, layout=SimpleNamespace(unit=scale), texts=words)


def quota(left):
    return page(("本週可領取獎勵次數：", 540, 170), (left, 541, 204), ("目標", 580, 330), ("進入", 990, 347))


class EchoTests(unittest.TestCase):
    def setUp(self):
        self.body = Mock()
        self.c = Chores(self.body)
        self.c.guide = Mock(return_value=page(("125/300+", 1150, 18)))
        self.c._category = Mock()
        self.c._prepare = Mock(return_value=1)
        self.c._no_power = Mock(return_value=False)
        self.c._fight = Mock(return_value=True)
        self.c._leave = Mock()
        self.c.home = Mock()

    def test_no_rewards_never_enters_visible_domain(self):
        self.body.look.return_value = quota("0/3")
        self.assertEqual(self.c.domain("歷戰餘響", ["目標"], 3), 0)
        self.assertIn("歷戰餘響", self.c.used_up)
        self.body.tap.assert_not_called()
        self.body.drag.assert_not_called()
        self.c._prepare.assert_not_called()
        self.c._fight.assert_not_called()

    def test_stop_search_when_counter_appears_after_a_scroll(self):
        self.body.look.side_effect = [page(("其他", 510, 312)), quota("0/3")]
        self.assertEqual(self.c._enter(["目標"], echo=True), 0)
        self.body.drag.assert_called_once()
        self.body.tap.assert_not_called()

    def test_respects_last_reward_before_again(self):
        self.body.look.side_effect = [quota("1/3"), page()]
        self.assertEqual(self.c.domain("历战余响", ["目標"], 3), 1)
        self.c._fight.assert_called_once()
        self.assertEqual(self.c.used_up, {"历战余响"})
        self.assertEqual(self.c.power, 95)

    def test_loss_does_not_use_up_the_last_reward(self):
        self.body.look.side_effect = [quota("1/3"), page()]
        self.c._fight.return_value = False
        self.assertEqual(self.c.domain("歷戰餘響", ["目標"], 2), 0)
        self.assertFalse(self.c.used_up)

    def test_recognizes_joined_and_scaled_fields(self):
        self.assertEqual(self.c._echo_left(page(("本周可领取奖励次数：２／３", 560, 201))), 2)
        self.assertEqual(self.c._echo_left(page(("本週可領取獎勵次數", 520, 173), ("3/3", 520, 205), scale=1.5)), 3)
        self.assertIsNone(self.c._echo_left(page(("0/3", 756, 201))))
        self.assertIsNone(self.c._echo_left(page(("本週可領取獎勵次數：0/3", 910, 360))))

    def test_unreadable_or_conflicting_count_cannot_spend_or_set_weekly_record(self):
        for labels in [[("8/3", 550, 210)], [("0/3", 1130, 510)], [("0/3", 550, 210), ("2/3", 566, 211)]]:
            with self.subTest(labels=labels):
                self.body.look.return_value = page(("本週可領取獎勵次數", 550, 185), *labels)
                with self.assertRaises(Stuck):
                    self.c.domain("歷戰餘響", ["目標"], 3)
                self.body.tap.assert_not_called()
                self.assertFalse(self.c.used_up)

    def test_next_non_echo_domain_still_runs(self):
        self.body.look.side_effect = [quota("0/3"), quota("0/3"), page()]
        out = self.c.spend([("歷戰餘響", "目標", 3), ("凝滯虛影", "目標", 1)])
        self.assertEqual([n for _, _, n in out], [0, 1])
        self.c._fight.assert_called_once()

    def test_timer_does_not_cause_repeated_scrolling(self):
        self.body.look.side_effect = [page(("路線", 530, 211), (stamp, 1020, 173)) for stamp in ("08:00", "08:01")]
        with self.assertRaisesRegex(Stuck, "不再變動"):
            self.c._enter(["目標"])
        self.body.drag.assert_called_once()

    def test_only_top_balance_and_optional_plus_are_accepted(self):
        self.assertEqual(self.c.read_power(page(("69/300＋", 1120, 30))), 69)
        self.assertEqual(self.c.read_power(page(("999/300", 1000, 400), ("3/300++", 1150, 30))), 69)
        self.assertEqual(self.c.read_power(page(("54/300", 1110, 20))), 54)

    def test_initial_batch_respects_newly_read_power(self):
        self.c.guide.return_value = page(("22/300+", 1100, 22))
        self.body.look.side_effect = [page(("目標", 580, 320), ("進入", 990, 334)), page()]
        self.c._prepare.return_value = 2
        self.assertEqual(self.c.domain("擬造花萼（金）", ["目標"], 6), 2)
        self.c._prepare.assert_called_once_with(2)
        self.assertEqual(self.c.power, 2)


if __name__ == "__main__":
    unittest.main()

"""旅程焦點同名列的辨識、捲動和重試。只使用自製文字和假觸控。"""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from bot import clock, focus
from bot.pilot import Pilot
from bot.play import Play
from bot.ocr import Text
from test_video_recovery import screen


def periodic(state="", left=225):
    return focus.Timed("週期積分獎勵", state=state, left=left, full=225)


class TimedIdentity(unittest.TestCase):
    @staticmethod
    def title_view(name, score, first, second):
        view = screen(("進度：0/60", 1131, 500))
        view.texts.append(Text(name, 563, 479, 661, 512, score))
        view.reader = Mock()
        view.reader.line.side_effect = [first, second]
        return view

    def test_clipped_uncertain_name_is_not_an_extra_activity(self):
        view = self.title_view("鮮工斬路", .508, ("鮮工斬路", .52), ("斬路", .56))
        self.assertEqual(focus.read(view), [])

    def test_two_readings_repair_one_letter_without_relaxing_identity(self):
        page = self.title_view("鋒芒蕲露", .864, ("鋒芒嶄露", .958), ("锋芒崭露", .978))
        clean = self.title_view("鋒芒嶄露", .992, None, None)
        rows = []
        focus.merge(rows, focus.read(page))
        focus.merge(rows, focus.read(clean))
        self.assertEqual([r.title for r in rows], ["鋒芒嶄露"])
        self.assertEqual(page.reader.line.call_count, 2)
        clean.reader.line.assert_not_called()

    def test_rereads_must_agree_and_cannot_switch_to_a_different_title(self):
        for first, second in [(("鋒芒嶄露", .97), ("鋒芒微露", .98)),
                              (("另一活動", .99), ("另一活動", .99)),
                              (("鋒芒嶄露", .76), ("鋒芒嶄露", .78))]:
            page = self.title_view("鋒芒蕲露", .864, first, second)
            self.assertEqual(focus.read(page)[0].title, "鋒芒蕲露")

    def test_remaining_summary_excludes_locked_and_other_reward_units(self):
        play = Play(Mock(), Mock())
        play.open_focus, play._top = Mock(return_value=True), Mock()
        play._glide = Mock(return_value=[(screen(), [periodic("open", 35), periodic("locked", 225),
                          focus.Timed("簽到", full=10, left=5, state="open", unit=focus.PASS)])])
        rows, _, _ = play.read_focus()
        self.assertEqual(len(rows), 3)
        self.assertIn("還有 35 星瓊", play.run.say.call_args.args[0])

    def test_same_title_different_rewards_do_not_share_retry_delay(self):
        sixty = focus.Timed("鋒芒嶄露", left=60, full=60)
        twenty = focus.Timed("鋒芒嶄露", left=20, full=20)
        passes = focus.Timed("鋒芒嶄露", left=60, full=60, unit=focus.PASS)
        pilot = Pilot(Mock(), Mock(), Mock(), {}, {})
        pilot.helper = Mock(ready=False)
        pilot.ledger["tries"][sixty.key] = {"day": clock.today(), "got": 0, "ai": False}
        self.assertEqual(pilot.order_timed([sixty, twenty]), [twenty])
        self.assertFalse(pilot._idle(passes))
        self.assertTrue(pilot._idle(focus.Timed("锋芒崭露", left=30, full=60)))

    def test_explicitly_locked_row_never_clears_open_progress(self):
        active, locked = periodic("open"), periodic("locked", 0)
        play = Play(Mock(), Mock())
        play.find = Mock(return_value=locked)
        play._loop = lambda title, how, enter, *rest: enter()
        got, left, _ = play.event(active)
        self.assertEqual((got, left, active.state), (0, 225, "open"))
        play.body.tap.assert_not_called()

    def test_open_then_upcoming_then_ended_survive_scroll(self):
        known = []
        focus.merge(known, [focus.Timed("鋒芒嶄露", state="open", full=60, left=60)])
        focus.merge(known, [periodic(left=150)])
        page = screen(("即將開放", 402, 272), ("週期積分獎勵", 595, 329), ("進度：0/225", 1131, 346),
                      ("已結束", 417, 427), ("週期積分獎勵", 595, 598), ("進度：225/225", 1131, 601))
        page.image[:, 1030:1080] = (0, 0, 255)
        # 兩個標頭分別在不同的捲動位置讀到。
        upcoming, ended = focus.read(page)
        self.assertEqual(focus.merge(known, [upcoming]), 1)
        self.assertEqual(focus.merge(known, [ended]), 1)
        self.assertEqual(focus.merge(known, [periodic(left=5), periodic(left=10)]), 1)
        self.assertEqual([(r.state, r.left) for r in known[1:]],
                         [("open", 150), ("locked", 225), ("locked", 5), ("locked", 10)])

    def test_first_row_overlap_can_precede_previous_last_section(self):
        known = [periodic("open", 150), focus.Timed("下期活動", state="locked", full=50)]
        overlap = periodic(left=120)
        self.assertEqual(focus.merge(known, [overlap]), 0)
        self.assertEqual(overlap.state, "open")
        self.assertEqual((known[0].state, known[0].left), ("open", 120))

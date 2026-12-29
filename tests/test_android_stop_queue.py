"""離線核對 Android 停止按鈕會封住並清空待執行的手勢。"""
from pathlib import Path
import re
import unittest


SOURCE = (
    Path(__file__).resolve().parents[1]
    / "android/app/src/main/java/tw/hsr/dispatch/HandsService.kt"
).read_text(encoding="utf-8")


def body(name):
    match = re.search(
        rf"^    (?:private\s+)?fun\s+{name}\b(?P<body>.*?)(?=^    (?:private\s+)?fun\s+|\Z)",
        SOURCE,
        re.DOTALL | re.MULTILINE,
    )
    if match is None:
        raise AssertionError(f"找不到 {name}()")
    return match.group("body")


class AndroidStopQueueTests(unittest.TestCase):
    def test_stop_button_closes_the_action_gate_before_returning(self):
        self.assertRegex(SOURCE, r'button\("停止"[^{]*\{ halt\(row\) \}')
        self.assertRegex(body("halt"), r"stopPressed\s*=\s*true\s*\n\s*cancelActions\(\)")
        cancel = body("cancelActions")
        self.assertLess(cancel.index("accepting = false"), cancel.index("hand.post"))
        self.assertLess(cancel.index("actionGeneration += 1"), cancel.index("hand.post"))

    def test_pending_stick_and_moves_are_cleared(self):
        cancel = body("cancelActions")
        self.assertIn("target = null", cancel)
        self.assertIn("liftFinger()", cancel)
        self.assertRegex(cancel, r"while\s*\(moves\.isNotEmpty\(\)\)")
        self.assertIn("moves.removeFirst().done.countDown()", cancel)

    def test_actions_are_rejected_on_both_sides_of_the_handler_race(self):
        touch = body("touch")
        stick = body("stick")
        self.assertIn("if (!accepting) return false", touch)
        self.assertIn("if (accepting)", touch)
        self.assertGreaterEqual(stick.count("if (!accepting)"), 2)
        self.assertIn("move.done.countDown()", touch)

    def test_stop_prevents_hold_continuation_and_interruption_retry(self):
        self.assertIn("send(slide, generation)", body("dragAndHold"))
        self.assertRegex(body("send"), r"if\s*\(!accepting\s*\|\|\s*generation\s*!=\s*actionGeneration\)")
        self.assertIn("held = slide", body("dragAndHold"))
        self.assertRegex(body("lost"), re.compile(
            r"if\s*\(!accepting\s*\|\|\s*generation\s*!=\s*actionGeneration\).*?"
            r"finish\(move, false\).*?return",
            re.DOTALL,
        ))
        self.assertIn("finish(move, generation == actionGeneration)", body("pump"))
        self.assertRegex(body("pump"), re.compile(
            r"if\s*\(!accepting\s*\|\|\s*generation\s*!=\s*actionGeneration\).*?"
            r"finish\(move, false\).*?return.*?dispatchGesture",
            re.DOTALL,
        ))
        self.assertIn("if (accepting) pump()", body("finish"))

    def test_all_gestures_use_current_display(self):
        self.assertEqual(SOURCE.count("dispatchGesture("), 1)
        self.assertIn("gesture.displayId != GameScreen.displayId", body("dispatchGestureToGame"))
        self.assertIn("GameScreen.foreground(this).isEmpty()", body("dispatchGestureToGame"))
        for line in SOURCE.splitlines():
            if "GestureDescription.Builder()" in line:
                self.assertIn(".setDisplayId(GameScreen.displayId)", line)

    def test_stop_lifts_a_finger_that_is_still_down(self):
        """搖桿和拖曳的每一筆都寫「後面還有」，少了最後一筆，系統會讓手指一直按著。"""
        lift = body("liftFinger")
        self.assertRegex(lift, r"val before = held \?: return")
        self.assertIn("before.continueStroke(path, 0, 12, false)", lift)
        self.assertNotIn("accepting", lift)
        self.assertIn("else liftFinger()", body("finish"))
        self.assertNotIn("held = null", body("cancelActions"))
        self.assertNotRegex(body("pump"), r"held = null\s*\n\s*finish")

    def test_stop_counts_as_soon_as_the_finger_lands(self):
        """走路時玩家按下去，系統先取消搖桿；重按搖桿又會取消玩家那一下，等不到放開。"""
        self.assertRegex(SOURCE, re.compile(
            r"stop\.setOnTouchListener \{ _, event ->\s*"
            r"if \(event\.actionMasked == MotionEvent\.ACTION_DOWN\) \{.*?halt\(row\)",
            re.DOTALL,
        ))

    def test_late_click_does_not_stop_the_next_job(self):
        """按下去就生效，Python 可能在放開之前就把工作停完、收掉牌子；晚到的那一下不能再算一次。"""
        self.assertRegex(body("halt"), r"if \(sign !== row\) return.*\s+stopPressed = true")
        self.assertIn("sign = null", body("hide"))
        self.assertIn("if (sign === row) { resumePressed = true", SOURCE)

    def test_interrupted_stick_waits_to_see_if_it_was_the_player(self):
        self.assertNotIn("dispatchGesture", body("lost"))
        self.assertRegex(body("lost"), r"hand\.postDelayed\(\{ recover\(since, move, generation\) \}, \d+\)")
        recover = body("recover")
        self.assertLess(recover.index("finish(move, false)"), recover.index("dispatchGesture"))
        self.assertRegex(recover, r"if \(player \|\| !accepting \|\| generation != actionGeneration\)")
        self.assertIn("touched = time", body("felt"))

    def test_next_job_reopens_the_gate_only_when_the_overlay_is_hidden(self):
        self.assertIn("accepting = true", body("hide"))
        self.assertEqual(SOURCE.count("accepting = true"), 2)


if __name__ == "__main__":
    unittest.main()

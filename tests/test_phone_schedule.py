"""手機版每天定時開跑：鎖著先等解鎖、倒數時可以取消、同一天只跑一次、換時間會重新排鬧鐘。"""
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import phone_engine
from phone_engine import PhoneEngine


class Bridge:
    """只有定時開跑用得到的部分。"""

    def __init__(self):
        self.clock, self.shut, self.woken, self.shown, self.kept, self.stop, self.on = None, False, 0, [], [], False, True

    def alarm(self, clock): self.clock = clock
    def locked(self): return self.shut
    def wake(self): self.woken += 1
    def awake(self, seconds): self.kept.append(seconds)
    def show(self, text, waiting): self.shown.append(text)
    def hide(self): self.shown.append("")
    def ready(self): return self.on
    def enabled(self): return self.on
    def installed(self, name): return True

    def takeStop(self):
        stop, self.stop = self.stop, False
        return stop


class PhoneScheduleTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="hsr-schedule-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        (self.root / "data").mkdir()
        shutil.copy(ROOT / "data/guide.json", self.root / "data/guide.json")
        for name, value in (("COUNTDOWN", 2), ("UNLOCK", 3)):
            patch = mock.patch.object(phone_engine, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.bridge, self.started = Bridge(), []
        self.engine = PhoneEngine(self.root, self.bridge, reader=object())
        start = mock.patch.object(self.engine, "start", lambda task, **kw: self.started.append(task))
        start.start()
        self.addCleanup(start.stop)

    def settle(self):
        end = time.time() + 20
        while self.engine.rung and time.time() < end:
            time.sleep(.02)
        self.assertFalse(self.engine.rung)

    def test_alarm_follows_the_setting(self):
        self.assertEqual(self.bridge.clock, "")
        self.engine.update({"schedule": "04:30"})
        self.assertEqual(self.bridge.clock, "04:30")
        again = Bridge()
        PhoneEngine(self.root, again, reader=object())
        self.assertEqual(again.clock, "04:30")                    # 重新打開 App 也要排回去
        self.engine.update({"schedule": None})
        self.assertEqual(self.bridge.clock, "")

    def test_counts_down_then_starts_once_a_day(self):
        self.assertFalse(self.engine.due())                       # 沒有設時間
        self.engine.update({"schedule": "04:30"})
        self.assertTrue(self.engine.due())
        self.assertFalse(self.engine.due())                       # 正在倒數
        self.settle()
        self.assertEqual(self.started, ["all"])
        self.assertTrue(any("秒後開始" in text for text in self.bridge.shown))
        self.assertEqual(self.bridge.kept[-1], 0)
        self.assertFalse(self.engine.due())                       # 今天跑過了
        self.engine.update({"schedule": "05:30"})                 # 換了時間，今天可以再來一次
        self.assertTrue(self.engine.due())
        self.settle()
        self.assertEqual(self.started, ["all", "all"])

    def test_stop_during_the_countdown_cancels_today(self):
        self.engine.update({"schedule": "04:30"})
        show = self.bridge.show
        self.bridge.show = lambda text, waiting: (show(text, waiting), setattr(self.bridge, "stop", True))
        self.engine.due()
        self.settle()
        self.assertEqual((self.started, self.bridge.shown[-1]), ([], ""))
        self.assertIn("取消", self.engine.log[-1])

    def test_waits_for_the_owner_to_unlock(self):
        self.engine.update({"schedule": "04:30"})
        self.bridge.shut = True
        self.bridge.wake = lambda: (setattr(self.bridge, "woken", self.bridge.woken + 1), setattr(self.bridge, "shut", False))
        self.engine.due()
        self.settle()
        self.assertEqual((self.bridge.woken, self.started), (1, ["all"]))

    def test_turning_it_off_during_the_countdown_wins(self):

        for changed in (None, "06:00"):
            self.engine.update({"schedule": "04:30"})
            show, done = self.bridge.show, []

            def change(text, waiting):
                show(text, waiting)
                if not done:
                    done.append(self.engine.update({"schedule": changed}))
            self.bridge.show = change
            self.assertTrue(self.engine.due())
            self.settle()
            self.bridge.show = show
            self.assertEqual((self.started, self.bridge.shown[-1]), ([], ""))
            self.assertIn("設定改了", self.engine.log[-1])

    def test_turning_it_off_while_waiting_for_the_unlock(self):
        self.engine.update({"schedule": "04:30"})
        self.bridge.shut = True
        self.bridge.wake = lambda: self.engine.update({"schedule": None})
        self.engine.due()
        self.bridge.shut = False
        self.settle()
        self.assertEqual(self.started, [])

    def test_locking_again_during_the_countdown_starts_over(self):
        """倒數到一半又鎖上：回去等解鎖，解開了要重新倒數；一直沒有解開就不跑。"""
        for opens in (True, False):
            self.engine.update({"schedule": "04:30" if opens else "05:30"})
            self.started.clear()
            self.bridge.shown, self.bridge.shut = [], False
            show, locked = Bridge.show, self.bridge.locked

            def close(text, waiting):
                show(self.bridge, text, waiting)
                if len([t for t in self.bridge.shown if t]) == 1:
                    self.bridge.shut, polls = True, []
                    self.bridge.locked = lambda: not (opens and (polls.append(1) or len(polls) > 2))
            self.bridge.show = close
            self.assertTrue(self.engine.due())
            self.settle()
            self.bridge.locked, self.bridge.show = locked, lambda text, waiting: show(self.bridge, text, waiting)
            self.assertEqual(self.started, ["all"] if opens else [])
            counted = [text for text in self.bridge.shown if text]
            self.assertEqual(len(counted), 3 if opens else 1)              # 2 秒的倒數，第一秒之後鎖上，解開後從頭數 2 秒
            if not opens:
                self.assertIn("沒有解鎖", self.engine.log[-1])

    def test_full_storage_does_not_leave_it_ringing(self):
        self.engine.update({"schedule": "04:30"})
        with mock.patch.object(self.engine, "save_state", side_effect=OSError("disk full")):
            self.assertFalse(self.engine.due())
        self.assertFalse(self.engine.rung)
        self.assertNotEqual(self.engine.state.get("scheduled_on"), time.strftime("%Y-%m-%d"))
        self.assertIn("存不了進度", self.engine.log[-1])
        self.assertTrue(self.engine.due())                        # 有空間之後，同一天還是可以開始
        self.settle()
        self.assertEqual(self.started, ["all"])

    def test_gives_up_when_nobody_unlocks(self):
        self.engine.update({"schedule": "04:30"})
        self.bridge.shut = True
        self.engine.due()
        self.settle()
        self.assertEqual((self.bridge.woken, self.started, self.bridge.shown), (1, [], []))
        self.assertIn("沒有解鎖", self.engine.log[-1])
        self.assertEqual(self.bridge.kept[-1], 0)

    def test_says_why_when_shizuku_is_off(self):
        self.engine.update({"schedule": "04:30"})
        self.bridge.on = False
        self.engine.due()
        self.settle()
        self.assertEqual(self.started, [])
        self.assertIn("Shizuku", self.engine.log[-1])


class AndroidAlarmTests(unittest.TestCase):
    """Kotlin 那一半只能離線核對接線。"""

    def test_wiring(self):
        folder = ROOT / "android/app/src/main"
        manifest = (folder / "AndroidManifest.xml").read_text(encoding="utf-8")
        for name in (".Alarm", ".WakeActivity"):
            self.assertRegex(manifest, rf'android:name="\{name}"[^>]*android:exported="false"')
        self.assertIn("android.permission.USE_EXACT_ALARM", manifest)
        self.assertNotIn("RECEIVE_BOOT_COMPLETED", manifest)
        code = folder / "java/tw/hsr/dispatch"
        self.assertIn("Alarm.back(applicationContext)", (code / "MainActivity.kt").read_text(encoding="utf-8"))
        alarm = (code / "Alarm.kt").read_text(encoding="utf-8")
        self.assertIn('callAttr("due")', alarm)
        self.assertNotIn("goAsync()", alarm)                      # App 載入比較久時，系統會因為廣播逾時把它關掉
        self.assertIn("def due():", (ROOT / "android/python/phone.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

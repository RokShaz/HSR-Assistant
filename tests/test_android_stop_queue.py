"""Check the Android Shizuku boundary. Native gestures run only on the owned display."""
from pathlib import Path
import unittest

MAIN = Path(__file__).resolve().parents[1] / "android/app/src/main"
CODE = MAIN / "java/tw/hsr/dispatch"
INPUT = (CODE / "GameInput.kt").read_text("utf8")
SERVICE = (CODE / "GameScreenService.kt").read_text("utf8")
BRIDGE = (CODE / "Bridge.kt").read_text("utf8")


class AndroidStopQueueTests(unittest.TestCase):
    def test_no_accessibility_or_primary_capture(self):
        files = [MAIN / "AndroidManifest.xml", *CODE.glob("*.kt")]
        text = "\n".join(p.read_text("utf8") for p in files)
        for name in ("BIND_ACCESSIBILITY_SERVICE", "AccessibilityService", "dispatchGesture(",
                     "takeScreenshot(", "ACTION_ACCESSIBILITY_SETTINGS", "HandsService"):
            self.assertNotIn(name, text)
        self.assertFalse((MAIN / "res/xml/hands.xml").exists())

    def test_display_is_owned_and_scoped(self):
        self.assertIn("Binder.getCallingUid() == client.applicationInfo.uid", SERVICE)
        self.assertIn("game in games", SERVICE)
        self.assertIn("GameInput(shell, created.display, game)", SERVICE)
        self.assertIn("screen.displayId.also { require(it > 0) }", INPUT)
        self.assertIn("setDisplay.invoke(event, display)", INPUT)
        self.assertLess(INPUT.index("getDisplay.invoke(event) != display"), INPUT.index("targeted.invoke(manager"))
        self.assertIn("displayField.getInt(it) == display", INPUT)
        self.assertIn("top.topActivity?.packageName == game", INPUT)
        self.assertIn("GameScreen.launch(name)", BRIDGE)
        self.assertNotIn("startActivity(intent)", BRIDGE)

    def test_cancel_does_not_wait_to_signal(self):
        cancel = INPUT.split("fun cancel()", 1)[1].split("private fun valid", 1)[0]
        self.assertLess(cancel.index("enabled = false"), cancel.index("synchronized(gate)"))
        self.assertIn("!enabled || turn != epoch", INPUT)
        self.assertIn("MotionEvent.ACTION_CANCEL", INPUT)
        self.assertIn("owner.linkToDeath", SERVICE)
        self.assertEqual(SERVICE.count("input?.cancel()"), 3)

    def test_hold_drag_and_release(self):
        self.assertIn("duration + hold", INPUT)
        self.assertIn("MotionEvent.ACTION_POINTER_DOWN or second", INPUT)
        self.assertIn("MotionEvent.ACTION_POINTER_UP or second", INPUT)
        self.assertIn("GameScreen.steer(floatArrayOf())", BRIDGE)
        self.assertIn("!enabled || !valid(p)", INPUT)
        self.assertIn("!enabled || !visible()", INPUT)

"""離線合成畫面，不啟動遊戲、不需要模型或連線。"""
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np

from test_boards import screen
from test_offline_puzzles import word
from bot import local_vision, offline, timed
from bot.body import Stop


def bar(x):
    v = word(screen("抓回賊靈"), "回溯")
    v.image[300:312, 580:710] = [30, 206, 70]
    v.image[296:317, x:x+6] = 255
    return v


def maze():
    v = word(word(word(screen("雅努斯迷津"), "順時針"), "61%"), "回溯")
    y, x = np.ogrid[:720, :1280]
    ring = np.abs(np.hypot(x-640, y-360)-180) < 4
    v.image[ring & (np.abs(np.arctan2(y-360, x-640)-1.2) > .19)] = [252, 181, 44]
    v.image[np.hypot(x-600, y-370) < 12] = 245
    return v


class DeviceTests(TestCase):
    def setUp(self):
        self.body = Mock()
        self.body.hands.kind = "phone"

    def test_android_transport(self):
        read = self.body.hands.bridge.puzzleRead
        with patch.object(local_vision, "request") as http:
            read.return_value = '{"label":"回溯"}'
            data, w, h = local_vision.observe(self.body, bar(480), "test")
            self.assertEqual(data, {"label": "回溯"})
            self.assertEqual((w, h), (736, 414))
            self.assertEqual(len(read.call_args.args[1]), 4*w*h)
            read.return_value = "[]"
            self.assertIsNone(local_vision.observe(self.body, bar(480), "test")[0])
            read.side_effect = RuntimeError()
            self.assertIsNone(local_vision.observe(self.body, bar(480), "test")[0])
            http.assert_not_called()

    def test_android_cancel(self):
        self.body.run.check.side_effect = [None, Stop()]
        with self.assertRaises(Stop):
            local_vision.observe(self.body, bar(480), "test")
        self.body.hands.bridge.puzzleCancel.assert_called_once()

    def test_track_green(self):
        self.body.look.side_effect = [bar(510), bar(590), bar(631), screen("完成")]
        with patch.object(local_vision, "observe") as model:
            self.assertTrue(offline.solve(self.body, bar(430), "thief", lambda v: v.title() == "完成", ""))
            model.assert_not_called()
        self.assertEqual(self.body.drag.call_count, 2)
        self.assertEqual(self.body.look.call_count, 4)
        self.assertEqual(self.body.hands.release.call_count, 2)

    def test_overlay(self):
        v = bar(510)
        v.image[150:570, 230:1060] = 180
        self.body.look.return_value = v
        self.assertFalse(offline.solve(self.body, bar(420), "thief", lambda v: False, ""))
        self.body.drag.assert_not_called()
        self.body.hands.release.assert_called_once()

    def test_vertical_and_skipped(self):
        a, b = (timed.gauge(bar(x).image.transpose(1, 0, 2)) for x in (510, 745))
        self.assertEqual(a[3], 1)
        self.assertEqual(timed.duration(b, a)[0], 0)

    def test_one_ring(self):
        v = maze()
        data = timed.maze(v)
        self.assertEqual(data["ball"], [600, 370])
        self.assertAlmostEqual(data["gate"][0], 705, delta=7)
        self.assertGreater(timed.janus(data, 1280, 720), 0)
        self.body.look.side_effect = [v, screen("完成")]
        with patch.object(local_vision, "observe") as model:
            self.assertTrue(offline.solve(self.body, v, "janus", lambda v: v.title() == "完成", ""))
            model.assert_not_called()
        self.body.drag.assert_called_once()
        self.assertIsNone(timed.maze(word(v, "12%")))

    def test_short_turn(self):
        v = word(screen("小小哈努"), "前往大廳", 180, 260)
        v.map = object()
        for angle in (0, True, -26, 90):
            self.assertFalse(offline.act(self.body, "hanu", {"turn": angle}, v, v, 1280, 720))
        self.assertTrue(offline.act(self.body, "hanu", {"turn": -20}, v, v, 1280, 720))
        self.body.hands.turn.assert_called_once_with(-20)

    def test_nearby(self):
        for mode, label in (("hand", "呼喚符文"), ("house", "開始值日"), ("hanu", "使用火箭"),
                            ("flame", "觸摸火牆"), ("orb", "操控寶珠"), ("chapter", "切換至黎明")):
            with self.subTest(mode=mode):
                v = screen("任務")
                x, y, r, b = v.layout.box("prompt")
                word(v, label, (x+r)//2, (y+b)//2)
                self.assertTrue(offline.nearby(mode, v))
                word(v, "確認")
                self.assertFalse(offline.nearby(mode, v))
        v = word(screen("天秤"), "拾取", (x+r)//2, (y+b)//2)
        self.assertFalse(offline.nearby("hand", v))

    def test_exact_goal(self):
        v = word(screen("哈努行動"), "使用火箭")
        self.body.look.side_effect = [v, screen("完成")]
        with patch.object(local_vision, "observe") as model:
            self.assertTrue(offline.solve(self.body, v, "hanu", lambda v: v.title() == "完成", "", "使用火箭"))
            model.assert_not_called()
        self.body.tap.assert_called_once()

    def test_grid_without_model(self):
        from bot import boards

        img = np.zeros((576, 576, 3), np.uint8)
        for i in range(9):
            y, x = (n*192+6 for n in divmod(i, 3))
            img[y:y+180, x:x+180] = {6: (20, 215, 60), 8: (225, 40, 40), 4: 35, 7: 35}.get(i, 240)
        for frame, goal in [(img, 96), (img[::-1, ::-1], 480)]:
            data = timed.trail_grid(frame)
            move = boards.action("trail", data, 576, 576)
            self.assertAlmostEqual(move["x"], goal, delta=5)
            self.assertAlmostEqual(move["y"], 288, delta=5)
        img[200:355, 200:355] = (225, 40, 40)
        self.assertIsNone(timed.trail_grid(img))

    def test_lost_ring_control(self):
        first, next_frame = maze(), maze()
        next_frame.image[600:620, 970:1020] = 240
        self.body.look.return_value = next_frame
        self.assertFalse(offline.solve(self.body, first, "janus", lambda v: False, ""))
        self.body.drag.assert_not_called()
        self.body.hands.release.assert_called_once()

    def test_same_bearing_needs_real_motion(self):
        def scene(value):
            v = word(screen("哈努行動"), "前往大廳", 180, 260)
            v.map = object()
            v.image[200:600, 300:860] = value
            return v
        a, b = scene(30), scene(105)
        for moving, expected in [(True, 2), (False, 1)]:
            self.body.reset_mock()
            self.body.look.side_effect = [a, b if moving else a, b, b]
            with patch.object(local_vision, "observe", return_value=({"approach": 10}, 1280, 720)):
                self.assertFalse(offline.solve(self.body, a, "hanu", lambda v: False, ""))
            self.assertEqual(self.body.hands.stick.call_count, expected)
            self.assertEqual(self.body.hands.release.call_count, expected)

    def test_changed_control_and_stop(self):
        v = bar(510)
        v.image[600:620, 970:1020] = 240
        self.body.look.return_value = v
        self.assertFalse(offline.solve(self.body, bar(440), "thief", lambda v: False, ""))
        self.body.drag.assert_not_called()
        self.body.look.side_effect = Stop()
        with self.assertRaises(Stop):
            offline.solve(self.body, bar(440), "thief", lambda v: False, "")
        self.assertEqual(self.body.hands.release.call_count, 2)

"""Offline world transitions and layered mazes. No device connection."""
from unittest import TestCase
from unittest.mock import Mock, patch

import numpy as np
from test_boards import screen
from test_offline_puzzles import word
from bot import offline, scene_path, timed


def room(name):
    v = word(word(screen(name), "前往展廳", 180, 260), "開門")
    v.map = object()
    return v


def route(here, dest, label="開門"):
    return {"scene": here, "goal": "展廳", "links": [["迴廊", "展廳"]],
            "exits": [[dest, label, None]]}


class JourneyTests(TestCase):
    def test_two_doors(self):
        body = Mock()
        start, hall, end = map(room, ["大廳", "迴廊", "展廳"])
        loading = screen("")
        loading.dark = True
        body.look.side_effect = [start, loading, hall, hall, end]
        entries = [({"navigation": route(a, b)}, 1280, 720)
                   for a, b in [("大廳", "迴廊"), ("迴廊", "展廳")]]
        with patch("bot.local_vision.observe", side_effect=entries):
            self.assertTrue(offline.solve(body, start, "hanu", lambda v: v is end, ""))
        self.assertEqual(body.tap.call_count, 2)

    def test_no_blind_door(self):
        v = room("大廳")
        for bad in (route("大廳", "迴廊", "購買"), route("房間", "迴廊"), route("大廳", "閣樓")):
            self.assertIsNone(scene_path.Journey().route(bad, v))
        planner = scene_path.Journey()
        move = planner.route(route("大廳", "迴廊"), v)
        planner.crossed(move)
        self.assertFalse(planner.arrived(room("閣樓")))
        self.assertIsNone(planner.route(route("閣樓", "展廳"), room("閣樓")))

    def test_visible_walk(self):
        data = route("大廳", "迴廊")
        data["exits"] = [["迴廊", None, 60], ["閣樓", None, 90]]
        planner = scene_path.Journey()
        self.assertEqual(planner.route(data, room("大廳"))["walk"], 60)
        data["exits"].append(["迴廊", "開門", None])
        self.assertIsNone(planner.route(data, room("大廳")))

    def test_layer_change(self):
        y, x = np.ogrid[:720, :1280]
        for height, layer in [(370, 0), (483, 1), (535, 2), (236, 0)]:
            v = screen("雅努斯迷津")
            for i, radius in enumerate([100, 151, 205]):
                ring = np.abs(np.hypot(x-640, y-360)-radius) < 4
                theta = np.arctan2(y-360, x-640)
                v.image[ring & (np.abs(theta-1.2+i*.23) > .19)] = [252, 181, 44]
            v.image[np.hypot(x-640, y-height) < 11] = 245
            data = timed.maze(v, ["順時針", "61%"])
            self.assertEqual(data["layer"], layer)
            self.assertEqual(len(data["radii"]), 3)
            self.assertGreaterEqual(data["wall"], height)
            self.assertEqual(timed.janus(dict(data, remaining=1), 1280, 720), 0)

    def test_aim_two_frames(self):
        body = Mock()
        v = word(word(screen("扎格列斯"), "瞄準", 400, 110), "衝拳")
        self.assertTrue(offline.act(body, "hand", {"aim": [[640, 360], [809, 310]]}, v, v, 1280, 720))
        body.drag.assert_called_once()
        body.tap.assert_not_called()
        self.assertTrue(offline.act(body, "hand", {"aim": [[640, 360], [644, 361]]}, v, v, 1280, 720))
        body.tap.assert_called_once()
        self.assertFalse(offline.act(body, "hand", {"aim": [[640, 360], [808, 308]]}, v, screen("其他"), 1280, 720))
        self.assertFalse(offline.act(body, "hand", {"aim": [[640, 360], [1280, 308]]}, v, v, 1280, 720))

    def test_alignment(self):
        body = Mock()
        v = word(screen("密徑"), "下移")
        self.assertTrue(offline.act(body, "align", {"aim": [[640, 360], [650, 455]]}, v, v, 1280, 720))
        self.assertFalse(offline.act(body, "align", {"aim": [[640, 360], [430, 360]]}, v, v, 1280, 720))
        body.tap.assert_called_once()

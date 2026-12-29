from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from bot import boards, tablet
from bot import offline
from bot.ai import Helper
from bot.layout import Touch
from bot.ocr import Text
from bot.quest import Quests
from bot.view import View


def screen(title):
    v = View(np.zeros((720, 1280, 3), np.uint8), Touch(1280), None)
    v.texts = [Text(title, 90, 20, 200, 55)]
    v.shutter = v.dark = v.dim = v.fighting = v.more = v.lesson = False
    v.close = v.map = None
    v.options = []
    return v


def panel():
    v = screen("預言算碑")
    gold, blue = (240, 170, 65), (35, 195, 240)
    for x, y, size in [(126, 240, 180), (450, 180, 360)]:
        v.image[y:y+size, x:x+size] = gold
        v.image[y+6:y+size-6, x+6:x+size-6] = 0
    v.image[246:300, 126+6:186] = blue
    v.image[240:360, 900:1020] = blue
    return v


def block():
    return dict(blocks=[0], xz=[2], yz=[2], marks=[], goalMarks=[],
                layers=[[200+i*100, 450] for i in range(6)], selected=2,
                plus=[1]*6, left=[220, 390], right=[640, 390])


def road():
    return dict(width=4, start=0, gear=3, fixed=[0, 3], parts=[
        dict(kind="turn", states=[[4], [1]], points=[[445, 330]], at=0),
        dict(kind="slide", states=[[5], [2]], points=[[320, 440], [510, 320]], at=0)])


class TestSolvers(unittest.TestCase):
    def test_cube_axes(self):
        for layer in range(6):
            for i in range(8):
                for normal in range(-3, 4):
                    start = ((i, normal),)
                    self.assertEqual(boards.twist(boards.twist(start, layer, 1), layer, -1), start)
        data = block()
        self.assertEqual(boards.cube(data), ([640, 390],))
        data.update(marks=[[0, 1]], goalMarks=[[4, -3]])
        self.assertEqual(boards.cube(data), ([640, 390],))
        data["selected"] = 5
        self.assertIn(boards.cube(data)[0], data["layers"])
        data.update(blocks=[4], marks=[[4, -3]])
        self.assertIsNone(boards.cube(data))

    def test_stack(self):
        data = dict(n=3, blocks=[0], remaining=1, xz=[0, 3], yz=[0, 3],
                    selected=None, centres={"0": [310, 430]}, ghost={})
        self.assertEqual(boards.stack(data), ([310, 430],))
        data.update(selected=0, ghost={"9": [310, 355]})
        self.assertEqual(boards.stack(data), ([310, 355],))
        data.update(xz=[0, 2], yz=[0])
        self.assertIsNone(boards.stack(data))

    def test_overlap(self):
        data = dict(goal=[1, 3], base=[], pieces=[
            {"from": [830, 230], "options": [[[1, 2], [500, 320]]]},
            {"from": [910, 360], "options": [[[2, 3], [520, 310]], [[1, 3], [430, 240]]]}])
        self.assertEqual(boards.tablet(data), ([830, 230], [500, 320]))
        self.assertIsNone(boards.tablet(data, exact=True))
        data["goal"] = [1, 2, 3]
        data["pieces"][1]["options"].append([[3], [480, 240]])
        self.assertIsNotNone(boards.tablet(data, exact=True))

    def test_clock(self):
        data = road()
        self.assertEqual(boards.clock(data), ([445, 330],))
        data["parts"][0]["at"] = 1
        self.assertEqual(boards.clock(data), ([320, 440], [510, 320]))
        data["parts"][1]["at"] = 1
        self.assertIsNone(boards.clock(data))
        data["parts"][1] = dict(kind="mirror", states=[{"2": -1}, {"2": 1}],
                                at=0, points=[[200, 240], [340, 240]])
        self.assertEqual(boards.clock(data), ([200, 240], [340, 240]))
        self.assertFalse(boards.path({3, 4}, 3, 4, 4))

    def test_other(self):
        self.assertEqual(boards.rings(dict(tiles=[1, 2, 3], goal=[3, -1, 2],
                                          cycles=[[[0, 1, 2], [440, 325]]])), ([440, 325],))
        self.assertEqual(boards.trail(dict(width=2, start=1, end=3, remaining=[0, 2, 3],
                                          points={"0": [420, 310]})), ([420, 310],))
        for title, key in [("枘凿六合", "cube"), ("枘鑿六合 Remake", "stack"),
                           ("預言算碑", "tablet"), ("梦境迷钟", "clock"), ("築夢拼圖", "jigsaw")]:
            self.assertEqual(boards.identify(title), key)
        for key in boards.FORMATS:
            for data in (None, {}, [], {"width": 0}, {"tiles": [False]}, {"parts": ["bad"]}):
                self.assertIsNone(boards.action(key, data, 800, 450))

    def test_beam(self):
        data = dict(start=0, end=3, required=[1, 2], fire=[700, 425],
                    devices=[dict(at=0, point=[390, 241],
                                  states=[{"0": 3}, {"0": 1, "1": 2, "2": 3}])])
        self.assertEqual(boards.beam(data), ([390, 241],))
        data["devices"][0]["at"] = 1
        self.assertEqual(boards.beam(data), ([700, 425],))
        data["devices"][0]["states"][1]["2"] = 1
        self.assertIsNone(boards.beam(data))

    def test_shadow(self):
        data = dict(start=1, end=3, echo=[0, 4, 1], steps=2,
                    links=[[1, 2, "R", None], [2, 3, "U", 4], [1, 4, "L", None]],
                    buttons={"U": [200, 360], "R": [300, 410], "L": [100, 410]})
        self.assertEqual(boards.shadow(data), ([300, 410],))
        data["echo"] = [0, 2, 4]
        self.assertIsNone(boards.shadow(data))

    def test_offline(self):
        body = Mock()
        v = panel()
        body.look.side_effect = [v, v, screen("任務")]
        q = Quests(body)
        self.assertIsNotNone(tablet.read(v))
        self.assertTrue(q._turn())
        body.drag.assert_called_once()
        self.assertEqual(body.drag.call_args.args[2:4], (507, 237))
        body.run.ask.assert_not_called()
        body = Mock()
        body.look.return_value = screen("任務")
        tablet.play(body, v, tablet.read(v))
        body.drag.assert_not_called()


class TestBoardAgent(unittest.TestCase):
    def setUp(self):
        self.body = Mock()
        self.v = screen("夢境迷鐘")
        self.body.look.return_value = self.v
        self.read = patch("bot.local_vision.observe", return_value=(road(), 640, 360))
        self.observe = self.read.start()
        self.addCleanup(self.read.stop)

    def play(self, view):
        return offline.solve(self.body, view, boards.identify(view.title()), lambda _: False, "")

    def test_one_and_reobserve(self):
        self.assertFalse(self.play(self.v))
        self.assertIn("gear", self.observe.call_args.args[2])
        self.body.tap.assert_called_once_with((890, 660))

    def test_refuse_unstructured(self):
        self.observe.return_value = ({"a": "tap", "x": 240, "y": 145}, 640, 360)
        self.assertFalse(self.play(self.v))
        self.body.tap.assert_not_called()

    def test_new_page(self):
        self.body.look.return_value = screen("退出")
        self.play(self.v)
        self.body.tap.assert_not_called()

    def test_actual_helper_loop(self):
        helper = Helper(key="offline")
        helper.ask = Mock()
        self.body.look.side_effect = [self.v, self.v, screen("任務")]
        responder = Mock()
        responder.step.return_value = "page"
        with patch("bot.local_vision.observe", return_value=(road(), 1280, 720)):
            self.assertTrue(helper.solve(self.body, responder, "測試", lambda v: v.title() == "任务"))
        helper.ask.assert_not_called()
        self.body.tap.assert_called_once()

    def test_all_named_boards_reach_touch(self):
        cases = [
            ("枘鑿六合", block(), "tap"),
            ("枘鑿六合Remake", dict(n=3, blocks=[0], remaining=1, xz=[0, 3], yz=[0, 3],
                                  selected=None, centres={"0": [310, 230]}, ghost={}), "tap"),
            ("預言算碑", dict(goal=[1], base=[], pieces=[
                {"from": [550, 130], "options": [[[1], [250, 170]]]}]), "drag"),
            ("夢境迷鐘", road(), "tap"),
        ]
        for title, data, expected in cases:
            with self.subTest(title=title):
                v = screen(title)
                self.body.reset_mock()
                self.body.look.return_value = v
                self.observe.return_value = (data, 1280, 720)
                self.assertFalse(self.play(v))
                getattr(self.body, expected).assert_called_once()

    def test_reject_offscreen(self):
        data = block()
        self.assertIsNone(boards.action("cube", data, 640, 360))
        data["right"] = [-1, 120]
        self.assertIsNone(boards.action("cube", data, 640, 360))

    def test_no_action_on_payment_or_confirm(self):
        for text in ("確認", "購買", "取消", "消耗", "退出"):
            with self.subTest(text=text):
                v = screen("夢境迷鐘")
                v.texts.append(Text(text, 310, 210, 440, 245))
                self.assertFalse(self.play(v))
        self.observe.assert_not_called()
        self.body.tap.assert_not_called()

    def test_incomplete_or_multiple(self):
        for reply in ({"do": [{"a": "board", "data": []}]},
                      {"do": [{"a": "board", "data": road()}, {"a": "tap", "x": 200, "y": 400}]}):
            self.observe.return_value = (reply, 1280, 720)
            self.assertFalse(self.play(self.v))
        self.body.tap.assert_not_called()
        self.body.drag.assert_not_called()

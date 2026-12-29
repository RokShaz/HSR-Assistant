"""以自製色線和假觸控離線執行任務。"""
from itertools import product
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from bot import flux, puzzles as p
from bot.body import PlayerDecision
from bot.layout import Touch
from bot.ocr import Text
from bot.quest import Quests
from bot.respond import Responder
from bot.riddles import riddle
from bot.view import View


def label(s, x, y):
    return Text(s, x-30, y-10, x+30, y+10)


def board(state, width=1280):
    image = np.zeros((720, width, 3), np.uint8)
    for i, angle in enumerate(state):
        a = angle * np.pi / 3
        for radius in range(92 + 65*i, 126 + 65*i):
            x, y = round(width/2 - radius*np.cos(a)), round(360 - radius*np.sin(a))
            image[y-4:y+5, x-4:x+5] = (250, 145, 30) if angle else (30, 190, 250)
    v = View(image, Touch(width), None)
    v.texts = [label("引航羅盤", 160, 40), label("切換", 900, 620), label("旋轉", 1100, 620)]
    v.shutter = v.dark = v.dim = v.fighting = v.more = False
    v.close = v.map = None
    v.options = []
    return v


class TestCompass(unittest.TestCase):
    def test_all_positions(self):
        modes = [(1, 0, 0), (1, 1, 0), (0, 1, 5)]
        for state in product(range(6), repeat=3):
            self.assertEqual(p.axes(board(state, 1560).image), state)
            i = 2
            path = p.plan(state, modes, i)
            for action in path:
                if action == "S":
                    i = (i+1) % 3
                else:
                    state = p.add(state, modes[i])
            self.assertEqual(state, p.ZERO)
        self.assertIsNone(p.plan((1, 0, 0), [(2, 0, 0)], 0))

    def test_task(self):
        body = Mock()
        state, i = (3, 2, 1), 0
        modes = [(1, 1, 0), (0, 2, 0), (0, 1, 5)]

        def tap(text, *, strict, on, keep):
            nonlocal state, i
            self.assertTrue(strict)
            self.assertEqual(p.axes(on.image), state)
            if text.text == "切換":
                i = (i + 1) % 3
            else:
                self.assertEqual(text.text, "旋轉")
                state = p.add(state, modes[i])
            return True

        body.look.side_effect = lambda after=0: board(state)
        body.tap.side_effect = tap
        q = Quests(body)
        self.assertTrue(q._turn())
        self.assertEqual(state, p.ZERO)
        self.assertLessEqual(body.tap.call_count, 24)
        self.assertTrue(q.compass_tried)
        q._fresh()
        self.assertFalse(q.compass_tried)

    def test_stale_and_blocked(self):
        v = board((2, 4, 5))
        body = Mock()
        body.look.return_value = board((2, 4, 1))
        p.solve_compass(body, v)
        body.tap.assert_not_called()
        body.look.return_value = v
        p.solve_compass(body, v)
        body.tap.assert_called_once()
        for flag in ("lesson", "more", "dark", "dim", "fighting"):
            setattr(v, flag, True)
            self.assertIsNone(p.panel(v))
            setattr(v, flag, False)
        v.texts.append(label("確認", 450, 430))
        self.assertIsNone(p.panel(v))
        v.image[:] = 0
        self.assertIsNone(p.axes(v.image))
        self.assertTrue(riddle("磁流解阀"))


class TestQuiz(unittest.TestCase):
    def quiz(self, prompt, answers):
        v = board(())
        v.options = [(label(s, 890, 320+i*60), "talk") for i, s in enumerate(answers)]
        v.texts = [label(prompt, 560, 620)] + [t for t, _ in v.options]
        return v

    def test_keys(self):
        for clues, answers in p.QUIZ:
            v = self.quiz("".join(clues), ["其他", answers[0]])
            self.assertIs(p.answer(v, v.options), v.options[1][0])
            with self.assertRaises(PlayerDecision):
                p.answer(v, v.options[:1])
        v = self.quiz("8848 = ?", ["6", "６"])
        with self.assertRaises(PlayerDecision):
            p.answer(v, v.options)
        v = self.quiz("該去哪裡", ["8848", "6"])
        self.assertIsNone(p.answer(v, v.options))

    def test_choose(self):
        body = Mock()
        body.button.return_value = None
        v = self.quiz("一共有几辆车被偷走了轮子？", ["13辆", "14辆。"])
        self.assertEqual(Responder(body)._choose(v), "choose")
        body.tap.assert_called_once_with(v.options[1][0], strict=True, on=v)


def circuit(angle):
    v = board(())
    v.texts = [label("磁流解閥", 160, 40)]
    for x, color, directions in [(520, (245, 45, 40), (0,)), (640, (245,)*3, (angle, angle+3)),
                                  (760, (245, 45, 40), (3,))]:
        v.image[350:371, x-10:x+11] = color
        for d in directions:
            for t in range(12, 60):
                u = round(x + t*np.cos(d*np.pi/3))
                y = round(360 - t*np.sin(d*np.pi/3))
                v.image[y-3:y+4, u-3:u+4] = (180, 160, 110)
    return v


class TestFlux(unittest.TestCase):
    def test_rotate(self):
        body = Mock()
        body.look.side_effect = [circuit(1), circuit(2), circuit(2), circuit(3)]
        flux.solve(body, circuit(1))
        self.assertEqual(body.tap.call_count, 2)
        self.assertLess(np.linalg.norm(np.array(body.tap.call_args.args[0]) - (640, 360)), 3)

    def test_stuck(self):
        body = Mock()
        body.look.return_value = circuit(1)
        flux.solve(body, circuit(1))
        body.tap.assert_called_once()
        self.assertIsNone(flux.read(board(())))
        self.assertIsNone(flux.plan([{0: 1}, {3: 0}, {0: 3}, {3: 2}], [1, 8, 1, 8], {0}))

    def test_uncertain(self):
        body = Mock()
        v = circuit(1)
        v.texts.append(label("取消", 320, 540))
        self.assertIsNone(flux.read(v))
        body.look.return_value = v
        flux.solve(body, circuit(1))
        body.tap.assert_not_called()

    def test_three_branches(self):
        # 中心三岔，左上紅芯固定，兩個白芯末端。窮舉三個白芯的初始方向。
        nodes = [{0: 1, 2: 2, 4: 3}, {3: 0}, {5: 0}, {1: 0}]
        target = [21, 8, 32, 2]
        for a, b, c in product(range(6), repeat=3):
            masks = [flux.rotate(m, n) for m, n in zip(target, [a, b, 0, c])]
            turns = flux.plan(nodes, masks, {2})
            self.assertIsNotNone(turns)
            self.assertEqual(turns[2], 0)
            self.assertEqual([flux.rotate(m, n) for m, n in zip(masks, turns)], target)

    def test_wrong_turn(self):
        body = Mock()
        body.look.side_effect = [circuit(1), circuit(0)]
        flux.solve(body, circuit(1))
        body.tap.assert_called_once()

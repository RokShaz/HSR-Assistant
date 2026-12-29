"""使用合成影像、假的觸控與本機模型回應。完全不啟動遊戲。"""
import json
import unittest
from unittest.mock import Mock, patch

from test_boards import screen, block, road
from bot import local_vision as vision, offline, routes, timed
from bot.body import Stop
from bot.ocr import Text
from bot.quest import Quests
from bot.words import fold


def word(v, label, x=995, y=610):
    v.texts.append(Text(label, x-25, y-10, x+25, y+10))
    return v


def cart():
    return dict(size=4, carts=[[0, 0]], goal=[[2, 1]], ore=[1], switches=[0],
                tracks=[[0, 1, [[0, 0]], []], [1, 2, [[0, 1]], []]],
                visible={"push:0:1": "推動礦車"})


class Transport(unittest.TestCase):
    def test_no_cloud_no_redirect(self):
        with patch("bot.local_vision.http.client.HTTPConnection") as http:
            conn = http.return_value
            conn.getresponse.return_value.status = 302
            with self.assertRaises(ValueError):
                vision.infer(b"private", "test")
            http.assert_called_once_with("127.0.0.1", 11538, timeout=2)
            self.assertEqual(conn.request.call_count, 1)
            self.assertEqual(conn.request.call_args.args[:3], ("GET", "/api/tags", None))
            conn.close.assert_called_once()

    def test_model_pinning_before_frame(self):
        for model in ([], [{"name": vision.MODEL, "digest": "other"}],
                      [{"name": "remote:cloud", "digest": vision.MANIFEST}]):
            with patch("bot.local_vision.request", return_value={"models": model}) as send:
                with self.assertRaises(ValueError):
                    vision.infer(b"pixels", "read")
                send.assert_called_once_with("/api/tags")

    def test_real_request_shape(self):
        replies = [{"models": [{"name": vision.MODEL, "digest": vision.MANIFEST}]},
                   {"done": True, "message": {"content": json.dumps(road())}}]
        with patch("bot.local_vision.request", side_effect=replies) as send:
            self.assertEqual(vision.infer(b"xy", "read"), road())
            path, data = send.call_args.args
            self.assertEqual(path, "/api/chat")
            self.assertEqual(data["model"], vision.MODEL)
            self.assertEqual(data["messages"][0]["images"], ["eHk="])
            self.assertNotIn("key", data)

    def test_stop_before_request(self):
        body = Mock()
        body.run.check.side_effect = Stop
        with patch("bot.local_vision.infer") as read:
            with self.assertRaises(Stop):
                vision.observe(body, screen("預言算碑"), "read")
            read.assert_not_called()


class Dynamic(unittest.TestCase):
    def test_cart_switch_load_collision(self):
        data = cart()
        self.assertEqual(routes.carts(data), ("push", 0, 1))
        data["carts"] = [[1, 0]]
        self.assertEqual(routes.carts(data), ("switch", 0))
        data["switches"] = [1]
        self.assertEqual(routes.carts(data), ("load", 1))
        data["carts"] = [[1, 1]]
        self.assertEqual(routes.carts(data), ("push", 1, 2))
        data.update(carts=[[1, 1], [3, 0]], goal=[[2, 1], [3, 0]])
        data["tracks"][1][3] = [3]
        self.assertIsNone(routes.carts(data))

    def test_bubbles(self):
        data = dict(start=0, goal=3, limit=2, charge=0, active=[], towers=[0],
                    edges=[[0, 1, 0], [1, 2, None], [2, 3, 1]])
        self.assertEqual(routes.bubbles(data), ("refill", 0))
        data.update(charge=2)
        self.assertEqual(routes.bubbles(data), ("build", 0))
        data.update(active=[0], charge=1)
        self.assertEqual(routes.bubbles(data), ("cross", 0, 1))
        data.update(limit=1, charge=0, active=[])
        self.assertIsNone(routes.bubbles(data))

    def test_stars(self):
        data = dict(positions=[2, 1, 3], goal=[1, 2, 3], held=0)
        self.assertEqual(routes.constellation(data), ("take", 0))
        data.update(positions=[0, 1, 3], held=2)
        self.assertEqual(routes.constellation(data), ("swap", 1))
        data.update(positions=[0, 2, 3], held=1)
        self.assertEqual(routes.constellation(data), ("place", 0))

    def test_janus(self):
        data = dict(ball=[500, 275], pivot=[500, 350], gate=[600, 525], clockwise=True, remaining=72)
        self.assertGreater(timed.janus(data, 1280, 720), 0)
        data["clockwise"] = False
        self.assertEqual(timed.janus(data, 1280, 720), 0)
        data.update(remaining=1, clockwise=True)
        self.assertEqual(timed.janus(data, 1280, 720), 0)
        data.update(ball=[-2, 0])
        self.assertIsNone(timed.janus(data, 1280, 720))

    def test_thief(self):
        v = word(screen("抓回賊靈"), "回溯")
        v.image[300:312, 580:710] = [30, 206, 70]
        v.image[296:317, 460:466] = 255
        duration, prev = timed.thief(v, None)
        self.assertGreater(duration, 0)
        v.image[296:317, 460:466] = 0
        v.image[296:317, 600:606] = 255
        duration, prev = timed.thief(v, prev)
        self.assertEqual(duration, 0)
        self.assertGreater(timed.thief(v, prev)[0], 0)
        word(v, "掙扎")
        self.assertEqual(timed.thief(v, prev)[0], 0)
        self.assertIsNone(timed.green_zone(screen("").image))


class OfflineExecution(unittest.TestCase):
    def setUp(self):
        self.body = Mock()
        self.cloud = Mock(ready=True)
        self.q = Quests(self.body, self.cloud)
        self.q.kind = "side"
        self.q._moved = Mock(return_value=True)

    def test_title_to_verified_tap(self):
        for title, data in [("枘鑿六合", block()), ("夢境迷鐘", road())]:
            with self.subTest(title=title):
                v = screen(title)
                self.body.look.side_effect = [v, v, screen("完成")]
                self.body.tap.reset_mock()
                with patch("bot.local_vision.infer", return_value=data) as infer:
                    self.assertTrue(self.q._turn())
                    infer.assert_called_once()
                self.body.tap.assert_called_once()
                self.cloud.solve.assert_not_called()

    def test_offline_only(self):
        for title in ("枘鑿六合", "枘鑿六合Remake", "預言算碑", "夢境迷鐘", "黃金替罪羊",
                      "築夢拼圖", "玉兆", "匣裡流光", "不世之材", "雅努斯迷津", "大礦區鐵道之夜",
                      "夢泡", "抓回賊靈", "大衍萬象", "奇蹟寶珠", "天秤", "鐘錶把戲", "小小哈努"):
            with self.subTest(title=title), patch("bot.local_vision.infer", side_effect=ConnectionError):
                self.assertTrue(offline.identify(title))
                self.q.goal = fold(title)
                self.q._help(screen(title), "這裡打開了要解的機關")
                self.cloud.solve.assert_not_called()
                self.body.tap.assert_not_called()
                self.body.drag.assert_not_called()

    def test_cart_text_guard(self):
        v = word(screen("礦車"), "推動礦車")
        self.assertTrue(offline.act(self.body, "cart", cart(), v, v, 1280, 720))
        self.body.tap.assert_called_once_with(v.texts[-1], strict=True, on=v)
        for bad in ("購買", "卸下", "支付", "取消", "確認"):
            popup = word(screen("礦車"), bad)
            self.assertFalse(offline.act(self.body, "cart", cart(), v, popup, 1280, 720))
        self.body.tap.assert_called_once()

    def test_unknown_observation(self):
        v = screen("夢境迷鐘")
        self.body.look.return_value = v
        for bad in ({"a": "tap", "x": 520, "y": 140}, {"parts": []}, {}, None):
            with patch("bot.local_vision.observe", return_value=(bad, 1280, 720)):
                self.assertFalse(offline.solve(self.body, v, "clock", lambda _: False, ""))
        self.body.tap.assert_not_called()

    def test_repeated_and_stale(self):
        v = screen("夢境迷鐘")
        self.body.look.return_value = v
        with patch("bot.local_vision.observe", return_value=(road(), 1280, 720)):
            self.assertFalse(offline.solve(self.body, v, "clock", lambda _: False, ""))
        self.body.tap.assert_called_once()
        self.assertFalse(offline.act(self.body, "clock", road(), v, screen("手機"), 1280, 720))
        self.body.tap.assert_called_once()


class Feedback(unittest.TestCase):
    def test_tracking_and_ambiguity(self):
        a, b = screen("").image, screen("").image
        a[260:270, 500:510] = 230
        b[270:280, 510:520] = 230
        self.assertEqual(timed.track(a, b, [505, 265], 1280, 720), [515, 275])
        b[240:250, 510:520] = 230
        self.assertIsNone(timed.track(a, b, [505, 265], 1280, 720))
        self.assertIsNone(timed.track(a, b, [15, 10], 1280, 720))

    def test_two_step_janus(self):
        first = word(screen("雅努斯迷津"), "回溯")
        second = word(screen("雅努斯迷津"), "回溯")
        first.image[260:270, 500:510] = second.image[270:280, 510:520] = 240
        first.image[500:510, 600:610] = second.image[500:510, 594:604] = 220
        body = Mock()
        body.look.side_effect = [first, second, second, screen("完成")]
        data = dict(ball=[505, 265], pivot=[500, 350], gate=[605, 505], clockwise=True, remaining=72)
        with patch("bot.local_vision.observe", return_value=(data, 1280, 720)) as model:
            self.assertTrue(offline.solve(body, first, "janus", lambda v: v.title() == "完成", ""))
            model.assert_called_once()
        self.assertEqual(body.drag.call_count, 2)

    def test_direct_emotion(self):
        v = word(screen("鐘錶把戲"), "悲鬱")
        body = Mock()
        body.look.side_effect = [v, screen("完成")]
        with patch("bot.local_vision.infer") as model:
            self.assertTrue(offline.solve(body, v, "emotion", lambda _: True, "", goal="將情緒調整至悲鬱"))
            model.assert_not_called()
        body.tap.assert_called_once()
        self.assertIsNone(offline.direct("emotion", "悲鬱或歡欣"))

    def test_cart_walk_interrupt(self):
        view = word(screen("大礦區鐵道之夜"), "推動礦車", 190, 260)
        view.map = object()
        body = Mock()
        body.sleep.side_effect = Stop()
        data = dict(cart(), visible={}, bearings={"push:0:1": 45})
        with self.assertRaises(Stop):
            offline.act(body, "cart", data, view, view, 1280, 720)
        body.hands.release.assert_called_once()


    def test_orb_requires_a_real_ring(self):
        import numpy as np
        v = screen("奇蹟寶珠")
        y, x = np.ogrid[:720, :1280]
        radius = np.hypot(x-640, y-315)
        v.image[(radius <= 24) & (radius >= 20)] = [237, 171, 25]
        body = Mock()
        self.assertTrue(offline.act(body, "orb", {"ring": [320, 157]}, v, v, 640, 360))
        v.image[radius <= 24] = [237, 171, 25]
        self.assertFalse(offline.act(body, "orb", {"ring": [320, 157]}, v, v, 640, 360))
        body.tap.assert_called_once()

    def test_labels_only(self):
        for label, mode in [("拾取", "hand"), ("使用火箭", "hanu"), ("觸摸火牆", "flame"),
                            ("整理", "house"), ("開啟加熱器", "bridge"), ("向左旋轉", "align")]:
            with self.subTest(mode=mode):
                body = Mock()
                v = word(screen("操作"), label)
                self.assertTrue(offline.act(body, mode, {"label": label}, v, v, 1280, 720))
                self.assertFalse(offline.act(body, mode, {"label": "購買"}, v, v, 1280, 720))
                body.tap.assert_called_once()

    def test_stale_world(self):
        v = word(screen("夢泡"), "前往大廳", 180, 260)
        other = word(screen("夢泡"), "返回現場", 180, 260)
        v.map = other.map = object()
        body = Mock()
        self.assertFalse(offline.approach(body, v, other, 90))
        body.hands.stick.assert_not_called()


    def test_events_cannot_forward_known_boards(self):
        helper = Mock(ready=True)
        with patch("bot.local_vision.infer", side_effect=OSError):
            for title in ("夢境迷鐘", "枘鑿六合", "黃金替罪羊", "雅努斯迷津", "引航羅盤"):
                self.assertEqual(offline.Agent(Mock(), helper).turn(screen(title)), "player")
        helper.ask.assert_not_called()


class CompactGrid(unittest.TestCase):
    def test_reversed_board(self):
        for rows, point in [(["...", ".#.", "S#E"], [96, 288]), (["E#S", ".#.", "..."], [480, 288])]:
            data = {"rows": rows, "box": [0, 0, 576, 576]}
            self.assertEqual(offline.boards.trail(data), (point,))
        data = {"rows": ["...", ".#.", "S#E"], "directions": {"U": [690, 220]}}
        self.assertEqual(offline.boards.trail(data), ([690, 220],))

    def test_malformed_board(self):
        for rows in (["S#", "SE"], ["#", "E"], ["S?", ".E"], ["S...", "E"], ["S.", ".."]):
            self.assertIsNone(offline.boards.action("trail", dict(rows=rows, box=[0, 0, 400, 400]), 400, 400))

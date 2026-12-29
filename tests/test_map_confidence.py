"""用合成地形驗證小地圖定位，不使用遊戲圖片。

地形分不出來（直的走廊、廣場、一樣的房間）時選離推算位置最近的，不當作沒對上。走路中推算只差幾個像素；
用 33 張官方地圖的真實形狀量過 1,217 個位置，這樣沒有一個認錯，而「有歧義就不算」會讓一成的位置變成認不得，人停在走廊裡。"""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from bot.guidemap import ROOM, GuideMap, Sheet


class MapConfidenceTests(unittest.TestCase):
    def locate(self, gray, actual=(100, 100), hint=(100, 100)):
        sheet = Sheet(1, "合成地形", gray, (0, 0))
        x, y = actual
        look = sheet.floor[y - 30:y + 31, x - 30:x + 31].astype(np.float32) * 2 - 1
        return sheet.locate((look, float(np.abs(look).sum())), [1.0], *hint, 20)

    def test_open_floor_stays_at_the_predicted_position(self):
        """整片都是地板：看不出移動了多少，就照推算的位置，不能跳到別的地方。"""
        _, x, y, _ = self.locate(np.full((220, 220), 40, np.uint8), hint=(103, 98))
        self.assertEqual((x, y), (103, 98))

    def test_periodic_pattern_picks_the_one_nearest_to_the_prediction(self):
        gray = np.tile(np.where(np.arange(220) % 12 < 6, 40, 240).astype(np.uint8), (220, 1))
        for off in (-4, 0, 4):
            _, x, y, _ = self.locate(gray, hint=(100 + off, 100))
            self.assertEqual((x, y), (100, 100))

    def test_long_corridor_is_followed_to_the_end(self):
        """直的走廊中間每一段都長得一樣：一路都要認得，走到底差不能超過兩三步。"""
        gray = np.full((200, 640), 240, np.uint8)
        gray[84:116, 60:580] = gray[60:140, 30:90] = gray[50:150, 550:610] = 40
        sheet = Sheet(1, "走廊", gray, (0, 0))
        rng, x, y = np.random.default_rng(4), 70., 100.
        for true in range(78, 570, 8):
            look = sheet.floor[70:131, true - 30:true + 31].astype(np.float32) * 2 - 1
            score, x, y, _ = sheet.locate((look, float(np.abs(look).sum())), [1.0], x + 8 + rng.uniform(-2, 2), y, 14)
            self.assertGreater(score, .9)
        self.assertLess(abs(x - true), 8)

    def test_unique_pattern_can_still_locate(self):
        rng = np.random.default_rng(173)
        gray = np.where(rng.integers(0, 2, (220, 220)), 40, 240).astype(np.uint8)
        score, x, y, scale = self.locate(gray, hint=(105, 96))
        self.assertGreater(score, .95)
        self.assertEqual((x, y, scale), (100, 100, 1.0))


    def scaled_pair(self, corrupt=0):
        rng = np.random.default_rng(42)
        pattern = rng.integers(0, 2, (31, 31), dtype=np.uint8)
        mask = np.zeros((220, 250), dtype=np.uint8)
        mask[95:126, 45:76] = pattern
        other = pattern.copy()
        other.flat[:corrupt] ^= 1
        mask[80:142, 150:212] = other.repeat(2, 0).repeat(2, 1)
        sheet = Sheet(1, "合成地形", np.where(mask, 40, 240).astype(np.uint8), (0, 0))
        look = pattern.astype(np.float32) * 2 - 1
        return sheet, (look, float(np.abs(look).sum()))

    def test_the_same_room_at_another_scale_does_not_win_over_the_near_one(self):
        sheet, seen = self.scaled_pair()
        for scales in ([1., .5], [.5, 1.]):
            with self.subTest(scales=scales):
                self.assertEqual(sheet.locate(seen, scales, 63, 108, 9)[1:], (60., 110., 1.))

    def test_both_scales_visible_prefer_nearer_room_in_map_units(self):
        # 同一圖案在走路和跑步兩個倍率下各出現一次，兩個落點都在 26 格搜尋範圍內。
        pattern = np.random.default_rng(21).integers(0, 2, (5, 5), dtype=np.uint8)
        mask = np.zeros((200, 200), np.uint8)
        mask[80:100, 64:84] = pattern.repeat(4, 0).repeat(4, 1)
        mask[80:105, 100:125] = pattern.repeat(5, 0).repeat(5, 1)
        sheet = Sheet(1, "合成地形", np.where(mask, 40, 240).astype(np.uint8), (0, 0))
        look = pattern.repeat(3, 0).repeat(3, 1).astype(np.float32) * 2 - 1
        seen = look, float(np.abs(look).sum())
        for scales in ((.75, .6975, .645, .6), (.6, .645, .6975, .75)):
            for x, expected in ((88, .75), (96, .6)):
                with self.subTest(x=x, scales=scales):
                    score, _, _, scale = sheet.locate(seen, scales, x, 90, 26)
                    self.assertEqual(scale, expected)
                    self.assertGreater(score, .95)
                    self.assertLessEqual(score, 1.)

    def test_equally_near_remote_duplicates_are_not_a_fix(self):
        sheet, seen = self.scaled_pair()
        for scales in ((1., .5), (.5, 1.)):
            with self.subTest(scales=scales):
                score, x, y, _ = sheet.locate(seen, scales, 120, 110, 70, pull=.00001)
                self.assertEqual((score, x, y), (0., 120, 110))

    def test_weaker_remote_match_does_not_reject_unique_location(self):
        sheet, seen = self.scaled_pair(corrupt=100)
        for scales in ([1., .5], [.5, 1.]):
            with self.subTest(scales=scales):
                result = sheet.locate(seen, scales, 120, 110, 70, pull=.00001)
                self.assertGreater(result[0], .95)
                self.assertEqual(result[1:], (60., 110., 1.))

    def test_nearby_scale_matches_can_confirm_same_location(self):
        rng = np.random.default_rng(9)
        mask = rng.integers(0, 2, (44, 44), dtype=np.uint8).repeat(5, 0).repeat(5, 1)
        sheet = Sheet(1, "合成地形", np.where(mask, 40, 240).astype(np.uint8), (0, 0))
        look = mask[85:116, 85:116].astype(np.float32) * 2 - 1
        seen = look, float(np.abs(look).sum())
        result = sheet.locate(seen, [1., 1.02, .98], 100, 100, 20)
        self.assertGreater(result[0], .95)
        self.assertAlmostEqual(result[1], 100., delta=2.)
        self.assertAlmostEqual(result[2], 100., delta=2.)


class HowManyMaps(unittest.TestCase):
    """鋤大地和開寶箱一趟會經過幾十張地圖，全部留著的話會用掉一 GB 以上，手機可能把 App 關掉。"""

    def setUp(self):
        self.maps, self.read = GuideMap("沒有這個資料夾"), []
        self.maps.points = lambda number: []
        self.maps._json = lambda *a, **k: {"info": {}}
        self.maps._picture = lambda number, info: self.read.append(number) or (None if number < 0 else (np.full((40, 40), 40, np.uint8), (0, 0)))

    def test_only_the_last_few_stay_in_memory(self):
        for number in range(1, ROOM + 5):
            self.assertEqual(self.maps.sheet(number).number, number)
        self.assertEqual(list(self.maps.sheets), list(range(5, ROOM + 5)))
        self.assertEqual(self.maps.sheet(1).number, 1)                       # 放掉的再用到時重新讀
        self.assertEqual(self.read.count(1), 2)

    def test_the_one_in_use_is_not_the_first_to_go(self):
        first = self.maps.sheet(1)
        for number in range(2, ROOM + 4):
            self.maps.sheet(number)
            self.assertIs(self.maps.sheet(1), first)
        self.assertEqual(len(self.maps.sheets), ROOM)

    def test_maps_that_failed_take_no_room(self):
        for number in (-1, -2, *range(1, ROOM + 1)):
            self.maps.sheet(number)
        self.assertEqual(sum(bool(s) for s in self.maps.sheets.values()), ROOM)
        self.assertIsNone(self.maps.sheet(-1))
        self.assertEqual(self.read.count(-1), 1)

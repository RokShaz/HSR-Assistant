"""純合成的相鄰交換測試，不使用遊戲圖檔或實際手勢。"""
import unittest

import numpy as np

from test_video_recovery import screen
from bot.birds import find_swap


def tiles(n=8):
    grid = np.fromfunction(lambda y, x: (x + 2 * y) % 5, (n, n), dtype=int)
    grid[3, 1:6] = [3, 3, 4, 3, 3]
    grid[2, 3] = 3
    return grid


def board_view(grid=None, *, x=452, y=118, pitch=64, width=1560):
    """以 x、y 為左上格中心畫彩色圓點，供活動迴圈的測試共用。"""
    view = screen(width=width)
    palette = [(231, 53, 41), (34, 231, 68), (61, 103, 240), (234, 209, 42), (213, 41, 210)]
    r = int(.38 * pitch)
    yy, xx = np.ogrid[-r:r+1, -r:r+1]
    disk = xx**2 + yy**2 <= r*r
    for (row, col), value in np.ndenumerate(tiles() if grid is None else grid):
        a, b = x + col * pitch, y + row * pitch
        view.image[b-r:b+r+1, a-r:a+r+1][disk] = palette[value]
    return view


class Birds(unittest.TestCase):
    def test_best_legal_swap_is_found_at_different_offsets_and_scales(self):
        for n, x, y, pitch, width in [(6, 181, 146, 55, 1280), (8, 439, 114, 64, 1560), (9, 976, 79, 69, 1800)]:
            for transposed in (False, True):
                with self.subTest(n=n, transposed=transposed):
                    grid = tiles(n)
                    view = board_view(grid.T if transposed else grid, x=x, y=y, pitch=pitch, width=width)
                    start = (2, 3) if transposed else (3, 2)
                    move = find_swap(view)
                    self.assertIsNotNone(move)
                    np.testing.assert_allclose(move, np.array([start, (3, 3)]) * pitch + [x, y], atol=2)

    def test_small_shading_and_noise_do_not_change_the_move(self):
        view = board_view()
        before = view.image.copy()
        rng = np.random.default_rng(17)
        view.image = np.clip(before * .9 + rng.integers(-5, 6, before.shape, dtype=np.int16), 0, 255).astype(np.uint8)
        saved = view.image.copy()
        np.testing.assert_allclose(find_swap(view), [(644, 246), (644, 310)], atol=2)
        np.testing.assert_array_equal(view.image, saved)

    def test_no_swap_when_board_is_settling_or_has_no_legal_move(self):
        grid = tiles()
        grid[0, :3] = 2
        self.assertIsNone(find_swap(board_view(grid)))
        self.assertIsNone(find_swap(board_view(np.fromfunction(lambda y, x: (x + y) % 5, (8, 8), dtype=int))))

    def test_occlusion_or_uncertain_color_stops_the_entire_move(self):
        for replacement in ((0, 0, 0), (239, 15, 75), (24, 232, 219)):
            with self.subTest(replacement=replacement):
                view = board_view()
                view.image[94:143, 428:477] = replacement
                self.assertIsNone(find_swap(view))

    def test_reject_blank_random_clipped_and_multiple_boards(self):
        view = screen()
        self.assertIsNone(find_swap(view))
        view.image = np.random.default_rng(271).integers(0, 256, view.image.shape, dtype=np.uint8)
        self.assertIsNone(find_swap(view))
        for cut in (441, 460, 470):
            with self.subTest(cut=cut):
                view.image = board_view().image[:, cut:]
                self.assertIsNone(find_swap(view))
        view.image = board_view(x=80).image | board_view(x=890).image
        self.assertIsNone(find_swap(view))

    def test_reject_displaced_row(self):
        view = board_view()
        view.image[88:150] = np.roll(view.image[88:150], 27, axis=1)
        self.assertIsNone(find_swap(view))

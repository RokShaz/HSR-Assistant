"""真的手機畫面上常認錯的字：固定的標題和按鈕照樣要認得，內容真的不同的不能混在一起。"""
import unittest

import test_video_recovery  # noqa: F401  先把 app 和套件的路徑接好
from bot import claims, market, weekly
from bot import words as W
from bot.chores import RECEIVE, TABS
from bot.words import Words, fold


class Misread(unittest.TestCase):
    def test_titles_and_buttons_read_wrong_by_one_character_still_match(self):

        for words, seen in ((TABS["worlds"], "喷宇纷爭"), (TABS["worlds"], "喷宇紛事"), (TABS["daily"], "每日賓訓"), (claims.HUB, "旅倩事記"),
                            (weekly.WAR_CONTENT, "入尽奇航"), (weekly.WAR_CONTENT, "人畫奇航"), (weekly.NAME, "貺幣戰爭".replace("貺", "賀")),
                            (W.TRAIN, "觀景事廂"), (W.WON, "戰鬥結東"), (W.REWARDS, "獎勵預賢"), (W.ARCHIVE, "常時傅略"), (W.DISPATCH, "香託"),
                            (claims.COMEBACK, "旅程焦贴"), (market.TIPS, "推万攻珞"), (W.BLANK, "點選空自處繼續"), (W.BLANK, "贴選空白加速"),
                            (W.MAIN, "開拓編聞"), (W.LOCKED, "尚末解鎖")):
            with self.subTest(seen):
                self.assertTrue(words.match(fold(seen)))

    def test_different_labels_are_not_mixed_up(self):
        for words, other in ((RECEIVE, "快速收取"), (W.SHORT, "能量不足"), (W.TRACKED, "開始追蹤"), (TABS["journey"], "開拓續聞"), (W.BLANK, "空白"),
                             (Words("繼續挑戰"), "開始挑戰"), (Words("目標"), "自標"), (Words("實訓"), "賓訓")):       # 太短的字不放寬
            with self.subTest(other):
                self.assertFalse(words.match(fold(other)))

    def test_the_other_characters_must_be_right(self):
        for other in ("喷宇紛擾", "喷守紛事", "喷宇紛"):
            self.assertFalse(Words("曠宇紛爭").match(fold(other)), other)

    def test_the_list_stays_small(self):
        """每一張畫面的每一行字都要比一遍，不能越長越慢。"""
        sizes = {name: len(words.misread) for name, words in vars(W).items() if isinstance(words, Words)}
        self.assertLess(max(sizes.values()), 120, max(sizes, key=sizes.get))


if __name__ == "__main__":
    unittest.main()

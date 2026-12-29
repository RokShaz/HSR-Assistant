"""辨識模型會混進日文的寫法，比對文字時要當成同一個字。"""
import unittest

import test_video_recovery                # noqa: F401  （把 app 放進路徑）
from bot import words as W
from bot.words import fold


class Variants(unittest.TestCase):
    def test_words_seen_on_the_recorded_phone(self):
        for seen, real in (("連撃", "連擊"), ("貨幣戦爭", "貨幣戰爭"), ("備戦階段", "備戰階段"), ("霊砂", "靈砂"), ("観景車廂", "觀景車廂"), ("攻撃力", "攻擊力")):
            self.assertEqual(fold(seen), fold(real))
        self.assertTrue(W.Words("開始貨幣戰爭").match(fold("開始「貨幣戦爭」")))

    def test_every_variant_lands_on_a_folded_character(self):
        """換過去的字要是已經統一過的簡體，不然兩邊還是對不上。"""
        for source, target in W._TABLE.items():
            if chr(source) in "撃戦霊観図気対発経験変帰実剣":
                self.assertEqual(fold(chr(target)), chr(target))


if __name__ == "__main__":
    unittest.main()

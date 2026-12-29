"""針對兌換結果分類及已處理記錄的離線回歸；不連遊戲或兌換服務。"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from bot.claims import Claims
from bot.ocr import Text
from bot.view import View


def screen(*lines):
    reader = Mock()
    reader.read.return_value = [Text(s, 100, 100 + 30*i, 400, 120 + 30*i) for i, s in enumerate(lines)]
    return View(np.zeros((720, 1280, 3), dtype=np.uint8), None, reader)


class CodeTypeResult(unittest.TestCase):
    def test_distinguishes_same_type_in_both_scripts(self):
        for label in ("已使用過同類型兌換碼", "已使用过同类型兑换码", "您已經使用過同類型兌換碼"):
            with self.subTest(label=label):
                self.assertEqual(Claims._result(screen(label)), "same_type")

    def test_old_and_transient_results_remain_distinct(self):
        for label, expected in (("已使用", "used"), ("已過期", "expired"),
                                ("兌換碼無效", "no"), ("兌換成功", "ok"),
                                ("網路異常", "net"), ("請輸入兌換碼", None)):
            with self.subTest(label=label):
                self.assertEqual(Claims._result(screen(label)), expected)
        self.assertEqual(Claims._result(screen("網路異常", "已使用過同類型兌換碼")), "net")

    def test_same_type_counts_once_and_does_not_block_next_code(self):
        body = Mock()
        body.layout = SimpleNamespace(name="touch")
        chores = Mock()
        chores._mail.return_value = "領完了"
        codes = [{"code": code, "expires_at": "2099-01-01T00:00:00+00:00", "server": "global"}
                 for code in ("TEST-ONE", "TEST-TWO")]
        memo = {}
        claims = Claims(body, chores, Mock(), memo=memo, get=lambda: codes)
        claims._redeem = Mock(side_effect=(Claims._result(screen("已使用過同類型兌換碼")), "ok"))
        out = claims.codes()
        self.assertIn("試了 2 個，成功 1 個", out)
        self.assertIn("同類型已使用 1 個", out)
        self.assertEqual(memo["codes"], {"test-one": "no", "test-two": "ok"})
        chores._mail.assert_called_once_with()
        self.assertEqual(claims.codes(), "沒有新的")
        self.assertEqual(claims._redeem.call_count, 2)

    def test_network_error_is_not_marked_processed(self):
        body = Mock()
        body.layout = SimpleNamespace(name="touch")
        memo = {}
        entries = [{"code": "TEST-NET", "expires_at": "2099-01-01T00:00:00+00:00", "server": "global"}]
        claims = Claims(body, Mock(), Mock(), memo=memo, get=lambda: entries)
        claims._redeem = Mock(return_value=Claims._result(screen("網路異常")))
        self.assertIn("下次再試", claims.codes())
        self.assertEqual(memo["codes"], {})
        self.assertIn("下次再試", claims.codes())
        self.assertEqual(claims._redeem.call_count, 2)


if __name__ == "__main__":
    unittest.main()

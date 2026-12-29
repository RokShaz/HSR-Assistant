"""貨幣戰爭商店漏讀價格。畫面只用自製文字和色塊。"""
from unittest.mock import Mock

from test_market import shop
from test_video_recovery import Session, screen
from bot.layout import Desk
from bot.market import Market


class CardPrices(Session):
    def setUp(self):
        super().setUp()
        self.market = Market(self.body, ["花火", "真珠", "白露", "景元"])

    def test_missing_prices_follow_each_card_at_different_scales(self):
        for width, zoom in ((1560, 1), (1440, .9)):
            with self.subTest(width=width, zoom=zoom):
                cards = [("花火", -391, 2), ("真珠", 57, 1), ("白露", 505, 2)]
                view = screen(*[(name, width / 2 + (offset - 67) * zoom, 236 * zoom)
                                for name, offset, _ in cards], width=width)
                view.layout.zoom = zoom
                for _, offset, cost in cards:
                    view.image[round(236 * zoom), round(width / 2 + (offset + 78) * zoom)] = cost
                view.reader = Mock()
                view.reader.line.side_effect = lambda crop: (str(crop.max()), .98)
                for _ in range(2):
                    self.assertEqual([o.cost for o in self.market.offers(view)], [2, 1, 2])
                self.assertEqual(view.reader.line.call_count, 6)       # 同一幀只讀一次

    def test_existing_price_labels_need_no_extra_ocr(self):
        view = shop("景元1", ("花火", "地3"), ("真珠", "23"), ("白露", "-2"))
        view.reader = Mock()
        self.assertEqual([o.cost for o in self.market.offers(view)], [1, 3, 3, 2])
        view.reader.line.assert_not_called()

    def test_number_next_to_name_is_outside_the_price_tag(self):
        view = shop("花火", "白露", extra=(("5", 371, 236), ("2", 690, 235)))
        self.assertEqual([o.cost for o in self.market.offers(view)], [0, 2])

    def test_uncertain_price_never_beats_a_known_price(self):
        self.market.owned["花火"] = 2
        for answer in (("2", .72), ("3", .99), ("12", .99), ("", 0)):
            with self.subTest(answer=answer):
                view = shop("花火", "白露2")
                view.reader = Mock()
                view.reader.line.side_effect = [("2", .99), answer]
                self.body.tap.reset_mock()
                self.body.tap.return_value = False
                self.assertTrue(self.market.shop(view, 4))
                self.assertEqual(self.actions(), ["白露2"])

    def test_unknown_and_invalid_prices_are_not_free(self):
        for cap in (99, 0):
            with self.subTest(cap=cap):
                self.market.cap = cap
                self.body.look.return_value = view = shop("花火", "白露9")
                self.assertFalse(self.market.shop(view, 4))
                self.body.tap.assert_not_called()

    def test_price_disappearing_does_not_count_as_purchase_or_retry(self):
        self.body.look.return_value = after = shop("景元", "白露")
        self.assertTrue(self.market.shop(shop("景元1", "白露"), 4))
        self.assertEqual(self.market.bought, 0)
        self.assertFalse(self.market.shop(after, 4))
        self.assertEqual(self.actions(), ["景元1"])

    def test_no_fixed_price_lookup_for_other_rows_or_layouts(self):
        desk = shop("花火", "白露")
        desk.layout = Desk(1560)
        for view in (desk, screen(("花火", 322, 486), ("白露", 546, 486)),
                     screen(("花火", 423, 236), ("白露", 647, 236))):
            view.reader = Mock()
            view.reader.line.return_value = ("1", .99)
            self.assertEqual([o.cost for o in self.market.offers(view)], [0, 0])
            view.reader.line.assert_not_called()

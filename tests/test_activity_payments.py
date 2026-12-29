"""活動可以使用局內資源，付款與儲值一律不可代按。"""
from types import SimpleNamespace
from unittest.mock import Mock

from test_deployment_handoff import armory
from test_video_recovery import Session, screen
from bot.body import PlayerDecision, Stuck
from bot.market import Market
from bot.deployment import Deployment
from bot.respond import shelf


class PaymentGuard(Session):
    def setUp(self):
        super().setUp()
        self.respond.event = self.respond.market = True
        self.market = Market(self.body, [])

    def test_escape_never_confirms_unrelated_or_costly_dialog(self):
        # 暫停選單的離開鍵有效，不代表下一幀的「確認」屬於離開。
        menu = screen(("離開挑戰", 1080, 400))
        for text in ("是否消耗30活動幣？", "消耗光錐「於夜色中」，是否繼續？",
                     "使用者協議", "其他未辨識確認", "付款 NT$ 170",
                     "是否離開？需要消耗30活動幣"):
            with self.subTest(text=text):
                self.body.tap.reset_mock()
                self.play.respond.home = Mock()
                self.body.look.side_effect = [screen(), menu,
                    screen((text, 780, 330), ("取消", 600, 549), ("確認", 950, 549))]
                with self.assertRaises(PlayerDecision):
                    self.play._escape()
                self.assertEqual(self.actions(), ["pause", "離開挑戰"])
                self.play.respond.home.assert_not_called()

    def test_escape_stops_before_pause_or_door_on_resource_prompt(self):
        danger = screen(("是否消耗30活動幣？", 780, 330), ("離開挑戰", 1080, 400), ("確認", 950, 549))
        for first in (True, False):
            with self.subTest(first=first):
                self.body.tap.reset_mock()
                self.play.respond.home = Mock()
                self.body.look.side_effect = [danger, danger, danger] if first else [screen(), danger, danger]
                with self.assertRaises(PlayerDecision):
                    self.play._escape()
                self.assertEqual(self.actions(), [] if first else ["pause"])
                self.play.respond.home.assert_not_called()

    def test_escape_can_confirm_explicit_leave_and_continue(self):
        self.play.respond.home = Mock()
        self.body.look.side_effect = [screen(), screen(("離開挑戰", 1080, 400)),
            screen(("是否離開？進度會保留", 780, 330), ("取消", 600, 549), ("確認", 950, 549))]
        self.play._escape()
        self.assertEqual(self.actions(), ["pause", "離開挑戰", "確認"])
        self.play.respond.home.assert_called_once_with(40)

    def test_escape_unknown_menu_dialog_or_interrupted_door_stops(self):
        self.play.respond.home = Mock()
        menu = screen(("離開挑戰", 1080, 400))
        for middle, tap_result in (
            (screen(("其他未辨識確認", 780, 330), ("確認", 950, 549)), [True]),
            (menu, [True, False]),
        ):
            with self.subTest(middle=middle.joined()):
                self.body.tap.reset_mock()
                self.body.tap.side_effect = tap_result
                self.body.look.side_effect = [screen(), middle]
                with self.assertRaises(PlayerDecision):
                    self.play._escape()
                self.assertEqual(self.actions(), ["pause"] if len(tap_result) == 1 else ["pause", "離開挑戰"])
                self.play.respond.home.assert_not_called()

    def test_escape_direct_leave_without_popup(self):
        self.play.respond.home = Mock()
        self.body.look.side_effect = [screen(), screen(("離開挑戰", 1080, 400)), screen()]
        self.play._escape()
        self.assertEqual(self.actions(), ["pause", "離開挑戰"])
        self.play.respond.home.assert_called_once_with(40)

    def test_price_with_cancel_never_confirms(self):
        for cost in ("付款金額 TWD 170", "付款 ¥30", "支付 ＄4.99", "USD 4.99", "￥30",
                     "新臺幣 170", "170 港幣", "前往充值", "NT$490", "Google Play 付款"):
            with self.subTest(cost=cost):
                self.body.tap.reset_mock()
                view = screen((cost, 780, 330), ("取消", 600, 470), ("確認", 950, 470))
                self.assertEqual(self.respond.step(view), "refuse")
                self.assertEqual(self.actions(), ["取消"])

    @staticmethod
    def battle_number(text="£1", fighting=True):
        view = screen((text, 900, 300), ("58.3萬", 860, 260), ("我方行動中", 1300, 650))
        view.fighting = fighting
        return view

    def test_damage_number_with_visible_battle_controls_is_not_payment(self):
        for text in ("£1", "71$r", "$5345"):
            with self.subTest(text=text):
                self.assertEqual(self.respond.step(self.battle_number(text)), "fight")
        self.body.tap.assert_not_called()

    def test_skill_damage_number_is_rechecked_but_stable_payment_stops(self):
        self.assertEqual(self.respond.step(self.battle_number("1/1")), "fight")
        self.assertEqual(self.respond.step(self.battle_number("£1", fighting=False)), "loading")
        self.assertEqual(self.respond.step(self.battle_number("1/1")), "fight")
        page = screen(("重逢簽到禮包", 780, 200), ("NT$ 170", 780, 330))
        self.assertEqual([self.respond.step(page) for _ in range(3)], ["loading"] * 3)
        with self.assertRaises(PlayerDecision):
            self.respond.step(page)
        self.body.tap.assert_not_called()

    def test_split_price_precedes_special_page_and_confirm(self):
        page = screen(("投資環境", 780, 60), ("TWD", 700, 312), ("170", 800, 312), ("確認", 950, 645))
        with self.assertRaises(PlayerDecision):
            self.respond.step(page)
        with self.assertRaises(PlayerDecision):
            self.body.confirm(page)
        with self.assertRaises(PlayerDecision):
            self.market.choose(page)
        with self.assertRaises(PlayerDecision):
            Deployment(self.body, self.market).step(page)
        self.body.tap.assert_not_called()

    def test_tutorial_and_ai_cannot_click_through_cash_page(self):
        view = screen(("NT$ 490", 400, 200), ("立即支付", 980, 590))
        view.coach = SimpleNamespace(box=(850, 530, 1100, 635), spot=(980, 590), talk=False)
        self.assertFalse(self.respond.coach(view))
        self.assertTrue(self.play.agent.costly(view, 980, 590))
        self.assertTrue(self.play.agent.costly(view, 900, 550))
        self.body.tap.assert_not_called()

    def test_choose_rechecks_after_selecting(self):
        page = screen(("投資環境", 780, 60), ("確認", 780, 656))
        for after, error in (
            (screen(("前往儲值", 780, 310), ("確認", 780, 656)), PlayerDecision),
            (screen(("投資環境", 780, 60), ("￥30", 760, 310), ("確認", 780, 656)), PlayerDecision),
            (screen(("投資環境", 780, 60), ("同意", 780, 656)), PlayerDecision),
            (screen(("投資環境", 780, 60), ("確認", 930, 656)), Stuck),
            (screen(("補給階段", 780, 60), ("確認", 780, 656)), None),
            (screen(), Stuck),
        ):
            with self.subTest(after=after.joined()):
                self.body.tap.reset_mock()
                self.body.look.return_value = after
                self.market.fresh()
                if error:
                    with self.assertRaises(error):
                        self.market.choose(page)
                else:
                    self.assertTrue(self.market.choose(page))
                self.assertEqual(self.actions(), [(780, 356)])

    def test_hero_tutorial_cannot_tap_top_up(self):
        view = screen(("選擇一個角色獲得主角光環", 780, 60), ("儲值", 377, 552))
        view.coach = SimpleNamespace(spot=(377, 552), talk=False)
        self.body.look.return_value = view
        self.assertFalse(self.market.hero(lambda v: True))
        self.body.tap.assert_not_called()
        self.body.drag.assert_not_called()

    def test_local_coins_are_not_cash(self):
        page = screen(("投資環境", 780, 60), ("消耗金幣時返還", 780, 350), ("確認", 780, 656))
        self.body.look.return_value = page
        self.assertEqual(self.respond.step(page), "deployment")
        self.assertTrue(self.market.choose(page))
        self.assertEqual(self.actions(), [(780, 356), "確認"])

    def test_partial_team_dialog_must_not_confirm_a_second_prompt(self):
        for text, yes in (("是否消耗160星瓊", "確認"), ("使用者協議", "同意"),
                          ("需消耗30活動代幣", "確認"), ("付款 NT$ 170", "確認"), ("", "同意")):
            with self.subTest(text=text, yes=yes):
                self.body.tap.reset_mock()
                page = screen(("可出戰角色人數未達上限，是否確認出戰？", 780, 300),
                              (text, 780, 356), ("取消", 600, 549), (yes, 960, 549))
                self.body.until = lambda test, seconds: test(page)
                with self.assertRaises(PlayerDecision):
                    Deployment(self.body, self.market)._short("出戰", "缺人")
                self.assertEqual(self.actions(), ["出戰"])

    def test_paid_armory_and_premium_cost_covering_card(self):
        for page in (armory(prompt="消耗10代幣，請選擇1個"),
                     armory(prompt="請選擇一個，需支付費用"),
                     screen(("投資環境", 780, 66), ("是否消耗160星瓊", 780, 310), ("確認", 780, 656))):
            with self.subTest(page=page.joined()):
                self.body.look.return_value = page
                with self.assertRaises(PlayerDecision):
                    self.market.choose(page)
                self.body.tap.assert_not_called()

    def test_payment_with_close_or_dialogue_marker_cannot_fall_back_to_page_taps(self):
        for more in (True, False):
            with self.subTest(more=more):
                page = screen(("支付方式", 780, 300), ("立即支付", 990, 630))
                page.more, page.close = more, (1500, 40)
                with self.assertRaises(PlayerDecision):
                    self.respond.step(page)
                self.body.tap.assert_not_called()

    def test_home_can_only_close_a_mail_or_return_page_mentioning_top_up(self):
        self.respond.event = False
        for title in ("信箱", "郵箱", "循星歸程"):
            with self.subTest(title=title):
                page = screen((title, 180, 26), ("感謝您在儲值中心的支持", 736, 330), ("領取", 930, 552))
                page.close = (1448, 38)
                world = screen()
                world.map = object()
                self.body.back = Mock()
                self.body.look.side_effect = [page, world]
                self.assertIs(self.respond.home(), world)
                self.body.back.assert_called_once_with(page)
                self.body.tap.assert_not_called()
                with self.assertRaises(PlayerDecision):
                    self.respond.step(page)

    def test_home_cannot_close_a_payment_or_terms_prompt_over_a_mailbox(self):
        self.respond.event = False
        for label in ("NT$ 170", "使用者協議", "是否充值", "付款方式"):
            with self.subTest(label=label):
                page = screen(("信箱", 180, 26), (label, 740, 330), ("確認", 930, 552))
                page.close = (1448, 38)
                self.body.back = Mock()
                self.body.look.side_effect = [page]
                with self.assertRaises(PlayerDecision):
                    self.respond.home()
                self.body.back.assert_not_called()
                self.body.tap.assert_not_called()

    def test_home_may_close_the_shelf_in_the_activity_hub(self):
        """活動頁裡賣禮包的那一頁沒有在問你：關得掉。有「確認」、或在問要不要付款就不動。"""
        for event in (False, True):
            self.respond.event = event
            page = screen(("旅情事記", 180, 26), ("重逢簽到禮包", 300, 300), ("NT$ 170", 900, 560))
            page.close = (1448, 38)
            world = screen()
            world.map = object()
            self.body.back = Mock()
            self.body.look.side_effect = [page, world]
            self.assertIs(self.respond.home(), world)
            self.body.back.assert_called_once_with(page)
        for more in (("確認", 930, 552), ("是否立即付款？", 780, 330), ("請問您願意付款嗎？", 780, 330), ("Google Play 付款", 780, 330),
                     ("支付方式", 780, 330), ("是否消耗活動幣", 780, 330), ("是否同意？", 780, 330), ("使用160星瓊", 780, 330),
                     ("使用1燃料", 780, 330), ("購買禮包", 780, 330), ("要花160星瓊嗎？", 780, 330), ("卸下光錐", 780, 330),
                     ("銷毀遺器", 780, 330), ("分解遺器", 780, 330), ("棄置道具", 780, 330), ("疊影", 780, 330)):
            with self.subTest(more=more[0]):
                page = screen(("旅情事記", 180, 26), ("重逢簽到禮包", 300, 300), ("NT$ 170", 900, 560), more)
                page.close = (1448, 38)
                self.assertFalse(shelf(page))
                self.body.back = Mock()
                self.body.look.side_effect = [page]
                with self.assertRaises(PlayerDecision):
                    self.respond.home()
                self.body.back.assert_not_called()
        page = screen(("旅情事記", 180, 26), ("NT$ 170", 900, 560))
        self.assertFalse(shelf(page))                           # 沒有叉叉：不知道怎麼安全離開
        page.close = (1448, 38)
        self.assertTrue(shelf(page))
        page.options = [(page.texts[1], "talk")]
        self.assertFalse(shelf(page))
        self.body.tap.assert_not_called()

    def test_price_without_a_confirm_button_is_never_just_a_notice(self):
        self.respond.event = False
        for label in ("NT$ 170", "充值 ￥6", "立即儲值", "支付方式", "前往充值"):
            with self.subTest(label=label):
                page = screen(("信箱", 180, 26), (label, 736, 330))
                page.close = (1448, 38)
                self.body.back = Mock()
                self.body.look.side_effect = [page]
                with self.assertRaises(PlayerDecision):
                    self.respond.home()
                self.body.back.assert_not_called()
                self.body.tap.assert_not_called()

import unittest
from unittest.mock import Mock

from board_pieces import BOARD, MID, badge, box, phone, seat_spot, stage
from test_video_recovery import Session, screen
from bot import bench
from bot.bench import Unit
from bot.body import PlayerDecision, Stuck
from bot.deployment import Deployment, hero_choice, inside
from bot.market import Market, tips
from bot.outfit import Outfit

NAMES = ["三月七（存護）", "雲璃", "白露", "托帕&帳帳", "鏡流", "景元", "刻律德菈", "知更鳥", "流螢", "大黑塔", "娜塔莎"]

THREE = {("前", 0): (1, 1), ("前", 1): (2, 1), ("後", 0): (3, 1)}
FIRST = stage(bench={0: (1, 1, "都", 2), 1: (2, 1, "都", 0), 2: (3, 1, "都", 2)})      # 上場以前在候補席看到的，只有 2 號不是攻略裡的


class Reading(unittest.TestCase):
    def test_bench_tells_people_boxes_and_empty_slots_apart(self):
        row = bench.bench(stage(bench={0: (1, 1, "都", 2), 1: (2, 2, "後", 1), 2: (3, 3, "前", 0), 4: "箱"}))
        self.assertEqual([(u.front, u.back, u.stars, u.mark) for u in row[:3]], [(True, True, 1, 2), (False, True, 2, 1), (True, False, 3, 0)])
        self.assertEqual(row[3:], [None, "箱", None, None, None, None])

    def test_seats_show_who_stands_where(self):
        view = stage({("前", 1): (1, 2), ("後", 5): (2, 1, 2)})
        seats = bench.seats(view)
        self.assertEqual([(s.side, s.unit.stars) for s in seats if s.unit], [("前", 2), ("後", 1)])
        self.assertEqual([bench.worn(view, s) for s in seats if s.unit], [0, 2])
        self.assertEqual(sum(s.unit is None for s in seats), 8)

    def test_the_same_person_is_recognised_on_both_sides(self):
        view = stage({("前", 0): (7, 2)}, {0: (7, 1, "都", 0), 1: (8, 1, "都", 0)})
        seat, row = bench.seats(view)[0], bench.bench(view)
        self.assertGreater(bench.alike(row[0].face, seat.unit.face), bench.SAME)
        self.assertLess(bench.alike(row[1].face, seat.unit.face), bench.SAME)

    def test_a_blue_portrait_is_not_a_mark(self):
        view = stage()
        box(view, 345, 559, 40, (60, 120, 235))
        self.assertEqual(bench.mark(view, 345, 559), 0)
        box(view, 345, 559, 40, (16, 18, 30))                 # 全暗的背景也不是
        self.assertEqual(bench.mark(view, 345, 559), 0)
        for sign in (1, 2):
            badge(view, 345, 559, sign)
            self.assertEqual(bench.mark(view, 345, 559), sign)

    def test_equipment_grid(self):
        self.assertEqual([(round(i.spot[0]), i.spot[1], i.grand) for i in bench.items(stage(goods=(0, 1, 0, 0, 1)))],
                         [(1434, 209, False), (1368, 209, True), (1302, 209, False), (1236, 209, False), (1434, 273, True)])
        self.assertEqual(bench.items(stage()), [])


class Choosing(unittest.TestCase):
    def look(self, people=(), row=(), **k):
        view = stage(people, row, **k)
        return bench.bench(view), bench.seats(view)

    def test_marked_people_go_first_and_stand_where_they_can(self):
        row, seats = self.look({("前", 0): (1, 1)}, {0: (2, 2, "都", 0), 3: (3, 1, "後", 2), 4: (4, 3, "前", 1)})
        self.assertEqual((bench.pick(row, seats)[0], bench.pick(row, seats)[2]), (3, seat_spot("後", 0)))
        self.assertEqual((bench.pick(row, seats, {3})[0], bench.pick(row, seats, {3})[2]), (4, seat_spot("前", 1)))
        self.assertEqual(bench.pick(row, seats, {3, 4})[0], 0)
        self.assertIsNone(bench.pick(row, seats, {0, 3, 4}))

    def test_someone_already_on_the_board_comes_last(self):
        row, seats = self.look({("前", 0): (5, 1)}, {0: (5, 1, "都", 0), 1: (6, 1, "都", 0)})
        self.assertEqual(bench.pick(row, seats)[0], 1)

    def test_no_room_in_the_only_row_they_can_stand_in(self):
        row, seats = self.look({("前", i): (10 + i, 1) for i in range(4)}, {0: (2, 1, "前", 2)})
        self.assertIsNone(bench.pick(row, seats))

    def test_sells_only_the_useless(self):
        people = {("前", 0): (1, 1)}
        row, seats = self.look(people, {0: (1, 1, "都", 0), 1: (2, 2, "都", 0), 2: (3, 1, "都", 1), 3: (4, 1, "都", 0), 4: (4, 1, "都", 0), 5: (5, 1, "都", 0)})
        self.assertEqual(bench.extra(row, seats), 5)          # 場上有的、兩顆星的、有記號的、成對的都留著
        self.assertEqual(bench.extra(row, seats, True), 5)
        row[5] = None
        self.assertIsNone(bench.extra(row, seats))
        self.assertEqual(bench.extra(row, seats, True), 3)    # 照攻略買人以後，沒有記號的成對也可以賣
        row, seats = self.look(people, {0: (1, 1, "都", 0), 2: (3, 1, "都", 2)})
        self.assertIsNone(bench.extra(row, seats))

    def test_swaps_only_for_a_clear_gain_over_someone_it_knows(self):
        people = {("前", 0): (1, 1), ("前", 1): (2, 1), ("後", 0): (3, 1)}
        row, seats = self.look(people, {0: (4, 1, "前", 2)})
        first = bench.bench(stage(bench={0: (1, 1, "都", 2), 1: (2, 1, "都", 0), 2: (3, 1, "後", 0)}))
        known = [(u.face, u.mark) for u in first if u]
        index, _, seat = bench.better(row, seats, known)
        self.assertEqual((index, seat.side, seat.spot), (0, "前", seat_spot("前", 1)))     # 換掉沒有記號的，不換攻略裡的；只能站前台就不去後台
        self.assertIsNone(bench.better(row, seats, []))                                  # 場上的人是誰都不知道就不換
        row, seats = self.look(people, {0: (4, 1, "前", 0)})
        self.assertIsNone(bench.better(row, seats, known))


class Signs(Session):
    """商店卡片上的記號和外框。"""
    def shop(self, signs):
        view = screen(("備戰階段", 431, 21), ("收起", 1333, 655))
        view.image[:] = BOARD
        for k, (name, price, sign, rim) in enumerate(signs):
            x = MID + (-391, -167, 57, 281, 505)[k]
            view.image[31:260, x - 99:x + 99] = {0: (74, 70, 110), 1: (162, 162, 165), 2: (190, 130, 80)}[rim]
            view.image[37:254, x - 92:x + 92] = (90, 88, 120)
            badge(view, x - 75, 60, sign)
            view.texts += screen((name, x - 67, 236), (str(price), x + 78, 236)).texts
        return view

    def test_reads_marks_and_rims(self):
        market = Market(self.body, NAMES)
        offers = market.offers(self.shop((("雲璃", 2, 0, 0), ("白露", 2, 1, 1), ("刻律德菈", 1, 2, 0), ("鏡流", 3, 2, 2), ("景元", 1, 0, 1))))
        self.assertEqual([(o.mark, o.tie) for o in offers], [(0, 0), (1, 1), (2, 0), (2, 2), (0, 1)])

    def test_star_up_then_owned_then_marked_then_nothing_when_the_team_is_full(self):
        market = Market(self.body, NAMES)
        market.crowd = 9
        view = self.shop((("雲璃", 2, 0, 0), ("白露", 2, 1, 0), ("刻律德菈", 1, 2, 0), ("鏡流", 3, 0, 2), ("知更鳥", 2, 2, 1)))
        worth = {o.name: market.worth(o, 4) for o in market.offers(view)}
        self.assertEqual(sorted(worth, key=worth.get, reverse=True), ["镜流", "知更鸟", "刻律德菈", "白露", "云璃"])
        self.assertEqual(worth["云璃"], 0)

    def test_unmarked_people_only_fill_empty_places_once_the_guide_is_on(self):
        market = Market(self.body, NAMES)
        self.body.look.return_value = view = self.shop((("雲璃", 2, 0, 0), ("鏡流", 3, 2, 0)))
        market.shop(view, 4)
        self.assertTrue(market.marked)
        offer = market.offers(view)[0]
        market.crowd = 4
        self.assertEqual(market.worth(offer, 4), 0)
        market.owned["云璃"] = 2                              # 攻略裡沒有的人，不為了湊對一直買；金框（買了就升星）才買
        self.assertEqual((market.worth(offer, 4), market.worth(offer._replace(tie=2), 4)), (0, 302))
        market.crowd = 3
        self.assertGreater(market.worth(offer, 4), 0)


def guide(*buttons, toast=None):
    labels = [("貨幣戰爭", 183, 23), ("攻略", 172, 47), ("推薦攻略", 201, 139), ("熱門攻略", 413, 139)]
    for k, word in enumerate(buttons):
        labels += [("【6連擊3奇獸花園】我的天哪", 333, 199 + 190 * k), ("儲存陣容", 1242, 297 + 190 * k), (word, 1382, 297 + 190 * k)]
    return phone(screen(*labels, *([(toast, 780, 82)] if toast else [])))


class Guide(Session):
    def setUp(self):
        super().setUp()
        self.respond.event = self.respond.market = True
        self.market = Market(phone(self.body), NAMES)
        self.deploy = Deployment(self.body, self.market)
        self.body.until = lambda test, seconds, every=.35: test(self.body.look())

    def test_opens_the_guide_once_at_the_start_of_a_match(self):
        self.body.look.return_value = guide("套用攻略")
        self.deploy.step(stage(count=0, limit=3))
        (x, y), = self.actions()
        self.assertEqual((round(x), y), (1238, 36))
        self.body.tap.reset_mock()
        self.deploy.shopped = True
        self.deploy.step(stage(THREE))
        self.assertEqual(self.actions(), ["出戰"])

    def test_guide_entry_never_taps_faded_or_unknown_board(self):
        for flag in ("dark", "dim", "more", "fighting"):
            with self.subTest(flag=flag):
                self.market.again()
                self.body.tap.reset_mock()
                page = stage(count=0, limit=3)
                setattr(page, flag, True)
                self.assertTrue(self.deploy.step(page))
                self.body.tap.assert_not_called()
                self.assertFalse(self.market.advised)

    def test_match_notice_precedes_background_board_and_guide(self):
        page = stage(count=0, limit=3, labels=(("本局奇遇", 780, 240),
                                              ("點選空白處繼續", 780, 590)))
        page.texts = [t for t in page.texts if t.text != "0/3"]
        self.assertTrue(self.deploy.step(page))
        self.assertEqual(self.actions(), ["點選空白處繼續"])
        self.assertTrue(self.body.tap.call_args.kwargs.get("strict"))
        self.assertFalse(self.market.advised)

    def test_match_notice_during_guide_open_is_left_for_dispatch(self):
        page = stage(count=0, limit=3, labels=(("本局奇遇", 780, 240),
                                              ("點選空白處繼續", 780, 590)))
        self.body.look.return_value = page
        self.assertTrue(self.deploy.step(stage(count=0, limit=3)))
        self.assertEqual(len(self.actions()), 1)
        self.assertFalse(self.market.advised)
        self.body.tap.reset_mock()
        self.deploy.step(page)
        self.assertEqual(self.actions(), ["點選空白處繼續"])

    def test_match_notice_never_dismisses_other_choices_or_spending(self):
        for extra in (("是否消耗星瓊？", 780, 330), ("確認", 960, 490),
                      ("獲得物品", 780, 95)):
            page = stage(count=0, limit=3, labels=(("本局奇遇", 780, 240),
                                                  ("點選空白處繼續", 780, 590), extra))
            self.body.tap.reset_mock()
            with self.assertRaises(PlayerDecision):
                self.deploy.step(page)
            self.body.tap.assert_not_called()

    def test_match_notice_dismisses_four_pages_without_changing_board_retry_state(self):
        self.deploy.last, self.deploy.repeats = "出戰", 2
        for caption in ("夥伴出現了", "踏入奇遇", "補給節點", "本局說明"):
            page = stage(count=0, limit=3, labels=(("本局奇遇", 780, 240),
                                                  ("點選空白處繼續", 780, 590),
                                                  (caption, 780, 330)))
            self.assertTrue(self.deploy.step(page))
        self.assertEqual(self.actions(), ["點選空白處繼續"] * 4)
        self.assertEqual((self.deploy.last, self.deploy.repeats), ("出戰", 2))

    def test_match_notice_dismissal_is_bounded(self):
        page = stage(count=0, limit=3, labels=(("本局奇遇", 780, 240),
                                              ("點選空白處繼續", 780, 590)))
        for _ in range(12):                                   # 真畫面第一場連著四頁：三句旁白，最後才是說明本身
            self.assertTrue(self.deploy.step(page))
        # A transient unreadable frame cannot grant a fresh budget.
        self.deploy.step(screen())
        with self.assertRaises(Stuck):
            self.deploy.step(page)
        self.assertEqual(self.actions(), ["點選空白處繼續"] * 12)

    def test_what_the_partner_says_is_not_a_question_for_the_player(self):
        """奇遇夥伴的對話框常有問號，畫面上還是只有「點選空白處繼續」可以按。"""
        page = stage(count=0, limit=3, labels=(("本局奇遇", 660, 314), ("繃帶貓把所有補給階段【角色獎勵】替換為【武裝箱】。", 860, 352),
                                              ("準備好了嗎？", 680, 225), ("點選空白處繼續", 780, 498)))
        self.assertTrue(self.deploy.step(page))
        self.assertEqual(self.actions(), ["點選空白處繼續"])

    def test_partial_notice_does_not_tap_background_or_hide_payment(self):
        page = stage(count=0, limit=3, labels=(("本局奇遇", 780, 240),
                                              ("點選空白處繼續", 780, 590)))
        self.deploy.step(page)
        for rest in (("本局奇遇", 780, 240), ("點選空白處繼續", 780, 590)):
            partial = stage(THREE, labels=(rest,))
            self.assertTrue(self.deploy.step(partial))
        self.assertEqual(self.actions(), ["點選空白處繼續"])
        late = stage(THREE, labels=(("點選空白處繼續", 780, 590), ("是否消耗星瓊？", 780, 330)))
        with self.assertRaises(PlayerDecision):
            self.deploy.step(late)
        self.assertEqual(self.actions(), ["點選空白處繼續"])

    def test_match_notice_budget_resets_after_verified_board(self):
        page = stage(count=0, limit=3, labels=(("本局奇遇", 780, 240),
                                              ("點選空白處繼續", 780, 590)))
        for _ in range(12):
            self.deploy.step(page)
        self.market.advised = self.deploy.shopped = True
        self.deploy.step(stage(THREE))
        self.assertTrue(self.deploy.step(page))
        self.assertEqual(self.actions(), ["點選空白處繼續"] * 12 +
                         ["出戰", "點選空白處繼續"])

    def test_match_notice_allows_only_side_dialogue_question(self):
        page = stage(count=0, limit=3, labels=(("本局奇遇", 780, 240),
                                              ("點選空白處繼續", 780, 590),
                                              ("準備好了嗎？", 240, 330)))
        self.assertTrue(self.deploy.step(page))
        self.assertEqual(self.actions(), ["點選空白處繼續"])
        for phrase, x in (("繼續嗎？", 780), ("是否確認？", 240),
                          ("消耗星瓊嗎？", 240), ("準備好了嗎？", 1200)):
            with self.subTest(phrase=phrase, x=x):
                self.body.tap.reset_mock()
                page = stage(count=0, limit=3, labels=(("本局奇遇", 780, 240),
                                                      ("點選空白處繼續", 780, 590),
                                                      (phrase, x, 330)))
                with self.assertRaises(PlayerDecision):
                    self.deploy.step(page)
                self.body.tap.assert_not_called()

    def test_match_notice_accepts_partner_dialogue_in_reviewed_region(self):
        # Claude 的真畫面複查回報中心約 (676, 224)，這裡只用合成文字。
        for phrase in ("準備好了嗎？", "你認識我嗎？", "我們又見面了？"):
            with self.subTest(phrase=phrase):
                self.body.tap.reset_mock()
                page = stage(count=0, limit=3, labels=(("本局奇遇", 780, 160),
                                                      ("點選空白處繼續", 780, 590),
                                                      (phrase, 676, 224)))
                self.assertTrue(self.deploy.step(page))
                self.assertEqual(self.actions(), ["點選空白處繼續"])
                self.assertTrue(self.body.tap.call_args.kwargs.get("strict"))

    def test_match_notice_partner_region_does_not_authorize_other_questions(self):
        for extras in (
            (("是否確認？", 676, 224),),
            (("是否消耗星瓊？", 676, 224),),
            (("要付款嗎？", 676, 224),),
            (("確認", 676, 224),),
            (("取消", 950, 490),),
            (("獲得物品", 780, 95),),
            (("你認識我嗎？", 676, 224), ("繼續嗎？", 780, 330)),
            (("你認識我嗎？", 676, 224), ("點選空白處繼續", 900, 600)),
            (("你認識我嗎？", 676, 280),),
            (("你認識我嗎？", 1000, 224),),
        ):
            with self.subTest(extras=extras):
                self.body.tap.reset_mock()
                page = stage(count=0, limit=3, labels=(("本局奇遇", 780, 160),
                                                      ("點選空白處繼續", 780, 590), *extras))
                with self.assertRaises(PlayerDecision):
                    self.deploy.step(page)
                self.body.tap.assert_not_called()

    def test_guide_entry_unknown_receipt_requires_player(self):
        page = stage(count=0, limit=3)
        page.texts += screen(("獲得物品", 780, 95)).texts
        with self.assertRaises(PlayerDecision):
            self.deploy.step(page)
        self.body.tap.assert_not_called()
        self.assertFalse(self.market.advised)

    def test_guide_entry_late_receipt_requires_player(self):
        page = guide("套用攻略")
        page.texts += screen(("獲得物品", 780, 95)).texts
        self.body.look.return_value = page
        with self.assertRaises(PlayerDecision):
            self.deploy.step(stage(count=0, limit=3))
        self.assertEqual(len(self.actions()), 1)
        self.assertFalse(self.market.advised)

    def test_guide_entry_needs_complete_fresh_page_or_same_board(self):
        for after in (guide(), screen(("旅情事記", 180, 30)), guide("套用攻略")):
            with self.subTest(after=after.texts):
                self.market.again()
                self.body.tap.reset_mock()
                if any(t.text == "套用攻略" for t in after.texts):
                    after.dim = True
                self.body.look.return_value = after
                self.assertTrue(self.deploy.step(stage(count=0, limit=3)))
                self.assertEqual(len(self.actions()), 1)
                self.assertFalse(self.market.advised)

    def test_guide_entry_missing_shop_label_can_skip_optional_guide(self):
        page = stage(count=0, limit=3)
        page.texts = [t for t in page.texts if t.text != "商店"]
        for _ in range(11):
            self.market.open_tips(page)
            self.assertFalse(self.market.advised)
        self.market.open_tips(page)
        self.assertTrue(self.market.advised)
        self.body.tap.assert_not_called()

    def test_guide_entry_never_skips_from_an_unrecognized_or_dim_board(self):
        for page in (screen(("旅情事記", 180, 30)), stage(count=0, limit=3)):
            self.market.again()
            page.dim = True
            for _ in range(11):
                self.market.open_tips(page)
            with self.assertRaises(Stuck):
                self.market.open_tips(page)
            self.assertFalse(self.market.advised)
        self.body.tap.assert_not_called()

    def test_guide_page_that_never_gets_clear_is_left_without_applying(self):
        page = guide()                                        # 只有標題，沒有「套用攻略」
        self.body.look.return_value = stage(THREE)
        for _ in range(11):
            self.assertTrue(self.market.advise(page))
        self.body.tap.assert_not_called()
        self.assertTrue(self.market.advise(page))
        (x, y), = self.actions()
        self.assertEqual((round(x), y), (1447, 37))
        self.assertEqual(self.market.applied, 0)

    def test_guide_entry_covered_by_the_opening_note_goes_back_to_the_board(self):

        note = stage(count=0, limit=3)
        note.texts = [t for t in note.texts if t.text not in ("0/3", "場上區域")] + screen(
            ("本局奇遇", 659, 315), ("繃帶貓把所有補給階段【角色獎勵】替換為【武裝箱】", 853, 351), ("點選空自處繼續", 780, 498)).texts
        self.body.look.return_value = note
        self.assertTrue(self.deploy.step(stage(count=0, limit=3)))
        self.assertFalse(self.market.advised)
        self.body.tap.reset_mock()
        for _ in range(12):
            self.assertTrue(self.deploy.step(note))
        self.assertEqual(self.actions(), ["點選空自處繼續"] * 12)
        with self.assertRaisesRegex(Stuck, "一直未結束"):
            self.deploy.step(note)

    def test_guide_entry_unsent_retries_on_fresh_board(self):
        self.body.tap.side_effect = [False, True]
        self.body.look.return_value = guide("套用攻略")
        self.deploy.step(stage(count=0, limit=3))
        self.body.look.assert_not_called()
        self.assertFalse(self.market.advised)
        self.deploy.step(stage(count=0, limit=3))
        self.assertTrue(self.market.advised)
        self.assertEqual(len(self.actions()), 2)
        self.assertTrue(all(c.kwargs.get("strict") for c in self.body.tap.call_args_list))

    def test_guide_entry_failed_twice_only_skips_when_still_on_board(self):
        self.body.look.return_value = stage(count=0, limit=3)
        for _ in range(2):
            self.deploy.step(stage(count=0, limit=3))
            self.assertFalse(self.market.advised)
        self.deploy.step(stage(count=0, limit=3))
        self.assertTrue(self.market.advised)
        self.assertEqual(len(self.actions()), 2)

    def test_applies_the_first_one_then_goes_back(self):
        page, done = guide("套用攻略", "套用攻略"), guide("取消套用", "套用攻略", toast="已開始對阿格萊雅主角光環的追蹤")
        self.assertEqual(self.respond.step(page), "deployment")
        self.body.look.return_value = done
        self.deploy.step(page)
        self.assertEqual([(b.text, b.y) for b in (c.args[0] for c in self.body.tap.call_args_list)], [("套用攻略", 297)])
        self.body.tap.reset_mock()
        self.assertFalse(hero_choice(done))                   # 最上面跳出來的那句話不是選主角的頁面
        self.assertEqual(self.respond.step(done), "deployment")
        self.body.look.return_value = stage(THREE)
        self.deploy.step(done)                                # 已經套用：只按返回，不會按「取消套用」，也不會去套用第二個
        (x, y), = self.actions()
        self.assertEqual((round(x), y), (1447, 37))

    def test_only_known_recommendation_ocr_aliases_are_accepted(self):
        for label in ("推万攻略", "推蘭攻略", "推薦攻略"):
            page = guide("套用攻略")
            page.texts[2:3] = screen((label, 201, 139)).texts
            with self.subTest(label=label):
                self.assertTrue(self.market._guide_ready(page))
        for label in ("推廣攻略", "推万戰術", "熱門攻略"):
            page = guide("套用攻略")
            page.texts[2:3] = screen((label, 201, 139)).texts
            self.assertFalse(self.market._guide_ready(page))
        page = guide("套用攻略")
        page.texts[2:3] = screen(("推万攻略", 201, 139)).texts
        page.texts += screen(("確認", 780, 490)).texts
        with self.assertRaises(PlayerDecision):
            self.market._guide_ready(page)

    def test_a_dead_button_does_not_keep_us_on_the_page(self):
        page = guide("套用攻略")
        self.body.look.return_value = page
        for _ in range(2):
            self.deploy.step(page)
        self.body.look.return_value = stage(THREE)
        self.deploy.step(page)
        self.assertEqual([getattr(a, "text", a) for a in self.actions()][:2], ["套用攻略"] * 2)
        self.assertEqual(round(self.actions()[2][0]), 1447)

    def test_guide_faded_frames_wait_without_apply_or_return(self):
        for word in ("套用攻略", "取消套用"):
            for flag in ("dark", "dim"):
                with self.subTest(word=word, flag=flag):
                    self.market.again()
                    self.body.tap.reset_mock()
                    page = guide(word)
                    setattr(page, flag, True)
                    self.body.look.return_value = stage(THREE)
                    self.assertTrue(self.market.advise(page))
                    self.body.tap.assert_not_called()
                    self.assertEqual(self.market.applied, 0)

    def test_guide_foreign_modal_precedes_all_controls(self):
        for label in ("NT$330", "是否消耗160星瓊？", "使用者協議", "確認", "取消",
                      "獲得物品", "請選擇獎勵"):
            with self.subTest(label=label):
                self.market.again()
                self.body.tap.reset_mock()
                page = guide("套用攻略")
                page.texts += screen((label, 780, 95 if label in ("獲得物品", "請選擇獎勵") else 495)).texts
                self.body.look.return_value = stage(THREE)
                with self.assertRaises(PlayerDecision):
                    self.market.advise(page)
                self.body.tap.assert_not_called()

    def test_guide_no_background_controls_until_title_and_button_agree(self):
        for page in (guide(), screen(("套用攻略", 1382, 297)),):
            with self.subTest(page=page.texts):
                self.market.again()
                self.body.tap.reset_mock()
                self.body.look.return_value = stage(THREE)
                self.assertTrue(self.market.advise(page))
                self.body.tap.assert_not_called()

    def test_guide_late_receipt_with_applied_text_cannot_report_success(self):
        page, done = guide("套用攻略"), guide("取消套用")
        done.texts += screen(("獲得物品", 780, 95)).texts
        self.body.look.return_value = done
        with self.assertRaises(PlayerDecision):
            self.market.advise(page)
        self.assertEqual(self.actions(), ["套用攻略"])

    def test_guide_return_requires_clear_board_not_wrong_page(self):
        for after in (screen(("旅情事記", 180, 30)), stage(THREE)):
            after.dim = any(t.text == "備戰階段" for t in after.texts)
            with self.subTest(after=after.texts):
                self.market.again()
                self.body.tap.reset_mock()
                self.body.look.return_value = after
                for _ in range(2):                             # 沒有確認回到棋盤：外層重新看，最多再按一次，第三次才停
                    self.assertTrue(self.market.advise(guide("取消套用")))
                with self.assertRaises(Stuck):
                    self.market.advise(guide("取消套用"))
                self.assertEqual(len(self.actions()), 2)

    def test_guide_return_can_retry_once_only_from_clear_guide(self):
        page = guide("取消套用")
        self.body.look.return_value = page
        self.assertTrue(self.market.advise(page))
        self.assertEqual(len(self.actions()), 1)
        self.assertEqual(self.market.tips_returns, 1)
        # A late indicator reads like an unapplied guide; retry return, never reapply.
        self.body.look.return_value = stage(THREE)
        self.assertTrue(self.market.advise(guide("套用攻略")))
        self.assertEqual(len(self.actions()), 2)
        self.assertTrue(all(isinstance(a, tuple) for a in self.actions()))
        self.assertEqual(self.market.tips_returns, 0)

    def test_guide_return_retry_stays_bounded(self):
        page = guide("取消套用")
        self.body.look.return_value = page
        self.assertTrue(self.market.advise(page))
        self.assertTrue(self.market.advise(page))
        with self.assertRaises(Stuck):
            self.market.advise(page)
        self.assertEqual(len(self.actions()), 2)

    def test_guide_return_not_proven_by_partial_background_board(self):
        page = guide("取消套用")
        # Has enough for broad board(), but lacks count and actual action.
        partial = screen(("備戰階段", 431, 21), ("後台區域", 780, 385))
        self.body.look.return_value = partial
        self.assertTrue(self.market.advise(page))            # 沒有證據就不算回到棋盤；外層重新看，不停掉整場
        self.assertEqual((len(self.actions()), self.market.tips_returns), (1, 1))
        self.assertTrue(self.market.advise(page))
        with self.assertRaises(Stuck):                       # 攻略頁一直關不掉才停
            self.market.advise(page)

    def test_guide_return_interruption_does_not_read_or_report_exit(self):
        self.body.tap.return_value = False
        self.assertTrue(self.market.advise(guide("取消套用")))
        self.body.look.assert_not_called()
        self.assertEqual(len(self.actions()), 1)
        self.assertTrue(self.body.tap.call_args.kwargs.get("strict"))

    def test_leaving_the_match_from_the_guide_page(self):
        self.assertTrue(inside(guide("套用攻略")))
        self.assertFalse(tips(screen(("貨幣戰爭", 183, 23), ("商店", 1335, 655))))


class Tidy(Session):
    """候補席滿了賣人、場上滿了換人、穿裝備。"""
    def setUp(self):
        super().setUp()
        self.market = Market(phone(self.body), NAMES)
        self.market.advised = True
        self.deploy = Deployment(self.body, self.market)
        self.deploy.shopped = True

    def drags(self):
        return [tuple(round(v) for v in c.args[:4]) for c in self.body.drag.call_args_list]

    def test_full_bench_sells_one_and_collects_again(self):
        self.market.picks, self.market.heap = 24, 2
        row = {i: (20 + i // 2, 1, "都", 0) for i in range(8)} | {8: (40, 1, "都", 0)}
        self.deploy.step(stage(THREE, row))
        self.assertEqual(self.drags(), [(1178, 596, 1416, 610)])
        self.assertEqual((self.market.picks, self.market.heap), (0, 99))
        self.body.drag.reset_mock()
        del row[8]
        self.deploy.step(stage(THREE, row))                    # 有空位了：不再賣，出戰
        self.assertEqual((self.drags(), self.actions()), ([], ["出戰"]))

    def test_never_sells_more_than_three_in_a_round(self):
        row = {i: (20 + i, 1, "都", 0) for i in range(9)}
        for _ in range(5):
            self.deploy.step(stage(THREE, row))
        self.assertEqual(self.body.drag.call_count, 3)

    def test_swap_is_checked_and_given_up_when_the_game_refuses(self):
        self.deploy._people(FIRST, 0)
        view = stage(THREE, {3: (4, 2, "都", 2)})
        self.deploy.step(view)
        self.assertEqual(self.drags(), [(658, 596, round(seat_spot("前", 1)[0]), 266)])
        self.deploy.step(view)                                # 沒有換成：這一場不再試，直接出戰
        self.assertEqual((self.body.drag.call_count, self.deploy.fixed, self.actions()), (1, True, ["出戰"]))
        self.deploy._new_round()
        self.deploy.shopped = True
        self.deploy.step(view)
        self.assertEqual(self.body.drag.call_count, 1)

    def test_remembers_the_mark_from_when_it_could_be_seen(self):
        """套用攻略以前沒有記號；站上場以後，候補同一個人的卡片也不顯示記號。這兩種都不能當成「攻略裡沒有」。"""
        signs = lambda: [sign for _, sign in self.deploy.known]
        self.deploy._people(stage(bench={0: (1, 1, "都", 0)}), 0)
        self.deploy._people(stage(bench={0: (1, 1, "都", 2)}), 0)
        self.assertEqual(signs(), [2])
        self.deploy._people(stage({("前", 0): (1, 1)}, {0: (1, 1, "都", 0)}), 1)
        self.assertEqual(signs(), [2])
        self.deploy._people(stage({("前", 0): (5, 1)}, {0: (5, 1, "都", 0)}), 1)
        self.assertEqual(signs(), [2])                        # 沒有看過這個人的記號：當作不知道，不會被換下來

    def test_best_one_becomes_the_hero(self):
        self.deploy._people(FIRST, 0)                         # 1、3 號是攻略裡的
        view = stage({("前", 0): (2, 3, 2), ("前", 2): (1, 1), ("後", 4): (3, 2), ("後", 5): (9, 2)}, go="選擇主角")
        self.deploy.step(view)
        self.assertEqual(self.actions(), ["選擇主角"])
        self.assertEqual(self.market.order, [("前", 2), ("後", 4), ("前", 0), ("後", 5)])

    def test_swap_that_worked(self):
        self.deploy._people(FIRST, 0)
        self.deploy.step(stage(THREE, {3: (4, 2, "都", 2)}))
        self.deploy.step(stage(THREE | {("前", 1): (4, 2)}, {3: (2, 1, "都", 0)}))
        self.assertFalse(self.deploy.fixed)
        self.assertEqual((self.body.drag.call_count, self.actions()), (1, ["出戰"]))


def panel(view, name, *can, make=False):
    """點開一件簡易裝備：can 是有白框、現在就能合的那幾列。"""
    view.texts += screen((name, 1120, 117), ("可合成清單", 1157, 255), *([("合成", 806, 595)] if make else [])).texts
    view.image[92:622, 986:1328] = (16, 17, 20)
    for k in can:
        y = 308 + 67 * k
        view.image[y - 30:y + 30, 996:999] = view.image[y - 30:y + 30, 1315:1318] = 255
    return view


class Wearing(Session):
    def setUp(self):
        super().setUp()
        self.outfit = Outfit(phone(self.body))
        self.people = {("後", 0): (1, 3), ("前", 2): (2, 1), ("前", 0): (3, 2)}

    def test_combines_the_first_recipe_with_a_white_frame(self):
        board = stage(self.people, goods=(0, 0, 0))
        self.body.until = Mock(side_effect=lambda test, seconds: test(self.frames.pop(0)))
        self.frames = [panel(stage(self.people, goods=(0, 0, 0)), "裝甲", 2, 3), panel(stage(self.people, goods=(0, 0, 0)), "裝甲", 2, 3, make=True)]
        self.body.look.return_value = stage(self.people, goods=(0, 1))
        self.assertTrue(self.outfit.step(board, bench.seats(board)))
        taps = [(round(getattr(a, "x", a[0] if isinstance(a, tuple) else 0)), round(getattr(a, "y", a[1] if isinstance(a, tuple) else 0)))
                for a in (c.args[0] for c in self.body.tap.call_args_list)]
        self.assertEqual(taps, [(1434, 209), (1207, 442), (806, 595)])
        self.assertEqual(self.outfit.dull, 0)

    def test_nothing_to_combine_moves_on_and_closes_the_panel(self):
        board = stage(self.people, goods=(0, 0))
        shown = panel(stage(self.people, goods=(0, 0)), "裝甲")
        self.body.until = lambda test, seconds: test(shown)
        self.body.look.return_value = board
        seats = bench.seats(board)
        self.assertTrue(self.outfit.step(board, seats) and self.outfit.step(board, seats))
        self.assertEqual([c.args[0] for c in self.body.tap.call_args_list][::2], [(1434, 209), (1368, 209)])
        self.assertFalse(self.outfit.step(board, seats))       # 兩件都合不了，留著以後用
        self.body.drag.assert_not_called()

    def test_best_fighter_in_front_gets_it_and_a_refusal_goes_to_the_next(self):
        board = stage(self.people, goods=(1,))
        self.body.look.return_value = board                    # 格子沒有少：沒有穿上
        seats = bench.seats(board)
        while self.outfit.step(board, seats):
            self.assertLess(self.body.drag.call_count, 9)
        self.assertEqual([(round(c.args[2]), c.args[3]) for c in self.body.drag.call_args_list],
                         [(round(seat_spot(s, i)[0]), seat_spot(s, i)[1]) for s, i in (("前", 0), ("前", 2), ("後", 0))])
        self.outfit.fresh()
        self.body.look.return_value = stage(self.people | {("前", 0): (3, 2, 1)})
        self.assertTrue(self.outfit.step(board, seats))
        self.assertEqual(self.outfit.turned, 0)

    def test_people_with_three_pieces_are_skipped(self):
        board = stage({("前", 0): (3, 2, 3), ("前", 2): (2, 1, 1)}, goods=(1,))
        self.body.look.return_value = stage({("前", 0): (3, 2, 3)})
        self.outfit.step(board, bench.seats(board))
        self.assertEqual(round(self.body.drag.call_args.args[2]), round(seat_spot("前", 2)[0]))

    def test_a_round_never_goes_on_forever(self):
        board = stage(self.people, goods=(1, 1))
        self.body.look.side_effect = lambda: stage(self.people, goods=(1,))
        n = 0
        while self.outfit.step(board, bench.seats(board)):
            n += 1
            self.assertLess(n, 40)
        self.assertEqual(n, 16)


if __name__ == "__main__":
    unittest.main()

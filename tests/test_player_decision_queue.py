"""普通工作失敗可以繼續，遇到要玩家決定的畫面，整條手機佇列要收手。"""
from unittest.mock import Mock, patch

from test_video_recovery import Session, screen
from bot.body import PlayerDecision, Stop, Stuck
from bot.ocr import Text
from bot.focus import Timed
from bot.pilot import Pilot
from core import Job, Problem
from phone_engine import PhoneEngine


class DecisionQueue(Session):
    def setUp(self):
        super().setUp()
        self.chores = self.claims.chores
        self.chores.home = Mock()
        self.decision = PlayerDecision("請你決定")

    def test_stop_during_daily_rewards(self):
        self.chores._dispatch = Mock(side_effect=self.decision)
        self.chores._mail = self.chores._pass = self.chores._training = Mock(return_value="")
        with self.assertRaises(PlayerDecision):
            self.chores.rewards()
        self.chores._mail.assert_not_called()
        self.chores.home.assert_not_called()

    def test_stop_before_the_next_domain(self):
        self.chores.domain = Mock(side_effect=self.decision)
        with self.assertRaises(PlayerDecision):
            self.chores.spend([("金", "一", 1), ("金", "二", 1)])
        self.chores.domain.assert_called_once()
        self.chores.home.assert_not_called()

    def test_comeback_transition_must_not_hide_a_consent_prompt(self):
        page = screen(("循星歸程", 165, 28), ("三日簽到", 170, 232))
        terms = screen(("請閱讀隱私權政策", 780, 330), ("取消", 600, 475), ("確認", 950, 475))
        self.play.reach = Mock(return_value=True)
        self.respond.home = Mock()
        self.claims.achievements = Mock(return_value="")
        self.claims._tab = Mock(return_value=True)
        self.body.look.side_effect = [page, terms, terms, terms]
        with self.assertRaises(PlayerDecision):
            self.claims.all(["comeback", "achieve"])
        self.claims.achievements.assert_not_called()
        self.respond.home.assert_not_called()
        self.body.tap.assert_not_called()

    def test_event_transition_refuses_a_cost_and_goes_on(self):
        """切頁時問要不要花掉東西：有「取消」就按取消接著看，不能把整條佇列停掉。沒有取消才請玩家決定。"""
        self.body.view = screen(("旅情事記", 170, 28), ("繁花夢境", 1000, 160))
        cost = (("是否消耗300星瓊購買獎勵？", 780, 348), ("確認", 950, 470))
        page = screen(("旅情事記", 170, 28), ("夏日慶典", 1000, 160))
        page.texts[1] = Text("夏日慶典", 920, 140, 1080, 180)          # 右邊的大標題
        self.body.look.side_effect = [screen(*cost, ("取消", 600, 469)), page]
        self.assertIs(self.claims._turned("夏日慶典"), page)
        self.assertEqual(self.actions(), ["取消"])
        self.body.look.side_effect = [screen(*cost)]
        with self.assertRaises(PlayerDecision):
            self.claims._turned("夏日慶典")
        self.assertEqual(self.actions(), ["取消"])

    def test_event_transition_stops_at_a_player_decision(self):
        self.body.view = screen(("旅情事記", 170, 28))
        self.body.look.return_value = screen(("主角光環", 780, 49), ("確認", 940, 475))
        with self.assertRaises(PlayerDecision):
            self.claims._turned("夏日慶典")
        self.body.tap.assert_not_called()

    def test_stop_during_tower_prizes(self):
        self.chores._list = Mock(side_effect=[False, True])
        self.chores._prizes = Mock(side_effect=self.decision)
        with self.assertRaises(PlayerDecision):
            self.chores._climb("moc", "混沌回憶", None, [])
        self.chores.home.assert_not_called()

    def test_partial_focus_does_not_swallow_a_decision(self):
        def glide(read):
            yield screen(), [Timed("評書奇譚", left=60, full=100)]
            raise self.decision

        self.play.open_focus = Mock(return_value=True)
        self.play._top = Mock()
        self.play._glide = glide
        with patch("bot.focus.totals", return_value={}), self.assertRaises(PlayerDecision):
            self.play.read_focus()

    def test_focus_decision_does_not_dispatch_archive(self):
        pilot = Pilot(Mock(), Mock(), Mock(), {}, {})
        pilot._play = Mock(return_value=self.play)
        pilot._look_list = Mock(return_value=[])
        self.play.read_focus = Mock(side_effect=self.decision)
        pilot.order = Mock(return_value=[])
        with self.assertRaises(PlayerDecision):
            pilot.events()
        pilot.order.assert_not_called()

    def queue(self, error):
        engine = PhoneEngine.__new__(PhoneEngine)
        engine._enter = Mock(return_value=Mock())
        engine.replan, engine.say, engine._report, engine._hands = Mock(), Mock(), Mock(), Mock()
        pilot = engine._enter.return_value
        pilot.claims.side_effect = error
        pilot.events.return_value = (0, [])
        job = Job("all", "一鍵全自動", ["準備遊戲", "規劃隊伍與體力", "領星瓊", "活動"])
        return engine, pilot, job

    def test_phone_all_stops_before_the_next_activity(self):
        """條款這種畫面離不開：整個停下來，畫面留給玩家。"""
        for home in ({"side_effect": PlayerDecision("條款或下載需要你決定，請先在遊戲處理")}, {"return_value": None}):
            engine, pilot, job = self.queue(self.decision)
            pilot.respond.home = Mock(**home)
            with self.assertRaisesRegex(Problem, "請你決定"):
                engine._do_all(job)
            pilot.events.assert_not_called()
            self.assertEqual(job.steps[-1]["state"], "waiting")

    def test_phone_all_goes_on_once_the_page_is_safely_left(self):
        """半夜沒有人在旁邊：已經回到大世界的話，後面的活動、寶箱、任務照樣做。這一項記成沒有做完。"""
        engine, pilot, job = self.queue(self.decision)
        pilot.respond.home = Mock(return_value=object())
        engine._do_all(job)
        pilot.events.assert_called_once()
        self.assertEqual([s["state"] for s in job.steps[-2:]], ["failed", "success"])
        self.assertTrue(any("請你決定" in str(hint) for hint in job.hints))

    def test_last_activity_leaves_the_page_for_the_player(self):
        engine, pilot, job = self.queue(None)
        pilot.claims.return_value = []
        pilot.events.side_effect = self.decision
        pilot.respond.home = Mock()
        engine._do_all(job)
        pilot.respond.home.assert_not_called()
        self.assertEqual([s["state"] for s in job.steps[-2:]], ["success", "failed"])

    def test_stop_while_leaving_is_still_a_stop(self):
        engine, pilot, job = self.queue(self.decision)
        pilot.respond.home = Mock(side_effect=Stop())
        engine._request_stop = lambda job: setattr(job, "stopping", True)
        with self.assertRaises(Problem):
            engine._do_all(job)
        pilot.events.assert_not_called()
        self.assertTrue(job.stopping)

    def test_phone_all_keeps_recoverable_failures_local(self):
        engine, pilot, job = self.queue(Stuck("活動頁沒有開"))
        engine._do_all(job)
        pilot.events.assert_called_once()
        self.assertEqual([s["state"] for s in job.steps[-2:]], ["failed", "success"])

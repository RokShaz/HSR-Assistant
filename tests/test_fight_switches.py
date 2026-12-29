import unittest
import numpy as np
from unittest.mock import patch

from test_video_recovery import Session, screen
from bot import clock
from bot.coach import Coach
from bot.body import Stuck
from bot.shapes import draw

BACK = 30


def fight(auto=True, speed=True, shown=1.0):
    """shown：按鈕顯示到幾成。"""
    v = screen()
    v.layout.left = v.layout.right = 64
    v.layout.sure = True
    v.image[:] = BACK
    ink = lambda level: int(BACK + (level - BACK) * shown)

    def box(x, y, w, h, level):
        v.image[int(y - h / 2):int(y + h / 2), int(x - w / 2):int(x + w / 2)] = ink(level)

    def frame(x, y):
        for dx in (-31, 31):
            box(x + dx, y, 2, 30, 225)
        for dy in (-14, 14):
            box(x, y + dy, 62, 2, 225)

    for name, on in (("speed", speed), ("auto", auto)):
        x, y = v.layout.at(name)
        box(x, y, 20, 5, 225 if on else 125)
        if on:
            frame(x, y)
    x, y = v.layout.at("pause")
    box(x - 5, y, 4, 16, 245)
    box(x + 5, y, 4, 16, 245)
    v.fighting = True
    return v


class Switches(Session):
    def setUp(self):
        super().setUp()
        self.now = 1000.0
        self.enterContext(patch.object(clock, "now", lambda: self.now))
        self.body.layout = fight().layout

    def look(self, *views, gap=1.5):
        for view in views:
            self.now += gap
            self.respond.step(view)
        return self.actions()

    def test_fading_buttons_are_not_an_open_switch(self):
        """淡出的那一張，外框看不見、暫停也只剩一半亮：不能按，按了會把開著的自動關掉。"""
        for shown in (.5, .25, .1):
            self.assertFalse(fight(shown=shown).settled)
        self.assertTrue(fight().settled)
        self.assertEqual(self.look(*[fight(), fight(shown=.5), fight(shown=.2), fight(shown=.4), fight()] * 4), [])

    def test_auto_really_off_needs_two_clear_looks(self):
        self.assertEqual(self.look(fight(auto=False)), [])
        self.assertEqual(self.look(fight(auto=False)), ["auto"])
        self.assertEqual(self.look(fight(), fight()), ["auto"])

    def test_greyed_speed_button_is_left_alone_once_it_was_seen_on(self):
        """頭目放大招時加速會變灰半分鐘，和關著長得一樣。"""
        self.assertEqual(self.look(fight(), *[fight(speed=False)] * 30), [])

    def test_speed_that_was_never_on_is_pressed_once_in_a_while(self):
        taps = self.look(*[fight(speed=False)] * 7)
        self.assertEqual(taps, ["speed"])
        self.assertEqual(self.look(*[fight()] * 8), ["speed"])

    def test_pause_button_without_auto_is_a_minigame(self):
        self.respond.event = True
        kinds = []
        while "game" not in kinds:
            self.now += 2.5
            kinds.append(self.respond.step(fight(auto=False)))
            self.assertLess(len(kinds), 12)
        self.assertEqual(self.actions(), ["auto"] * 3)



    def test_a_fight_where_auto_never_opens_is_played_by_hand(self):
        """以前只會按自動和等，等到 25 分鐘。按兩次都開不起來，就自己按普通攻擊；自動改成偶爾再試一次。"""
        said = self.body.run.say
        taps = self.look(*[fight(auto=False)] * 5)
        self.assertEqual(taps, ["auto", "auto"])                # 第 2、5 張：連兩次看到關著才按，兩次中間隔 4 秒以上
        taps = self.look(*[fight(auto=False)] * 20)[2:]
        self.assertGreaterEqual(taps.count("hit"), 19)
        self.assertLessEqual(taps.count("auto"), 2)             # 30 秒裡最多再試兩次
        self.assertEqual([c.args[0] for c in said.call_args_list].count("這場戰鬥開不了自動，自己按普通攻擊"), 1)
        for call in self.body.tap.call_args_list:
            if call.args[0] == "hit":
                self.assertEqual(call.kwargs, {"expect": False})     # 輪到敵人時按了沒反應是正常的，不算「按鈕沒反應」

    def test_retry_auto_waits_for_new_frame_before_attacking(self):
        self.look(*[fight(auto=False)] * 6)
        self.body.tap.reset_mock()
        self.assertEqual(self.look(fight(auto=False), gap=21), ["auto"])

    def test_two_grey_switches_with_fast_icon_allow_manual_fight(self):
        v = fight(auto=False, speed=False)
        x, y = map(round, v.layout.at("speed"))
        v.image[y-10:y+11, x-16:x+17] = BACK + 120 * draw("fast", 29, 17)[:, :, None]
        self.assertFalse(v.switch_on("speed"))
        self.assertEqual(self.look(*[v] * 6), ["auto", "auto", "hit"])

    def test_a_grey_speed_icon_as_dim_as_on_a_real_phone_still_counts(self):
        """真手機上加速關著時圖示是灰的、線很細，相似度只有 .55～.62（用糊掉的圖示代替，真畫面不放進專案）。
        門檻放在 .62 的話，新帳號第一次要開自動的那一場（自動和加速都關著）什麼都不會按。"""
        v = fight(auto=False, speed=False)
        x, y = map(round, v.layout.at("speed"))
        soft = np.apply_along_axis(lambda row: np.convolve(row, np.ones(9, np.float32) / 9, "same"), 1, draw("fast", 29, 17).astype(np.float32))
        v.image[y-10:y+11, x-16:x+17] = (BACK + 120 * soft[:, :, None]).astype(np.uint8)
        score = v.icon("fast", v.around("speed", 40, 20), 29, 17)[0]
        self.assertTrue(.5 < score < .62, score)
        self.assertFalse(v.switch_on("speed"))
        self.assertEqual(self.look(*[v] * 6), ["auto", "auto", "hit"])

    def test_new_fight_needs_its_own_two_frames(self):
        self.look(fight(auto=False))
        self.respond._fight_over()
        self.assertEqual(self.look(fight(auto=False)), [])

    def test_tutorial_does_not_bypass_fight_deadline(self):
        v = fight(auto=False, shown=.3)
        v.coach = Coach((782, 350), (722, 290, 842, 410), False)
        self.look(v)
        with self.assertRaises(Stuck):
            self.look(v, gap=1501)
        self.assertEqual(self.actions(), [])

    def test_pause_alone_is_not_permission_to_attack(self):
        v = fight(auto=False, speed=False)
        for name in ("speed", "auto"):
            x, y = map(round, v.layout.at(name))
            v.image[y-18:y+18, x-35:x+35] = BACK
        self.assertEqual(self.look(*[v] * 12), [])

    def test_playing_by_hand_waits_while_the_buttons_fade_and_stops_when_auto_opens(self):
        self.look(*[fight(auto=False)] * 8)
        before = self.actions().count("hit")
        self.assertGreater(before, 0)
        self.look(*[fight(auto=False, shown=.3)] * 5)          # 放技能、敵人行動：按鈕淡出，不按
        self.assertEqual(self.actions().count("hit"), before)
        self.look(*[fight()] * 6)                              # 自動開起來了（解鎖了，或剛才只是慢）
        self.assertEqual(self.actions().count("hit"), before)
        self.assertEqual(self.respond.auto_failed, 0)

    def test_playing_by_hand_has_a_limit_and_starts_over_next_fight(self):
        self.look(*[fight(auto=False)] * 200)
        self.assertEqual(self.actions().count("hit"), 90)
        self.respond.step(screen())                            # 沒有小地圖、沒有字：不是戰鬥了
        world = screen()
        world.map = object()
        self.respond.step(world)
        self.assertEqual((self.respond.by_hand, self.respond.auto_failed, self.respond.fights), (0, 0, 1))

    def test_events_do_not_play_by_hand(self):
        """活動裡右上角有暫停鈕的小遊戲，照舊交回活動的流程，不能在上面按普通攻擊。"""
        self.respond.event = True
        for _ in range(12):
            self.now += 2.5
            self.respond.step(fight(auto=False))
        self.assertNotIn("hit", self.actions())

    def test_the_lit_button_of_a_fight_lesson_is_pressed(self):
        """教學戰：整個畫面變暗、只亮著一塊（普通攻擊、戰技、再按一次的施放）。戰鬥的畫面以前不看教學。"""
        def lesson(x, y):
            v = fight(auto=False, shown=.3)
            v.coach = Coach((x, y), (x - 60, y - 60, x + 60, y + 60), False)
            return v
        kinds = [self.respond.step(v) for v in (lesson(1300, 600), lesson(1300, 600), lesson(1420, 520), lesson(1420, 520), lesson(1420, 520))]
        self.assertEqual(kinds, ["fight", "tutorial", "fight", "tutorial", "tutorial"])      # 連兩張都亮著同一塊才按
        self.assertEqual(self.actions(), [(1300, 600), (1420, 520), (1420, 520)])
        self.look(*[lesson(1420, 520)] * 8)
        self.assertEqual(self.actions().count((1420, 520)), 6)   # 同一塊按六次還在：不是用點的，不要一直按

    def test_an_explanation_in_a_fight_is_tapped_in_the_middle_then_on_its_lower_edge(self):

        def tip():
            v = fight(auto=False, shown=.3)
            v.coach = Coach((780, 400), (560, 340, 1000, 460), True)
            return v
        self.look(tip(), tip(), tip(), tip())
        self.assertEqual(self.actions(), [(780, 400), (780, 450), (780, 400)])

    def test_one_frame_that_looks_like_a_lesson_is_not_pressed(self):
        """玩家的 3,009 張真畫面裡有 2 張戰鬥畫面（暗的場景加青綠色特效）像亮框。只有一張的話不按。"""
        odd = fight(auto=False, shown=.3)
        odd.coach = Coach((782, 350), (722, 290, 842, 410), False)
        other = fight(auto=False, shown=.3)
        other.coach = Coach((1256, 370), (1196, 310, 1316, 430), False)
        for v in (odd, fight(auto=False, shown=.3), odd, other, odd):
            self.assertEqual(self.respond.step(v), "fight")
        self.assertEqual(self.actions(), [])

    def test_a_teal_frame_in_a_fight_with_auto_on_is_not_a_lesson(self):
        """風屬性的特效、選著的目標也有青綠色的框。這一場看過自動開著就不是教學戰。"""
        self.look(fight(), fight())
        odd = fight(shown=.3)
        odd.coach = Coach((700, 300), (640, 240, 760, 360), False)
        self.assertEqual(self.respond.step(odd), "fight")
        self.assertEqual(self.actions(), [])

    def test_story_right_after_a_fight_ends_it(self):

        self.look(fight(), fight())
        began = self.respond.fight_since
        talk = screen()
        talk.more, talk.skip = True, None
        self.look(talk)
        self.assertEqual((self.respond.fights, self.respond.fight_since), (0, began))     # 只有一張像對話：可能是特效，還不算
        self.look(talk)
        self.assertEqual((self.respond.fights, self.respond.fight_since), (1, 0.0))
        self.look(fight())
        self.assertGreater(self.respond.fight_since, began)

    def test_events_count_their_own_fights(self):
        """活動的輸贏由活動的流程在結算頁算，中間的對話不能先把這一場收掉。"""
        self.respond.event = True
        self.look(fight(), fight())
        began = self.respond.fight_since
        talk = screen()
        talk.more, talk.skip = True, None
        self.look(talk, talk, talk)
        self.assertEqual((self.respond.fights, self.respond.fight_since), (0, began))


if __name__ == "__main__":
    unittest.main()

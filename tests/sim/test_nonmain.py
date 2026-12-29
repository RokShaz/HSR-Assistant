"""同時顯示開拓任務與開拓續聞時，單獨執行只選後者。"""
from test_quest import make, limit, Quests, Quest, at, demo


def test_nonmain():
    clk, game, run, body, messages = make()
    main, _ = demo(game)
    extra = Quest(game, '庸人自擾', [dict(goal='前往控制室', spot=at(2, 2), reach=5)])
    game.quests = [('開拓任務', [main]), ('開拓續聞', [extra])]
    run.stopped = limit(clk, 180)
    quests = Quests(body)
    assert quests.play('nonmain'), messages
    assert extra.over and not main.tracked and main.i == 0, (game.log, messages)

"""時間。集中在這裡，測試時才能換成假的時鐘。"""
import time

wait = time.sleep
_held = 0.0


def now():
    """跑了幾秒。玩家自己在操作、或把遊戲切到後面的時間不算，各種期限才不會在那段時間過期。"""
    return time.monotonic() - _held


def skip(seconds):
    """這幾秒不算。"""
    global _held
    _held += max(0.0, seconds)


def today():
    """第幾天。遊戲在當地凌晨 4 點換日。"""
    return int((time.time() - time.timezone - 4 * 3600) // 86400)

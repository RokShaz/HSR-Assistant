"""讓測試找得到 app/ 和假遊戲，從哪個資料夾執行都可以。"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE))
sys.path[:0] = [HERE, ROOT+'/app', ROOT+'/android/python']

# 測試不連網路：官方互動地圖一律用 charts.py 的假資料，沒給的就當作連不到
import bot.guidemap


def _offline(url, limit=0):
    raise OSError("測試不連網路")


_say, _, _picture = bot.guidemap.GuideMap.__init__.__defaults__
bot.guidemap.GuideMap.__init__.__defaults__ = (_say, _offline, _picture)

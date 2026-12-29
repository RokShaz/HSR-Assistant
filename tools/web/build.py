"""把 tools/web/index.src.html 變成 app/web/index.html：標題字型裁成只含會用到的字，直接嵌進頁面。

改網頁請改 index.src.html 再執行這支，不要直接改 app/web/index.html，不然下次建置會被蓋掉。
需要 fonttools、brotli，和標題字型 Chiron GoRound TC（OFL）：從 Google Fonts 下載可變字重的 ttf，放到
tools/web/fonts/ChironGoRoundTC.ttf，或用環境變數 HSR_SIGN_FONT 指定。
沒有字型也能執行：會沿用現在頁面裡那份，並列出新標題缺哪些字（缺的字會用手機內建字型顯示）。
"""
import base64
import io
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PAGE = ROOT / "app" / "web" / "index.html"
sys.path[:0] = [str(ROOT / "app"), str(ROOT / "app" / "vendor")]


def wanted(page):
    """標題字型會用到的字：站名、步驟、區塊標題、按鈕，和角色名稱的第一個字。"""
    import phone_engine
    text = "準備遊戲等你幫忙接著跑好了繼續畫面沒有回應用手機遙控還沒有隊伍還沒有養成建議0123456789，、。．（）「」"
    text += ("檢查環境讀取角色規劃隊伍與體力寫入設定開始跑全部玩法打開自動對話下載攻略重新規劃下載並安裝終點到站待發車還不能發車連不上電腦"
             "檢查中已停止失敗完成執行中等候進行暫停")
    kinds = [phone_engine.PhoneEngine]
    try:                                        # 電腦版的總管要有 app/vendor 裡的套件才載得進來
        import engine
        import m7a
        kinds.append(engine.Engine)
        text += "".join(m7a.STEP_TW.values()) + "".join(n for _, n in engine.OWN)
    except ImportError:
        print("沒有 app/vendor，略過電腦版的步驟名稱")
    for kind in kinds:
        for name, steps, _ in kind.TASKS.values():
            text += name + ("" if callable(steps) else "".join(steps))
    text += "".join(n for _, n in phone_engine.PIECES)
    for pattern in (r"<h[23][^>]*>(.*?)</h[23]>", r"<summary>(.*?)</summary>", r'part\("([^"]+)"', r'act\("\w+", "([^"]+)"', r'historyPage\((?:name \? )?"([^"]+)"',
                    r'class="go"[^>]*>(.*?)</button>', r'<button data-go="[^"]*"[^>]*>(.*?)</button>'):
        text += "".join(re.findall(pattern, page))
    text += "摘要預覽最近紀錄執行紀錄中斷紀錄"
    text += "".join(c["tw"][0] for c in json.loads((ROOT / "data" / "guide.json").read_text(encoding="utf-8"))["characters"].values())
    text += "混沌回憶虛構敘事末日幻影"
    return {c for c in text if ord(c) > 0x2E7F or c.isascii() and c.isalnum() or c in "，、。．（）「」 "}


def embedded():
    """現在頁面裡那份裁好的字型（base64）。"""
    return re.search(r"base64,([A-Za-z0-9+/=]{1000,})", PAGE.read_text(encoding="utf-8")).group(1)


def shrink(path, chars):
    from fontTools import subset
    from fontTools.ttLib import TTFont
    from fontTools.varLib import instancer
    font = TTFont(path)
    options = subset.Options()
    options.layout_features, options.name_IDs, options.notdef_outline = [], [0, 1, 2, 13, 14], True
    cutter = subset.Subsetter(options)
    cutter.populate(unicodes=[ord(c) for c in chars])
    cutter.subset(font)
    font = instancer.instantiateVariableFont(font, {"wght": 800})
    font.flavor = "woff2"
    out = io.BytesIO()
    font.save(out)
    return base64.b64encode(out.getvalue()).decode()


def missing(data, chars):
    try:
        from fontTools.ttLib import TTFont
        have = TTFont(io.BytesIO(base64.b64decode(data))).getBestCmap()
    except ImportError:
        return None
    return "".join(sorted(c for c in chars if ord(c) not in have and c != " "))


def main():
    page = (HERE / "index.src.html").read_text(encoding="utf-8")
    chars = wanted(page)
    font = Path(os.environ.get("HSR_SIGN_FONT") or HERE / "fonts" / "ChironGoRoundTC.ttf")
    if font.is_file():
        data = shrink(font, chars)
    else:
        print(f"找不到 {font}，沿用現在頁面裡的字型")
        data = embedded()
    html = page.replace("%%FONT%%", data).replace("font-family:Sign;src", "font-family:Sign;font-weight:400 900;src")
    html = html.replace("/* 站牌：", "#teams,#build,#setup{min-width:0}\n@media (min-width:60rem){#teams,#build,#setup{grid-column:2}}\n\n/* 站牌：", 1)
    PAGE.write_text(html, encoding="utf-8")
    print(f"{len(chars)} 字，頁面 {len(html) // 1024} KB，字型缺的字：{missing(data, chars) or '沒有'}")


if __name__ == "__main__":
    main()

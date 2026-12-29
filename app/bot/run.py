"""一次執行的紀錄：進度、停止、請玩家幫忙，以及出錯時打包成一個可以分享的紀錄檔。"""
import json
import struct
import time
import zipfile
import zlib
from collections import deque
from pathlib import Path

import numpy as np

from . import clock
from .body import Stop, Stuck

LARGEST = 25_000_000       # 紀錄檔最多幾個位元組：再大的話，有些聊天程式收不下

def png(image, rough=False):
    """把 RGB 圖存成 PNG（不靠其他套件）。rough 會減少顏色，檔案小很多。"""
    h, w = image.shape[:2]
    if rough:
        image = (image & 0xF0) | 8
    flat = image.reshape(h, w * 3)
    lines = np.empty((h, w * 3 + 1), np.uint8)
    lines[:, 0] = 1
    lines[:, 1:4] = flat[:, :3]
    lines[:, 4:] = flat[:, 3:] - flat[:, :-3]
    rows = lines.tobytes()
    part = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + part(b"IDAT", zlib.compress(rows, 5)) + part(b"IEND", b""))


def discard(path):
    """刪掉用不到的檔案。刪不掉就留著，不能因為這樣害正在做的事停掉。"""
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


class Lapse:


    def __init__(self, folder=None, most=80, gap=6):
        self.folder, self.most, self.gap, self.last, self.shots = folder and Path(folder), most, gap, -999.0, []
        try:
            for old in self.folder.glob("*.png") if self.folder else ():      # 上一趟的；刪不掉也不會混進來：這一趟只記自己存的
                discard(old)
        except OSError:
            pass

    def add(self, stamp, image):
        if stamp - self.last < self.gap:
            return
        self.last, kept = stamp, png(image[::2, ::2], rough=True)
        if self.folder:
            file = self.folder / f"{stamp:08.1f}.png"
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                file.write_bytes(kept)
            except OSError:                 # 手機沒有空間了：少留幾張，不影響跑
                return
            kept = file
        self.shots.append((stamp, kept))
        if len(self.shots) >= self.most:
            for _, old in self.shots[1::2]:
                if isinstance(old, Path):
                    discard(old)
            self.shots, self.gap = self.shots[::2], self.gap * 2

    def pictures(self):
        """[(第幾秒, PNG)]；檔案不見了的就跳過。"""
        found = []
        for stamp, kept in self.shots:
            try:
                found.append((stamp, kept.read_bytes() if isinstance(kept, Path) else kept))
            except OSError:
                pass
        return found


class Run:
    def __init__(self, say=print, stopped=lambda: False, on_wait=lambda text: None, diary=None, lapse=None):
        self._say, self.stopped, self.on_wait = say, stopped, on_wait
        self.diary = open(diary, "w", encoding="utf-8", buffering=1) if diary else None     # 每個動作馬上寫進檔案，App 突然被關掉也查得到
        self.waiting = ""
        self.resume = False
        self.events, self.frames = deque(maxlen=6000), deque(maxlen=14)
        self.facts = {}                     # 頭像列有幾個、讀到誰這類的摘要
        self.began = clock.now()
        self._kept = -9.0
        self.last_view = None
        self.album, self.said = [], ""      # 看過的各種頁面，之後照真的畫面修；最後說的一句話
        self.filed, self.reasons = None, []              # 這一趟已經存好的紀錄檔、為什麼存的
        self.lapse, self.moments = Lapse(lapse), []      # 整趟的縮時；每一次卡住的那一刻和前面十秒左右
        self.waited, self.tally = 0.0, {}                # 等玩家動手一共等了幾秒；每一類任務步驟各種結果幾次
        self.acted = {}                                  # 每一類「不確定」的步驟裡，程式自己操作過的有幾步

    def check(self):
        if self.stopped():
            raise Stop("已停止")

    def say(self, text):
        self.said = text
        self.trace("說", "", text)
        self._say(text)

    def trace(self, kind, where, what):
        event = round(clock.now() - self.began, 1), kind, where, what
        self.events.append(event)
        if self.diary:
            self.diary.write(" ".join(str(v) for v in event) + "\n")

    def seen(self, view):
        """留最近十幾張縮小的畫面，出錯時才有得查。"""
        self.last_view = view
        now = clock.now()
        if now - self._kept >= 1.5:
            self._kept = now
            self.frames.append((round(now - self.began, 1), view.image[::2, ::2].copy()))
            self.lapse.add(round(now - self.began, 1), view.image)

    def keep(self, view, about="", most=45, again=False):
        """沒看過的頁面留一張圖和讀到的字，之後照真的畫面修。again：同一類的問題最多留三張。"""
        words = frozenset(t.text for t in view.texts if len(t.text) >= 2 and not any(c.isdigit() for c in t.text))
        kind = about.split("：")[0]
        if len(self.album) >= most or again and sum(kind == page[1].split("：")[0] for page in self.album) >= 3:
            return
        if not again and any(len(words & page[4]) > .6 * max(1, min(len(words), len(page[4]))) for page in self.album):
            return
        self.album.append((round(clock.now() - self.began, 1), about or self.said, png(view.image, rough=True),
                           [(t.text, round(t.x1), round(t.y1), round(t.x2), round(t.y2)) for t in view.texts], words))

    def moment(self, view, about, most=10):
        """卡住的那一刻：整張畫面、讀到的字，加上前面十秒左右縮小的畫面。同一種原因（冒號前面）最多留兩次。"""
        kind = about.split("：")[0]
        if view is None or len(self.moments) >= most or sum(kind == old["about"].split("：")[0] for old in self.moments) >= 2:
            return
        now = round(clock.now() - self.began, 1)
        try:
            texts = [(t.text, round(t.x1), round(t.y1), round(t.x2), round(t.y2)) for t in view.texts]
        except Exception as error:          # 留紀錄不能反過來害任務停掉
            texts = [f"辨識失敗：{error}"]
        pictures = [(stamp, png(image, rough=True)) for stamp, image in list(self.frames)[-6:] if stamp < now]
        self.moments.append({"at": now, "about": about, "texts": texts, "pictures": [*pictures, (now, png(view.image, rough=True))]})

    @property
    def seen_any(self):
        """有沒有值得留下來的畫面：看過沒看過的頁面、卡住過，或跑了二十秒以上。"""
        return bool(self.album or self.moments or len(self.lapse.shots) > 3)

    def passed(self, view):
        """看完一張圖之後：已經讀過整頁的字、又是有叉叉或返回箭頭的頁面，就順手留下來。"""
        if "texts" in view.__dict__ and len(view.texts) >= 4 and view.close is not None:
            self.keep(view)

    def ask(self, text, done, minutes=30):
        """請玩家動手，看到 done() 成立或玩家按「繼續」就接著跑。回傳是不是玩家按的（resume 結束時會清掉，不能事後再看）。"""
        self.waiting, self.resume = text, False
        self.say("等你幫忙：" + text)
        self.on_wait(text)
        began = clock.now()
        end = began + minutes * 60
        try:
            while clock.now() < end:
                for _ in range(10):
                    self.check()
                    if self.resume:
                        break
                    clock.wait(.3)
                pressed = self.resume
                if pressed or done():
                    self.say("好，接著跑")
                    return pressed
        finally:
            self.waiting, self.resume = "", False
            self.on_wait("")
            self.waited += clock.now() - began
            self.facts["waited"] = round(self.waited, 1)
        raise Stuck(f"等了 {minutes} 分鐘沒有動靜，先停在這裡：{text}")

    def count(self, kind, outcome, note="", acted=False):

        from . import steps
        if outcome not in steps.OUTCOMES:
            outcome = steps.UNKNOWN
        row = self.tally.setdefault(kind, {})
        row[outcome] = row.get(outcome, 0) + 1
        self.facts["steps"] = {name: dict(found) for name, found in self.tally.items()}
        if acted and outcome == steps.UNKNOWN:
            self.acted[kind] = self.acted.get(kind, 0) + 1
            self.facts["steps_acted"] = dict(self.acted)
        self.trace("步驟", kind, outcome + (f"：{note}" if note else ""))

    def score(self):
        """這一趟自己操作的時間佔多少、每一類步驟確認做完幾個。還沒有步驟結束的話是空字串。
        Gamer 論文用這兩個數字報成績（自己操作的時間佔比、各類里程碑的通過率），照著記，每一版才比得出來。
        分母不含「換了任務」（那一步沒有結束，是追蹤的任務換了）。"""
        from . import steps
        if not self.tally:
            return ""
        total = max(1.0, clock.now() - self.began)
        share = min(1.0, max(0.0, 1 - self.waited / total))
        done = "、".join(f"{kind} {row.get(steps.DONE, 0)}/{ended}" for kind, row in self.tally.items()
                        if (ended := sum(n for name, n in row.items() if name != steps.SWITCHED)))
        rest = "、".join(f"{name} {n}" for name in steps.OUTCOMES[1:] if (n := sum(row.get(name, 0) for row in self.tally.values())))
        acted = sum(self.acted.values())
        return (f"這一趟自己操作的時間佔 {share:.0%}（共 {total / 60:.0f} 分鐘，等你 {self.waited / 60:.0f} 分鐘）。"
                + (f"確認是自己做完的步驟：{done}" if done else "沒有確認做完的步驟") + (f"。其他：{rest}" if rest else "")
                + (f"。不確定的裡面有 {acted} 步程式操作過，但沒辦法驗證是不是因此完成的" if acted else "")
                + ("" if steps.ready() else "。這一版沒有附步驟分類表，所以沒有一步能算已驗證"))

    def report(self, folder, reason, about=None):
        """打包最近的畫面、動作與辨識結果。不含帳號密碼，但畫面裡會有遊戲 UID。"""
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        for old in sorted(folder.glob("hsr-report-*.zip"))[:-4]:
            discard(old)
        path = folder / f"hsr-report-{time.strftime('%Y%m%d-%H%M%S')}.zip"
        self.reasons.append((round(clock.now() - self.began, 1), reason))
        texts = []
        view = self.last_view
        if view is not None:
            try:
                texts = [(t.text, *(round(v) for v in (t.x1, t.y1, t.x2, t.y2)), round(t.score, 2)) for t in view.texts]
            except Exception as error:   # 打包不能因為辨識失敗而失敗
                texts = [f"辨識失敗：{error}"]
        data = {"reason": reason, "reasons": self.reasons, "about": about or {}, "facts": self.facts, "events": list(self.events), "texts": texts,
                "layout": {k: getattr(view.layout, k) for k in ("name", "w", "left", "right", "zoom", "sure", "votes")} if view is not None else None}
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as bundle:
            room = LARGEST

            def put(name, content):
                nonlocal room
                if len(content) <= room:                      # 越重要的越先放，放不下的就算了
                    room -= len(content)
                    bundle.writestr(name, content)

            put("run.json", json.dumps(data, ensure_ascii=False, indent=1, default=str))
            for number, one in enumerate(self.moments, 1):
                for stamp, picture in one["pictures"]:
                    put(f"moments/{number:02d}/{stamp:08.1f}.png", picture)
            if self.moments:
                rows = [{"moment": i, **{k: one[k] for k in ("at", "about", "texts")}} for i, one in enumerate(self.moments, 1)]
                put("moments/moments.json", json.dumps(rows, ensure_ascii=False))
            for stamp, image in self.frames:
                put(f"{stamp:08.1f}.png", png(image, rough=True))
            if view is not None:
                put("last.png", png(view.image))
            for number, (stamp, about, picture, *_) in enumerate(self.album, 1):
                put(f"pages/{number:02d}.png", picture)
            if self.album:
                rows = [{"page": i, "at": stamp, "about": about, "texts": texts} for i, (stamp, about, _, texts, _) in enumerate(self.album, 1)]
                put("pages/pages.json", json.dumps(rows, ensure_ascii=False))
            shots = self.lapse.pictures()
            while len(shots) > 8 and sum(len(picture) for _, picture in shots) > room:      # 太大的話傳不出去：縮時隔一張少一張
                shots = shots[::2]
            for stamp, picture in shots:
                put(f"lapse/{stamp:08.1f}.png", picture)
        if self.filed and self.filed != path:
            discard(self.filed)                               # 新的這一份裡什麼都有，同一趟只留一份，不占手機空間
        self.filed = path
        return path

"""「常時傳略」清單：有哪些活動、各剩多少星瓊、要玩多久，以及先玩哪一個。

版面照玩家手機上的真實畫面量的：每張卡片左上是類型和時間，下面是狀態、名稱、說明，右下角是剩餘星瓊。
"""
import re
from dataclasses import asdict, dataclass

from .words import fold, near

TIME = re.compile(r"(\d+(?:\.\d+)?)小时")
KIND = re.compile(r"^(剧情|休.|战斗)")
LEFT = re.compile(r"^\d{2,5}$")
PERCENT = re.compile(r"^(\d{1,3})%$")
UNKNOWN_HOURS = 4.0        # 沒寫時間的是長期玩法（差分宇宙、貨幣戰爭…）


@dataclass
class Card:
    """清單上的一張卡片。x、y 是名稱在畫面上的位置，用來點它。"""
    title: str
    note: str = ""
    kinds: tuple = ()
    hours: float = 0.0
    left: int = 0
    state: str = ""        # open 可開啟、locked 暫不可開啟、going 進行中
    percent: int = -1
    x: float = 0.0
    y: float = 0.0

    @property
    def key(self):
        """同名的活動有兩個（試玩版、正式版），所以連說明一起比。"""
        return fold(self.title) + "/" + fold(self.note)[:8]

    @property
    def rate(self):
        """一小時大約拿多少星瓊。"""
        return self.left / (self.hours or UNKNOWN_HOURS)

    def plain(self):
        data = asdict(self)
        data.pop("x"), data.pop("y")
        return data


def kinds(text):
    key = fold(text)
    found = []
    if "剧情" in key:
        found.append("劇情")
    if "战斗" in key:
        found.append("戰鬥")
    if re.search(r"休[^\d]", key):
        found.append("休閒")
    return tuple(found)


def read(view):
    """讀這一頁看得完整的卡片，由上到下、由左到右。被切掉一半的不算。"""
    u, texts = view.layout.unit, view.texts
    rows = []
    for text in texts:
        key = fold(text.text)
        if text.h > 39 * u or not (KIND.match(key) or TIME.search(key)) or len(key) > 14:
            continue
        # 「休閒」和「約1小時」有時會被認成兩段，接在一起
        mate = next((r for r in rows if abs(r[0].y - text.y) < 10 * u and abs(min(r[0].x1, text.x1) - r[0].x1) < 60 * u
                     and -20 * u < max(r[0].x1, text.x1) - min(r[0].x2, text.x2) < 40 * u), None)
        if mate:
            mate.append(text)
            mate.sort(key=lambda t: t.x1)
        else:
            rows.append([text])
    cards = []
    for row in rows:
        x, y = row[0].x1, row[0].y
        below = lambda low, high, t: low * u < t.y - y < high * u and abs(t.x1 - x) < 16 * u
        title = next((t for t in texts if below(108, 142, t) and t.h > 24 * u), None)
        if not title:
            continue
        line = "".join(t.text for t in row)
        hours = TIME.search(fold(line))
        card = Card(title.text.strip(), kinds=kinds(line), hours=float(hours.group(1)) if hours else 0.0, state="going", x=title.x, y=title.y)
        note = [t for t in texts if 16 * u < t.y - title.y < 38 * u and abs(t.x1 - x) < 16 * u]
        card.note = note[0].text.strip() if note else ""
        for t in texts:
            key = fold(t.text)
            if 12 * u < t.y - title.y < 48 * u and 300 * u < t.x - x < 410 * u and LEFT.match(key):
                card.left = int(key)
            elif below(20, 46, t) and "可开" in key:
                card.state = "locked" if "不可" in key else "open"
            elif 158 * u < t.y - y < 186 * u and 150 * u < t.x - x < 260 * u and PERCENT.match(key):
                card.percent = int(PERCENT.match(key).group(1))
        card.left = max(card.left, _amount(view, x, title.y, u))
        if not card.left and not note:
            continue                       # 只露出一截，捲動後再讀
        cards.append(card)
    cards.sort(key=lambda c: (round(c.y / (40 * u)), c.x))
    return cards


def any_card(view):
    """畫面上有沒有卡片的字（約幾小時、可開啟），不管位置對不對。用來分辨「沒有活動了」和「讀不出來」。

    左上角的「21天8小時」是這一頁的期限，不是卡片。"""
    return any("约" in key and TIME.search(key) or key.endswith("可开启") for key in (fold(t.text) for t in view.texts) if len(key) <= 14)


def _amount(view, x, y, u):
    """數字貼著星瓊圖示，找字時有時會切掉第一位，所以位置固定的這一小塊直接拿去認。"""
    text, score = view.reader.line(view.crop((x + 322 * u, y + 18 * u, x + 394 * u, y + 44 * u)))
    key = fold(text)
    return int(key) if score > .8 and LEFT.match(key) else 0


def like(a, b):
    """兩次讀到的像不像同一張，0 到 1（辨識偶爾會錯一兩個字）。"""
    if a.key == b.key:
        return 1.0
    title, note = near(fold(a.title), fold(b.title)), near(fold(a.note)[:8], fold(b.note)[:8])
    return (title + note) / 2 if title > .8 and note > .6 else 0.0


def merge(known, fresh):
    """把這一頁讀到的併進清單，回傳多了幾張。有些活動名字很像，所以同一頁的不會是同一張，剩餘數字不一樣的也不是。"""
    more, taken = 0, []
    for card in fresh:
        old = max((k for k in known if not any(k is t for t in taken) and like(k, card)
                   and (k.key == card.key or not k.left or not card.left or k.left == card.left)), key=lambda k: like(k, card), default=None)
        if old is None:
            known.append(card)
            more += 1
        else:
            old.left = card.left or old.left
            old.state, old.percent, old.x, old.y = card.state, card.percent, card.x, card.y
        taken.append(old or card)
    return more

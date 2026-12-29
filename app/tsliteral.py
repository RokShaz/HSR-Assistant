"""把 TypeScript 原始碼裡的「資料字面量」讀成 Python 資料，不執行任何程式碼。

只認得物件、陣列、字串、數字、布林、識別字（含 A.b.c）、函式呼叫與展開運算子，
足夠讀 hsr-optimizer 的角色設定；看不懂的片段會略過，不會讓整個檔案失敗。
"""
import re

TOKEN = re.compile(r"""
    (?P<ws>\s+|//[^\n]*|/\*.*?\*/)
  | (?P<str>'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|`(?:\\.|[^`\\])*`)
  | (?P<num>\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?|\.\d+)
  | (?P<spread>\.\.\.)
  | (?P<arrow>=>)
  | (?P<id>[A-Za-z_$][\w$]*)
  | (?P<op>[{}()\[\],:;.?!<>=+\-*/&|%^~@#])
""", re.X | re.S)


class Ref(str):
    """識別字路徑，例如 Stats.CR、Phainon.id。"""


class Call:
    """函式呼叫，例如 relics2pByStats(Stats.SPD_P)。"""

    def __init__(self, name, args):
        self.name, self.args = name, args

    def __repr__(self):
        return f"Call({self.name}, {self.args})"


class Spread:
    def __init__(self, value):
        self.value = value


class Unknown:
    """看不懂的片段。"""

    def __repr__(self):
        return "Unknown"


UNKNOWN = Unknown()


class SyntaxProblem(ValueError):
    pass


def tokenize(source):
    position, tokens = 0, []
    while position < len(source):
        match = TOKEN.match(source, position)
        if match is None:
            position += 1
            continue
        position = match.end()
        kind = match.lastgroup
        if kind != "ws":
            tokens.append((kind, match.group(kind)))
    return tokens


class Reader:
    OPEN = {"{": "}", "(": ")", "[": "]"}

    def __init__(self, tokens, index=0):
        self.tokens, self.index = tokens, index

    def peek(self, offset=0):
        at = self.index + offset
        return self.tokens[at] if at < len(self.tokens) else (None, None)

    def next(self):
        token = self.peek()
        if token[0] is None:
            raise SyntaxProblem("檔案提早結束")
        self.index += 1
        return token

    def accept(self, text):
        if self.peek()[1] == text and self.peek()[0] != "str":
            self.index += 1
            return True
        return False

    def expect(self, text):
        if not self.accept(text):
            raise SyntaxProblem(f"預期 {text!r}，讀到 {self.peek()[1]!r}")

    def skip_until(self, stops):
        """略過一段運算式，停在同一層的 stops 之前。"""
        depth = []
        while self.peek()[0] is not None:
            kind, text = self.peek()
            if kind != "str":
                if not depth and text in stops:
                    return
                if text in self.OPEN:
                    depth.append(self.OPEN[text])
                elif text in ("}", ")", "]"):
                    if not depth:
                        return
                    depth.pop()
            self.index += 1

    def value(self):
        start = self.index
        try:
            result = self._primary()
        except SyntaxProblem:
            self.index, result = start, UNKNOWN
        # 後面還接著運算子（a ?? b、x as const…）時：as const 無影響，其餘視為看不懂。
        while self.peek()[1] in ("as", "satisfies") and self.peek()[0] == "id":
            self.next()
            self._skip_type()
        if self.peek()[1] not in (",", "]", "}", ")", ";", None) and self.peek()[0] != "id":
            self.skip_until((",", "]", "}", ")", ";"))
            return UNKNOWN
        return result

    def _skip_type(self):
        depth = 0
        while self.peek()[0] is not None:
            text = self.peek()[1]
            if depth == 0 and text in (",", "]", "}", ")", ";"):
                return
            depth += {"<": 1, "{": 1, "(": 1, "[": 1, ">": -1, "}": -1, ")": -1, "]": -1}.get(text, 0)
            self.next()

    def _primary(self):
        kind, text = self.next()
        if kind == "str":
            body = text[1:-1]
            return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), body)
        if kind == "num":
            number = float(text.replace("_", ""))
            return int(number) if number.is_integer() and "." not in text else number
        if text == "-":
            value = self._primary()
            return -value if isinstance(value, (int, float)) else UNKNOWN
        if kind == "spread":
            return Spread(self.value())
        if text == "[":
            return self._array()
        if text == "{":
            return self._object()
        if text == "(":
            result = self.value()
            self.expect(")")
            if self.peek()[0] == "arrow":
                raise SyntaxProblem("函式")
            return result
        if kind == "id":
            return self._identifier(text)
        raise SyntaxProblem(f"看不懂 {text!r}")

    def _identifier(self, name):
        if name in ("true", "false"):
            return name == "true"
        if name in ("null", "undefined"):
            return None
        while True:
            if self.peek()[1] == "." and self.peek(1)[0] == "id":
                self.next()
                name += "." + self.next()[1]
            elif self.peek()[1] == "(" and self.peek()[0] == "op":
                self.next()
                args = self._items(")")
                return Call(name, args)
            else:
                return Ref(name)

    def _items(self, end):
        result = []
        while not self.accept(end):
            result.append(self.value())
            if not self.accept(","):
                self.expect(end)
                break
        return result

    def _array(self):
        return self._items("]")

    def _object(self):
        """回傳 [(鍵, 值)]；計算鍵（[Stats.CR]）的鍵是 Ref，展開用 (None, Spread)。"""
        pairs = []
        while not self.accept("}"):
            kind, text = self.peek()
            if kind == "spread":
                self.next()
                pairs.append((None, Spread(self.value())))
            elif text == "[" and kind == "op":
                self.next()
                key = self.value()
                self.expect("]")
                self.expect(":")
                pairs.append((key, self.value()))
            else:
                self.next()
                following = self.peek()[1]
                if following == ":":
                    self.next()
                    key = text[1:-1] if kind == "str" else text
                    pairs.append((key, self.value()))
                elif following in (",", "}"):
                    pairs.append((text, Ref(text)))
                else:  # 方法、getter：略過到同層的逗號
                    self.skip_until((",",))
                    pairs.append((text, UNKNOWN))
            if not self.accept(","):
                self.expect("}")
                break
        return Pairs(pairs)


class Pairs(list):
    def get(self, key, default=None):
        for name, value in self:
            if name == key:
                return value
        return default


def constants(source):
    """找出檔案最外層的 const 定義，回傳 {名稱: 值}。箭頭函式 () => ({...}) 取其回傳值。"""
    tokens = tokenize(source)
    found, depth, index = {}, 0, 0
    while index < len(tokens):
        kind, text = tokens[index]
        if kind != "str":
            if text in ("{", "(", "["):
                depth += 1
            elif text in ("}", ")", "]"):
                depth -= 1
            elif text == "const" and depth == 0 and index + 1 < len(tokens) and tokens[index + 1][0] == "id":
                name = tokens[index + 1][1]
                reader = Reader(tokens, index + 2)
                value = _definition(reader)
                if value is not UNKNOWN:
                    found[name] = value
                index += 2
                continue
        index += 1
    return found


def _definition(reader):
    try:
        if reader.accept(":"):  # 型別標註
            depth = 0
            while True:
                _, text = reader.peek()
                if text is None:
                    return UNKNOWN
                if depth == 0 and text == "=":
                    break
                depth += {"<": 1, "{": 1, "(": 1, "[": 1, ">": -1, "}": -1, ")": -1, "]": -1}.get(text, 0)
                reader.next()
        reader.expect("=")
        # () : T => ( {...} ) 或 () => ({...})
        if reader.peek()[1] == "(" and _is_arrow(reader):
            reader.next()
            reader.skip_until((")",))
            reader.expect(")")
            while reader.peek()[0] is not None and reader.peek()[0] != "arrow":
                reader.next()
            reader.next()
            if reader.peek()[1] != "(":
                return UNKNOWN
        return reader.value()
    except SyntaxProblem:
        return UNKNOWN


def _is_arrow(reader):
    probe = Reader(reader.tokens, reader.index + 1)
    probe.skip_until((")",))
    if not probe.accept(")"):
        return False
    if probe.peek()[0] == "arrow":
        return True
    if probe.accept(":"):
        for _ in range(12):
            if probe.peek()[0] == "arrow":
                return True
            if probe.peek()[0] is None or probe.peek()[1] in (";", "="):
                return False
            probe.next()
    return False


def imports(source):
    """{識別字: 模組路徑}"""
    result = {}
    for body, module in re.findall(r"import\s+(?:type\s+)?\{([^}]*)\}\s+from\s+'([^']+)'", source):
        for part in body.split(","):
            part = re.sub(r"^\s*type\s+", "", part.strip())
            if part:
                original, _, alias = part.partition(" as ")
                result[(alias or original).strip()] = module
    return result

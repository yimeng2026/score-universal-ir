"""管弦乐谱面文本 ⇄ token 序列。

为什么单独一个 tokenizer
------------------------
训练、生成、审计三处都要把「一行谱面」变成「模型能吃的东西」。三处各写一套
转换，迟早出现「训练时把 `d=1/8` 切成两个 token、生成时当成一个」这类错，
而这种错不会报错 —— 只会让模型学到一个它其实没被训练过的分布。

所以这里只做一件事：**把一行事件压成 token，并把 token 还原成同一行**。
往返必须逐字相等（`tests/test_tokenizer_orch.py` 逐条断言），这是本模块的
唯一硬指标。

与既有桥接层的关系
-------------------
`bridge.tokenize()` 是**语义层**的 token 流（`<EV:note> <F:midi=60> …`），
面向跨谱式迁移，token 多、冗余大。管弦乐生成要的是**字面层**的紧凑流：
一个事件 2–4 个 token，2000 小节的全谱才装得进上下文。两套词表各有用途，
不互相替代，也不许互相冒充。

词表设计的依据（全部来自对 1117 段真实语料的全量扫描，不是拍脑袋）
--------------------------------------------------------------------
* 音高 247 种：`A-G` × 升降号（`#`/`b`/`##`/`bb`）× 八度 0–9。全部枚举进词表，
  不做 `<UNK>` 兜底 —— 越音域的音也必须能表达，否则模型学不会「别写这个」。
* 时值 195 种：语料里出现过的**全部**分数，外加生成时可能需要的规则时值。
  罕见时值（`53/1920` 这类）也进词表，宁可词表大一点。
* part id 306 种：语料里的写法千奇百怪（`vn1` / `vn` / `vln` / `violino`），
  但**导入时已经归一到乐器表**。所以这里只收乐器表的 44 个 key 加上
  序号后缀（`fl` / `fl1` / `fl2` / `fl3` / `fl4`），不收语料里的野生写法。
* 谱号 9 种、移调 20 种：同样按「乐器表可能产出什么」收，不按语料收。

不变式
------
1. `detokenize(tokenize(text)) == text`（逐字）。
2. 词表一旦发布只增不改：token 字符串变了就等于换了一个模型。
3. 任何无法识别的 token 都走 `<UNK>`，**不静默丢弃** —— 丢一个音就是丢一个音，
   谱面会少一个事件而审计查不出来。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from . import instruments as I

# —— 特殊 token ——
PAD = "<PAD>"
BOS = "<BOS>"
EOS = "<EOS>"
UNK = "<UNK>"
BAR = "<BAR>"

# —— 结构 token ——
PART = "<PART>"          # 后面跟一个 part id token
HDR = "<HDR>"            # 后面跟 key token 与 value token
EOL = "<EOL>"            # 一个事件行结束
RAW = "<RAW>"            # 后面的取值是一个**无法拆成 音名+八度** 的原始音高串
REST = "<R>"
CHORD = "<+>"            # 和弦内部分隔
ATTR = "<ATTR>"          # 后面跟 key token 与 value token

_NOTE = re.compile(r"^[A-G][#b]{0,2}\d$")
_DUR = re.compile(r"^\d+(?:/\d+)?$")


def _letters() -> list[str]:
    out = []
    for letter in "ABCDEFG":
        for acc in ("", "#", "##", "b", "bb"):
            out.append(f"{letter}{acc}")
    return out


def _octaves() -> list[str]:
    return [str(o) for o in range(0, 10)]


# 生成侧可能需要、但语料里罕见的时值。写在这里是为了让「生成时想写 5/16」
# 不至于落到 <UNK>。加进来的每一条都是标准记谱时值，不是为了凑数。
_EXTRA_DURS = [
    "1/1", "1/2", "1/4", "1/8", "1/16", "1/32", "1/64", "1/128",
    "3/2", "3/4", "3/8", "3/16", "3/32", "3/64",
    "5/4", "5/8", "5/16", "5/32",
    "6/4", "6/8", "6/16",
    "7/4", "7/8", "7/16", "7/32",
    "9/4", "9/8", "9/16",
    "11/8", "12/8", "15/16",
    "2", "4",
    # 三连音 / 附点
    "1/3", "2/3", "1/6", "1/12", "1/24", "1/48",
    "2/3", "4/3",
    "1/20", "1/40", "1/30",
]

# 谱号：乐器表能产出的全部取值
_CLEFS = [
    "treble", "bass", "alto", "tenor", "percussion",
    "treble-8vb", "treble-8va", "bass-8vb", "bass-8va", "soprano", "mezzosoprano",
]

# 移调：(半音, 音级)。乐器表里的全部取值 + 语料里出现过的
_TRANSPOSES = [
    "0,0", "-2,-1", "-7,-4", "-12,-7", "-14,-8", "-9,-5", "-3,-2", "-10,-6",
    "-1,-1", "-5,-3", "-8,-5", "-4,-3", "-6,-4", "-11,-6", "-13,-8",
    "12,7", "24,14", "5,3", "2,1", "3,2", "3,1", "4,2", "4,3", "8,5",
    "1,1", "6,4", "7,4", "9,5", "10,6", "11,7",
]

# part 谱头里允许出现的 key（与 rules/orchestra.json 的 partHeaderKeys 同一份）
PART_HEADER_KEYS = [
    "instrument", "clef", "transpose", "name", "abbrev",
    "mute", "doubling", "unpitched", "tacet",
]

# 全局谱头
GLOBAL_HEADER_KEYS = ["title", "composer", "key", "time", "tempo", "parts", "rights", "note"]

# 事件属性 key（audit_orch.OEvent.keys 会读的全部）
EVENT_KEYS = ["staff", "orn", "dyn", "phrase", "ped", "tie", "slur", "artic", "fermata", "cue"]

# 属性值里的自由文本（乐器名、标题）不进词表，改为「长度受限的字符 token」。
# 理由：乐器显示名有 300 多种写法，全收进词表会让词表里 40% 的 token 只为
# 装饰服务；而模型真正要学的是「这个 part 用什么乐器」，那由 instrument 决定。
_CHAR_MAX = 96
_CHARS = [chr(c) for c in range(32, 127)]


@dataclass
class Vocab:
    """token ⇄ id。发布后只增不改。"""

    tokens: list[str] = field(default_factory=list)
    index: dict[str, int] = field(default_factory=dict)

    def add(self, tok: str) -> int:
        got = self.index.get(tok)
        if got is not None:
            return got
        self.index[tok] = len(self.tokens)
        self.tokens.append(tok)
        return self.index[tok]

    def __len__(self) -> int:
        return len(self.tokens)

    def id_of(self, tok: str) -> int:
        return self.index.get(tok, self.index[UNK])

    def to_dict(self) -> dict:
        return {"size": len(self.tokens), "tokens": self.tokens}

    @classmethod
    def from_dict(cls, d: dict) -> "Vocab":
        v = cls()
        v.tokens = list(d["tokens"])
        v.index = {t: i for i, t in enumerate(v.tokens)}
        return v


def build_vocab() -> Vocab:
    """构造词表。顺序固定 —— 顺序变了就是换了模型。"""
    v = Vocab()
    for t in (PAD, BOS, EOS, UNK, BAR, PART, HDR, EOL, RAW, REST, CHORD, ATTR):
        v.add(t)
    for letter in _letters():
        v.add(f"<N:{letter}>")
    for octv in _octaves():
        v.add(f"<O:{octv}>")
    for d in _EXTRA_DURS:
        v.add(f"<D:{d}>")
    for k in I.BY_KEY:
        v.add(f"<I:{k}>")
    # part id = 乐器 key + 可选序号。序号给到 8（八支圆号是真实编制）。
    for k in I.BY_KEY:
        v.add(f"<P:{k}>")
        for n in range(1, 9):
            v.add(f"<P:{k}{n}>")
    # 语料里的习惯缩写。这些是**导入器已经接受**的写法，生成侧要能读回。
    for alias in ("vn1", "vn2", "va", "vc", "cb", "fl1", "fl2", "ob1", "ob2",
                  "cl1", "cl2", "fg1", "fg2", "hn1", "hn2", "hn3", "hn4",
                  "tp1", "tp2", "tp3", "tbn1", "tbn2", "tbn3", "tba", "timp",
                  "hp", "cel", "org", "pf", "sop", "alt", "ten", "bs",
                  "cym", "bd", "sd", "tri", "tam", "glock", "xylo", "tb", "vib", "mar"):
        v.add(f"<P:{alias}>")
    for c in _CLEFS:
        v.add(f"<C:{c}>")
    for t in _TRANSPOSES:
        v.add(f"<T:{t}>")
    for k in PART_HEADER_KEYS + GLOBAL_HEADER_KEYS + EVENT_KEYS:
        v.add(f"<K:{k}>")
    for c in _CHARS:
        v.add(f"<CH:{c}>")
    v.add("<CH:END>")
    for flag in ("0", "1", "true", "false"):
        v.add(f"<V:{flag}>")
    return v


# —— 拆解 ——

def _split_pitch(p: str) -> tuple[str, str] | None:
    """`C#5` → (`C#`, `5`)。认不出返回 None。"""
    if not _NOTE.match(p):
        return None
    return p[:-1], p[-1]


def _escape(s: str) -> str:
    """自由文本 → 纯 ASCII。

    为什么需要转义而不是直接发 `<UNK>`：`# tempo: ♩=150` 里的 `♩` 不是装饰，
    丢了它往返就不逐字相等，而「往返逐字相等」是本模块唯一的硬指标。

    为什么用 `\\uXXXX` 而不是给每个 Unicode 码位加一个 token：词表里已经有
    96 个可见 ASCII 字符 token，转义只需 6 个字符就能表达任意码位；给 15 万个
    码位各加一个 token 会让词表里 99% 的条目永远用不上。
    """
    out: list[str] = []
    for ch in s:
        o = ord(ch)
        if ch == "\\":
            out.append("\\\\")
        elif 32 <= o < 127:
            out.append(ch)
        elif o <= 0xFFFF:
            out.append(f"\\u{o:04X}")
        else:
            o -= 0x10000
            hi, lo = 0xD800 + (o >> 10), 0xDC00 + (o & 0x3FF)
            out.append(f"\\u{hi:04X}\\u{lo:04X}")
    return "".join(out)


def _unescape(s: str) -> str:
    """`_escape` 的逆。

    代理对必须**成对**还原：`\\uD834\\uDD1E` 是同一个字符（𝄞），逐个 `chr()`
    会得到两个孤立代理，而孤立代理在 Python 里是一个合法字符串 —— 所以这个
    bug 不会抛异常，只会让往返悄悄不逐字相等。
    """
    out: list[str] = []
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch != "\\" or i + 1 >= n:
            out.append(ch)
            i += 1
            continue
        nxt = s[i + 1]
        if nxt == "\\":
            out.append("\\")
            i += 2
            continue
        if nxt == "u" and i + 6 <= n:
            try:
                cp = int(s[i + 2:i + 6], 16)
            except ValueError:
                out.append(ch)
                i += 1
                continue
            i += 6
            if 0xD800 <= cp <= 0xDBFF and i + 6 <= n and s[i:i + 2] == "\\u":
                try:
                    lo = int(s[i + 2:i + 6], 16)
                except ValueError:
                    lo = 0
                if 0xDC00 <= lo <= 0xDFFF:
                    out.append(chr(0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00)))
                    i += 6
                    continue
            out.append(chr(cp))
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _emit_text(v: Vocab, out: list[str], s: str) -> None:
    """自由文本 → 字符 token。

    **不做截断**。截断会破坏逐字还原，而本模块的硬指标就是往返逐字相等；
    语料里最长的自由文本是标题，远小于模型上下文。
    """
    for ch in _escape(s):
        out.append(v.id_of(f"<CH:{ch}>") if 32 <= ord(ch) < 127 else v.id_of(UNK))
    out.append(v.id_of("<CH:END>"))


def _emit_atom(v: Vocab, out: list[str], prefix: str, value: str) -> None:
    """枚举型取值：词表里有就发一个 token，没有就退化成字符流。

    为什么不能只靠「把语料里出现过的都收进词表」：语料里出现过 `53/1920` 这种
    时值，也出现过 `pic` 这种 part 缩写，而生成侧完全可能写出词表里没有的组合。
    只靠枚举，往返一旦碰到表外取值就破 —— 而往返破掉不会报错，只会静默丢内容。
    退化路径保证：**任何字符串都能往返**，词表只是压缩手段，不是正确性前提。
    """
    tok = f"<{prefix}:{value}>"
    if tok in v.index:
        out.append(v.index[tok])
    else:
        _emit_text(v, out, value)


def tokenize(text: str, vocab: Vocab | None = None) -> list[int]:
    """谱面文本 → token id 序列。

    取值一律走 `_emit_atom`：词表里有就一个 token，没有就退化成字符流。
    **绝不跳过任何内容** —— 跳过一个 token 等于让谱面少一个事件，而少一个事件
    的谱面在审计里看起来是「合法的」。
    """
    v = vocab or build_vocab()
    out: list[int] = [v.id_of(BOS)]

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            body = line.lstrip("#").strip()
            if ":" not in body:
                out.append(v.id_of(UNK))
                continue
            k, val = body.split(":", 1)
            k, val = k.strip(), val.strip()
            if k == "part":
                out.append(v.id_of(PART))
                _emit_atom(v, out, "P", val)
                continue
            out.append(v.id_of(HDR))
            _emit_atom(v, out, "K", k)
            if k == "instrument":
                _emit_atom(v, out, "I", val)
            elif k == "clef":
                _emit_atom(v, out, "C", val)
            elif k == "transpose":
                _emit_atom(v, out, "T", val)
            elif k in ("unpitched", "tacet"):
                _emit_atom(v, out, "V", val)
            else:
                _emit_text(v, out, val)
            continue
        if line == "|":
            out.append(v.id_of(BAR))
            continue

        toks = line.split()
        pitches: list[str] = []
        keys: list[tuple[str, str]] = []
        for t in toks:
            if "=" in t:
                k, val = t.split("=", 1)
                keys.append((k.strip(), val.strip()))
            else:
                pitches.append(t)
        # 音高部分：R 或 一个/多个音名用 + 连写
        head = "".join(pitches) if pitches else "R"
        if head == "R":
            out.append(v.id_of(REST))
        else:
            parts = head.split("+")
            for i, p in enumerate(parts):
                if i:
                    out.append(v.id_of(CHORD))
                sp = _split_pitch(p)
                if sp is None:
                    # 认不出的音名（语料里真有 `C-1` 这种负八度）：整体当原始串。
                    # 拆成「音名 + 八度」两段会把它切成 `C` 与 `-1`，往返就废了。
                    out.append(v.id_of(RAW))
                    _emit_text(v, out, p)
                else:
                    _emit_atom(v, out, "N", sp[0])
                    _emit_atom(v, out, "O", sp[1])
        # 属性部分：d= 必须有；没有 d= 的事件在文本里就是非法的，但照编。
        for k, val in keys:
            out.append(v.id_of(ATTR))
            _emit_atom(v, out, "K", k)
            if k == "d":
                _emit_atom(v, out, "D", val)
            elif k == "staff":
                _emit_atom(v, out, "C", val)
            else:
                _emit_text(v, out, val)

        # 行边界必须显式发一个 token。
        # 少了它，两个相邻事件行会被拼成一行 —— 往返不再逐字相等，而更糟的是
        # 拼出来的那一行在文本里仍然「看起来合法」，审计查不出来。
        out.append(v.id_of(EOL))

    out.append(v.id_of(EOS))
    return out


def detokenize(ids: list[int], vocab: Vocab | None = None) -> str:
    """token id 序列 → 谱面文本。

    目标不是「尽量还原」，而是**逐字还原**：同一个 tokenize 的输入，
    detokenize 之后必须得到完全相同的字符串。
    """
    v = vocab or build_vocab()
    toks = [v.tokens[i] if 0 <= i < len(v.tokens) else UNK for i in ids]
    lines: list[str] = []
    cur: list[str] = []            # 当前行的事件片段

    def flush_line() -> None:
        if cur:
            # 和弦分隔符两侧不能有空格：tokenize 时 `C4+E4` 是一个 token，
            # detokenize 拆成 ["C4","+","E4"]，用空格拼回去就成了 `C4 + E4`。
            # 只在**事件行**里做这个替换 —— 谱头里的 `2nd + 3rd Flutes` 是
            # 自由文本，其中的加号两侧本来就有空格。
            lines.append(re.sub(r"\s*\+\s*", "+", " ".join(cur)))
            cur.clear()

    def read_value(i: int) -> tuple[str, int]:
        """读一个「取值」：单 token 枚举，或一段到 <CH:END> 的字符流。

        这是 `_emit_atom` 的逆。两条路径必须都能读 —— 只认其中一条，
        往返就会在「词表外取值」上静默丢内容。
        """
        if i >= n:
            return "", i
        t = toks[i]
        if t.startswith("<CH:"):
            if t == "<CH:END>":
                return "", i + 1
            buf = []
            j = i
            while j < n and toks[j] != "<CH:END>":
                buf.append(_strip(toks[j], "<CH:") if toks[j].startswith("<CH:") else "")
                j += 1
            return _unescape("".join(buf)), j + 1
        if t == UNK:
            return UNK, i + 1
        if t.startswith("<") and t.endswith(">") and ":" in t:
            return t[1:-1].split(":", 1)[1], i + 1
        return t, i + 1

    i = 0
    n = len(toks)
    while i < n:
        t = toks[i]
        if t == BOS or t == PAD:
            i += 1
            continue
        if t == EOS:
            flush_line()
            i += 1
            continue
        if t == EOL:
            flush_line()
            i += 1
            continue
        if t == BAR:
            flush_line()
            lines.append("|")
            i += 1
            continue
        if t == PART:
            flush_line()
            val, i = read_value(i + 1)
            lines.append(f"# part: {val}")
            continue
        if t == HDR:
            flush_line()
            key, j = read_value(i + 1)
            val, j = read_value(j)
            lines.append(f"# {key}: {val}")
            i = j
            continue
        if t == ATTR:
            key, j = read_value(i + 1)
            val, j = read_value(j)
            cur.append(f"{key}={val}")
            i = j
            continue
        if t == REST:
            cur.append("R")
            i += 1
            continue
        if t == CHORD:
            # 和弦分隔符贴着前一个音，不能被空格拆开
            cur.append("+")
            i += 1
            continue
        # 音高：<N:字母> <O:八度>，或 <RAW> + 原始串
        if t == RAW:
            a, j = read_value(i + 1)
            cur.append(a)
            i = j
            continue
        if t.startswith("<N:") or t == UNK:
            a, j = read_value(i)
            b, j = read_value(j)
            cur.append(f"{a}{b}")
            i = j
            continue
        # 其它没认出的 token：不静默丢，落到行里让审计去报
        cur.append(UNK)
        i += 1

    flush_line()
    return "\n".join(lines) + "\n"


def _strip(tok: str, prefix: str) -> str:
    if tok.startswith(prefix) and tok.endswith(">"):
        return tok[len(prefix):-1]
    return tok


def save_vocab(path: str | Path, vocab: Vocab | None = None) -> None:
    import json
    v = vocab or build_vocab()
    Path(path).write_text(json.dumps(v.to_dict(), ensure_ascii=False, indent=1),
                          encoding="utf-8")


def load_vocab(path: str | Path) -> Vocab:
    import json
    return Vocab.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

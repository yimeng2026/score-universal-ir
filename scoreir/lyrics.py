"""终曲合唱的原创歌词。

为什么单独一个模块
------------------
`structure_orch._chorus_forces` 是硬判据：合唱终曲的 SATB 四个声部**必须带歌词**。
没有歌词的合唱声部在谱面上就是一件没人知道唱什么的乐器 —— 这条判据说的就是这个。

歌词从哪来
----------
**全部原创**。作品与《金蛇狂舞》是「同源气质」而非「同素材」：不引用聂耳的旋律，
也不引用任何现成歌词。这里写的是为本曲终曲《万灯》新写的词，取意蛇年新春、
万灯照夜、锣鼓迎春。

怎么分配
--------
谱面事件数由 conform 决定（每小节的时值网格），所以歌词按**事件顺序**分配，
而不是按小节。四个声部错开相位，形成卡农式的层叠。

音节与事件一一对应：一个事件一个汉字。休止符不占字（唱不了）。
"""

from __future__ import annotations

from dataclasses import dataclass

# 终曲《万灯》歌词。每句一行，句内用空格分顿（顿只影响换气，不影响字数）。
# 写的时候按「七言为主、夹五言」的中国民间唱词习惯，全篇押「ai / ao」韵。
_VERSES: tuple[str, ...] = (
    "万灯起 照长街",
    "金蛇舞 迎春来",
    "鼓声急 锣声彻",
    "千家灯 照夜白",
    "灯如海 人如潮",
    "一年春 在今宵",
    "蛇行去 旧岁消",
    "灯不灭 春不老",
    "东边起 西边明",
    "南街暖 北巷清",
    "孩童笑 老叟宁",
    "一盏灯 一家人",
    "锣三响 鼓三通",
    "蛇腾雾 灯映空",
    "旧年尽 新岁逢",
    "万灯起 照长街",
    "金蛇舞 迎春来",
    "长街暖 夜未央",
    "灯千盏 照归航",
    "鼓声远 锣声长",
    "春常在 灯常亮",
    "万灯起 照长街",
    "金蛇舞 迎春来",
    "万家灯 一轮月",
    "照见旧年 照见新岁",
    "照见归人 照见离别",
    "灯不熄 春不歇",
    "万灯起 照长街",
)

# 各声部的相位差（以字为单位）。女高音先进，其余依次错开，
# 形成层叠而不是齐唱 —— 齐唱的合唱在 735 小节里会单调得没法听。
_PHASE = {"soprano": 0, "alto": 4, "tenor": 8, "bass-voice": 12}

# 声部对应的乐器 key（与 instruments.py 一致，不另起名字）
_VOICE_KEYS = frozenset(_PHASE)


def _chars() -> list[str]:
    """歌词展开成单字序列（去顿号、去空格）。"""
    out: list[str] = []
    for line in _VERSES:
        out.extend(ch for ch in line if not ch.isspace())
    return out


CHARS: tuple[str, ...] = tuple(_chars())


@dataclass
class LyricPlan:
    """一个声部的歌词分配结果。"""

    part_id: str
    assigned: int = 0          # 实际分配了几个字
    skipped_rest: int = 0      # 因休止跳过了几个事件

    def as_dict(self) -> dict:
        return {"part": self.part_id, "assigned": self.assigned,
                "skippedRest": self.skipped_rest}


def assign(voice_key: str, part_text: str, *, max_chars: int = 0) -> tuple[str, LyricPlan]:
    """给一个声部的谱面文本逐事件配歌词。

    `voice_key` 是**乐器表的 key**（`soprano` / `alto` / `tenor` / `bass-voice`），
    不是 part id（`sop` / `alt`）。第一版拿 part id 去查 _PHASE，结果四个字都
    没配上一个 —— 判据照报「整个声部没有歌词」，而原因只是键名对不上。

    休止符不配字（唱不了），小节线与谱头原样保留。
    返回 (带歌词的文本, 账)。
    """
    if voice_key not in _PHASE:
        return part_text, LyricPlan(voice_key)

    chars = CHARS
    n = len(chars)
    if n == 0:
        return part_text, LyricPlan(voice_key)
    cursor = _PHASE[voice_key]
    plan = LyricPlan(voice_key)
    out: list[str] = []

    for line in part_text.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s == "|":
            out.append(line)
            continue
        # 事件行：`C5 d=1/2` 或 `R d=1/2`
        head = s.split()[0] if s.split() else ""
        if head == "R":
            plan.skipped_rest += 1
            out.append(line)
            continue
        if max_chars and plan.assigned >= max_chars:
            out.append(line)
            continue
        ch = chars[cursor % n]
        cursor += 1
        plan.assigned += 1
        out.append(f"{line} lyric={ch}")

    return "\n".join(out) + ("\n" if part_text.endswith("\n") else ""), plan


def verses() -> tuple[str, ...]:
    return _VERSES


def char_count() -> int:
    return len(CHARS)

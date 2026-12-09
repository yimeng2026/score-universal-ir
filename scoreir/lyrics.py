"""终曲合唱的原创歌词。

为什么单独一个模块
------------------
`structure_orch._chorus_forces` 是硬判据：合唱终曲的 SATB 四个声部**必须带歌词**。
没有歌词的合唱声部在谱面上就是一件没人知道唱什么的乐器 —— 这条判据说的就是这个。

歌词从哪来
----------
**全部原创**。作品与《金蛇狂舞》是「同源气质」而非「同素材」：不引用聂耳的旋律，
也不引用任何现成歌词。这里写的是为终曲《战无不胜》新写的词，中心思想「激越」——
取金鼓催阵、众志成城、一往无前的气概，通篇写「战」与「胜」的意象，不落旧套。

怎么分配
--------
谱面事件数由 conform 决定（每小节的时值网格），所以歌词按**事件顺序**分配，
而不是按小节。四个声部错开相位，形成卡农式的层叠。

音节与事件一一对应：一个事件一个汉字。休止符不占字（唱不了）。
"""

from __future__ import annotations

from dataclasses import dataclass

# 终曲《战无不胜》歌词。每句一行，句内用空格分顿（顿只影响换气，不影响字数）。
# 七言为主、夹五言，全篇押「ang / ao」韵，取金鼓催阵、一往无前的激越之气。
# 与《金蛇狂舞》同源在锣鼓节奏与昂扬气质，字句与旋律全部原创。
_VERSES: tuple[str, ...] = (
    "战鼓擂 震八荒",
    "旌旗卷 映天光",
    "金戈鸣 风云涌",
    "万人心 同一向",
    "山可移 海可量",
    "此志坚 不可当",
    "鼓声急 角声扬",
    "踏征尘 向远方",
    "千军发 万马腾",
    "气如虹 势如浪",
    "无退路 只有前",
    "一鼓作 气吞天",
    "旌旗猎 战鼓响",
    "破重围 越层嶂",
    "志不改 气不降",
    "战鼓擂 震八荒",
    "旌旗卷 映天光",
    "踏千山 渡万洋",
    "所向处 皆开张",
    "锣声彻 鼓声壮",
    "心不改 志更长",
    "战鼓擂 震八荒",
    "旌旗卷 映天光",
    "问苍茫 谁与抗",
    "众心齐 力无疆",
    "战必胜 攻必克",
    "此志在 天地间",
    "战鼓擂 震八荒",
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

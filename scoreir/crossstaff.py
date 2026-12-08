"""跨谱表记谱的**字面契约与几何契约**：一份定义，两层共用。

为什么又是单独一个模块
----------------------
`staff=bass` 会被三处读到：语义审计（判「这一跨有没有把音写远」）、大谱表渲染
（决定画在哪片谱表、符干朝哪边）、以及 `_voice_clef` 的声部归属。若三处各写一套
「哪个声部算哪片谱表」的映射，就会出现上一轮 `d=1` 那种「字面认 A、渲染认 B、
判据认 C」——三层都不报错，但合起来是错的。

所以这里只放：
    * 词表（合法值、错误信息）
    * 声部 → 谱表的归属（**唯一一份**，渲染与审计共用）
    * 加线数计算（同一套公式，渲染画几根、审计就数几根）

不放判定结论，也不放绘制代码。

记谱约定
--------
    E4+G4+C5 d=1/2 staff=treble     左手和弦写进高音谱表（双手交叉 / 越位）
    A3 d=1/4 staff=bass             右手旋律下探到低音谱表

不写 `staff=` 就是「按声部的本行谱表」。跨谱表是**例外**，所以要显式写，
不做「哪个加线少就往哪边挪」的自动推断 —— 自动推断会让四部已交付的旧谱
一夜之间换一遍版面，而演奏者读的是**写出来的**谱，不是推断出来的谱。

符干朝哪边
----------
跨谱表的符干一律**指回本行**：左手写在高音谱表上，符干朝下（指向低音谱表）；
右手写在低音谱表上，符干朝上。这是刻谱惯例里唯一可靠的归属暗示 ——
没有它，一根单独的符干在两片谱表之间属于谁，谁也说不清。
"""

from __future__ import annotations

from typing import Sequence

# 两片谱表的合法名。只认这两个词：接受 rh / lh 这类声部名会让
# 「写了 staff=rh 到底是想说哪片谱表」变成第二个需要解释的问题。
STAFFS: tuple[str, ...] = ("treble", "bass")

# 谱表底线音级：高音谱表底线 E4、低音谱表底线 G2（音级 = 八度 * 7 + 字母序）
BOTTOM_STEP: dict[str, int] = {"treble": 30, "bass": 18}

LETTER_STEP = {"C": 0, "D": 1, "E": 2, "F": 3, "G": 4, "A": 5, "B": 6}

# 声部名 → 谱表。放在这里而不是渲染器里：审计也必须认同一套名字，
# 否则「渲染画在低音、审计认为它本来就在低音」这种假清白查不出来。
_VOICE_TREBLE = frozenset({"rh", "right", "treble", "s", "soprano", "1", "r"})
_VOICE_BASS = frozenset({"lh", "left", "bass", "a", "b", "2", "l"})

# 语义判据代码（CODES 在 audit_sem.py 里登记，这里只给名字，避免循环 import）
CODE_STAFF_INVALID = "staff_invalid"
CODE_CROSSSTAFF_REDUNDANT = "crossstaff_redundant"
CODE_CROSSSTAFF_EXCESS = "crossstaff_excess"


def voice_clef(voice: str, order: Sequence[str] = ()) -> str:
    """声部默认写在哪片谱表上。认不出名字时按它在 `voices:` 里的位次判。"""
    v = str(voice or "").lower()
    if v in _VOICE_TREBLE:
        return "treble"
    if v in _VOICE_BASS:
        return "bass"
    try:
        return "treble" if list(order).index(voice) == 0 else "bass"
    except ValueError:
        return "treble"


def parse_staff(raw: str | None) -> tuple[str, str]:
    """→ (谱表名, 错误说明)。错误说明为空表示合法。"""
    if raw is None or not str(raw).strip():
        return "", ""
    value = str(raw).strip().lower()
    if value not in STAFFS:
        return "", (f"未知的谱表「{raw}」，只能用 "
                    f"{' / '.join(STAFFS)}（跨谱表写 staff=另一片谱表）")
    return value, ""


def ledger_count(step: int, clef: str) -> int:
    """这个音级写在这片谱表上要挂几根加线。

    与 `render_piano._draw_ledger` 同一套规则：线位与底线相差偶数个半格，
    谱表外第一根加线在 `bottom-2`（下）或 `bottom+10`（上）。
    两边必须一致 —— 审计数「跨过去要几根」、渲染就画几根，否则判据和产物会各说各话。
    """
    b = BOTTOM_STEP.get(clef, 30)
    if step <= b - 2:
        return (b - 2 - step) // 2 + 1
    if step >= b + 10:
        return (step - (b + 10)) // 2 + 1
    return 0


def stem_up_for(steps: Sequence[int], home: str, target: str, mid: int) -> bool:
    """符干方向：跨谱表时指回本行，否则按「离中线最远的音」判。

    `mid` 是目标谱表的中线音级。本行的中线对跨谱表的音没有意义 ——
    所以这里不混用两种判法，而是先问「是不是跨谱表」。
    """
    if target != home:
        # 本行在上（高音）→ 符干朝上；本行在下 → 朝下
        return home == "treble"
    if not steps:
        return True
    return (max(steps) - mid) <= (mid - min(steps))


def describe() -> str:
    return (f"跨谱表 {len(STAFFS)} 种目标（{', '.join(STAFFS)}）；"
            f"符干指回本行；加线数按同一公式计算")

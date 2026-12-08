"""踏板与装饰音的**字面契约**：一份定义，三层共用。

为什么单独一个模块
------------------
`ped=down` / `orn=grace:D5` 这样的写法会同时被三处读到：语义审计（判配对与合法性）、
大谱表渲染（画符号）、结构审计（按体裁判该不该用）。如果三处各写一套正则，就会出现
「字面认 A、渲染认 B、判据认 C」—— 前几轮踩过的 `d=1` 三层语义不一致就是这么来的。

所以这里只放**词表与解析**，不放任何判定逻辑，也不放任何绘制逻辑。判定在
audit_sem.py / structure.py，绘制在 render_piano.py，但认不认得一个写法由这里说了算。

记谱约定（都挂在已有事件行上，不新增行类型、不占拍）
----------------------------------------------------
    C5 d=1/4 ped=down                 踩下踏板
    E5 d=1/2 ped=up                   抬起踏板
    G5 d=1/4 ped=change               半踏板换（抬 + 立即踩，同一点）
    D5 d=1/2 orn=grace:C5             短倚音（小符头带斜线，不占时值）
    E5 d=1/2 orn=app:C5               长倚音（小符头，不带斜线）
    F5 d=1   orn=trill                颤音
    G5 d=1/2 orn=mordent              上波音
    A5 d=1/2 orn=mordent-lower        下波音
    B5 d=1/2 orn=turn                 回音
    C5 d=1   orn=grace:D5,trill       多个装饰音用逗号分隔

踏板是**整曲一条时间线**，不分声部：写在哪个声部的事件上都作用于同一架钢琴。
装饰音必须依附一个发声的音符，挂在休止上没有意义。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

PEDAL_ACTIONS: frozenset[str] = frozenset({"down", "up", "change"})

# 需要额外音高的装饰音（倚音类）
GRACE_KINDS: frozenset[str] = frozenset({"grace", "app"})
# 只画在主音上方的装饰音
PLAIN_KINDS: frozenset[str] = frozenset({
    "trill", "tr", "mordent", "mordent-lower", "turn", "arpeggio",
})
ORNAMENT_KINDS: frozenset[str] = GRACE_KINDS | PLAIN_KINDS

# 与 audit_sem._NOTE 同一套写法，避免一处认 D#5 另一处不认
_NOTE = re.compile(r"^[A-G][#b]?\d$")
_SEP = re.compile(r"[,;]")

# 语义判据代码（CODES 在 audit_sem.py 里登记，这里只给名字，避免循环 import）
CODE_PEDAL_INVALID = "pedal_invalid"
CODE_PEDAL_UNMATCHED = "pedal_unmatched"
CODE_PEDAL_DANGLING = "pedal_dangling"
CODE_PEDAL_REPEAT = "pedal_repeat"
CODE_ORNAMENT_UNKNOWN = "ornament_unknown"
CODE_ORNAMENT_ON_REST = "ornament_on_rest"
CODE_GRACE_SAME_PITCH = "grace_same_pitch"


def _letter(pitch: str) -> str:
    """去掉八度数字，比较音名用（D5 与 D4 是同一个音级）。"""
    return _NOTE.match(pitch).group(0)[:-1] if _NOTE.match(pitch) else pitch


@dataclass(frozen=True)
class Ornament:
    kind: str
    pitch: str = ""
    raw: str = ""

    @property
    def is_grace(self) -> bool:
        return self.kind in GRACE_KINDS

    @property
    def slash(self) -> bool:
        """短倚音带斜线，长倚音不带 —— 这是两者的刻谱区别。"""
        return self.kind == "grace"


def parse_pedal(raw: str | None) -> tuple[str, str]:
    """→ (动作, 错误说明)。错误说明为空表示合法。"""
    if raw is None or not str(raw).strip():
        return "", ""
    action = str(raw).strip().lower()
    if action not in PEDAL_ACTIONS:
        return "", f"未知的踏板动作「{raw}」，只能用 down / up / change"
    return action, ""


def parse_ornaments(raw: str | None) -> tuple[list[Ornament], list[str]]:
    """→ (装饰音列表, 错误说明列表)。一个写法不合法不影响同串里其它写法。"""
    if raw is None or not str(raw).strip():
        return [], []
    out: list[Ornament] = []
    errors: list[str] = []
    for token in _SEP.split(str(raw)):
        token = token.strip()
        if not token:
            continue
        if ":" in token:
            kind, _, pitch = token.partition(":")
            kind, pitch = kind.strip().lower(), pitch.strip()
        else:
            kind, pitch = token.lower(), ""
        if kind not in ORNAMENT_KINDS:
            errors.append(f"未知的装饰音「{token}」")
            continue
        if kind in GRACE_KINDS:
            if not pitch:
                errors.append(f"{kind} 必须给出倚音音高（如 orn={kind}:D5）")
                continue
            if not _NOTE.match(pitch):
                errors.append(f"倚音音高「{pitch}」不是合法音名")
                continue
        elif pitch:
            errors.append(f"{kind} 不需要音高，写了「{pitch}」")
            continue
        out.append(Ornament(kind=kind, pitch=pitch, raw=token))
    return out, errors


def validate_event(pitches: list[str], ped: str | None,
                   orn: str | None) -> list[tuple[str, str]]:
    """**单个事件**内能判的错误 → [(code, detail)]。

    跨事件的配对（unmatched / dangling / repeat）交给 audit_sem 的时间线判据。
    """
    out: list[tuple[str, str]] = []
    _action, err = parse_pedal(ped)
    if err:
        out.append((CODE_PEDAL_INVALID, err))
    ornaments, errors = parse_ornaments(orn)
    for e in errors:
        out.append((CODE_ORNAMENT_UNKNOWN, e))
    if ornaments and not pitches:
        out.append((CODE_ORNAMENT_ON_REST, "装饰音挂在休止上，没有可依附的主音"))
    main_letters = {_letter(p) for p in pitches}
    for o in ornaments:
        if o.is_grace and _letter(o.pitch) in main_letters:
            out.append((CODE_GRACE_SAME_PITCH,
                        f"倚音 {o.pitch} 与主音同名，装饰音没有產生新的音级"))
    return out


def describe() -> str:
    return (f"踏板 {len(PEDAL_ACTIONS)} 种动作（{', '.join(sorted(PEDAL_ACTIONS))}）；"
            f"装饰音 {len(ORNAMENT_KINDS)} 种（{', '.join(sorted(ORNAMENT_KINDS))}）")

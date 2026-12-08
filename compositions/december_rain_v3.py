"""《十二月的雨》第三稿——音符一个不改，只加表情层。

第二稿把旋律写好了，但谱面读起来仍是"一格一格的音"。这一稿不碰音高与节奏，
只在谱面上补三类记号，验证一件事：**表情层与音符层是解耦的**。

  * 圆滑线（slur）：每两小节一句，句子内部连起来，句尾断开；
  * 发卡线（hairpin）：B 段第 17 小节起渐强，第 22 小节收到顶，再渐弱；
  * 呼吸点（phrase）：八个乐句的句尾各标一次，供 MIDI 试听做微呼吸。

同一份旋律表、同一套和声、同一个排版器，因此第三稿与第二稿的差异只可能来自
`marks` 参数——这正是"表达"与"内容"分离的证据。

运行：python compositions/december_rain_v3.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from december_rain import HEADERS, render_piano_text  # noqa: E402
from december_rain_v2 import (  # noqa: E402  旋律表与织体直接复用，不复制
    A1, A2, A3, B1, CODA, DYNAMICS, HARMONY, TEXTURE,
)


def phrase_marks(bar_count: int = 36, phrase: int = 2) -> dict[int, dict[str, str]]:
    """每 `phrase` 小节一条圆滑线；每 4 小节标一次呼吸点。

    句尾（第 8/16/24/32 小节）额外标 phrase：渲染器不画它，MIDI 层用它决定
    "这里可以换气"，而不是靠固定时值硬切。
    """
    marks: dict[int, dict[str, str]] = {}
    for start in range(1, bar_count + 1, phrase):
        end = min(start + phrase - 1, bar_count)
        marks.setdefault(start, {})["head"] = "slurStart=true"
        marks.setdefault(end, {})["tail"] = "slurEnd=true"
    for bar in range(4, bar_count + 1, 4):
        marks.setdefault(bar, {})["tail"] = (
            marks.get(bar, {}).get("tail", "") + " phrase=true").strip()

    # B 段（17–24）是全曲雨势最大的地方：17 起渐强，22 收顶后渐弱。
    # 两个收尾都必须带力度：发卡线推到最后没有落点，演奏者只能猜（语义审计
    # audit_sem 的 hairpin_without_target 量的是这个，改之前实测两处都空着）。
    marks.setdefault(17, {})["head"] = "cresc=true slurStart=true"
    marks.setdefault(22, {})["tail"] = "hairpinEnd=true slurEnd=true dyn=ff"
    marks.setdefault(23, {})["head"] = "dim=true"
    # 渐弱收到第 26 小节 —— 那里本来就写了 p，正好是它的落点。
    # 收到 27 就是「26 写 p、27 再写一次 p」，纯噪音。
    marks.setdefault(26, {})["tail"] = (
        marks.get(26, {}).get("tail", "") + " hairpinEnd=true").strip()
    return marks


HEADERS_V3 = [("title", "十二月的雨（第三稿·表情层）")] + HEADERS[1:]


def build_score() -> str:
    return render_piano_text(
        sections=[("A1", A1), ("A2", A2), ("B1", B1), ("A3", A3)],
        harmony=HARMONY,
        texture=TEXTURE,
        dynamics=DYNAMICS,
        coda=CODA,
        headers=HEADERS_V3,
        marks=phrase_marks(),
    )


def main() -> None:
    text = build_score()
    out = (Path(__file__).resolve().parent.parent
           / "corpus" / "scores" / "piano" / "december-rain-v3.txt")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"written {out} | bars={text.count('|')} | lines={len(text.splitlines())}")


if __name__ == "__main__":
    main()

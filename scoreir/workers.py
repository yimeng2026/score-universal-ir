"""骨架块的模型填充器：把 `skeleton` 的 `--worker` 插槽接到 LLM 上。

为什么这件事可以很薄
--------------------
块与块之间不共享上下文（这是并行的前提，也是接缝校验能成立的前提），所以一个 worker
只需要：读任务（段落 / 小节数 / 调号 / 拍号 / 和弦）→ 返回一段乐谱文本。它**不需要**
知道整首曲子长什么样，也不需要知道前后是什么 —— 那正是 `assemble` 的活。

校验不在这一层
--------------
这一层不判断对错。填错了会在 `assemble` 时编译失败或被接缝校验拦下，错误会以
「第 N 块填充失败」的形式出现，而不是被悄悄拼进谱子。判定器只有一处，就是这里不写判定器。
"""

from __future__ import annotations

import re
from typing import Any

from . import llm

BLOCK_PROMPT = """你在为一首钢琴曲的某个乐段写两个声部。只输出乐谱行，不要解释，不要 Markdown 代码围栏。

格式（严格遵守）：
- 第一行是 `# voice: rh`，后面接右手音符；然后一行 `# voice: lh`，接左手音符。
- 单音写 `C5 d=1/4`，和弦用加号连写 `C4+E4+G4 d=1/2`，时值用 d=1/4 / 1/8 / 1/2 / 1。
- 每个小节以 `|` 结尾。必须正好 {bars} 个小节，每小节 {beats} 拍。
- 右手以旋律为主、少用和弦；左手以和弦骨架为主。

乐段信息：
  段落名：{section}
  小节数：{bars}
  调号：{key}
  拍号：{time}
  和弦进行：{chords}
"""


def _strip_fence(text: str) -> str:
    s = text.strip()
    if s.startswith("```"):
        s = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", s)
    return s.strip() + "\n"


def _beats(time_sig: str) -> int:
    m = re.search(r"(\d+)\s*[/_]\s*(\d+)", time_sig or "")
    return int(m.group(1)) if m else 3


def build_prompt(task: dict[str, Any]) -> str:
    chords = [c for c in (task.get("chords") or []) if c]
    bars = task.get("bars") or len(chords) or 4
    return BLOCK_PROMPT.format(
        bars=bars, beats=_beats(str(task.get("time") or "3/4")),
        section=task.get("section") or "A", key=task.get("key") or "C",
        time=task.get("time") or "3/4", chords=" ".join(chords) or "C")


def make_worker(client, *, model: str | None = None, max_tokens: int = 1200):
    """注入式工厂：测试可以塞假客户端，运行时塞真客户端。"""
    def fill(task: dict[str, Any]) -> str:
        reply = client.chat([{"role": "user", "content": build_prompt(task)}],
                            model=model, temperature=None, max_tokens=max_tokens)
        return _strip_fence(reply.content)
    return fill


_CLIENT = None


def llm_worker(task: dict[str, Any]) -> str:
    """模块级 worker，供 `skeleton run --worker scoreir.workers:llm_worker` 直接加载。

    惰性建客户端：没有密钥时不在这里报错，而是让 `Client.chat` 抛出明确原因 ——
    错误要在一个能讲清楚"缺什么"的地方发生，而不是在模块导入时。
    """
    global _CLIENT
    if _CLIENT is None:
        _CLIENT = llm.Client()
    return make_worker(_CLIENT)(task)

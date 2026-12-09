"""LLM 起草器测试：用假 client 验证解析、回退、记账，不碰真实 API。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

from scoreir import gen_orch as G
from scoreir import llm_drafter as LD


class FakeReply:
    def __init__(self, content: str):
        self.content = content


class FakeClient:
    """按序返回预设回复；空串或抛异常可模拟网关故障。"""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0
        self.prompts: list[str] = []

    def chat(self, messages, **kw):
        self.prompts.append(messages[0]["content"])
        r = self.replies[self.calls % len(self.replies)]
        self.calls += 1
        if isinstance(r, Exception):
            raise r
        return FakeReply(r)


@pytest.fixture
def block_part_grid():
    from scoreir.gen_orch import Block, PartPlan
    b = Block(index=1, movement=1, section="A", start_bar=0, end_bar=2,
              key="D gong", time="4/4", chords=["D-maj", "A-maj"], active=["fl1"])
    p = PartPlan(id="fl1", instrument="flute", role="melody")
    grid = G.grid_for("4/4", "normal")   # 8 个事件位 / 小节
    return b, p, grid


def test_prompt_has_range_role_chords(block_part_grid):
    b, p, grid = block_part_grid
    prompt = LD.build_prompt(b, p, grid)
    assert "D 大三和弦" in prompt          # 可读和弦，不是 D-maj
    assert "主题旋律" in prompt            # 角色提示
    assert "C4" in prompt and "C7" in prompt or "–" in prompt  # 给了音域
    assert f"{len(grid)} 个事件位" in prompt
    assert "Markdown" in prompt           # 明确禁止代码块


def test_compound_motif_by_section(block_part_grid):
    """复合动机按曲式段落分配：呈示用 α、副部用 β、展开用 α+β。

    动机只给**领奏组**（配器层决定谁承担主题）：Expo.P 弦乐领奏、Expo.S 木管
    领奏、Dev 按块轮转（start_bar=0 → 弦乐）。所以这里用领奏组的乐器验动机，
    并用非领奏组验证"伴奏不塞主题"。
    """
    from scoreir.gen_orch import Block, PartPlan
    _b, _p, grid = block_part_grid
    vn = PartPlan(id="vn1", instrument="violin", role="melody")     # 弦乐领奏
    fl = PartPlan(id="fl1", instrument="flute", role="melody")      # 木管

    def prompt_of(section: str, part, start: int = 0) -> str:
        bb = Block(index=1, movement=1, section=section, start_bar=start, end_bar=2,
                   key="D gong", time="4/4", chords=["D-maj", "A-maj"], active=[part.id])
        return LD.build_prompt(bb, part, grid)

    # D gong 五声 D E F# A B；α=(0,3,4,3)→D A B A，β=(4,3,1,0)→B A E D
    expo = prompt_of("Expo.P", vn)
    assert "出征问句 α=D、A、B、A" in expo
    side = prompt_of("Expo.S", fl)
    assert "决胜答句 β=B、A、E、D" in side
    dev = prompt_of("Dev", vn)
    assert "D、A、B、A" in dev and "B、A、E、D" in dev and "模进" in dev
    # 铺底声部不塞主题，避免齐奏堆砌
    pad = LD.build_prompt(_b, PartPlan(id="hn1", instrument="french-horn", role="pad"), grid)
    assert "# motif" not in pad
    # 伴奏声部（Expo.P 由弦乐领奏时，长笛不是领奏）不塞主题
    nonlead = prompt_of("Expo.P", fl)
    assert "# motif" not in nonlead


def test_parse_reply_rebuilds_bars(block_part_grid):
    b, p, grid = block_part_grid
    # LLM 写了 4 行音高 + 乱七八糟的解释 + 错的 | + Markdown 围栏
    text = ("```\nC4 1/8\nE4 999\nF#4 1/4\n|\nG4 1/8\n"
            "这是一句解释，不应被解析\nR 1/8\n```")
    parsed = LD.parse_reply(text, grid, bars=2)
    fixed = G.conform(parsed, grid, b.bars, p.id)
    # conform 后恰好 2 小节，每小节 8 个事件位
    bars = [x for x in fixed.splitlines() if x.strip()]
    assert bars.count("|") == 2
    # 音高被保留，解释文字没混进来
    assert "C4" in fixed and "F#4" in fixed and "G4" in fixed
    assert "解释" not in fixed and "999" not in fixed


def test_parse_reply_empty_falls_back(block_part_grid):
    b, p, grid = block_part_grid
    client = FakeClient(["只有解释没有音高\n```\n| | |", ""])
    led = LD.Ledger()
    d = LD.make_llm_drafter(client, ledger=led)
    for _ in range(2):
        text = d(b, p, grid)
    assert led.parse_empty == 2
    assert led.fallbacks == 2
    assert led.calls == 2
    assert led.ok == 0
    # 回退的 pedal 文本合法：有音高、有小节线
    assert "|" in text and any(x[0] in "ABCDEFG" for x in text.split())


def test_client_exception_falls_back(block_part_grid):
    b, p, grid = block_part_grid
    client = FakeClient([RuntimeError("gateway down")])
    led = LD.Ledger()
    d = LD.make_llm_drafter(client, ledger=led)
    text = d(b, p, grid)
    assert led.fallbacks == 1
    assert len(led.errors) == 1
    assert "gateway down" in led.errors[0]
    assert "|" in text


def test_ledger_thread_safe():
    led = LD.Ledger()
    def bump(_):
        for _ in range(500):
            led.hit("calls")
    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(bump, range(8)))
    assert led.calls == 8 * 500

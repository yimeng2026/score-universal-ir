"""LLM 起草器：把 LLM 当作「会写声部的写手」，不是裁判。

为什么能直接接进管线
--------------------
`gen_orch.conform()` 只从起草器输出里取**音高**，时值由代码按网格重建。
所以 LLM 写错时值不会破坏跨 part 对齐 —— 它会写出来的只是「这一格放哪个音」。
审计是唯一裁判：越音域、移调、对位关系一律由 `audit_orch` 判，LLM 的每一条
输出都要过审计与修复，和不训练时用的 pedal 起草器走完全相同的下游。

这跟 `propose.py` 的分工不同
----------------------------
`propose.py` 让 LLM 改**刻谱排版常数**（拱高、行距），是版面优化循环；
这里让 LLM 写**音符**，是声部起草。两者都只「写」不「判」，都把结论交给
可测的判据。

失败纪律（和 KeyPool 的熔断一致）
---------------------------------
* LLM 调用失败 / 空回复 / 解析后一格音都没有 → 记账，回退到 `pedal_drafter`。
  回退是显式记录的（Ledger.fallbacks），不静默伪装成 LLM 成功。
* 不把「模型写得好不好」当结论：好不好由审计缺陷数与美学实测说话。
* 密钥只从 `scoreir.llm.load_config()` 读（仓库外），本模块不碰明文。

用法
----
    from scoreir import llm, llm_drafter
    cfg = llm.load_config()
    client = llm.Client(cfg)
    d = llm_drafter.make_llm_drafter(client)
    text = d(block, part, grid)        # 与 pedal_drafter 同签名
"""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass, field

from . import instruments as I
from . import llm

# 和弦名 → 可读中文，提示里给 LLM 看的是它能理解的描述，不是内部编码。
_CHORD_QUALITY = {
    "maj": "大三和弦", "min": "小三和弦", "dim": "减三和弦", "aug": "增三和弦",
    "maj7": "大七和弦", "min7": "小七和弦", "dom7": "属七和弦", "7": "属七和弦",
    "sus2": "挂二和弦", "sus4": "挂四和弦", "m7b5": "半减七和弦",
}

_ROLE_HINT = {
    "melody": "主题旋律：以级进为主、有清晰的乐句起伏，避免长时间重复同一个音",
    "harmony": "和声内声部：以和弦音为骨架，可作平稳的琶音或保持音，避免跳进堆砌",
    "bass": "低音声部：多用根音与五音，强拍落根音，走向平稳",
    "pad": "铺底声部：长音与和弦音为主，稀疏而稳定，为上方声部让路",
    "color": "色彩声部：点缀性写法，可用高音区泛音式短音或特殊音区，不要太密",
    "tutti": "全奏声部：与整体织体一致，既有和弦骨架也有适度流动",
}

# 解析 LLM 回复：只要「音高（可 + 和弦）」与休止。时值 token 与小节线都被忽略，
# 小节线由 parse_reply 按事件行数重建 —— LLM 写不写、写对写错 | 都不影响对齐。
# 严格匹配 _NOTE 等价的音名，防止把解释文字当音高。
_EVENT = re.compile(r"^([A-G][#b]{0,2}\d(?:\+[A-G][#b]{0,2}\d)*|\bR\b)")


@dataclass
class Ledger:
    """起草账：calls / fallbacks / empty / errors。数量要与 jobs 对得上。

    并发共享一份时必须线程安全：batch 用一个 Ledger 让 8 个 worker 同时加，
    不加锁会丢计数（而「账要记全」是这个仓库的硬线）。
    """

    calls: int = 0
    ok: int = 0
    fallbacks: int = 0
    parse_empty: int = 0
    errors: list[str] = field(default_factory=list)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def hit(self, key: str) -> None:
        with self._lock:
            setattr(self, key, getattr(self, key) + 1)

    def error(self, text: str) -> None:
        with self._lock:
            self.errors.append(text)

    def as_dict(self) -> dict:
        with self._lock:
            return {"calls": self.calls, "ok": self.ok, "fallbacks": self.fallbacks,
                    "parseEmpty": self.parse_empty, "errors": self.errors[:20]}


def _chord_zh(chord: str) -> str:
    """D-maj → D 大三和弦；B-min → B 小三和弦；R → 休止。"""
    if not chord or chord in ("R", "?"):
        return "休止"
    m = re.match(r"^([A-G][#b]?)-(.*)$", chord)
    if not m:
        return chord
    root, quality = m.group(1), m.group(2)
    return f"{root} {_CHORD_QUALITY.get(quality, quality)}"


def _motif_line(block, part) -> str:
    """把计划层的原创**复合动机**按当前段落与调性转成提示，供旋律声部使用。

    复合动机 = α 出征问句 + β 决胜答句（见 `work_plan._MOTIF_CELLS`），两细胞
    共享徵-羽核心、一开一合，构成《金蛇狂舞》式的对答呼应。按曲式段落分配：
    呈示部主部用 α、副部与再现用 β、展开/赋格/尾声用 α+β 变形发展。这样动机
    不只是"反复出现"，而是随曲式推进被呈示—对比—展开—回归，有结构逻辑。

    动机素材复用计划层常量（代码原创、不引现成旋律），计划与起草共用一份事实源。
    只在旋律/全奏声部强调；铺底/低音照和声骨架写，避免齐奏式主题堆砌。
    """
    from . import orchestration as ORCH
    # 只有这一块的领奏组才写主题；伴奏声部（哪怕 role=melody）不抢旋律。
    if not ORCH.is_lead(block.section, block.movement, block.start_bar, part):
        return ""
    try:
        from . import work_plan as W
        # key 实际格式是 "D gong" / "A shang"（空格），也兼容 "D-gong"。
        parts = block.key.replace("-", " ").split()
        tonic = parts[0] if parts else "D"
        mode = parts[1] if len(parts) > 1 else "gong"
        scale = W.scale_of(tonic, mode)

        def cell_zh(key: str) -> str:
            return "、".join(scale[d % len(scale)] for d in W._MOTIF_CELLS[key])

        alpha, beta = cell_zh("alpha"), cell_zh("beta")
        sec = block.section
        if sec in ("Expo.P", "Intro", "Recap.P"):
            return (f"主部主题用出征问句 α={alpha}（停在属音、开放）；"
                    "以此为核心做移位、倒影、节奏伸缩，清晰呈示主题。")
        if sec in ("Expo.S", "Recap.S", "B", "A'", "A''", "Chorale", "Chorale'"):
            return (f"副部/对比主题用决胜答句 β={beta}（停在主音、收束），"
                    f"与问句 α={alpha} 呼应；写出问答对答的结构感。")
        if sec in ("Dev", "Fugato", "Fugue", "Coda", "Expo.TR", "Expo.C", "Solo"):
            return (f"展开/连接段落：以问句 α={alpha} 与答句 β={beta} 两细胞"
                    "交替、模进、裁截与叠置来发展主题，形成推进与紧逼（螺丝结顶），"
                    "不要原样机械重复。")
        # 其余（A / 各变奏）以 α 为主、β 收尾
        return (f"主题以出征问句 α={alpha} 为主、决胜答句 β={beta} 收束，"
                "两细胞共享徵-羽核心，做移位与变形发展。")
    except Exception:                                    # 动机信息不可得时不添乱
        return ""


def build_prompt(block, part, grid, *, bars_hint: str = "") -> str:
    """给 LLM 的写谱提示。字段与 make_model_drafter 同源，但额外给了
    乐器音域 / 声部角色 / 织体 / 可读和弦 / 原创动机 —— 这些都是模型提示里
    没有的，因为本地小模型上下文装不下，LLM 装得下。
    """
    inst = I.BY_KEY.get(part.instrument)
    lo = I.midi_name(inst.low) if inst else "C4"
    hi = I.midi_name(inst.high) if inst else "C6"
    written = "" if inst and not inst.transposing else (
        f"\n# written-pitch: 记谱音即实音（总谱用实音，不要自行移调）")
    # 每小节的和弦串成可读列表（超过 8 小节只给前 8 个 + 省略号）
    chords = block.chords[:8]
    chord_line = "、".join(_chord_zh(c) for c in chords)
    if len(block.chords) > 8:
        chord_line += f" ……（共 {len(block.chords)} 小节）"
    slots = len(grid)
    role = _ROLE_HINT.get(part.role, part.role)
    motif = _motif_line(block, part)
    motif_hint = (
        f"\n# motif（原创复合动机，务必据此写旋律）: {motif}\n"
        "让主题动机在全曲反复可辨、随段落发展，不要写成无主题的随意音符。"
        if motif else ""
    )
    # 配器指令：这一块谁领奏、谁伴奏 —— 让主题在声部组间接力，而不是齐奏。
    from . import orchestration as ORCH
    lead = ORCH.lead_choir(block.section, block.movement, block.start_bar)
    is_lead = ORCH.is_lead(block.section, block.movement, block.start_bar, part)
    if is_lead:
        orch_hint = (f"\n# orchestration: 本块主题领奏组=你所在的声部（{lead}）。"
                     "你写主旋律，用动机清晰呈示主题。")
    else:
        orch_hint = (f"\n# orchestration: 本块主题由{lead}领奏。你是伴奏/衬托声部，"
                     "写和声、对位或节奏衬托，**不要抢主旋律**，音区与音量让开主题。")
    head = (
        f"你是一位经验丰富的管弦乐配器师。请为一个声部写 {block.bars} 小节的音符。\n"
        f"# key: {block.key}\n# time: {block.time}\n"
        f"# chords: {chord_line}\n"
        f"# part: {part.id}（{inst.name if inst else part.instrument}）\n"
        f"# part-role: {role}\n"
        f"# texture: {block.texture or 'normal'}\n"
        f"# real-range: {lo}–{hi}（实音；写出的每个音必须落在此区间内）{written}\n"
        f"# slots: 每小节 {slots} 个事件位\n"
        f"{motif_hint}"
        f"{orch_hint}"
        f"{bars_hint}"
    )
    body = (
        "\n输出要求（严格遵守，否则谱面无法使用）：\n"
        f"1. 恰好写 {block.bars} 小节；每小节恰好 {slots} 行，每行一个事件。\n"
        "2. 每行的格式是「音名 时值」，例如 C4 1/8、Eb5 1/4。不要写别的文字。\n"
        "3. 休止写 R 1/8。同格多个音用 + 连接，如 C4+E4 1/4。\n"
        "4. 小节之间单独写一行 |。\n"
        "5. 音名用 A–G 加 # 或 b 加八度数字，如 F#3、Bb4。不要写中文音名。"
        "不要写解释、不要 Markdown 代码块、不要小节号。\n"
        f"6. 每个音的实音必须落在 {lo}–{hi} 内。\n"
    )
    # 给一个两小节的样例，把格式钉死（样例的调性与音域未必一致，只示范格式）
    demo = ("\n格式示例（4 个事件位 / 小节，仅示范格式）：\n"
            "C4 1/4\nE4 1/8\nG4 1/8\nR 1/4\n|\n"
            "A4 1/4\nF4 1/8\nD4 1/8\nC4 1/4\n|\n")
    return head + body + demo


def parse_reply(text: str, grid, bars: int) -> str:
    """把 LLM 回复压成 conform 能吃的谱面文本。

    * 丢弃所有不是事件行的行（解释、代码块围栏、小节号、| …）。
    * 小节线由本函数按 `len(grid)` 个事件一行重建 —— 不采信 LLM 写的 |，
      它写不写、写多写少都不影响对齐。
    * 时值一律写 1/2 占位；conform 会按网格重建真实时值。
    * 若解析后一个音高都没有（只有 R 或空），返回空串 —— 调用方记账并回退。
    """
    events: list[str] = []
    any_pitch = False
    for raw in text.splitlines():
        line = raw.strip()
        m = _EVENT.match(line)
        if not m:
            continue
        head = m.group(1)
        if head != "R" and not any(p == "R" for p in head.split("+")):
            any_pitch = True
        events.append(head)
    if not any_pitch or not events:
        return ""
    slots = max(1, len(grid))
    out: list[str] = []
    for i, head in enumerate(events[:bars * slots]):
        out.append(f"{head} d=1/2")
        if (i + 1) % slots == 0:
            out.append("|")
    # 不足 bars 小节的补整小节休止（conform 也会补，这里补齐让账更清楚）
    while out.count("|") < bars:
        out.extend([f"R d=1/2"] * slots)
        out.append("|")
    return "\n".join(out) + "\n"


def make_llm_drafter(client, *, max_tokens: int = 900,
                     temperature: float | None = None,
                     ledger: Ledger | None = None,
                     fallback=None, retries: int = 4, on_result=None):
    """返回一个标准 Drafter，签名与 pedal_drafter 完全一致。

    fallback 缺省为 `gen_orch.pedal_drafter`：LLM 失败时回退到合法的持续音，
    保证修复循环仍有收敛起点。每一次回退都记进 ledger，不静默。

    `retries`：单次调用的重试次数（指数退避）。网关会瞬时抛 SSL/证书错误，
    一把 key 的失败又会把其他 key 一起打进冷却——没有重试时这种瞬时抖动会直接
    变成一次 pedal 回退（实测高并发下回退率能到 76%）。重试让退避期间冷却的
    key 恢复，把「瞬时故障」和「真失败」区分开：只有退避用完仍失败才回退。

    `on_result(block, part, status)`：每条起草结束后的回调，status 取
    `"ok" / "net" / "parse"`。调用方靠它区分「这次是真写出来的」还是「这次是回退的」，
    才能把失败的那些单独挑出来补轮 —— 只在总数上记一笔，补轮就无从下手。
    """
    import time as _time

    from . import gen_orch as G

    fb = fallback or G.pedal_drafter
    led = ledger if ledger is not None else Ledger()

    def _note(block, part, st: str) -> None:
        if on_result is None:
            return
        try:
            on_result(block, part, st)
        except Exception:                            # 回调出错不能连累起草
            pass

    def draft(block, part, grid) -> str:
        led.hit("calls")
        prompt = build_prompt(block, part, grid)
        text = None
        last_exc: Exception | None = None
        for attempt in range(retries + 1):
            try:
                reply = client.chat(
                    [{"role": "user", "content": prompt}],
                    max_tokens=max_tokens, temperature=temperature)
                text = reply.content or ""
                break
            except Exception as exc:                 # 网关故障 / 全部 key 冷却（瞬时）
                last_exc = exc
                if attempt < retries:
                    _time.sleep(min(24.0, 2.0 * (2 ** attempt)))
                    continue
        if text is None:
            led.error(f"{type(last_exc).__name__}: {last_exc}"[:120])
            led.hit("fallbacks")
            _note(block, part, "net")
            return fb(block, part, grid)
        parsed = parse_reply(text, grid, block.bars)
        if not parsed:
            led.hit("parse_empty")
            led.hit("fallbacks")
            _note(block, part, "parse")
            return fb(block, part, grid)
        led.hit("ok")
        _note(block, part, "ok")
        return parsed

    draft.ledger = led                                # type: ignore[attr-defined]
    return draft

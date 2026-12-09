"""织体起草器：非领奏声部的确定性写法（伴奏声部的唯一事实源）。

为什么伴奏不该问 LLM
--------------------
四管编制 55 个 part × 261 个块 = 7992 次「块-part」起草。真正需要**创作**的只有
领奏声部（1351 次）；剩下 6641 次如果也交给 LLM，会出两个问题，而且都不是效率问题：

1. **和声失控**。同一块里 40 多个伴奏声部各自调用一次，各写各的音——彼此不和声、
   不避让、全挤在同一条线上。那不是配器，是叠罗汉。
2. **织体不稳**。伴奏的职责是把和声写对、把节奏织体稳住，这件事有确定解：
   块里已经给了每小节和弦（`block.chords`），乐器表已经给了音域（`instruments`），
   段落层级已经给了多少人该说话（`orchestration`）。既然有解，就不该掷骰子。

所以这里按「和弦 × 音域 × 织体 × 编制密度」算出来，可复现、可审计、零额度。
输出格式与 `gen_orch.pedal_drafter` 完全一致：每格一个事件（音高 / `R` / 用 `+`
叠置的柱式和弦），小节线每 `len(grid)` 个事件一行 —— conform 会按网格重建真实时值，
所以这里的时值只是占位。

一条设计原则：**越厚的段落，单声部越要简**。
tutti（40+ 声部）时伴奏写成持续音/柱式和弦，把空间让给领奏；编制薄的段落才做分解
和弦与小音型。反过来的写法（厚处更忙）是新手配器最典型的糊成一团。
"""

from __future__ import annotations

import re
import zlib
from fractions import Fraction

from . import gen_orch as G
from . import instruments as I

# 和弦性质 → 音程（半音，相对根音）。曲式层目前只产 maj/min，
# 其余留给以后的和声扩展：新增性质只要在这里加一项，起草器不用改。
_INTERVALS = {
    "maj": (0, 4, 7),
    "min": (0, 3, 7),
    "dim": (0, 3, 6),
    "aug": (0, 4, 8),
    "sus": (0, 5, 7),
    "7": (0, 4, 7, 10),
    "maj7": (0, 4, 7, 11),
    "min7": (0, 3, 7, 10),
    # 五声音级叠置出来的和音：不是三度叠置，但在调内，是五声语汇的本色。
    "6": (0, 4, 9),
    "m6": (0, 3, 9),
    "sus6": (0, 5, 9),
    "sus2": (0, 2, 7),
    "q4": (0, 5, 10),
}

_CHORD = re.compile(r"^([A-G][#b]?)\s*[-_]?\s*([a-zA-Z0-9]*)")


def _seed(text: str) -> int:
    """稳定散列：同一 part 每次运行拿到同一个相位，换 part 就换相位。

    不用 `hash()`（字符串哈希每次进程启动都变），否则「可复现」这条就不成立了。
    """
    return zlib.crc32(text.encode("utf-8")) & 0xFFFFFFFF


def chord_pcs(chord: str) -> list[int]:
    """和弦名 → 音级集合（相对根音的半音数）。取不到返回大三和弦。"""
    m = _CHORD.match((chord or "").strip())
    if not m:
        return list(_INTERVALS["maj"])
    quality = (m.group(2) or "maj").lower()
    if quality not in _INTERVALS:
        # `F#-m` / `Bb-major` 这类缩写与长写：按前缀收敛到已知性质
        for key in ("min7", "maj7", "min", "maj", "dim", "aug", "sus", "7"):
            if quality.startswith(key):
                quality = key
                break
        else:
            quality = "maj"
    return list(_INTERVALS[quality])


def chord_root_pc(chord: str) -> int | None:
    """和弦根音的音级（0=C…11=B）。取不到返回 None。"""
    m = _CHORD.match((chord or "").strip())
    if not m:
        return None
    midi = I.name_to_midi(f"{m.group(1)}4")
    return None if midi is None else midi % 12


def _ascii_name(midi: int) -> str:
    """MIDI → 谱面可用的 ASCII 音名。

    `instruments.midi_name` 给人看，用 ♯/♭；谱面 token 只认 `[A-G][#b]`，
    `♯` 会让 `_EVENT` 正则整行落空、让 `name_to_midi` 返回 None。这里是唯一的转换口。
    """
    name = I.midi_name(midi) or ""
    return name.replace("♯", "#").replace("♭", "b").replace("♮", "")


# 记谱可读带。不是「音域中间半段」——那样短笛、钟琴这种高音乐器还是会被写到
# 谱表上方五根加线以外（一个全音符孤零零飘在系统外，看起来像渲染坏了）。
# 正确做法是先在**写谱音**上取谱表中间，再换算成实音，最后与乐器音域求交。
#
# `_SOUNDS_ABOVE_WRITTEN`：实音比写谱高多少半音（八度移调乐器）。表里没列到的
# 乐器按 0 处理，也就是写谱=实音。
_SOUNDS_ABOVE_WRITTEN: dict[str, int] = {
    "piccolo": 12,          # 实音比记谱高八度
    "glockenspiel": 24,     # 高两个八度
    "xylophone": 12,
    "celesta": 12,
    "contrabass": -12,      # 实音比记谱低八度
    "contrabassoon": -12,
}

_CLEF_MIDI = {"treble": 71, "bass": 50, "alto": 60, "tenor": 55,
              "treble-8vb": 59, "treble-8va": 83, "bass-8vb": 38, "bass-8va": 62}


def _band(inst: I.Instrument) -> tuple[int, int]:
    """该乐器**写谱可读**的实音区间（谱表中间 ±1 个八度，再与音域求交）。

    低八度移调乐器（低音提琴、低音大管，`_SOUNDS_ABOVE_WRITTEN` 为负）还要再
    抬一次底：它们实音比记谱低八度，`target - 12` 会一路探到谱表底下三根加线
    的位置。实测低音大管的 1639/6467 个音要挂 ≥4 根加线（判据阈值是 1/4），
    就是这一步探得太低造成的 —— 不是音域不够，是记谱位置不合法。
    谱表底线约在中位下方四度（bass 谱号：中位 D3、底线 G2），所以底线 = 中位 − 7。
    """
    mid_written = _CLEF_MIDI.get(getattr(inst, "clef", "treble"), 71)
    off = _SOUNDS_ABOVE_WRITTEN.get(getattr(inst, "key", ""), 0)
    target = mid_written + off
    lo = max(inst.low, target - 12)
    hi = min(inst.high, target + 12)
    if off < 0:                            # 实音低于记谱的乐器：别探到谱表底下
        lo = max(lo, target - 7)
    if hi - lo < 12:                       # 音域太窄：退回音域本身
        lo, hi = inst.low, inst.high
    return lo, hi


def _place(pc: int, inst: I.Instrument, target: float) -> int | None:
    """把音级 pc 放进可读带内最接近 target 的那个八度。放不进返回 None。"""
    lo, hi = _band(inst)
    best: int | None = None
    best_d = 1e9
    for midi in range(lo, hi + 1):
        if midi % 12 != pc:
            continue
        d = abs(midi - target)
        if d < best_d:
            best, best_d = midi, d
    return best


def chord_tones(chord: str, part: G.PartPlan, *, center_bias: float = 0.5,
                count: int = 3, scale_pcs: set[int] | None = None) -> list[str]:
    """把和弦音放进该 part 的舒适音域，按由低到高返回。

    八度从**音域中点**往外找（与 `gen_orch._chord_root` 同一策略）：固定从 4 开始，
    低音提琴会拿到 D3 挂在 bass 谱号下加四根线，`clef_mismatch` 判据每次都报。

    `center_bias`：0=贴音域底部（低音乐器），1=贴顶部（色彩/高音乐器），0.5=中点。

    `scale_pcs`：本块的调式音级。给了就把**调外和弦音滤掉**（至少留 2 个才滤）。
    为什么必须滤：和弦名只写到「根音 + 大/小」，三音是照十二平均律补的，在五声
    调式里常常落在调外 —— B♭ 宫五声（B♭ C D F G）上建 F 大三和弦会带出 A♮，
    与旋律里的 B♭ 撞成半音，跨声部判据一次报 26 条。滤掉三音后剩下 F+C 的
    开放五度，这正是五声语汇里本来该有的写法。
    """
    inst = I.BY_KEY.get(part.instrument) or I.resolve(part.id)
    if inst is None:
        return []
    root = chord_root_pc(chord)
    if root is None:
        return []
    lo, hi = _band(inst)
    target = lo + (hi - lo) * max(0.0, min(1.0, center_bias))
    steps = chord_pcs(chord)[:count]
    if scale_pcs:
        # 严格只留调内音：和弦是照「根音 + 大/小」补的三音，五声里常常整条都在调外
        # （G 五声上的 B 大三和弦 = B D# F#，三个音里两个不在调内）。留下根音
        # 反而正是五声语汇的做法 —— 八度叠置的开放八五度，比硬塞一个调外三音好得多。
        kept = [s for s in steps if (root + s) % 12 in scale_pcs]
        if kept:
            steps = kept
    midis: list[int] = []
    for step in steps:
        m = _place((root + step) % 12, inst, target)
        if m is not None and m not in midis:
            midis.append(m)
    midis.sort()                     # 排序在 MIDI 上做：按音名排会被八度号带偏
    return [_ascii_name(m) for m in midis]


def scale_pcs_of(block: G.Block) -> set[int]:
    """本块的调式音级集合。块头写的是「A shang」这种，空格或连字符都能吃。"""
    from . import work_plan as W
    parts = block.key.replace("-", " ").split()
    tonic = parts[0] if parts else "D"
    mode = parts[1] if len(parts) > 1 else "gong"
    out: set[int] = set()
    for name in W.scale_of(tonic, mode):
        m = I.name_to_midi(f"{name}4")
        if m is not None:
            out.add(m % 12)
    return out


def bass_pair(chord: str, part: G.PartPlan,
              scale_pcs: set[int] | None = None) -> tuple[str, str]:
    """低音声部要的两个音：根音 + 它上方的五度（上方放不下才往下取）。

    低音不能拿 `chord_tones[0]` 当根音 —— 那个是「音域内最低的和弦音」，
    B-min 上会拿到 F#，听起来像转位和声，判据也会报非根音起拍。
    """
    inst = I.BY_KEY.get(part.instrument) or I.resolve(part.id)
    root = chord_root_pc(chord)
    if inst is None or root is None:
        return "", ""
    lo, hi = _band(inst)
    target = lo + (hi - lo) * _BASS_BIAS
    r = _place(root, inst, target)
    if r is None:
        return "", ""
    fifth_pc = (root + 7) % 12
    if scale_pcs and fifth_pc not in scale_pcs:
        return _ascii_name(r), _ascii_name(r)      # 五度在调外：只留根音，别硬塞
    up = _place(fifth_pc, inst, r + 7)
    dn = _place(fifth_pc, inst, r - 5)
    f = up if (up is not None and up > r) else (dn if dn is not None else r)
    return _ascii_name(r), _ascii_name(f)


# ---------------------------------------------------------------- 织体图案
# 每个图案返回「每格一个 head」的列表，长度 = len(grid)。
# head 是音高 / R / "A4+F4" 这种叠置。

def _sustain(tones: list[str], slots: int, *, which: int = 0) -> list[str]:
    """持续音：整小节一个**长音**（用 `~` 延音占满其余格）。厚段落的主力写法。

    写成「音 + 一串休止」的话，谱面上是敲一下就静音，而 conform 又不能凭空
    拉长时值 —— 所以延音必须由起草器显式给出来。
    """
    head = tones[which] if len(tones) > which else (tones[0] if tones else "R")
    return [head] + [G.HOLD] * (slots - 1)


def _sustain_dyad(tones: list[str], slots: int) -> list[str]:
    """柱式持续：根音+五度一起按下去。铜管/合唱的稳定底。"""
    if not tones:
        return ["R"] * slots
    head = "+".join(tones[:2]) if len(tones) >= 2 else tones[0]
    return [head] + [G.HOLD] * (slots - 1)


def _blocks(tones: list[str], slots: int) -> list[str]:
    """半小节换一次的柱式和弦：0 格与中点格各按一次。"""
    if not tones:
        return ["R"] * slots
    head = "+".join(tones[:2]) if len(tones) >= 2 else tones[0]
    out = [G.HOLD] * slots
    out[0] = head
    mid = slots // 2
    if mid > 0:
        out[mid] = head
    return out


def _pulse(root: str, alt: str, slots: int, *, phase: int = 0) -> list[str]:
    """低音脉冲：根音与五度交替（根-五-根-五），最后一格留气口。

    低音区不做音阶式跑动，也不每格都砸根音 —— 后者听起来像节拍器。
    """
    if not root:
        return ["R"] * slots
    a = alt or root
    out = [(root if (i + phase) % 2 == 0 else a) for i in range(slots)]
    if slots > 1:
        out[-1] = "R"
    return out


def _trem(tones: list[str], slots: int, *, phase: int = 0) -> list[str]:
    """弦乐震音式的等值交替：根音与五度（或三音）交替，密度均匀。"""
    if not tones:
        return ["R"] * slots
    a = tones[0]
    b = tones[2] if len(tones) > 2 else tones[-1]
    return [(a if (i + phase) % 2 == 0 else b) for i in range(slots)]


def _arp(tones: list[str], slots: int, *, phase: int = 0) -> list[str]:
    """分解和弦：按和弦音循环，收尾格留休止当呼吸。"""
    if not tones:
        return ["R"] * slots
    out = [tones[(phase + i) % len(tones)] for i in range(slots)]
    if slots >= 3:
        out[-1] = "R"
    return out


def _sparkle(tones: list[str], slots: int) -> list[str]:
    """色彩点缀：只在正拍与中点各给一个高音，其余留白。"""
    if not tones:
        return ["R"] * slots
    top = tones[-1]
    out = [G.HOLD] * slots          # 钟琴/钢片琴的余音本来就长，按延音写
    out[0] = top
    mid = slots // 2
    if mid > 0:
        out[mid] = top
    return out


def pattern_for(part: G.PartPlan, *, ensemble: int, solo: bool = False,
                texture: str = "") -> str:
    """段落密度 + 声部角色 → 织体图案名。越厚越简，是这里唯一的硬规则。

    `texture="sparse"`（慢板）单列一条：稀疏段落的判据不是"声部少"，是**动作少**。
    按声部数选图案时，慢板的 15 个声部会被判成"不厚也不薄"，弦乐因此拿到
    `trem`（震音）—— 一秒钟七八个音的震音墙，配上 ♩=58 的誓师，听感是发抖
    而不是凝神。慢板的底色是长音：低音拉根音、上声部拉和音，只有色彩乐器
    偶点点缀。
    """
    fam, role = part.family, part.role
    if texture == "sparse":
        if role == "bass":
            return "pedal"                 # 低音拖住，别来回跳
        if fam == "voice":
            return "sustain_dyad"
        if fam == "keyboard":
            return "sparkle" if solo else "sustain"
        if fam == "brass":
            return "sustain_dyad"
        if fam == "woodwind":
            return "sparkle" if role == "color" else "sustain"
        if fam == "strings":
            return "sustain_dyad"
        return "sustain"
    if role == "bass":
        return "pulse"
    if fam == "voice":
        return "sustain_dyad" if ensemble >= 30 else "sustain"   # 合唱拖住，才有"众声"
    if fam == "brass":
        return "blocks"            # 铜管就是用来给棱角的：半小节柱式，别拖长音
    if fam == "keyboard":
        return "sparkle" if solo else ("blocks" if ensemble >= 30 else "arp")
    if fam == "strings":
        return "blocks" if ensemble >= 30 else "trem"
    if fam == "woodwind":
        if role == "color":
            return "sparkle" if ensemble < 24 else "blocks"
        return "blocks" if ensemble >= 24 else "arp"
    return "sustain"


# 低音声部在音域里的落点。不能贴底：`0.18` 时低音提琴落在实音 B1 一带，
# bass 谱号下要挂 4 根以上加线，`clef_mismatch` 判据每次都报（实测 30/56 个音）。
# 0.32 既保住低音的厚度，又让谱面留在可读区。
_BASS_BIAS = 0.32

_BIAS = {"bass": _BASS_BIAS, "harmony": 0.5, "color": 0.72, "melody": 0.6}


def figure_drafter(block: G.Block, part: G.PartPlan, grid: list[Fraction]) -> str:
    """确定性伴奏起草器：签名与 `pedal_drafter` 完全一致。

    输出每格一个事件、每 `len(grid)` 个事件一条小节线；时值用真实网格值只是为了让
    下游日志可读，conform 一律按网格重建。
    """
    slots = max(1, len(grid))
    solo = len(block.active) <= 12          # 编制薄 = 每个人都要说话，可以稍稍花一点
    pat = pattern_for(part, ensemble=len(block.active), solo=solo,
                      texture=block.texture)
    bias = _BIAS.get(part.role, 0.5)
    scale_pcs = scale_pcs_of(block)
    # 相位由 part id 散列：同块内不同声部错开，不会全挤在同一个和弦音上
    phase = _seed(part.id) % 3

    out: list[str] = []
    for b in range(block.bars):
        chord = block.chords[b] if b < len(block.chords) else ""
        if pat == "pulse":
            # 低音不用「音域内最低的和弦音」，要的是根音 + 上方五度
            r, f = bass_pair(chord, part, scale_pcs=scale_pcs)
            heads = _pulse(r, f, slots, phase=0)   # 低音必须踩在正拍上，不参与相位错开
            tones = [r] if r else []
        elif pat == "pedal":
            # 慢板低音：整小节一根长音（`~` 撑满），和声换了才换音
            r, _f = bass_pair(chord, part, scale_pcs=scale_pcs)
            if not r:
                out.extend([f"R d={G._fmt(d)}" for d in grid])
                out.append("|")
                continue
            heads = _sustain([r], slots)
            tones = [r]
        else:
            tones = chord_tones(chord, part, center_bias=bias, scale_pcs=scale_pcs)
            if not tones:
                out.extend([f"R d={G._fmt(d)}" for d in grid])
                out.append("|")
                continue
            if pat == "sustain":
                heads = _sustain(tones, slots)
            elif pat == "sustain_dyad":
                heads = _sustain_dyad(tones, slots)
            elif pat == "blocks":
                heads = _blocks(tones, slots)
            elif pat == "trem":
                heads = _trem(tones, slots, phase=phase)
            elif pat == "arp":
                heads = _arp(tones, slots, phase=phase)
            elif pat == "sparkle":
                heads = _sparkle(tones, slots)
            else:                                # 未知图案 → 持续音保底
                heads = _sustain(tones, slots)
        for head, d in zip(heads, grid):
            out.append(f"{head} d={G._fmt(d)}")
        out.append("|")
    return "\n".join(out) + "\n"

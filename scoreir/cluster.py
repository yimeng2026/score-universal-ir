# -*- coding: utf-8 -*-
"""五声簇垂直投影与琵琶和弦 —— 中国现代乐派的和声生成模式（文献轮 v2 的 R3）。

来源与定位
----------
高为杰范式与徐昌俊《凤凰》的技法（彭志《中国音乐调式系统》综述术语）：
  * **五声簇（пентатонические кластеры）**：把横向的五声音列**垂直投影**成
    块状和声——横向的宫商角徵羽，纵向按八度逐级展开叠成一声部簇。
    这与 work_plan.chord_for 的「音级三度叠置开放和音」是两套正交语汇：
    后者是融合型和声，前者是音块/音色型和声（编钟、钟磬的音响原型）。
  * **琵琶和弦**：空五度上再叠一个大二度（root, +7, +9）——琵琶四根弦的
    空弦天然和弦，五声语汇里最常用的色彩叠置。

纪律
----
这里只放**纯函数**（音高数学，不碰谱面文本）；把投影写进分谱是作品脚本
（compositions/zhongming.py）的职责——引擎层给可判定的数学，作品层给决策。

判定性（测试钉住的三条）：
  1. 五声行恰好 5 个 pc，全在宫调五声集合内；
  2. 垂直投影严格递增、相邻音程 ≥2 半音（不产生同度/半音拥挤）、
     每个 pc 都在五声集合内、跨度随 n 可控；
  3. 琵琶和弦音程恰为 (+7, +9)，上方二度在五声集合内。
"""
from __future__ import annotations

from .instruments import name_to_midi

# 五声音级（相对宫音）：宫 商 角 徵 羽 —— 与 work_plan._PENTA 同源
_PENTA = (0, 2, 4, 7, 9)
_MODE_ROOT = {"gong": 0, "shang": 2, "jue": 4, "zhi": 7, "yu": 9}
_PC_NAME = {0: "C", 1: "C#", 2: "D", 3: "Eb", 4: "E", 5: "F",
            6: "F#", 7: "G", 8: "Ab", 9: "A", 10: "Bb", 11: "B"}


def gong_pc(tonic: str, mode: str = "gong") -> int:
    """调式主音 → 宫音 pc。宫 = 主音 − 调式偏移（偏移要减，见 work_plan 的钉子）。"""
    base = name_to_midi(f"{tonic}4")
    root = (base % 12) if base is not None else 0
    return (root - _MODE_ROOT.get(mode, 0)) % 12


def penta_row(tonic: str, mode: str = "gong") -> list[int]:
    """五声音列（pc 列表，按 宫商角徵羽 的音级顺序，不按大小排序）。"""
    g = gong_pc(tonic, mode)
    return [(g + s) % 12 for s in _PENTA]


def project_cluster(tonic: str, mode: str = "gong", bass_midi: int = 36,
                    n: int = 5) -> list[int]:
    """横向五声音列 → 纵向音簇：第 i 个音级抬到第 i 层（每层一个八度）。

    bass_midi 落在宫音 pc 上（自动校正到不高于给定值最近的宫音）。
    返回严格递增的 MIDI 列表；相邻跨度 ≥ 半音簇安全距离 2。
    """
    row = penta_row(tonic, mode)
    b = bass_midi - ((bass_midi - row[0]) % 12)   # 校正到宫音 pc
    out: list[int] = []
    for i in range(min(n, 5)):
        m = b + (row[i] - row[0]) + 12 * i        # 音级偏移相对宫音，宫不双计
        if out and m <= out[-1] + 1:              # 至少相隔 2 半音
            m = out[-1] + 2
        out.append(m)
    return out


def pipa_chord(root_midi: int) -> tuple[int, int, int]:
    """琵琶和弦：(root, +7 空五度, +9 大二度)。全部落在根音的五声集合内。"""
    return (root_midi, root_midi + 7, root_midi + 9)


def cluster_on(root_pc: int, row: list[int], bass_midi: int,
               n: int = 5) -> list[int]:
    """以任意五声音级为根的垂直投影（root_pc 是 row 中的一个 pc）。

    work_plan 的和声进行给的是级数（0=宫…4=羽）；编钟作品按该级数逐段移根，
    簇跟着和声走但不塌回三度功能——这是簇语汇与功能语汇正交的关键。
    """
    k = row.index(root_pc) if root_pc in row else 0
    b = bass_midi - ((bass_midi - root_pc) % 12)
    out: list[int] = []
    for i in range(min(n, 5)):
        deg = (k + i) % 5
        m = b + ((row[deg] - row[k]) % 12) + 12 * i
        if out and m <= out[-1] + 1:
            m = out[-1] + 2
        out.append(m)
    return out


def nearest_in_pcs(midi: int, pcs: list[int]) -> int:
    """把任意 midi 吸附到最近的五声 pc（保持八度位点就近）。"""
    best, bestd = midi, 999
    for pc in pcs:
        base = midi - ((midi - pc) % 12)      # 不高于 midi 的该 pc 位点
        for cand in (base, base + 12):
            d = abs(cand - midi)
            if d < bestd:
                best, bestd = cand, d
    return best

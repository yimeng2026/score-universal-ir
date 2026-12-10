# -*- coding: utf-8 -*-
"""growth.py 判定性回归：生长指数必须能区分范式多样性（判据候选 #6）。"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from scoreir import growth as GR

HDR = ("# title: t\n# composer: ScoreIR\n# parts: vn1,va,vc,cb,fl1,ob1,cl1\n"
       "# form-spec: generic\n# key: D gong\n# time: 4/4\n")
MV = ("# movements: 1|A|D gong|4/4|♩=72|0;2|B|E shang|6/8|♩=88|8;"
      "3|C|F# jue|3/4|♩=52|16;4|D|A zhi|2/4|♩=132|24\n")


def _doc(mv_header, dyn_by_mv):
    lines = [HDR, mv_header]
    scale = ["D4", "E4", "F#4", "A4", "B4", "D5", "E5", "F#5"]
    for pid, inst, clef, oct0 in (("vn1", "violin", "treble", 5),
                                  ("va", "viola", "alto", 3)):
        lines += [f"# part: {pid}", f"# instrument: {inst}", f"# clef: {clef}"]
        for i in range(32):
            d = dyn_by_mv[i // 8]
            idx = (i // 8) * 2
            lines.append(f"{scale[(i + idx) % 8]} d=1 dyn={d}")
            lines.append("|")
    return GR.parse("\n".join(lines))


def test_growth_index_zero_for_identical_movements():
    mv_same = ("# movements: 1|A|D gong|4/4|♩=72|0;2|B|D gong|4/4|♩=72|8;"
               "3|C|D gong|4/4|♩=72|16;4|D|D gong|4/4|♩=72|24\n")
    doc = _doc(mv_same, ("mf", "mf", "mf", "mf"))
    r = GR.growth_index(doc)
    # 四节完全同构（同拍号/同调式/同音区/同力度）→ 所有观察面都应接近 0
    for k, v in r["indices"].items():
        assert v < 0.05, (k, v)


def test_growth_index_rises_for_diverse_movements():
    # 力度拉开 → 表型面（取力度）上升；节奏剖面逐节不同 → 内容面非退化
    # （rich 与 same 共享节奏，content 两版相同——它们不在比较集里）
    doc = _doc_rich(MV, ("pp", "ff", "pp", "fff"))
    same = GR.growth_index(_doc_rich(MV, ("mf", "mf", "mf", "mf")))
    r = GR.growth_index(doc)
    assert r["indices"]["phenotype"] > same["indices"]["phenotype"], \
        (r["indices"], same["indices"])
    assert r["indices"]["content"] > 0.05, r["indices"]
    # 同构版的内容面同样非零（节奏剖面还在），但表型面低于力度拉开版
    assert same["indices"]["phenotype"] < r["indices"]["phenotype"]


def test_movement_ranges_from_movements_header():
    doc = _doc(MV, ("mf", "mf", "mf", "mf"))
    rs = GR._movement_ranges(doc)
    assert len(rs) == 4
    assert rs[0][0] == "A" and rs[0][1] == 0 and rs[0][2] == 7
    assert rs[1][3] == "E" and rs[1][4] == "shang" and rs[1][5] == "6/8"


def test_fallback_to_form_header():
    hdr = HDR + "# form: A(8)-B(8)-A'(8)-B(8)\n"
    lines = [hdr]
    for i in range(32):
        lines += ["# part: vn1", "# instrument: violin", "# clef: treble",
                  "D5 d=1", "|"]
    doc = GR.parse("\n".join(lines))
    rs = GR._movement_ranges(doc)
    assert len(rs) == 4 and all(r[3] == "D" and r[4] == "gong" for r in rs)


def _doc_rich(mv_header, dyn_by_mv):
    """四节各有节奏剖面差异（d=1 / 1/2 / 1/4 / 1/8），供内容面判定。"""
    lines = [HDR, mv_header]
    scale = ["D4", "E4", "F#4", "A4", "B4", "D5", "E5", "F#5"]
    durs = ["1", "1/2", "1/4", "1/8"]
    for pid, inst, clef, oct0 in (("vn1", "violin", "treble", 5),
                                  ("va", "viola", "alto", 3)):
        lines += [f"# part: {pid}", f"# instrument: {inst}", f"# clef: {clef}"]
        for m in range(4):
            n_notes = [8, 16, 32, 64][m]        # 每节 8 小节：时长减半、音数加倍
            for i in range(n_notes):
                lines.append(f"{scale[(i + 2 * m) % 8]} "
                             f"d={durs[m]} dyn={dyn_by_mv[m]}")
                if (i + 1) % {1: 8, 2: 4, 3: 2, 4: 1}[m + 1] == 0:
                    lines.append("|")
    return GR.parse("\n".join(lines))


def test_v2_realized_content_beats_declared_only():
    """编钟案例：声明调式/拍号相同，但实际演奏的音高内容、音色参与
    和节奏剖面不同。v3 多元口径下这必须是**可判定的取舍**：
    phenotype（取声明面）应低，content / organization（取实际面）应高。"""
    hdr = HDR + ("# movements: 1|簇块|D gong|4/4|♩=54|0;"
                 "2|流水|D gong|4/4|♩=54|16\n")
    lines = [hdr]
    # 节1（簇块）：全奏长音和弦（长时值、三族齐响、窄 pc）
    lines += ["# part: vn1", "# instrument: violin", "# clef: treble"]
    lines += sum((["D4+A4+D5+A5 d=4 dyn=ff", "|"] for _ in range(16)), [])
    lines += ["# part: fl1", "# instrument: flute", "# clef: treble"]
    lines += sum((["A5+D6 d=4 dyn=ff", "|"] for _ in range(16)), [])
    lines += ["# part: hn1", "# instrument: horn", "# clef: treble",
              "# transpose: -7,4"]
    lines += sum((["D4+G4 d=4 dyn=ff", "|"] for _ in range(16)), [])
    # 节2（流水）：独奏十六分音符流（短时值、单族、宽 pc；力度/音区贴近节1
    # ——让 phenotype 的声明面差异最小化，从而检验"取实际、舍声明"的立场）
    lines += ["# part: vn1", "# instrument: violin", "# clef: treble"]
    run = ["D5", "E5", "F#5", "A5", "B5", "D6", "A5", "F#5"]
    lines += sum(([f"{run[i % 8]} d=1/4 dyn=ff", "|"] for i in range(64)), [])
    doc = GR.parse("\n".join(lines))
    r = GR.growth_index(doc)
    # 取舍的可判定性：声明面（phenotype）低于内容面——同一对节，
    # 不同指数给出不同的、各有立场的读数
    assert r["indices"]["content"] > 0.05, r["indices"]
    assert r["indices"]["organization"] > 0.10, r["indices"]
    assert r["indices"]["phenotype"] < r["indices"]["content"], r["indices"]
    # 逐对矩阵可用（诊断面）
    assert r["pairs"]["content"] and \
        list(r["pairs"]["content"].values())[0] > 0.10

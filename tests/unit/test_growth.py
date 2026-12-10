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
    # 四节完全同构（同拍号/同调式/同音区/同力度）→ 指数应接近 0
    assert r["growth_index"] < 0.05, r["growth_index"]


def test_growth_index_rises_for_diverse_movements():
    doc = _doc(MV, ("pp", "ff", "pp", "fff"))
    r = GR.growth_index(doc)
    # 力度拉开后的四节 → 指数显著高于同构
    assert r["growth_index"] > 0.05
    same = GR.growth_index(_doc(MV, ("mf", "mf", "mf", "mf")))
    assert r["growth_index"] > same["growth_index"]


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

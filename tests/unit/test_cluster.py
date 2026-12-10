# -*- coding: utf-8 -*-
"""cluster.py 判定性回归：五声簇与琵琶和弦的数学必须可判定（文献轮 R3）。"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from scoreir import cluster as CL


def test_penta_row_is_five_pcs_in_scale():
    row = CL.penta_row("D", "gong")
    assert len(row) == 5 and len(set(row)) == 5
    # D 宫：D E F# A B
    assert row == [2, 4, 6, 9, 11]
    # 羽调式偏移要减：A 羽 → 宫是 C（A-9=C）
    row_yu = CL.penta_row("A", "yu")
    assert row_yu == [0, 2, 4, 7, 9]


def test_project_cluster_monotone_spread_in_scale():
    for tonic, mode in (("D", "gong"), ("G", "gong"), ("A", "zhi"), ("G", "yu")):
        out = CL.project_cluster(tonic, mode, bass_midi=36, n=5)
        assert len(out) == 5
        assert out == sorted(out) and len(set(out)) == 5
        for a, b in zip(out, out[1:]):
            assert b - a >= 2, (tonic, mode, out)
        pcs = {m % 12 for m in out}
        assert pcs <= set(CL.penta_row(tonic, mode)), (tonic, mode, pcs)
        # 跨度可控：n=3 应比 n=5 窄
        out3 = CL.project_cluster(tonic, mode, bass_midi=36, n=3)
        assert out3[-1] - out3[0] < out[-1] - out[0]


def test_pipa_chord_intervals():
    r = CL.pipa_chord(55)  # G3
    assert r == (55, 62, 64)
    assert r[1] - r[0] == 7 and r[2] - r[1] == 2


def test_cluster_on_moves_root_within_scale():
    row = CL.penta_row("D", "gong")  # D E F# A B
    out = CL.cluster_on(9, row, 38, 5)   # 以 A（徵）为根
    assert len(out) == 5 and out == sorted(out)
    for a, b in zip(out, out[1:]):
        assert b - a >= 2
    pcs = {m % 12 for m in out}
    assert pcs <= set(row), pcs
    # 根音层落在 root pc 上
    assert out[0] % 12 == 9


def test_nearest_in_pcs_snaps_and_keeps_register():
    row = CL.penta_row("D", "gong")  # D E F# A B
    assert CL.nearest_in_pcs(61, row) % 12 in row     # C#4 → 60(D) 或 62(E)
    assert CL.nearest_in_pcs(74, row) % 12 in row
    # 已在调内的音不动
    for m in (62, 64, 66, 69, 71):
        assert CL.nearest_in_pcs(m, row) == m

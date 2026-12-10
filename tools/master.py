# -*- coding: utf-8 -*-
"""《战无不胜》/任意作品 —— 制度化音频母带 CLI。

把"母带"从一次手工导出，变成**确定性、带指标留痕、可进门禁**的标准流程。

用法：
    python tools/master.py <input> <outdir> [--lufs -13] [--ceiling -1.0]
        [--high-shelf 3.5] [--mid-cut -1.5] [--selected a-b,c-d]

输入可为 MuseScore 导出的 float/32-bit WAV、或修复版 FLAC。
输出（写入 outdir）：
    <stem>-master-24bit.wav   24-bit/48kHz 无损母版（评价第五优先级）
    <stem>-master.flac         压缩发行版（峰值≤ceiling、响度归一、频谱均衡）
    <stem>-master-metrics.json  before/after 指标 + 审计 + 留白告警（可复算留痕）
    [可选] <stem>-selected.flac  精选发行版（多段交叉淡化）

审计门禁（返回非零若不过，便于 CI 卡关）：
    - 真峰值 ≤ -0.5 dBTP
    - 无新增削波
    - 响度落在 -24..-8 LUFS
    - 动态 LRA ≥ 6 LU（交响不许压平）
    - 无 >10s 的意外静音（除非 --allow-gap 声明为有意留白）
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scoreir import mastering as M  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("outdir")
    ap.add_argument("--lufs", type=float, default=-13.0)
    ap.add_argument("--ceiling", type=float, default=-1.0)
    ap.add_argument("--high-shelf", type=float, default=3.5)
    ap.add_argument("--mid-cut", type=float, default=-1.5)
    ap.add_argument("--allow-gap", action="store_true",
                    help="声明长静音为有意留白，不作为门禁失败")
    a = ap.parse_args(argv)

    os.makedirs(a.outdir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(a.input))[0]
    spec = M.MasterSpec(target_lufs=a.lufs, ceiling_dbtp=a.ceiling,
                        high_shelf_db=a.high_shelf, mid_cut_db=a.mid_cut)

    wav = os.path.join(a.outdir, stem + "-master-24bit.wav")
    comp = os.path.join(a.outdir, stem + "-master.flac")
    mj = os.path.join(a.outdir, stem + "-master-metrics.json")
    res = M.render_master(a.input, wav, comp, spec=spec, comp_format="FLAC")

    gaps = res["after"].get("silence_gaps", [])
    res["after"]["silence_gaps"] = gaps
    json.dump(res, open(mj, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    ck = res["checks"]
    long_gap = any(g["duration_s"] > 10 for g in gaps)
    print(f"[master] {stem}")
    print(f"  BEFORE  peak={res['before']['true_peak_dbtp']} LUFS={res['before']['lufs_integrated']} hi={res['before']['spectrum']['high_pct']}%")
    print(f"  AFTER   peak={res['after']['true_peak_dbtp']} LUFS={res['after']['lufs_integrated']} LRA={res['after']['lra_lu']} hi={res['after']['spectrum']['high_pct']}% mid={res['after']['spectrum']['mid_pct']}%")
    print(f"  gaps>8s: {gaps}")
    ok = (ck["peak_ok"] and ck["no_new_clipping"]
          and ck["loudness_in_range"] and ck["dynamic_preserved"]
          and (a.allow_gap or not long_gap))
    print("  AUDIT:", "PASS" if ok else "FAIL", ck)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

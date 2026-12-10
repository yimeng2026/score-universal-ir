"""Capsule CLI：把 AI 产物封成可验证、可重放的配方包。

    # 封存（记下当时的生成命令，配方完整才可重放）
    python tools/capsule.py pack artifacts/zhan_v5 \
        -o artifacts/dist/zhan-v5.capsule \
        --subject "战无不胜 v5" \
        --argv "tools/compose.py --out artifacts/zhan_v5 --drafter llm --lead subject --aest-baseline D:/score-corpus-raw/aesthetics-baseline-v2.json"

    # 验证完整性（默认同时查判据是否漂移）
    python tools/capsule.py verify artifacts/dist/zhan-v5.capsule

    # 换机器重放（full=重跑生成器并比对 score.txt；render=只重渲染）
    python tools/capsule.py replay artifacts/dist/zhan-v5.capsule --work-dir /tmp/replay

设计上**不猜配方**：没给 --argv 就标 inferred，验证时如实报「不可确定性重放」。
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scoreir import capsule as C  # noqa: E402


def cmd_pack(a: argparse.Namespace) -> int:
    argv = shlex.split(a.argv) if a.argv else None
    # Git Bash 会把 --argv 里的 Windows 路径 D:/x 转写成 D;C:/...（MSYS 路径
    # 转换），静默接受就等于封了一份永远找不到基线文件的假配方。宁可报错。
    broken = [x for x in (argv or []) if re.match(r"^[A-Za-z];[A-Za-z]:[\\/]", x)]
    if broken:
        print("** --argv 里的路径被 Git Bash 改写了：" + broken[0], file=sys.stderr)
        print("   改用 MSYS_NO_PATHCONV=1 python tools/capsule.py pack ...，"
              "或把路径写成相对路径。", file=sys.stderr)
        return 2
    out = C.pack(Path(a.dir), Path(a.out), root=ROOT, subject=a.subject, argv=argv,
                 with_source=not a.no_source, with_artifacts=a.with_artifacts)
    info = C.info(out)
    print(f"胶囊 → {out}  ({out.stat().st_size / 1e6:.1f} MB)")
    print(f"  文件 {info['summary']['files']} 个 / {info['summary']['bytes'] / 1e6:.1f} MB"
          f"  源码快照 {'有' if info['hasSource'] else '无'}")
    if info["gaps"]:
        print("  ** 配方不完整，不可确定性重放：")
        for g in info["gaps"]:
            print(f"     - {g}")
    else:
        print("  配方完整 → 可确定性重放")
    for w in info["warnings"]:
        print(f"  ⚠ {w}")
    return 0


def cmd_verify(a: argparse.Namespace) -> int:
    r = C.verify(Path(a.capsule), root=ROOT, check_anchors=not a.no_anchor_check)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0 if r["ok"] else 1


def cmd_info(a: argparse.Namespace) -> int:
    print(json.dumps(C.info(Path(a.capsule)), ensure_ascii=False, indent=1))
    return 0


def cmd_replay(a: argparse.Namespace) -> int:
    r = C.replay(Path(a.capsule), Path(a.work_dir), root=ROOT,
                 mode=a.mode, verify_pdf=not a.no_verify_pdf)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0 if r["ok"] else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("pack", help="封存产物目录")
    p.add_argument("dir", help="产物目录（含 score.txt 等）")
    p.add_argument("-o", "--out", required=True, help="输出 .capsule")
    p.add_argument("--subject", default="", help="胶囊主题名")
    p.add_argument("--argv", default="", help="生成时的完整命令（用引号包住）")
    p.add_argument("--no-source", action="store_true", help="不打包源码快照")
    p.add_argument("--with-artifacts", action="store_true",
                   help="连 PDF/MusicXML 成品一起封（默认只封事实源与判据）")
    p.set_defaults(fn=cmd_pack)

    v = sub.add_parser("verify", help="校验完整性与判据漂移")
    v.add_argument("capsule")
    v.add_argument("--no-anchor-check", action="store_true", help="只查哈希，不查判据版本")
    v.set_defaults(fn=cmd_verify)

    i = sub.add_parser("info", help="读 manifest 摘要")
    i.add_argument("capsule")
    i.set_defaults(fn=cmd_info)

    r = sub.add_parser("replay", help="在干净目录重放并比对")
    r.add_argument("capsule")
    r.add_argument("--work-dir", required=True)
    r.add_argument("--mode", choices=["full", "render"], default="full")
    r.add_argument("--no-verify-pdf", action="store_true")
    r.set_defaults(fn=cmd_replay)

    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())

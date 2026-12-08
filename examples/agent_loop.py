"""一次完整的"模型改谱"闭环演示。

这里不调用真模型：用固定脚本模拟模型的工具调用序列，验证的是**接口契约**
本身——工具能否被正确调用、失败是否给出可操作提示、成功能否拿到校验回执。
接真模型时，把下面的 ts.execute(...) 换成模型返回的 tool_calls，交给
ToolServer.run(calls) 即可。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scoreir.toolserver import ToolServer, tool_names  # noqa: E402


def show(title: str, payload: dict, keep: int = 260) -> None:
    print(f"\n— {title}")
    text = json.dumps(payload, ensure_ascii=False)
    print("  " + (text if len(text) <= keep else text[:keep] + " …"))


def main() -> None:
    ts = ToolServer(ROOT)
    print(f"可用工具 {len(tool_names())} 个：{', '.join(tool_names())}")

    src = ROOT / "corpus" / "scores" / "piano" / "december-rain-v2.txt"
    text = src.read_text(encoding="utf-8")

    show("1. 编译成通用 IR",
         {k: v for k, v in ts.execute("scoreir_compile_text",
                                      {"system": "piano", "text": text}).items()
          if k != "bundle"})

    th = ts.execute("scoreir_theory", {"bundle": ts.execute(
        "scoreir_compile_text", {"system": "piano", "text": text})["bundle"]})
    rep = th["report"]
    print(f"   调性 {rep['key']['tonic']} {rep['key']['mode']}；"
          f"{len(rep['chords'])} 个和声变化点；终止式 "
          + "，".join(f"第{c['measure']}小节 {c['from']}→{c['to']}" for c in rep["cadences"][-2:]))

    # 模型常见的错误：多写了一个音，小节就超拍了
    lines = text.splitlines()
    at = lines.index("# voice: rh") + 1
    broken = "\n".join(lines[:at] + ["A4 d=1/4"] + lines[at:]) + "\n"
    bad = ts.execute("scoreir_edit_and_verify", {"system": "piano", "text": broken})
    show("2. 提交一版超拍的谱", bad)
    print("   → 系统拒绝提交，并指出具体小节；模型据此重写，而不是自说自话。")

    good = ts.execute("scoreir_edit_and_verify",
                      {"system": "piano", "text": text, "render": True, "format": "png"})
    show("3. 提交合法版本", {k: v for k, v in good.items()
                              if k in ("ok", "sha256", "nodes", "warnings")})
    if good.get("image"):
        print(f"   出图：{good['image']['file_path']}（{good['image']['measures']} 小节）")

    bundle = ts.execute("scoreir_compile_text", {"system": "piano", "text": text})["bundle"]
    target = next(n["id"] for n in bundle["nodes"] if n["type"] == "note")
    mut = ts.execute("scoreir_mutate", {"bundle": bundle, "nodeId": target,
                                        "patch": {"octave": 5}})
    first_note = next((ln for ln in mut["text"].splitlines()
                       if ln and not ln.startswith("#") and ln != "|"), "")
    show("4. 改一个音的八度", {"ok": mut["ok"], "line": first_note})
    check = ts.execute("scoreir_edit_and_verify",
                       {"system": "piano", "text": mut["text"]})
    show("5. 改完必须再过一次验", {"ok": check["ok"], "stage": check.get("stage")})

    print("\n闭环要点：改谱不是一次函数调用，而是「提交—校验—修正」的往复；"
          "无损与乐理约束由代码守，不由模型守。")


if __name__ == "__main__":
    main()

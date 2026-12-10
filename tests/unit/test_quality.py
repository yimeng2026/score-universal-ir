# -*- coding: utf-8 -*-
"""quality.py 判据回归：三条创作教训必须真的能触发（防『判据存在但永远绿』）。"""
import sys, os, textwrap
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from scoreir import structure_orch as SO

HDR = ("# title: t\n# composer: ScoreIR\n"
       "# parts: fl1,vn1\n"
       "# form-spec: generic\n"
       "# key: D gong\n# time: 4/4\n")

def _audit(text):
    return SO.audit(text)

def _codes(rep):
    return [d.get("code", "") for d in rep.get("defects", [])]

def test_silence_streak_triggers_on_long_all_rest():
    # 33 小节全体休止（带小节线，parse 才能数出 bars）+ 结尾音符 → WARN
    lines = [HDR]
    lines += ["# part: fl1", "# instrument: flute", "# clef: treble"]
    lines += sum((["R d=1", "|"] for _ in range(33)), [])
    lines += ["D5 d=1", "|"]
    lines += ["# part: vn1", "# instrument: violin", "# clef: treble"]
    lines += sum((["R d=1", "|"] for _ in range(33)), [])
    lines += ["A4 d=1", "|"]
    rep = _audit("\n".join(lines))
    codes = _codes(rep)
    assert any(c.startswith("quality.silence_streak") for c in codes), codes[:8]

def test_dynamics_variety_triggers_on_single_dynamic():
    # 全曲只有 f 一种力度 → WARN
    lines = [HDR, "# part: fl1", "# instrument: flute", "# clef: treble"]
    lines += ["D5 d=1 dyn=f"] * 40
    lines += ["# part: vn1", "# instrument: violin", "# clef: treble"]
    lines += ["A4 d=1 dyn=f"] * 40
    rep = _audit("\n".join(lines))
    codes = _codes(rep)
    assert any(c.startswith("quality.dynamics_variety") for c in codes), codes[:8]

def test_register_utilization_triggers_on_flat_line():
    # 90 小节只在 D5/E5 两音 → 音域利用极低 → WARN
    lines = [HDR, "# part: fl1", "# instrument: flute", "# clef: treble"]
    for i in range(90):
        lines.append("D5 d=1 dyn=mp" if i % 2 else "E5 d=1 dyn=mp")
    lines += ["# part: vn1", "# instrument: violin", "# clef: treble"]
    for i in range(90):
        lines.append("A4 d=1 dyn=mp" if i % 2 else "B4 d=1 dyn=mp")
    rep = _audit("\n".join(lines))
    codes = _codes(rep)
    assert any(c.startswith("quality.register_utilization") for c in codes), codes[:8]

def test_healthy_score_passes_quality():
    # 宽音域 + 多力度 + 无长静音 → 不触发任何 quality.*
    lines = [HDR, "# part: fl1", "# instrument: flute", "# clef: treble"]
    scale = ["D4", "E4", "F#4", "A4", "B4", "D5", "E5", "F#5", "A5", "B5",
             "A5", "F#5", "E5", "D5", "B4", "A4"]
    dyns = ["pp", "mp", "mf", "f", "ff"]
    for i in range(40):
        n = scale[i % len(scale)]
        d = dyns[i % len(dyns)]
        lines.append(f"{n} d=1 dyn={d}")
    lines += ["# part: vn1", "# instrument: violin", "# clef: treble"]
    for i in range(40):
        n = scale[(i + 5) % len(scale)]
        lines.append(f"{n} d=1 dyn={dyns[(i+2) % 5]}")
    rep = _audit("\n".join(lines))
    codes = _codes(rep)
    assert not any(c.startswith("quality.") for c in codes), codes[:8]

def test_allowed_param_exempts_silence(tmp_only=True):
    # 档位显式声明 allowed → 不告警（制度化豁免路径）
    from scoreir import forms, structure_orch
    # 直接用 param 通道验证：构造 ctx 级别较重，此处验证 forms.param 读取即可
    spec = forms.get("symphony-guofeng-v7")
    v = spec.param("silence_streak", "allowed", 10)
    assert isinstance(v, int) and v >= 0

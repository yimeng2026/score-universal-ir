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
    # 注：v3.9.10 修复了 param 键位 bug——判据读参数此前用短码，
    # 与注册键 quality.* 不一致，导致所有 param 豁免从未真正生效。
    from scoreir import forms
    spec = forms.get("symphony-guofeng-v7")
    v = spec.param("quality.silence_streak", "allowed", 10)
    assert v == 32, v
    s2 = forms.get("symphony-shanhe")
    assert s2.param("quality.timbre_stagnation", "max_run", 48) == 180


# ---- v2 文献轮新增三条（Piston 遮蔽 / Rimsky 轮换 / 对位第一戒）----

def _hdr(parts):
    return f"# title: t\n# composer: ScoreIR\n# parts: {parts}\n" \
           "# form-spec: generic\n# key: D gong\n# time: 4/4\n"

def _brassww_score(bars, ww_notes, br_notes):
    lines = [_hdr("fl1,tpt1")]
    lines += ["# part: fl1", "# instrument: flute", "# clef: treble"]
    lines += sum(([f"{ww_notes[i % len(ww_notes)]} d=1 dyn=mp", "|"]
                  for i in range(bars)), [])
    lines += ["# part: tpt1", "# instrument: trumpet", "# clef: treble"]
    lines += sum(([f"{br_notes[i % len(br_notes)]} d=1 dyn=f", "|"]
                  for i in range(bars)), [])
    return "\n".join(lines)

def test_register_collision_triggers_on_masked_tutti():
    # 小号 G4~D5 铺开、木管全程 C5/D5 贴在铜管音域内 → 遮蔽 WARN
    rep = _audit(_brassww_score(60, ["D5", "C5"], ["D5", "G4"]))
    codes = _codes(rep)
    assert any(c.startswith("quality.register_collision") for c in codes), codes[:8]

def test_register_collision_silent_when_ranges_apart():
    # 木管高八度扬起、铜管低区 → 不遮蔽，不告警
    rep = _audit(_brassww_score(60, ["A5", "B5"], ["G3", "A3"]))
    codes = _codes(rep)
    assert not any(c.startswith("quality.register_collision") for c in codes), codes[:8]

def test_timbre_stagnation_triggers_on_long_single_family():
    # 100 小节只有弦乐发声且无其他对照音色段 → 主导家族停滞 WARN
    lines = [_hdr("vn1")]
    lines += ["# part: vn1", "# instrument: violin", "# clef: treble"]
    lines += sum(([f"{n} d=1 dyn=mp", "|"] for n in ["A4", "B4", "C5", "D5"] * 25), [])
    rep = _audit("\n".join(lines))
    codes = _codes(rep)
    assert any(c.startswith("quality.timbre_stagnation") for c in codes), codes[:8]

def test_parallel_fifths_octaves_triggers_and_healthy_passes():
    # vn1 与 va 同向保持纯五度 40 小节 → WARN
    lines = [_hdr("vn1,va1")]
    lines += ["# part: vn1", "# instrument: violin", "# clef: treble"]
    lines += sum(([f"{'A4' if i % 2 else 'B4'} d=1 dyn=mp", "|"] for i in range(40)), [])
    lines += ["# part: va1", "# instrument: viola", "# clef: alto"]
    lines += sum(([f"{'D4' if i % 2 else 'E4'} d=1 dyn=mp", "|"] for i in range(40)), [])
    rep = _audit("\n".join(lines))
    codes = _codes(rep)
    assert any(c.startswith("quality.parallel_fifths_octaves") for c in codes), codes[:8]
    # 反向进行（vn1 上行、va 下行）不构成平行 → 不告警
    lines2 = [_hdr("vn1,va1")]
    lines2 += ["# part: vn1", "# instrument: violin", "# clef: treble"]
    lines2 += sum(([f"{'A4' if i % 2 else 'B4'} d=1 dyn=mp", "|"] for i in range(40)), [])
    lines2 += ["# part: va1", "# instrument: viola", "# clef: alto"]
    lines2 += sum(([f"{'E4' if i % 2 else 'D4'} d=1 dyn=mp", "|"] for i in range(40)), [])
    rep2 = _audit("\n".join(lines2))
    codes2 = _codes(rep2)
    assert not any(c.startswith("quality.parallel_fifths_octaves") for c in codes2), codes2[:8]

def test_phrase_continuation_triggers_on_restart_stitching():
    # 合成"接缝"声部：每 6 小节静默后大跳进入 → 重启率高 → WARN
    lines = [_hdr("fl1")]
    lines += ["# part: fl1", "# instrument: flute", "# clef: treble"]
    for k in range(20):
        base = "C5" if k % 2 else "A6"      # 每次进入都是 >7 半音大跳（C5→A6=9）
        lines += ["R d=1", "|"] * 5
        lines += [f"{base} d=1 dyn=mp", "|"]
    rep = _audit("\n".join(lines))
    codes = _codes(rep)
    assert any(c.startswith("quality.phrase_continuation") for c in codes), codes[:8]


def test_phrase_continuation_silent_on_seamless_line():
    # 连续级进线（无静默重启）→ 不告警
    lines = [_hdr("fl1")]
    lines += ["# part: fl1", "# instrument: flute", "# clef: treble"]
    scale = ["D4", "E4", "F#4", "A4", "B4", "A4", "F#4", "E4"]
    for i in range(120):
        lines.append(f"{scale[i % 8]} d=1 dyn=mp")
        lines.append("|")
    rep = _audit("\n".join(lines))
    codes = _codes(rep)
    assert not any(c.startswith("quality.phrase_continuation") for c in codes), codes[:8]


def test_new_quality_codes_registered_everywhere():
    # forms.CHECK_CODES 与 quality.CHECKS 必须同名注册（缺一 = 判据永远绿）
    from scoreir import forms, quality
    for c in quality.CHECKS:
        assert c in forms.CHECK_CODES, c
        assert quality.CHECKS[c] is not None
    # FormSpec.level 对新判据默认 warn（制度化口径与旧三条一致）
    spec = forms.get("symphony-guofeng-v7")
    for c in quality.CHECKS:
        assert spec.level(c) == "warn", c

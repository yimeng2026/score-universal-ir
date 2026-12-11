# -*- coding: utf-8 -*-
import sys, os, math, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
from scoreir import mastering as M
import soundfile as sf

SR = 48000

def _sine(dur, f=440, amp=0.5, sr=SR):
    t = np.arange(int(dur*sr))/sr
    return amp*np.stack([np.sin(2*np.pi*f*t), np.sin(2*np.pi*f*t)*0.9], axis=1)

def test_measure_shape():
    m = M.measure(_sine(1.0), SR)
    for k in ["true_peak_dbtp","lufs_integrated","lra_lu","clipping_ratio",
              "stereo_corr","spectrum","silence_gaps"]:
        assert k in m, k

def test_limiter_caps_true_peak():
    hot = _sine(1.0, amp=3.0)  # 远超满刻度
    y = M.soft_limiter(hot, -1.0)
    assert M.true_peak_dbtp(y) <= -0.5, M.true_peak_dbtp(y)

def test_gain_reaches_target_loudness():
    quiet = _sine(2.0, amp=0.02)
    y = M.gain_to_lufs(quiet, SR, -16.0)
    assert abs(M.lufs(y, SR) - (-16.0)) < 3.0

def test_silence_gap_detection():
    x = _sine(3.0)
    gap = np.zeros((int(12*SR), 2))
    y = np.vstack([x, gap, x])
    gaps = M.silence_gaps(y, SR, -50, 8.0)
    assert len(gaps) >= 1
    assert gaps[0]["duration_s"] >= 10

def test_render_master_end_to_end():
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, "in.wav")
        wav = os.path.join(d, "out.wav")
        fl = os.path.join(d, "out.flac")
        # 恒定音的 LRA 数学上就是 ~0；母带链要有真实动态才能谈 LRA
        env = np.linspace(0.1, 1.5, int(3.0*SR))**2
        x = (_sine(3.0, amp=1.0) * env[:, None]).astype(np.float32)  # clipped peaks
        sf.write(src, x, SR, subtype="FLOAT")
        r = M.render_master(src, wav, fl, comp_format="FLAC", bitdepth="24")
        assert r["checks"]["peak_ok"]
        assert r["after"]["true_peak_dbtp"] <= -0.5
        assert os.path.exists(wav) and os.path.exists(fl)
        assert r["after"]["lra_lu"] > 0

def test_render_master_hits_target_lufs():
    """v2 回归：收敛式母带必须真的到达目标响度（旧链路被峰值线性归一
    吃掉响度增益，外部评审实测全辑散布 -15~-22.8 LUFS）。"""
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, "in.wav")
        wav = os.path.join(d, "out.wav")
        # 动态输入 + 高峰值超额（模拟 MuseScore 渲染的削波源）
        env = np.linspace(0.1, 3.0, int(3.0*SR))**2
        x = (_sine(3.0, amp=1.0) * env[:, None]).astype(np.float32)
        sf.write(src, x, SR, subtype="FLOAT")
        r = M.render_master(src, wav, os.path.join(d, "out.flac"),
                            spec=M.MasterSpec(target_lufs=-16.0))
        assert abs(r["after"]["lufs_integrated"] - (-16.0)) < 1.0, \
            r["after"]["lufs_integrated"]
        assert r["checks"]["peak_ok"] and r["checks"]["loudness_in_range"]


def test_deterministic():
    x = _sine(2.0, amp=0.7)
    a = M.soft_limiter(x.copy(), -1.0)
    b = M.soft_limiter(x.copy(), -1.0)
    assert np.allclose(a, b)  # 同输入同输出

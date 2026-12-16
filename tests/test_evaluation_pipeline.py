# -*- coding: utf-8 -*-
"""evaluation/ 人类听觉评分协议与分析工具的单元/集成测试。

覆盖：
- 8 个评分维度与 1/3/5 锚点；
- ICC(2,k)、Krippendorff α、Bradley-Terry、异常评分检测；
- CSV 校验与 CLI 空包/已填包分析；
- 试点包零预填评分，以及公共 clips.json 不泄漏盲听映射；
- 可选的 ffmpeg 音频归一冒烟（环境无 ffmpeg/soundfile 时 skip）。
"""
from __future__ import annotations

import csv
import json
import shutil
import subprocess
import sys
import wave
from itertools import combinations
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from evaluation.analyze import main as analyze_main  # noqa: E402
from evaluation.evalkit.anomalies import detect_anomalies  # noqa: E402
from evaluation.evalkit.bradley_terry import bradley_terry  # noqa: E402
from evaluation.evalkit.icc import icc_two_way  # noqa: E402
from evaluation.evalkit.krippendorff import krippendorff_alpha_ordinal  # noqa: E402
from evaluation.evalkit.loaders import (  # noqa: E402
    RATING_FIELDS, PAIR_FIELDS, dimension_ids, load_ratings_csv,
)
from evaluation.prepare_pilot_pack import build_pack, main as prepare_main  # noqa: E402

PACK_DIR = ROOT / "evaluation" / "pilot-pack"


def test_dimensions_are_eight_with_anchors():
    doc = json.loads((ROOT / "evaluation" / "dimensions.json").read_text("utf-8"))
    dims = doc["dimensions"]
    expected = [
        "melody_memorability", "harmonic_direction", "rhythmic_groove",
        "orchestration_balance", "timbral_comfort", "dynamics_breath",
        "emotion_communication", "overall_liking",
    ]
    assert [d["id"] for d in dims] == expected
    assert len(dims) == 8
    for d in dims:
        assert d["anchor_1"].strip()
        assert d["anchor_3"].strip()
        assert d["anchor_5"].strip()
        assert d["question"].strip()


def test_icc_two_way_manual_values():
    # n=2 clips, k=2 raters；MS_R=4, MS_C=1, MS_E=0 => ICC(2,k)=4/4.5。
    result = icc_two_way([[1, 2], [3, 4]])
    assert result["n_clips"] == 2
    assert result["k_raters"] == 2
    assert result["icc_2k"] == pytest.approx(8 / 9, abs=1e-12)
    assert result["icc_21"] == pytest.approx(0.8, abs=1e-12)


def test_icc_perfect_agreement_and_single_rater():
    perfect = icc_two_way([[1, 1], [3, 3], [5, 5]])
    assert perfect["icc_2k"] == pytest.approx(1.0)
    assert perfect["icc_21"] == pytest.approx(1.0)

    single = icc_two_way([[1], [2], [3]])
    assert single["icc_2k"] is None
    assert "评分者" in single["reason"]


def test_krippendorff_alpha_perfect_and_missing_values():
    assert krippendorff_alpha_ordinal(
        [[1, 1, 1], [2, 2, 2], [3, 3, 3]]
    ) == pytest.approx(1.0)

    alpha = krippendorff_alpha_ordinal([[1, 2], [2, 3], [3], []])
    assert alpha is None or -1.0 <= alpha <= 1.0


def test_bradley_terry_ranking_ties_and_disconnected_graph():
    # 注意：choice="A"/"B" 分别表示选择 tuple 中的第一个/第二个片段。
    pairs = (
        [("A", "B", "A")] * 3 + [("A", "B", "B")]
        + [("A", "C", "A")] * 3 + [("A", "C", "B")]
        + [("B", "C", "A")] * 2
        + [("B", "C", "tie")] * 2
    )
    result = bradley_terry(pairs)
    assert result["rank"][0] == "A"
    assert result["strength"]["A"] > result["strength"]["B"]
    assert result["strength"]["B"] > result["strength"]["C"]
    assert result["converged"] is True

    with pytest.raises(ValueError, match="不连通"):
        bradley_terry([("A", "B", "A"), ("C", "D", "A")])


def test_detect_constant_and_isolated_extreme():
    constant_records = [
        {"rater_id": "R1", "clip_id": "P1", "dimension": dim, "score": 3,
         "started_at": None, "finished_at": None}
        for dim in dimension_ids()
    ]
    flags = detect_anomalies(constant_records)
    assert any(f["code"] == "constant_ratings" for f in flags)

    extreme_records = []
    for rater, score in [("R1", 4), ("R2", 4), ("R3", 1)]:
        extreme_records.append({
            "rater_id": rater, "clip_id": "P1",
            "dimension": "overall_liking", "score": score,
            "started_at": None, "finished_at": None,
        })
    flags = detect_anomalies(extreme_records)
    assert any(f["code"] in {"isolated_extreme", "statistical_outlier"}
               and f["rater_id"] == "R3" for f in flags)


def test_load_ratings_csv_rejects_bad_score(tmp_path):
    path = tmp_path / "bad.csv"
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=RATING_FIELDS)
        w.writeheader()
        w.writerow({"rater_id": "R1", "clip_id": "P1",
                    "dimension": "overall_liking", "score": "9"})
    records, errors = load_ratings_csv(path)
    assert len(records) == 1
    assert errors
    assert "超出 1-5" in errors[0]


def test_build_pack_creates_blank_forms_and_blind_safe_manifest(tmp_path):
    pack = tmp_path / "pilot"
    result = build_pack(pack, rater_id="R9", seed=20261216)

    assert Path(result["ratings"]).exists()
    assert Path(result["pairs"]).exists()
    assert (pack / "校准锚点.md").exists()
    assert (pack / "README_评分说明.md").exists()
    assert (pack / "sealed_clip_key.json").exists()
    assert (pack / "sealed_audio_manifest.json").exists()

    with (pack / "ratings_R9.csv").open(encoding="utf-8", newline="") as f:
        ratings = list(csv.DictReader(f))
    assert len(ratings) == 32
    assert {r["clip_id"] for r in ratings} == {"P1", "P2", "P3", "P4"}
    assert all(r["score"] == "" for r in ratings)

    with (pack / "pairwise_R9.csv").open(encoding="utf-8", newline="") as f:
        pairs = list(csv.DictReader(f))
    assert len(pairs) == 6
    assert all(p["choice"] == "" for p in pairs)

    public = json.loads((pack / "clips.json").read_text("utf-8"))
    public_text = (pack / "clips.json").read_text("utf-8")
    assert len(public["clips"]) == 4
    for clip in public["clips"]:
        assert set(clip).isdisjoint({"slot", "title_hint", "source_path", "source_sha256"})
    assert "秋日" not in public_text
    assert "tape-" not in public_text

    sealed = json.loads((pack / "sealed_clip_key.json").read_text("utf-8"))
    assert len({m["blind_id"] for m in sealed["mapping"]}) == 4
    full = json.loads((pack / "sealed_audio_manifest.json").read_text("utf-8"))
    assert len(full["clips"]) == 4
    assert all("slot" in c and "title_hint" in c for c in full["clips"])


def test_committed_pilot_pack_has_no_prefilled_human_scores():
    with (PACK_DIR / "ratings_R1.csv").open(encoding="utf-8-sig", newline="") as f:
        ratings = list(csv.DictReader(f))
    assert len(ratings) == 32
    assert all(row["score"].strip() == "" for row in ratings)

    with (PACK_DIR / "pairwise_R1.csv").open(encoding="utf-8-sig", newline="") as f:
        pairs = list(csv.DictReader(f))
    assert len(pairs) == 6
    assert all(row["choice"].strip() == "" for row in pairs)

    public_text = (PACK_DIR / "clips.json").read_text("utf-8")
    public = json.loads(public_text)
    assert len(public["clips"]) == 4
    assert "秋日" not in public_text
    assert "tape-" not in public_text
    for clip in public["clips"]:
        assert "slot" not in clip
        assert "title_hint" not in clip
        assert "source_path" not in clip
        assert "source_sha256" not in clip
        assert clip["audio_status"] == "processed"
        assert clip["blind_audio"]
        audio_path = PACK_DIR / clip["blind_audio"]
        assert audio_path.exists()
        with wave.open(str(audio_path), "rb") as wf:
            assert wf.getframerate() == 44100
            assert wf.getnchannels() == 2
            assert wf.getnframes() / wf.getframerate() >= 30.0
        assert clip["integrated_lufs_after"] is not None
        assert -16.5 <= clip["integrated_lufs_after"] <= -15.5

    sealed = json.loads((PACK_DIR / "sealed_clip_key.json").read_text("utf-8"))
    assert len(sealed["mapping"]) == 4
    assert (PACK_DIR / "sealed_audio_manifest.json").exists()
    sealed_manifest = json.loads((PACK_DIR / "sealed_audio_manifest.json").read_text("utf-8"))
    assert len(sealed_manifest["clips"]) == 4
    for clip in sealed_manifest["clips"]:
        assert clip["source_sha256"]
        assert clip["source_ref"].startswith("trae/agent-19431455b2eade0e@")
        assert clip["source_path"].startswith("sketches/")
        assert clip["source_uri"].startswith("https://github.com/")


def test_prepare_cli_does_not_print_sealed_mapping(tmp_path, capsys):
    rc = prepare_main(["--pack-dir", str(tmp_path / "pack"), "--rater", "R9"])
    out = capsys.readouterr().out
    assert rc == 0
    assert "autumn-monologue" not in out
    assert "tape-a" not in out
    assert "tape-b" not in out
    assert "tape-c" not in out
    assert "blind mapping 未打印" in out


def test_cli_analyze_empty_committed_pack(tmp_path):
    out = tmp_path / "analysis"
    rc = analyze_main([
        "analyze",
        "--ratings", str(PACK_DIR / "ratings_R1.csv"),
        "--pairs", str(PACK_DIR / "pairwise_R1.csv"),
        "--out", str(out),
    ])
    assert rc == 0
    report = json.loads((out / "reliability.json").read_text("utf-8"))
    assert report["ratings"]["status"] == "awaiting_data"
    assert report["ratings"]["n_rated"] == 0
    assert (out / "reliability.md").exists()
    assert (out / "anomalies.csv").exists()


def test_cli_analyze_filled_synthetic_pack(tmp_path):
    ratings_path = tmp_path / "ratings.csv"
    pairs_path = tmp_path / "pairs.csv"
    clips = ["P1", "P2", "P3", "P4"]
    raters = ["R1", "R2", "R3"]
    dims = dimension_ids()

    with ratings_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=RATING_FIELDS)
        w.writeheader()
        for r_i, rater in enumerate(raters):
            for c_i, clip in enumerate(clips):
                for d_i, dim in enumerate(dims):
                    score = 1 + ((c_i * 2 + d_i + r_i) % 5)
                    w.writerow({
                        "rater_id": rater, "clip_id": clip, "dimension": dim,
                        "score": score, "started_at": "", "finished_at": "", "note": "",
                    })

    with pairs_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=PAIR_FIELDS)
        w.writeheader()
        trial = 1
        for a, b in combinations(clips, 2):
            w.writerow({
                "rater_id": "R1", "trial_no": trial,
                "trial_type": "pairwise_preference", "clip_a": a, "clip_b": b,
                "choice": "A" if a < b else "B", "confidence": "2",
                "response_seconds": "4.0", "note": "",
            })
            trial += 1

    out = tmp_path / "analysis"
    rc = analyze_main([
        "analyze", "--ratings", str(ratings_path),
        "--pairs", str(pairs_path), "--out", str(out),
    ])
    assert rc == 0
    report = json.loads((out / "reliability.json").read_text("utf-8"))
    assert report["ratings"]["status"] == "ok"
    assert report["ratings"]["n_rated"] == 96
    assert len(report["ratings"]["dimensions"]) == 8
    assert report["pairs"]["bradley_terry"]["rank"][0] == "P1"
    assert (out / "reliability.md").read_text("utf-8").startswith("# 人类听觉评分分析报告")


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="需要 ffmpeg 音频处理工具")
def test_prepare_pack_normalizes_real_audio_segment(tmp_path):
    soundfile = pytest.importorskip("soundfile")
    src = tmp_path / "tone.wav"
    subprocess.run([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=32",
        "-ar", "44100", "-ac", "1", str(src),
    ], check=True)

    pack = tmp_path / "audio-pack"
    result = build_pack(
        pack,
        audio_map={"tape-a": {"path": str(src)}},
        rater_id="R1",
        segment_seconds=30.0,
    )
    clip = next(c for c in result["clips"] if c["slot"] == "tape-a")
    assert clip["audio_status"] == "processed"
    out_audio = pack / clip["blind_audio"]
    assert out_audio.exists()
    info = soundfile.info(str(out_audio))
    assert info.duration >= 30.0
    assert info.samplerate == 44100
    assert info.channels == 2

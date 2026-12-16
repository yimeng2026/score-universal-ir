#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成可直接填写的人类听测试点包（默认 evaluation/pilot-pack/）。

包含：
- ratings_<rater>.csv：4 片段 × 8 维度 = 32 行，结构预填、**score 列全空**（不预填任何人类评分）
- pairwise_<rater>.csv：4 片段的 6 个随机侧别成对比较
- playlist.csv：该评分者的随机播放顺序（与盲编号独立）
- 校准锚点.md / README_评分说明.md
- clips.json（评分前可打开的盲听安全机器清单，只含 P 编号与音频处理状态）
- sealed_clip_key.json / sealed_audio_manifest.json（盲编号↔真实槽位、来源与 sha256 的密封材料，评分完成前勿开）
- audio/blind/：若提供源音频，则切 ≥30s 代表段并统一到 -16 LUFS / -1 dBTP 后以盲编号命名；
  未提供时生成 audio/README_音频放置说明.md，包仍可先填表单结构。

音频处理优先 ffmpeg（两遍 loudnorm 由单遍滤镜近似），否则用 soundfile+pyloudnorm。
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import shutil
import subprocess
from pathlib import Path

from evaluation.evalkit.loaders import (
    EVAL_DIR, RATING_FIELDS, PAIR_FIELDS, load_dimensions,
)

DEFAULT_PACK = EVAL_DIR / "pilot-pack"
SEED = 20261216
LUFS_TARGET = -16.0
TRUE_PEAK = -1.0
MIN_SEGMENT_S = 30.0
DEFAULT_SEGMENT_S = 45.0

# 试点要求的四个槽位（《秋日独白》+ A/B/C 三个样带）
DEFAULT_SLOTS = [
    ("autumn-monologue", "《秋日独白》"),
    ("tape-a", "样带 A"),
    ("tape-b", "样带 B"),
    ("tape-c", "样带 C"),
]

AUDIO_README = """# audio/ — 盲听音频目录

盲听文件命名为 `blind/P1.wav … P4.wav`，**文件名不含作品信息**。
当前包的 `../clips.json` 是盲听安全清单；若四个片段的 `audio_status` 均为 `processed`，
则 `blind/` 中已有四段经响度归一的 45 秒代表段。真实作品名、来源分支、原始路径与
sha256 都在 `../sealed_audio_manifest.json`，**评分完成前不要打开**。

## 如何重新导入并生成盲听音频

1. 把四份音频（wav/flac/m4a/mp3 均可，建议无损）放到 `audio/inbox/`。
2. 在 `audio/inbox/clips_inbox.json` 写明槽位与文件（可选 start_s/end_s 选段）：

```json
{
  "autumn-monologue": {"path": "audio/inbox/qiuri.mp3", "start_s": 0, "end_s": 45},
  "tape-a": {"path": "audio/inbox/A.wav"},
  "tape-b": {"path": "audio/inbox/B.wav"},
  "tape-c": {"path": "audio/inbox/C.flac"}
}
```

3. 回到仓库根目录重跑（已填写的评分不会被覆盖，除非显式 --force-forms）：

```bash
python -m evaluation.prepare_pilot_pack \\
    --audio-map-json evaluation/pilot-pack/audio/inbox/clips_inbox.json
```

脚本会：校验时长（每段 ≥30 秒，不足则报错不使用）→ 截取代表段（默认前 45 秒，
可用 `--segment-seconds` 或 inbox 的 start/end 指定）→ 统一响度到 **-16 LUFS**、
真峰值 ≤ **-1 dBTP** → 转 `audio/blind/P<n>.wav`（44.1 kHz 立体声优先）→
把盲听安全的响度/时长写入 `clips.json`，把来源路径与 sha256 写入评分结束后才可开启的
`sealed_audio_manifest.json`。

也可用重复参数直接映射：`--audio-map autumn-monologue=/path/qiuri.wav --audio-map tape-a=/path/a.wav …`。

> 注意：导入前请自行确认音频来源允许用于内部试听评测；本工具不抓取、不绕过任何限制。
"""


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def assign_blind_ids(slots: list[tuple[str, str]], seed: int) -> list[dict]:
    rng = random.Random(seed)
    ids = [f"P{i + 1}" for i in range(len(slots))]
    perm = ids[:]
    rng.shuffle(perm)
    return [
        {"blind_id": perm[i], "slot": slot, "title_hint": title}
        for i, (slot, title) in enumerate(slots)
    ]


def _ffmpeg_process(src: Path, dst: Path, start: float | None,
                    duration: float) -> dict:
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    if start is not None:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", str(src), "-t", f"{duration:.3f}",
            "-af", f"loudnorm=I={LUFS_TARGET}:TP={TRUE_PEAK}:LRA=11",
            "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", str(dst)]
    subprocess.run(cmd, check=True)
    return {"processor": "ffmpeg-loudnorm"}


def _python_process(src: Path, dst: Path, start: float | None,
                    end: float | None, duration: float) -> dict:
    import soundfile as sf
    import numpy as np
    try:
        import pyloudnorm as pyln
        have_pyln = True
    except ImportError:
        have_pyln = False

    data, sr = sf.read(str(src), always_2d=True)
    if start is not None or end is not None:
        a = int((start or 0.0) * sr)
        b = int((end if end is not None else (start or 0.0) + duration) * sr)
        data = data[a:b]
    elif data.shape[0] > int(duration * sr):
        data = data[: int(duration * sr)]
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)

    before = None
    if have_pyln:
        meter = pyln.Meter(sr)
        before = float(meter.integrated_loudness(data))
        if np.isfinite(before) and abs(before) < 70:
            data = pyln.normalize.loudness(data, before, LUFS_TARGET)
        peak = float(np.max(np.abs(data))) if data.size else 0.0
        ceiling = 10 ** (TRUE_PEAK / 20.0)
        if peak > ceiling:
            data = data * (ceiling / peak)
    sf.write(str(dst), data, sr, subtype="PCM_16")
    after = None
    if have_pyln:
        after = float(pyln.Meter(sr).integrated_loudness(data))
    return {"processor": "pyloudnorm+soundfile" if have_pyln else "gain-peak-only(no-pyloudnorm)",
            "integrated_lufs_before": before, "integrated_lufs_after": after,
            "sample_rate": sr}


def _measure_integrated_lufs(path: Path) -> float | None:
    try:
        import soundfile as sf
        import pyloudnorm as pyln
    except ImportError:
        return None
    data, sr = sf.read(str(path), always_2d=True)
    if data.shape[1] == 1:
        data = data.repeat(2, axis=1)
    value = float(pyln.Meter(sr).integrated_loudness(data))
    return value if value == value else None


def _enforce_integrated_lufs(path: Path) -> tuple[float | None, float | None]:
    """在 ffmpeg 单遍 loudnorm 后用积分响度做一次保守增益校正。"""
    before = _measure_integrated_lufs(path)
    if before is None:
        return None, None
    gain = 10 ** ((LUFS_TARGET - before) / 20.0)
    try:
        import numpy as np
        import soundfile as sf
    except ImportError:
        return before, None
    data, sr = sf.read(str(path), always_2d=True)
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)
    ceiling = 10 ** (TRUE_PEAK / 20.0)
    sample_peak = float(np.max(np.abs(data))) if data.size else 0.0
    if gain > 1.0 and sample_peak * gain > ceiling:
        gain = ceiling / max(sample_peak, 1e-12)
    sf.write(str(path), data * gain, sr, subtype="PCM_16")
    return before, _measure_integrated_lufs(path)


def process_audio(clip: dict, src: Path, out_dir: Path,
                  segment_seconds: float) -> dict:
    """返回更新后的 clip 条目字段。失败抛异常由调用方记录。"""
    import soundfile as sf
    info = sf.info(str(src))
    total = info.duration
    start = None
    end = None
    if clip.get("start_s") is not None:
        start = float(clip["start_s"])
        end = float(clip["end_s"]) if clip.get("end_s") is not None else start + segment_seconds
    seg_len = (end - start) if (start is not None and end is not None) else min(segment_seconds, total)
    if seg_len < MIN_SEGMENT_S:
        raise ValueError(f"选段长度 {seg_len:.1f}s < 最低 {MIN_SEGMENT_S:.0f}s")
    if start is not None and end is not None and end > total + 0.5:
        raise ValueError(f"选段终点 {end:.1f}s 超出音频总时长 {total:.1f}s")

    out_dir.mkdir(parents=True, exist_ok=True)
    dst = out_dir / f"{clip['blind_id']}.wav"
    if shutil.which("ffmpeg"):
        proc = _ffmpeg_process(src, dst, start, seg_len)
        after_info = sf.info(str(dst))
        lufs_before, lufs_after = _enforce_integrated_lufs(dst)
        result = {
            **proc,
            "duration_seconds": after_info.duration,
            "integrated_lufs_before": lufs_before,
            "integrated_lufs_after": lufs_after,
        }
    else:
        result = _python_process(src, dst, start, end, seg_len)
        result["duration_seconds"] = seg_len
    result.update({
        "source_path": clip.get("source_path") or str(src),
        "source_import_path": str(src),
        "source_ref": clip.get("source_ref"),
        "source_uri": clip.get("source_uri"),
        "blind_audio": str(Path("audio/blind") / dst.name),
        "audio_status": "processed",
        "segment_start_s": start,
        "segment_end_s": (start + seg_len) if start is not None else seg_len,
        "source_sha256": sha256_file(src),
    })
    return result


def render_anchors_md(dims_doc: dict) -> str:
    L = ["# 评分校准锚点（1 分 / 3 分 / 5 分）\n",
         "> 打分前通读一遍。2、4 分取相邻锚点之间；遇到本页未覆盖的情形，",
         "> 以『该维度问题』为基准做相对判断，并在 note 中写明理由。\n",
         "评分刻度统一为整数 1–5：**1 = 锚定的最差状态，3 = 可接受/无明显短板，5 = 锚定的优秀状态**。\n"]
    for i, d in enumerate(dims_doc["dimensions"], 1):
        L.append(f"## {i}. {d['zh']} `{d['id']}`\n")
        L.append(f"**评分问题**：{d['question']}\n")
        L.append("| 分值 | 锚点定义 |")
        L.append("| --- | --- |")
        L.append(f"| 1 | {d['anchor_1']} |")
        L.append(f"| 3 | {d['anchor_3']} |")
        L.append(f"| 5 | {d['anchor_5']} |")
        L.append("")
    return "\n".join(L)


def render_readme(pack: Path, clips: list[dict], rater_id: str,
                  audio_ready: bool) -> str:
    n = len(clips)
    L = [f"# 人类听觉评分试点包 — 评分者 {rater_id}\n",
         "这是**协议与空白工具包**：包内没有、也不允许预填任何人类评分。",
         "你将是第一位评分者；完成后运行仓库的分析命令生成信度报告。\n",
         "## 包内文件\n",
         "- `playlist.csv`：你的随机播放顺序（只含盲编号 P1–P" + str(n) + "）",
         f"- `ratings_{rater_id}.csv`：{n} 片段 × 8 维度 = {n * 8} 行，填写 `score`（1–5 整数）与可选时间戳/备注",
         f"- `pairwise_{rater_id}.csv`：{n} 个片段的全部 {n * (n - 1) // 2} 对成对比较（填写 choice=A/B/tie）",
         "- `abx_template.csv`：ABX 试验空白模板（细微差异时可选使用）",
         "- `校准锚点.md`：八个维度 1/3/5 分锚点，**开始前必读**",
         "- `clips.json`：盲听安全机器清单，只含 P 编号、音频状态与响度/时长处理记录",
         "- `sealed_clip_key.json`、`sealed_audio_manifest.json`：盲编号↔真实作品、来源路径与 sha256 的密封映射，**全部评分提交前不要打开**",
         "- `audio/blind/`：盲听音频（-16 LUFS 归一、每段 ≥30 秒）"
         + ("；当前已就绪。" if audio_ready else "；**当前为空——运行环境未找到四份样带，按 `audio/README_音频放置说明.md` 导入后生成**。"),
         "- `analysis/`：评分回收后由 `python -m evaluation.analyze analyze ...` 写入。\n",
         "## 评分流程（约 40–60 分钟）\n",
         "1. **校准**：通读 `校准锚点.md`，必要时用任意熟悉曲目在心里对齐 1/3/5。",
         "2. **设备**：优先封闭式耳机；关闭播放器/声卡的所有音效、均衡与响度『增强』；环境尽量安静。",
         "3. **盲听**：只按 `playlist.csv` 顺序播放 `audio/blind/P*.wav`；不要打开文件名之外的元数据、",
         "不要先看 `sealed_clip_key.json` 或任何生成器读数/乐评报告。",
         "4. **逐段评分**：每段至少完整听 **30 秒**（建议听完整代表段，可重听 1–2 次），",
         "听完立即在 `ratings_" + rater_id + ".csv` 对应 8 行填 1–5；不要在听下一段后回填。",
         "5. **成对比较**：全部片段打完分后，再做 `pairwise_" + rater_id + ".csv` 的 6 对盲听比较；",
         "若两段差异细微、直接打分犹豫，优先用成对比较或 `abx_template.csv` 的 ABX 试验。",
         "6. **时间戳（可选）**：如填写 started_at/finished_at（ISO-8601，如 2026-12-16T20:00:00+08:00），",
         "分析器会标记异常过快的评分；不填不影响信度计算。",
         "7. **揭盲与分析**：填完保存后再打开 `sealed_clip_key.json` 核对作品名，然后运行：\n",
         "```bash",
         "python -m evaluation.analyze analyze \\",
         f"  --ratings evaluation/pilot-pack/ratings_{rater_id}.csv \\",
         f"  --pairs evaluation/pilot-pack/pairwise_{rater_id}.csv \\",
         "  --out evaluation/pilot-pack/analysis",
         "```\n",
         "## 评分口径与信度\n",
         "- 8 个维度：旋律记忆性、和声方向感、节奏律动、配器平衡、音色舒适度、动态与呼吸、情绪传达、整体喜好。",
         "- 每位评分者独立打分，**不要互相讨论后改分**；疑问写在 note。",
         f"- 试点要求每首作品至少 **3 位评分者**；你是 {rater_id}，后续评分者复制本包并使用新的 rater_id",
         "（可用 `python -m evaluation.prepare_pilot_pack --rater R2` 生成其专属随机顺序表单）。",
         "- 分析器计算 ICC(2,k)、Krippendorff α(ordinal)、Bradley-Terry 排名与异常标记；",
         "若 ICC/α 低于建议阈值（探索性 α≥0.667，结论性 ≥0.80），按报告建议扩到 5–8 名评分者并重做校准。\n",
         "## 重要声明\n",
         "本目录是**人类评分协议与数据采集工具**，仓库中目前没有任何真实人耳评分结果；",
         "`evaluation/analyze.py` 输出的指标只反映未来回收的评分一致性，不代表生成器质量已被人耳验证。\n"]
    return "\n".join(L)


def write_empty_templates(pack: Path) -> None:
    tdir = pack.parent / "templates"
    tdir.mkdir(parents=True, exist_ok=True)
    with (tdir / "ratings_long.csv").open("w", encoding="utf-8", newline="") as f:
        csv.DictWriter(f, fieldnames=RATING_FIELDS, lineterminator="\n").writeheader()
    with (tdir / "pairwise_comparisons.csv").open("w", encoding="utf-8", newline="") as f:
        csv.DictWriter(f, fieldnames=PAIR_FIELDS, lineterminator="\n").writeheader()
    with (tdir / "abx_trials.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["rater_id", "trial_no", "reference_a", "reference_b",
                    "unknown_z", "answer_X_or_Y", "confidence_1_3", "response_seconds", "note"])


def build_pack(pack_dir: Path = DEFAULT_PACK,
               audio_map: dict[str, dict] | None = None,
               rater_id: str = "R1",
               seed: int = SEED,
               segment_seconds: float = DEFAULT_SEGMENT_S,
               force_forms: bool = False) -> dict:
    pack_dir.mkdir(parents=True, exist_ok=True)
    (pack_dir / "audio" / "blind").mkdir(parents=True, exist_ok=True)
    (pack_dir / "analysis").mkdir(parents=True, exist_ok=True)
    dims_doc = load_dimensions()

    clips = assign_blind_ids(DEFAULT_SLOTS, seed)
    by_slot = {c["slot"]: c for c in clips}

    # 音频导入（可选）
    audio_results = []
    if audio_map:
        for slot, spec in audio_map.items():
            if slot not in by_slot:
                raise KeyError(f"audio_map 含未知槽位 {slot!r}；合法：{[s for s, _ in DEFAULT_SLOTS]}")
            src = Path(spec["path"]).expanduser()
            if not src.exists():
                raise FileNotFoundError(f"{slot} 音频不存在：{src}")
            clip = by_slot[slot]
            clip.update({k: v for k, v in spec.items() if k in (
                "start_s", "end_s", "source_path", "source_ref", "source_uri")})
            info = process_audio(clip, src, pack_dir / "audio" / "blind", segment_seconds)
            clip.update(info)
            audio_results.append(clip["blind_audio"])

    for c in clips:
        c.setdefault("source_path", None)
        c.setdefault("blind_audio", None)
        c.setdefault("audio_status", "ready" if c.get("blind_audio") else "missing_source")
        c.setdefault("segment_start_s", None)
        c.setdefault("segment_end_s", None)
        c.setdefault("duration_seconds", None)
        c.setdefault("integrated_lufs_before", None)
        c.setdefault("integrated_lufs_after", None)
        c.setdefault("source_sha256", None)
        c.setdefault("source_import_path", None)
        c.setdefault("source_ref", None)
        c.setdefault("source_uri", None)

    audio_ready = all(c["audio_status"] == "processed" for c in clips)

    common_manifest = {
        "pack_version": "pilot-v0.1.0",
        "generated_at": "2026-12-16",
        "seed": seed,
        "lufs_target": LUFS_TARGET,
        "true_peak_dbtp": TRUE_PEAK,
        "min_segment_seconds": MIN_SEGMENT_S,
        "rater_id": rater_id,
    }

    # clips.json：评分者可打开的盲听安全清单；不得包含 slot/title/source/sha256。
    public_manifest = {
        **common_manifest,
        "blinding": "UNSEALED — 本文件只含盲编号与音频处理信息；真实作品映射在密封文件中。",
        "clips": [{
            "blind_id": c["blind_id"],
            "blind_audio": c["blind_audio"],
            "audio_status": c["audio_status"],
            "processor": c.get("processor"),
            "duration_seconds": c["duration_seconds"],
            "segment_start_s": c["segment_start_s"],
            "segment_end_s": c["segment_end_s"],
            "integrated_lufs_before": c["integrated_lufs_before"],
            "integrated_lufs_after": c["integrated_lufs_after"],
        } for c in clips],
    }
    (pack_dir / "clips.json").write_text(
        json.dumps(public_manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    # 完整音频清单（符合 schemas/clip-manifest.schema.json）：密封，评分前勿开。
    sealed_manifest = {
        **common_manifest,
        "warning": "SEALED — 评分全部完成前请勿打开。本文件含真实槽位、来源路径与音频 sha256。",
        "clips": [{k: c.get(k) for k in (
            "blind_id", "slot", "title_hint", "source_path", "source_import_path",
            "source_ref", "source_uri", "blind_audio",
            "audio_status", "processor", "segment_start_s", "segment_end_s",
            "duration_seconds", "integrated_lufs_before", "integrated_lufs_after",
            "source_sha256")}
            for c in clips],
    }
    (pack_dir / "sealed_audio_manifest.json").write_text(
        json.dumps(sealed_manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    # 密封键（真实映射；评分前勿开）
    sealed = {
        "warning": "SEALED — 评分全部完成前请勿打开。打开即破坏盲听。",
        "seed": seed,
        "mapping": [{"blind_id": c["blind_id"], "slot": c["slot"], "title": c["title_hint"],
                     "source_path": c["source_path"], "source_ref": c["source_ref"],
                     "source_uri": c["source_uri"], "source_sha256": c["source_sha256"]}
                    for c in clips],
    }
    (pack_dir / "sealed_clip_key.json").write_text(
        json.dumps(sealed, ensure_ascii=False, indent=2), encoding="utf-8")

    # 随机播放顺序（该评分者）
    rng = random.Random(f"{seed}:{rater_id}")
    order = [c["blind_id"] for c in clips]
    rng.shuffle(order)
    with (pack_dir / "playlist.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["play_order", "blind_id", "completed(yes/no)", "listen_count", "notes"])
        for i, cid in enumerate(order, 1):
            w.writerow([i, cid, "", "", ""])

    # 评分长表（结构预填，score 全空；已存在且非强制则不覆盖用户数据）
    ratings_path = pack_dir / f"ratings_{rater_id}.csv"
    if force_forms or not ratings_path.exists():
        with ratings_path.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=RATING_FIELDS, lineterminator="\n")
            w.writeheader()
            for cid in order:
                for d in dims_doc["dimensions"]:
                    w.writerow({"rater_id": rater_id, "clip_id": cid,
                                "dimension": d["id"], "score": "",
                                "started_at": "", "finished_at": "", "note": ""})

    # 成对比较（6 对，随机 trial 顺序与侧别）
    pairs = []
    for i in range(len(order)):
        for j in range(i + 1, len(order)):
            a, b = order[i], order[j]
            if rng.random() < 0.5:
                a, b = b, a
            pairs.append((a, b))
    rng.shuffle(pairs)
    pair_path = pack_dir / f"pairwise_{rater_id}.csv"
    if force_forms or not pair_path.exists():
        with pair_path.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=PAIR_FIELDS, lineterminator="\n")
            w.writeheader()
            for t, (a, b) in enumerate(pairs, 1):
                w.writerow({"rater_id": rater_id, "trial_no": t,
                            "trial_type": "pairwise_preference",
                            "clip_a": a, "clip_b": b, "choice": "",
                            "confidence": "", "response_seconds": "", "note": ""})

    # ABX 空模板（10 行空白试验，键由实施者另行密封保存）
    abx_path = pack_dir / "abx_template.csv"
    if force_forms or not abx_path.exists():
        with abx_path.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["rater_id", "trial_no", "reference_a", "reference_b",
                        "unknown_z", "answer_X_or_Y", "confidence_1_3",
                        "response_seconds", "note"])
            for t in range(1, 11):
                w.writerow([rater_id, t, "", "", "", "", "", "", ""])

    (pack_dir / "校准锚点.md").write_text(render_anchors_md(dims_doc), encoding="utf-8")
    (pack_dir / "README_评分说明.md").write_text(
        render_readme(pack_dir, clips, rater_id, audio_ready), encoding="utf-8")
    (pack_dir / "audio" / "README_音频放置说明.md").write_text(AUDIO_README, encoding="utf-8")
    write_empty_templates(pack_dir)
    (pack_dir / "analysis" / ".gitkeep").touch()
    return {"pack_dir": str(pack_dir), "clips": clips, "play_order": order,
            "audio_ready": audio_ready, "ratings": str(ratings_path), "pairs": str(pair_path)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--pack-dir", default=str(DEFAULT_PACK))
    ap.add_argument("--rater", default="R1")
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--segment-seconds", type=float, default=DEFAULT_SEGMENT_S)
    ap.add_argument("--audio-map", action="append", default=[],
                    help="格式 slot=/path/to/audio，可重复")
    ap.add_argument("--audio-map-json", help="clips_inbox.json 路径")
    ap.add_argument("--force-forms", action="store_true",
                    help="覆盖已存在的评分/成对表单（会丢弃已填内容，慎用）")
    ap.add_argument("--show-sealed-mapping", action="store_true",
                    help="在 stdout 打印盲编号↔真实槽位；若你本人是评分者，不要使用")
    args = ap.parse_args(argv)

    audio_map: dict[str, dict] = {}
    for item in args.audio_map:
        if "=" not in item:
            raise SystemExit(f"--audio-map 参数格式错误：{item}（应为 slot=path）")
        slot, path = item.split("=", 1)
        audio_map[slot] = {"path": path}
    if args.audio_map_json:
        payload = json.loads(Path(args.audio_map_json).read_text(encoding="utf-8"))
        for slot, spec in payload.items():
            if isinstance(spec, str):
                spec = {"path": spec}
            audio_map[slot] = spec

    result = build_pack(Path(args.pack_dir), audio_map=audio_map or None,
                        rater_id=args.rater, seed=args.seed,
                        segment_seconds=args.segment_seconds, force_forms=args.force_forms)
    print(json.dumps({k: v for k, v in result.items() if k != "clips"},
                     ensure_ascii=False, indent=2))
    if args.show_sealed_mapping:
        print("blind mapping (sealed):",
              {c["blind_id"]: c["slot"] for c in result["clips"]})
    else:
        print("blind mapping 未打印以保护盲听；需要操作者核对时加 --show-sealed-mapping，"
              "或评分结束后查看 sealed_clip_key.json。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

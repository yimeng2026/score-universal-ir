# 人类听觉评分试点包 — 评分者 R1

这是**协议与空白工具包**：包内没有、也不允许预填任何人类评分。
你将是第一位评分者；完成后运行仓库的分析命令生成信度报告。

## 包内文件

- `playlist.csv`：你的随机播放顺序（只含盲编号 P1–P4）
- `ratings_R1.csv`：4 片段 × 8 维度 = 32 行，填写 `score`（1–5 整数）与可选时间戳/备注
- `pairwise_R1.csv`：4 个片段的全部 6 对成对比较（填写 choice=A/B/tie）
- `abx_template.csv`：ABX 试验空白模板（细微差异时可选使用）
- `校准锚点.md`：八个维度 1/3/5 分锚点，**开始前必读**
- `clips.json`：盲听安全机器清单，只含 P 编号、音频状态与响度/时长处理记录
- `sealed_clip_key.json`、`sealed_audio_manifest.json`：盲编号↔真实作品、来源路径与 sha256 的密封映射，**全部评分提交前不要打开**
- `audio/blind/`：盲听音频（-16 LUFS 归一、每段 ≥30 秒）；当前已就绪。
- `analysis/`：评分回收后由 `python -m evaluation.analyze analyze ...` 写入。

## 评分流程（约 40–60 分钟）

1. **校准**：通读 `校准锚点.md`，必要时用任意熟悉曲目在心里对齐 1/3/5。
2. **设备**：优先封闭式耳机；关闭播放器/声卡的所有音效、均衡与响度『增强』；环境尽量安静。
3. **盲听**：只按 `playlist.csv` 顺序播放 `audio/blind/P*.wav`；不要打开文件名之外的元数据、
不要先看 `sealed_clip_key.json` 或任何生成器读数/乐评报告。
4. **逐段评分**：每段至少完整听 **30 秒**（建议听完整代表段，可重听 1–2 次），
听完立即在 `ratings_R1.csv` 对应 8 行填 1–5；不要在听下一段后回填。
5. **成对比较**：全部片段打完分后，再做 `pairwise_R1.csv` 的 6 对盲听比较；
若两段差异细微、直接打分犹豫，优先用成对比较或 `abx_template.csv` 的 ABX 试验。
6. **时间戳（可选）**：如填写 started_at/finished_at（ISO-8601，如 2026-12-16T20:00:00+08:00），
分析器会标记异常过快的评分；不填不影响信度计算。
7. **揭盲与分析**：填完保存后再打开 `sealed_clip_key.json` 核对作品名，然后运行：

```bash
python -m evaluation.analyze analyze \
  --ratings evaluation/pilot-pack/ratings_R1.csv \
  --pairs evaluation/pilot-pack/pairwise_R1.csv \
  --out evaluation/pilot-pack/analysis
```

## 评分口径与信度

- 8 个维度：旋律记忆性、和声方向感、节奏律动、配器平衡、音色舒适度、动态与呼吸、情绪传达、整体喜好。
- 每位评分者独立打分，**不要互相讨论后改分**；疑问写在 note。
- 试点要求每首作品至少 **3 位评分者**；你是 R1，后续评分者复制本包并使用新的 rater_id
（可用 `python -m evaluation.prepare_pilot_pack --rater R2` 生成其专属随机顺序表单）。
- 分析器计算 ICC(2,k)、Krippendorff α(ordinal)、Bradley-Terry 排名与异常标记；
若 ICC/α 低于建议阈值（探索性 α≥0.667，结论性 ≥0.80），按报告建议扩到 5–8 名评分者并重做校准。

## 重要声明

本目录是**人类评分协议与数据采集工具**，仓库中目前没有任何真实人耳评分结果；
`evaluation/analyze.py` 输出的指标只反映未来回收的评分一致性，不代表生成器质量已被人耳验证。

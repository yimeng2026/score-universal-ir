# Dataset Card — score-universal-ir 合规乐评试点语料

- 版本：`review-pilot-v0.1.0`（2026-12-16）
- 负责人：数据与索引工程师（yimeng2026/score-universal-ir 团队）
- 机器可读清单：[`manifest/review_manifest.csv`](manifest/review_manifest.csv)（3000 行，**不含摘录正文**，仅 `excerpt_chars` + `excerpt_sha256`）
- 分布汇总：[`manifest/summary.json`](manifest/summary.json)
- Schema：[`schema/review.schema.json`](schema/review.schema.json)（JSON Schema 2020-12）
- 源审计：[`SOURCES.md`](SOURCES.md)、[`sources.json`](sources.json)、[`audit/source_audit.json`](audit/source_audit.json)

## 1. 数据集概述

为 scoreir 符号音乐生成器的「好听度」方面建模建立的**合规试点**语料：3000 条音乐评论/音乐描述摘录，中英双语（en 2000 / zh 1000），按 8 个方面（旋律 melody、和声 harmony、节奏 rhythm、配器 orchestration、混音 mixing、音色 timbre、情绪反应 emotion、人声 vocals）做多标签弱标注，并带 polarity（positive/negative/neutral/mixed）。

**语料正文不分发、不进 git，且已于 2026-12-16 应用户口令从本机永久删除。** 删除前的全量正文 `artifacts/review-corpus/corpus.jsonl` sha256 为 `7d804f476439490da81930fc9934d64a8a63645952916639e9ac9df9c30e556f`（与 `summary.json` 记录一致）；逐文件删除清单（含原始 CSV 与 5 个维基分片的 sha256）见 [RETENTION.md](RETENTION.md) 与 [`retention/purge-log-2026-12-16.json`](retention/purge-log-2026-12-16.json)。当前仅保留去正文 manifest、聚合统计、基线指标、模型参数（joblib）、署名/许可标识与 CC BY-SA 4.0 许可证全文（[`licenses/`](licenses/)），以及采集/审计/训练代码、schema、审计证据与文档。正文可按 [PILOT_REPORT.md 第 4 节](PILOT_REPORT.md) 从原始许可源重建，重建产物仍仅限本地 `artifacts/`（已被 `.gitignore` 忽略）。

## 2. 数据来源与许可

| source | 记录数 | 语言 | 许可 | 署名 |
| --- | --- | --- | --- | --- |
| `musiccaps` | 2000 | en | **CC BY-SA 4.0**（数据卡 YAML 与 Kaggle 页一致；注意不是 CC BY 4.0） | Agostinelli et al., *MusicCaps*, arXiv:2301.11325；Google Research |
| `wikipedia-zh` | 1000 | zh | CC BY-SA 4.0 + GFDL（维基百科双许可历史文本） | 维基百科中文编者 / Wikipedia editors，附原文 URL 与许可链接 |

两源均有 **SA（相同方式共享）传染**：若未来对外分发包含摘录正文的语料包，整个语料包须以 CC BY-SA 4.0 授权并提供完整署名、许可链接与原文 URL。本试点仅在本地做研究与基线训练，不构成再分发。

- MusicCaps 记录的 `url` 指向 Kaggle 数据卡，`item_url` 指向对应 YouTube 片段（**不下载音视频**）；数据集本身不含 artist/album，两字段为 null。
- 中文维基记录 `url` 为 `https://zh.wikipedia.org/wiki/<条目>#<评价章节锚点>`；采集自 Wikimedia 官方 HF 数据集 `wikimedia/wikipedia` 的固定快照 `20231101.zh`（经 HF 公共镜像 `hf-mirror.com` 传输，内容与许可不变），不是实时爬取。
- 被排除/挂起的 11 个源（LP-MusicCaps、MTG-Jamendo、Last.fm、MusicBrainz、Jamendo API、豆瓣音乐、网易云音乐、QQ 音乐、Kaggle 平台、Song Describer、English Wikipedia 环境不可达）及具体原因见 [SOURCES.md](SOURCES.md) 与[试点报告第 6 节](PILOT_REPORT.md)。

## 3. 字段说明

| 字段 | 说明 |
| --- | --- |
| `review_id` | `source-<sha256(source\|item\|excerpt)[:16]>`，确定性、去标识化 |
| `source` / `source_item_id` | 来源 ID 与源内条目 ID（MusicCaps=ytid+start；wiki=条目 id+章节+句序） |
| `url` / `item_url` | 来源或许可证链接 / 原始条目锚点 |
| `license` / `license_evidence_url` | SPDX 标识与许可证据链接 |
| `retrieved_at` | UTC ISO-8601 秒级时间戳 |
| `artist` / `album` | 从维基条目正文/标题启发式抽取；MusicCaps 为 null；可能为空，不保证规范化 |
| `aspect` | 8 方面中的 0..n 个（本试点入库记录均 ≥1，否则在采集阶段丢弃并计数） |
| `polarity` | 规则弱标注：positive/negative/neutral/mixed |
| `excerpt` | 摘录正文（仅本地 corpus.jsonl；manifest 不含） |
| `excerpt_sha256` / `excerpt_chars` | 正文完整性校验与长度（manifest 用） |
| `language` | `zh` / `en` |
| `label_method` | `musiccaps-aspect-list+weak-rule-v1` 或 `weak-rule-v1` |
| `provenance` | 采集器版本、快照版本、原始文件名/分片 sha256、章节标题等 |

## 4. 采集与处理流程

1. `tools/reviews/audit_sources.py`：抓取并保存各源 robots.txt，`RobotFileParser` 判定拟访问路径，做无凭据最小端点探测，写 `reviews/audit/`。
2. `tools/reviews/collect_musiccaps.py`：下载 `musiccaps-public.csv`（5521 行，sha256 `8cc109ac507b5e5aed8ea73a5c8f897a9d0793f7397427e000adf4c05f6021c7`），解析官方 `aspect_list`，与 caption 一起过弱标注，确定性抽样 2000 条（seed 20261216）。
3. `tools/reviews/collect_wikipedia.py`：扫描 `20231101.zh` 快照 5 个分片（约 76 万条目），定位专辑条目与「評價/评价/樂評/專業評價/反響」章节，按句切分、去维基标记/引用/边缘引号、剔除影视串场句，按专辑上限 12 条采样至 1000 条。
4. `tools/reviews/build_manifest.py`：无第三方依赖的 schema 校验、按 `review_id` 去重（冲突报错）、生成 `corpus.jsonl`、去正文 CSV 与 `summary.json`。
5. `tools/reviews/labels.py`：中英双语正则弱标注；作品标题《…》掩码防止标题词污染；否定翻转的极性规则。

复现命令见 [PILOT_REPORT.md 第 4 节](PILOT_REPORT.md#4-采集与复现)。

## 5. 标注与已知偏差（重要）

- **aspect 与 polarity 均为规则弱标注，不是人工真值。** MusicCaps 的 aspect 映射额外使用了数据自带的官方 `aspect_list`，但其 caption 是声音描述，极性多为 neutral（全库 neutral 2044/3000）。
- 中文方面分布严重不均：例如 `wikipedia-zh` 中 harmony 仅 26 条、mixing 46、timbre 41；这些方面的模型指标方差大。
- 维基章节切分、专辑识别、artist/album 抽取均为启发式，存在漏切/误切；已用单元测试固定典型边界，但不覆盖全部维基模板。
- 样本不是随机抽样的「总体乐评」：MusicCaps 偏英文声音事件描述，中文维基偏专辑百科评价段；**不能据此推断全网乐评的方面/极性分布**。
- 若用于训练评测器，报告指标时必须同时说明「对弱标签的可复现性」这一口径；人工双标（建议每 aspect 50–100 条，报告 κ）是下一版本的前置条件。

## 6. 基线与指标

TF-IDF + OneVsRest 逻辑回归，**按语言分头**（en: word(1,2)+char_wb(2,4)；zh: jieba word(1,2), C=4），CPU 可跑。分组留出（group=source+source_item_id，test 20%，seed 20261216）：

- 总体 macro-F1 **0.8197**（n=565）
- en macro-F1 **0.8352**（n=413）；zh macro-F1 **0.6249**（n=152）
- 对照：全零 macro-F1 0.0；训练流行率基线 0.1815

完整 per-aspect precision/recall/F1 与支持数见 [`manifest/baseline_metrics.json`](manifest/baseline_metrics.json) 与报告第 5 节。模型工件（joblib）在 `artifacts/`，不进 git。

## 7. 个人信息与内容安全

- 语料来自公开百科文本与公开音乐描述数据集；manifest 不采集用户 ID、Cookie、邮箱等身份信息。
- 摘录仅用于非商业研究与本仓生成器评测；如权利方认为摘录不当，可通过仓库 issue 联系，下架对应 `review_id` 并在 manifest 增量版本中移除。
- 不抓取付费墙、不绕过验证码/反爬、不使用或存储任何访问令牌。

## 8. 版本与引用

- 快照/文件版本与 sha256：`summary.json`、各 `*.stats.json`、`raw/musiccaps-provenance.json`、`audit/`。
- 引用：
  - Agostinelli, A. et al. (2023). *MusicCaps: A Dataset of Music Descriptions Written by Music Experts*. arXiv:2301.11325.
  - Wikimedia Foundation. *wikimedia/wikipedia* dataset, snapshot `20231101.zh`（源文本 © Wikipedia editors, CC BY-SA 4.0 + GFDL）.

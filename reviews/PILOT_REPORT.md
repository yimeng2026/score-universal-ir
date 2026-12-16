# 合规乐评语料库与「好听度」基线 — 试点报告

- 仓库：`yimeng2026/score-universal-ir`（scoreir 符号音乐生成器）
- 试点日期：2026-12-16；语料版本：`review-pilot-v0.1.0`；标注版本：`weak-rule-v1`
- 语料正文**不进 git，且已于 2026-12-16 应用户口令从本地永久删除**（仅保留 manifest/聚合统计/模型参数与许可义务项，见 [RETENTION.md](RETENTION.md)）；本报告所有数字来自 `reviews/manifest/` 下提交的 JSON/CSV，可由 `tools/reviews/` 重跑复现。

## 1. 结论摘要

- 试点共 **3000 条**，英文 2000 条（MusicCaps）、中文 1000 条（中文维基专辑评价段），满足 2000–3000 条与中英兼顾。
- 13 个候选源逐个审计 robots/条款/许可：**2 个合规入库**，其余为许可未验证、需密钥、条款不授权或 robots/反爬排除（见第 6 节）。
- 关键合规纠正：**MusicCaps 实际许可是 CC BY-SA 4.0，不是任务书预估的 CC BY 4.0**；中文维基为 CC BY-SA 4.0 + GFDL。两源均有相同方式共享（SA）与署名义务。
- CPU 基线（按语言分头的 TF-IDF + OneVsRest 逻辑回归）在 565 条留出记录（按 source+source_item_id 分组划分）上：总体 **macro-F1 0.8197**、micro-F1 0.8532、exact-match 0.4478、hamming 0.1049。
- 分语言：英文 macro-F1 **0.8352**（n=413），中文 macro-F1 **0.6249**（n=152）。中文 harmony/mixing/timbre 正例极少（留出支持数 4/2/6），macro 指标置信度低。
- 上述 F1 衡量的是分类器对**弱规则标签的可复现性**，不是人工真值准确率。
- 已把 8 个 aspect 逐一映射到 scoreir 真实代码锚点（见 [RUBRIC.md](RUBRIC.md) 与 [`rubric.json`](rubric.json)），并显式标注混音/音色/人声三处覆盖缺口。

## 2. 源审计与许可

| 源 | 许可 | 获取通道 | 署名/SA 要点 |
| --- | --- | --- | --- |
| `wikipedia-zh` | CC-BY-SA-4.0 | https://hf-mirror.com/datasets/wikimedia/wikipedia/resolve/main/20231101.zh/ (沙箱内 zh.wikipedia.org 与 huggingface.co DNS/… | 署名“维基百科中文编者 / Wikipedia editors”，附许可链接与原文 URL；衍生摘录同样以 CC BY-SA 共享（SA 传染性）。本试点语料不分发正文（仅本地 artifacts），若未来随仓/发布语料包，必须附 attribution 与 SA 许可。 |
| `musiccaps` | CC-BY-SA-4.0 | https://hf-mirror.com/datasets/google/MusicCaps/resolve/main/musiccaps-public.csv （huggingface.co 在沙箱不可达；镜像文件 2,939,488 … | Google Research / MusicCaps authors (Andrea Agostinelli et al.), MusicCaps, CC BY-SA 4.0；引用 arXiv:2301.11325。 |

完整 robots 状态、条款链接、排除理由与逐源取证见 [SOURCES.md](SOURCES.md)。审计原始记录：[`audit/source_audit.json`](audit/source_audit.json)。

审计方法要点：

1. 对每个源抓取 `/robots.txt` 并保存原文快照，用 `urllib.robotparser` 对实际拟访问路径判定 can-fetch，同时做最小端点探测（不带任何凭据）。
2. 许可与条款分开判断：**robots 未禁止 ≠ 服务条款授权 ≠ 内容有开放许可**，三者同时满足才入库。
3. 沙箱内 `zh/en.wikipedia.org` 与 `huggingface.co` 网络不可达（DNS/TLS 阻断），改用 Wikimedia 官方 HF 数据集 `wikimedia/wikipedia` 的固定快照 `20231101.zh` 与 HF 文件公共镜像 `hf-mirror.com` 作为**传输通道**；内容、许可、署名义务不变，分片 sha256 全部记录。未对被排除源做任何绕过。

## 3. 语料 Schema 与条数分布

记录 schema：[`schema/review.schema.json`](schema/review.schema.json)（JSON Schema 2020-12）。字段：`review_id, source, url, license, retrieved_at, artist, album, aspect[8 选多], polarity, excerpt, language`，另附 `excerpt_sha256, source_item_id, label_method, provenance` 等溯源字段。

### 3.1 按来源/语言

| 来源 | 条数 | 语言 |
| --- | --- | --- |
| musiccaps | 2000 | en |
| wikipedia-zh | 1000 | zh |

### 3.2 按极性（弱标注）

| polarity | 条数 |
| --- | --- |
| mixed | 57 |
| negative | 510 |
| neutral | 2044 |
| positive | 389 |

### 3.3 按 aspect（多标签，总和 > 记录数）

| aspect | 合计 | MusicCaps(en) | Wikipedia(zh) |
| --- | --- | --- | --- |
| 旋律 `melody` | 1389 | 1262 | 127 |
| 和声 `harmony` | 697 | 671 | 26 |
| 节奏 `rhythm` | 1558 | 1412 | 146 |
| 配器 `orchestration` | 408 | 253 | 155 |
| 混音 `mixing` | 938 | 892 | 46 |
| 音色 `timbre` | 552 | 511 | 41 |
| 情绪反应 `emotion` | 1428 | 1204 | 224 |
| 人声 `vocals` | 1651 | 1165 | 486 |

- 时间范围（retrieved_at）：2026-12-16T10:44:52Z ~ 2026-12-16T10:45:05Z
- 历史 corpus.jsonl sha256（删除前记录）：`7d804f476439490da81930fc9934d64a8a63645952916639e9ac9df9c30e556f`
- 提交的去正文 manifest：[`manifest/review_manifest.csv`](manifest/review_manifest.csv) （3000 行，sha256 `f60f4ef65d18b5c4626336cd2dde9169b4f885e4ed7e02aab6cb4d1f51e34790`）
- 许可分布：CC-BY-SA-4.0=3000

### 3.4 正文留存状态（2026-12-16 应用户口令清理后）

**当前 git 分支与全部历史均不含乐评摘录正文**（`reviews/` 仅在一个提交中新增，manifest 无 `excerpt` 列；`artifacts/` 始终被 gitignore）。本地原始正文、归一化 JSONL、MusicCaps CSV 与 5 个维基分片共 1,147,899,653 字节已永久删除，删除清单（含逐文件 sha256）见 [`retention/purge-log-2026-12-16.json`](retention/purge-log-2026-12-16.json) 与 [RETENTION.md](RETENTION.md)。

保留：去正文 manifest、聚合统计、基线指标、模型参数（joblib）、署名/许可标识/许可证全文（[`licenses/CC-BY-SA-4.0.txt`](licenses/CC-BY-SA-4.0.txt)）、采集与审计代码。正文可由第 4 节命令从原始许可源重建，但重建产物仍只允许留在本地 artifacts。

## 4. 采集与复现

所有命令在仓库根目录、Python venv 中执行（`pip install scikit-learn requests pyarrow jieba joblib`）：

```bash
python -m tools.reviews.audit_sources            # 重抓 robots + 端点审计（--offline 用快照重算）
python -m tools.reviews.collect_musiccaps --limit 2000
# 中文维基快照分片（传输通道 hf-mirror，内容为 wikimedia/wikipedia 20231101.zh）：
#   下载 train-0000{1..5}-of-00006.parquet 到 artifacts/review-corpus/raw/
python -m tools.reviews.collect_wikipedia --backend hf-parquet --lang zh \
    --max-records 1000 --per-album-cap 12
python -m tools.reviews.build_manifest           # 校验+去重+生成 corpus/manifest/summary
python -m tools.reviews.train_baseline           # 双语分头训练+指标
python -m tools.reviews.render_docs              # 由 JSON 重生成 SOURCES/RUBRIC/REPORT
python -m pytest tests/test_reviews_pipeline.py -q
```

采集器内置：可联系 UA、robots 检查、限速/重试、确定性随机种子（20261216）、按专辑上限（12 条）防单一专辑主导、sha256 与 provenance。

测试：`tests/test_reviews_pipeline.py` 共 20 个用例全部通过（sklearn 缺失时基线冒烟用例自动 skip，故 CI 不安装 scikit-learn 也可收集）。在 Python 3.13 本地 venv 跑全量 `pytest tests -q`：1120 passed / 11 skipped / 4 failed，4 个失败均与本管线无关且属环境/数据缺失——`test_playability` 找不到真实谱面语料、`test_mastering` 音频端到端渲染（本机音频后端）、`test_mutation` 变异自测在 3.13 的字符串/进程差异；CI（Python 3.12 + requirements.txt）为权威环境。

## 5. 分类器指标

### 5.1 设置

- 特征/模型：英文头 = word TF-IDF(1,2,≤40k) + char_wb(2,4,≤60k) 的 FeatureUnion；中文头 = jieba 分词 word TF-IDF(1,2,≤40k)，C=4（试点 A/B 中最优；无 jieba 时回退 char(2,4)）。
- 两头均为 OneVsRestClassifier(LogisticRegression, class_weight=balanced, liblinear)，CPU 秒级~分钟级。
- 划分：GroupShuffleSplit(test_size=0.2); group=source+source_item_id；seed=20261216；train 2435 / test 565（同一全局划分后按语言训练/路由）。

### 5.2 总体与分语言/分源

| 范围 | test n | macro-F1 | micro-F1 | samples-F1 | exact | hamming |
| --- | --- | --- | --- | --- | --- | --- |
| **总体 pooled** | 565 | 0.8197 | 0.8532 | 0.7974 | 0.4478 | 0.1049 |
| en 头（word(1,2)+char_wb(2,4), C=1.0） | 413 | 0.8352 | 0.8684 | 0.8453 | 0.4019 | 0.1153 |
| zh 头（jieba-word(1,2), C=4.0） | 152 | 0.6249 | 0.7207 | 0.6675 | 0.5724 | 0.0765 |
| 源：musiccaps | 413 | 0.8352 | 0.8684 | 0.8453 | 0.4019 | 0.1153 |
| 源：wikipedia-zh | 152 | 0.6249 | 0.7207 | 0.6675 | 0.5724 | 0.0765 |

### 5.3 总体 per-aspect（留出集）

| aspect | support | precision | recall | F1 |
| --- | --- | --- | --- | --- |
| 旋律 `melody` | 269 | 0.9342 | 0.8439 | 0.8867 |
| 和声 `harmony` | 143 | 0.8255 | 0.8601 | 0.8425 |
| 节奏 `rhythm` | 325 | 0.9545 | 0.84 | 0.8936 |
| 配器 `orchestration` | 70 | 0.6197 | 0.6286 | 0.6241 |
| 混音 `mixing` | 188 | 0.9518 | 0.8404 | 0.8927 |
| 音色 `timbre` | 97 | 0.7471 | 0.6701 | 0.7065 |
| 情绪反应 `emotion` | 272 | 0.8392 | 0.7868 | 0.8121 |
| 人声 `vocals` | 319 | 0.9479 | 0.8558 | 0.8995 |

### 5.4 中文头 per-aspect（注意稀疏支持）

| aspect | support | precision | recall | F1 |
| --- | --- | --- | --- | --- |
| 旋律 `melody` | 25 | 0.9048 | 0.76 | 0.8261 |
| 和声 `harmony` | 4 | 1.0 | 0.25 | 0.4 |
| 节奏 `rhythm` | 22 | 0.9091 | 0.4545 | 0.6061 |
| 配器 `orchestration` | 14 | 0.8333 | 0.3571 | 0.5 |
| 混音 `mixing` | 2 | 1.0 | 1.0 | 1.0 |
| 音色 `timbre` | 6 | 1.0 | 0.1667 | 0.2857 |
| 情绪反应 `emotion` | 36 | 0.6538 | 0.4722 | 0.5484 |
| 人声 `vocals` | 79 | 0.8442 | 0.8228 | 0.8333 |

### 5.5 对照基线

| 基线 | macro-F1 | micro-F1 | exact | hamming |
| --- | --- | --- | --- | --- |
| 全零预测 | 0.0 | 0.0 | 0.0 | 0.3723 |
| 训练集流行率≥0.5 | 0.1815 | 0.4579 | 0.0212 | 0.3374 |

### 5.6 解读与局限

- 英文 caption 含官方 `aspect_list` 且模板化程度高，F1 偏高，存在对官方词表的可复现性成分；这不等于开放域乐评理解能力。
- 中文是真实章节句子，标签完全由规则产生；harmony/mixing/timbre 在留出集仅 4/2/6 个正例，F1 高方差（如 mixing=1.0 仅基于 2 条），**不得解读为分类器已解决这些方面**。
- 极性分布高度偏 neutral（2044/3000）：MusicCaps 是声音描述而非评价；规则极性仅作弱标签，未做人工一致性核验。
- 下一步：每 aspect 分层抽 50–100 条做人工双标，报告 Cohen's κ 与人工 F1；优先补中文稀疏方面与真实评价性语料（需新的合规源或授权）。

## 6. 无法合法获取 / 未验证源清单

| 源 | 决定 | 原因/未验证点 |
| --- | --- | --- |
| `wikipedia-en` | accepted-but-unreachable-in-sandbox | 未在本环境产出记录，记为“合规但当前环境不可达”，不伪造抓取结果。 |
| `lp-musiccaps` | hold-unverified-derived-provenance | LP-MusicCaps 由 MusicCaps（CC BY-SA 4.0）、Magnatagatune、Million Song Dataset 等多源派生；卡片的 MIT 是否覆盖派生数据、以及上游 MTT/MSD 的条款是否允许再分发与商用，未逐源核实。派生数据的许可不能由下游卡片单方重授。 |
| `mtg-jamendo` | audit-only-excluded-by-license-and-content-fit | 官方明确“solely for non-commercial research and academic use”，商用需 Jamendo S.A. 书面授权；NC+SA 与本仓库公开/潜在商用的分发口径不兼容。且内容为 genre/instrument/mood 标签（词表），不是评价性段落，不能直接作为乐评摘录。 |
| `lastfm` | unavailable-no-api-key-and-terms-gated | API 数据条款由 Last.fm 服务条款与 API TOS 约束，非开放内容许可；用户生成内容（标签/评论）版权不归平台可再授权。 |
| `musicbrainz` | metadata-only-permitted-but-not-needed-v1 | 数据本身 CC0；但 API 访问受其使用规范约束。 |
| `jamendo-api` | unavailable-no-client-id | 音频按曲目为各自 Creative Commons 许可；API 元数据使用受 Jamendo API 条款约束。 |
| `douban-music` | excluded-no-explicit-content-license-and-terms-restrict-automation | 用户乐评版权归作者；平台与用户协议未向第三方授予批量抓取/再分发/训练的明确许可。 |
| `netease-cloud-music` | excluded-robots-blocks-training-crawlers-and-terms-prohibit-scraping | 评论 UGC 无开放内容许可；服务条款禁止未经许可的自动化采集。 |
| `qq-music` | excluded-narrow-robots-allowlist-and-no-content-license | 评论/乐评无开放许可。 |
| `kaggle-platform` | per-dataset-review-required | Kaggle 上每个数据集许可由上传者选择，差异极大（CC0/CC BY/CC BY-SA/CC BY-NC/其他/未指定）；必须逐个读 Dataset Card 的 License 段并记录证据，未指定许可的按“保留所有权利”处理。 |
| `song-describer` | identified-not-ingested-v1 | 审计当日 Zenodo 共享出口间歇 403（unusual traffic），未取得记录全文与文件清单；记为“已识别、未完成核验”，不凭项目公告直接入库。 |

其他未验证项：

- **Wikipedia robots 快照**：审计期 zh/en.wikipedia.org robots.txt 请求超时，未取得本机快照；维基媒体 UA 政策与 API 开放条款作为补充证据，实际采集走离线快照。开放网络复现用 `collect_wikipedia.py --backend official-api`。
- **Song Describer（Zenodo 10072001）**：审计当日 Zenodo 共享出口间歇 403，文件级 LICENSE 与 sha256 未核验，不凭项目公告入库。
- **Kaggle 数据集**：平台 404 软 robots 页 + 登录要求；任何 Kaggle 候选必须逐数据集核许可，未指定许可按保留所有权利处理。
- **中文维基快照 5 个分片（约 1.1 GB）** 与 MusicCaps CSV 均在 `artifacts/review-corpus/raw/`，sha256 记录于各 `*.stats.json` / provenance；这些大文件不进 git。
- **弱标签质量**：未经人工核验；规则与标题掩码逻辑有单元测试，但不覆盖语言多样性。
- **CC BY-SA 传染**：若未来分发含正文的语料包（哪怕是摘录集合），MusicCaps 与维基摘录整体须以 CC BY-SA 4.0 授权并完整署名；本试点仅本地使用、git 只存去正文 manifest。

## 7. Rubric 摘要（aspect → 生成器旋钮）

| aspect | 主要直接旋钮（文件#行） | 关键测量代理 | 缺口 |
| --- | --- | --- | --- |
| 旋律 `melody` | scoreir/work_plan.py#236 `_MOTIF_CELLS`<br>scoreir/subject.py#158 `subject_drafter`<br>scoreir/subject.py#134 `_onsets` | aesthetics.surprisal_band (scoreir/aesthetics.py L112)：旋律进行意外度<br>measure_aesthetics.py 的 surprisal 分位数 | 没有直接的『好听度』标量；旋律评价目前只能通过动机重复度、surprisal 分位与人工听测间接对应。 |
| 和声 `harmony` | scoreir/work_plan.py#214 `_PROGRESSIONS`<br>scoreir/work_plan.py#326 `_CONTRAST`<br>scoreir/work_plan.py#323 `_CADENCE_AT`<br>scoreir/tension.py#35 `chord_tension/_DEG_TENSION/_QUAL_EXTRA`<br>scoreir/tension.py#43 `target_curve`<br>scoreir/tension.py#57 `harmony_for_section_tension` | aesthetics.tension_arc 的 disso 近距不协和分量（scoreir/aesthetics.py L206-L216） | 和声词表以五声性张力为主，不含功能和声的风格标签（如 jazz altered）；调式外和弦支持有限。 |
| 节奏 `rhythm` | scoreir/subject.py#134 `_onsets`<br>scoreir/work_plan.py#134 `Movement`<br>scoreir/work_plan.py#549 `expression_for` | aesthetics.breath (L237)：1/2/4/8/16/32 小节尺度的 cv 与 slope；measure_aesthetics.py 的 cv1/cv8/cv32/breathSlope | 没有独立的鼓组/律动模板参数；打击乐仅作为声部层级（orchestration 的 rhythm/timp 档），MIDI 通道 10 打击乐映射未在 GM_PROGRAMS 中建… |
| 配器 `orchestration` | scoreir/orchestration.py#81 `_TIERS`<br>scoreir/orchestration.py#124 `_MV_PROFILES`<br>scoreir/orchestration.py#377 `active_ids`<br>scoreir/orchestration.py#468 `lead_choir/is_lead` | MovementFeatures.fam_vec/parts_ratio (growth.py L52-L55)：家族参与向量与发声声部比；measure_aesthetics.py crowding 系列 | 配器以预制 tier/profile 为主，细到每件乐器的 doubling/独奏分配需改 profile 表；无自动平衡性校验之外的配器色彩评分。 |
| 混音 `mixing` | scoreir/mastering.py#241 `MasterSpec`<br>scoreir/mastering.py#182 `eq_tilt`<br>scoreir/mastering.py#204 `gain_to_lufs`<br>scoreir/mastering.py#213 `soft_limiter`<br>scoreir/mastering.py#250 `render_master` | aesthetics.tension_arc dynamicRange（符号层力度代理，非音频 DR）；母带输出的 LUFS/LRA 读数（mastering 内部） | 混音旋钮只存在于音频母带阶段；MIDI/符号阶段没有分轨音量/声像/混响发送/压缩参数，也没有 DAW 工程导出。未在 Windows + 专业音频环境实测前，音频渲染链路按 NO… |
| 音色 `timbre` | scoreir/midi.py#47 `GM_PROGRAMS`<br>scoreir/midi.py#99 `_program`<br>scoreir/midi.py#430 `program change 写出` | aesthetics.spectral_crowding (L279)：音高事件的频谱拥挤代理（符号域，不是真实音色频谱） | GM program 是离散音色选择，不含合成器参数/采样音色/麦克风/房间声学；实际听感依赖外部 soundfont/渲染器，本仓 CI 无法验证真实音频音色。GM_PROGRA… |
| 情绪反应 `emotion` | scoreir/tension.py#43 `target_curve`<br>scoreir/work_plan.py#522 `dynamics_for`<br>scoreir/work_plan.py#549 `expression_for`<br>scoreir/orchestration.py#124 `_MV_PROFILES` | aesthetics.tension_arc (L170)：peakPosition（峰值位置）、dynamicRange（曲线落差）；measure_aesthetics.py 输出其语料分位数 | 情绪反应是听者主观标签，生成器只有结构/力度代理量；弱标注 polarity 与 emotion aspect 不等价（情绪词不必然负向，labels.py 已做区分），不能把代理… |
| 人声 `vocals` | scoreir/lyrics.py#62 `_PHASE`<br>scoreir/lyrics.py#92 `assign/LyricPlan`<br>scoreir/orchestration.py#98 `_TIERS['Chorale'/'Chorale\'']`<br>scoreir/work_plan.py#564 `expression_for` | LyricPlan.assigned/skippedRest：歌词-音符对齐账（可量化可唱性缺口） | 无人声旋律写作专用规则（音域/换声点/咬字时值），无真实歌声合成；midi.py 缺 choir GM 映射（见 timbre gap）；MusicCaps 多为器乐描述，英文人声… |

完整旋钮说明、默认值、调参建议与行号锚点：[RUBRIC.md](RUBRIC.md) / [`rubric.json`](rubric.json)（行号由渲染器校验）。

## 8. 提交产物与重跑前后差异

| 产物 | 路径 | 是否进 git |
| --- | --- | --- |
| 源审计注册表 | `reviews/sources.json` | ✅ |
| robots 快照与审计结果 | `reviews/audit/` | ✅ |
| JSON Schema | `reviews/schema/review.schema.json` | ✅ |
| 去正文 manifest（3000 行 + 表头） | `reviews/manifest/review_manifest.csv` | ✅ |
| 分布汇总 | `reviews/manifest/summary.json` | ✅ |
| 基线指标 | `reviews/manifest/baseline_metrics.json` | ✅ |
| Rubric 数据/文档 | `reviews/rubric.json, reviews/RUBRIC.md` | ✅ |
| 源清单/报告/Dataset Card | `reviews/SOURCES.md, reviews/PILOT_REPORT.md, reviews/DATASET_CARD.md` | ✅ |
| 采集/审计/训练/渲染代码 | `tools/reviews/` | ✅ |
| 单元测试 | `tests/test_reviews_pipeline.py` | ✅ |
| 语料正文与原始分片 | `artifacts/review-corpus/（corpus/normalized/raw 正文已于 2026-12-16 删除；仅留模型与指标）` | ⛔ 已删除/ gitignore |

**前后差异（本试点为首次建库）**：

| 指标 | 试点前 | 试点后 |
| --- | --- | --- |
| 入库记录 | 0 | 3000 |
| 合规入库源 | 0 | 2（musiccaps, wikipedia-zh） |
| 审计登记源 | 0 | 13 |
| 语言 | — | en 2000 / zh 1000 |
| 基线 | 无 | 总体 macro-F1 0.8197（en 0.8352 / zh 0.6249，弱标签口径） |

## 9. 引用

- Agostinelli et al., *MusicCaps: A Dataset of Music Descriptions Written by Music Experts*, arXiv:2301.11325（数据 CC BY-SA 4.0）。
- Wikimedia Foundation & Wikipedia editors，中文维基百科条目文本，CC BY-SA 4.0 + GFDL；快照数据集 `wikimedia/wikipedia`（HuggingFace，快照日期 20231101）。
- 本报告不包含任何访问令牌；所有未认证探测均遵守各源 robots 与条款。

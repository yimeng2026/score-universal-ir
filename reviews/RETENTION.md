# 乐评语料留存与清理记录（2026-12-16）

本文件是应用户口令「不留正文」后的留存口径与删除清单。机器可读版本：
[`retention/purge-log-2026-12-16.json`](retention/purge-log-2026-12-16.json)（含逐文件字节数与 sha256）。

## 1. 清理口径

1. 没有明确许可的乐评原文：全部删除（本试点实际未入库任何此类原文；审计排除源从未落盘正文）。
2. 有明确许可的两源——MusicCaps（CC BY-SA 4.0，注意不是 CC BY 4.0）与中文维基百科（CC BY-SA 4.0 + GFDL）——同样**不保留摘录正文**，只保留：
   - 去正文 manifest（每条仅保留元数据、aspect/polarity 标签、`excerpt_chars` 与 `excerpt_sha256`）；
   - 聚合统计（分布、计数、分片哈希）；
   - 模型参数（TF-IDF 词表/权重与逻辑回归系数，joblib）；
   - 许可义务要求保留的署名、许可标识、许可链接与许可证全文；
   - 采集/审计/训练/渲染代码与单元测试。

## 2. 删除清单（本地永久删除，均从未进入 git）

| 文件 | 字节 | sha256 | 内容/许可 |
| --- | ---: | --- | --- |
| `artifacts/review-corpus/corpus.jsonl` | 5,459,468 | `7d804f476439490da81930fc9934d64a8a63645952916639e9ac9df9c30e556f` | 3000 条全量归一记录（含 excerpt 正文）；两源 CC BY-SA |
| `artifacts/review-corpus/normalized/musiccaps.jsonl` | 3,731,616 | `e333bf312afdf942036b5686f1d878e489af95c9f4a449bf8e7ec10ae8a24a2e` | MusicCaps 归一记录（含 caption） |
| `artifacts/review-corpus/normalized/wikipedia-zh.jsonl` | 1,727,852 | `6be040dfca281cd48acbfc83736a280f895198e84f5d96f41e80f815a760833a` | 中文维基评价句（CC BY-SA + GFDL） |
| `artifacts/review-corpus/raw/musiccaps-public.csv` | 2,939,484 | `8cc109ac507b5e5aed8ea73a5c8f897a9d0793f7397427e000adf4c05f6021c7` | MusicCaps 原始 CSV（5521 行 captions） |
| `artifacts/review-corpus/raw/zhwiki-20231101.zh-train-00001-of-00006.parquet` | 263,629,009 | `038b08e5aae38b5a1671794cee3fa0d4952c0d00fa0890a903d2de3f3fe5f703` | 维基快照分片（含全量条目文本） |
| `artifacts/review-corpus/raw/zhwiki-20231101.zh-train-00002.parquet` | 126,796,358 | `ec8f6c0dd1418b8fcd454278fb4f2bc7cd0ce8312f29c80b672533942601338f` | 同上 |
| `artifacts/review-corpus/raw/zhwiki-20231101.zh-train-00003-of-00006.parquet` | 262,039,932 | `4884e4933fa91f46dc9bf711db8be07f368da59b8cfc2e00e895a65a3284cbb1` | 同上 |
| `artifacts/review-corpus/raw/zhwiki-20231101.zh-train-00004-of-00006.parquet` | 256,719,920 | `415a5cd235a359a009c6bd6d488c3d9ee81ed3220b9f33fd04214558bc5150cd` | 同上 |
| `artifacts/review-corpus/raw/zhwiki-20231101.zh-train-00005-of-00006.parquet` | 224,856,014 | `803ae27118b1daf9be4403b57b679b8ce065fbffdfdea0c33c517255c17478df` | 同上 |
| `artifacts/review-corpus/raw/dl.log` | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | 空下载日志 |

合计约 **1.14 GB**。删除后 `artifacts/review-corpus/` 仅剩：

```
metrics/baseline_metrics.json          # 聚合指标副本
models/baseline_tfidf_logreg.joblib    # 模型参数（2.35 MB）
normalized/musiccaps.stats.json        # 采集聚合统计（无正文）
normalized/wikipedia-zh.stats.json     # 采集聚合统计 + 5 分片 sha256
raw/musiccaps-provenance.json          # 源 URL/字节/sha256 溯源
```

共享盘 `/trae/shared/agv2_ddba5db352cdc3160c3322e7f763888a73422706/` 未存放过语料文件；workspace 内其他 `corpus/train/*.jsonl` 是 scoreir 生成器自有的规则/编译训练数据（仓库既有文件），与本次乐评试点无关，未触碰。

## 3. Git 历史与当前分支核查

- `git rev-list --all --objects` 全 ref 扫描：不存在 `corpus.jsonl`、`normalized/*.jsonl`、`musiccaps-public.csv`、`*.parquet` 等正文路径对象。
- 额外用 `git cat-file --batch-all-objects` 扫描本地全部 566 个 Git Blob，并核对 index 与 `--all` 可达性：未引用 Blob 为 0；出现的源文件名/字段名只在代码、文档、溯源 URL 或去正文 manifest 的元数据中，不是 caption/excerpt 正文。
- `reviews/` 目录仅在提交 `3c8a377`（分支 `trae/agent-c1d8c4c3ac4bc7a5`）中一次性新增；该提交的 `review_manifest.csv` 共 20 列、**无 `excerpt` 列**；`provenance_json` 只含章节名、命中的标签词（单词/短词）、官方 aspect 标签、原始字段名与分片哈希，不含摘录句子。
- 抽查全部 3000 行：除 `attribution` 许可署名句（93 字符，属必须保留项）外，无成句正文。
- `artifacts/` 在 `.gitignore` 中，正文文件从未被 `git add`，因此**不需要 history rewrite / filter-repo**；当前分支与远端 `origin/trae/agent-c1d8c4c3ac4bc7a5` 历史中均无正文。
- `tests/test_reviews_pipeline.py` 内含少量**人工编写的合成测试句**（如「柔和的钢琴旋律…」），用于固定标注规则边界，不是采集来的乐评原文，予以保留。

## 4. 剩余物清单（git 跟踪）

| 类别 | 路径 |
| --- | --- |
| 去正文 manifest（3000 行） | [`manifest/review_manifest.csv`](manifest/review_manifest.csv) |
| 聚合分布 / 指标 | [`manifest/summary.json`](manifest/summary.json)、[`manifest/baseline_metrics.json`](manifest/baseline_metrics.json) |
| 采集统计与溯源（已从 artifacts 复制入库） | [`manifest/provenance/`](manifest/provenance/) |
| 源审计与 robots 证据 | [`sources.json`](sources.json)、[`SOURCES.md`](SOURCES.md)、[`audit/source_audit.json`](audit/source_audit.json)、[`audit/robots/`](audit/robots/) |
| Schema | [`schema/review.schema.json`](schema/review.schema.json) |
| Rubric | [`rubric.json`](rubric.json)、[`RUBRIC.md`](RUBRIC.md) |
| 文档 | [`PILOT_REPORT.md`](PILOT_REPORT.md)、[`DATASET_CARD.md`](DATASET_CARD.md)、本文件 |
| 许可证文本 | [`licenses/CC-BY-SA-4.0.txt`](licenses/CC-BY-SA-4.0.txt)（2026-12-16 自 creativecommons.org 官方 legalcode 下载；入库时规范末尾空行后为 20,137 字节，正文与结尾条款完整） |
| 代码与测试 | [`../tools/reviews/`](../tools/reviews/)、[`../tests/test_reviews_pipeline.py`](../tests/test_reviews_pipeline.py) |

## 5. 许可义务要求必须保留的内容

两源均为 **CC BY-SA 4.0**（维基文本另双许可 GFDL 1.3）。即使不再持有/分发正文，以下事项继续有效且已保留：

1. **署名（Attribution）**
   - MusicCaps：Agostinelli et al., *MusicCaps*, arXiv:2301.11325；Google Research / Kaggle 数据卡来源。体现在每条 manifest 的 `attribution`、`license_evidence_url` 列，以及 [DATASET_CARD.md](DATASET_CARD.md)、[SOURCES.md](SOURCES.md)。
   - 中文维基：Wikipedia 中文编者 / Wikimedia Foundation；每条 manifest 的 `url` 保留原文条目+章节锚点，便于回溯作者群与原始许可声明。
2. **许可证标识与链接**：每条记录的 `license=CC-BY-SA-4.0` 与 `license_evidence_url`；[`sources.json`](sources.json) 逐源许可块；GFDL 以 SPDX 标识 + 官方链接（<https://www.gnu.org/licenses/fdl-1.3.html>）保留。
3. **许可证文本**：CC BY-SA 4.0 全文已随仓保存于 [`licenses/CC-BY-SA-4.0.txt`](licenses/CC-BY-SA-4.0.txt)。GFDL 全文未复制——当前不分发任何维基正文，按 GFDL/CC 指引保留许可名称与链接即可；**若未来重新分发维基摘录（含语料包/衍生数据库的对外发布），必须同时附 CC BY-SA 与 GFDL 全文、完整署名、原文链接与修改声明，并以相同许可共享衍生库**。
4. **SA（相同方式共享）**：manifest 中的事实性字段（sha256、计数、规则标签）与模型参数是否构成「改编材料」存在解释空间；保守口径下，若对外发布包含摘录或其衍生标签的数据包，整体按 CC BY-SA 4.0 授权。本仓 git 只存去正文 manifest 与代码，不构成语料正文再分发。

## 6. 重建

正文可随时按 [PILOT_REPORT.md 第 4 节](PILOT_REPORT.md) 的命令从原始许可源重新采集（MusicCaps 官方 CSV / `wikimedia/wikipedia` 快照 `20231101.zh`），重建后的 `corpus.jsonl` 等正文文件仍写入被 gitignore 的 `artifacts/`，**不得再次提交**；如重建后需对外共享，先履行第 5 节署名+SA 义务。

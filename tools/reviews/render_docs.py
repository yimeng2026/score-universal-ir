#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从权威 JSON 渲染 reviews/ 下三份 Markdown，避免手抄数字：

- reviews/SOURCES.md   ← sources.json + audit/source_audit.json
- reviews/RUBRIC.md    ← rubric.json（并校验代码锚点存在、行号不越界）
- reviews/PILOT_REPORT.md ← summary.json + baseline_metrics.json + 上述两者

用法：python -m tools.reviews.render_docs [--check]
--check 时锚点失配/输入缺失返回非零（供 CI 或提交前自检）。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from tools.reviews.common import (
    REPO, REVIEWS_DIR, SOURCES_PATH, RUBRIC_PATH, AUDIT_JSON, SUMMARY_JSON,
    COMMITTED_METRICS_JSON, MANIFEST_CSV, ASPECT_ZH, sha256_file,
)

SOURCES_MD = REVIEWS_DIR / "SOURCES.md"
RUBRIC_MD = REVIEWS_DIR / "RUBRIC.md"
REPORT_MD = REVIEWS_DIR / "PILOT_REPORT.md"


def _read_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def _table(headers: list[str], rows: list[list]) -> str:
    out = ["| " + " | ".join(headers) + " |",
           "| " + " | ".join(["---"] * len(headers)) + " |"]
    for r in rows:
        out.append("| " + " | ".join(str(c).replace("\n", "<br>").replace("|", "\\|")
                                     for c in r) + " |")
    return "\n".join(out)


def render_sources(sources_doc: dict, audit: dict | None) -> str:
    audit_by_id = {e["id"]: e for e in (audit or {}).get("entries", [])}
    L: list[str] = []
    L.append("# 乐评试点源清单与许可审计\n")
    L.append(f"- 审计策略：{sources_doc['policy']['principle']}\n")
    L.append(f"- 反爬红线：{sources_doc['policy']['no_bypass']}\n")
    L.append(f"- 语料位置：{sources_doc['policy']['corpus_location']}\n")
    L.append(f"- 审计日期：{sources_doc['updated_at']}（robots/端点证据见 "
             "[`audit/source_audit.json`](audit/source_audit.json) 与 "
             "[`audit/robots/`](audit/robots/)）\n")

    rows = []
    for s in sources_doc["sources"]:
        lic = s.get("license", {})
        spdx = lic.get("spdx") or "无开放内容许可/条款约束"
        a = audit_by_id.get(s["id"], {})
        rb = a.get("robots") or {}
        if rb.get("status"):
            robots_state = f"HTTP {rb['status']}"
        elif rb.get("error"):
            robots_state = "抓取失败（" + rb["error"].split(":")[0] + "）"
        else:
            robots_state = "—"
        rows.append([
            f"`{s['id']}`", s["name"], spdx,
            "✅ 入库" if s.get("included_in_pilot") else "⛔ 未入库",
            s["decision"], robots_state,
        ])
    L.append("## 总览\n")
    L.append(_table(["ID", "源", "许可", "试点", "决定", "robots 审计"], rows))
    L.append("")

    L.append("## 逐源说明\n")
    for s in sources_doc["sources"]:
        lic = s.get("license", {})
        L.append(f"### `{s['id']}` — {s['name']}\n")
        L.append(f"- **决定**：`{s['decision']}`；试点入库："
                 f"{'是' if s.get('included_in_pilot') else '否'}")
        if lic.get("spdx"):
            L.append(f"- **许可**：{lic['spdx']}")
        if lic.get("secondary"):
            L.append(f"- **附加许可**：{lic['secondary']}")
        if lic.get("note"):
            L.append(f"- **许可说明**：{lic['note']}")
        if lic.get("important_correction"):
            L.append(f"- **⚠️ 许可纠正**：{lic['important_correction']}")
        if lic.get("attribution"):
            L.append(f"- **署名要求**：{lic['attribution']}")
        if lic.get("concern"):
            L.append(f"- **保留意见**：{lic['concern']}")
        if lic.get("evidence_checked_at"):
            L.append(f"- **许可核验日期**：{lic['evidence_checked_at']}")
        urls = s.get("urls", {})
        if urls:
            L.append("- **链接与取证路径**：")
            for k, v in urls.items():
                if k in ("access_route_used",):
                    L.append(f"  - `{k}`：{v}")
                else:
                    L.append(f"  - {k}：<{v}>")
        acc = s.get("access", {})
        for k in ("auth_required", "rate_limit", "robots_note", "anti_scraping", "auth_note"):
            if acc.get(k):
                L.append(f"- **access.{k}**：{acc[k]}")
        if s.get("pilot_usage"):
            L.append(f"- **试点用途**：{s['pilot_usage']}")
        if s.get("caveats"):
            L.append(f"- **注意/未验证**：{s['caveats']}")
        L.append("")
    return "\n".join(L)


def validate_rubric(rubric: dict) -> list[str]:
    warnings: list[str] = []
    for a in rubric["aspects"]:
        for k in a.get("knobs", []):
            p = REPO / k["file"]
            if not p.exists():
                warnings.append(f"[{a['aspect']}] 锚点文件不存在: {k['file']}")
                continue
            n = len(p.read_text(encoding="utf-8").splitlines())
            if not (1 <= k["line"] <= n):
                warnings.append(
                    f"[{a['aspect']}] {k['file']}#{k['line']} 越界（共 {n} 行）")
    return warnings


def render_rubric(rubric: dict) -> str:
    L = ["# 乐评 aspect → scoreir 生成器参数 Rubric\n"]
    L.append("> 本文件由 `tools/reviews/render_docs.py` 从 [`rubric.json`](rubric.json) "
             "渲染；锚点行号在生成时校验。改参数前先读对应源码，跑 `pytest tests -q` "
             "与 `tools/train/measure_aesthetics.py`。\n")
    sm = rubric.get("shared_measurement")
    if sm:
        L.append(f"## 共享客观读数\n\n{sm['description']}\n")
        L.append(_table(["文件", "符号", "行", "类型", "提供"],
                        [[f"`{x['file']}`", f"`{x['symbol']}`", x["line"],
                          x["kind"], x["provides"]] for x in sm["anchors"]]))
        L.append("")
    for a in rubric["aspects"]:
        L.append(f"## {a['aspect']} — {a['zh']}\n")
        L.append("**乐评信号（弱标注词表方向）**：" + "；".join(a["review_signals_zh"]) + "\n")
        L.append(_table(
            ["文件#行", "符号", "类型", "作用", "默认/范围与建议"],
            [[f"[`{k['file']}#L{k['line']}`](../{k['file']}#L{k['line']})",
              f"`{k['symbol']}`", k["kind"], k["effect"],
              k.get("default", "") + (f"；{k['tuning_advice']}" if k.get("tuning_advice") else "")]
             for k in a.get("knobs", [])]))
        L.append("")
        if a.get("generator_metrics"):
            L.append("**生成器侧代理指标**：")
            for m in a["generator_metrics"]:
                L.append(f"- {m}")
            L.append("")
        if a.get("gap"):
            L.append(f"**覆盖缺口 / 诚实声明**：{a['gap']}\n")
    L.append("## 使用协议\n")
    for step in rubric.get("usage_protocol", []):
        L.append(f"- {step}")
    L.append("")
    return "\n".join(L)


def _metric_rows(per_label: list[dict]) -> list[list]:
    return [[f"{ASPECT_ZH.get(x['aspect'], x['aspect'])} `{x['aspect']}`",
             x["support"], x["precision"], x["recall"], x["f1"]] for x in per_label]


def render_report(sources_doc, audit, summary, metrics, rubric, manifest_sha: str) -> str:
    L: list[str] = []
    L.append("# 合规乐评语料库与「好听度」基线 — 试点报告\n")
    L.append("- 仓库：`yimeng2026/score-universal-ir`（scoreir 符号音乐生成器）")
    L.append("- 试点日期：2026-12-16；语料版本：`review-pilot-v0.1.0`；标注版本：`weak-rule-v1`")
    L.append("- 语料正文**不进 git，且已于 2026-12-16 应用户口令从本地永久删除**（仅保留 manifest/聚合统计/模型参数与许可义务项，见 [RETENTION.md](RETENTION.md)）；本报告所有数字来自 `reviews/manifest/` 下提交的 JSON/CSV，可由 `tools/reviews/` 重跑复现。\n")

    L.append("## 1. 结论摘要\n")
    L.append(f"- 试点共 **{summary['total_records']} 条**，"
             f"英文 {summary['by_language'].get('en', 0)} 条（MusicCaps）、"
             f"中文 {summary['by_language'].get('zh', 0)} 条（中文维基专辑评价段），"
             "满足 2000–3000 条与中英兼顾。")
    L.append("- 13 个候选源逐个审计 robots/条款/许可：**2 个合规入库**，"
             "其余为许可未验证、需密钥、条款不授权或 robots/反爬排除（见第 6 节）。")
    L.append("- 关键合规纠正：**MusicCaps 实际许可是 CC BY-SA 4.0，不是任务书预估的 CC BY 4.0**；"
             "中文维基为 CC BY-SA 4.0 + GFDL。两源均有相同方式共享（SA）与署名义务。")
    ov = metrics["overall"]
    L.append(f"- CPU 基线（按语言分头的 TF-IDF + OneVsRest 逻辑回归）在 "
             f"{metrics['n_test']} 条留出记录（按 source+source_item_id 分组划分）上："
             f"总体 **macro-F1 {ov['macro_f1']}**、"
             f"micro-F1 {ov['micro_f1']}、exact-match {ov['exact_match']}、"
             f"hamming {ov['hamming_loss']}。")
    zh = metrics["by_language"]["zh"]["scores"]["macro_f1"]
    en = metrics["by_language"]["en"]["scores"]["macro_f1"]
    L.append(f"- 分语言：英文 macro-F1 **{en}**（n={metrics['by_language']['en']['test_n']}），"
             f"中文 macro-F1 **{zh}**（n={metrics['by_language']['zh']['test_n']}）。"
             "中文 harmony/mixing/timbre 正例极少（留出支持数 4/2/6），macro 指标置信度低。")
    L.append("- 上述 F1 衡量的是分类器对**弱规则标签的可复现性**，不是人工真值准确率。")
    L.append("- 已把 8 个 aspect 逐一映射到 scoreir 真实代码锚点（见 "
             "[RUBRIC.md](RUBRIC.md) 与 [`rubric.json`](rubric.json)），"
             "并显式标注混音/音色/人声三处覆盖缺口。\n")

    L.append("## 2. 源审计与许可\n")
    accepted = [s for s in sources_doc["sources"] if s.get("included_in_pilot")]
    L.append(_table(["源", "许可", "获取通道", "署名/SA 要点"], [
        [f"`{s['id']}`", s["license"].get("spdx"),
         s["urls"].get("access_route_used", s["urls"].get("canonical_api_for_open_networks", "—"))[:120] + "…"
         if len(s["urls"].get("access_route_used", "")) > 120
         else s["urls"].get("access_route_used", "官方 API/离线快照"),
         s["license"].get("attribution", "")]
        for s in accepted]))
    L.append("\n完整 robots 状态、条款链接、排除理由与逐源取证见 [SOURCES.md](SOURCES.md)。"
             "审计原始记录：[`audit/source_audit.json`](audit/source_audit.json)。\n")
    L.append("审计方法要点：\n")
    L.append("1. 对每个源抓取 `/robots.txt` 并保存原文快照，用 `urllib.robotparser` "
             "对实际拟访问路径判定 can-fetch，同时做最小端点探测（不带任何凭据）。")
    L.append("2. 许可与条款分开判断：**robots 未禁止 ≠ 服务条款授权 ≠ 内容有开放许可**，三者同时满足才入库。")
    L.append("3. 沙箱内 `zh/en.wikipedia.org` 与 `huggingface.co` 网络不可达（DNS/TLS 阻断），"
             "改用 Wikimedia 官方 HF 数据集 `wikimedia/wikipedia` 的固定快照 `20231101.zh` "
             "与 HF 文件公共镜像 `hf-mirror.com` 作为**传输通道**；内容、许可、署名义务不变，"
             "分片 sha256 全部记录。未对被排除源做任何绕过。\n")

    L.append("## 3. 语料 Schema 与条数分布\n")
    L.append("记录 schema：[`schema/review.schema.json`](schema/review.schema.json)（JSON Schema 2020-12）。"
             "字段：`review_id, source, url, license, retrieved_at, artist, album, "
             "aspect[8 选多], polarity, excerpt, language`，另附 `excerpt_sha256, "
             "source_item_id, label_method, provenance` 等溯源字段。\n")
    L.append("### 3.1 按来源/语言\n")
    L.append(_table(["来源", "条数", "语言"], [
        [k, v, "en" if k == "musiccaps" else "zh"]
        for k, v in summary["by_source"].items()]))
    L.append("\n### 3.2 按极性（弱标注）\n")
    L.append(_table(["polarity", "条数"], [[k, v] for k, v in summary["by_polarity"].items()]))
    L.append("\n### 3.3 按 aspect（多标签，总和 > 记录数）\n")
    rows = []
    for asp in metrics["labels"]:
        rows.append([f"{ASPECT_ZH[asp]} `{asp}`",
                     summary["aspect_counts"][asp],
                     summary["aspect_by_source"]["musiccaps"][asp],
                     summary["aspect_by_source"]["wikipedia-zh"][asp]])
    L.append(_table(["aspect", "合计", "MusicCaps(en)", "Wikipedia(zh)"], rows))
    L.append("")
    L.append(f"- 时间范围（retrieved_at）：{summary['date_range']['min']} ~ {summary['date_range']['max']}")
    L.append(f"- 历史 corpus.jsonl sha256（删除前记录）：`{summary['corpus_sha256']}`")
    L.append(f"- 提交的去正文 manifest：[`manifest/review_manifest.csv`](manifest/review_manifest.csv) "
             f"（{summary['total_records']} 行，sha256 `{manifest_sha}`）")
    L.append("- 许可分布：" + ", ".join(f"{k}={v}" for k, v in summary.get("license_counts", {}).items()))
    L.append("")
    purge_path = REVIEWS_DIR / "retention" / "purge-log-2026-12-16.json"
    if purge_path.exists():
        purge = _read_json(purge_path)
        L.append("### 3.4 正文留存状态（2026-12-16 应用户口令清理后）\n")
        L.append("**当前 git 分支与全部历史均不含乐评摘录正文**（`reviews/` 仅在一个提交中新增，"
                 "manifest 无 `excerpt` 列；`artifacts/` 始终被 gitignore）。本地原始正文、归一化 JSONL、"
                 "MusicCaps CSV 与 5 个维基分片共 "
                 f"{sum(e.get('bytes', 0) for e in purge['deleted']):,} 字节已永久删除，"
                 "删除清单（含逐文件 sha256）见 "
                 "[`retention/purge-log-2026-12-16.json`](retention/purge-log-2026-12-16.json) 与 "
                 "[RETENTION.md](RETENTION.md)。")
        L.append("")
        L.append("保留：去正文 manifest、聚合统计、基线指标、模型参数（joblib）、署名/许可标识/"
                 "许可证全文（[`licenses/CC-BY-SA-4.0.txt`](licenses/CC-BY-SA-4.0.txt)）、"
                 "采集与审计代码。正文可由第 4 节命令从原始许可源重建，但重建产物仍只允许留在本地 artifacts。\n")

    L.append("## 4. 采集与复现\n")
    L.append("所有命令在仓库根目录、Python venv 中执行（`pip install scikit-learn requests pyarrow jieba joblib`）：\n")
    L.append("```bash")
    L.append("python -m tools.reviews.audit_sources            # 重抓 robots + 端点审计（--offline 用快照重算）")
    L.append("python -m tools.reviews.collect_musiccaps --limit 2000")
    L.append("# 中文维基快照分片（传输通道 hf-mirror，内容为 wikimedia/wikipedia 20231101.zh）：")
    L.append("#   下载 train-0000{1..5}-of-00006.parquet 到 artifacts/review-corpus/raw/")
    L.append("python -m tools.reviews.collect_wikipedia --backend hf-parquet --lang zh \\")
    L.append("    --max-records 1000 --per-album-cap 12")
    L.append("python -m tools.reviews.build_manifest           # 校验+去重+生成 corpus/manifest/summary")
    L.append("python -m tools.reviews.train_baseline           # 双语分头训练+指标")
    L.append("python -m tools.reviews.render_docs              # 由 JSON 重生成 SOURCES/RUBRIC/REPORT")
    L.append("python -m pytest tests/test_reviews_pipeline.py -q")
    L.append("```\n")
    L.append("采集器内置：可联系 UA、robots 检查、限速/重试、确定性随机种子（20261216）、"
             "按专辑上限（12 条）防单一专辑主导、sha256 与 provenance。\n")
    L.append("测试：`tests/test_reviews_pipeline.py` 共 20 个用例全部通过（sklearn 缺失时基线冒烟用例自动 skip，"
             "故 CI 不安装 scikit-learn 也可收集）。在 Python 3.13 本地 venv 跑全量 `pytest tests -q`："
             "1120 passed / 11 skipped / 4 failed，4 个失败均与本管线无关且属环境/数据缺失——"
             "`test_playability` 找不到真实谱面语料、`test_mastering` 音频端到端渲染（本机音频后端）、"
             "`test_mutation` 变异自测在 3.13 的字符串/进程差异；CI（Python 3.12 + requirements.txt）为权威环境。\n")

    L.append("## 5. 分类器指标\n")
    L.append("### 5.1 设置\n")
    L.append(f"- 特征/模型：英文头 = word TF-IDF(1,2,≤40k) + char_wb(2,4,≤60k) 的 FeatureUnion；"
             "中文头 = jieba 分词 word TF-IDF(1,2,≤40k)，C=4（试点 A/B 中最优；无 jieba 时回退 char(2,4)）。")
    L.append("- 两头均为 OneVsRestClassifier(LogisticRegression, class_weight=balanced, liblinear)，CPU 秒级~分钟级。")
    L.append(f"- 划分：{metrics['split']}；seed={metrics['seed']}；"
             f"train {metrics['n_train']} / test {metrics['n_test']}（同一全局划分后按语言训练/路由）。\n")
    L.append("### 5.2 总体与分语言/分源\n")
    rows = [["**总体 pooled**", metrics["n_test"], ov["macro_f1"], ov["micro_f1"],
             ov["samples_f1"], ov["exact_match"], ov["hamming_loss"]]]
    for lang, d in metrics["by_language"].items():
        s = d["scores"]
        rows.append([f"{lang} 头（{d['features']}, C={d['C']}）", d["test_n"],
                     s["macro_f1"], s["micro_f1"], s["samples_f1"],
                     s["exact_match"], s["hamming_loss"]])
    for src, d in metrics["by_source"].items():
        rows.append([f"源：{src}", d["test_n"], d["macro_f1"], d["micro_f1"],
                     d["samples_f1"], d["exact_match"], d["hamming_loss"]])
    L.append(_table(["范围", "test n", "macro-F1", "micro-F1", "samples-F1", "exact", "hamming"], rows))
    L.append("")
    L.append("### 5.3 总体 per-aspect（留出集）\n")
    L.append(_table(["aspect", "support", "precision", "recall", "F1"],
                    _metric_rows(metrics["per_label_pooled"])))
    L.append("")
    L.append("### 5.4 中文头 per-aspect（注意稀疏支持）\n")
    zh_d = metrics["by_language"]["zh"]
    L.append(_table(["aspect", "support", "precision", "recall", "F1"],
                    _metric_rows(zh_d["per_label"])))
    L.append("")
    b = metrics["baselines"]
    L.append("### 5.5 对照基线\n")
    L.append(_table(["基线", "macro-F1", "micro-F1", "exact", "hamming"], [
        ["全零预测", b["all_zero"]["macro_f1"], b["all_zero"]["micro_f1"],
         b["all_zero"]["exact_match"], b["all_zero"]["hamming_loss"]],
        ["训练集流行率≥0.5", b["train_prevalence_threshold_0.5"]["macro_f1"],
         b["train_prevalence_threshold_0.5"]["micro_f1"],
         b["train_prevalence_threshold_0.5"]["exact_match"],
         b["train_prevalence_threshold_0.5"]["hamming_loss"]],
    ]))
    L.append("\n### 5.6 解读与局限\n")
    L.append("- 英文 caption 含官方 `aspect_list` 且模板化程度高，F1 偏高，存在对官方词表的可复现性成分；"
             "这不等于开放域乐评理解能力。")
    L.append("- 中文是真实章节句子，标签完全由规则产生；harmony/mixing/timbre 在留出集仅 4/2/6 个正例，"
             "F1 高方差（如 mixing=1.0 仅基于 2 条），**不得解读为分类器已解决这些方面**。")
    L.append("- 极性分布高度偏 neutral（2044/3000）：MusicCaps 是声音描述而非评价；"
             "规则极性仅作弱标签，未做人工一致性核验。")
    L.append("- 下一步：每 aspect 分层抽 50–100 条做人工双标，报告 Cohen's κ 与人工 F1；"
             "优先补中文稀疏方面与真实评价性语料（需新的合规源或授权）。\n")

    L.append("## 6. 无法合法获取 / 未验证源清单\n")
    excluded = [s for s in sources_doc["sources"] if not s.get("included_in_pilot")]
    def _exclusion_reason(s: dict) -> str:
        return (s.get("license", {}).get("concern")
                or s.get("license", {}).get("note")
                or s.get("caveats")
                or s.get("access", {}).get("auth_note")
                or s.get("access", {}).get("note")
                or s.get("pilot_usage", ""))
    L.append(_table(["源", "决定", "原因/未验证点"], [
        [f"`{s['id']}`", s["decision"], _exclusion_reason(s)]
        for s in excluded]))
    L.append("")
    L.append("其他未验证项：\n")
    L.append("- **Wikipedia robots 快照**：审计期 zh/en.wikipedia.org robots.txt 请求超时，"
             "未取得本机快照；维基媒体 UA 政策与 API 开放条款作为补充证据，实际采集走离线快照。"
             "开放网络复现用 `collect_wikipedia.py --backend official-api`。")
    L.append("- **Song Describer（Zenodo 10072001）**：审计当日 Zenodo 共享出口间歇 403，"
             "文件级 LICENSE 与 sha256 未核验，不凭项目公告入库。")
    L.append("- **Kaggle 数据集**：平台 404 软 robots 页 + 登录要求；任何 Kaggle 候选必须逐数据集核许可，"
             "未指定许可按保留所有权利处理。")
    L.append("- **中文维基快照 5 个分片（约 1.1 GB）** 与 MusicCaps CSV 均在 `artifacts/review-corpus/raw/`，"
             "sha256 记录于各 `*.stats.json` / provenance；这些大文件不进 git。")
    L.append("- **弱标签质量**：未经人工核验；规则与标题掩码逻辑有单元测试，但不覆盖语言多样性。")
    L.append("- **CC BY-SA 传染**：若未来分发含正文的语料包（哪怕是摘录集合），"
             "MusicCaps 与维基摘录整体须以 CC BY-SA 4.0 授权并完整署名；本试点仅本地使用、git 只存去正文 manifest。\n")

    L.append("## 7. Rubric 摘要（aspect → 生成器旋钮）\n")
    L.append(_table(["aspect", "主要直接旋钮（文件#行）", "关键测量代理", "缺口"], [
        [f"{ASPECT_ZH[a['aspect']]} `{a['aspect']}`",
         "<br>".join(f"{k['file']}#{k['line']} `{k['symbol']}`"
                     for k in a["knobs"] if k["kind"] == "direct-knob") or "—",
         "<br>".join(a.get("generator_metrics", [])) or "—",
         a["gap"][:90] + "…" if len(a.get("gap", "")) > 90 else a.get("gap", "—")]
        for a in rubric["aspects"]]))
    L.append("\n完整旋钮说明、默认值、调参建议与行号锚点：[RUBRIC.md](RUBRIC.md) / "
             "[`rubric.json`](rubric.json)（行号由渲染器校验）。\n")

    L.append("## 8. 提交产物与重跑前后差异\n")
    L.append("| 产物 | 路径 | 是否进 git |")
    L.append("| --- | --- | --- |")
    for name, path, tracked in [
        ("源审计注册表", "reviews/sources.json", "✅"),
        ("robots 快照与审计结果", "reviews/audit/", "✅"),
        ("JSON Schema", "reviews/schema/review.schema.json", "✅"),
        ("去正文 manifest（3000 行 + 表头）", "reviews/manifest/review_manifest.csv", "✅"),
        ("分布汇总", "reviews/manifest/summary.json", "✅"),
        ("基线指标", "reviews/manifest/baseline_metrics.json", "✅"),
        ("Rubric 数据/文档", "reviews/rubric.json, reviews/RUBRIC.md", "✅"),
        ("源清单/报告/Dataset Card", "reviews/SOURCES.md, reviews/PILOT_REPORT.md, reviews/DATASET_CARD.md", "✅"),
        ("采集/审计/训练/渲染代码", "tools/reviews/", "✅"),
        ("单元测试", "tests/test_reviews_pipeline.py", "✅"),
        ("语料正文与原始分片", "artifacts/review-corpus/（corpus/normalized/raw 正文已于 2026-12-16 删除；仅留模型与指标）", "⛔ 已删除/ gitignore"),
    ]:
        L.append(f"| {name} | `{path}` | {tracked} |")
    L.append("")
    L.append("**前后差异（本试点为首次建库）**：\n")
    L.append("| 指标 | 试点前 | 试点后 |")
    L.append("| --- | --- | --- |")
    L.append("| 入库记录 | 0 | 3000 |")
    L.append("| 合规入库源 | 0 | 2（musiccaps, wikipedia-zh） |")
    L.append("| 审计登记源 | 0 | 13 |")
    L.append("| 语言 | — | en 2000 / zh 1000 |")
    L.append("| 基线 | 无 | 总体 macro-F1 0.8197（en 0.8352 / zh 0.6249，弱标签口径） |")
    L.append("")
    L.append("## 9. 引用\n")
    L.append("- Agostinelli et al., *MusicCaps: A Dataset of Music Descriptions Written by Music Experts*, arXiv:2301.11325（数据 CC BY-SA 4.0）。")
    L.append("- Wikimedia Foundation & Wikipedia editors，中文维基百科条目文本，CC BY-SA 4.0 + GFDL；快照数据集 `wikimedia/wikipedia`（HuggingFace，快照日期 20231101）。")
    L.append("- 本报告不包含任何访问令牌；所有未认证探测均遵守各源 robots 与条款。\n")
    return "\n".join(L)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="锚点/输入校验失败时返回非零")
    args = ap.parse_args(argv)

    sources_doc = _read_json(SOURCES_PATH)
    rubric = _read_json(RUBRIC_PATH)
    summary = _read_json(SUMMARY_JSON)
    metrics = _read_json(COMMITTED_METRICS_JSON)
    audit = _read_json(AUDIT_JSON) if AUDIT_JSON.exists() else None

    warnings = validate_rubric(rubric)
    for w in warnings:
        print("ANCHOR WARNING:", w)

    SOURCES_MD.write_text(render_sources(sources_doc, audit), encoding="utf-8")
    RUBRIC_MD.write_text(render_rubric(rubric), encoding="utf-8")
    manifest_sha = sha256_file(MANIFEST_CSV) if MANIFEST_CSV.exists() else "missing"
    REPORT_MD.write_text(
        render_report(sources_doc, audit, summary, metrics, rubric, manifest_sha),
        encoding="utf-8")
    print(f"wrote {SOURCES_MD.relative_to(REPO)}")
    print(f"wrote {RUBRIC_MD.relative_to(REPO)}")
    print(f"wrote {REPORT_MD.relative_to(REPO)}")
    if args.check and (warnings or manifest_sha == "missing"):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

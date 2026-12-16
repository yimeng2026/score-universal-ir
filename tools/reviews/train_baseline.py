#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CPU 基线：按语言分头的 TF-IDF + OneVsRest 逻辑回归（aspect 多标签）。

为什么按语言分头
----------------
中英特征空间几乎不相交，混合单模型会让高样本量的英文头主导，中文标签退化为
低召回。试点实测（同一 GroupShuffleSplit seed）：

- 混合 word+char 单模型，中文留出 macro-F1 ≈ 0.23；
- 中文单独训练：char(2,4) ≈ 0.46，jieba-word(1,2) C=1 ≈ 0.51，C=4 ≈ 0.52。

因此本脚本为 en / zh 各训一个头，预测时按 language 路由；指标同时报告
总体（pooled）、分语言与分来源，避免一个总 macro-F1 掩盖中文弱点。

标签来源是 tools/reviews/labels.py 的弱规则，指标含义是「分类器对弱标签的
可复现性」，不是人工真值准确率。

用法：
  python -m tools.reviews.train_baseline \
      --input artifacts/review-corpus/corpus.jsonl \
      --metrics-out reviews/manifest/baseline_metrics.json \
      --model-out artifacts/review-corpus/models/baseline_tfidf_logreg.joblib
"""
from __future__ import annotations

import argparse

from tools.reviews.common import (
    ASPECTS, CORPUS_JSONL, COMMITTED_MANIFEST_DIR, MODEL_DIR, METRICS_DIR,
    load_jsonl, write_json, ensure_dirs,
)

SEED = 20261216

try:
    import numpy as np
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.multiclass import OneVsRestClassifier
    from sklearn.metrics import (
        f1_score, precision_score, recall_score, hamming_loss,
        accuracy_score,
    )
    from sklearn.model_selection import GroupShuffleSplit
    from sklearn.pipeline import FeatureUnion
    import joblib
    SKLEARN_AVAILABLE = True
except ImportError:  # pragma: no cover
    SKLEARN_AVAILABLE = False


def zh_tokenize(text: str) -> list[str]:
    import jieba
    return [t for t in jieba.lcut(text) if t.strip()]


def build_head(lang: str):
    """返回 (vectorizer, C)。中文优先 jieba 词特征（试点最优），缺 jieba 退 char。"""
    if lang == "zh":
        try:
            import jieba  # noqa: F401
            vec = TfidfVectorizer(
                tokenizer=zh_tokenize, token_pattern=None,
                ngram_range=(1, 2), min_df=2, max_features=40000,
                sublinear_tf=True)
            return vec, 4.0, "jieba-word(1,2)"
        except ImportError:
            vec = TfidfVectorizer(
                analyzer="char", ngram_range=(2, 4), min_df=3,
                max_features=60000, sublinear_tf=True)
            return vec, 1.0, "char(2,4)-fallback(no-jieba)"
    word = TfidfVectorizer(
        analyzer="word", ngram_range=(1, 2), min_df=2,
        max_features=40000, sublinear_tf=True)
    char = TfidfVectorizer(
        analyzer="char_wb", ngram_range=(2, 4), min_df=3,
        max_features=60000, sublinear_tf=True)
    return FeatureUnion([("word", word), ("char", char)]), 1.0, "word(1,2)+char_wb(2,4)"


def scores(y_true, y_pred) -> dict:
    return {
        "macro_f1": round(float(f1_score(y_true, y_pred, average="macro",
                                         zero_division=0)), 4),
        "micro_f1": round(float(f1_score(y_true, y_pred, average="micro",
                                         zero_division=0)), 4),
        "samples_f1": round(float(f1_score(y_true, y_pred, average="samples",
                                           zero_division=0)), 4),
        "exact_match": round(float(accuracy_score(y_true, y_pred)), 4),
        "hamming_loss": round(float(hamming_loss(y_true, y_pred)), 4),
    }


def per_label(y_true, y_pred) -> list[dict]:
    out = []
    for j, asp in enumerate(ASPECTS):
        out.append({
            "aspect": asp,
            "support": int(y_true[:, j].sum()),
            "precision": round(float(precision_score(
                y_true[:, j], y_pred[:, j], zero_division=0)), 4),
            "recall": round(float(recall_score(
                y_true[:, j], y_pred[:, j], zero_division=0)), 4),
            "f1": round(float(f1_score(
                y_true[:, j], y_pred[:, j], zero_division=0)), 4),
        })
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", type=str, default=str(CORPUS_JSONL))
    ap.add_argument("--metrics-out", type=str,
                    default=str(COMMITTED_MANIFEST_DIR / "baseline_metrics.json"))
    ap.add_argument("--model-out", type=str,
                    default=str(MODEL_DIR / "baseline_tfidf_logreg.joblib"))
    ap.add_argument("--test-size", type=float, default=0.2)
    args = ap.parse_args(argv)
    ensure_dirs()

    if not SKLEARN_AVAILABLE:
        raise SystemExit("需要 scikit-learn（评审环境：pip install scikit-learn joblib jieba）")

    records = load_jsonl(args.input)
    texts = [r["excerpt"] for r in records]
    y = np.array([[1 if a in r["aspect"] else 0 for a in ASPECTS]
                  for r in records], dtype=int)
    groups = np.array([
        f'{r["source"]}:{r.get("source_item_id") or r["review_id"]}'
        for r in records])
    langs = np.array([r["language"] for r in records])
    sources = np.array([r["source"] for r in records])

    # 单一全局分组划分，保证分语言/分来源数字与总体来自同一留出集
    gss = GroupShuffleSplit(n_splits=1, test_size=args.test_size,
                            random_state=SEED)
    tr_idx, te_idx = next(gss.split(texts, y, groups))

    heads: dict[str, object] = {}
    head_info: dict[str, dict] = {}
    pred_te = np.zeros((len(te_idx), len(ASPECTS)), dtype=int)

    for lang in sorted(set(langs[tr_idx])):
        tr_lang = tr_idx[langs[tr_idx] == lang]
        te_lang_mask = langs[te_idx] == lang
        te_lang = te_idx[te_lang_mask]
        if len(tr_lang) == 0 or len(te_lang) == 0:
            continue
        vec, C, feature_desc = build_head(lang)
        clf = OneVsRestClassifier(LogisticRegression(
            C=C, class_weight="balanced", solver="liblinear", max_iter=2000))
        from sklearn.pipeline import Pipeline
        pipe = Pipeline([("feat", vec), ("clf", clf)])
        pipe.fit([texts[i] for i in tr_lang], y[tr_lang])
        pred = pipe.predict([texts[i] for i in te_lang])
        pred_te[te_lang_mask] = pred
        heads[lang] = pipe
        head_info[lang] = {
            "features": feature_desc, "C": C,
            "train_n": int(len(tr_lang)), "test_n": int(len(te_lang)),
            "test_positive_rate": {
                a: round(float(y[te_lang, j].mean()), 4)
                for j, a in enumerate(ASPECTS)},
            "scores": scores(y[te_lang], pred),
            "per_label": per_label(y[te_lang], pred),
        }
        print(f"[{lang}] train={len(tr_lang)} test={len(te_lang)} "
              f"macro_f1={head_info[lang]['scores']['macro_f1']} "
              f"({feature_desc}, C={C})", flush=True)

    y_te = y[te_idx]
    overall = scores(y_te, pred_te)

    # 分来源（来源与语言高度共线，主要用于发现 wiki 内部问题）
    by_source: dict[str, dict] = {}
    for src in sorted(set(sources[te_idx])):
        m = sources[te_idx] == src
        by_source[src] = {"test_n": int(m.sum()),
                          **scores(y_te[m], pred_te[m])}

    # 对照基线
    zero_pred = np.zeros_like(y_te)
    prev = y[tr_idx].mean(axis=0)
    prev_pred = (np.tile(prev, (len(te_idx), 1)) >= 0.5).astype(int)
    baselines = {
        "all_zero": scores(y_te, zero_pred),
        "train_prevalence_threshold_0.5": scores(y_te, prev_pred),
        "train_positive_rates": {a: round(float(prev[j]), 4)
                                 for j, a in enumerate(ASPECTS)},
    }

    metrics = {
        "model": "per-language TF-IDF + OneVsRest logistic regression (CPU)",
        "seed": SEED,
        "split": "GroupShuffleSplit(test_size=0.2); group=source+source_item_id",
        "labels": list(ASPECTS),
        "label_truth_note": "labels are weak rule annotations, not human gold",
        "n_total": len(records),
        "n_train": int(len(tr_idx)),
        "n_test": int(len(te_idx)),
        "overall": overall,
        "by_language": head_info,
        "by_source": by_source,
        "per_label_pooled": per_label(y_te, pred_te),
        "baselines": baselines,
        "interpretation": (
            "macro_f1 measures reproducibility of weak labels on held-out "
            "groups; it is NOT human-validated accuracy. zh rare aspects "
            "(harmony/mixing/timbre) have very low support and need human review."),
    }
    write_json(args.metrics_out, metrics)
    METRICS_DIR.mkdir(parents=True, exist_ok=True)
    write_json(METRICS_DIR / "baseline_metrics.json", metrics)

    if args.model_out:
        from pathlib import Path
        Path(args.model_out).parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(heads, args.model_out)

    print(f"overall macro_f1={overall['macro_f1']} micro_f1={overall['micro_f1']} "
          f"exact={overall['exact_match']} hamming={overall['hamming_loss']}")
    print(f"-> {args.metrics_out}")
    print(f"-> {METRICS_DIR / 'baseline_metrics.json'}")
    if args.model_out:
        print(f"-> {args.model_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

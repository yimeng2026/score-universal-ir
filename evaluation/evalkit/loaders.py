# -*- coding: utf-8 -*-
"""评分 CSV / 成对比较 CSV 加载与校验（标准库 csv，零外部依赖）。"""
from __future__ import annotations

import csv
import json
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parents[1]
DIMENSIONS_PATH = EVAL_DIR / "dimensions.json"

RATING_FIELDS = ["rater_id", "clip_id", "dimension", "score",
                 "started_at", "finished_at", "note"]
PAIR_FIELDS = ["rater_id", "trial_no", "trial_type", "clip_a", "clip_b",
               "choice", "confidence", "response_seconds", "note"]


def load_dimensions() -> dict:
    return json.loads(DIMENSIONS_PATH.read_text(encoding="utf-8"))


def dimension_ids() -> list[str]:
    return [d["id"] for d in load_dimensions()["dimensions"]]


def load_ratings_csv(path: str | Path) -> tuple[list[dict], list[str]]:
    """返回 (records, errors)。空 score → None；结构/枚举错误进 errors。"""
    path = Path(path)
    errors: list[str] = []
    records: list[dict] = []
    valid_dims = set(dimension_ids())
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = [c for c in ("rater_id", "clip_id", "dimension", "score")
                   if c not in (reader.fieldnames or [])]
        if missing:
            return [], [f"{path}: 缺少必需列 {missing}；需要 {RATING_FIELDS}"]
        for lineno, row in enumerate(reader, start=2):
            rid = (row.get("rater_id") or "").strip()
            clip = (row.get("clip_id") or "").strip()
            dim = (row.get("dimension") or "").strip()
            raw_score = (row.get("score") or "").strip()
            if not rid and not clip and not dim and not raw_score:
                continue  # 允许尾部空行
            if not rid:
                errors.append(f"第 {lineno} 行：rater_id 为空")
            if not clip:
                errors.append(f"第 {lineno} 行：clip_id 为空")
            if dim not in valid_dims:
                errors.append(f"第 {lineno} 行：dimension={dim!r} 不在 8 个维度内")
            score = None
            if raw_score != "":
                try:
                    score = int(raw_score)
                except ValueError:
                    errors.append(f"第 {lineno} 行：score={raw_score!r} 不是 1-5 整数或空")
                else:
                    if not 1 <= score <= 5:
                        errors.append(f"第 {lineno} 行：score={score} 超出 1-5")
            records.append({
                "rater_id": rid, "clip_id": clip, "dimension": dim,
                "score": score,
                "started_at": (row.get("started_at") or "").strip() or None,
                "finished_at": (row.get("finished_at") or "").strip() or None,
                "note": (row.get("note") or "").strip() or None,
                "_lineno": lineno,
            })
    return records, errors


def load_pairs_csv(path: str | Path) -> tuple[list[dict], list[str]]:
    path = Path(path)
    errors: list[str] = []
    rows: list[dict] = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if "choice" not in (reader.fieldnames or []) or "clip_a" not in (reader.fieldnames or []):
            return [], [f"{path}: 成对比较表需要 clip_a,clip_b,choice 列"]
        for lineno, row in enumerate(reader, start=2):
            a = (row.get("clip_a") or "").strip()
            b = (row.get("clip_b") or "").strip()
            choice = (row.get("choice") or "").strip()
            if not a and not b and not choice:
                continue
            ttype = (row.get("trial_type") or "pairwise_preference").strip()
            allowed = {"A", "B", "tie"} if ttype != "abx" else {"X", "Y"}
            if choice == "":
                continue  # 未填写试验，跳过
            if not a or not b:
                errors.append(f"第 {lineno} 行：clip_a/clip_b 不完整")
            if choice not in allowed:
                errors.append(f"第 {lineno} 行：{ttype} 的 choice={choice!r} 非法（{sorted(allowed)}）")
            rows.append({
                "rater_id": (row.get("rater_id") or "").strip(),
                "trial_no": (row.get("trial_no") or "").strip(),
                "trial_type": ttype, "a": a, "b": b, "choice": choice,
            })
    return rows, errors

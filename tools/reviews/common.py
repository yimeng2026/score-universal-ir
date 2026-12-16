# -*- coding: utf-8 -*-
"""路径、HTTP 会话、哈希与源注册表等公共工具。

零第三方依赖（requests 仅在真正发网络请求的采集/审计函数内惰性导入），
保证单元测试与 CI 在没有 sklearn/requests 的环境也能导入本包的纯函数。
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Iterable

REPO = Path(__file__).resolve().parents[2]
REVIEWS_DIR = REPO / "reviews"
SCHEMA_PATH = REVIEWS_DIR / "schema" / "review.schema.json"
SOURCES_PATH = REVIEWS_DIR / "sources.json"
RUBRIC_PATH = REVIEWS_DIR / "rubric.json"
AUDIT_DIR = REVIEWS_DIR / "audit"
ROBOTS_SNAPSHOT_DIR = AUDIT_DIR / "robots"
COMMITTED_MANIFEST_DIR = REVIEWS_DIR / "manifest"

# 语料正文与可再生中间产物全部在 artifacts/ 下；该目录已在 .gitignore。
CORPUS_DIR = REPO / "artifacts" / "review-corpus"
RAW_DIR = CORPUS_DIR / "raw"
NORMALIZED_DIR = CORPUS_DIR / "normalized"
METRICS_DIR = CORPUS_DIR / "metrics"
MODEL_DIR = CORPUS_DIR / "models"
CORPUS_JSONL = CORPUS_DIR / "corpus.jsonl"
MANIFEST_CSV = COMMITTED_MANIFEST_DIR / "review_manifest.csv"
SUMMARY_JSON = COMMITTED_MANIFEST_DIR / "summary.json"
COMMITTED_METRICS_JSON = COMMITTED_MANIFEST_DIR / "baseline_metrics.json"
AUDIT_JSON = AUDIT_DIR / "source_audit.json"

USER_AGENT = (
    "ScoreUniversalIR-Pilot/0.1 "
    "(+https://github.com/yimeng2026/score-universal-ir; "
    "non-commercial research pilot; contact via repository issues)"
)

ASPECTS: tuple[str, ...] = (
    "melody", "harmony", "rhythm", "orchestration",
    "mixing", "timbre", "emotion", "vocals",
)
ASPECT_ZH: dict[str, str] = {
    "melody": "旋律",
    "harmony": "和声",
    "rhythm": "节奏",
    "orchestration": "配器",
    "mixing": "混音",
    "timbre": "音色",
    "emotion": "情绪反应",
    "vocals": "人声",
}
POLARITIES: tuple[str, ...] = ("positive", "negative", "neutral", "mixed")
LANGUAGES: tuple[str, ...] = ("zh", "en")
SOURCES: tuple[str, ...] = ("musiccaps", "wikipedia-zh", "wikipedia-en", "song-describer")

COLLECTOR_VERSION = "review-pilot-v0.1.0"
LABEL_VERSION = "weak-rule-v1"


def ensure_dirs() -> None:
    for d in (RAW_DIR, NORMALIZED_DIR, METRICS_DIR, MODEL_DIR,
              COMMITTED_MANIFEST_DIR, ROBOTS_SNAPSHOT_DIR):
        d.mkdir(parents=True, exist_ok=True)


def now_iso() -> str:
    """UTC 秒级 ISO8601，满足 schema pattern。"""
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_file(path: Path | str, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def review_id(source: str, *parts: Any) -> str:
    raw = "|".join(str(p) for p in parts)
    return f"{source}-{sha256_text(raw)[:16]}"


def load_sources() -> dict[str, Any]:
    return json.loads(SOURCES_PATH.read_text(encoding="utf-8"))


def source_index() -> dict[str, dict[str, Any]]:
    return {s["id"]: s for s in load_sources()["sources"]}


def load_jsonl(path: Path | str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    p = Path(path)
    if not p.exists():
        return rows
    with p.open(encoding="utf-8") as f:
        for ln, line in enumerate(f, 1):
            line = line.strip()
            if line:
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as e:
                    raise ValueError(f"{p}:{ln} 不是合法 JSON: {e}") from e
    return rows


def write_jsonl(path: Path | str, rows: Iterable[dict[str, Any]]) -> int:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with p.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
            n += 1
    return n


def write_json(path: Path | str, obj: Any) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
                 encoding="utf-8")


def make_session(timeout: float = 25.0):
    """带统一 UA 与礼貌重试的 requests.Session（惰性导入 requests）。"""
    import requests
    from requests.adapters import HTTPAdapter
    try:
        from urllib3.util.retry import Retry
    except Exception:  # pragma: no cover - 极老环境
        Retry = None  # type: ignore

    s = requests.Session()
    s.headers.update({"User-Agent": USER_AGENT, "Accept": "*/*"})
    if Retry is not None:
        retry = Retry(
            total=2, connect=2, read=2, backoff_factor=1.5,
            status_forcelist=(429, 500, 502, 503, 504),
            allowed_methods=frozenset(["GET", "HEAD"]),
            respect_retry_after_header=True,
        )
        adapter = HTTPAdapter(max_retries=retry)
        s.mount("https://", adapter)
        s.mount("http://", adapter)
    s.request_timeout = timeout  # type: ignore[attr-defined]
    return s


def http_get(url: str, *, session=None, timeout: float = 30.0,
             stream: bool = False, polite: float = 1.0):
    """GET 一个 URL；polite>0 时在请求前 sleep（调用方循环采集用）。"""
    import requests
    if polite > 0:
        time.sleep(polite)
    own = session is None
    s = session or make_session(timeout)
    try:
        return s.get(url, timeout=timeout, stream=stream)
    finally:
        if own and not stream:
            s.close()


def require_venv_hint(module: str) -> None:
    """缺少可选依赖时给出可执行的安装提示，而不是裸 ModuleNotFoundError。"""
    try:
        __import__(module)
    except ImportError:
        venv_py = REPO / ".venv" / "bin" / "python"
        py = str(venv_py) if venv_py.exists() else sys.executable
        raise SystemExit(
            f"本步骤需要 {module}。请先安装：\n"
            f"  {py} -m pip install scikit-learn pyarrow requests\n"
            f"或使用仓库虚拟环境运行。"
        )

"""批量导入管线：图片 / MusicXML → 字面谱文本 → 三重门禁 → 入库。

门禁是本项目的核心习惯：**只有能原样往返、且乐理上站得住的谱才进语料库**。
识别错误的谱不会污染训练集，而是进 quarantine/ 等人看。
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from .. import engine
from . import musicxml
from .backends import OMRBackend, get_backend

_SUFFIXES = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".pdf",
             ".musicxml", ".xml", ".mxl")


@dataclass
class IngestResult:
    source: str
    ok: bool
    system: str = ""
    title: str = ""
    measures: int = 0
    nodes: int = 0
    dest: str | None = None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    text: str = ""


def _safe_stem(name: str) -> str:
    stem = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff_-]+", "-", name).strip("-")
    return stem.lower() or "score"


def _unique(path: Path) -> Path:
    if not path.exists():
        return path
    for i in range(2, 100):
        cand = path.with_name(f"{path.stem}-{i}{path.suffix}")
        if not cand.exists():
            return cand
    return path


def transcribe_one(path: Path, backend: OMRBackend, work_dir: Path) -> Path:
    """把任意输入变成 MusicXML 路径。"""
    if path.suffix.lower() in (".musicxml", ".xml", ".mxl"):
        return path
    return backend.transcribe(path, work_dir / path.stem)


def ingest(
    inputs: list[Path],
    root: Path,
    registry: engine.RuleRegistry,
    backend: OMRBackend | None = None,
    system: str | None = None,
    write: bool = True,
    max_measures: int | None = 200,
) -> dict:
    """跑完整管线，返回报告。write=False 时只体检不落盘。"""
    backend = backend or get_backend("file")
    scores_dir = root / "corpus" / "scores"
    quarantine_dir = root / "corpus" / "quarantine"
    work_dir = root / "artifacts" / "omr"
    if write:
        quarantine_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    results: list[IngestResult] = []
    for src in inputs:
        item = IngestResult(source=str(src), ok=False)
        try:
            xml_path = transcribe_one(src, backend, work_dir)
            text, doc = musicxml.convert(xml_path, system=system)
            item.text = text
            item.title = doc.title
            item.measures = max((len(p.measures) for p in doc.parts), default=0)
            sysname = system or ("piano" if not doc.is_single_voice else "cmn")
            item.system = sysname

            if sysname not in registry.rules:
                item.errors.append(f"谱式 {sysname} 未注册")
                results.append(item)
                continue
            if max_measures and item.measures > max_measures:
                item.warnings.append(f"共 {item.measures} 小节，超过单页预期，可能识别串行")

            # 门禁 1：能否编译
            bundle = engine.compile_score(text, sysname, registry, title=doc.title)
            item.nodes = len(bundle.nodes)

            # 门禁 2：结构化往返必须逐字相等，且不允许字面保底
            rep = engine.roundtrip(text, sysname, registry)
            if not rep.get("ok"):
                item.errors.append(f"往返失败：{rep.get('mismatches') or rep}")
            fallback = rep.get("fallbackNodes") or 0
            if fallback:
                item.errors.append(f"{fallback} 个符号落入字面保底层，结构不完整")

            # 门禁 3：乐理上站得住。外部谱一律严格——小节超拍几乎必是识别错
            ver = engine.validate(bundle, registry, theory=True, strict_bars=True)
            item.errors.extend(ver["errors"])
            item.warnings.extend(ver["warnings"])

            item.ok = not item.errors
            if write:
                if item.ok:
                    target = _unique(scores_dir / sysname / f"{_safe_stem(src.stem)}.txt")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(text, encoding="utf-8")
                    item.dest = str(target.relative_to(root))
                else:
                    target = _unique(quarantine_dir / f"{_safe_stem(src.stem)}.txt")
                    target.write_text(text, encoding="utf-8")
                    item.dest = str(target.relative_to(root))
        except Exception as exc:  # 单个文件失败不影响整批
            item.errors.append(f"{type(exc).__name__}: {exc}")
        results.append(item)

    passed = sum(1 for r in results if r.ok)
    return {
        "backend": backend.name,
        "total": len(results),
        "passed": passed,
        "rejected": len(results) - passed,
        "items": [asdict(r) for r in results],
    }


def write_report(report: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")


def collect(paths: list[str], recursive: bool = True) -> list[Path]:
    """展开目录与通配，只留支持的扩展名。"""
    out: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            it = p.rglob("*") if recursive else p.glob("*")
            out.extend(sorted(x for x in it if x.suffix.lower() in _SUFFIXES))
        elif p.exists():
            out.append(p)
    seen: set[Path] = set()
    uniq: list[Path] = []
    for p in out:
        if p.resolve() not in seen:
            seen.add(p.resolve())
            uniq.append(p)
    return uniq

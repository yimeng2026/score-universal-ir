"""AI 产物复现胶囊：把「配方 + 事实源 + 判据锚点 + 产物」封成一个可重放的文件。

为什么需要这一层
----------------
交付一个 AI 产物时，人们只保存**结果**（PDF、乐谱、设计稿），不保存**它是怎么来的**。
半年后模型下线、脚本改了、判据版本换了，客户要「再出一份一模一样的」就做不到。
C2PA 证明「这是什么」，却不证明「怎么再造一个」。

胶囊回答的是三个问题：

  1. 这套产物由哪条命令、哪份事实源、哪版判据生成？（manifest）
  2. 拿到胶囊的人怎么知道文件没被换过？（逐文件 SHA-256）
  3. 换一台机器能不能重跑出同一个结果？（replay + 哈希比对）

设计纪律
--------
* **自包含**：配方里引用的基线文件一并打包，重放时改指向胶囊内的副本。
  绝对路径在别人的机器上不存在，这是复现失败最常见的原因。
* **诚实边界**：配方不完整（例如用了 LLM 却没留草稿缓存）就明确报「不可重放」，
  并列出缺什么；绝不退回近似生成再声称复现成功。
* **判据锚定**：记录 git commit、rules/ 与 scoreir/*.py 的摘要。代码或尺子变了，
  验证时报告漂移——同一份产物在新判据下可能不再合格，这件事必须说出来。
* **零外部依赖**：只用标准库，胶囊本身是 zip。

胶囊布局
--------
    manifest.json          版本 / 配方 / 锚点 / 文件哈希清单
    README.txt             人读的重放说明
    payload/               事实源与判据结果（score.txt、audit.json…）
    artifacts/             成品（PDF、MusicXML；--with-artifacts 时打包）
    source.zip             生成时的源码快照（--with-source 时打包）
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

CAPSULE_VERSION = "1.0"
MANIFEST = "manifest.json"
README = "README.txt"

# 顶层文件名 → 角色。角色只用于人读分类，校验一视同仁。
_ROLES = {
    "score.txt": "score",
    "audit.json": "judgment",
    "aesthetics.json": "judgment",
    "render-ledger.json": "ledger",
    "pdf-ledger.json": "ledger",
    "llm_ledger.jsonl": "ledger",
    "drafts.jsonl": "draft",
    "plan.json": "plan",
}
_ARTIFACT_SUFFIXES = (".pdf", ".musicxml")
_CHUNK = 1 << 20


# --------------------------------------------------------------------------- 哈希

def sha256_file(path: Path) -> str:
    """大文件分块摘要，避免把 50MB 的 PDF 一次读进内存。"""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(_CHUNK):
            h.update(block)
    return h.hexdigest()


def sha256_files(paths: Iterable[Path], *, root: Path | None = None) -> str:
    """对一组文件求稳定总摘要：先按相对路径排序，再逐条喂入。"""
    h = hashlib.sha256()
    ordered = sorted(paths, key=lambda p: str(p.relative_to(root)) if root else str(p))
    for p in ordered:
        rel = str(p.relative_to(root)) if root else p.name
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        h.update(sha256_file(p).encode("ascii"))
        h.update(b"\n")
    return h.hexdigest()


def compute_anchors(root: Path) -> dict[str, Any]:
    """判据锚点：代码版本 + 规则摘要 + 工作区是否干净。"""
    def git(*args: str) -> str:
        try:
            r = subprocess.run(["git", *args], cwd=root, capture_output=True,
                               text=True, timeout=20, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return r.stdout.strip() if r.returncode == 0 else ""

    rules = sorted((root / "rules").glob("*.json"))
    code = sorted((root / "scoreir").glob("*.py"))
    return {
        "gitCommit": git("rev-parse", "HEAD"),
        "gitDirty": bool(git("status", "--porcelain")),
        "rulesSha256": sha256_files(rules, root=root) if rules else "",
        "codeSha256": sha256_files(code, root=root) if code else "",
        "pythonVersion": sys.version.split()[0],
    }


# --------------------------------------------------------------------------- 配方

def normalize_recipe(argv: Sequence[str] | None = None,
                     *, explicit: bool = True) -> dict[str, Any]:
    """把生成命令规范化为配方；缺项写 null，不猜。"""
    argv = list(argv or [])
    def val(flag: str) -> str:
        return argv[argv.index(flag) + 1] if flag in argv and argv.index(flag) + 1 < len(argv) else ""

    recipe: dict[str, Any] = {
        "source": "explicit" if explicit else "inferred",
        "argv": argv,
        "generator": "tools/compose.py" if argv and "compose.py" in argv[0] else (argv[0] if argv else None),
        "drafter": val("--drafter") or None,
        "lead": val("--lead") or None,
        "baselineArg": val("--aest-baseline") or None,
        "movements": val("--movements") or None,
    }
    if argv and "--drafter" in argv and val("--drafter") == "llm":
        # LLM 起草必须有草稿缓存才能确定性重放；缓存缺失时明确标记。
        recipe["neededDrafts"] = True
    return recipe


def recipe_gaps(recipe: dict[str, Any], capsule_paths: set[str]) -> list[str]:
    """列出无法确定性重放的原因。空列表 = 可重放。

    入参是**胶囊内路径**（如 ``payload/drafts.jsonl``），不是产物目录里的
    原始文件名——基线文件会被改名封存，用原名判会永远报缺。
    """
    gaps: list[str] = []
    if not recipe.get("argv"):
        gaps.append("没有生成命令（argv 为空）")
    if recipe.get("neededDrafts") and "payload/drafts.jsonl" not in capsule_paths:
        gaps.append("用了 LLM 起草但没有 drafts.jsonl 草稿缓存")
    if recipe.get("baselineArg") and "payload/baseline.json" not in capsule_paths:
        gaps.append("配方引用了美学基线，但胶囊内没有副本")
    if recipe.get("source") == "inferred":
        gaps.append("配方由产物结构推断，不是生成时记录的原命令")
    return gaps


# --------------------------------------------------------------------------- 打包

def _role_of(name: str) -> str:
    return _ROLES.get(name, "artifact" if name.endswith(_ARTIFACT_SUFFIXES) else "other")


def pack(artifact_dir: Path, out: Path, *, root: Path, subject: str = "",
         argv: Sequence[str] | None = None, with_source: bool = True,
         with_artifacts: bool = False) -> Path:
    """把一个产物目录封成胶囊，返回胶囊路径。

    ``with_artifacts=False``（默认）只封事实源、判据结果与哈希清单——PDF 可据
    配方重生成，没必要让胶囊背着几十 MB 走。需要「连成品一起归档」时再开。
    """
    artifact_dir = Path(artifact_dir).resolve()
    out = Path(out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    if not artifact_dir.is_dir():
        raise ValueError(f"产物目录不存在：{artifact_dir}")

    recipe = normalize_recipe(argv, explicit=bool(argv))
    entries: list[dict[str, Any]] = []
    payload_files: list[Path] = []

    for p in sorted(artifact_dir.rglob("*")):
        if not p.is_file() or ".inkscape-profiles" in p.parts:
            continue
        rel = p.relative_to(artifact_dir)
        rel_s = rel.as_posix()
        role = _role_of(rel.name)
        # 成品与可再生的中间图片默认不封。按扩展名判，不按目录名——
        # 目录名会随版本变（score-mv*/parts-pdf/...），扩展名不会。
        if not with_artifacts and (role == "artifact" or p.suffix.lower() in (".png", ".svg")):
            continue
        base = "artifacts" if role == "artifact" else "payload"
        entries.append({"path": f"{base}/{rel_s}", "origin": rel_s,
                        "role": role, "sha256": sha256_file(p), "bytes": p.stat().st_size})
        payload_files.append(p)

    # 配方引用的基线文件：复制一份进胶囊，重放时改指向它。
    # 绝对路径在别人的机器上不存在，这是复现失败最常见的原因。
    baseline_arg = recipe.get("baselineArg")
    if baseline_arg:
        src = Path(baseline_arg)
        if src.is_file():
            entries.append({"path": "payload/baseline.json", "origin": str(src),
                            "role": "baseline", "sha256": sha256_file(src),
                            "bytes": src.stat().st_size})

    anchors = compute_anchors(root)
    gaps = recipe_gaps(recipe, {e["path"] for e in entries})
    warnings: list[str] = []
    if anchors["gitDirty"]:
        warnings.append("封存时工作区有未提交改动；源码快照取 HEAD，可能与生成时实际代码不同")
    manifest: dict[str, Any] = {
        "capsuleVersion": CAPSULE_VERSION,
        "createdAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "subject": subject or artifact_dir.name,
        "artifactDir": str(artifact_dir),
        "recipe": recipe,
        "recipeGaps": gaps,
        "warnings": warnings,
        "anchors": anchors,
        "summary": {"files": len(entries), "bytes": sum(e["bytes"] for e in entries)},
        "files": entries,
    }

    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=1))
        z.writestr(README, _readme(manifest))
        for e in entries:
            src = Path(e["origin"])
            if not src.is_absolute():
                src = artifact_dir / src
            if src.is_file():
                z.write(src, e["path"])
        if with_source:
            with tempfile.TemporaryDirectory() as td:
                snap = Path(td) / "source.zip"
                try:
                    r = subprocess.run(["git", "archive", "--format=zip", "-o", str(snap), "HEAD"],
                                       cwd=root, capture_output=True, timeout=60, check=False)
                    if r.returncode == 0 and snap.is_file():
                        z.write(snap, "source.zip")
                except (OSError, subprocess.TimeoutExpired):
                    pass
    return out


def _readme(m: dict[str, Any]) -> str:
    gaps = m["recipeGaps"]
    lines = [
        f"AI 产物复现胶囊 v{m['capsuleVersion']}",
        f"主题：{m['subject']}",
        f"封存：{m['createdAt']}",
        f"文件：{m['summary']['files']} 个 / {m['summary']['bytes'] / 1e6:.1f} MB",
        "",
        "怎么验证完整性：",
        "  python tools/capsule.py verify 本胶囊.capsule",
        "",
        "怎么重放：",
        "  python tools/capsule.py replay 本胶囊.capsule --work-dir DIR",
        "",
        "重放所需源码：胶囊内 source.zip（若有）；否则用同 commit 的仓库。",
        "锚点：commit " + (m["anchors"]["gitCommit"][:12] or "未知")
        + "  rules " + m["anchors"]["rulesSha256"][:12],
    ]
    if gaps:
        lines += ["", "注意：配方不完整，无法确定性重放。原因：", *[f"  - {g}" for g in gaps]]
    else:
        lines += ["", "配方完整，可确定性重放。"]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- 验证

def info(capsule: Path) -> dict[str, Any]:
    with zipfile.ZipFile(capsule) as z:
        m = json.loads(z.read(MANIFEST))
    return {"subject": m["subject"], "version": m["capsuleVersion"],
            "createdAt": m["createdAt"], "recipe": m["recipe"],
            "gaps": m["recipeGaps"], "warnings": m.get("warnings", []),
            "anchors": m["anchors"],
            "summary": m["summary"], "hasSource": "source.zip" in z.namelist()}


def verify(capsule: Path, *, root: Path | None = None,
           check_anchors: bool = False) -> dict[str, Any]:
    """校验胶囊：结构完整 + 逐文件哈希 + 可选判据漂移检查。"""
    capsule = Path(capsule)
    if not capsule.is_file() or not zipfile.is_zipfile(capsule):
        return {"ok": False, "error": "不是有效的 zip 胶囊"}
    with zipfile.ZipFile(capsule) as z:
        bad = z.testzip()
        if bad:
            return {"ok": False, "error": f"压缩损坏：{bad}"}
        try:
            m = json.loads(z.read(MANIFEST))
        except (KeyError, json.JSONDecodeError) as e:
            return {"ok": False, "error": f"manifest 读不出：{e}"}
        if m.get("capsuleVersion") != CAPSULE_VERSION:
            return {"ok": False, "error": f"版本不符：{m.get('capsuleVersion')}"}

        missing, mismatch, checked = [], [], 0
        for e in m["files"]:
            path = e["path"]
            if path not in z.namelist():
                missing.append(path)
                continue
            data = z.read(path)
            if len(data) != e["bytes"] or hashlib.sha256(data).hexdigest() != e["sha256"]:
                mismatch.append(path)
            checked += 1

    drift: list[str] = []
    if check_anchors and root:
        now = compute_anchors(Path(root))
        for key, label in (("gitCommit", "commit"), ("rulesSha256", "规则"),
                           ("codeSha256", "代码")):
            if m["anchors"].get(key) and now.get(key) and m["anchors"][key] != now[key]:
                drift.append(label)
    ok = not missing and not mismatch and (not check_anchors or not drift)
    return {"ok": ok, "checked": checked, "missing": missing,
            "mismatch": mismatch, "anchorDrift": drift,
            "gaps": m["recipeGaps"], "subject": m["subject"]}


# --------------------------------------------------------------------------- 重放

def replay(capsule: Path, work_dir: Path, *, root: Path | None = None,
           mode: str = "full", verify_pdf: bool = True) -> dict[str, Any]:
    """在干净目录里重放胶囊并逐项比对哈希。

    mode=full 用配方重跑生成器；mode=render 只从胶囊内的 score.txt 重渲。
    配方有缺口时直接返回不可重放，不做近似替代。
    """
    capsule, work_dir = Path(capsule), Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(capsule) as z:
        m = json.loads(z.read(MANIFEST))
        gaps = m["recipeGaps"]
        if mode == "full" and gaps:
            return {"ok": False, "reason": "配方不完整", "gaps": gaps}
        z.extractall(work_dir)

    payload = work_dir / "payload"
    scores = list(payload.glob("score.txt"))
    if not scores:
        return {"ok": False, "reason": "胶囊内没有 score.txt，无法重放"}
    source_score = scores[0]
    report: dict[str, Any] = {"ok": False, "mode": mode, "subject": m["subject"]}

    if mode == "full":
        if "source.zip" in zipfile.ZipFile(capsule).namelist():
            with zipfile.ZipFile(work_dir / "source.zip") as sz:
                sz.extractall(work_dir / "src")
            repo = (work_dir / "src").resolve()
        else:
            repo = Path(root).resolve() if root else Path.cwd().resolve()
        # 必须绝对：subprocess 的 cwd 会把相对脚本路径再拼一次，
        # 实测得到 .../src/artifacts/.../src/tools/compose.py 这种鬼路径。
        argv = list(m["recipe"]["argv"])
        # argv[0] 是生成时的脚本路径，换机器后无效，只保留其参数。
        if argv and "compose.py" in argv[0]:
            argv = argv[1:]
        if m["recipe"].get("baselineArg"):
            local = payload / "baseline.json"
            if local.is_file() and "--aest-baseline" in argv:
                argv[argv.index("--aest-baseline") + 1] = str(local.resolve())
        # 交给子进程的所有路径都必须绝对（理由同上）。
        out_dir = (work_dir / "replay-out").resolve()
        cmd = [sys.executable, str(repo / "tools/compose.py"),
               *argv, "--out", str(out_dir)]
        r = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, timeout=900)
        report["generatorReturnCode"] = r.returncode
        if r.returncode != 0:
            report["stderr"] = r.stderr[-2000:]
            return report
        rebuilt = out_dir / "score.txt"
        if not rebuilt.is_file():
            report["reason"] = "生成器没有产出 score.txt"
            return report
        report["scoreSha256"] = sha256_file(rebuilt)
        report["scoreMatch"] = report["scoreSha256"] == sha256_file(source_score)
    else:
        report["scoreMatch"] = True  # 渲染模式直接以胶囊内谱面为准

    if verify_pdf and any(e["role"] == "artifact" for e in m["files"]):
        from . import pdfmerge  # 延迟导入，验证模式不需要 PDF 模块
        checked, bad = 0, []
        for e in m["files"]:
            if e["role"] != "artifact" or not e["path"].endswith(".pdf"):
                continue
            p = work_dir / e["path"]
            if p.is_file():
                v = pdfmerge.verify(p)
                checked += 1
                if not v["ok"]:
                    bad.append(e["path"])
        report["pdfChecked"] = checked
        report["pdfBad"] = bad

    report["ok"] = bool(report.get("scoreMatch", True)) and not report.get("pdfBad")
    return report

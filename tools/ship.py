#!/usr/bin/env python3
"""交付即推送：测试门禁 → 成品完整性 → 提交 → 推送 → 记流水。

为什么要有这个脚本
------------------
本仓库的"成果"分三层：代码与语料（git 跟踪）、渲染成品
（`examples/rendered_scores/**`，也进 git）、中间件（`artifacts/**`，可再生，不进 git）。
分层本身没错，错在"该推哪一层"靠人记 —— 人一定会漏，也一定会手滑加错。

所以把它写成判定函数：只有 `ALLOWED_TOP` 下的源码和仓库根的白名单文件准入，
`artifacts/`、`build/` 一律拒绝。宁可少推一个文件，不可把 4 MB 中间图塞进历史 ——
git 里的二进制删不干净。

三道门禁（任何一道不过就不提交）
--------------------------------
1. **测试**：`unittest discover -s tests` 必须 OK（233 项，约 32 秒）
2. **成品**：所有 `.pdf` 过 `scoreir.pdfmerge.verify()` 的对象图自检
3. **体积**：单文件 > 5 MB 警告，> 45 MB 直接拒绝

用法
----
    python tools/ship.py --check                     # 只算不改
    python tools/ship.py -m "标题" -b "要点" -b "要点"
    python tools/ship.py -m "标题" --skip-tests      # 只动文档时
    python tools/ship.py -m "标题" --no-push         # 只提交
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# 准入的顶层目录。新增目录必须显式登记 —— 白名单的价值就在于它不会自己长大。
ALLOWED_TOP = {
    "scoreir", "tests", "compositions", "corpus", "rules",
    "theory_rules", "schema", "docs", "examples", "tools",
}
ALLOWED_ROOT_FILES = {"README.md", "HANDOVER.md", "MANIFEST.json", "SHIPLOG.md",
                      ".gitignore"}

# 成品后缀：这三类进仓库，其余（.json 中间件、.tmp）不进
DELIVERABLE_SUFFIX = {".png", ".svg", ".pdf"}

SIZE_WARN = 5 * 1024 * 1024
SIZE_ABORT = 45 * 1024 * 1024

SHIPLOG = ROOT / "SHIPLOG.md"
SHIPLOG_HEADER = """# 发布流水

每次 `tools/ship.py` 成功推送后自动追加，一条记录 = 一次可复现的交付。**最新在上。**

---
"""


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    if check and proc.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} 失败：\n{proc.stderr.strip()}")
    return proc


# --------------------------------------------------------------- 判定：推什么

def allowed(path: str) -> bool:
    """白名单判定。故意从严：不在名单里的东西不进历史。"""
    # 注意：不能用 lstrip("./")。lstrip 剥的是**字符集**不是前缀，".gitignore"
    # 会被剥成 "gitignore"，于是这个文件永远进不了提交 —— 而它恰好是挡凭据的那一道。
    p = path.replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    if not p:
        return False
    if p.startswith(("artifacts/", "build/", ".pytest_cache/")):
        return False
    if "/" in p:
        return p.split("/", 1)[0] in ALLOWED_TOP
    return p in ALLOWED_ROOT_FILES


def working_changes() -> list[tuple[str, str]]:
    """返回 [(状态, 路径)]。状态是两字母 porcelain 码。"""
    out = git("status", "--porcelain", "-z", "--untracked-files=all").stdout
    entries: list[tuple[str, str]] = []
    fields = out.split("\0")
    i = 0
    while i < len(fields):
        raw = fields[i]
        i += 1
        if len(raw) < 4:
            continue
        code, path = raw[:2], raw[3:]
        if code[0] in "RC" and i < len(fields):      # 重命名/复制：下一段是原路径
            i += 1
        entries.append((code.strip() or "??", path))
    return entries


def classify() -> dict:
    changes = working_changes()
    staged = [(c, p) for c, p in changes if allowed(p)]
    rejected = [(c, p) for c, p in changes if not allowed(p)]
    deliverables = [p for _c, p in staged if Path(p).suffix.lower() in DELIVERABLE_SUFFIX]
    return {"staged": staged, "rejected": rejected, "deliverables": deliverables}


# --------------------------------------------------------------- 门禁

def gate_tests(timeout: int = 600) -> dict:
    t0 = time.time()
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
            cwd=ROOT, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "ran": 0, "seconds": time.time() - t0,
                "detail": f"超时（>{timeout}s）"}
    tail = (proc.stderr or proc.stdout).strip().splitlines()
    ran, ok = 0, False
    for line in tail:
        if line.startswith("Ran ") and " test" in line:
            try:
                ran = int(line.split()[1])
            except (IndexError, ValueError):
                pass
        if line.strip() in ("OK",) or line.startswith("OK ("):
            ok = True
        if line.startswith("FAILED"):
            ok = False
    return {"ok": ok, "ran": ran, "seconds": time.time() - t0,
            "detail": "\n".join(tail[-12:])}


def tracked_pdfs() -> list[str]:
    """已入库的全部成品 PDF。

    只查"本次改动里的 PDF"是不够的：渲染器改坏时，上次提交的 PDF 不会自己变红，
    而它正是对外承诺的那一份。所以每次交付都把存量成品整体核一遍 —— 七份对象图
    自检是毫秒级的事，比事后有人下载发现打不开便宜太多。
    """
    out = git("ls-files", "*.pdf", check=False).stdout
    return [p for p in out.splitlines() if p.startswith("examples/")]


def gate_pdfs(paths: list[str]) -> list[dict]:
    """成品 PDF 必须过对象图自检：xref、悬空引用、/Count 与 /Kids 一致、流可解压。

    只验 `.pdf`。deliverables 里还包括 PNG / SVG，拿 PDF 解析器去验它们是必然失败 ——
    第一版就这么写过，结果每次交付都被自己的门禁拦住。
    """
    targets = sorted({p for p in (*paths, *tracked_pdfs())
                      if Path(p).suffix.lower() == ".pdf"})
    if not targets:
        return []
    sys.path.insert(0, str(ROOT))
    from scoreir import pdfmerge                     # 延迟导入，--check 之外的路径更快

    results = []
    for p in targets:
        try:
            v = pdfmerge.verify(ROOT / p)
            results.append({"path": p, "pages": v["pages"], "ok": v["ok"],
                            "bytes": v["bytes"], "detail": v})
        except Exception as exc:                     # 单份坏不阻断其余，但整体判定失败
            results.append({"path": p, "pages": 0, "ok": False,
                            "bytes": 0, "detail": str(exc)})
    return results


def gate_sizes(paths: list[str]) -> tuple[list[dict], list[dict]]:
    warns, aborts = [], []
    for p in paths:
        full = ROOT / p
        if not full.exists():
            continue
        size = full.stat().st_size
        rec = {"path": p, "mb": round(size / 1048576, 2)}
        if size > SIZE_ABORT:
            aborts.append(rec)
        elif size > SIZE_WARN:
            warns.append(rec)
    return warns, aborts


# --------------------------------------------------------------- 提交与流水

def area_of(path: str) -> str:
    p = path.replace("\\", "/")
    return p.split("/", 1)[0] if "/" in p else "根目录"


def build_message(title: str, bullets: list[str], plan: dict) -> tuple[str, str]:
    from collections import Counter

    counts = Counter(area_of(p) for _c, p in plan["staged"])
    tally = "、".join(f"{k} {v}" for k, v in counts.most_common())
    body_lines = list(bullets)
    if body_lines:
        body_lines.append("")
    body_lines.append(f"改动 {len(plan['staged'])} 个文件：{tally}。")
    if plan["deliverables"]:
        body_lines.append(f"含成品 {len(plan['deliverables'])} 份（{', '.join(sorted({Path(p).suffix for p in plan['deliverables']}))}）。")
    return title, "\n".join(body_lines)


def append_shiplog(headline: str, bullets: list[str], plan: dict,
                   tests: dict | None, pdfs: list[dict]) -> None:
    """写一条流水。

    **故意不记提交哈希**：哈希由内容算出，把哈希写进被提交的文件里，就永远只能记到
    「上一次的内容哈希」。第一版用「先提交、再写流水、再 amend」绕，结果 amend 又改了
    哈希，写进去的还是错的那个。凭标题和日期在 `git log` 里定位，比记一个错的哈希好。
    """
    when = datetime.now().strftime("%Y-%m-%d %H:%M")
    meta = [f"{len(plan['staged'])} 文件"]
    if tests and tests.get("ran"):
        meta.append(f"{tests['ran']} 项测试通过")
    entry = [f"## {when} · {headline}", " · ".join(meta), ""]
    entry += [f"- {b}" for b in bullets]
    if pdfs:
        entry += [""] + [
            f"- 成品 `{r['path']}` — {r['pages']} 页，{round(r['bytes'] / 1024)} KB，对象图自检通过"
            for r in pdfs if r["ok"]
        ]
    entry.append("")
    block = "\n".join(entry)

    text = SHIPLOG.read_text(encoding="utf-8") if SHIPLOG.exists() else SHIPLOG_HEADER
    sep = "\n---\n"
    if sep in text:
        head, _, tail = text.partition(sep)
        text = f"{head}{sep}\n{block}{tail}"
    else:
        text = f"{text.rstrip()}\n\n{block}"
    SHIPLOG.write_text(text, encoding="utf-8")


# --------------------------------------------------------------- 主流程

def push_with_retry(times: int) -> tuple[bool, str]:
    """推送带退避重试。

    TLS 握手被重置（`unexpected eof while reading`）通常是链路抖动或代理掐断，
    重试几次往往就过去了；但 non-fast-forward 是分叉，重试救不了，立刻停手让人处理。
    """
    last = ""
    for attempt in range(max(1, times)):
        res = git("push", "origin", "HEAD", check=False)
        if res.returncode == 0:
            return True, ""
        last = (res.stderr or res.stdout).strip()
        if "non-fast-forward" in last or "rejected" in last or "fetch first" in last:
            break
        if attempt + 1 < times:
            time.sleep(3 * (attempt + 1))
    return False, last


def remote_ahead() -> int:
    """本地落后远端多少提交。落后的情况下推送一定被拒，提前说清楚比让 git 报错好。"""
    if git("fetch", "origin", "--quiet", check=False).returncode != 0:
        return 0                                     # 离线就别拦，让 push 自己报
    branch = git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    behind = git("rev-list", "--count", f"HEAD..origin/{branch}", check=False)
    return int(behind.stdout.strip() or 0) if behind.returncode == 0 else 0


def main() -> int:
    ap = argparse.ArgumentParser(description="测试门禁 → 提交 → 推送 → 记流水")
    ap.add_argument("-m", "--message", help="提交标题（缺省时按改动区域自动生成）")
    ap.add_argument("-b", "--bullet", action="append", default=[], help="提交正文要点，可重复")
    ap.add_argument("--check", action="store_true", help="只算不改：列计划、跑门禁、不提交")
    ap.add_argument("--skip-tests", action="store_true", help="跳过测试门禁（仅纯文档改动）")
    ap.add_argument("--no-push", action="store_true", help="只提交，不推送")
    ap.add_argument("--push-only", action="store_true",
                    help="不提交，只把已建好的提交推上去（网络恢复后补推用）")
    ap.add_argument("--retry", type=int, default=3, help="推送重试次数（默认 3）")
    ap.add_argument("--json", action="store_true", help="机器可读输出")
    args = ap.parse_args()

    if args.push_only:
        ahead = git("rev-list", "--count", "origin/main..HEAD", check=False).stdout.strip() or "?"
        ok, err = push_with_retry(args.retry)
        if ok:
            print(f"已推送 {ahead} 个本地提交到 origin。")
            return 0
        print(f"推送失败（本地领先 {ahead} 个提交，提交本身没丢）：\n{err}", file=sys.stderr)
        return 4

    plan = classify()

    if not plan["staged"]:
        report = {"shipped": False, "reason": "工作区干净，没有可推的改动",
                  "rejected": [p for _c, p in plan["rejected"]]}
        print(json.dumps(report, ensure_ascii=False, indent=2) if args.json
              else "工作区干净，没有可推的改动。")
        return 0

    # 门禁 3：体积（先算，最便宜）
    warns, aborts = gate_sizes([p for _c, p in plan["staged"]])
    if aborts:
        print("拒绝提交：以下文件超过 45 MB，git 历史里的二进制删不干净。", file=sys.stderr)
        for r in aborts:
            print(f"  {r['mb']:>7.2f} MB  {r['path']}", file=sys.stderr)
        print("建议：成品压到 300 DPI 以内，或用 pdfmerge 合成矢量 PDF 代替 PNG 集。", file=sys.stderr)
        return 2

    # 门禁 2：成品完整性
    pdfs = gate_pdfs(plan["deliverables"])
    bad_pdf = [r for r in pdfs if not r["ok"]]

    # 门禁 1：测试
    tests = None if args.skip_tests else gate_tests()

    if args.check or not args.json:
        print(f"\n计划推送 {len(plan['staged'])} 个文件"
              f"（成品 {len(plan['deliverables'])} 份）")
        for code, path in plan["staged"]:
            print(f"  {code:<2} {path}")
        if plan["rejected"]:
            print(f"  已排除 {len(plan['rejected'])} 个（artifacts/、build/ 或不在白名单）")
        if tests:
            mark = "通过" if tests["ok"] else "失败"
            print(f"\n测试门禁：{mark} — {tests['ran']} 项，{tests['seconds']:.1f}s")
            if not tests["ok"]:
                print(tests["detail"], file=sys.stderr)
        for r in pdfs:
            mark = "通过" if r["ok"] else "失败"
            print(f"成品门禁：{mark} — {r['path']}（{r['pages']} 页，"
                  f"{round(r['bytes'] / 1024)} KB）")
        for r in warns:
            print(f"体积警告：{r['path']} 有 {r['mb']} MB，历史会变重。")

    if args.check:
        return 0 if (not bad_pdf and (tests is None or tests["ok"])) else 1

    if bad_pdf:
        print("\n成品结构自检未通过，不提交：", file=sys.stderr)
        for r in bad_pdf:
            print(f"  {r['path']}：{r['detail']}", file=sys.stderr)
        return 2
    if tests and not tests["ok"]:
        print("\n测试未通过，不提交。", file=sys.stderr)
        return 2

    headline = args.message or "交付：" + "、".join(
        sorted({area_of(p) for _c, p in plan["staged"]}))
    subject, body = build_message(headline, args.bullet, plan)

    behind = remote_ahead()
    if behind and not args.no_push:
        print(f"本地落后远端 {behind} 个提交，先 `git pull --rebase` 再推。", file=sys.stderr)
        return 3

    # 流水要在提交**之前**写好，和改动一起进这次提交。
    # 顺序反了就只能靠 amend 补，而 amend 会改哈希 —— 于是流水里记的哈希恒为错的那个。
    if "SHIPLOG.md" not in [p for _c, p in plan["staged"]]:
        plan["staged"].append(("M" if SHIPLOG.exists() else "A", "SHIPLOG.md"))
    append_shiplog(headline, args.bullet, plan, tests, pdfs)

    for _code, path in plan["staged"]:
        git("add", "--", path)
    git("commit", "-m", subject, "-m", body)
    sha = git("rev-parse", "HEAD").stdout.strip()

    pushed = False
    if not args.no_push:
        pushed, err = push_with_retry(args.retry)
        if not pushed:
            print(f"提交完成（{sha[:7]}），但推送失败：\n{err}", file=sys.stderr)
            print("提交已在本地，网络恢复后运行 `python tools/ship.py --push-only` 补推。",
                  file=sys.stderr)

    report = {
        "shipped": True, "sha": sha, "pushed": pushed,
        "files": len(plan["staged"]), "deliverables": plan["deliverables"],
        "tests": {"ran": tests["ran"], "ok": tests["ok"]} if tests else None,
        "pdfs": [{"path": r["path"], "pages": r["pages"], "ok": r["ok"]} for r in pdfs],
        "warnings": warns,
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"\n已提交 {sha[:7]}（{len(plan['staged'])} 文件）"
              + ("，已推送 origin。" if pushed else "，未推送。"))
        print(f"流水已写入 SHIPLOG.md。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

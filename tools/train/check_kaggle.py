#!/usr/bin/env python
"""检查 Kaggle GPU 训练状态；完成后把 checkpoint 拉回本地。

定时任务每次调用一次：
    python tools/train/check_kaggle.py

返回 JSON 账：
    RUNNING  —— 仍在训练，只报告状态
    COMPLETE —— 训练完成，下载 checkpoint 到 artifacts/ckpt/
    FAILED   —— 训练报错，报告原因
    UNKNOWN  —— 状态串认不出，原样报出来（不猜）

为什么用绝对路径找 kaggle：CLI 装在 Python 3.14 的 Scripts 下，
不在 WorkBuddy 的 PATH 里；每次都靠 which 会失败。
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KAGGLE = Path(r"C:\Users\一梦\AppData\Roaming\Python\Python314\Scripts\kaggle.exe")
KERNEL = "yimenglaoshi/scoreir-orchestra-train"
CKPT_DIR = ROOT / "artifacts" / "ckpt"


def _kaggle(*args: str) -> tuple[str, str, int]:
    r = subprocess.run([str(KAGGLE), *args], capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    return (r.stdout or "").strip(), (r.stderr or "").strip(), r.returncode


def main(argv: list[str]) -> int:
    if not KAGGLE.exists():
        print(json.dumps({"state": "UNKNOWN", "error": f"Kaggle CLI 不存在：{KAGGLE}"},
                         ensure_ascii=False))
        return 2

    out, err, rc = _kaggle("kernels", "status", KERNEL)
    raw = (out + " " + err).strip()
    up = raw.upper()
    ledger: dict = {"kernel": KERNEL, "raw": raw, "rc": rc}

    if "RUNNING" in up or "QUEUED" in up or "PENDING" in up:
        ledger["state"] = "RUNNING"
    elif "COMPLETE" in up or "SUCCEED" in up:
        ledger["state"] = "COMPLETE"
    elif any(k in up for k in ("ERROR", "FAIL", "CANCEL", "TIMEOUT")):
        ledger["state"] = "FAILED"
    else:
        ledger["state"] = "UNKNOWN"
        print(json.dumps(ledger, ensure_ascii=False, indent=1))
        return 0

    if ledger["state"] == "COMPLETE":
        CKPT_DIR.mkdir(parents=True, exist_ok=True)
        files, ferr, frc = _kaggle("kernels", "output", KERNEL,
                                   "-p", str(CKPT_DIR),
                                   "--file-pattern", r".*\.pt$", "-q")
        cks = sorted(p for p in CKPT_DIR.rglob("*.pt") if p.stat().st_size > 0)
        ledger["download"] = {"stdout": files[:500], "stderr": ferr[:500],
                              "rc": frc}
        ledger["checkpoints"] = [{"path": str(p), "bytes": p.stat().st_size}
                                 for p in cks]
        ledger["ready"] = bool(cks)
        # 训练日志也拉回来，方便看是否真收敛、有没有 OOM 后重启
        logs, _, _ = _kaggle("kernels", "output", KERNEL,
                             "-p", str(CKPT_DIR),
                             "--file-pattern", r".*\.log$", "-q")
        ledger["logPull"] = logs[:200]

    print(json.dumps(ledger, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

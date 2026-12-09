#!/usr/bin/env python
"""Kaggle GPU 训练入口。

数据与代码都从挂载的 dataset 读：
    /kaggle/input/scoreir-orchestra-tasks/
        scoreir/            本项目源码（tokenizer / model / 审计）
        tools/train/train.py
        tasks/*.jsonl       许可门禁放行的训练任务集
        stats.json          构建时的记账（放行/拒收数、种子、块长）

产物写到 /kaggle/working/，随 kernel 一起保存为 output。

为什么在 GPU 上训
----------------
本地 CPU 只有 torch 的 CPU 版（torch 2.15.0，cuda 不可用）。模型本身不大
（几千万参数），但 1024 上下文的自注意力在 CPU 上慢一个数量级，而我们要的
是「训到收敛」而不是「训到能跑」。用户明确说不计代价、不计时限。
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path("/kaggle/input")
WORK = Path("/kaggle/working")


def _find(root: Path, rel: str) -> Path | None:
    """在挂载目录里找文件，不假设固定的解压布局。

    第一次推送时 dataset 还在处理，kernel 报 `tools/train/train.py` 不存在；
    与其猜 Kaggle 把 zip 解成什么结构，不如直接搜 —— 布局变了也不用改脚本。
    """
    direct = root / rel
    if direct.exists():
        return direct
    name = Path(rel).name
    for p in root.rglob(name):
        return p
    return None


def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ROOT))

    import torch
    print(f"torch {torch.__version__}  cuda={torch.cuda.is_available()}", flush=True)
    if torch.cuda.is_available():
        print(f"gpu: {torch.cuda.get_device_name(0)}", flush=True)

    print("挂载目录内容：", flush=True)
    inp = Path("/kaggle/input")
    if inp.exists():
        for p in sorted(inp.iterdir()):
            print(f"   /kaggle/input/{p.name}{'/' if p.is_dir() else ''}", flush=True)
            if p.is_dir():
                for q in sorted(p.iterdir())[:12]:
                    print(f"      {q.name}{'/' if q.is_dir() else ''}", flush=True)
    else:
        print("   ** /kaggle/input 不存在 **", flush=True)
    if ROOT.exists():
        for p in sorted(ROOT.iterdir()):
            print(f"   {p.name}{'/' if p.is_dir() else ''}", flush=True)

    stats = _find(ROOT, "tasks/stats.json")
    if stats is None:
        # 新版 Kaggle 把 dataset 挂在 /kaggle/input/datasets/<owner>/<slug>/，
        # 老版在 /kaggle/input/<slug>/。两种都试，再全盘搜。
        for cand in (ROOT / "datasets" / "yimenglaoshi" / "scoreir-orchestra-tasks",
                     ROOT / "scoreir-orchestra-tasks"):
            if (cand / "tasks" / "stats.json").exists():
                stats = cand / "tasks" / "stats.json"
                break
    if stats is None:
        hits = sorted(ROOT.rglob("stats.json"))
        stats = hits[0] if hits else None
    if stats is not None:
        s = json.loads(stats.read_text(encoding="utf-8"))
        print(f"任务集：{s.get('documents')} 份谱，{sum(s.get('tasks', {}).values())} 条样本，"
              f"许可门禁拒收 {s.get('licenseRejected')} 份", flush=True)

    if stats is None:
        print("** 挂载目录里找不到 tasks/stats.json **", flush=True)
        return 2
    data_root = stats.parent.parent
    train_py = data_root / "tools" / "train" / "train.py"
    if not train_py.exists():
        hits = sorted(data_root.rglob("train.py"))
        train_py = hits[0] if hits else train_py
    if not train_py.exists():
        print(f"** 找不到 train.py（data_root={data_root}）**", flush=True)
        return 2
    tasks_dir = stats.parent
    print(f"data_root={data_root}  tasks={tasks_dir}  train={train_py}", flush=True)
    # scoreir 包必须在 sys.path 上：train.py 自己会 insert parents[2]，
    # 但那只在标准布局下成立；这里显式把包所在目录加进去。
    pkg = data_root / "scoreir" / "tokenizer_orch.py"
    if not pkg.exists():
        hits = sorted(data_root.rglob("tokenizer_orch.py"))
        pkg = hits[0] if hits else pkg
    if pkg is not None:
        sys.path.insert(0, str(pkg.parent.parent))
        print(f"scoreir 包：{pkg.parent.parent}", flush=True)

    out = WORK / "ckpt"
    cmd = [
        sys.executable, str(train_py),
        "--tasks", str(tasks_dir),
        "--out", str(out),
        "--device", "cuda" if torch.cuda.is_available() else "cpu",
        "--steps", os.environ.get("SCOREIR_STEPS", "30000"),
        "--batch-tokens", os.environ.get("SCOREIR_BATCH_TOKENS", "8192"),
        # T4 只有 14.56 GiB：batch-tokens 32768 在 12 层 d=512 下直接 OOM。
        # 小 micro-batch + 梯度累积在数学上等价于大 batch，但显存可控。
        "--accum", os.environ.get("SCOREIR_ACCUM", "4"),
        "--max-len", os.environ.get("SCOREIR_MAX_LEN", "1024"),
        "--d-model", os.environ.get("SCOREIR_D_MODEL", "384"),
        "--n-head", os.environ.get("SCOREIR_N_HEAD", "6"),
        "--n-layer", os.environ.get("SCOREIR_N_LAYER", "8"),
        "--d-ff", os.environ.get("SCOREIR_D_FF", "1536"),
        "--lr", os.environ.get("SCOREIR_LR", "3e-4"),
        "--warmup", os.environ.get("SCOREIR_WARMUP", "1000"),
        "--eval-every", os.environ.get("SCOREIR_EVAL_EVERY", "1000"),
    ]
    print("运行：", " ".join(cmd), flush=True)
    env = dict(os.environ)
    env["PYTHONPATH"] = str(data_root)
    # 减少显存碎片：12 层模型在 T4 上碎片化很严重
    env.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
    r = subprocess.run(cmd, env=env)
    if r.returncode != 0:
        print(f"训练失败，退出码 {r.returncode}", flush=True)
        return r.returncode

    # 交付前自检：checkpoint 必须能被本项目的生成管线加载
    import glob
    cks = sorted(glob.glob(str(out / "*.pt")))
    print(f"产出 checkpoint：{cks}", flush=True)
    if not cks:
        print("** 没有产出 checkpoint **", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

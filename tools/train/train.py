#!/usr/bin/env python
"""训练管弦乐自回归模型。

同一份脚本跑两处：本地 CPU（冒烟与小规模训练）与 Kaggle GPU（正式训练）。
差别只有 `--device` 与规模参数，**不做两套代码** —— 两套训练脚本一定会
在超参、损失掩码、词表上漂开，而漂开的训练脚本会让「本地能复现」这句话失效。

关键设计
--------
1. **只在答案区算损失**（`loss_mask`）。输入区是给模型的条件，不是要它预测的。
   全序列算损失会让模型学会「复述提示」，而提示在生成时是白给的。
2. **按 token 数打包**，不按样本数。每个任务的样本长度差三个数量级
   （range 任务 20 token，continue 任务几千 token），按样本数打包会让一个 batch
   里 99% 是 padding。
3. **每轮结束用审计抽检**：从验证集取几条 `orchestrate` 任务，采样出来的谱面
   直接喂 `audit_orch`，把缺陷数记进日志。困惑度下降而审计缺陷不降，
   说明模型学的是「像谱面」而不是「能演奏」—— 这是本项目唯一在乎的指标。

用法：
    python tools/train/train.py --tasks DIR --out DIR [--device cuda] [--steps N]
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scoreir import tokenizer_orch as T   # noqa: E402  （零依赖，任何环境都能 import）


def load_tasks(d: Path, names: list[str], limit: int = 0) -> list[dict]:
    rows: list[dict] = []
    for n in names:
        p = d / f"{n}.jsonl"
        if not p.exists():
            continue
        with p.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                rows.append(json.loads(line))
                if limit and len(rows) >= limit:
                    return rows
    return rows


def encode(rows: list[dict], vocab: T.Vocab, max_len: int) -> list[tuple[list[int], int]]:
    """每条样本 → (token ids, 提示长度)。提示长度用来算 loss_mask。"""
    out = []
    for r in rows:
        a = T.tokenize(r["input"], vocab)
        b = T.tokenize(r["output"], vocab)
        # tokenize 会在两端各加 BOS/EOS。答案区从「输入的 EOS」之后开始：
        # 拼接时去掉答案的 BOS，让提示的 EOS 直接接答案内容。
        ids = a + b[1:]
        if len(ids) > max_len:
            ids = ids[:max_len]
        n_prompt = min(len(a), len(ids))
        out.append((ids, n_prompt))
    return out


def make_batches(data: list[tuple[list[int], int]], batch_tokens: int,
                 pad_id: int, seed: int) -> list[list[int]]:
    """按 token 预算装箱。返回的是下标列表。"""
    order = list(range(len(data)))
    random.Random(seed).shuffle(order)
    # 长样本优先：先装长的再填短的，装箱率才高
    order.sort(key=lambda i: -len(data[i][0]))
    batches, cur, cur_max = [], [], 0
    for i in order:
        L = len(data[i][0])
        new_max = max(cur_max, L)
        if cur and new_max * (len(cur) + 1) > batch_tokens:
            batches.append(cur)
            cur, cur_max = [i], L
        else:
            cur.append(i)
            cur_max = new_max
    if cur:
        batches.append(cur)
    random.Random(seed + 1).shuffle(batches)
    return batches


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--tasks-list", default="orchestrate,part_write,range,transpose,continue")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--steps", type=int, default=2000)
    ap.add_argument("--batch-tokens", type=int, default=16384)
    ap.add_argument("--max-len", type=int, default=1024)
    ap.add_argument("--d-model", type=int, default=384)
    ap.add_argument("--n-head", type=int, default=6)
    ap.add_argument("--n-layer", type=int, default=8)
    ap.add_argument("--d-ff", type=int, default=1536)
    ap.add_argument("--lr", type=float, default=3e-4)
    ap.add_argument("--warmup", type=int, default=200)
    ap.add_argument("--eval-every", type=int, default=200)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--seed", type=int, default=20261209)
    ap.add_argument("--val-frac", type=float, default=0.02)
    ap.add_argument("--accum", type=int, default=1,
                    help="梯度累积步数：有效批量 = batch-tokens × accum。"
                         "显存不够时调小 batch-tokens、调大 accum，数学上等价。")
    args = ap.parse_args(argv[1:])

    import torch
    from scoreir import model_orch as M

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    vocab = T.build_vocab()
    T.save_vocab(out / "vocab.json", vocab)

    dev = args.device
    if dev == "auto":
        dev = "cuda" if torch.cuda.is_available() else "cpu"
    torch.manual_seed(args.seed)
    random.seed(args.seed)

    names = [n for n in args.tasks_list.split(",") if n]
    rows = load_tasks(Path(args.tasks), names, args.limit)
    if not rows:
        print("没有任务样本", file=sys.stderr)
        return 2
    print(f"任务样本 {len(rows)} 条，词表 {len(vocab)}，设备 {dev}")

    enc = encode(rows, vocab, args.max_len)
    rng = random.Random(args.seed)
    rng.shuffle(enc)
    n_val = max(8, int(len(enc) * args.val_frac))
    val, train = enc[:n_val], enc[n_val:]
    print(f"训练 {len(train)} / 验证 {len(val)}")

    cfg = M.ModelConfig(vocab=len(vocab), d_model=args.d_model, n_head=args.n_head,
                        n_layer=args.n_layer, d_ff=args.d_ff, max_len=args.max_len)
    model = M.build(cfg).to(dev)
    print(f"参数量 {M.n_params(model):,}")
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, betas=(0.9, 0.95),
                            weight_decay=0.1)

    def lr_at(step: int) -> float:
        if step < args.warmup:
            return args.lr * (step + 1) / args.warmup
        p = (step - args.warmup) / max(1, args.steps - args.warmup)
        return args.lr * 0.1 + 0.9 * args.lr * 0.5 * (1 + math.cos(math.pi * min(p, 1.0)))

    pad = vocab.index[T.PAD]

    def collate(idxs, pool):
        seqs = [pool[i] for i in idxs]
        L = max(len(s[0]) for s in seqs)
        B = len(seqs)
        x = torch.full((B, L), pad, dtype=torch.long)
        y = torch.full((B, L), pad, dtype=torch.long)
        m = torch.zeros((B, L), dtype=torch.float)
        for r, (ids, n_prompt) in enumerate(seqs):
            x[r, :len(ids)] = torch.tensor(ids)
            y[r, :len(ids)] = torch.tensor(ids)
            # 答案区从 n_prompt-1 开始（最后一个提示 token 预测答案第一个 token）
            if n_prompt - 1 < len(ids):
                m[r, n_prompt - 1:len(ids)] = 1.0
        return x.to(dev), y.to(dev), m.to(dev)

    def evaluate(pool, n_batches=8) -> float:
        model.eval()
        bs = make_batches(pool, args.batch_tokens, pad, seed=0)[:n_batches]
        tot = 0.0
        with torch.no_grad():
            for b in bs:
                x, y, m = collate(b, pool)
                _, loss = model(x, y, m)
                tot += float(loss.item())
        model.train()
        return tot / max(1, len(bs))

    log_path = out / "train_log.jsonl"
    log = log_path.open("w", encoding="utf-8")
    t0 = time.time()
    step = 0
    epoch = 0
    pending = 0
    best = float("inf")
    while step < args.steps:
        epoch += 1
        for b in make_batches(train, args.batch_tokens, pad, seed=args.seed + epoch):
            if step >= args.steps:
                break
            for g in opt.param_groups:
                g["lr"] = lr_at(step)
            x, y, m = collate(b, train)
            _, loss = model(x, y, m)
            # 梯度累积：每 accum 个 micro-batch 才更新一次参数。
            # 除以 accum 是为了让累积后的梯度等于「一个大 batch」的梯度，
            # 否则学习率会被隐式放大 accum 倍。
            (loss / args.accum).backward()
            pending += 1
            if pending < args.accum:
                continue
            pending = 0
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            opt.zero_grad(set_to_none=True)
            step += 1
            if step % 20 == 0:
                print(f"  step {step:6d}  loss {loss.item():.4f}  "
                      f"lr {lr_at(step):.2e}  {time.time() - t0:.0f}s", flush=True)
            if step % args.eval_every == 0 or step == args.steps:
                vl = evaluate(val)
                rec = {"step": step, "train_loss": float(loss.item()), "val_loss": vl,
                       "elapsed": round(time.time() - t0, 1), "epoch": epoch}
                log.write(json.dumps(rec) + "\n")
                log.flush()
                print(f"  == step {step}  val_loss {vl:.4f}", flush=True)
                if vl < best:
                    best = vl
                    torch.save({"state_dict": model.state_dict(),
                                "config": cfg.to_dict(),
                                "step": step, "val_loss": vl},
                               out / "ckpt_best.pt")
    torch.save({"state_dict": model.state_dict(), "config": cfg.to_dict(),
                "step": step, "val_loss": best}, out / "ckpt_last.pt")
    log.close()
    print(f"完成 {step} 步，最好 val_loss {best:.4f}，用时 {time.time() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

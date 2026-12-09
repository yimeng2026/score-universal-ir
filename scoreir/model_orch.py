"""小型自回归 Transformer（token 级），用于管弦乐生成与判定的对照基线。

为什么是「小型」
---------------
本项目的生成路线里，模型只负责**起草**，判定一律交给三层审计。所以模型
不需要「懂音乐」，只需要给出「像一个懂音乐的人会写的东西」的初稿，然后由
审计把不合格的地方修掉。参数量在这里买不到正确性 —— 正确性由代码保证
（跨 part 时值对齐、和声一致、移调往返），不由模型保证。

因此这里刻意不做花哨的东西：没有自定义 CUDA kernel、没有混合精度技巧、
没有分布式。只写一个标准的 decoder-only Transformer，让「模型这一层」
在整条管线里是最薄、最容易替换的一层。

零依赖原则
----------
`torch` 是**可选 extra**：不装 torch，本仓库的其余部分（引擎、审计、渲染、
生成管线的确定性部分）照常工作。训练与采样需要 torch，仅此而已。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

try:
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
    HAVE_TORCH = True
except Exception:                       # 没装 torch：模块可导入，功能不可用
    HAVE_TORCH = False
    nn = None                            # type: ignore


@dataclass
class ModelConfig:
    vocab: int = 751
    d_model: int = 384
    n_head: int = 6
    n_layer: int = 8
    d_ff: int = 1536
    max_len: int = 2048
    dropout: float = 0.1

    def to_dict(self) -> dict:
        return self.__dict__.copy()


if HAVE_TORCH:

    class CausalSelfAttention(nn.Module):
        def __init__(self, cfg: ModelConfig):
            super().__init__()
            assert cfg.d_model % cfg.n_head == 0
            self.n_head = cfg.n_head
            self.d_head = cfg.d_model // cfg.n_head
            self.qkv = nn.Linear(cfg.d_model, 3 * cfg.d_model)
            self.proj = nn.Linear(cfg.d_model, cfg.d_model)
            self.drop = nn.Dropout(cfg.dropout)

        def forward(self, x, mask):
            B, T, C = x.shape
            q, k, v = self.qkv(x).split(C, dim=2)
            q = q.view(B, T, self.n_head, self.d_head).transpose(1, 2)
            k = k.view(B, T, self.n_head, self.d_head).transpose(1, 2)
            v = v.view(B, T, self.n_head, self.d_head).transpose(1, 2)
            # 用 scaled_dot_product_attention：PyTorch 自带因果掩码，
            # 不必自己存一份 (T×T) 的布尔矩阵
            y = F.scaled_dot_product_attention(q, k, v, attn_mask=mask,
                                               dropout_p=self.drop.p if self.training else 0.0,
                                               is_causal=mask is None)
            y = y.transpose(1, 2).contiguous().view(B, T, C)
            return self.drop(self.proj(y))

    class Block(nn.Module):
        def __init__(self, cfg: ModelConfig):
            super().__init__()
            self.ln1 = nn.LayerNorm(cfg.d_model)
            self.attn = CausalSelfAttention(cfg)
            self.ln2 = nn.LayerNorm(cfg.d_model)
            self.mlp = nn.Sequential(
                nn.Linear(cfg.d_model, cfg.d_ff),
                nn.GELU(),
                nn.Linear(cfg.d_ff, cfg.d_model),
                nn.Dropout(cfg.dropout),
            )

        def forward(self, x, mask):
            x = x + self.attn(self.ln1(x), mask)
            x = x + self.mlp(self.ln2(x))
            return x

    class ScoreTransformer(nn.Module):
        def __init__(self, cfg: ModelConfig):
            super().__init__()
            self.cfg = cfg
            self.tok = nn.Embedding(cfg.vocab, cfg.d_model)
            self.pos = nn.Embedding(cfg.max_len, cfg.d_model)
            self.drop = nn.Dropout(cfg.dropout)
            self.blocks = nn.ModuleList([Block(cfg) for _ in range(cfg.n_layer)])
            self.ln_f = nn.LayerNorm(cfg.d_model)
            self.head = nn.Linear(cfg.d_model, cfg.vocab, bias=False)
            # 权重绑定：输入嵌入与输出投影共享，省一份参数
            self.head.weight = self.tok.weight
            self.apply(self._init)

        def _init(self, m):
            if isinstance(m, nn.Linear):
                nn.init.normal_(m.weight, mean=0.0, std=0.02)
                if m.bias is not None:
                    nn.init.zeros_(m.bias)
            elif isinstance(m, nn.Embedding):
                nn.init.normal_(m.weight, mean=0.0, std=0.02)

        def forward(self, idx, targets=None, loss_mask=None):
            B, T = idx.shape
            pos = torch.arange(0, T, device=idx.device).unsqueeze(0)
            x = self.drop(self.tok(idx) + self.pos(pos))
            for blk in self.blocks:
                x = blk(x, None)
            x = self.ln_f(x)
            logits = self.head(x)
            loss = None
            if targets is not None:
                if loss_mask is not None:
                    # 只在「答案区」算损失：输入区（提示）是给模型看的条件，
                    # 不是要它预测的东西。全序列算损失会让模型把容量花在
                    # 「复述提示」上，而提示在生成时是白给的。
                    logits_ = logits[:, :-1].reshape(-1, logits.size(-1))
                    tgt_ = targets[:, 1:].reshape(-1)
                    m_ = loss_mask[:, 1:].reshape(-1).to(logits_.dtype)
                    per = F.cross_entropy(logits_, tgt_, reduction="none")
                    loss = (per * m_).sum() / m_.sum().clamp(min=1)
                else:
                    loss = F.cross_entropy(
                        logits[:, :-1].reshape(-1, logits.size(-1)),
                        targets[:, 1:].reshape(-1))
            return logits, loss

        @torch.no_grad()
        def generate(self, idx, max_new: int, temperature: float = 0.9,
                     top_k: int = 40, stop_id: int | None = None,
                     forbid: tuple[int, ...] = ()):
            """自回归采样。

            `forbid` 是硬禁用的 token id。生成谱面时必须禁掉 `<PAD>` / `<BOS>`：
            模型完全可能给它们高概率（训练时它们确实出现过），而谱面里出现
            `<PAD>` 就是一个无法反编译的事件 —— 宁可采样到别的 token。
            """
            self.eval()
            for _ in range(max_new):
                idx_cond = idx[:, -self.cfg.max_len:]
                logits, _ = self(idx_cond)
                logits = logits[:, -1, :] / max(temperature, 1e-6)
                for fid in forbid:
                    logits[0, fid] = float("-inf")
                if top_k:
                    v, _ = torch.topk(logits, min(top_k, logits.size(-1)))
                    logits[logits < v[:, [-1]]] = float("-inf")
                probs = F.softmax(logits, dim=-1)
                nxt = torch.multinomial(probs, num_samples=1)
                idx = torch.cat((idx, nxt), dim=1)
                if stop_id is not None and int(nxt.item()) == stop_id:
                    break
            return idx

    def n_params(model: nn.Module) -> int:
        return sum(p.numel() for p in model.parameters())


def build(cfg: ModelConfig):
    if not HAVE_TORCH:
        raise RuntimeError("需要 torch：pip install torch（本仓库的其余部分不需要它）")
    return ScoreTransformer(cfg)

# Capsule：AI 产物复现胶囊（v1）

## 它解决什么

交付 AI 产物时，人们保存的是**结果**（PDF、乐谱、设计稿），不是**它怎么来的**。
模型下线、脚本改版、判据换档之后，客户要「再出一份一模一样的」就做不到。

C2PA 回答「这是什么」，Spec Kit 回答「规格是什么」，CertOps 回答「谁在何时签了字」。
**没有人把「档位 + 判据版本 + 配方 + 事实源 + 随机种子 + 渲染参数」封成一个可重放的包裹。**
Capsule 回答的是「半年后怎么原样再造一份」。

## 三件事

1. **封存** `pack`：把生成命令、事实源、判据结果、判据锚点（git commit / rules 摘要 / code 摘要）封进一个 zip。
2. **验证** `verify`：逐文件 SHA-256，任何字节被换都报出来；可选检查判据是否漂移。
3. **重放** `replay`：在干净目录里按配方重跑生成器，比对 `score.txt` 哈希；有成品时逐份做 PDF 对象图自检。

## 用法

```bash
# 封存：--argv 是生成时的原命令，不写就标 inferred（如实说「不可确定性重放」）
MSYS_NO_PATHCONV=1 python tools/capsule.py pack artifacts/zhan_v5 \
  -o artifacts/dist/zhan-v5.capsule --subject "战无不胜 v5" \
  --argv "tools/compose.py --out artifacts/zhan_v5 --drafter llm --lead subject --aest-baseline D:/score-corpus-raw/aesthetics-baseline-v2.json"

# 验证（默认同时查 commit / rules / code 是否漂移）
python tools/capsule.py verify artifacts/dist/zhan-v5.capsule

# 重放：full=重跑生成器；render=只从胶囊内谱面重渲染
python tools/capsule.py replay artifacts/_capsule_smoke.capsule --work-dir artifacts/_capsule_replay --mode full
```

`MSYS_NO_PATHCONV=1` 只在 Git Bash 下传 Windows 绝对路径时需要——否则 `D:/x` 会被转成 `D;C:/...`，
CLI 检测到这种损坏会直接报错，不会封一份「基线永远找不到」的假配方。

## 诚实边界（v1 明确做不到的）

- **配方不完整就不重放。** 用了 LLM 却没留 `drafts.jsonl`、没给生成命令、引用外部基线却没有副本，
  都写进 `recipeGaps` 并让 `replay --mode full` 直接返回失败，不拿近似生成冒充复现。
  v5 实测就是这个情况：胶囊能验真、能归档，但**不可确定性重放**——因为 v5 生成时没留草稿缓存。
- **工作区脏就警告。** 源码快照取 `HEAD`，判据锚点取工作区；两者不一致时写进 `warnings`。
- **成品默认不进胶囊。** PDF/MusicXML 可由配方重生成，默认只封 5 个核心文件（约 30MB，其中 25MB 是源码快照）。
  需要连成品归档时加 `--with-artifacts`。
- **绝对路径会被改写。** 配方里的 `--aest-baseline` 指向胶囊内副本，这是复现能跨机器的前提。

## 实测记录（2026-12-10）

| 项 | 结果 |
| :--- | :--- |
| v5 封存 | 30MB / 5 文件，`verify ok=true`，如实报 LLM 草稿缺口 |
| 确定性 | 同一命令连跑两次，`score.txt` SHA-256 完全一致 |
| 端到端重放 | 封存 → 换目录重跑生成器 → 重放出的 `score.txt` 哈希与原版一致 |
| 回归测试 | 10 项：篡改、缺失文件、推断配方、LLM 缺草稿、基线内嵌、判据漂移、绝对路径 |
| 真实踩坑 | 子进程 `cwd` 与相对脚本路径叠加导致 `.../src/.../src/tools/compose.py`；已修成全绝对路径并固化测试 |

## 下一步（产品化）

1. **在 `compose.py` 里自动写配方**（`--recipe-out`），不再靠人肉回忆 `--argv`——这是当前最大的复现缺口。
2. **渲染配方入囊**：页面规格（A2/A4）、Inkscape 批量参数、`--workers`，让 render 模式也能逐字节复现。
3. **跨领域**：OneFact（API 规格 → SDK + 测试 + changelog 同源编译）复用同一内核；Ruler（判据档位编译器）复用锚点与体检。
4. **验证付费意愿**：拿一个真实客户试「半年后原样再出一份」，这比继续推演更有价值。

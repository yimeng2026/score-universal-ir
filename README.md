# Score Universal IR

**任意乐谱 ⇄ 通用格式（无损）→ 统一乐谱图片，并可整库投喂大模型。**

零依赖 Python 参考实现。核心主张不是再造一种乐谱，而是定义一套**转换、保存、加工与呈现的规则**：

| 子系统 | 解决的问题 | 代码 |
| :--- | :--- | :--- |
| **A · 无损编解码** | 任意一种乐谱 ⇄ 通用 IR，双向可还原 | `scoreir/engine.py` + `rules/*.json` |
| **B · AI 桥接** | 跨谱式统一 token、语义锚点、训练语料、创作接口 | `scoreir/bridge.py` |
| **C · 统一图片输出** | IR → 版式统一的 PNG/SVG，约束模型只输出图片 | `scoreir/renderer.py` + `visual_spec.py` + `ai_output_guard.py` |

## 三件事如何衔接

```
任意乐谱文本 ──A: compile──▶ ScoreIR (surface + analysis + anchor)
                                   │
                    ┌──────────────┼───────────────┐
                    ▼              ▼               ▼
              B: tokenize     B: 训练语料      C: render
              /create         JSONL           PNG / SVG
                    │              │               │
                    ▼              ▼               ▼
              AI 创作/转译    大模型微调      只把图片给用户
                    └──────▶ 再次进入 A/C ◀──────┘
```

- **A 产出 IR，B 消费 IR，C 呈现 IR**。三者共用一份 `IRBundle`，互不越界改写谱面。
- 渲染是**只读**操作：任何图片都可以由 IR 重新生成，IR 本身不因出图而改变。

## 快速开始

```bash
# 总览 / 全流程自检
python -m scoreir.cli about
python -m scoreir.cli demo

# A：编译 / 还原 / 往返校验
python -m scoreir.cli compile corpus/scores/jianzipu/xianweng.txt --system jianzipu --out x.json
python -m scoreir.cli decompile x.json
python -m scoreir.cli roundtrip corpus/scores/jianzipu/xianweng.txt --system jianzipu
python -m scoreir.cli validate x.json

# B：语料与创作
python -m scoreir.cli corpus-build
python -m scoreir.cli train --task translate --limit 2
python -m scoreir.cli create --system gongche --steps 5 --seed 11
python -m scoreir.cli tools            # A/B/C 三套 system prompt 与函数定义

# C：统一乐谱图片
python -m scoreir.cli render x.json -o out_images -f png
python -m scoreir.cli render-batch corpus/ir -o out_images -f svg
```

## A · 无损编解码：规则即数据

引擎里**没有任何谱式特判**。一种乐谱 = `rules/<id>.json` 一个声明式文件：

- `decoder`：`regex` / `vocab` / `composite` / `passthrough` 四种策略
- `encoder`：反向模板与逆映射
- `anchors`：跨谱式语义锚点模板
- `render`（可选）：视觉契约（`rendererKind`、`badgeLabel`、必填字段）

**新增第 11 种乐谱**：复制 `rules/_template.json`，填好上述字段，`rule-add` 即可，零代码改动。仓库已用「简谱」验证过这条路径。

**“无损”的准确定义**（避免夸大）：

1. **字面层 100% 无损**：每个节点保留 `surface` 原字面、整行 `_line` 与来源 `sha256`，`compile → decompile` 逐行可还原；
2. **语义层渐进增强**：解码成功才补 `analysis`；失败自动落字面保底（`_fallback`），不会丢数据；
3. **不承诺**“还原成同一种声音”——减字谱只记动作、图形谱只给提示，一份谱对应多种演奏。

## B · AI 桥接：让模型“听懂”不同乐谱

- **统一 token 词表**：`<SYS:> <RULE:> <EV:> <F:> <A:>`，所有谱式共享一套符号。
- **跨谱式语义锚点**：同一段 C 大调三音在五线谱 / 工尺谱 / Sargam / 简谱 / TAB 中都标注 `anchor=p.C4`，token 流里出现同一个 `<A:explicit=p.C4>` —— 这是“同时用不同乐谱训练”的机制。
- **JSONL 训练语料**：`corpus/train/` 下 6 类任务（compile / decompile / translate / continue / rule_induction / anchor_match），配 `vocab.json`。
- **创作接口**：`create` 在 IR 层生成并反编译为任意目标谱式；`mutate` 改单个节点并自动还原谱面，两者都写 `realizations`，不覆盖原谱。

## C · 统一图片输出：简洁、完整、格式一致

### 统一版面

所有谱式共享同一套版式：固定画布 1400px、三段式结构（徽章 / 曲名与调拍信息 → 4 小节/行网格 → 极简页脚）、单一点缀色、页脚写入 12 位短哈希。末行小节自动撑满，避免右侧大片空白。

### 10 种谱式的信息契约

| 谱式 | 渲染轨道 | 画面保留的关键信息 |
| :--- | :--- | :--- |
| `cmn` | `staff` | 谱号、音高、加线、符头/符干/符尾、升降号、休止、力度、断奏 |
| `jianpu` | `jianpu` | 音级、八度点、减时线、增时线、附点、歌词 |
| `tab` | `tab` | 六弦线、品格、技巧、时值符干 |
| `jianzipu` | `jianzipu` | 左指 + 徽位 + 右手技法 + 弦序（汉字减字块） |
| `gongche` | `grid_symbol` | 工尺字、板眼、调名 |
| `gonggu` | `grid_symbol` | 拟声字、中文乐器名、时值 |
| `figuredbass` | `staff` | 低音谱号、低音音高、数字低音 |
| `neume` | `staff` | 方形纽姆符头、旋律轮廓、拉丁歌词、调式 |
| `sargam` | `jianpu` | Swara、Raga、Tala、装饰音 |
| `graphic` | `graphic` | 几何形状、音域高低、时长、编制 |

调试字段（`_line`、`_fallback`、`sha256`、`sourceRefs`、`provenance`）永不进入画面；`ir_sha256` 通过 PNG `tEXt` / SVG `<metadata>` 隐式保留，做到“画面极简 + 溯源无损”。

### 三重“只输出图片”约束

1. `IMAGE_ONLY_SYSTEM_PROMPT`：禁止裸 JSON、`<EV:...>` token、ASCII 谱；
2. `ai_image_tools()`：把创作/转译与渲染合并为原子工具；
3. `AIResponseGuard.enforce_or_recover()`：检测到模型泄露裸 IR 时，服务端静默渲染为图片。

### 输出格式与降级

- **SVG**：零依赖，始终可用，是参考后端。
- **PNG**：优先 Pillow；没有 Pillow 时自动调用本机 `inkscape` / `rsvg-convert` / `ImageMagick` 把 SVG 光栅化；全都没有才降级为 SVG，并在返回体标注 `degraded: true`。
- 字体：自动探测 Windows / macOS / Linux 中文字体，可用 `SCOREIR_FONT_BOLD` 等环境变量覆盖。

## 目录结构

```text
rules/                 10 种记谱法规则 + _template.json（零代码扩展模板）
scoreir/
  model.py             IR 数据模型
  engine.py            A：规则加载、编译、反编译、往返校验
  bridge.py            B：token、锚点、语料、创作
  visual_spec.py       C：统一视觉规范与 10 种谱式完整性契约
  renderer.py          C：PNG / SVG 渲染引擎
  ai_output_guard.py   C：仅输出图片契约与拦截器
  cli.py               主 CLI
  cli_render.py        独立渲染 CLI
schema/                rule / ir / visual_output / rule_render_extension
corpus/scores/         原始谱料（字面层源）
corpus/ir/             编译产物
corpus/alignments/     跨谱式语义对齐
corpus/train/          JSONL 语料 + vocab + prompt + tools
examples/              5 种谱式样例 bundle 与实测渲染图
tests/                 渲染器、拦截器、真实语料回归测试
docs/                  设计与改进方案
```

## 测试

```bash
python -m unittest discover -s tests -v
```

覆盖：10 种谱式 SVG/PNG 渲染、调试字段剥离、旧式 `key/value` 头节点兼容、无小节线自动分小节、规则 `render` 段覆盖、真实语料标题不丢失、AI 拦截与自动兜底。

## 边界

- 当前解决**字符 / 结构层**。手写稿、异体字、图形谱的逐点保真需要把图像作为 `sources` 挂载，由 OMR/版面识别器输出同样的 token 接入适配器。
- “任意一种乐谱”靠**规则可插拔**，不是内置 10 种就封顶。
- 外部谱料批量入库前，按 IMSLP / OpenScore(CC0) / KernScores 各自许可过滤，并在 `sources` 中登记来源与 `sha256`。

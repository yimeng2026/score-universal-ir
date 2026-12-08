# Score Universal IR 原仓库改进建议与“统一乐谱图片输出”完整实现方案

针对仓库 [`yimeng2026/score-universal-ir`](https://github.com/yimeng2026/score-universal-ir)（当前 `v2.0.0`：`规则即数据的无损编解码 + AI 语料桥接`），本文档系统性提出原仓库的改进建议，并给出**“AI 大模型统一输出简洁明了且表示完整的乐谱图片”**的完整技术方案与落地代码说明。

---

## 一、对原仓库内容的深度诊断与改进建议

原仓库在“规则即数据（Rule-as-Data）”、“字面层 `sha256` 无损保底”以及“跨谱式语义锚点 `<A:...>`”上设计非常扎实，但距离**“AI 大模型直接输出统一、简洁、完整的乐谱图片”**还存在以下 6 个关键短板：

| 维度 | 原仓库现状 | 问题与风险 | 改进建议（本次已落地） |
| :--- | :--- | :--- | :--- |
| **1. 输出形态** | `bridge.py` 仅输出 JSON IR、`<EV:...>` Token 或文本反编译结果 | AI 大模型会向用户吐出大量 JSON / ASCII 文本，可读性差，不符合“只输出乐谱图片”的要求 | 新增**子系统 C（`UnifiedScoreRenderer` + `AIResponseGuard`）**，所有 AI 创作/转译/编译结果强制渲染为 PNG/SVG 图片返回 |
| **2. 视觉统一性** | 仓库中无任何图形渲染模块或排版规范 | 即使让大模型自行画 SVG/HTML，10 种记谱法（五线谱、简谱、Tab、减字谱、工尺谱等）也会版式各异、字体混乱 | 建立 **`UnifiedScoreStyle` 统一视觉规范**：固定画布宽度（1400px）、边距、三段式信息架构（Header / System Grid / Footer）、印刷级深炭灰配色与单一点缀色 |
| **3. 简洁性与完整性平衡** | `IRNode` 混杂 `_line`、`_fallback`、`sha256`、`sourceRefs`、`provenance` 等工程字段 | 若直接映射会污染画面；若过度简化又会丢失拍号、调式、定弦、指法、歌词、力度等演奏信息 | 引入 **`NotationVisualProfile`（10 种谱式完整性契约）**：明确每种谱式“画面必填要素”与“必须剔除的调试字段”，并通过 PNG `tEXt` / SVG `<metadata>` 隐式保留 `ir_sha256` |
| **4. 规则驱动扩展性** | `rules/*.json` 仅包含 `decoder` 与 `encoder`，无视觉提示字段 | 新增第 11 种记谱法时，渲染器可能不知道该用哪种画布轨道 | 新增 `schema/rule_render_extension.schema.json`，允许在规则 JSON 中声明 `rendererKind`、`badgeLabel` 与必填视觉字段 |
| **5. AI 约束与防泄露** | `SYSTEM_PROMPT` 允许模型在文本中讨论或返回 IR | 大模型偶发“文本泄露”（直接输出 `"irVersion": "2.0.0"` 或 `<EV:note>`） | 提供 **`IMAGE_ONLY_SYSTEM_PROMPT`** 与 **`AIResponseGuard`**，在网关层自动拦截裸 IR/Token 并自动触发兜底渲染 |
| **6. 工程化与可验证性** | 根目录缺少 `README.md`，无自动化测试目录 `tests/` | 开发者与后续协作者缺乏入口文档，修改编解码/渲染逻辑缺少回归保障 | 补全 `README.md`、`schema/visual_output.schema.json` 以及完整 `tests/test_unified_renderer.py` 测试套件 |

---

## 二、实现“AI 大模型统一输出简洁完整乐谱图片”的技术方案

### 2.1 整体架构：三子系统闭环

```text
用户输入 / 跨谱式请求
        │
        ▼
[子系统 B: AI 桥接层 (bridge.py + ai_output_guard.py)]
   • IMAGE_ONLY_SYSTEM_PROMPT 禁止直接输出 JSON/Token/ASCII
   • Function Calling 强制调用 scoreir_render_score_image / scoreir_translate_and_render
        │
        ▼
[子系统 A: 无损编解码引擎 (engine.py + rules/*.json)]
   • 生成/校验标准 ScoreIR v2 Bundle (irVersion: "2.0.0")
        │
        ▼
[子系统 C: 统一乐谱图片渲染引擎 (renderer.py + visual_spec.py)]
   • build_render_model(): 剥离调试字段，按小节分组，校验必填演奏要素
   • UnifiedScoreRenderer: 2x 超采样抗锯齿 PNG (Pillow) / 零依赖矢量 SVG
   • PNG tEXt / SVG <metadata> 隐式写入 ir_sha256，保证“画面极简 + 溯源无损”
        │
        ▼
标准化图片交付物 (image/png 或 image/svg+xml) + 契约校验通过
```

### 2.2 统一版面规范（Unified Score Sheet Spec v1.0）

所有 10 种记谱法共享完全一致的页面结构，确保不同谱式并排展示或跨谱式转译时风格高度统一：

1. **Header（顶部信息区，固定 112px）**：
   - 左上角：记谱法系统徽章（如 `CMN · 五线谱`、`JIANPU · 简谱`、`JIANZIPU · 减字谱`），全库唯一点缀色（`#EFF6FF` 底 / `#1D4ED8` 字）。
   - 正中央：曲名（34px 粗体 `#111827`）+ 演奏核心参数行（如 `调号: C Major   ·   拍号: 4/4   ·   速度: ♩=96`）。
   - 右上角：作曲/打谱者（若存在）。
2. **Body（小节网格系统区，每行固定 4 小节）**：
   - 统一小节编号（左上角 `1, 2, 3, 4...`）、统一单/双/终止小节线、统一水平对齐节奏间距。
   - 依据 `rendererKind` 自动切换 6 类专业轨道：
     - `staff`：五线谱（CMN / 数字低音 / 纽姆谱）— 谱号、加线、空/实心符头、符干、符尾、升降号、休止符、力度/低音数字。
     - `jianpu`：简谱 / Sargam — 主音数字、上下八度点、单/双减时线、增时横线、歌词/装饰音。
     - `tab`：吉他/弹拨指法谱 — 6 弦线、品格数字白底遮罩（防线字重叠）、时值符干、滑音/击勾弦技巧标记。
     - `jianzipu`：古琴减字谱 — 传统上下复合减字方块卡片（左指+徽位 / 右手技法+弦序）+ 极简弦序标注。
     - `grid_symbol`：工尺谱 / 锣鼓经 — 工尺字/锣鼓字、板眼标记、乐器/八度角标。
     - `graphic`：现代图形谱 — 音高域-时间轴泳道、几何图形与力度标注。
3. **Footer（极简页脚，44px）**：
   - 左侧：`Score Universal IR v2.0.0 · RULE_ID`；右侧：12 位短哈希 `ID: xxxxxxxxxxxx | Page 1 / 1`。

### 2.3 10 种记谱法的“简洁且完整”要素映射表

| 谱式 ID | 渲染轨道 | 画面完整保留的演奏要素 | 强制隐藏的冗余字段 |
| :--- | :--- | :--- | :--- |
| `cmn` | `staff` | 曲名、调号、拍号、速度、谱号、音高、升降号、时值、休止符、力度 | `_line`, `_fallback`, `sha256`, `sourceRefs` |
| `jianpu` | `jianpu` | 曲名、调号、拍号、速度、音级、高低八度点、增减时线、附点、歌词 | 同上 |
| `tab` | `tab` | 曲名、定弦、拍号、速度、弦序、品格、时值、技巧（`h/p///~`） | 同上 |
| `jianzipu` | `jianzipu` | 曲名、定弦、调式、左手指法、徽位、右手技法、弦序 | 同上 |
| `gongche` | `grid_symbol` | 曲名、调名、板眼、工尺谱字、八度 | 同上 |
| `gonggu` | `grid_symbol` | 曲名、锣鼓点名、速度、拟声字、乐器、时值 | 同上 |
| `figuredbass` | `staff` | 曲名、调号、拍号、低音音高、数字低音数字、时值 | 同上 |
| `neume` | `staff` | 曲名、调式、谱号、纽姆符型、音高群、拉丁歌词音节 | 同上 |
| `sargam` | `jianpu` | 曲名、Raga、Tala、速度、Swara 音名、八度、装饰音 | 同上 |
| `graphic` | `graphic` | 曲名、总时长、编制、图形类型、音域高低、时间跨度、力度 | 同上 |

### 2.4 AI 大模型“仅输出乐谱图片”的三重强制机制

1. **System Prompt 强约束（`IMAGE_ONLY_SYSTEM_PROMPT`）**：明确禁止输出裸 JSON、`<EV:...>` Token 或文本谱，要求所有乐谱结果必须调用 `scoreir_render_score_image`。
2. **Tool-Calling 级联渲染（`ai_image_tools()`）**：将 `create`、`translate` 与渲染合并为原子工具，工具返回值严格遵循 `schema/visual_output.schema.json`（只返回图片路径/MIME 与完整性摘要）。
3. **响应拦截与自动兜底（`AIResponseGuard.enforce_or_recover`）**：当检测到模型意外输出了裸 IR JSON 或 `<SYS:`/`<EV:` Token 时，自动拦截并在服务端静默渲染为 PNG/SVG 图片，确保最终用户永远只收到统一格式的乐谱图片。

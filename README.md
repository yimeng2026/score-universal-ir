# Score Universal IR

**任意乐谱 ⇄ 通用格式（无损）→ 统一乐谱图片，并可整库投喂大模型。**

零依赖 Python 参考实现。核心主张不是再造一种乐谱，而是定义一套**转换、保存、加工与呈现的规则**：

| 子系统 | 解决的问题 | 代码 |
| :--- | :--- | :--- |
| **A · 无损编解码** | 任意一种乐谱 ⇄ 通用 IR，双向可还原 | `scoreir/engine.py` + `rules/*.json` |
| **A+ · 乐理校验** | 证明谱子“对”，而不只是“没坏” | `scoreir/theory.py` |
| **B · AI 桥接** | 统一 token、语义锚点、训练语料、12 个可调用工具与改谱闭环 | `scoreir/bridge.py` + `toolserver.py` |
| **C · 统一图片输出** | IR → 版式统一的 PNG/SVG，约束模型只输出图片 | `scoreir/renderer.py` + `visual_spec.py` + `ai_output_guard.py` |
| **D · 入口层** | 文字 / MusicXML / 扫描件进得来，且只有合格的才入库 | `scoreir/omr/` |

## 各层如何衔接

```
任意来源（文字 / MusicXML / 扫描件）
        │  D: ingest —— 门禁：可编译 · 可往返 · 乐理成立
        ▼
任意乐谱文本 ──A: compile──▶ ScoreIR (surface + analysis + anchor)
                                   │
                    ┌──────────────┼───────────────┐
                    ▼              ▼               ▼
              B: tokenize     B: 训练语料      C: render
              /create /工具    JSONL           PNG / SVG
                    │              │               │
                    ▼              ▼               ▼
              AI 创作/转译    大模型微调      只把图片给用户
                    └──▶ A+ 乐理校验 ──▶ 再次进入 A / C ◀──┘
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

# A+：乐理校验
python -m scoreir.cli validate x.json --theory
python -m scoreir.cli theory x.json --strict-bars

# D：入口层（MusicXML / OMR / 入库门禁）
python -m scoreir.cli omr-status
python -m scoreir.cli musicxml scan.musicxml --out piece.txt
python -m scoreir.cli ingest scans/ --backend audiveris
python -m scoreir.cli ingest demo.musicxml --dry-run

# B：工具调用闭环演示
python examples/agent_loop.py
```

## A · 无损编解码：规则即数据

引擎里**没有任何谱式特判**。一种乐谱 = `rules/<id>.json` 一个声明式文件：

- `decoder`：`regex` / `vocab` / `composite` / `passthrough` 四种策略
- `encoder`：反向模板与逆映射
- `anchors`：跨谱式语义锚点模板
- `render`（可选）：视觉契约（`rendererKind`、`badgeLabel`、必填字段）

**新增第 N 种乐谱**：复制 `rules/_template.json`，填好上述字段，`rule-add` 即可，零代码改动。

已经用两条真实路径验证过：第 11 种「简谱」只加规则文件；第 12 种「钢琴大谱表」在规则里多写两个字段（`decoder.stack` 声明和弦分隔符、`line.voiceKey` 声明声部段标记），引擎与渲染分派都靠声明识别。

**“无损”的准确定义**（避免夸大）：

1. **字面层 100% 无损**：每个节点保留 `surface` 原字面、整行 `_line` 与来源 `sha256`，`compile → decompile` 逐行可还原；
2. **语义层渐进增强**：解码成功才补 `analysis`；失败自动落字面保底（`_fallback`），不会丢数据；
3. **不承诺**“还原成同一种声音”——减字谱只记动作、图形谱只给提示，一份谱对应多种演奏。

### 和弦与双声部（钢琴）

同一条正则跑 N 次就得到和弦，不需要任何和弦专用语法：

```text
# voice: rh
A4+C5+E5 d=1/2      →  stack: [{A4},{C5},{E5}]，anchor: chord=c.69-72-76
```

- `decoder.stack.separator = "+"`：纵向叠置，`midiList` 由各音派生，往返按同一分隔符拼回；
- `line.voiceKey = "voice"`：`# voice: rh/lh` 是**段标记**而非数据，后续事件归属该声部，反编译时原样还原；
- 渲染分派看 `render.rendererKind`，`grand` 走独立的 `render_piano.py`（双谱表、连谱号、时间比例对齐、符杠、加线、附点）。

## A+ · 乐理校验：证明“对”，而不只是“没坏”

往返逐字相等只能证明谱子没被改坏。`scoreir/theory.py` 补这一层，全部是可判定规则，零模型、零训练：

- **和声识别**：音级集合 → 三/七和弦 → 罗马数字级数。特征音必须齐——三和弦要根音与三音，七和弦还要七音。否则 `C-E-G` 会被“省略七音”读成 `C7`，`A-C-E` 会被“省略五音”读成 `C6`，整份小调谱都会被读成大调。
- **垂直切片按时间区间取，而不是按 onset 取**：右手长音持续三拍时，左手琶音的每个时间点都必须把它算进去，否则切片不完整、和弦识别全错。
- **声部进行**：外声部平行五/八度（只看外声部，同声部内部的平行排列是正常写法）、双手倒置。
- **终止式**：正格 / 变格 / 阻碍 / 半终止，按小节代表和弦的相邻关系判定。
- **小节时值**：超出拍号为错（`strict_bars=True`），不足为警告（弱起合法）。

对《十二月的雨》的判定：A 小调，第 35 小节识别为 `V7`（E7 带 D 自然音），第 36 小节 `i`，正格终止成立——与写作时的意图一致。全库 46 份跑完 0.1 秒。

## B · AI 桥接：让模型“听懂”不同乐谱

- **统一 token 词表**：`<SYS:> <RULE:> <EV:> <F:> <A:>`，所有谱式共享一套符号。
- **跨谱式语义锚点**：同一段 C 大调三音在五线谱 / 工尺谱 / Sargam / 简谱 / TAB 中都标注 `anchor=p.C4`，token 流里出现同一个 `<A:explicit=p.C4>` —— 这是“同时用不同乐谱训练”的机制。
- **JSONL 训练语料**：`corpus/train/` 下 6 类任务（compile / decompile / translate / continue / rule_induction / anchor_match），当前 **46 份谱料 / 11 种谱式 / 237 条样本 / 534 个 token**，配 `vocab.json`。
- **和弦压缩表示**：和弦不展开成 JSON，压成 `<A:chord=c.60-64-67>`；声部只在切换时发 `<V:rh>`，避免每行重复占 token。
- **创作接口**：`create` 在 IR 层生成并反编译为任意目标谱式；`mutate` 改单个节点并自动还原谱面，两者都写 `realizations`，不覆盖原谱。

### 工具调用闭环：改谱必须过验

`scoreir/toolserver.py` 把上述能力包成 11 个标准 function-calling 工具（`scoreir_list_rules` / `compile_text` / `decompile` / `validate` / `theory` / `mutate` / `create` / `render` / `import_musicxml` / `train_batch` / `edit_and_verify`）。

关键不是“能调”，而是 `scoreir_edit_and_verify` 把「编译 → 逐字往返 → 乐理校验 → 渲染」封成原子操作：

- 模型提交一版谱，校验不过就**拿不到通过回执**，只拿到 `{ok:false, stage, errors, hint}`；
- `hint` 可操作——哪个小节、超几拍、该删音还是该改时值，模型据此重写；
- 只有全部通过才返回 `sha256` 与图片路径。

工具定义与执行器是同一份代码，`bridge.ai_tools()` 直接复用，不存在两套需要同步的 schema。所有异常都被收敛成 `ok=false`，不会中断会话。

无损性因此由代码守住，不由模型的概率守住。

## C · 统一图片输出：简洁、完整、格式一致

### 统一版面

所有谱式共享同一套版式：固定画布 1400px、三段式结构（徽章 / 曲名与调拍信息 → 4 小节/行网格 → 极简页脚）、单一点缀色、页脚写入 12 位短哈希。末行小节自动撑满，避免右侧大片空白。

### 12 种渲染轨道的信息契约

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
| `piano` | `grand` | 双谱表、连谱号、谱号、调号、拍号、和弦叠置、符杠、加线、附点、力度 |

调试字段（`_line`、`_fallback`、`sha256`、`sourceRefs`、`provenance`）永不进入画面；`ir_sha256` 通过 PNG `tEXt` / SVG `<metadata>` 隐式保留，做到“画面极简 + 溯源无损”。

### 三重“只输出图片”约束

1. `IMAGE_ONLY_SYSTEM_PROMPT`：禁止裸 JSON、`<EV:...>` token、ASCII 谱；
2. `ai_image_tools()`：把创作/转译与渲染合并为原子工具；
3. `AIResponseGuard.enforce_or_recover()`：检测到模型泄露裸 IR 时，服务端静默渲染为图片。

### 输出格式与降级

- **SVG**：零依赖，始终可用，是参考后端。
- **PNG**：优先 Pillow；没有 Pillow 时自动调用本机 `inkscape` / `rsvg-convert` / `ImageMagick` 把 SVG 光栅化；全都没有才降级为 SVG，并在返回体标注 `degraded: true`。
- 字体：自动探测 Windows / macOS / Linux 中文字体，可用 `SCOREIR_FONT_BOLD` 等环境变量覆盖。

## D · 入口层：让谱子进得来

- **MusicXML 是解耦点**：所有 OMR、所有制谱软件（MuseScore / Sibelius / Finale / Dorico）、IMSLP 多数数字谱都吐它。吃下它就等于接上整个生态，不必绑定某一个识别引擎。
- **OMR 后端当子进程调**：`oemer` / `Audiveris` 只负责“图片 → MusicXML”。不把 torch 塞进本项目，也不绑 Python 版本，换引擎不影响下游。
- **三重门禁**：可编译 → 逐字往返且无字面保底 → 乐理成立（含小节超拍）。通过的进 `corpus/scores/`，不通过的进 `corpus/quarantine/` 并附具体原因，绝不污染语料。

```bash
python -m scoreir.cli omr-status                      # 哪些引擎装好了
python -m scoreir.cli musicxml scan.musicxml --out p.txt
python -m scoreir.cli ingest scans/ --backend audiveris
python -m scoreir.cli ingest demo.musicxml --dry-run   # 只体检不落盘
```

已覆盖：多声部（`<backup>`/`<staff>` 还原时间轴）、和弦（`<chord/>` 合并）、休止（结构化为 `rest` 节点而非落字面保底层）、附点与任意分数时值（以 `<duration>` 为准，不信 `<type>`）、调号（fifths → 调名）、`.mxl` 压缩包解包。

## 一首用这套系统写出来的曲子

`piano/december-rain.txt` 是《十二月的雨》：A 小调、3/4、Andante cantabile，
曲式 A–A′–B–A″–Coda（36 小节），A 段柱式三拍子、B 段转 C 大调走八分音符分解，
尾声收在 Am。它不是随机生成——调性、和声进行、旋律动机、织体都写在
`compositions/december_rain.py` 里，脚本只负责把和声符号展开成左手音型、校验每小节拍数，
再交给系统编译、往返、渲染：

```bash
python compositions/december_rain.py                    # 生成谱面文本
python -m scoreir.cli compile corpus/scores/piano/december-rain.txt --system piano --out corpus/ir/piano__december-rain.json
python -m scoreir.cli validate corpus/ir/piano__december-rain.json
python -m scoreir.cli render corpus/ir/piano__december-rain.json -o images -f png
```

## 目录结构

```text
rules/                 12 种记谱法规则 + _template.json（零代码扩展模板）
scoreir/
  model.py             IR 数据模型
  engine.py            A：规则加载、编译、反编译、往返校验
  theory.py            A+：和声识别、终止式、声部进行、小节时值
  bridge.py            B：token、锚点、语料、创作
  toolserver.py        B：12 个 function-calling 工具与改谱闭环
  omr/                 D：MusicXML 解析、OMR 后端适配、导入门禁
    musicxml.py        MusicXML → 字面谱文本
    backends.py        oemer / Audiveris 子进程 + file 后端
    ingest.py          批量导入与三重门禁
  visual_spec.py       C：统一视觉规范与各谱式完整性契约
  renderer.py          C：PNG / SVG 渲染引擎
  render_piano.py      C：大谱表后端（双声部、和弦、符杠、加线）
  ai_output_guard.py   C：仅输出图片契约与拦截器
  cli.py               主 CLI
  cli_render.py        独立渲染 CLI
schema/                rule / ir / visual_output / rule_render_extension
corpus/scores/         原始谱料（字面层源，46 份）
corpus/quarantine/     未过门禁的外部谱（附拒绝原因，不参与训练）
corpus/sources.json    每份谱料的来源与许可
corpus/expand.py       批量写入新谱料并登记许可
compositions/          创作脚本（可复现的音乐决定）
corpus/ir/             编译产物
corpus/alignments/     跨谱式语义对齐
corpus/train/          JSONL 语料 + vocab + prompt + tools
examples/              5 种谱式样例 bundle、实测渲染图、agent_loop.py 闭环演示
tests/                 渲染器、拦截器、真实语料回归测试
docs/                  设计与改进方案
```

## 测试

```bash
python -m unittest discover -s tests -v
```

覆盖：各谱式 SVG/PNG 渲染、调试字段剥离、旧式 `key/value` 头节点兼容、无小节线自动分小节、规则 `render` 段覆盖、AI 拦截与自动兜底；
以及和弦栈解码 / 声部归属 / 和弦锚点 / 改和弦后重新编码 / 全库往返 / 许可清单完整性 / 大谱表双谱线与谱号字形 / 和弦符头字距（二度错列、三度不相交、符干贯穿）。

新增三组：**乐理**（七和弦不得吞并三和弦、A-C-E 不得读成 C6、长音必须进入后续切片、平行五度、双手倒置、超拍的严格/宽松两种口径、真曲终止式）、**入口**（和弦合并、休止结构化、调号与变化音、`<duration>` 优先于 `<type>`、`.mxl` 解包、好谱入库与坏谱隔离）、**工具**（function-calling 格式、单一 schema 来源、坏稿必须被拒、回执哈希随版本变化、非法 JSON 不抛异常）。共 64 项。

## 边界

- 当前解决**字符 / 结构层**。手写稿、异体字、图形谱的逐点保真需要把图像作为 `sources` 挂载，由 OMR/版面识别器输出同样的 token 接入适配器。
- OMR 识别本身不在本仓库内：`oemer` 需要 torch、`Audiveris` 需要 JDK，两者都是外部依赖。当前环境两者均未安装，`ingest --backend file` 可直接吃 MusicXML；装好引擎后同一条管线即可处理扫描件，代码无需改动。
- 乐理校验是**规则层**，判断“是否有明显错误”，不判断风格好坏。经过音、延留音可能被读成七和弦的延伸音——技术上不算错，但别把它当作配器的依据。
- “任意一种乐谱”靠**规则可插拔**，不是内置 12 种就封顶。
- 大谱表目前覆盖单音、和弦（含二度错列与符干贯穿）、两行谱表与基本符杠；跨谱表连线、踏板、装饰音、多声部对位（>2 声部）尚未实现。
- 外部谱料批量入库前，按 IMSLP / OpenScore(CC0) / KernScores 各自许可过滤，并在 `sources` 中登记来源与 `sha256`。

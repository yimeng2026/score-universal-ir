# Score Universal IR

**任意乐谱 ⇄ 通用格式（无损）→ 统一乐谱图片，并可整库投喂大模型。**

零依赖 Python 参考实现。核心主张不是再造一种乐谱，而是定义一套**转换、保存、加工与呈现的规则**：

| 子系统 | 解决的问题 | 代码 |
| :--- | :--- | :--- |
| **A · 无损编解码** | 任意一种乐谱 ⇄ 通用 IR，双向可还原 | `scoreir/engine.py` + `rules/*.json` |
| **A′ · 宏指令** | 把逐音符平铺压成声明式宏，同样的曲长只写十分之一的 token | `scoreir/macro.py` |
| **A+ · 乐理校验** | 证明谱子“对”，而不只是“没坏” | `scoreir/theory.py` |
| **A++ · 跨文化乐理** | 古琴、工尺、Sargam 的规矩写进 JSON，引擎不认识这些谱式 | `scoreir/theory_rules.py` + `theory_rules/*.json` |
| **B · AI 桥接** | 统一 token、语义锚点、训练语料、17 个可调用工具与改谱闭环 | `scoreir/bridge.py` + `toolserver.py` |
| **B′ · 骨架-填充** | 先生成曲式骨架，再**并行**逐块填充；单次生成量不受上下文长度约束，墙钟时间也不随块数线性增长 | `scoreir/skeleton.py` |
| **C · 统一图片输出** | IR → 版式统一的 PNG/SVG，约束模型只输出图片 | `scoreir/renderer.py` + `visual_spec.py` + `ai_output_guard.py` |
| **C′ · 版面内核** | 弹性时值间距、符杠斜率、每行 2–5 小节、A4/Letter 多页 | `scoreir/spacing.py` + `paginate.py` + `pdfmerge.py` |
| **C″ · 表情层** | 圆滑线 / 连音线 / 发卡线 / 呼吸点：先成为数据，再画成曲线 | `scoreir/expression.py` + `render_piano.py` |
| **C‴ · 产物审计与调参** | 把「看着不对」变成可数的缺陷，再以缺陷为损失搜参数 | `scoreir/audit.py` + `loop.py` |
| **C⁗ · 提案循环** | 模型提案、审计判决、台账记忆；每份提案必须可证伪 | `scoreir/propose.py` + `llm.py` |
| **E · 两档方案** | 普通用户零依赖离线 / 改造后用户接模型，**共用同一套判定器** | `scoreir/profiles.py` |
| **D · 入口层** | 文字 / MusicXML / 扫描件进得来，且只有合格的才入库 | `scoreir/omr/` |
| **C⁵ · 语义审计** | 读谱面文本，判连音线 / 换气 / 力度的意思 | `scoreir/audit_sem.py` |
| **F · 曲类档位与结构审计** | 不同篇幅 / 内容 / 风格 / 种类各有一套结构与尺子；判据默认全关 | `scoreir/forms.py` + `structure.py` |

## 各层如何衔接

```
任意来源（文字 / MusicXML / 扫描件）
        │  D: ingest —— 门禁：可编译 · 可往返 · 乐理成立
        ▼
任意乐谱文本 ──A: compile──▶ ScoreIR (surface + analysis + anchor)
        │                          │
        │  A′: expand-macro        ┌──────────────┼───────────────┐
        │  （编译前文本级展开）      ▼              ▼               ▼
        │                     B: tokenize     B: 训练语料      C: render
        │                     /create /工具    JSONL          PNG / SVG / PDF
        │                          │              │               │
        │                          ▼              ▼               ▼
        │                     AI 创作/转译    大模型微调      只把图片给用户
        │                          └──▶ A+ / A++ 乐理校验 ──▶ 再次进入 A / C ◀──┘
        └── B′: skeleton ──▶ 分块填充 ──▶ assemble（接缝校验）──┘
```

- **A 产出 IR，B 消费 IR，C 呈现 IR**。三者共用一份 `IRBundle`，互不越界改写谱面。
- 渲染是**只读**操作：任何图片都可以由 IR 重新生成，IR 本身不因出图而改变。

## 两种用法：普通用户 / 改造后用户

```bash
python -m scoreir.cli profile            # 两档契约并排看
python -m scoreir.cli profile enhanced   # 看当前环境能不能用进阶档
```

| | 普通用户 `plain` | 改造后用户 `enhanced` |
|---|---|---|
| 谁用 | 只想把谱子做出来的人 | 愿意接一个 OpenAI 兼容端点的人 |
| 依赖 | Python 3.10+，零第三方依赖、零网络、零密钥 | 一份密钥 + 出网 |
| 可复现 | **字节级**：同输入 → 同 SVG/PDF | 不保证字节级，保证**可判**：每次产出过同一套判定器 |
| 提案来源 | 确定性占位器 | 模型（强制附预言） |
| 骨架填充 | 确定性 / 人工提供 | 模型并行填充 |
| 成本 | 0 元，离线 | 按 token 计费，轮数/token/超时都有硬上限 |

**关键设计：两档共用同一个判定器。** `enhanced` 不是「另一套真相」，它只是在 `plain`
之上多了一个提案源；`audit`、测试门禁、页数承诺对两档完全一致。判据一旦分叉，进阶段的
产物就只好看、不好验。

**没有密钥时不许假装在用模型。** `enhanced` 找不到密钥会**明确降级**为 `plain` 并打印原因，
而不是静默跑占位器——静默降级两头都以为自己没问题。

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

# F：曲类档位与结构审计
python -m scoreir.cli forms
python -m scoreir.cli structure corpus/scores/piano/invention-c.txt
python -m scoreir.cli structure corpus/scores/piano/blues-12.txt --json

# A+：乐理校验
python -m scoreir.cli validate x.json --theory
python -m scoreir.cli theory x.json --strict-bars

# A++：跨文化乐理（古琴徽位 / 工尺板眼 / Sargam 旋法 / Tala 周期）
python -m scoreir.cli theory-rules corpus/scores/sargam/aroha.txt --system sargam

# A′：宏指令（pattern / motif_ref / repeat），只写意图，音符由引擎展开
python -m scoreir.cli expand-macro examples/macro-demo.txt --system piano

# B′：骨架-填充
python -m scoreir.cli skeleton plan examples/skeleton-demo.txt -o artifacts/blocks
python -m scoreir.cli skeleton assemble examples/skeleton-demo.txt artifacts/blocks -o out.txt

# 并行填充 + 拼接一条龙（--worker 指向你自己的模型调用；默认是确定性占位填充器）
python -m scoreir.cli skeleton run examples/skeleton-demo.txt --worker mypkg.fill:block -j 4 -o out.txt

# C′：出版级分页（A4 / Letter / 横向，PNG 集 + 多页矢量 PDF）
python -m scoreir.cli render-pages x.json -o out_pages --page A4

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
- **隐伏五/八度与导音未解决**：判为 `infos` 而不是 `warn`——两声部钢琴织体里双手同向跳八度是常规写法，只有 ≥3 声部（真对位）才值得提。
- **终止式**：正格 / 变格 / 阻碍 / 半终止，按小节代表和弦的相邻关系判定。
- **小节时值**：超出拍号为错（`strict_bars=True`），不足为警告（弱起合法）。
- **高阶和声**：九 / 十一 / 十三和弦（特征音必须齐，只有五音可省）；功能标记给出副属（`V/V`、`V7/ii`）、同主音借用、拿波里六和弦（`N6`）。
  判据是「**该级数应有的和弦性质**」，不是「根音在不在音阶里」——否则 `V/vi` 会被写成 `V/VI`（把目标级数当成大三和弦了），本调的 `V7` 会被误报成借用和弦。
- **宏观曲式**：`metadata.form` 可写成 `A(8)-B(8)-A'(8)` 或列表；高潮位置应落在黄金分割窗口 `GOLDEN_WINDOW=(0.55, 0.72)`，只在 ≥8 小节时提示（三小节的练习曲没有“高潮”可言）。

对《十二月的雨》的判定：A 小调，第 35 小节识别为 `V7`（E7 带 D 自然音），第 36 小节 `i`，正格终止成立——与写作时的意图一致。高潮在第 21 小节 = 58.3%，落在黄金分割窗口内。全库 49 份跑完 0.1 秒。

## A++ · 跨文化乐理：乐理即数据

西洋和声的规则写在代码里还算合理，但**古琴的徽位、工尺的板眼、Sargam 的旋法**不能继续往 `theory.py` 里堆分支——那不是通用，是把 12 种谱式焊死在引擎里。

`theory_rules/<id>.json` 用 7 种通用形状描述任一种乐理：

| `checks[].kind` | 判什么 |
| :--- | :--- |
| `degreeRange` | 音级范围（Sargam 只有 1–7 级） |
| `scaleSet` | 某调式允许哪些音级（Bhoopali 没有 Ma 与 Ni） |
| `moves` | 相邻音级的合法走法（Yaman 上行绕开 Pa） |
| `strongBeat` | 偏音不得落在强拍（清角 / 变宫） |
| `range` / `maxLeap` | 物理约束（琴弦音域、徽位跨度） |
| `cycle` | 节拍周期（Teentaal 16 拍一轮，全曲必须是整数倍） |

两个来自真实谱料的约定，不写进代码就会一路错下去：

- **`scaleStep = 0` 表示「这一格没有音高」**。工尺的「板」「眼」是节奏标记，不是「第 0 级音」，否则每个板眼都会报越界。
- **级数跨度按八度环绕**。简谱 `1 → 7` 是下行邻音，跨 1 级而不是 6 级，所以 `maxLeap` 要 `wrap: true`。

规则文件坏掉不会中断流水线：读不动的 JSON 直接跳过，未知 `kind` 忽略。`_template.json` 是照抄就能用的骨架。

## A′ · 宏指令：让一次输出装得下更多

16 小节阿尔贝蒂伴奏逐音符展开是 128 行，模型写到 64 小节就开始截断。解法不是让模型写得更快，而是让**表示层更密**：

```text
%pattern id=p1 template=alberti_bass chords=C,Am,F,G7 bars=4 voice=lh
%motif   id=m1 notes=C5:1,E5:1,G5:2
%motif_ref motif=m1 transpose=2 variation=sequence times=3 voice=rh
%repeat  bars=1-4 times=2
```

一条宏 = 一个确定性展开函数。`variation` 支持 `retrograde`（逆行）/ `inversion`（倒影）/ `diminution`（减时）/ `augmentation`（增时）/ `ornament`（加花）/ `sequence`（模进）。

关键在于**展开发生在编译前（文本级）**：

- 展开结果与手写谱面**完全同构**，引擎不需要任何宏专用分支；
- 宏指令在字面层原样保留，`compile → decompile` 仍逐字相等（字面 sha256 与展开 sha256 各存一份）；
- 没写宏的谱走快速通道，一个字节都不动。

实测压缩比 **6.3–6.6×**。跨小节的长音会被自动拆段并标 `tie`——注意标记打在**前一段**上，因为 `tie` 的语义是“本音连到下一个音”。

## B · AI 桥接：让模型“听懂”不同乐谱

- **统一 token 词表**：`<SYS:> <RULE:> <EV:> <F:> <A:>`，所有谱式共享一套符号。
- **跨谱式语义锚点**：同一段 C 大调三音在五线谱 / 工尺谱 / Sargam / 简谱 / TAB 中都标注 `anchor=p.C4`，token 流里出现同一个 `<A:explicit=p.C4>` —— 这是“同时用不同乐谱训练”的机制。
- **JSONL 训练语料**：`corpus/train/` 下 6 类任务（compile / decompile / translate / continue / rule_induction / anchor_match），当前 **56 份谱料 / 11 种谱式 / 263 条样本 / 679 个 token**，配 `vocab.json`。
- **和弦压缩表示**：和弦不展开成 JSON，压成 `<A:chord=c.60-64-67>`；声部只在切换时发 `<V:rh>`，避免每行重复占 token。
- **创作接口**：`create` 在 IR 层生成并反编译为任意目标谱式；`mutate` 改单个节点并自动还原谱面，两者都写 `realizations`，不覆盖原谱。

### 工具调用闭环：改谱必须过验

`scoreir/toolserver.py` 把上述能力包成 17 个标准 function-calling 工具：
`scoreir_list_rules` / `compile_text` / `decompile` / `add_rule` / `validate` / `theory` / `theory_rules` /
`mutate` / `create` / `render` / `render_pages` / `expand_macro` / `skeleton_plan` / `skeleton_assemble` /
`import_musicxml` / `train_batch` / `edit_and_verify`。

关键不是“能调”，而是 `scoreir_edit_and_verify` 把「编译 → 逐字往返 → 乐理校验 → 渲染」封成原子操作：

- 模型提交一版谱，校验不过就**拿不到通过回执**，只拿到 `{ok:false, stage, errors, hint}`；
- `hint` 可操作——哪个小节、超几拍、该删音还是该改时值，模型据此重写；
- 只有全部通过才返回 `sha256` 与图片路径。

工具定义与执行器是同一份代码，`bridge.ai_tools()` 直接复用，不存在两套需要同步的 schema。所有异常都被收敛成 `ok=false`，不会中断会话。

无损性因此由代码守住，不由模型的概率守住。

## B′ · 骨架-填充：一次写不完就分块写

长篇一次生成必然截断。分块不是把文本切开那么简单——块与块之间的接缝才是出事的地方：

1. **块不跨段**。跨段的块没有统一调性，填充时必然串味（A 段 C 大调的和声进行推进到 B 段的 G 大调里，写出来的旋律两边都不像）。
2. **按声部数小节线**。两个声部的块各有 4 条 `|`，是 4 小节不是 8 小节。数错了接缝校验就全失效。
3. **拼接必须保留 `# voice:` 段标记**。丢了它，第二块会接在第一块右手后面，整曲错位。

`assemble` 因此做三件事：每块每声部小节数是否等于任务书 → 块数是否与骨架一致 → 拼起来的谱子在乐理上是否成立。少写一小节会得到「第 2 块（lh）写了 3 小节，任务书要求 4 小节」而不是一句“校验失败”。

### 并行：块的独立性就是前提

分块本来是为了绕开上下文长度，但 40 块串行调模型同样慢。**块之间不共享任何上下文**，所以它们天然可以同时跑：

- `fill(sk, worker, max_workers=, retries=)` 用线程池跑。worker 通常是网络调用，线程就够——换成进程还得把整块谱面序列化一遍，反而更慢。
- 结果按 `task.index` 收集，**不按完成先后**。谁先跑完都不影响拼接顺序。
- 一个块抛异常只记在它自己的 `FillResult.error` 上，其余块照常跑完；最后由 `assemble` 报「第 3 块填充失败：RuntimeError: 429」。失败块不会被当成空块静默拼进去。
- `run()` 把填充与拼接合成一条，并报告 `speedup = 各块耗时之和 / 墙钟时间`。6 块各 80ms 的模拟调用：串行 484ms → 4 路 164ms。

## B³ · 动机统计：把「连贯」变成可数的数字

长曲散架，几乎从来不是因为写得少，而是因为**材料太多**：一段一个新主题，听起来像
二十首曲子拼在一起。判断连贯与否，靠耳朵说「挺顺的」没有约束力，所以 `scoreir/motifs.py`
把它数出来：

```bash
python -m scoreir.cli motifs corpus/scores/piano/evening-star.txt
# evening-star.txt  sigh 原型32/模进121/碎片228/倒影80 · call 原型6/模进12/碎片3/倒影8 · 覆盖 196/212 小节 = 92%
```

三条纪律：

* **四种形态分开数。** 混在一起的总数没有信息量 —— 任何下行级进都算「叹息」，
  那样一首音阶练习曲的连贯性也能刷到满分。原型（陈述）、模进（移调展开）、
  碎片（节奏减值）、倒影（问答）是四种不同的展开手法，各数各的；
* **先判节奏，再判方向。** 倒影是**旋律变形**，它保留原型的节奏；一串八分音符的上行
  级进不是「叹息的倒影」，它是跑动。原先先判方向后判节奏，《长庚》的倒影数被数到 194
  ——一首音阶练习曲能刷满分。改成先判节奏之后：倒影 194 → 80，碎片 116 → 229，这才
  对得上耳朵听到的东西；
* **覆盖率的分母是小节总数。** 写八小节出现三次，和写九十小节出现三十次，
  密度完全不同，而后者才是长篇该有的样子。

同一把尺子量四部作品：《长庚》212 小节覆盖 92%、密度 2.3 处/小节；《夜航》92 小节
94%、2.1；《琉璃夜》50 小节 86%、1.6；《十二月的雨》77 小节 75%、1.0。「再来一次 A 段」
会让覆盖率升、模进与碎片掉；「一段一个新主题」会让覆盖率掉。两条一起才锁得住「长而不散」。

## C · 统一图片输出：简洁、完整、格式一致

### 统一版面

所有谱式共享同一套版式：固定画布 1400px、三段式结构（徽章 / 曲名与调拍信息 → 小节网格 → 极简页脚）、单一点缀色、页脚写入 12 位短哈希。末行小节自动撑满，避免右侧大片空白。

### 版面内核：不按固定 4 小节切，也不按事件数均分

两条刻谱惯例，靠肉眼很难量化，写错却一眼就看得出来：

**弹性时值间距**。人眼对“更长的音”要求的额外宽度是**对数**增长的：

```text
W(d) = 1 + 0.65 · log2(d / d_min)      全音符 = 十六分音符的 3.6 倍，不是 16 倍
```

多声部先压成**共享时间列**（不是按事件队列），再用注水法分配，保证每列不小于最小间距。空间真的不够时（一小节塞 16 个十六分音符、可用宽度只有 100px）就整体等比压缩 —— 宁可挤，也不能把音符摊到小节线外面去；真正的解法在上游，让密集小节占更宽的位置。

**系统分组**。每行 2–5 小节，按小节权重分配宽度：密集小节宽、全音符小节窄。收尾避免“最后一行只剩 1 小节”，从上一行借一小节过来。

**符杠斜率**。由组内首尾符干端点决定，总落差 ≤ `min(1.5 线距, 水平距离/4)`；同音高时也给 2px 固定斜度，否则同音反复显得呆板。符干端点必须落在符杠这条直线上，不能各自按“延伸 40px”拍脑袋。

### 字形锚点与字号：一个 `+5` 骗不过三个字形

调号与临时记号都是把符号字体的字形当文本画，`y` 是**基线**，不是视觉中心。原先三种字形
共用一个 `+5` 的平移：♯ 和 ♮ 上下对称，♭ 的圆腹只占下半截 —— 同一个数必然一头偏，
实测升号偏高 1.4px、降号偏低 1.8px。现在按字形各给偏移（♯/♮ 6.4px，♭ 3.2px，按字号等比缩放）。

字号更隐蔽：18px 的 ♯ 墨迹只有 12.25px 高，正好一个谱间，跟符头一样大。刻谱惯例里它该
跨一个半谱间（两条横杠之间隔一个间，上下各再探出半个），所以字号按谱间定（26px → 1.50 个
谱间），调号的横向步进和临时记号的左移量都跟着字号走，不再写死 12 与 14。

这类问题审计器抓不到 —— 它只判「压没压住」，不判「好不好看」。所以判据放在测试里：
调号每个位置由「底线字母 + 半格数」反推的字母必须与升降号顺序表一致（纯乐理，不碰字体），
渲染出来的字形视觉中心必须落在标准音级上（±1px，用实测度量反推）。

### 表情层：先成为数据，再画成曲线

`scoreir/expression.py` 只做「字面 → 跨度」，纯函数、不认识渲染；渲染器只消费跨度。这样同一份记号既能画图，也能给 MIDI 试听（呼吸点、rubato）。

| 记号 | 配对规则 |
| :--- | :--- |
| `slurStart` / `slurEnd` | 栈式配对，支持嵌套；没写结束记号则兜底到最后 |
| `tie` | 找后面第一个同音高事件 |
| `cresc` / `dim` / `hairpin` | 到 `hairpinEnd` 收口；忘了收口就由 `phrase` 边界或声部末尾兜底，不会一直拖到曲末 |

画的时候有三个坑：

- **二次贝塞尔的实际峰值只有控制点偏移的一半**。直接把目标高度当控制点偏移，画出来的弧线只有设定值的一半高——两小节长的圆滑线会被压成一条几乎水平的直线。
- **圆滑线该往上还是往下**：先保证弧线留在本行谱表里（音符在下半部就只能往上画），再看符干方向与“高音谱表偏上、低音谱表偏下”的外侧偏好。以前只看符干，为了避开符干又被整体推到谱表外，整行圆滑线全挤在同一高度。
- **跨系统要切成逐行段**：前半句画到行尾、后半句从行首接着画；每段必须取**自己那一行**的谱表高度，否则后半句会按前一行的 y 画到页面外。发卡线的开口宽度按整体进度插值，跨行时两边接得上。

### 出版级分页与零依赖矢量 PDF

`render-pages` 按 A4 / Letter / 横向的页面预算把系统分页，输出 PNG 集 + 多页 PDF。PDF 不用 Pillow（本机装不了），而是让 Inkscape 导出**矢量** PDF 再在对象层合并：

- 重新编号对象、解析 `/Length` 的**间接引用**（`/Length 15 0 R` 直接当字节数会把流截掉末字节，解压时报 `incomplete or truncated stream`）；
- 展开 `/ObjStm` 压缩对象、重算 xref；
- **跳过原文件的 `/Pages` 对象**，否则页树 `/Count` 与实际页数矛盾（2 页却声明 1）。

结构自检不靠“某软件能不能打开”，直接验对象图：每个 `n 0 R` 都能解析到真实对象、`/Count` 与 `/Kids` 一致、每页 `/Parent` 指回页树、内容流可解压。矢量 PDF 放大不失真，打印直接用。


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

## C‴ · 审计与调参：把「看着不对」变成可数的缺陷

```bash
python -m scoreir.cli audit examples/rendered_scores/december-rain-v4 -v
python -m scoreir.cli tune corpus/ir/piano__december-rain-v4.json --apply
```

版面的每一次修正以前都靠人眼。这不是手感问题，是**没有判定器**：495 项测试锁住了符号层
（小节拍数、往返无损、曲式段数、分页均衡），却一条也没锁住像素层。所以「弧线把小节号切成
两半」这种缺陷会一路通过测试、通过评审、推上仓库 —— 第四稿真的这么推上去过三处。

`scoreir/audit.py` 直接读**交付的 SVG**（不是渲染器的内部结构），把墨迹分成符头 / 弧线 /
小节号 / 谱表 / 加线 / 符干，然后数九类几何缺陷：

| 缺陷 | 判定 | 严重度 |
|---|---|---|
| 符头相撞 | 两个符头外框相交 > 2 px² | 硬 |
| 记号压符头 | 临时记号 / 休止符与符头相交 | 硬 |
| 弧线扎进音符 | 弧线取样点落进符头外框（端点除外） | 硬 |
| 小节号被弧线切开 | 取样点到字身 < 3px | 硬（相交）/ 警告（贴近） |
| 系统墨迹过近 | 相邻两行墨迹间隙 < 8px | 警告（负值算硬） |
| 加线过多 / 跨度异常 / 页底空 | 几何阈值 | 警告 |

两个实现上的坑，都写成了测试：

- **弧线必须取样，不能用外框。** 一条跨三小节的长弧，外框横跨整行、纵跨整个拱高，
  拿小节号去比外框等于「只要在这行的拱高区间里就算撞上」，会把没碰到的地方全报成硬缺陷。
- **必须查存量成品，不只查本次改动的成品。** 渲染器改坏时，上次提交的 PDF 不会自己变红。

审计**不判「好听」和「好看」**：弧线是否盖住了正确的乐句、织体选得对不对，这里一律不管。
那些维度没有判定器，硬凑一个代理指标只会让系统学着刷分 —— 把 warning 刷成零，曲子写死。

`scoreir/loop.py` 以缺陷数为损失做坐标下降。损失是**字典序**的：先消硬缺陷，再压警告，
最后才比「拱高均值」—— 最后一项是反对票，防止搜索把弧线压成直线，谱面「合规但难看」。
同分一律回滚，否则会在等分平台上来回横跳，停在一个说不出理由的位置。

三道护栏：渲染抛异常作废；**页数变化作废**（「三页」是对外交付的一部分，不能为省 4px
留白变成四页）；搜完跑 495 项测试，不绿则全部回滚。

实测（第四稿）：62 组常数 3 秒评估完，硬缺陷 3→0，拱高均值 30.57→34.75 px。
同一个搜索在常数已经最优时会明确输出「没有找到严格更好的组合，不动」—— 收敛即停止，
不会为了交出改动而改动。

### 提案层：让模型提，不让模型判

```bash
python -m scoreir.cli propose corpus/ir/piano__december-rain-v4.json --rounds 8
```

`scoreir/propose.py` 把「模型设计 → 自我评价 → 循环」拆成三件不同的事：

| 角色 | 由谁做 | 为什么不能换 |
|---|---|---|
| 提案 | 模型 | 它能读懂「这一句该连起来」，搜索读不懂 |
| 判决 | `audit` | 模型看自己的东西给的分，衡量的是自洽，不是对错 |
| 记忆 | 台账（JSONL） | 上一条对话会滚走，台账不会 |

**每份提案必须能被证伪。** 提案强制带一个 `expected`：预言这次改动会让哪个指标、朝哪个方向、
变多少。跑完立刻比对：

```
预言 serious −1，实测 0  （绝对量从 0 变到 0）  →  命中
预言 serious −1，实测 3  →  落空
```

预言连续落空的提案方，它的「理由」就不该再被采信。这是把自我评价变成可测量值的唯一办法 ——
不测它，就只能信它。另外，预言「零变化」一律**不计入**命中率：它不可能错，也就什么都没证明；
不排除它，自评能靠一堆废话刷到 100%，看起来特别可靠。

四道闸门：

1. **结构闸**：字段不全、参数名不认识、值越出刻谱惯例区间 → 直接拒，连渲染都不做。
2. **贴边闸**：值贴着区间边界（2% 内）→ 拒。贴边不是「找到最优」，是「最优在区间外」——
   该改的是边界和它的理由，不是值。
3. **重复闸**：同一状态上试过的组合不再试。没有这一闸，模型会在两个值之间来回跳，
   日志刷满而谱面不动 —— 这就是「混乱」的具体形态。
4. **边际闸**：改善低于可见阈值（0.8px，约 0.07 mm）→ 拒。看不见的改善等于没改善。

还有一条是给模型特设的：**拱高只作地板，不作目标**。`loop.py` 把拱高当字典序的第三项，
那是因为它的候选是手挑的有限网格；模型不一样，只要给它一个可优化的连续方向，它就会一路推到
上限，换来一堆肉眼分辨不出的「改进」。所以提案层的损失是**约束满足**（缺陷清零 + 拱高不低于
地板），不是分数最大化。

这也解释了「边际收益为什么会衰减」。在**固定**的判据集合里做优化，收益必然递减到零，这是数学，
不是方法问题。所以循环的产出不是「一组更好的常数」，而是 **常数 + 判据** 这一对：判停时它不说
「继续跑」，而说「这套判据里已经到顶，要更多改进只能新增判据」。九类判据各有触发样本
（`tests/test_audit.py` 的 `FIXTURES` 会盯着这张表），零命中说明这张谱没这类问题，
不说明检测器漏 —— 这两件事必须分开，否则「覆盖率高」会变成自我安慰。

### 接模型：密钥池与降级

```bash
python -m scoreir.cli propose corpus/ir/piano__december-rain-v4.json --profile enhanced
```

`scoreir/llm.py` 是一个 OpenAI 兼容客户端 + 多密钥池，架构取自参考仓库
`bloombloomgarden` 的 `provider-pool.ts`（借架构，不借代码）。它解决的正是"手上有几把
key，任何一把都可能坏"这件事：

- **401 永久拉黑**：这把 key 已经死了，再试只是把配额烧在必然失败的重试上。
- **429 / 5xx / 超时指数退避**：坏 key 不会被反复选中。
- **按（在途数 → 累计失败数）挑 key**，不是简单轮询：并发时轮询会把压力全压到同一把 key。
- **某些模型不接受 `temperature`**（claude / kimi 系在兼容网关上常见），主动省略而不是传 0。
- **空回复按失败计**：HTTP 200 + 空正文是网关的常见故障，当成功的话解析层会拿到空串去猜。

**端点跟着 key 走，不是一个全局 baseUrl。** 手上"有几个 API"的现实形态是异构的：
不同中转站、不同厂商、`/v1` 与裸域混着、模型名各不相同。用一个全局端点去问所有 key，
别家的 key 会被发到这一家，回来的是 `401 Invalid token` —— 看起来像"这把 key 坏了"，
实际是"请求发错了地方"。这类错最难查，因为它和真的鉴权失败长得一模一样。

```json
{
  "model": "gpt-5.5",
  "providers": [
    {"name": "站A", "baseUrl": "https://a.example/v1", "model": "a-model", "keys": ["sk-...", "sk-..."]},
    {"name": "站B", "baseUrl": "https://b.example/v1", "keys": ["sk-..."]}
  ]
}
```

老写法 `{"baseUrl": "...", "apiKeys": [...]}` 仍然有效，会被折成同一网关上的一组条目。

### 体检：先弄清哪把能通

```bash
python -m scoreir.cli llm-check
```

```
逐把体检 4 个 API（串行、每把只试一次，避免触发网关惩罚）
  key1  sk-Xkt…len51  api.relayrouter.app   密钥无效   401   833ms
  ...
可用 0/4 把
```

六七个 API 在手时，最耗时间的不是写代码，而是搞不清"哪一把活的、哪一把地址错了"。
跑整条流水线再猜要几分钟，体检十几秒。它**串行、每把只试一次**，因为网关对"多次无效
token"是累加惩罚的 —— 并发探活等于自杀。判定分档：`密钥无效` / `地址不对`（404，
通常是 `/v1` 漏了）/ `不是 API（返回网页）`（拿 200 但回 HTML）/ `被限流` / `连不上`。

**探活判的是鉴权，不是"模型答得好不好"。** 这一条踩过：推理模型（gpt-5 / claude-opus 系）
会把小预算全花在思考上，`finish_reason=length`、正文为空。第一版把它归进"空回复"，
一次体检把 15 把健康 key 里的 4 把判成坏的 —— **罚错了对象**：健康 key 进了冷却，而
真正该改的 `max_tokens` 没人动。同理，真正跑提案时给 600 token 会得到空正文，看起来
像网关故障，实际是预算不够（`--max-tokens`，默认 2000）。

安全：密钥只从**仓库之外**读取（`~/.scoreir/keys.json` 或 `SCOREIR_LLM_KEYS`），
快照与日志一律只出掩码，`Slot.__repr__` 也不含明文。`.gitignore` 已经把
`.env` / `keys.json` / `*.key.json` 挡住 —— 这个仓库有过一次「PAT 明文进 git 历史」，
不能有第二次。

## C⁵ · 语义审计：判意思，不判像素

几何判据（C‴）能说"两个符头咬在一起"，判不了这些：

- 一条圆滑线跨过了换气点 —— 同一个位置同时要求"呼吸"和"不许断"；
- 连音线的两端之间隔着一个休止 —— 一个要求声音不断，一个要求声音断；
- 渐强线推到最后没有落点 —— 演奏者只能猜；
- 圆滑线两端落在整小节休止上 —— 给没有音的地方连线。

这些错都能渲染出**完全合法**的 SVG：每个坐标都对，只是含义自相矛盾。所以几何审计给
它们零分，而提模型来改也没有意义 —— 模型说什么都对，判定器验不了。这一层就是补那个
判定器。

```bash
python -m scoreir.cli sem corpus/scores/piano/glazed-night.txt -v
```

它读**谱面文本**，不读渲染结果：语义的真相在数据里，不在像素里。十九条判据：

| 判据 | 严重度 | 判什么 |
|---|---|---|
| `tie_across_rest` | 硬 | 连音线后面紧跟休止 |
| `tie_wrong_pitch` | 硬 | 两端没有共同音高（含和弦部分延续） |
| `tie_dangling` | 硬 | 写了 tie，但这是声部最后一个事件 |
| `slur_single_note` | 硬 | 圆滑线起止在同一个音上 |
| `slur_on_rest` | 硬 | 圆滑线两端是休止 |
| `slur_across_phrase` | 警告 | 圆滑线跨过换气点（在换气点上**结束**是对的） |
| `slur_across_section` | 警告 | 圆滑线跨过段落边界 |
| `hairpin_without_target` | 警告 | 发卡线收尾那一小节没有力度记号 |
| `hairpin_inverted` | 警告 | 渐强却收到更低的力度 |
| `dynamic_repeat` | 警告 | 相邻小节重复写同一个力度 |
| `phrase_missing` | 警告 | 段尾没有换气点 |
| `cross_relation` | 警告 | 同一时刻两声部把同一个音名写成不同升降号（E♮ 与 E♯ 同时响） |
| `pedal_invalid` | 硬 | 未知的踏板动作（只认 down / up / change） |
| `pedal_unmatched` | 硬 | 抬踏板或换踏板时并没有踩着 |
| `pedal_dangling` | 硬 | 全曲结束踏板还踩着，演奏者不知道何时松 |
| `pedal_repeat` | 警告 | 连着两次踩下，中间没有抬起 |
| `ornament_unknown` | 硬 | 未知装饰音 / 倚音缺音高 / 写了不该有的音高 |
| `ornament_on_rest` | 硬 | 装饰音挂在休止上，没有可依附的主音 |
| `grace_same_pitch` | 警告 | 倚音与主音同名，没有产生新的音级 |

**三条经验都写成了测试：**

1. **每条判据都要有"不该触发"的近似样本。** 只会报警的判据不可信 —— 它可能对一切都
   报警，用"记得修"掩盖"根本没判对"。所以 `FIXTURES`（能触发）与 `NEAR_MISSES`
   （不该触发）成对存在，`slur_ends_on_phrase` 就是后者：句子在换气点上结束是合法的。
2. **换气点按"音乐"判，不按声部判。** 钢琴谱呼吸标在旋律那一行，左手照样跟着换气；
   逐声部要求"每个声部都有自己的记号"会把整首伴奏判成错。
3. **小节计数每个声部各算各的。** 谱面文本里两个声部都从 0 数起，用全局计数会让第二
   声部的小节号整体偏移 —— 所有按小节判的判据全错，而且错得看不出来。

它一上来就在**已交付**的谱子里查出三处真缺陷：第四稿把圆滑线跨在两小节全休止上、把
"渐弱"写成从 `p` 收到 `mp`（越收越响）；第三稿的发卡线推到末端没有落点。三处都已修，
`tests/test_audit_sem.py` 现在盯着整个 `corpus/scores/piano/` 按档位编排后必须零缺陷

`cross_relation` 是后来加的第十二条，也是唯一一条**只有读谱才查得出来**的：E♮ 与 E♯
在钢琴上是同一个键，耳朵听不出矛盾，但它意味着属七和弦的三音没有真的「导」。加进去
第一战就在《长庚》数出 28 处（C♯⁷ 上的七级按自然小调写成了 E♮），在《夜航》数出 4 处。

v3.0 起这条判据不再对全部谱面一视同仁：布鲁斯的 ♭3 与 ♮3 同时响是**风格**，那一档
显式关闭了它。全语料清洁断言改成「按档位编排后零缺陷」，并且要求豁免本身有样本 ——
`tests/test_audit_sem.py` 会检查布鲁斯里真的写出了蓝调交叉关系，防止豁免变成空开关。

## C⁶ · 曲类档位：不同乐谱，不同结构

前九版里语料有 11 种谱式，但**结构只有一套**。四部自创作品全是 3/4、`rh,lh`、小调
夜曲，于是「调性弧 + 黄金分割单顶点 + 动机覆盖率 ≥90% + 密度 ≥1.5 + 交叉关系」
被当成了全局真理。这把尺子量夜曲是对的，量别的就是前几轮反复踩的坑：

| 拿夜曲尺子量 | 会怎样 |
|---|---|
| 音阶练习曲 | 一串上行级进能把动机覆盖率刷到满分（《长庚》初稿倒影 194 就是这么来的） |
| 赋格 / 创意曲 | 多个高点、主题在属调反复进入，按「唯一顶点」判全是缺陷 |
| 十二小节布鲁斯 | ♭3 与 ♮3 同响是蓝调音，被记成交叉关系 |
| 纽姆谱 / 工尺谱 | 根本没有小节，「每小节 ≥1.5 个事件」是范畴错误 |

**判据算错对象，比判据算错数更危险** —— 它报的「零缺陷」比不判更糟，因为看起来
是对的。所以 v3.0 不做「一把更通用的尺子」，而是把**结构契约**写下来。

### 四维与十二档

`scoreir/forms.py` 把乐谱分到四个维度：篇幅（Scale，1–16 / 17–48 / 49–120 /
121–240 / >240）、内容（Genre）、风格（Style）、种类（Medium）。十二个内置档位各自
声明段落蓝图、篇幅区间、声部编制，以及**默认全关**的 18 条结构判据：

```bash
python -m scoreir.cli forms            # 全部档位、蓝图与启用判据
python -m scoreir.cli forms --json     # 给程序读
python -m scoreir.cli structure corpus/scores/piano/blues-12.txt
# OK  blues-12  12 小节 · 硬 0 / 警 0 · 显式
```

几条要紧的差别写死在档位里：

```text
nocturne-long   single_climax ✓  motif_coverage ✓  cross_relation ✓
invention       theme_entries ✓  single_climax ✗   motif_coverage ✗
variation       variation_bass ✓ single_climax ✗
etude-figure    figure_persistence ✓  motif_coverage ✗（必须关）
blues-12        harmonic_grid ✓     cross_relation ✗（蓝调音）
plainchant      text_phrase ✓       density ✗ / 覆盖率 ✗（无小节）
```

**判据默认全关**是地基：档位必须逐条显式启用，没有「继承夜曲默认值」这回事。
新增一种乐谱时不写 `checks`，就不会被旧尺子偷偷量一遍。

### 蓝图是配方，推断不是审判

每个档位的段落蓝图带相对权重，`sections(total_bars)` 用最大余数法摊到任意总长，
总和精确。`nocturne-long` 对《长庚》212 小节、`nocturne-medium` 对《夜航》92 小节
**逐段精确还原** —— 已交付的作品一个字都不用改，机制就能认出它们的结构。

但只有谱面自己写 `# form-spec: invention` 时才逐段核对配方。没声明的谱面靠
小节数 / 声部 / 风格 / 段落名推断档位，**推断只给通用判据与提示**（advisory，不扣分）：

```text
《十二月的雨》推断为 nocturne-medium：
  · [single_climax] 最高音分散在第 45–48 小节（推断档位，仅供参考）
  · [motif_coverage] 动机覆盖 75%，低于 90%（推断档位，仅供参考）
  硬 0 / 警 0
```

否则一首 50 小节的早期小品被推断成「中型夜曲」后，会立刻被 92 小节那首的阈值
判成缺陷。这条和「没有密钥不许静默降级」是同一条规矩：**不声明，就不该被审判**。

豁免也一样。`blues-12` 显式关闭 `cross_relation`，`@exemptSemanticCodes` 只返回这一条；
推断档位一律不给豁免，否则「推断」会变成绕过判据的暗门。

### 三首可运行的证明

`compositions/three_forms.py` 一次产出三首结构完全不同的短谱，各带自己的
`# form-spec:`，都过了编译、逐字往返、语义、结构、几何四道门：

| 谱面 | 篇幅 / 内容 / 风格 / 种类 | 结构靠什么 | 零缺陷 |
|---|---|---|---|
| `invention-c.txt` | 24 小节 / 二部创意曲 / 巴洛克 / 多声部 | 主题在主调、答题在属调，间插 + 密接 + 尾声 | 0 硬 0 警 |
| `blues-12.txt` | 12 小节 / 布鲁斯 / 爵士 / 大谱表 | I-I-I-I / IV-IV-I-I / V-IV-I-I 和声方格 | 0 硬 0 警 |
| `etude-ostinato.txt` | 16 小节 / 练习曲 / 共性写作 / 大谱表 | 一个节奏型贯穿 14/16 小节 | 0 硬 0 警 |

三首的 `axes` 四维组合互不相同、启用判据集两两不同。把 `nocturne-medium` 硬套回去，
三首**全部报错** —— 「不同结构」不是文档里的话，是可以跑出来的断言。

### 顺带挖出来的三个真缺陷

给不同结构写判据，等于拿新尺子重新量了一遍老代码：

* **`d=1` 在两层里不是一回事。** `audit_sem.parse` 只认 `d=N/M`，整全音符 `d=1`
  被留成 `dur=0.0`，于是所有按「同时发声」判的判据在柱式和弦谱上集体空转；
  `render_piano._dur_beats` 则把它当成 1 拍（分数写法是 ×4），每小节只画一拍。
  现在字面、语义、渲染三层同一套换算：`d=1` = 1 全音符 = 4 拍。语料里 5 份谱受影响。
* **`tonal_arc` 原本永远报零。** 判据写的是「相邻段有没有共同音」，可两个七声音阶
  各有 7 个音级、12 个音级里 7+7>12，交集必然非空。改成数**多少个**共同音
  （C→G 有 6 个、C→F♯ 只有 2 个），才有区分度。
* **`variation_bass` 拿绝对小节号比两段低音。** 主题在 0–7 小节、变奏在 8–15 小节，
  join 全部落空，会报出一条假缺陷。改成按段内相对位置比。

这三条都印证同一件事：**判据没有样本就等于没有判据**。
`tests/test_structure.py` 给 16 条判据逐条配了能触发它的样本，
`tests/test_three_forms.py` 则盯住三首成品确实走了三条不同的路。

## C⁷ · 踏板与装饰音：不占拍的记号也得有判定器

这两类记号以前被列在「仍未实现」里。难点不在画，而在**三层各认一套写法**：
`ped=down` 会被语义审计、大谱表渲染、结构审计同时读到，任何一处正则不同，
就会出现「字面认 A、渲染认 B、判据认 C」—— 上一轮 `d=1` 三层语义不一致就是这么来的。
所以先落 `scoreir/pedal_ornament.py`：只放词表与解析，**不放判定、不放绘制**。

```text
C5 d=1/4 ped=down                 踩下         E5 d=1/2 orn=grace:C5   短倚音（带斜线）
G5 d=1/4 ped=up                   抬起         F5 d=1   orn=app:C5     长倚音（不带斜线）
D5 d=1/4 ped=change               半踏板换     G5 d=1/2 orn=trill      颤音 tr + 波浪线
                                               A5 d=1/2 orn=mordent    上波音
                                               B5 d=1/2 orn=turn       回音
                                               C5 d=1   orn=arpeggio   琶音
```

都挂在已有事件行上：**不新增行类型、不占拍**，所以字面往返逐字不变
（`engine.decompile` 把 `k=v` 原样吐回）。踏板是**整曲一条时间线**，不分声部 ——
右手踩、左手抬是同一个踏板，分声部各自配对会报出「右手没抬、左手没踩」两条假缺陷。

渲染画的是标准记法 `Ped. ───── *`：踩下处写 `Ped.`，抬起处画直角与星号，
中间一条横线；`change` 是同一位置先收再起的断口。踏板线画在低音谱表下方 20px，
跨系统时上一行末尾只画横线、下一行左端接着画，不在每行重复写 `Ped.`。
装饰音里倚音是左侧的小符头（短倚音带斜线），其余画在符头上方，高音小节本来就会
自动让出小节号，两者不会抢位置。

**所有新墨迹都打 `data-role`。** 踏板线形状上是一条长横线（会被数成第六根谱表线），
颤音波浪线形状上是一条 Q 路径（会被当成圆滑线去判「扎进符头」）。
几何审计按显式语义分类而不是按形状猜，才不会判错对象。

判据共三层、十二条，逐条都有能触发它的样本：

| 层 | 判据 | 判什么 |
|---|---|---|
| 语义 | `pedal_invalid` / `pedal_unmatched` / `pedal_dangling` / `pedal_repeat` | 未知动作、没踩就抬、全曲结束还踩着、连踩两次 |
| 语义 | `ornament_unknown` / `ornament_on_rest` / `grace_same_pitch` | 未知种类或倚音缺音高、挂在休止上、倚音与主音同名 |
| 几何 | `pedal_overlaps_staff` / `pedal_outside_system` / `ornament_overlaps_notehead` | 踏板跑进谱表或掉出版面、装饰音压住符头 |
| 结构 | `pedal_phrase` / `ornament_style` | 踏板按乐句换、不跨段落边界；装饰音种类符合体裁 |

这里挖出的一个真洞：谱表线是**零高度的 `line`**，用要求正面积的矩形相交去判
「踏板线穿过谱表」永远返回 `None` —— 判据写得像模像样，实际一次都没判过。
改成判「踏板墨迹的纵向范围是否跨过这根谱线的 y」。

**用了就得对，没用不扣分。** 四部已交付的旧作品一个踏板记号都没有，
如果「没写踏板」也算缺陷，等于拿新尺子把旧谱全判红。所以两条结构判据默认只管
用了的谱面；只有显式声明 `romantic-miniature`（要求写踏板）与
`baroque-miniature`（禁止踏板、限制种类、至少两种）时才反过来要求。
两首都是 16 小节 / 4/4 / rh,lh / 四段蓝图，**只有风格与判据集不同**：
各自声明时语义 / 结构 / 几何全零缺陷，互换档位则各报一条硬缺陷。

```bash
python -m scoreir.cli structure corpus/scores/piano/pedal-nocturne.txt
python -m scoreir.cli structure corpus/scores/piano/baroque-ornaments.txt
```

十二条判据的完整定义（触发条件、配对状态机、五条判定原则、已知边界）写在
[`docs/PEDAL_ORNAMENT_RULES.md`](docs/PEDAL_ORNAMENT_RULES.md)。

## C⁸ · 跨谱表记谱：一根符干属于谁

左手和弦升到中央 C 以上、右手旋律下探到低音区 —— 这时音符必须画到**另一片谱表**上，
否则左手要挂五六根加线，读谱的人得数线。这就是 cross-staff notation。

```text
E4+G4+C5 d=1 staff=treble     左手和弦写进高音谱表（本行要挂 4 根加线）
A3 d=1/4  staff=bass          右手旋律下探低音谱表
```

**它必须显式写，不自动推断。** 「哪个加线少就往哪边挪」听起来聪明，后果是四部已交付的
旧谱一夜之间换一遍版面 —— 而演奏者读的是**写出来的**谱，不是推断出来的谱。
不写 `staff=` 就是「按声部的本行谱表」，旧谱一个字节都不动。

### 换谱表要同时改四件事

跨谱表不是一个坐标变换，它是四个耦合的决定；漏掉任何一个，谱面都不会报错，
只会变得读不懂：

| 要改的 | 漏掉的后果 |
|---|---|
| **加线基准** | 符头挪到高音谱表，加线仍按低音谱表的高度画 → 音悬在两片谱表之间 |
| **符干方向** | 一根单独的符干在两片谱表之间，属于谁说不清 |
| **符杠分组** | 符杠是一条直线，跨不过 78px 的谱表间隙，硬连会画出一条假谱线 |
| **弧线朝向** | 左手写进高音谱表、圆滑线仍画在下方，弧会落进两片谱表之间的空隙 |

符干方向用的是刻谱惯例里唯一可靠的归属暗示：**符干指回本行**。
左手写在高音谱表上符干朝下，右手写在低音谱表上符干朝上。

符杠按「实际画在哪片谱表」分组（`_beam_groups_by_staff`）；没有跨谱表时它与原实现
**逐位相同**，所以旧谱的分组一个都没变。

### 判据：跨得对不对

| 层 | 判据 | 判什么 |
|---|---|---|
| 语义 | `staff_invalid` | 值不在 `treble` / `bass` 里（渲染器会静默忽略，只有这里能报） |
| 语义 | `crossstaff_redundant` | `staff=` 指向本行谱表，跨了个寂寞（警告） |
| 语义 | `crossstaff_excess` | 跨过去要挂**更多**加线：越跨越远 |
| 几何 | `crossstaff_ledger_missing` | 跨过去的音落在目标谱表之外，却没有加线托着 |

`crossstaff_excess` 是这一层唯一的真音乐判断，而且它是可算的：同一个音在两片谱表上
各要挂几根加线，`scoreir/crossstaff.py` 用与渲染器**同一个公式**算出来
（中央 C 两边各 1 根 → 跨与不跨都合理，不报）。

几何那条守的是实现：`data-cross="1"` 标出跨谱表符头，符头在目标谱表五线之外时，
附近必须有一根加线。**它抓的正是「换了谱表但忘了换加线基准」**——人眼在一整页里
看不出来，只有数坐标才行。

### 一首真的把两只手换过来的曲子

《交错》16 小节，三种情形都用上：

```text
1–4    常规        右手高音谱表，左手低音谱表
5–8    左手升进     和弦 E4+G4+C5 写在 treble（本行要挂 4 根加线）
9–12   双手交叉     右手整段落到低音谱表（A3–E3），左手留在高音谱表
13–16  回到常规     收在主和弦
```

它同时带踏板与装饰音 —— 三套新机制在同一份谱面上并存，语义 / 结构 / 几何全零缺陷。
写谱脚本里还有一道**生成时自检**：每一处 `staff=` 都必须更省加线，否则脚本直接报错退出
（把 `crossstaff_excess` 提前到写谱端，改的是一个音，不是整段排版）。

```bash
python compositions/cross_staff_demo.py
python -m scoreir.cli structure corpus/scores/piano/cross-staff.txt
python -m scoreir.cli render-pages corpus/ir/piano__cross-staff.json -o images/cross --page A4
```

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

`piano/december-rain-v3.txt` 是第三稿，用于验证**表达与内容解耦**：

```bash
python compositions/december_rain_v3.py     # 音符与第二稿逐字一致，只加表情层
python -m scoreir.cli render-pages corpus/ir/piano__december-rain-v3.json -o images/v3 --page A4
```

`piano/december-rain-v4.txt` 是第四稿：从 36 小节扩到 **77 小节**，补了引子（左手先独自弹两小节分解和弦）、
16 小节发展段（动机三次模进，最高音 D6 落在第 45 小节 = 58%）、八度加厚的再现与 12 小节尾声。
一页 A4 装不下 77 小节，所以这一稿的产物不是一张长图，而是**三页 A4（300 DPI PNG + 矢量 PDF）**：

```bash
python compositions/december_rain_v4.py
python -m scoreir.cli render-pages corpus/ir/piano__december-rain-v4.json -o images/v4 --page A4
```

三页是算出来的，不是估的：21 个系统按每页 8 行的预算装不下三整页，`plan_pages` 会**均衡分配**成 7/7/7——
贪心切法会得到 9+9+3，最后一页只剩三行、大半张空白。

两稿的音符、和声、织体完全相同（旋律表直接 import 第二稿，不复制），差异只来自 `marks` 参数：
每两小节一条圆滑线、B 段第 17 小节起渐强到第 22 小节收顶再渐弱、八个乐句的句尾各标一次呼吸点。
如果第三稿的谱面和第二稿除了这些记号以外有任何不同，就说明表情层和音符层耦合了。

### 《琉璃夜》：语义审计写出来之后的第一首曲子

`piano/glazed-night.txt` —— c 小调夜曲，50 小节，三页 A4。它不是"再写一首"，而是
**表情层先被 `audit_sem` 的判据约束、再生成**的第一个作品：

```bash
python compositions/glazed_night.py
python -m scoreir.cli sem corpus/scores/piano/glazed-night.txt -v   # 语义：0 硬缺陷 0 警告
python -m scoreir.cli render-pages corpus/ir/piano__glazed-night.json -o images/glazed
python -m scoreir.cli audit images/glazed                            # 几何：0 硬缺陷 0 警告
```

音乐上的三件事：

* **左手用分解音型而不是柱式和弦**。一小节六个八分音符像水波一样荡开，低音撑住、内声部流动，
  这是夜曲与"旋律加伴奏"的分界；
* **右手用弱起 + 回音**。长音之后接两个十六分音符的装饰，是歌剧式的唱法 —— "优雅"具体落在
  这个节奏细胞上，不是落在和弦有多厚；
* **发展段走 bVI–bII–bIII**（Ab–Db–Eb）离开主调，第 28 小节冲到 Eb6（56%），第 29 小节延续 ——
  最高音落在 0.55–0.72 的黄金分割窗口里。

排版上，这一稿逼出了三个渲染器的修正（都是审计量出来的，不是看出来的）：

1. **圆滑线不再"挂在符干另一侧"。** 单行谱的规矩在大谱表上不成立：高音谱表的下方就是低音谱表，
   弧线会从两行之间的空隙穿过去，一头扎进左手和弦（一次交付里三处 `arc_runs_into_notehead`
   全是这个原因）。现在高音声部一律走上方、低音声部一律走下方 —— 朝系统外侧。
2. **弧高随音程差放宽。** 从低音走到高音的句子，两端差四五十像素，只按跨度给拱高会画成一条斜直线
   （2 倍放大下非常明显）。落差按 0.5 折算进拱高，上限也跟着放宽。
3. **小节号会让位。** 旋律高过 `treble_top - BARNUM_DY` 时，字和符头抢同一个位置。字是可以省的，
   符头不能 —— 所以那一个小节不写号（第 28 小节那一处 Eb6 高出谱表 66px）。缺一个小节号无损，
   压住符头是硬缺陷。（《夜航》里这条又细化了一次：让位改成逐小节判断，理由见下节。）


### 《夜航》：92 小节，把「体量」和「连贯」放在同一张谱上

`piano/night-voyage.txt` —— f 小调夜曲，**92 小节**，三页 A4，725 个事件（是《琉璃夜》的 1.4 倍）。

50 小节变 92 小节，如果只是「再来一次 A 段」，听起来就是同一句话说四遍。所以这一稿的
体量靠**展开**而不是**堆叠**，连贯交给两个动机：

* **M1「叹息」**：长音 + 下行级进（-1/-2 半音），歌剧里的 *sospiro*，肖邦整本夜曲都在用它；
* **M2「呼唤」**：上行纯四度或纯五度，负责开口。

每一个段落都以「呼唤」开始、以「叹息」结束。调性换了、织体换了、力度换了，耳朵认的
还是同一个人 —— 这是 94% 覆盖率的意思。

调性弧是长篇不散架的骨架：

```text
f 小调（主）→ Ab 大调（关系大调，副题）→ Db 大调（下属，展开）
→ c 小调（属方向的阴影，属持续）→ f 小调（再现）→ F 大调（皮卡第三度）
```

四次转调都不硬切，全靠共同音：f 的 III 级就是 Ab，Ab 是 Db 的五音，Db 的 III 级 F
是 c 小调的下属。第 61 小节冲到 F6（66%），全曲只有这一个顶点，其余都在为它让路。

```text
Intro(2) Intro'(4) A(12) A'(8) T(4) B(12) B'(10) P(6) P'(6) A''(12) Coda(16)

段     小节      调          织体        功能
Intro  1–2      f            drone       只有低音在响，右手全休止
Intro' 3–6      f            hush        动机碎片，把调性交给左手去说
A      7–18     f            nocturne    主题一：呼唤 + 叹息
A'     19–26    f            nocturne    主题一加厚（八度叠置）
T      27–30    f → Ab       deep        过渡：靠 III 级转关系大调
B      31–42    Ab           chorale     副题：三个声部依次进入，更亮但不更响
B'     43–52    Ab → Db      waves       副题展开：模进上行，越走越远
P      53–58    Db → c       surge       发展：动机碎片，节奏减值
P'     59–64    C 属持续      octaves     顶点：F6 在第 61 小节（66%）
A''    65–76    f            deep        再现：骨架加厚 + 那波里终止
Coda   77–92    f → F        finale      引子回归，皮卡第三度收束
```

这一稿逼出**四个渲染器修正**和一个**审计器自己的 bug**，全部是量出来的：

1. **弧线要绕开中间的高音。** 拱高原先只按「跨度 + 两端落差」给。一句歌唱性的旋律里，
   两端是中音、中间冒出一个高音（这恰恰是长句最动人的地方），弧线就正好从那个高音的
   符头里穿过去。现在按抛物线 `y(t) = lerp - 4·bulge·t(1-t)` 解出「越过该音所需的最小
   拱高」，取所有中间音的最大值。
2. **小节号逐小节让位。** 以前用整行的最高音判断，一行里只要有一个 C6，这一行七个小节号
   就全被挤掉 —— 实测有一整页一个小节号都没有，翻谱根本没法定位。改成逐小节量之后，
   高音那一个小节让位，其余照写；而让位的那一行，弧线反过来可以正常拱起（`_cap_bulge`
   只在字真的画出来时才生效）。
3. **左手内声部不能飞出低音谱表。** 上一版的柱式把 Fm 写成 `C4-F4-Ab4`，Ab4 在低音谱表
   上是**上加六线** —— 三个音飘在谱表上方，和右手抢同一片空白。现在柱式顶音一律压到 E4
   以内，低音不低于 Db2。
4. **两声部大谱表每行最多四小节。** 左手是连续八分音型时，第五小节会把两组符杠挤到一起；
   单声部谱没有这个问题，所以上限按声部数分档，不是全局写死四小节。
5. **审计器的音符归属错了。** 原先每个系统按 `top ± 220px` 的窗口收音符，而行距只有 228px、
   窗口有 614px 高 —— 系统会把上下邻居的音符全收进来，于是 `ledger_excess` 把别人的低音
   算到自己头上，报出「一个音挂 18 根加线」。改成按最近系统的中线归属后，八条 `ledger_excess`
   和八条 `system_crowded` 一起消失。**这是第三次栽在同一类错误上：判据算错了对象。**

```bash
python compositions/night_voyage.py
python -m scoreir.cli sem  corpus/scores/piano/night-voyage.txt   # 0 硬缺陷 0 警告
python -m scoreir.cli motifs corpus/scores/piano/night-voyage.txt # 覆盖 86/92 = 94%
python -m scoreir.cli audit examples/rendered_scores/night-voyage # 三页 0 硬缺陷 0 警告
```

### 《长庚》：212 小节，同一个引擎能撑多长的句子

`piano/evening-star.txt` —— 升 f 小调夜曲，**212 小节**，十六段，八页 A4，1627 个音符
（是《夜航》的 2.2 倍）。做它的目的很单纯：92 小节还能靠「一段一段写得细」撑住，
到了两百小节，任何靠人工维持的连贯都会断，**只有能被数出来的结构才留得下来**。

调性弧是骨架，五次转调全部走共同音，没有一次硬切：

```text
f# 小调 → A 大调（关系大调）→ D 大调（下属）→ C# 属持续（属方向的阴影）
→ f# 小调（再现）→ F# 大调（同主音大调，皮卡第三度）
```

全曲最高音 D6 只出现在第 139–140 小节（66%），此后再不出现 ——**一个顶点叫结构，
两个顶点叫没有结构**，这条纪律在 212 小节上一字不改。

```text
Prelude(4) Prelude'(10) A(20) A'(16) T(8) B(20) B'(14) E(14)
D1(24) D2(18) A''(20) B''(14) Coda(8) Coda'(8) Coda''(8) Coda'''(6)
```

这一稿逼出**四处修正**，其中两处是判据自己算错了对象：

1. **曲式解析器读不懂带数字的段名。** `audit_sem` 的段名正则只认字母，`D1(24)` 整段被跳过，
   后面每个段落的起止整体前移 42 小节 —— 于是报出五条「乐句没有换气点」和一条
   「圆滑线跨段」。谱面是对的，判据读错了谱。`theory.py` 一直允许数字，两边从此同一套规则。
2. **交叉关系（cross relation）。** 新增一条判据：同一时刻两个声部把**同一个音名**写成
   不同升降号（E♮ 与 E♯ 同时响）。钢琴上这是一个键，听不出来，只能读谱 —— 所以它必须由
   审计器读，而不是靠耳朵。首战在《长庚》查出 28 处（C♯⁷ 的三音是 E♯，旋律按自然小调
   写成了 E），顺带在《夜航》查出 4 处。归零之后，属七和弦的三音在东方的记谱里才真的「导」。
3. **弧线钳位算的是弧顶，审计量的是字所在横坐标处的弧高。** 两个数说的不是同一件事：
   二次贝塞尔两端不等高时（1181 vs 1133），真实顶点比 `mid - bulge` 高出 3.4px，于是
   一侧漏判（第 170 小节的小节号被压 2.8px）、一侧误伤（《夜航》三条弧被压进符头）。
   现在按**每个小节号的横坐标**反解 `y(t)`，只在真的挡路时才压。
4. **升降号的字形锚点与字号都不对。** 一个 `+5` 平移糊不了三个字形：♯ 上下对称、♮ 也对称，
   ♭ 的圆腹只占下半截 —— 共用一个偏移必然一头偏（实测升号偏高 1.4px、降号偏低 1.8px）。
   更要紧的是字号：18px 的 ♯ 墨迹只有 12.25px 高，正好一个谱间，和符头一样高；刻谱惯例
   里它该跨一个半谱间。现在按字形各自给偏移、字号按谱间定（26px → 1.50 个谱间），
   六个调号音级的实测中心与标准位置相差不超过 0.5px。

```bash
python compositions/evening_star.py
python -m scoreir.cli sem    corpus/scores/piano/evening-star.txt   # 0 硬缺陷 0 警告
python -m scoreir.cli motifs corpus/scores/piano/evening-star.txt   # 覆盖 196/212 = 92%
python -m scoreir.cli audit  examples/rendered_scores/evening-star  # 八页 0 硬缺陷 0 警告
```

## 目录结构

```text
rules/                 12 种记谱法规则 + _template.json（零代码扩展模板）
theory_rules/          A++：跨文化乐理规则（JSON，乐理即数据）
scoreir/
  model.py             IR 数据模型（sourceDateEpoch 可复现构建）
  engine.py            A：规则加载、编译、反编译、往返校验
  macro.py             A′：宏指令展开（pattern / motif_ref / repeat）
  theory.py            A+：和声识别（含九/十一/十三）、声部进行、曲式、小节时值
  theory_rules.py      A++：声明式乐理校验
  bridge.py            B：token、锚点、语料、创作
  skeleton.py          B′：骨架-填充管线与接缝校验
  motifs.py            B³：动机统计（原型 / 模进 / 碎片 / 倒影 + 覆盖率）
  spacing.py           C′：弹性时值间距、系统分组、符杠斜率
  paginate.py          C′：A4 / Letter / 横向页面预算
  pdfmerge.py          C′：零依赖矢量 PDF 合并与结构自检
  audit.py             C‴：几何审计（读交付的 SVG，数碰撞与间距）
  audit_sem.py         C⁵：语义审计（读谱面文本，判连音/圆滑/发卡线的意思）
  expression.py        C″：表情记号 → 跨度
  toolserver.py        B：17 个 function-calling 工具与改谱闭环
  omr/                 D：MusicXML 解析、OMR 后端适配、导入门禁
    musicxml.py        MusicXML → 字面谱文本
    backends.py        oemer / Audiveris 子进程 + file 后端
    ingest.py          批量导入与三重门禁
  visual_spec.py       C：统一视觉规范与各谱式完整性契约
  renderer.py          C：PNG / SVG 渲染引擎
  render_piano.py      C：大谱表后端（双声部、和弦、符杠、加线、圆滑线 / 发卡线）
  audit.py             C‴：产物审计，把几何缺陷数出来（符头相撞 / 弧线扎音符 / 小节号被切开）
  loop.py              C‴：以缺陷为损失的版面常数坐标下降（带回滚与测试门禁）
  propose.py           C‴：提案-验证循环（模型提案 / 审计判决 / 台账记忆 / 四道闸门）
  llm.py               C⁗：OpenAI 兼容客户端 + 多密钥池（端点随 key / 401 拉黑 / 429 退避 / 体检）
  profiles.py          E：两档方案契约（plain 零依赖离线 / enhanced 接模型，共用判定器）
  forms.py             F：四维曲类档位（14 档）、可缩放蓝图、判据默认全关
  structure.py         F：按档位编排的 18 条结构判据（advisory 与显式豁免）
  pedal_ornament.py    G：踏板与装饰音的字面契约（三层共用一套写法）
  workers.py           B′/E：骨架块的模型填器（`skeleton run --worker scoreir.workers:llm_worker`）
  ai_output_guard.py   C：仅输出图片契约与拦截器
  cli.py               主 CLI
  cli_render.py        独立渲染 CLI
schema/                rule / ir / visual_output / rule_render_extension
corpus/scores/         原始谱料（字面层源，56 份）
corpus/quarantine/     未过门禁的外部谱（附拒绝原因，不参与训练）
corpus/sources.json    每份谱料的来源与许可
corpus/expand.py       批量写入新谱料并登记许可
compositions/          创作脚本（可复现的音乐决定；含踏板/装饰音两首机制示例）
corpus/ir/             编译产物
corpus/alignments/     跨谱式语义对齐
corpus/train/          JSONL 语料 + vocab + prompt + tools
examples/              5 种谱式样例 bundle、实测渲染图、agent_loop.py 闭环演示
tests/                 渲染器、拦截器、真实语料回归测试
tools/                 交付脚本（ship.py：门禁 → 提交 → 推送 → 记流水）
docs/                  设计与改进方案（含 v2.3→v3.0 演进路线）
```

## 测试

```bash
python -m unittest discover -s tests -v
```

覆盖：各谱式 SVG/PNG 渲染、调试字段剥离、旧式 `key/value` 头节点兼容、无小节线自动分小节、规则 `render` 段覆盖、AI 拦截与自动兜底；
以及和弦栈解码 / 声部归属 / 和弦锚点 / 改和弦后重新编码 / 全库往返 / 许可清单完整性 / 大谱表双谱线与谱号字形 / 和弦符头字距（二度错列、三度不相交、符干贯穿）。

再四组：**乐理**（七和弦不得吞并三和弦、A-C-E 不得读成 C6、长音必须进入后续切片、平行五度、双手倒置、超拍的严格/宽松两种口径、真曲终止式）、**入口**（和弦合并、休止结构化、调号与变化音、`<duration>` 优先于 `<type>`、`.mxl` 解包、好谱入库与坏谱隔离）、**工具**（function-calling 格式、单一 schema 来源、坏稿必须被拒、回执哈希随版本变化、非法 JSON 不抛异常）、**版面与表情**（全音符宽度不是十六分音符的 16 倍、注水法在空间不足时等比压缩、每行小节数随疏密变化、符杠落差封顶、A4/Letter 预算、圆滑线栈式配对、发卡线到乐句边界兜底、连音线配对同音高、宏指令六种变体与跨小节 `tie` 落在前一段、骨架块不跨段、少写一小节必须被拒、PDF 对象图 /Count 与 /Kids 一致）、**并行与分页**（结果按骨架顺序回、4 路并发确实更快、一个块挂掉不带走整批、空块必须报错、21 行按 7/7/7 均衡分页、77 小节排成三页 A4），以及**审计与搜索**（两个符头压在一起必须被抓到、和弦相邻二度不算碰撞、弧线穿过符头必须被抓到、跨三小节的长弧不许被外框误报、小节号被弧切分为硬缺陷而挪开则通过、拱高按二次贝塞尔真算、大谱表算一个系统而单片谱表也算、加线按最近谱表量、交付的三页零缺陷、搜索先消缺陷再比拱高、页数变化作废、渲染崩溃作废、搜完常数必须还原、同一输入两次搜索同解），以及**判据自检与提案循环**（九类判据各有能触发它的样本、`overlap` 与 `tight` 不共用样本、中缝里只有一个音不算系统重叠、提案越界被拒、贴边被拒、同一状态不重试、低于可见阈值的改善被拒、预言零变化不计入命中率、真缺陷能被提案修掉、循环结束必须还原入口常数、不合规提案连续出现即中止），以及**密钥池与两档方案**（401 的 key 被判死后不再参与调度、429 退避逐次加长、全部冷却时明确无 key 可用、快照与 repr 不含明文、content 的字符串/分段/空三种形态、空回复不算成功、不接受 temperature 的模型主动省略该字段、没有密钥时 enhanced 必须降级并说明原因、两档共用同一判定器、每把 key 走自己的端点、全局模型只是兜底、一把死 key 不拖累其余、体检给每把 key 一个判决且不含明文、连不上也能给出原因、推理占满预算不算 key 坏），以及**语义审计**（十九条判据各有能触发它的样本、也各有不该触发的近似样本、句尾落在换气点上不算跨过、多声部小节计数各算各的、换气点按音乐判而不按声部判、整个交付语料按档位编排后零缺陷）与**《琉璃夜》**（50 小节与曲式对得上、最高音落在黄金分割窗口、表情层守三条规矩、两页零语义零几何缺陷、左手每种织体正好三拍）、**动机统计**（四种形态各有一个正样本和一个不该触发的对照 —— 大三度不是叹息、同音反复不是动机；覆盖率的分母是小节总数；休止不参与动机；和弦只取顶音；长曲的覆盖率必须高于旧短曲）、**《夜航》**（92 小节与曲式对得上、725 个事件、每小节 ≥7 个事件、最高音落在黄金分割窗口、尾声收在同主音大三和弦、左手柱式顶音不超 E4、覆盖率 ≥90%、密度 ≥1.5、四种形态都出现、三页零缺陷、每页都有小节号）、**《长庚》**（212 小节十六段与曲式对得上、数字段名可解析、最高音只出现三个事件且落在黄金窗口、同主音大调收束必须有大三度 A♯、C♯⁷ 上的七级必须是 E♯、覆盖率 ≥90%、密度 ≥1.5、八页零语义零几何缺陷、左手每种织体正好三拍、左手不出低音谱表）、**交叉关系与调号**（同音名异号只能由「同时发声」触发、先后出现是同音异名不是缺陷、隔两个八度仍是同一音级；调号每个位置由「底线字母 + 半格数」反推的字母必须与升降号顺序表一致、同字母的♯与♭只能差整数个八度、♯ 与 ♭ 不许共用一个基线偏移、渲染出来的字形视觉中心必须落在标准音级上），以及**曲类档位与三首结构示例**（14 个档位的四维词表与判据默认全关、蓝图按最大余数法摊到任意总长且总和精确、《长庚》《夜航》逐段精确还原、显式声明才核对配方、推断档位只出 advisory 不扣分、写错档位报错、18 条结构判据逐条有能触发它的样本、豁免必须显式且只豁免指定 code、`d=1` 在字面/语义/渲染三层同一套换算、三首示例的四维组合与判据集两两不同、把夜曲尺子硬套回去三首全部报错、每小节时值精确等于拍号、三页几何零缺陷），以及**踏板与装饰音**（三层共用一套字面契约、踏板是整曲一条时间线而非分声部、跨系统切段、`ped=change` 半踏板、七条语义判据与三条几何判据逐条有能触发它的样本、谱线是零高度 `line` 用矩形相交判不出穿过、装饰音必须依附音符、用了就得对没用不扣分、两个新档位互换硬套全部报错、短片段不被推断成体裁、每小节时值精确等于拍号、两页几何零缺陷）。共 **495 项**。

## 交付：一条命令推完

```bash
python tools/ship.py --check                                  # 只算不改：列计划、跑门禁
python tools/ship.py -m "标题" -b "改了什么、为什么" -b "实测数字"
```

仓库里的东西分三层：源码与语料在 git 里，渲染成品（`examples/rendered_scores/**`）也在 git 里，
`artifacts/**` 是可再生的中间件、不进历史。分层本身没错，错在「该推哪一层」靠人记 —— 人一定会漏，
也一定会手滑把 4 MB 中间图塞进去，而 git 历史里的二进制删不干净。

所以 `tools/ship.py` 把这件事写成判定函数：只有 `ALLOWED_TOP` 下的源码和仓库根的白名单文件准入，
`artifacts/`、`build/` 一律拒绝。提交前过三道门禁：

| 门禁 | 判定 | 不过的后果 |
|---|---|---|
| 测试 | `unittest discover -s tests` 必须 OK（495 项 ≈ 41 s） | 不提交 |
| 成品 | 所有已入库 `.pdf` 过 `pdfmerge.verify()`：xref、悬空引用、`/Count` 与 `/Kids` 一致、内容流可解压 | 不提交 |
| 体积 | 单文件 > 5 MB 警告，> 45 MB 拒绝 | 拒绝 |

成品门禁查的是**全部存量 PDF**，不是本次改动的那几份 —— 渲染器改坏时，上次提交的 PDF 不会自己变红，
而它正是对外承诺的那一份。

提交前自动往 `SHIPLOG.md` 顶部追加一条流水（日期标题、测试数、成品页数、要点），
于是「哪一次交付把谱面变成了现在这样」是可回溯的。条目**不记提交哈希** —— 哈希由内容算出，
写进被提交的文件里只能得到上一次的内容哈希；按标题在 `git log` 里定位更可靠。

## 边界

- 当前解决**字符 / 结构层**。手写稿、异体字、图形谱的逐点保真需要把图像作为 `sources` 挂载，由 OMR/版面识别器输出同样的 token 接入适配器。
- OMR 识别本身不在本仓库内：`oemer` 需要 torch、`Audiveris` 需要 JDK，两者都是外部依赖。当前环境两者均未安装，`ingest --backend file` 可直接吃 MusicXML；装好引擎后同一条管线即可处理扫描件，代码无需改动。
- 乐理校验是**规则层**，判断“是否有明显错误”，不判断风格好坏。经过音、延留音可能被读成七和弦的延伸音——技术上不算错，但别把它当作配器的依据。
- “任意一种乐谱”靠**规则可插拔**，不是内置 12 种就封顶。
- 大谱表目前覆盖单音、和弦（含二度错列与符干贯穿）、两行谱表、符杠（带斜率）、圆滑线 / 连音线 / 发卡线（含跨系统切段）；**跨谱表记谱（左手越到高音谱表）、> 2 声部对位**仍未实现；踏板与装饰音见 C⁷。
- 表情层只消费 `analysis` 里的 key=value，不做**语义推断**：写了 `slurStart` 才有圆滑线，不会因为“这两个音相距三度”就自动补一条。圆滑线的方向是几条工程规则（留在本谱表内 → 符干方向 → 谱表内外侧）叠出来的，不是真正常见的“避让碰撞”求解。
- 宏指令的展开是**确定性**的：给定同一份文本与参数，展开结果永远一致。这保证了可复现，但也意味着它做不了“按和声自动配伴奏”这种需要判断的事——那属于生成，不属于展开。
- 骨架-填充的并行是**线程级**的：适合「每块调一次模型」这种 I/O 密集场景，CPU 密集的本地推理仍需进程池。
- 版面内核是**贪心**分系统（按权重顺序装填），不保证全局最优行数；真正的 Knuth-Plass 最优断行尚未实现。
- 外部谱料批量入库前，按 IMSLP / OpenScore(CC0) / KernScores 各自许可过滤，并在 `sources` 中登记来源与 `sha256`。

| [garden-openbim-adapter](https://github.com/yimeng2026/garden-openbim-adapter) | 同构先例应用：建筑语义 IR 一核多后端 |

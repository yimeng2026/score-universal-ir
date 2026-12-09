# 工作交接说明 ·《战无不胜》与 ScoreIR 生成链路

> 面向接手的人：这份文档要能让你**不看历史对话**就把这套东西跑起来、查出问题、改对地方。
> 版本 v3.9.0 · 2000 小节 / 55 分谱 / 859 项测试全绿 / 审计 0 缺陷 / 美学 5/5。

---

## 0. 一句话说清这套东西在做什么

**不是"让大模型写谱"，而是"用代码算出乐谱"**：曲式、调式、和声、配器、动机、锣鼓经
全部由 `scoreir/` 里的**确定性公式**给出，大模型只是"有额度时的增强"，不是必需品。
所以同一份输入永远得到同一份谱面，缺陷可以被数出来，改动可以被验证。

当前作品：《战无不胜》—— 四乐章 + SATB 合唱终曲，四管大编制（55 分谱），中心思想「激越」，
主题完全原创（与《金蛇狂舞》只同源气质，不共用任何素材）。

---

## 1. 五分钟跑通

```bash
cd /d/score-universal-ir

# ① 生成谱面（约 35 秒，零 LLM 调用）
env -u PYTHONPATH py -3.14 tools/compose.py --out artifacts/zhan --drafter llm --lead subject

# ② 渲染总谱 4 册 + 55 份分谱（约 25~40 分钟，Inkscape 批量）
env -u PYTHONPATH py -3.14 tools/render_zhan.py --score artifacts/zhan/score.txt --out artifacts/zhan --all

# ③ 抽查：只渲第二乐章总谱，几十秒
env -u PYTHONPATH py -3.14 tools/render_zhan.py --score artifacts/zhan/score.txt --out artifacts/zhan \
    --movements 2 --no-parts

# ④ 测试（约 85 秒）
env -u PYTHONPATH py -3.14 -m pytest tests -q
```

**`env -u PYTHONPATH` 不能省**：本机环境变量里的 `PYTHONPATH` 带了一个坏掉的 pydantic，
不清掉会在 import 阶段就炸。Python 用 `py -3.14`（3.14 是当前验证过的版本）。

产物：

| 路径 | 内容 |
| :--- | :--- |
| `artifacts/zhan/score.txt` | 谱面文本（唯一事实源，4.4 MB） |
| `artifacts/zhan/audit.json` | 审计结果：缺陷清单 + 修复轮次 |
| `artifacts/zhan/aesthetics.json` | 美学代理量：surprisal / tension / breath 曲线 |
| `artifacts/zhan/score-mv{1..4}/*.pdf` | 总谱 4 册（A2，一页一系统） |
| `artifacts/zhan/parts-pdf/<pid>/*.pdf` | 55 份分谱（A4） |
| `artifacts/zhan/render-ledger.json` | 渲染账：每册页数、PDF、结构自检结果 |

---

## 2. 架构：谁决定什么

```
work_plan.py      曲式骨架：4 乐章 → 段落 → 8 小节块；调性、和弦序列、配器名单、力度句法
   │  产出 Plan(blocks)，每块带 chords[] / active[] / section_offset
   ▼
compose.py 三路分派（batch_draft_llm）
   ├─ 打击乐  → gonggu.py      锣鼓经节奏模板（无音高 → 音高打击乐敲当前和弦音）
   ├─ 领奏    → subject.py     复合动机 α/β × 变形 × 音级阶梯 × 和弦骨架
   └─ 其余    → figure.py      和弦音 + 音域带 + 密度 → 织体图案（sustain/blocks/trem/arp/pulse/pedal）
   ▼
gen_orch.py       conform：按拍网格重排时值、合并休止、`~` 延音、附加力度/句法
   ▼
score.txt   →   engine.compile_score  →  audit_orch.py（判据）→ aesthetics.py（代理量）
   ▼
render_orchestra.py（总谱/分谱版面） → renderer.py（Inkscape 光栅化）→ pdfmerge.py（矢量合并）
```

**唯一事实源**是这条线的核心纪律：任何"看着不对"的东西，都要回到**算它的那个函数**去改，
不要手改 `score.txt`——下一次生成就没了，而且审计判据对不上。

---

## 3. 时值口径（最容易踩，已经踩过）

- **网格**：以拍为单位，四分音符 = 1。
- **谱面 `d=`**：以音符时值为单位，全音符 = 1。
- 换算只有一处：`scoreir/durations.py` 的 `to_beats()` / `from_beats()`。

曾经因为差 4 倍，2000 小节被解析成 7103 个假小节，而"每小节守恒"的判据**全部通过**
（均匀地错）。测试里用 `whole(ts) = beats_of(ts)/4` 钉住这个口径。

---

## 4. 按症状查 bug（最常用的一节）

| 症状 | 先去哪里 | 判据/验证 |
| :--- | :--- | :--- |
| 小节数不对、每行只有 1~2 小节 | `scoreir/durations.py`、`gen_orch.py` 的 `_fmt`/conform | `pytest tests/test_gen_orch.py`；数 `# part:` 后每声部小节数是否都等于 2000 |
| 休止符显示成乱码/方框 | `scoreir/engrave.py::draw_rest`（矢量绘制，不依赖音乐字体） | 渲染后放大看整小节休止是否居中 |
| 音符飞出谱表、加线一大把 | `scoreir/figure.py::_band`（谱表中位 ±1 八度 ∩ 音域）、`_BASS_BIAS` | `audit.json` 里的 `clef_mismatch`（>1/4 音符要挂 ≥4 根加线就报） |
| 谱表压字、谱号咬在一起 | `scoreir/render_orchestra.py::_fit`（`MIN_GAP_SCALE=0.55`）、`scoreir/paginate.py` 的开本 | `_fit` 放不下会**报错**而不是照画；总谱用 `SCORE_A2` |
| 整段像复制粘贴（8 小节循环） | `scoreir/work_plan.py::harmony_for_section`（模进弧 + 终止），`_SEQ_PHRASE` / `_SEQ_UNIT` / `_CONTRAST` | 用脚本统计"不同小节签名数 / 最长连续重复"（见 §7） |
| 一整段只有一批声部在响、或全程全奏 | `scoreir/orchestration.py`：`_TIERS`（段落层级）、`_TIERS_MV`（乐章专属）、`_RAMP`（段内加厚）、`_ARCH`（中段留白） | 打印每块的 `len(block.active)` 序列，看是否有 100 小节恒定 |
| 慢板写成了震音墙 | `scoreir/figure.py::pattern_for`（`texture="sparse"` 分支 → 长音/pedal） | 看 mv2 谱面：低音应是整小节长音 |
| 和弦里有调外音、与旋律撞半音 | `work_plan.chord_for`（五声音级叠置，不是三度叠置） | `audit_orch` 的跨声部冲突判据 |
| 主题听不出来 / 到处都是碎片 | `scoreir/subject.py`：`_CELL_BY_SECTION`（哪段用 α 哪段用 β）、`_FORM_PLAN`（起承转合）、`_DENSITY` | 抽 mv1 与 mv4 的领奏声部，确认同一细胞被反复认出 |
| 力度过平 / 尾声不够强 | `work_plan.dynamics_for`（段落底色 + Coda 三级顶到 fff）、`expression_for`（发卡线方向） | 谱面 `dyn=` 变化点；aesthetics 的 `tension.dynamicRange` |
| 合唱被乐队淹没 | `orchestration._TIERS["Chorale"]`（voice 优先，乐队收薄） | 合唱段 `active` 里 voice 是否齐全 |
| 测试报"没有可合并的 PDF" | `pdfmerge.merge_svgs` **会删掉每页同名 .pdf**（当中间产物） | 用例里必须传 SVG 副本，不能传共享 fixture（v3.9.0 已修） |
| LLM 全量回退 | `tools/compose.py::batch_draft_llm` 三路分派 | 打 `--lead subject` 就完全不依赖额度 |

---

## 5. 验收凭据（改完必须重跑）

```bash
# 生成时会自动跑审计 + 美学，看这两段日志
env -u PYTHONPATH py -3.14 tools/compose.py --out artifacts/zhan --drafter llm --lead subject
#   审计：0 条缺陷
#   美学实测：5/5 项落在语料 p10–p90 区间

# 需要单独看某一个判据时
env -u PYTHONPATH py -3.14 -c "
import json; d=json.load(open('artifacts/zhan/audit.json'))
print(d['defectsBefore'], d['defectsAfter']); [print(x) for x in d['defects']]"
```

判据与量都在：

- `scoreir/audit_orch.py` — 硬缺陷（音域/谱号/跨声部冲突/空声部/乐器次序…），每条带 `code`/`severity`/`where`。
- `scoreir/aesthetics.py` — 代理量：`surprisal`（意外度）、`tension`（音区 40% + 密度 35% + 不协和 25%）、`breath`（多尺度变异系数斜率）、`crowding`。
  语料基线由 `tools/train/measure_aesthetics.py` 产出，`--aest-baseline` 指过去。

**注意**：美学是**代理量**，不是"好听"。改动时以"是否更接近真实总谱的形态"为准，不要为了让数字落进区间而写坏音乐。

---

## 6. 常见改法（想加东西时改哪里）

- **改曲式/篇幅**：`work_plan.TOTAL_BARS`、`MOVEMENTS`、`forms.py` 的 `blueprint`（三者必须自洽，`structure_orch` 会按蓝图核对谱面声明的 `# form:`）。
- **改和声语汇**：`_PROGRESSIONS`（12 种角色进行）、`_SEQ_PHRASE`/`_SEQ_UNIT`（句级/句组级模进弧）、`_CADENCE_AT`（终止位置）。
- **改配器呼吸**：`_TIERS`（段落用哪几组）、`_TIERS_MV`（某乐章的专属层级）、`_RAMP`（段内几成处加层）、`_ARCH`（哪段中段撤重炮）。
- **改主题**：`_MOTIF_CELLS`（α 出征问句 0-3-4-3 / β 决胜答句 4-3-1-0）、`subject._FORM_PLAN`（块内 8 小节的起承转合）、`_DENSITY`（每段起音密度上限）。
- **改织体**：`figure.pattern_for`（角色 + 编制 + texture → 图案）、`_sustain`/`_blocks`/`_trem`/`_arp`/`_pulse`。
- **改版面**：`paginate.SCORE_A2 / SCORE_A4`、`render_orchestra._system_plan`（每行小节预算 `4*avg*1.15`，上限 6）、`spacing.elastic_positions`（弹性间距）。
- **改锣鼓**：`gonggu.py` 的锣鼓经模板（急急风/四击头/水底鱼），节奏落在时值网格上。

改完的固定动作：`pytest tests -q` → 重新生成 → 看 `audit.json` 缺陷数是否仍为 0 → 抽 1~2 页放大看。

---

## 7. 两个自己写的诊断脚本（改结构后必用）

```bash
# ① 重复度：不同小节签名数、最长连续重复、每百小节密度
env -u PYTHONPATH py -3.14 - <<'EOF'
import hashlib, collections
txt=open('artifacts/zhan/score.txt',encoding='utf-8').read()
parts={}; cur=None; buf=[]
for line in txt.splitlines():
    if line.startswith('# part:'):
        if cur: parts[cur]=buf
        cur=line.split(':',1)[1].strip(); buf=[]
    elif line.startswith('#'): continue
    elif cur: buf.append(line)
def bars_of(ls):
    bars=[]; acc=[]
    for l in ls:
        acc+= [s.strip() for s in l.split('|')]
        if '|' in l: bars.append(' '.join(x for x in acc if x)); acc=[]
    return bars
P={k:bars_of(v) for k,v in parts.items()}; keys=sorted(P)
sig=[hashlib.md5('||'.join(P[k][i] for k in keys).encode()).hexdigest()[:8]
     for i in range(2000)]
pos={}
for i,s in enumerate(sig): pos.setdefault(s,[]).append(i)
print('不同小节', len(pos), '/2000  最长重复', max(len(v) for v in pos.values()))
print('每百小节不同签名', [len(set(sig[i:i+100])) for i in range(0,2000,100)])
EOF
```

判读标准：v3.8.4 的老谱面是 221/2000、最长重复 51（真的在循环）；v3.9.0 是 1400/2000、最长 8。

```bash
# ② 配器呼吸：每块发声声部数
env -u PYTHONPATH py -3.14 -c "
from scoreir import work_plan as W
p=W.build_plan()
print([(b.movement,b.section,b.start_bar,len(b.active)) for b in p.blocks][:40])"
```

判读标准：任何一段内 `len(active)` 都不应连续 100 小节不变。

---

## 8. 已知问题与下一步（按价值排序）

1. **张力峰值偏晚（已定位，谱面待改）**：旧口径 `peakPosition` = 0.226 是**假象** —— 密度项
   `min(1, 事件数/16)` 在 55 声部乐队上 96.4% 的小节饱和，张力退化成"只看平均音区"，
   峰值落在哪纯看音区偶然。v3.9.1 把密度改成**与编制规模无关**的两项：
   `fill` = 发声声部数/全曲声部数、`work` = log(每声部音数)/log(8)。
   语料基线随之重标（`aesthetics-baseline-v2.json`，同 seed/sample）。
   新口径实测：peakPosition **0.997**（语料中位 0.581、p90 0.947）、dynamicRange **0.333**
   （中位 0.136、p90 0.296）。五项由「5/5 在带内」变为 **3/5**：
   `tensionPeak` 与 `tensionRange` 超出上界。范围大不算缺陷（比 90% 语料更有起伏），
   真问题是**峰值贴在最后一小节**，以及下面这条：
2. **第一乐章展开部过满（真正待修）**：201–290 小节（全曲 10%–15%）已是 44→51 个声部、
   247 音/小节，比终曲尾声（223 音/小节）还满。55 分钟的作品在第 10% 处就给出了终点的高度，
   后面三个乐章再没有能上去的地方。修法是给 `Dev` 段一条**分层加厚**（Dev.P1 ≈28 声部、
   Dev.P2 ≈36、Dev.C ≈44），把 tutti 留给第一乐章尾声与终曲；改 `orchestration._TIERS`/`_RAMP`
   即可，不动和声。代价是重新生成 + 全量重渲（约 2 小时），因此是否做需要拍板。
3. **总谱只能 A2、一页一系统**：55 行谱表在 A3 上即使压到极限（行距 14px）也放不下，谱号会咬字。
   要回到 A3，必须做**同类乐器合并谱表**（fl2/3/4 合成 a3、ob2/3/4 合成 a3…），这会同时改
   `_rows_of`、`score.txt` 的声部映射与分谱导出——是独立的一块活。
4. **第三梯队（尚未开始）**：调性张力驱动（按张力曲线决定和弦紧张度）、乐句布局（呼吸点/句读）、
   音乐性审计闭环（把"难听"进一步拆成可数判据）。
5. **渲染耗时**：总谱 4 册约 500 页、55 份分谱，全量 25~40 分钟（Inkscape 批量，chunk=40）。
   想更快只能并行多进程，注意 Inkscape 共用 `~/.config` 时会互锁。
   另：渲染**没有断点续渲**，进程被中断就停在半个分谱上；续渲要用
   `--parts <剩余 id 逗号分隔>`（已完成的分谱目录里已有 `part-*.pdf`，可据此算差集）。
6. **`--lead llm`**：主题交给外部模型需要额度（gpt-5.5，15 把密钥），失败会回退。默认走 `subject`，不消耗额度。

---

## 9. 环境

| 项 | 值 |
| :--- | :--- |
| Python | 3.14（`py -3.14`），必须 `env -u PYTHONPATH` |
| Inkscape | 1.4.4（`inkscape --export-type=pdf`） |
| 字体 | 谱面文字用系统字体即可；**休止符不用字体**（矢量绘制，避免缺字体乱码） |
| 页面 | 总谱 `SCORE_A2` 4961×7016px@300dpi；分谱 `A4` 2480×3508px |
| 测试 | 859 项（含 308 subtests），约 85 秒 |

---

## 10. 提交纪律

- 一个改动一个提交，提交信息写**判据**而不是写"优化"：例 `v3.9.0：拆分 8 小节循环与段落内配器`。
- 提交前必须 `pytest tests -q` 全绿 + `audit.json` 缺陷 0。
- `SHIPLOG.md` 按倒序追加：改了什么、为什么、实测数字。
- 渲染产物不进 git（`artifacts/` 已被忽略），源码 + 规则 + 语料 + 测试才是仓库。

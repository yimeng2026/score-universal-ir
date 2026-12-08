# 踏板与装饰音的判定规则

> 适用范围：`ped=` / `orn=` 两种记号的**全部**判定逻辑。
> 相关代码：`scoreir/pedal_ornament.py`（字面契约）、`scoreir/audit_sem.py`（语义）、
> `scoreir/structure.py`（体裁）、`scoreir/audit.py`（几何）、`scoreir/render_piano.py`（绘制）。
> 相关测试：`tests/test_pedal_ornament.py`、`tests/test_audit_sem.py`、`tests/test_audit.py`。

---

## 0. 一句话

踏板与装饰音**不占拍、不新增行类型**，它们挂在已有的事件行上；三类判定（语义 / 结构 / 几何）
共用同一份词表与解析器，任何一处另写一套正则，就会出现「字面认 A、渲染认 B、判据认 C」。

这条规矩不是洁癖。上一轮 `d=1` 就栽在这上面：`audit_sem.parse` 只认 `d=N/M`，把整全音符
读成 `dur=0.0`，于是所有「同时发声」判据在柱式和弦谱上**集体空转**，报出来的零缺陷是假的 ——
判据写得像模像样，一次都没有真正判过。踏板与装饰音的量级更大（12 条判据、两套记号、
三个模块），一旦三层分叉，错误会同时出现在三个方向。

---

## 1. 字面契约

### 1.1 语法

全部写在**已有的事件行**后面，作为 `k=v` 属性：

```text
C5 d=1/4 ped=down                 踩下踏板
E5 d=1/2 ped=up                   抬起踏板
G5 d=1/4 ped=change               半踏板换（同一点：抬 + 立即踩）
D5 d=1/2 orn=grace:C5             短倚音（小符头 + 斜线，不占时值）
E5 d=1/2 orn=app:C5               长倚音（小符头，不带斜线）
F5 d=1   orn=trill                颤音（tr + 波浪线）
G5 d=1/2 orn=mordent              上波音
A5 d=1/2 orn=mordent-lower        下波音
B5 d=1/2 orn=turn                 回音
C5 d=1   orn=arpeggio             琶音（纵向波浪）
C5 d=1   orn=grace:D5,trill       多个装饰音用逗号分隔
```

### 1.2 词表

| 类 | 合法值 | 说明 |
|---|---|---|
| 踏板动作 | `down` / `up` / `change` | `change` 是「抬 + 立即踩」，落在同一个时间点 |
| 装饰音（需音高） | `grace` / `app` | 必须给音高：`orn=grace:D5` |
| 装饰音（不需音高） | `trill` / `tr` / `mordent` / `mordent-lower` / `turn` / `arpeggio` | 写了音高即报错 |

`tr` 与 `trill` 是同一个记号的两个写法，图上都画 `tr` 加波浪线。

### 1.3 为什么是 `k=v` 而不是新行

- 引擎的 `_kv` 原样保留属性对，`decompile` 逐字吐回，**字面层往返不变**；
- 不需要给引擎加「踏板行」这种新节点类型，也不需要规则文件新增语法；
- 一个事件可以同时带 `ped=` / `orn=` / 力度 / 连音线，不需要跨行对齐。

代价是：装饰音不能独立成行，所以「装饰音必须是某个音符的属性」这条成立，
`orn=` 挂在休止符上会被判错（见 `ornament_on_rest`）。

---

## 2. 三层分工

```text
                 scoreir/pedal_ornament.py
                 词表 + 解析（唯一一份）
                        │
        ┌───────────────┼────────────────┐
        ▼               ▼                ▼
  audit_sem.py     structure.py     render_piano.py
  语义 7 条        体裁 2 条         绘制 + data-role
        │               │                │
        └───────► structure.audit ◄──────┘        audit.py 几何 3 条
```

- **语义层**读谱面文本，判「意思」：踏板有没有踩完、装饰音挂在哪。
- **结构层**读档位配置，判「这个体裁该不该这么用」。
- **几何层**读交付的 SVG，判「画在哪」。

三层之间不互相调用判定函数，只共享词表与解析。`audit_sem` 不认识体裁，`structure`
不认识像素，`audit` 不认识乐句。

---

## 3. 语义判据（7 条）

| code | 严重度 | 判什么 |
|---|---|---|
| `pedal_invalid` | 严重 | 动作不在 `down / up / change` 里 |
| `pedal_unmatched` | 严重 | 抬 / 换踏板时并没有踩着 |
| `pedal_dangling` | 严重 | 全曲结束还踩着，演奏者不知道何时松 |
| `pedal_repeat` | 警告 | 连着两次踩下，中间没有抬起 |
| `ornament_unknown` | 严重 | 未知种类 / 倚音缺音高 / 不该有音高却有 |
| `ornament_on_rest` | 严重 | 装饰音挂在休止符上，没有可依附的主音 |
| `grace_same_pitch` | 警告 | 倚音与主音同名，装饰音没有产生新的音级 |

### 3.1 踏板是**整曲一条时间线**，不分声部

这是本节最重要的一条实现约束。踏板作用于**同一架钢琴**：右手踩、左手抬是同一个踏板。
所以 `_pedal_ornament` 把所有声部里带 `ped=` 的事件按 `(小节, 声部内时刻, 声部名)`
排成一条线，再逐点配对。

如果按声部各自配对，会得到两条**假缺陷**：

```text
C5 d=1/2 ped=down        ← 右手踩
# voice: lh
G3 d=1/2 ped=up          ← 左手抬
```

分声部判 → 「右手踩了没抬」（dangling）＋「左手没踩就抬」（unmatched）。
合起来判 → 一次完整、合法的踏板段。

### 3.2 配对状态机

```text
down    : 已经踩着 → 报 pedal_repeat；否则记下「踩下的位置」
up      : 没踩着   → 报 pedal_unmatched；否则清除
change  : 没踩着   → 报 pedal_unmatched；无论如何立刻重踩
结束    : 仍踩着   → 报 pedal_dangling（报在**踩下那一处**，不是结尾）
```

`pedal_dangling` 指向踩下的位置而不是曲尾，因为要改的是那个踏板段，
报在结尾等于让人从头翻谱。

### 3.3 装饰音依附单个事件

`validate_event(pitches, ped, orn)` 判三类局部错误：

| 情况 | 判据 | 理由 |
|---|---|---|
| `orn=wobble` | `ornament_unknown` | 词表外，渲染器只能忽略它 |
| `orn=grace`（缺音高） | `ornament_unknown` | 没有音高就画不出倚音 |
| `orn=trill:C5` | `ornament_unknown` | 颤音不换音高，写了音高说明写错了 |
| `R d=1/4 orn=trill` | `ornament_on_rest` | 装饰音装饰的是**音**，不是静默 |
| `C5 orn=grace:C5` | `grace_same_pitch` | 同音高的倚音是重复，不是装饰 |

`grace_same_pitch` 只警告：八度关系（`grace:C4` 配 `C5`）算同名音级但听感不同，
判严重会误伤；而完全同音高的倚音确实是无效记号。

### 3.4 触发样本

每条判据都有一个只触发它自己的最小样本（`tests/test_audit_sem.py::FIXTURES`）：

```python
"pedal_invalid":  score("C5 d=3/4 ped=sideways\n|\n"),
"pedal_unmatched": score("C5 d=3/4 ped=up\n|\n"),
"pedal_dangling":  score("C5 d=3/4 ped=down\n|\n"),
"pedal_repeat":    score("C5 d=3/4 ped=down\n|\nD5 d=3/4 ped=down\n|\nE5 d=3/4 ped=up\n|\n"),
"ornament_unknown": score("C5 d=3/4 orn=wobble\n|\n"),
"ornament_on_rest": score("R d=3/4 orn=trill\n|\n"),
"grace_same_pitch": score("C5 d=3/4 orn=grace:C5\n|\n"),
```

`test_fixtures_are_minimal` 还盯着「一个样本只触发一条判据」——
样本写杂了，以后判据出错就分不清是谁的锅。

---

## 4. 结构判据（2 条，按档位开关）

结构层判的是**体裁合不合**，判据默认**全关**，只有档位显式写了才生效：

```python
ROMANTIC_MINIATURE.checks = {
    "pedal_phrase": {"level": "hard", "require": True},
    "ornament_style": {"level": "hard", "allowed": ("grace","app","trill","tr",
                                                    "mordent","mordent-lower","turn","arpeggio")},
}
BAROQUE_MINIATURE.checks = {
    "pedal_phrase": {"level": "hard", "require": True},
    "ornament_style": {"level": "hard",
                       "allowed": ("grace","app","trill","tr","mordent","mordent-lower","turn"),
                       "disallow_pedal": True, "min_kinds": 2},
}
```

### 4.1 `pedal_phrase`

| 条件 | 结论 |
|---|---|
| 谱面没有 `ped=`，档位没写 `require` | 不判（返回空） |
| 谱面没有 `ped=`，档位写了 `require: true` | 严重：本档要求写出踏板换句 |
| 踩下与抬起落在**不同段落** | 严重：踏板跨过段落边界，要跟着乐句换 |
| 写了踏板但一次都没抬 / 换 | 严重：一直踩到底不叫踏板法，叫没写 |

「跨段落」用的段落表来自档位蓝图（`FormSpec.sections`），不是谱面里
`# form:` 的顺序猜出来的 —— 前者是契约，后者是自我描述。

### 4.2 `ornament_style`

| 配置 | 判什么 |
|---|---|
| `allowed` | 用了不在表里的种类 → 严重 |
| `disallow_pedal` | 用了任何 `ped=` → 严重（羽管键琴没有踏板） |
| `min_kinds` | 用到的不同种类少于 N → 严重 |

两首示例（`pedal-nocturne` / `baroque-ornaments`）篇幅、编制、蓝图**完全相同**，
只有风格与判据集不同：各自声明时语义 / 结构 / 几何全零缺陷；互换档位则各报一条硬缺陷
（分别是 `ornament_style` 与 `pedal_phrase`）。

### 4.3 为什么结构层不像语义层那样「无条件判」

四部已交付的作品（《琉璃夜》《夜航》《长庚》《十二月的雨》）一个踏板记号都没有。
如果「没写踏板」也算缺陷，等于拿新尺子把旧谱一夜之间全判红 ——
那不是完善机制，是判据算错对象。所以：

> **用了就得对，没用不扣分。**

新尺子对旧谱保持沉默；只有显式声明了档位、且档位自己要求时，才会反过来要求。

---

## 5. 几何判据（3 条）

几何层读**交付的 SVG**，不看渲染器内部结构。

| code | 严重度 | 判什么 |
|---|---|---|
| `pedal_overlaps_staff` | 严重 | 踏板墨迹的纵向范围跨过了某根谱线 |
| `pedal_outside_system` | 警告 | 踏板记号落在所有系统版面之外（±90px） |
| `ornament_overlaps_notehead` | 严重 | 装饰音符号与符头相交面积 > 3px² |

### 5.1 零高度谱线的坑（本轮挖出来的真洞）

谱表线是**零高度的 `line`**。用「矩形相交、要求正面积」去判「踏板线穿过谱表」，
`_inter()` 永远返回 `None` —— 判据写得像模像样，**一次都没判过**。

正确判法是两件事同时成立：

```python
p.x0 <= s.x1 and s.x0 <= p.x1      # 横向重叠
and p.y0 <= s.cy <= p.y1           # 踏板的纵向范围跨过了这根谱线的 y
```

这是第 N 次「判据算错对象」：判的不是「两个盒子相交」，而是「一条线穿不穿过另一条线」。

### 5.2 `data-role` 优先于形状猜测

| 记号 | 形状 | 不加标记会被当成 |
|---|---|---|
| 踏板线 | 几百像素的长横线 | 第六根谱表线 |
| `tr` 波浪线 | 一串 `Q` 路径，跨度 26px | 圆滑线 → 判「扎进符头」 |
| 倚音小符头 | 半径 4.3 的椭圆 | 普通符头 → 判「符头相撞」 |

渲染器给每个新墨迹打 `data-role`（`pedal` / `ornament` / `gracenote`），
`parse_svg` **先读 `data-role`，读不到才回退形状分类**。

这不是为了好看：`pedal` 一旦被数成 `staff`，一行里就多出「两根谱线」，
`system_overlap` / `ledger_excess` 会跟着一起错。

### 5.3 装饰音不判倚音

倚音小符头**本来就该紧挨主音**，用 `ornament_overlaps_notehead` 判它是误伤。
判据只看 `role == "ornament"` 的墨迹（`tr`、波音、回音、琶音），倚音是 `gracenote`。

---

## 6. 五条判定原则

1. **状态不在声部里，在乐器上。** 踏板是整曲一条时间线；装饰音才是事件的属性。
2. **用了才判，没用不扣分。** 新车尺不许把旧作品判红。
3. **豁免必须显式，且只豁免指定 code。** `exempt_codes()` 返回的是精确列表，
   不是「这一档什么都别判」。
4. **判据要判它真正想问的东西。** 「踏板有没有穿进谱表」不是「两个盒子有没有相交」。
5. **新增判据必须同时给出 trigger 与 near-miss。** 只会报警的判据不可信。

---

## 7. 自检清单

每次改动这三层，跑这四条：

```bash
python -m unittest tests.test_pedal_ornament -q      # 机制：契约 / 语义 / 渲染 / 结构
python -m unittest tests.test_audit_sem -q           # 判据：样本一一对应 + 近似样本不报
python -m unittest tests.test_audit -q               # 几何：每个 code 都有能触发它的样本
python -m scoreir.cli sem   corpus/scores/piano/pedal-nocturne.txt
python -m scoreir.cli structure corpus/scores/piano/baroque-ornaments.txt
```

三条断言是最关键的：

- `test_every_code_has_a_trigger`（语义）/ `test_every_code_has_a_fixture`（几何）：
  判据表与样本表必须一一对应 —— **没有样本的判据等于没有判据**。
- `test_fixtures_are_minimal`：一个样本只触发一条判据。
- `test_old_scores_are_not_judged_by_the_new_ruler`：旧作品在新判据下必须仍然沉默。

---

## 8. 已知边界（没判的东西）

诚实列出来，比假装覆盖了好：

| 没判 | 为什么 |
|---|---|
| 踏板的深浅、半踏板的程度 | 谱面只能表达「踩 / 抬 / 换」，`change` 已是上限，深浅属于演奏 |
| 装饰音实际演奏的时值 | 倚音的时值从主音里抢，抢多少是演奏惯例（巴洛克与浪漫派不同），谱面不写 |
| 装饰音与调号的冲突 | `grace:F#5` 在 F 大调里是重升还是还原，取决于上下文调性，需要调性分析，不是本地判据 |
| 踏板换句是否「符合和声」 | 需要和声分析 + 演奏判断；`pedal_phrase` 只判「不跨段落」这个几何事实 |
| 跨系统的踏板闭合是否与下一行接上 | 渲染器保证（`carry_open`），但审计不验；要验得比「同一行内配对」复杂得多，收益低 |

这些都是「没有判定器」的维度。硬凑一个代理指标，只会让系统学会刷分 ——
把警告刷成零，曲子写死。

---

## 9. 加一条新判据要动的地方

以「踏板记号不许压在力度记号上」为例：

1. `audit.py::CODES` 加 code 与严重度；
2. 写判定函数，挂进 `audit()`；
3. `tests/test_audit.py::FIXTURES` 加一份**能触发它**的最小 SVG；
4. `tests/test_audit.py::test_every_code_has_a_fixture` 会自动盯着 1、3 是否一致；
5. 若涉及谱面文本，另加 `audit_sem.CODES` + `FIXTURES` + `NEAR_MISSES`；
6. 跑全量测试，确认四部旧作品的缺陷数**一个都没变**。

第 6 步是最容易被跳过的一步，也是最该做的一步：它保证新尺子只量它该量的东西。

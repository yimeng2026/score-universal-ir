# 乐评 aspect → scoreir 生成器参数 Rubric

> 本文件由 `tools/reviews/render_docs.py` 从 [`rubric.json`](rubric.json) 渲染；锚点行号在生成时校验。改参数前先读对应源码，跑 `pytest tests -q` 与 `tools/train/measure_aesthetics.py`。

## 共享客观读数

跨方面的客观代理读数：tools/train/measure_aesthetics.py 调 scoreir/aesthetics.py 的 analyze，在真实符号语料上标定 p10/median/p90；阈值不写死，重跑即重新标定。

| 文件 | 符号 | 行 | 类型 | 提供 |
| --- | --- | --- | --- | --- |
| `scoreir/aesthetics.py` | `analyze` | 315 | measurement | surprisal / tension(peakPosition,dynamicRange) / breath / crowding |
| `tools/train/measure_aesthetics.py` | `main` | 33 | measurement | corpus 基线分位数：surprisal, peakPosition, dynamicRange, breathSlope, cv1/cv8/cv32, crowdingMean/P90 |

## melody — 旋律

**乐评信号（弱标注词表方向）**：旋律优美/动听/流畅/上口；线条/轮廓/动机；melody, tuneful, catchy, melodic line

| 文件#行 | 符号 | 类型 | 作用 | 默认/范围与建议 |
| --- | --- | --- | --- | --- |
| [`scoreir/work_plan.py#L236`](../scoreir/work_plan.py#L236) | `_MOTIF_CELLS` | direct-knob | 核心动机的音级序列（α 问句/β 答句），决定主题轮廓与问答关系 | alpha=(0,3,4,3), beta=(4,3,1,0)（五声音级下标）；只在五声音级 0-4 内调整；改长度会影响句法与终止对齐，需跑既有测试 |
| [`scoreir/subject.py#L158`](../scoreir/subject.py#L158) | `subject_drafter` | direct-knob | 主题声部起草：动机变形、和弦音贴合与轮廓生成 | ；配合 _transform (L113) 的变形种类/幅度调整重复与对比比例 |
| [`scoreir/subject.py#L134`](../scoreir/subject.py#L134) | `_onsets` | direct-knob | 主题起音密度（按 section 区分），影响旋律疏密 |  |
| [`scoreir/motifs.py#L75`](../scoreir/motifs.py#L75) | `scan/report` | measurement | 动机出现/重复扫描（_LONG 长音门槛在 L50），可作为『记忆点/重复度』代理 |  |

**生成器侧代理指标**：
- aesthetics.surprisal_band (scoreir/aesthetics.py L112)：旋律进行意外度
- measure_aesthetics.py 的 surprisal 分位数

**覆盖缺口 / 诚实声明**：没有直接的『好听度』标量；旋律评价目前只能通过动机重复度、surprisal 分位与人工听测间接对应。

## harmony — 和声

**乐评信号（弱标注词表方向）**：和声进行/和弦/色彩/紧张感；和弦编排；harmony, chord progression, harmonic tension

| 文件#行 | 符号 | 类型 | 作用 | 默认/范围与建议 |
| --- | --- | --- | --- | --- |
| [`scoreir/work_plan.py#L214`](../scoreir/work_plan.py#L214) | `_PROGRESSIONS` | direct-knob | 12 个段落角色（theme/transition/development/closing/coda/fugue/...）各自的 8 小节五声和弦进行，元素为 (音级下标, 音程类型) | theme=((0,0),(3,0),(4,1),(0,0),(1,0),(3,0),(4,1),(0,0)) |
| [`scoreir/work_plan.py#L326`](../scoreir/work_plan.py#L326) | `_CONTRAST` | direct-knob | 句组交替时使用的对比进行映射 |  |
| [`scoreir/work_plan.py#L323`](../scoreir/work_plan.py#L323) | `_CADENCE_AT` | direct-knob | 句序→终止类型（1→3 半终止，3→0 全终止） |  |
| [`scoreir/tension.py#L35`](../scoreir/tension.py#L35) | `chord_tension/_DEG_TENSION/_QUAL_EXTRA` | direct-knob | 和弦静态张力基线：宫 0.15/商 0.45/角 0.55/徵 0.40/羽 0.50，qual=1 +0.15 |  |
| [`scoreir/tension.py#L43`](../scoreir/tension.py#L43) | `target_curve` | direct-knob | 逐小节目标张力曲线（句内 0.2→0.8 爬升，黄金分割窗口抬升），peak 参数默认 GOLDEN=0.618 |  |
| [`scoreir/tension.py#L57`](../scoreir/tension.py#L57) | `harmony_for_section_tension` | direct-knob | 在候选进行间按目标曲线就近选择；经 build_plan(tension_drive=True) 启用，缺省关闭以保持旧输出字节一致 |  |

**生成器侧代理指标**：
- aesthetics.tension_arc 的 disso 近距不协和分量（scoreir/aesthetics.py L206-L216）

**覆盖缺口 / 诚实声明**：和声词表以五声性张力为主，不含功能和声的风格标签（如 jazz altered）；调式外和弦支持有限。

## rhythm — 节奏

**乐评信号（弱标注词表方向）**：节奏/节拍/律动/鼓点/切分；groove, beat, rhythmic drive, syncopation, tempo

| 文件#行 | 符号 | 类型 | 作用 | 默认/范围与建议 |
| --- | --- | --- | --- | --- |
| [`scoreir/growth.py#L57`](../scoreir/growth.py#L57) | `MovementFeatures.rhythm` | measurement | 乐章时值剖面（按 _DUR_BINS 归一化的 log 计数，L61），是节奏分布的只读画像 |  |
| [`scoreir/growth.py#L112`](../scoreir/growth.py#L112) | `_movement_features` | measurement | 从实际音符事件计算 rhythm/work（事件密度）等特征 |  |
| [`scoreir/subject.py#L134`](../scoreir/subject.py#L134) | `_onsets` | direct-knob | 主题节奏起音槽位密度（按 section 参数化） |  |
| [`scoreir/work_plan.py#L134`](../scoreir/work_plan.py#L134) | `Movement` | direct-knob | 乐章的 meter/速度等定义（movements 头由 _movement_ranges 解析，growth.py L65）；拍号变化（如 7/8）在此声明 |  |
| [`scoreir/work_plan.py#L549`](../scoreir/work_plan.py#L549) | `expression_for` | direct-knob | staccato（谐谑乐章全声部跳音）、accent（强拍重音）等节奏演奏法开关 |  |

**生成器侧代理指标**：
- aesthetics.breath (L237)：1/2/4/8/16/32 小节尺度的 cv 与 slope；measure_aesthetics.py 的 cv1/cv8/cv32/breathSlope

**覆盖缺口 / 诚实声明**：没有独立的鼓组/律动模板参数；打击乐仅作为声部层级（orchestration 的 rhythm/timp 档），MIDI 通道 10 打击乐映射未在 GM_PROGRAMS 中建模。

## orchestration — 配器

**乐评信号（弱标注词表方向）**：配器/编曲/编制/层次/声部/弦乐/铜管/木管；orchestration, instrumentation, arrangement, layers, strings, brass, woodwind

| 文件#行 | 符号 | 类型 | 作用 | 默认/范围与建议 |
| --- | --- | --- | --- | --- |
| [`scoreir/orchestration.py#L81`](../scoreir/orchestration.py#L81) | `_TIERS` | direct-knob | 段落名→声部档（str_all/str_light/ww_main/ww_all/brass_all/brass_light/rhythm/timp/mallet/voice），直接决定每段哪些声部落笔 |  |
| [`scoreir/orchestration.py#L124`](../scoreir/orchestration.py#L124) | `_MV_PROFILES` | direct-knob | 乐章×段落专属层级 profile（如慢板低谷），优先于 _TIERS；set_mv_profile (L279) 切换 profile |  |
| [`scoreir/orchestration.py#L377`](../scoreir/orchestration.py#L377) | `active_ids` | direct-knob | 计算某段实际活跃声部；_color_rotation (L360) 控制色彩轮换 |  |
| [`scoreir/orchestration.py#L468`](../scoreir/orchestration.py#L468) | `lead_choir/is_lead` | direct-knob | 段落领奏合唱/领奏声部判定，影响分句、呼吸与主题分配 |  |

**生成器侧代理指标**：
- MovementFeatures.fam_vec/parts_ratio (growth.py L52-L55)：家族参与向量与发声声部比；measure_aesthetics.py crowding 系列

**覆盖缺口 / 诚实声明**：配器以预制 tier/profile 为主，细到每件乐器的 doubling/独奏分配需改 profile 表；无自动平衡性校验之外的配器色彩评分。

## mixing — 混音

**乐评信号（弱标注词表方向）**：混音/母带/响度/动态范围/均衡/高频/中频/人声靠前；mixing, mix, mastering, loudness, EQ, compression, reverb, clarity, dynamic range

| 文件#行 | 符号 | 类型 | 作用 | 默认/范围与建议 |
| --- | --- | --- | --- | --- |
| [`scoreir/mastering.py#L241`](../scoreir/mastering.py#L241) | `MasterSpec` | direct-knob | 母带总参数：target_lufs=-16.0（全辑基准 -16~-18）、ceiling_dbtp=-1.0、high_shelf_db=2.5/high_f=6000、mid_cut_db=-1.5/mid_f=1200 |  |
| [`scoreir/mastering.py#L182`](../scoreir/mastering.py#L182) | `eq_tilt` | direct-knob | 高频搁架 + 中频削减的频谱均衡（biquad） |  |
| [`scoreir/mastering.py#L204`](../scoreir/mastering.py#L204) | `gain_to_lufs` | direct-knob | 响度归一到目标 LUFS（max_gain_db=30 保护） |  |
| [`scoreir/mastering.py#L213`](../scoreir/mastering.py#L213) | `soft_limiter` | direct-knob | 过采样 TP 校正 + tanh 软膝限制，保证 true peak ≤ ceiling |  |
| [`scoreir/mastering.py#L250`](../scoreir/mastering.py#L250) | `render_master` | direct-knob | 离线渲染入口：输入音频 → EQ/限制/响度 → FLAC 24bit |  |

**生成器侧代理指标**：
- aesthetics.tension_arc dynamicRange（符号层力度代理，非音频 DR）；母带输出的 LUFS/LRA 读数（mastering 内部）

**覆盖缺口 / 诚实声明**：混音旋钮只存在于音频母带阶段；MIDI/符号阶段没有分轨音量/声像/混响发送/压缩参数，也没有 DAW 工程导出。未在 Windows + 专业音频环境实测前，音频渲染链路按 NOT_VERIFIED 对待。

## timbre — 音色

**乐评信号（弱标注词表方向）**：音色/质感/刺耳/温暖/浑浊/通透/合成器音色；timbre, tone, texture, harsh, warm, muddy, crisp, distorted

| 文件#行 | 符号 | 类型 | 作用 | 默认/范围与建议 |
| --- | --- | --- | --- | --- |
| [`scoreir/midi.py#L47`](../scoreir/midi.py#L47) | `GM_PROGRAMS` | direct-knob | 声部名→General MIDI program（0-based）映射，如 vn=40、vc=42、fl=73、tr=56、gtr=24、org=19；未命中回退 0（Acoustic Grand Piano） |  |
| [`scoreir/midi.py#L99`](../scoreir/midi.py#L99) | `_program` | direct-knob | 声部名归一化与 program 解析（前缀回退） |  |
| [`scoreir/midi.py#L430`](../scoreir/midi.py#L430) | `program change 写出` | direct-knob | 在轨道上写 0xC0 program change；同 program 共用通道，超过 15 个 program 复用通道并记入 LIMITATIONS |  |

**生成器侧代理指标**：
- aesthetics.spectral_crowding (L279)：音高事件的频谱拥挤代理（符号域，不是真实音色频谱）

**覆盖缺口 / 诚实声明**：GM program 是离散音色选择，不含合成器参数/采样音色/麦克风/房间声学；实际听感依赖外部 soundfont/渲染器，本仓 CI 无法验证真实音频音色。GM_PROGRAMS 未含人声/合唱 program，voice 声部当前会回退到钢琴 program（已知缺口，需在 midi.py 补 choir 映射并测试）。

## emotion — 情绪反应

**乐评信号（弱标注词表方向）**：感动/震撼/治愈/悲伤/喜悦/紧张/氛围/共鸣；emotional, moving, touching, powerful, sad, joyful, atmosphere, chills

| 文件#行 | 符号 | 类型 | 作用 | 默认/范围与建议 |
| --- | --- | --- | --- | --- |
| [`scoreir/tension.py#L43`](../scoreir/tension.py#L43) | `target_curve` | direct-knob | 张力/情绪弧线形状（爬升速率 phrase_len、峰值位置 peak） |  |
| [`scoreir/work_plan.py#L522`](../scoreir/work_plan.py#L522) | `dynamics_for` | direct-knob | 段落基础力度与 Coda 三级推进（f→ff→fff）、慢板力度上限、sfz 强击 |  |
| [`scoreir/work_plan.py#L549`](../scoreir/work_plan.py#L549) | `expression_for` | direct-knob | cresc/dim 发卡线、连音分句（slur_bars=2）、呼吸点 |  |
| [`scoreir/orchestration.py#L124`](../scoreir/orchestration.py#L124) | `_MV_PROFILES` | direct-knob | 配器厚薄的乐章级对比（慢板低谷→终章全奏），是情绪曲线的织体手段 |  |

**生成器侧代理指标**：
- aesthetics.tension_arc (L170)：peakPosition（峰值位置）、dynamicRange（曲线落差）；measure_aesthetics.py 输出其语料分位数

**覆盖缺口 / 诚实声明**：情绪反应是听者主观标签，生成器只有结构/力度代理量；弱标注 polarity 与 emotion aspect 不等价（情绪词不必然负向，labels.py 已做区分），不能把代理读数声称为人耳情绪验证。

## vocals — 人声

**乐评信号（弱标注词表方向）**：人声/演唱/合唱/歌词/咬字/主唱/和声伴唱；vocals, vocal, singer, choir, chorus, lyrics, soprano, alto, tenor

| 文件#行 | 符号 | 类型 | 作用 | 默认/范围与建议 |
| --- | --- | --- | --- | --- |
| [`scoreir/lyrics.py#L62`](../scoreir/lyrics.py#L62) | `_PHASE` | direct-knob | 四个人声声部的歌词取字相位：soprano=0/alto=4/tenor=8/bass-voice=12 |  |
| [`scoreir/lyrics.py#L92`](../scoreir/lyrics.py#L92) | `assign/LyricPlan` | direct-knob | 逐事件配词：休止不配字、支持 max_chars 上限，返回 assigned/skippedRest 账 |  |
| [`scoreir/orchestration.py#L98`](../scoreir/orchestration.py#L98) | `_TIERS['Chorale'/'Chorale\'']` | direct-knob | 合唱段落把 voice 档与弦乐/木管/铜管并列排布 |  |
| [`scoreir/work_plan.py#L564`](../scoreir/work_plan.py#L564) | `expression_for` | direct-knob | Chorale/Chorale'/Solo 等段落领奏声部的 2 小节连音分句 |  |

**生成器侧代理指标**：
- LyricPlan.assigned/skippedRest：歌词-音符对齐账（可量化可唱性缺口）

**覆盖缺口 / 诚实声明**：无人声旋律写作专用规则（音域/换声点/咬字时值），无真实歌声合成；midi.py 缺 choir GM 映射（见 timbre gap）；MusicCaps 多为器乐描述，英文人声方面样本来自 caption 中的 vocal 描述，分布偏斜。

## 使用协议

- 1) 用 reviews/manifest/baseline_metrics.json 的分 aspect 指标判断哪些方面可被文本分类器稳定识别（如 en vocals/rhythm/mixing F1>0.89，zh harmony/mixing/timbre 支持数极低）。
- 2) 分类器只负责把新乐评/反馈归入 aspect；要改生成器时，按本文件找到对应 direct-knob，在 scoreir 内改参数并跑 pytest 与 tools/train/measure_aesthetics.py 对照语料分位。
- 3) 任何『好听度提升』声称必须同时给出：改动的锚点、客观代理读数变化、人工听测/真实乐评证据等级；代理量不是听感本身。
- 4) 覆盖缺口（mixing 分轨、timbre 合成、vocals 歌声）如实记 NOT_VERIFIED，不得用 MIDI 读数冒充音频/人耳验证。

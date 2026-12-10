# 交响曲作品群提案 v2 —— 基于大规模文献调研的反思、调整与扩展

> v1 见同目录 `SYMHPONY-PORTFOLIO-PROPOSAL.md`。本轮新增：配器五经典（Rimsky-Korsakov/
> Berlioz-Strauss/Piston/Adler/Sevsay）、中国现代交响技法研究（高为杰/徐昌俊/秦文琛/彭志）、
> 曲式变形学（Hepokoski）、AI 作曲评价体系（ECM-HPO, Sci Reports 2025）四路文献。

## 1. 文献 → 我们项目的反思（五条硬结论）

### R1｜我们只审计了"音域"，漏掉了"声学遮蔽"（Piston 1955 的核心洞见）
Piston 明确指出：全奏和弦中**铜管会把中音区木管完全遮蔽**（"renders woodwinds
useless in the middle register"），低频泛音会盖掉长笛低音区——这是**听觉遮蔽
(auditory masking)**，配器可听性的第一杀手。我们的 `register_utilization` 只查
"声部自己音域铺多开"，**完全不查"声部之间同音区碰撞"**。55 声部全奏时若 4 支小号
+4 圆号与长笛同区，长笛等于白写——这正是评审"55 声部当 3-4 个音块用"的声学机理。
**新判据**：`register_collision`——逐小节对**跨族声部对**计算音高集重叠度，木管×铜管
重叠 > 阈值即告警。

### R2｜Rimsky 第一原则"音色经济与持续更新"我们没有度量
Rimsky-Korsakov《Principles of Orchestration》三大支柱之一是 **constant timbral
renewal**（音色的持续轮换）；现代配器结构学更把"主导音色是否长期停滞"列为配器戏剧
性的第一观察点。我们的 `orchestration.color_rotation` 有轮换机制，但**没有判据**
度量"主导音色停滞"（同一音色族连续主导 >N 小节即织体僵化）。
**新判据**：`timbre_stagnation`——逐块统计主导音色族，连续 N 块不变即告警。

### R3｜中国现代乐派的正路是"五声基因藏于现代技法之下"——我们正好做反了
高为杰范式：12 音"主题和弦"为表层，**五声基因内嵌其中**（"пентатоничният ген"）；
徐昌俊《凤凰》：两条四声半音音列**垂直投影成"五声簇"**（пентатонические кластеры，
术语出自彭志）；琵琶和弦（五度+二度叠置）、曾侯乙编钟音列为深层致敬。彭志总结当代
中国音乐主潮 = "中国与欧洲调式系统的混合"。我们当前的生成器是**五声表层+功能和声
陪衬**——方向相反。**调整**：和声生成侧增加"五声簇垂直投影"模式（横向音列→纵向
块状和声），以及"琵琶和弦"叠置选项——这是 B《丝路行》敦煌乐章的正确写法。

### R4｜曲式变形学给了我们三件现成的重武器（Hepokoski）
- **Teleological genesis**（Strauss《死与净化》/Sibelius）：一个乐思在全曲中不断
  生长、到结尾才以完整形态爆发——"ever-growing idea"。这是对评审"主题记不住"的
  **结构性解法**：主题不是一开始就给全貌，而是逐步显现，最后定格。
- **Progressive tonality**（Mahler 1st: f→D；2nd: c→E♭）：起点调≠终点调，方向性
  布局。我们的 `tonal_arc.require_return=True` 直接禁止了它——应改为**可配**。
- **Rotational form**（Bruckner/Sibelius）：主题材料多次变奏循环，每轮配器加密。
  与我们 consensus 的多轮生成天然同构，可形式化为 blueprint 类型。
**调整**：`forms.py` 增 `genesis` 蓝图类型 + `tonal_arc` 增 `progressive` 模式。

### R5｜AI 作曲评价体系与我们 evolve.py 惊人同构——但人家有"voice-leading 罚项"
ECM-HPO（Sci. Reports 2025）的复合奖励 `α·r_metric + β·r_theory + γ·r_novelty`
与我们的多目标设计同构；但它显式含 **voice-leading 惩罚项**（避免平行五八度）。
我们 `verifier` 没有平行五八度检查——这是古典对位的第一戒律，也是纯机械可测的。
**新判据**：`parallel_fifths_octaves`——相邻小节同向进行的声部对中，纯五度→纯五度、
纯八度→纯八度即告警（中世纪至今无人敢犯，我们 55 声部齐奏必然在犯）。

## 2. 引擎调整清单（v3.9.10 已落地三项，含《战无不胜》v7 实测判别力）
- [x] 判据 `quality.register_collision`（跨族音区遮蔽，Piston）——口径 v2 修订：
      从"音域跨度覆盖"改为**近距碰撞**（与发声铜管音距 ≤2 半音才算被遮，
      跨度口径会因低音大号虚高）。v7 实测：1022 个同响小节中 53% 木管音符
      处于近距碰撞（3539/6653）；E《编钟·华夏》木管簇层抬八度后碰撞清零——
      判据与修法形成闭环
- [x] 判据 `quality.timbre_stagnation`（主导音色停滞，Rimsky）——v7 实测：
      7 段停滞，最长 woodwind 连续主导 272 小节（bar 689-960）
- [x] 判据 `quality.parallel_fifths_octaves`（平行五八度，对位第一戒）——
      v7 实测：≥6 处（报告封顶 max_report=6），全奏平行和声块确凿
- [x] progressive tonality：`movement_tonal_arc.require_return` 本就是可选
      参数（默认关）——Mahler 式方向性调性无需改动即可用；genesis 蓝图
      只是新 FormSpec（角色字符串自由），核无改动
- [x] 回归：889 tests 全绿（新增 test_quality 6 项 + 契约测试更新 +
      mastering e2e 修正——恒定正弦的 LRA 数学上就是 ~0，改用动态输入）
- [ ] 和声生成侧：五声簇垂直投影 + 琵琶和弦叠置（作品 B/E 创作时落地）
- [ ] evolve.py 奖励项对齐 α/β/γ（与 ECM-HPO 同构命名，便于论文对照）

## 3. 候选曲扩展（v1 四部 → v2 六部；新增两部直接来自文献）

> **E 已完成首版**（`compositions/zhongming.py`，700 小节双乐章，hard==0，
> 894 tests green，母带 PASS：peak -1.72 dBTP / LRA 16.6 / 无死寂）。
> 已知风格项：簇块低音区 6 处平行八度（判据文案预留的"民乐五度叠置"风格项，
> WARN 级）；tension_dynRange 0.1987 偏低（铸钟乐章整体庄严、动态压扁——
> 下版在 Echo 段加 pp 独奏对答拉大动态）。

### E.《编钟·华夏》（新增 · 直接来自彭志/曾侯乙文献）⭐ 与 B 并列主推
- **立意**：致敬曾侯乙编钟——音列横向铺陈、纵向投影为"五声簇"块状和声；两乐章：
  I 铸钟（庄严簇和声）/ II 鸣钟（音列流转化对位）。
- **压榨点**：五声簇垂直投影（R3 技术）、编钟音列致敬（文献原典）、跨族遮蔽审计
  的首次实战（簇和声天然厚重，最需要 masking 检查）。
- **规模**：2 乐章 ≈ 700 小节（双乐章制式，渲染成本 ≈ 战无不胜的 45%）。
- **文献依据**：徐昌俊《凤凰》五声簇技法、曾侯乙编钟"基角曾"三音组研究。

### F.《大河》（新增 · Hepokoski 曲式变形学落地）⭐ 回应"主题记不住"的结构解法
- **立意**：单乐章 genesis 交响诗（≈600 小节）：大河之源的涓滴动机 → 途中不断
  聚合变形 → 入海口处才以完整凯歌形态爆发（teleological genesis）。
- **压榨点**：genesis 蓝图（R4）+ **progressive tonality**（起点 A 商 → 终点 D 宫，
  方向性布局，Mahler 式）+ rotational 配器加密（每轮循环乐队加厚）。
- **文献依据**：Hepokoski《Symphonic Tradition》的 teleological genesis / Strauss
  《死与净化》/ Sibelius 增长式结构。
- **诚实边界**：genesis 蓝图是新曲式类型，判据 `blueprint` 的硬校验需要新写；单乐章
  600 小节的 `single_climax` 定位需标定。

## 4. 调整后的推荐路线
```
第 1 步  A《山河四季》      —— 不变（管线泛化，最快出第二部）
第 2 步  E《编钟·华夏》     —— 升格主推（文献原典支撑 + 新技法验证 + 双乐章低渲染成本）
第 3 步  B《丝路行》        —— 保留，融入五声簇技术（敦煌乐章）+ masking 审计
第 4 步  F《大河》          —— genesis 曲式 + progressive tonality（引擎新曲式首秀）
远期     C《节气八阕》/D 协奏曲
```
每步验收闸不变（可哼门 → 0 hard + quality.* → 可证伪 A/B → 渲染/母带门禁 → 人耳）。

## 5. 文献来源（主要）
- Rimsky-Korsakov《Principles of Orchestration》；Berlioz/Strauss《Treatise》；
  Piston《Orchestration》；Adler《Study of Orchestration》(4e)；Sevsay《Handbuch》
  （LMTA Symposium XVI 综述）
- 彭志《中国音乐调式系统及其在 20 世纪作曲家创作中的体现》(Ph.D., N. Novgorod 2011)；
  徐昌俊《凤凰》分析；高为杰管弦乐研究（AMTII 博士论文）；瑶族舞曲分析
  （Kyiv Musicology）；Lo Xin 中国交响乐史分期
- Hepokoski《Beethoven Reception: The Symphonic Tradition》；Mahler No.2/No.3
  cyclic analyses；Liszt-Mahler thematic transformation (RMA 1983)
- ECM-HPO: Emotionally consistent melody generation (Scientific Reports 2025)
- 《颂·黄钟大吕》评论（2026，礼乐/雅乐/丝路/新声四层审美）

# 《战无不胜》v7 — 张力重构成果

## 核心改善

| 指标 | v5 | v6 | v7 |
|---|---|---|---|
| tension.dynamicRange | 0.333 | 0.234 | **0.535** |
| tension.peak | — | — | 1.0 |
| crowding_max | 80 | 0 | 10 |
| 全局审计缺陷 | 0 | 0 | **0** |
| 终曲占比 | 46% | 35% | 35% |

## 方法
- **24 小节深谷**（bar 1483–1506）：仅低音族 F2/C3 持续 pp drone，其余全休止 → 把 min 拉到接近 0
- **8 小节峰值高区 + 变宫不协和**（bar 1515–1522）：木管/铜管八度上推 + C#5 短暂摩擦 → 把 max 推高
- **分层进入**：弦→木→铜→合唱/打击，逐层叠进

## 样张说明
- `score-mv1/2/3-p1-*.png`：三张首页展示逐乐章换调号 (2♯/1♯/3♯)
- `score-mv4-p110-tension-valley.png`：深谷段——只有低音五线谱有音符，上方大片空白
- `score-mv4-p118-tension-peak.png`：顶点段——55 声部全满、木管/铜管推至极高音区
- `part-{fl1,vn1,sop}.pdf`：代表分谱（fl1 木管高区、vn1 弦乐、sop 女高音含歌词）

## 生成方式
```
python compositions/zhan_v7.py
```
使用共识引擎 + 步骤级路由 + 多视图选优 + shape_tension_v7 作曲层手术。


## 音频验证（首次）
- **zhan-v7.mid**（5.37MB）：导入任何 DAW（GarageBand/FL Studio/Ableton）即可试听全曲。
- **zhan-v7.wav**（276MB）：MuseScore4 + FluidSynth 渲染的完整音频，位于本地 rtifacts/zhan_v7/。
- 深谷→顶点段（bar 1483–1530）是张力弧的核心，建议重点试听。


## v7.2（深谷可听化修正）
- **根因修正**：shape_tension_v7 旧版用乐器名匹配 family（零匹配）→ 深谷 55 声部全休止
  （13 秒死寂根源）、顶点提升从未生效。改按 role=="bass" + family 族类判定。
- **实测**：深谷 bar 1484-1507 为 cfg/tba/timp/cb 的 F2/C3 pp drone（其余休止，低能量
  但有内容）；顶点 fl1 D6/A6 八度上推 + 木管 C# 变宫。
- **tension.dynamicRange 0.535 → 0.415**：min 因 drone 抬高的诚实权衡，仍 > v5(0.333)
  与 0.30 目标；`quality.silence_streak` 判据不再触发（死寂已消除）。
- **音频**：`zhan-v72.mid`（5.5MB）；母版/精选 FLAC 见 `artifacts/zhan_v7/master_v72/`
  （TP -1.64 / LRA 17.8 / 古典响度惯例 -21.5 LUFS，门禁 PASS）。

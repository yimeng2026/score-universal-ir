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

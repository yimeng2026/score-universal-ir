# 产出音频制度化优化方案（AUDIO-MASTERING-PIPELINE）

> 适用范围：`score-universal-ir` 所有作品的音频交付。把"母带"从一次手工导出，
> 升级为**确定性、带指标留痕、可进 CI 门禁**的标准流程。依据《战无不胜 v7》专业评审。

## 0. 问题（评审 DOCX #9 三层）
| 层 | 评审发现的硬伤 | 本管线对策 |
|---|---|---|
| 制作 | 真峰值 **+11.88 dBTP**、0.735% 样本超满刻度 | 32-bit float 源导出 + 软限制器 TP ≤ -1 |
| 制作 | 高频仅 1.2%、中频拥挤 87.6% | high-shelf +3.5dB + mid-cut -1.5dB 频谱均衡 |
| 结构 | 12:27 约 13s 近静音，无法判断有意/缺陷 | `silence_gaps` 审计，>10s 默认门禁失败 |
| 定位 | 商业响度 vs 交响动态的取舍 | 目标 -13 LUFS（非流行 -14），LRA ≥ 6 强制保留动态 |

## 1. 制度化管线（5 步，确定性可复现）
```
MusicXML ──(MuseScore4 -o float.wav)──> 32-bit float WAV   # 关键：float 无整数削波
   │
   └─ tools/master.py ──> scoreir/mastering.py 母带链：
        ① measure   : 真峰值(4×过采样)/LUFS(BS.1770-4)/LRA/削波比/立体声相关/三频谱/留白
        ② gain-stage: 线性归一到目标 LUFS
        ③ eq        : high-shelf 补高频 + peaking 减中频拥挤
        ④ limit     : 软限制器(tanh knee) + 末次硬夹 → TP ≤ ceiling
        ⑤ export    : 24-bit/48k WAV 母版 + FLAC 发行版 + metrics.json
```
双版本策略（评审第六节）：
- **完整史诗版**（13:41）：全曲母带。
- **精选发行版**（≈4–6 min）：开场主题 + 深谷→终章高潮，3s 交叉淡化，再过限峰。

## 2. 为什么用 float 导出（核心决策）
评审强调"OGG 已有 0.735% 超满刻度，降增益不可逆恢复已发生的削波"。根因是
MuseScore 导出 16-bit 整数 WAV 时，混音内部 >0dB 的样本被**硬削**。解法：
以 32-bit **float** 渲染导出（样本可 >1.0），母带链全程 float 处理，最后限制器
统一压回安全电平 —— 源头保留全部动态头部空间，杜绝不可逆削波。

## 3. 指标基线与门禁（`tools/master.py` 返回非零即 CI 失败）
- 真峰值 ≤ **-0.5 dBTP**（目标 -1.0）
- 无新增削波（after ≤ before 且理想为 0）
- 综合响度落在 **-24..-8 LUFS**
- 动态 **LRA ≥ 6 LU**（不许为响度压平交响）
- 无 **>10s** 意外静音（除非 `--allow-gap` 显式声明有意留白）

## 4. 复现命令
```
# MuseScore 导出 float 无损
"C:/Program Files/MuseScore 4/bin/MuseScore4.exe" -o out.wav score.musicxml --

# 标准母带（双版本 + 指标 + 门禁）
python tools/master.py out.wav artifacts/<work>/master --lufs -13 --ceiling -1.0
```

## 5. 本次《战无不胜 v7.1》实测（修复版 FLAC 作源）
| 指标 | 修复版(输入) | **母带后** | 门禁 |
|---|---|---|---|
| 真峰值 dBTP | -0.35 | **-1.5** | PASS |
| LUFS | -12.35 | -14.55 | PASS |
| 动态 LRA | 19.5 | **19.3** | PASS(保留) |
| 高频 % | 6.1 | **8.2** | ↑ |
| 中频 % | 84.7 | **81.4** | ↓(去拥挤) |
| 削波 | 0 | 0 | PASS |
| 深谷 12:27 | -3dBFS(非静音) | — | 修复版已解决 |

- 完整史诗版：`zhan-v7-master.flac`（80MB，24bit/48k 母版另存 `zhan-v7-master-24bit.wav` 225MB）
- 精选发行版：`zhan-v7-selected-5min.flac`（5:53，TP-1.5 / LUFS-13.3 / LRA 20.5 / 高频 9%）

## 6. 回归
`tests/unit/test_mastering.py` 6 项（测量结构 / 限峰 / 响度归一 / 留白检出 /
端到端 / 确定性）。全库 873 测试通过。

## 7. 剩余（须外部，不在纯软件管线内）
- **原始工程分轨 / DAW 总线**核查：若上游已硬削，只能回混音修复（本管线针对"源头即 clip 的成品"给出安全衰减+重带，但不能凭空恢复已丢的瞬态细节）。
- **主观听辨**（旋律辨识度、演唱感染力）：评审明确表示算法测量不能代替人耳，需真人乐手/指挥评估。
- **音源上限**：FluidSynth/合成音源的高频泛音、真实乐团空间感有天花板；发行级需真实采样库或实录。

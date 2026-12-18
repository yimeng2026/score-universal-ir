# 《朱明》 · 交付报告

- 调性：E 小调 → E 大调；拍号：4/4；速度：♩=96
- 曲式：Intro(12)-A(22)-Build1(13)-Climax1(10)-Interlude(8)-Interlude2(8)-Build2(12)-Climax2(12)-Retreat(4)-Build3(12)-Coda(14)
- 音频时长：5′14″（314.3 s）
- 织体与推进：三次推进：L3（48）→ L4（86）→ 全奏尾声（114）；中段 G 大调；动机 0–4–7–4

## 渲染链

1. `compositions/*.py`（确定性）→ `corpus/scores/piano/*.txt` → IR（`corpus/ir/`）→ 谱面 MIDI。
2. `render_grand_pages` → A4 SVG；cairosvg → PNG(300 dpi)/PDF；`pdfmerge` 合并并 `verify`。
3. `tools/perform.py` + `corpus/performance/*-tempo.json` → perform MIDI（tempo map / velocity / CC64 / 微时差）。
4. `tools/render_piano.py --backend sampler`（Salamander Grand Piano，16 锚点）→ 48 kHz WAV。
5. `ffmpeg` → FLAC(48 kHz/16-bit) / 320k MP3 / 44.1k·16 源 MP3 / 30 秒片段。

## 文件

| 文件 | 字节 |
|---|---|
| `zhuming-30s.mp3` | 721649 |
| `zhuming-320k.mp3` | 12575084 |
| `zhuming-44k1-16.mp3` | 12575390 |
| `zhuming-perform.mid` | 26000 |
| `zhuming.flac` | 15095943 |
| `zhuming.mid` | 21118 |
| `zhuming.pdf` | 1059978 |
| `zhuming_p1.pdf` | 211087 |
| `zhuming_p1.png` | 386076 |
| `zhuming_p1.svg` | 177360 |
| `zhuming_p2.pdf` | 154479 |
| `zhuming_p2.png` | 363336 |
| `zhuming_p2.svg` | 202713 |
| `zhuming_p3.pdf` | 171067 |
| `zhuming_p3.png` | 431413 |
| `zhuming_p3.svg` | 267878 |
| `zhuming_p4.pdf` | 161697 |
| `zhuming_p4.png` | 377926 |
| `zhuming_p4.svg` | 209155 |
| `zhuming_p5.pdf` | 175792 |
| `zhuming_p5.png` | 478611 |
| `zhuming_p5.svg` | 332640 |
| `zhuming_p6.pdf` | 183516 |
| `zhuming_p6.png` | 530293 |
| `zhuming_p6.svg` | 407470 |

## 备注

- 音频为离线采样渲染，非实录；踏板与截音沿用已修复的 `render_piano.py` / `perform.py`。
- 演奏层（三次推进的速度曲线、分声部力度、微时差）不写进谱面，只存在于 perform MIDI。
- 织体加密=L1 单线 → L2 三度与十六分填隙 → L3 三音和弦 → L4 高低八度，靠音区拉开避免糊。

# 《星槎》 · 交付报告

- 调性：B 小调 → B 大调；拍号：4/4；速度：♩=100
- 曲式：Intro(10)-A(22)-Build1(12)-Climax1(8)-Interlude(7)-Interlude2(7)-Build2(12)-Climax2(12)-Retreat(8)-Build3(12)-Coda(13)
- 音频时长：4′54″（294.1 s）
- 织体与推进：三次推进：L3（45）→ L4（79）→ 全奏尾声（111）；中段 D 大调；动机 0–4–2–7

## 渲染链

1. `compositions/*.py`（确定性）→ `corpus/scores/piano/*.txt` → IR（`corpus/ir/`）→ 谱面 MIDI。
2. `render_grand_pages` → A4 SVG；cairosvg → PNG(300 dpi)/PDF；`pdfmerge` 合并并 `verify`。
3. `tools/perform.py` + `corpus/performance/*-tempo.json` → perform MIDI（tempo map / velocity / CC64 / 微时差）。
4. `tools/render_piano.py --backend sampler`（Salamander Grand Piano，16 锚点）→ 48 kHz WAV。
5. `ffmpeg` → FLAC(48 kHz/16-bit) / 320k MP3 / 44.1k·16 源 MP3 / 30 秒片段。

## 文件

| 文件 | 字节 |
|---|---|
| `xingcha-30s.mp3` | 721649 |
| `xingcha-320k.mp3` | 11766764 |
| `xingcha-44k1-16.mp3` | 11766639 |
| `xingcha-perform.mid` | 24970 |
| `xingcha.flac` | 14298503 |
| `xingcha.mid` | 20167 |
| `xingcha.pdf` | 1060631 |
| `xingcha_p1.pdf` | 210079 |
| `xingcha_p1.png` | 389644 |
| `xingcha_p1.svg` | 157727 |
| `xingcha_p2.pdf` | 159494 |
| `xingcha_p2.png` | 387648 |
| `xingcha_p2.svg` | 181699 |
| `xingcha_p3.pdf` | 170721 |
| `xingcha_p3.png` | 419391 |
| `xingcha_p3.svg` | 207590 |
| `xingcha_p4.pdf` | 172886 |
| `xingcha_p4.png` | 425417 |
| `xingcha_p4.svg` | 248768 |
| `xingcha_p5.pdf` | 172386 |
| `xingcha_p5.png` | 421024 |
| `xingcha_p5.svg` | 233372 |
| `xingcha_p6.pdf` | 172168 |
| `xingcha_p6.png` | 393873 |
| `xingcha_p6.svg` | 289118 |

## 备注

- 音频为离线采样渲染，非实录；踏板与截音沿用已修复的 `render_piano.py` / `perform.py`。
- 演奏层（三次推进的速度曲线、分声部力度、微时差）不写进谱面，只存在于 perform MIDI。
- 织体加密=L1 单线 → L2 三度与十六分填隙 → L3 三音和弦 → L4 高低八度，靠音区拉开避免糊。

# 《灼华》 · 交付报告

- 调性：D 小调 → D 大调；拍号：4/4；速度：♩=92
- 曲式：Intro(12)-A(24)-Build1(12)-Climax1(8)-Interlude(8)-Interlude2(8)-Build2(12)-Climax2(12)-Retreat(8)-Build3(12)-Coda(13)
- 音频时长：5′27″（327.4 s）
- 织体与推进：三次推进：L3（49）→ L4（85）→ 全奏尾声（117）；中段 F 大调；动机 0–2–4–6

## 渲染链

1. `compositions/*.py`（确定性）→ `corpus/scores/piano/*.txt` → IR（`corpus/ir/`）→ 谱面 MIDI。
2. `render_grand_pages` → A4 SVG；cairosvg → PNG(300 dpi)/PDF；`pdfmerge` 合并并 `verify`。
3. `tools/perform.py` + `corpus/performance/*-tempo.json` → perform MIDI（tempo map / velocity / CC64 / 微时差）。
4. `tools/render_piano.py --backend sampler`（Salamander Grand Piano，16 锚点）→ 48 kHz WAV。
5. `ffmpeg` → FLAC(48 kHz/16-bit) / 320k MP3 / 44.1k·16 源 MP3 / 30 秒片段。

## 文件

| 文件 | 字节 |
|---|---|
| `zhuohua-30s.mp3` | 721649 |
| `zhuohua-320k.mp3` | 13098284 |
| `zhuohua-44k1-16.mp3` | 13097839 |
| `zhuohua-perform.mid` | 26012 |
| `zhuohua.flac` | 16191021 |
| `zhuohua.mid` | 20932 |
| `zhuohua.pdf` | 1078034 |
| `zhuohua_p1.pdf` | 214228 |
| `zhuohua_p1.png` | 412854 |
| `zhuohua_p1.svg` | 191956 |
| `zhuohua_p2.pdf` | 159978 |
| `zhuohua_p2.png` | 376609 |
| `zhuohua_p2.svg` | 193404 |
| `zhuohua_p3.pdf` | 172060 |
| `zhuohua_p3.png` | 396055 |
| `zhuohua_p3.svg` | 229808 |
| `zhuohua_p4.pdf` | 170591 |
| `zhuohua_p4.png` | 408505 |
| `zhuohua_p4.svg` | 241170 |
| `zhuohua_p5.pdf` | 174465 |
| `zhuohua_p5.png` | 423388 |
| `zhuohua_p5.svg` | 259729 |
| `zhuohua_p6.pdf` | 183677 |
| `zhuohua_p6.png` | 458621 |
| `zhuohua_p6.svg` | 345974 |

## 备注

- 音频为离线采样渲染，非实录；踏板与截音沿用已修复的 `render_piano.py` / `perform.py`。
- 演奏层（三次推进的速度曲线、分声部力度、微时差）不写进谱面，只存在于 perform MIDI。
- 织体加密=L1 单线 → L2 三度与十六分填隙 → L3 三音和弦 → L4 高低八度，靠音区拉开避免糊。

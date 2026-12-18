# 《熔金》 · 交付报告

- 调性：G 小调 → G 大调；拍号：4/4；速度：♩=88
- 曲式：Intro(12)-A(24)-Build1(14)-Climax1(10)-Interlude(8)-Interlude2(8)-Build2(12)-Climax2(12)-Retreat(6)-Build3(12)-Coda(13)
- 音频时长：5′42″（342.3 s）
- 织体与推进：三次推进：L3（51）→ L4（89）→ 全奏尾声（119）；中段 B♭ 大调；动机 0–6–5–4

## 渲染链

1. `compositions/*.py`（确定性）→ `corpus/scores/piano/*.txt` → IR（`corpus/ir/`）→ 谱面 MIDI。
2. `render_grand_pages` → A4 SVG；cairosvg → PNG(300 dpi)/PDF；`pdfmerge` 合并并 `verify`。
3. `tools/perform.py` + `corpus/performance/*-tempo.json` → perform MIDI（tempo map / velocity / CC64 / 微时差）。
4. `tools/render_piano.py --backend sampler`（Salamander Grand Piano，16 锚点）→ 48 kHz WAV。
5. `ffmpeg` → FLAC(48 kHz/16-bit) / 320k MP3 / 44.1k·16 源 MP3 / 30 秒片段。

## 文件

| 文件 | 字节 |
|---|---|
| `rongjin-30s.mp3` | 721649 |
| `rongjin-320k.mp3` | 13696364 |
| `rongjin-44k1-16.mp3` | 13696565 |
| `rongjin-perform.mid` | 26974 |
| `rongjin.flac` | 17101969 |
| `rongjin.mid` | 21946 |
| `rongjin.pdf` | 1083396 |
| `rongjin_p1.pdf` | 214525 |
| `rongjin_p1.png` | 389965 |
| `rongjin_p1.svg` | 192885 |
| `rongjin_p2.pdf` | 165706 |
| `rongjin_p2.png` | 401798 |
| `rongjin_p2.svg` | 235992 |
| `rongjin_p3.pdf` | 172528 |
| `rongjin_p3.png` | 375655 |
| `rongjin_p3.svg` | 229401 |
| `rongjin_p4.pdf` | 173371 |
| `rongjin_p4.png` | 407601 |
| `rongjin_p4.svg` | 265071 |
| `rongjin_p5.pdf` | 176705 |
| `rongjin_p5.png` | 412396 |
| `rongjin_p5.svg` | 281750 |
| `rongjin_p6.pdf` | 177660 |
| `rongjin_p6.png` | 436237 |
| `rongjin_p6.svg` | 344820 |

## 备注

- 音频为离线采样渲染，非实录；踏板与截音沿用已修复的 `render_piano.py` / `perform.py`。
- 演奏层（三次推进的速度曲线、分声部力度、微时差）不写进谱面，只存在于 perform MIDI。
- 织体加密=L1 单线 → L2 三度与十六分填隙 → L3 三音和弦 → L4 高低八度，靠音区拉开避免糊。

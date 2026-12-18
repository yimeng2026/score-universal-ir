# 《焰轮》 · 交付报告

- 调性：C 小调 → C 大调；拍号：4/4；速度：♩=88
- 曲式：Intro(14)-A(22)-Build1(14)-Climax1(10)-Interlude(8)-Interlude2(8)-Build2(14)-Climax2(12)-Retreat(8)-Build3(12)-Coda(14)
- 音频时长：5′57″（357.4 s）
- 织体与推进：三次推进：L3（51）→ L4（91）→ 全奏尾声（123）；中段 A♭ 大调；动机 0–6–4–2

## 渲染链

1. `compositions/*.py`（确定性）→ `corpus/scores/piano/*.txt` → IR（`corpus/ir/`）→ 谱面 MIDI。
2. `render_grand_pages` → A4 SVG；cairosvg → PNG(300 dpi)/PDF；`pdfmerge` 合并并 `verify`。
3. `tools/perform.py` + `corpus/performance/*-tempo.json` → perform MIDI（tempo map / velocity / CC64 / 微时差）。
4. `tools/render_piano.py --backend sampler`（Salamander Grand Piano，16 锚点）→ 48 kHz WAV。
5. `ffmpeg` → FLAC(48 kHz/16-bit) / 320k MP3 / 44.1k·16 源 MP3 / 30 秒片段。

## 文件

| 文件 | 字节 |
|---|---|
| `yanlun-30s.mp3` | 721649 |
| `yanlun-320k.mp3` | 14300204 |
| `yanlun-44k1-16.mp3` | 14300516 |
| `yanlun-perform.mid` | 27884 |
| `yanlun.flac` | 17094402 |
| `yanlun.mid` | 22592 |
| `yanlun.pdf` | 1090969 |
| `yanlun_p1.pdf` | 214666 |
| `yanlun_p1.png` | 365574 |
| `yanlun_p1.svg` | 181073 |
| `yanlun_p2.pdf` | 164383 |
| `yanlun_p2.png` | 371489 |
| `yanlun_p2.svg` | 217320 |
| `yanlun_p3.pdf` | 175058 |
| `yanlun_p3.png` | 370106 |
| `yanlun_p3.svg` | 240674 |
| `yanlun_p4.pdf` | 174725 |
| `yanlun_p4.png` | 380259 |
| `yanlun_p4.svg` | 264952 |
| `yanlun_p5.pdf` | 173893 |
| `yanlun_p5.png` | 346113 |
| `yanlun_p5.svg` | 250513 |
| `yanlun_p6.pdf` | 185217 |
| `yanlun_p6.png` | 412059 |
| `yanlun_p6.svg` | 349094 |

## 备注

- 音频为离线采样渲染，非实录；踏板与截音沿用已修复的 `render_piano.py` / `perform.py`。
- 演奏层（三次推进的速度曲线、分声部力度、微时差）不写进谱面，只存在于 perform MIDI。
- 织体加密=L1 单线 → L2 三度与十六分填隙 → L3 三音和弦 → L4 高低八度，靠音区拉开避免糊。

"""扩增语料库：把新增谱料一次性写入 corpus/scores/ 并登记来源与许可。

设计原则：
  * 只收公有领域（PD）旋律、传统民歌、或我自己写的练习曲 / 示例片段；
  * 凡属"记谱示例、非校勘定本"的，在文件头 # note 里明确标注，不假称原谱；
  * 每一条都登记在 corpus/sources.json，方便批量入库前做许可过滤。

运行：python corpus/expand.py
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCORES = ROOT / "corpus" / "scores"

FILES: dict[str, str] = {}

# ---------------------------------------------------------------------------
# 五线谱（单声部旋律）
# ---------------------------------------------------------------------------

FILES["cmn/ode-to-joy.txt"] = """# title: 欢乐颂主题
# composer: Beethoven
# key: C Major
# time: 4/4
# tempo: ♩=120
# clef: treble
E4 d=1/4
E4 d=1/4
F4 d=1/4
G4 d=1/4
|
G4 d=1/4
F4 d=1/4
E4 d=1/4
D4 d=1/4
|
C4 d=1/4
C4 d=1/4
D4 d=1/4
E4 d=1/4
|
E4 d=3/8
D4 d=1/8
D4 d=1/2
r d=1/2
|
"""

FILES["cmn/twinkle.txt"] = """# title: 小星星
# key: C Major
# time: 4/4
# tempo: ♩=100
# clef: treble
C4 d=1/4
C4 d=1/4
G4 d=1/4
G4 d=1/4
|
A4 d=1/4
A4 d=1/4
G4 d=1/2
|
F4 d=1/4
F4 d=1/4
E4 d=1/4
E4 d=1/4
|
D4 d=1/4
D4 d=1/4
C4 d=1/2
|
"""

FILES["cmn/canon-bass.txt"] = """# title: 卡农低音线
# composer: Pachelbel
# key: D Major
# time: 4/4
# tempo: ♩=64
# clef: bass
D3 d=1/2
A2 d=1/2
B2 d=1/2
F#2 d=1/2
|
G2 d=1/2
D2 d=1/2
G2 d=1/2
A2 d=1/2
|
"""

FILES["cmn/greensleeves.txt"] = """# title: 绿袖子（民歌改编）
# key: A minor
# time: 6/8
# tempo: ♩.=60
# clef: treble
# note: 民歌旋律的记谱示例，非校勘定本
A4 d=3/8
C5 d=1/8
D5 d=1/8
E5 d=3/8
F5 d=1/8
E5 d=1/8
|
D5 d=1/8
B4 d=1/8
G4 d=3/8
A4 d=1/8
B4 d=1/8
C5 d=1/8
B4 d=3/8
A4 d=3/8
|
"""

FILES["cmn/arpeggio-study.txt"] = """# title: C 大调琶音练习
# key: C Major
# time: 4/4
# tempo: ♩=72
# clef: treble
# note: 原创技术练习，用于训练分解和弦的音级关系
C4 d=1/8
E4 d=1/8
G4 d=1/8
C5 d=1/8
E5 d=1/8
G5 d=1/8
E5 d=1/8
C5 d=1/8
|
G4 d=1/8
E4 d=1/8
C4 d=1/8
E4 d=1/8
G4 d=1/8
C5 d=1/8
E5 d=1/8
G5 d=1/8
|
"""

FILES["cmn/chromatic-scale.txt"] = """# title: 半音阶上行
# key: C Major
# time: 4/4
# tempo: ♩=60
# clef: treble
# note: 用来检验升降号与加线的解码
C4 d=1/4
C#4 d=1/4
D4 d=1/4
D#4 d=1/4
|
E4 d=1/4
F4 d=1/4
F#4 d=1/4
G4 d=1/4
|
G#4 d=1/4
A4 d=1/4
A#4 d=1/4
B4 d=1/4
|
C5 d=1
"""

# ---------------------------------------------------------------------------
# 钢琴大谱表（双手 + 和弦 + 声部）
# ---------------------------------------------------------------------------

FILES["piano/block-chords.txt"] = """# title: 四和弦进行练习
# composer: ScoreIR
# key: C Major
# time: 4/4
# tempo: Andante  ♩=80
# voices: rh,lh
# note: I-V-vi-IV 柱式和弦，检验和弦叠置与双声部对齐
# voice: rh
E4+G4+C5 d=1
|
D4+F#4+A4 d=1
|
E4+G4+C5 d=1
|
F4+A4+C5 d=1
|
# voice: lh
C3+G3 d=1/2
C3+G3 d=1/2
|
D3+A3 d=1/2
D3+A3 d=1/2
|
A2+E3 d=1/2
A2+E3 d=1/2
|
F2+C3 d=1/2
F2+C3 d=1/2
|
"""

FILES["piano/hanon-1.txt"] = """# title: 哈农第一条（前四小节）
# composer: Hanon
# key: C Major
# time: 2/4
# tempo: ♩=72
# voices: rh,lh
# note: 原谱为十六分音符练习，此处取前四小节作解码样例
# voice: rh
C4 d=1/8
E4 d=1/8
F4 d=1/8
G4 d=1/8
|
A4 d=1/8
G4 d=1/8
F4 d=1/8
E4 d=1/8
|
D4 d=1/8
F4 d=1/8
G4 d=1/8
A4 d=1/8
|
B4 d=1/8
A4 d=1/8
G4 d=1/8
F4 d=1/8
|
# voice: lh
C3 d=1/8
E3 d=1/8
F3 d=1/8
G3 d=1/8
|
A3 d=1/8
G3 d=1/8
F3 d=1/8
E3 d=1/8
|
D3 d=1/8
F3 d=1/8
G3 d=1/8
A3 d=1/8
|
B3 d=1/8
A3 d=1/8
G3 d=1/8
F3 d=1/8
|
"""

FILES["piano/minor-cadence.txt"] = """# title: 小调终止式
# composer: ScoreIR
# key: A minor
# time: 4/4
# tempo: Adagio  ♩=60
# voices: rh,lh
# note: 检验 G# 的临时升号与低音谱号加线
# voice: rh
E5 d=1/2
D5 d=1/4
C5 d=1/4
|
B4 d=1/2
G#4 d=1/4
A4 d=1/4
|
# voice: lh
A2+E3+A3+C4 d=1
|
E2+B2+E3+G#3 d=1/2
A2+E3+A3+C4 d=1/2
|
"""

# ---------------------------------------------------------------------------
# 简谱
# ---------------------------------------------------------------------------

FILES["jianpu/liang-zhi-laohu.txt"] = """# title: 两只老虎
# key: 1=C
# time: 4/4
# tempo: ♩=108
1 d=1/4
2 d=1/4
3 d=1/4
1 d=1/4
|
1 d=1/4
2 d=1/4
3 d=1/4
1 d=1/4
|
3 d=1/4
4 d=1/4
5 d=1/2
|
3 d=1/4
4 d=1/4
5 d=1/2
|
"""

FILES["jianpu/moli-hua.txt"] = """# title: 茉莉花（江苏民歌）
# key: 1=C
# time: 4/4
# tempo: ♩=66
# note: 民歌旋律的简谱记谱示例，非校勘定本
3 d=1/8
3 d=1/8
5 d=1/8
6 d=1/8
1 d=1/4
1 d=1/8
6 d=1/8
5 d=1/4
|
5 d=1/8
6 d=1/8
5 d=1/8
3 d=1/8
2 d=1/4
3 d=1/4
|
"""

FILES["jianpu/kangding-qingge.txt"] = """# title: 康定情歌（四川民歌）
# key: 1=F
# time: 4/4
# tempo: ♩=72
# note: 民歌旋律的简谱记谱示例，非校勘定本
6 d=1/4
6 d=1/8
5 d=1/8
3 d=1/4
5 d=1/4
|
6 d=1/4
6 d=1/8
5 d=1/8
3 d=1/4
2 d=1/4
|
1 d=1/4
2 d=1/4
3 d=1/4
5 d=1/4
|
3 d=1/2
2 d=1/4
1 d=1/4
|
"""

FILES["jianpu/songbie.txt"] = """# title: 送别（旋律片段）
# key: 1=C
# time: 4/4
# tempo: ♩=66
# note: 旋律为公有领域，此处仅作记谱示例
5 d=1/4
3 d=1/4
5 d=3/8
1 d=1/8
|
7 d=1/4
1 d=1/8
7 d=1/8
6 d=1/4
5 d=1/4
|
"""

# ---------------------------------------------------------------------------
# 工尺谱
# ---------------------------------------------------------------------------

FILES["gongche/nanqu-baban.txt"] = """# title: 南曲八板（工尺谱示例）
# diao: 小工调
# ban: 一板三眼
# note: 板眼为节奏标记，工尺字为音高记号
上 d=1/4
尺 d=1/4
工 d=1/4
凡 d=1/4
|
六 d=1/4
五 d=1/4
乙 d=1/2
板 d=1/4
"""

FILES["gongche/youyuan.txt"] = """# title: 游园惊梦·皂罗袍（片段）
# diao: 小工调
# ban: 一板三眼
# note: 昆曲唱腔的工尺记谱示例，非校勘定本
上 d=1/4
四 d=1/4
合 d=1/2
工 d=1/4
尺 d=1/4
上 d=1/4
眼 d=1/4
"""

# ---------------------------------------------------------------------------
# 古琴减字谱
# ---------------------------------------------------------------------------

FILES["jianzipu/jiuyang-sandie.txt"] = """# title: 阳关三叠（减字谱片段）
# tuning: 正调 (C D F G A c d)
# mode: 商音
# note: 减字谱只记指法弦徽，不记精确时值；d 为打谱标注
大九勾四 d=1/4
中十挑五 d=1/4
名十一抹六 d=1/2
|
食八勾三 d=1/4
大七挑四 d=1/4
中九勾五 d=1/4
名十挑六 d=1/4
"""

FILES["jianzipu/pingsha-luoyan.txt"] = """# title: 平沙落雁（减字谱片段）
# tuning: 正调 (C D F G A c d)
# mode: 羽音
# note: 减字谱只记指法弦徽，不记精确时值；d 为打谱标注
中七勾二 d=1/2
大九挑三 d=1/4
食十抹四 d=1/4
|
名十挑五 d=1/2
大十一勾六 d=1/4
中九挑七 d=1/4
"""

# ---------------------------------------------------------------------------
# TAB
# ---------------------------------------------------------------------------

FILES["tab/twelve-bar-blues.txt"] = """# title: 十二小节布鲁斯
# tuning: E A D G B E
# time: 4/4
# tempo: ♩=88
# note: 原创 RIFF，用于训练把位与技巧标记
s5f0 d=1/4
s5f0 d=1/8
s5f3 d=1/8
s4f2 d=1/4
s4f2 d=1/4
|
s3f0 d=1/4
s3f0 d=1/8
s3f3 d=1/8
s2f2 d=1/4
s2f2 d=1/4
|
"""

FILES["tab/fingerstyle-c.txt"] = """# title: 指弹分解型
# tuning: E A D G B E
# time: 4/4
# tempo: ♩=76
s5f3 d=1/8
s3f0 d=1/8
s2f1 d=1/8
s3f0 d=1/8
s5f3 d=1/8
s3f0 d=1/8
s2f1 d=1/8
s3f0 d=1/8
|
s6f0 d=1/4
s4f2 d=1/4
s3f0 d=1/4
s2f1 d=1/4
"""

FILES["tab/pentatonic-rock.txt"] = """# title: 五声摇滚 RIFF
# tuning: Drop D
# time: 4/4
# tempo: ♩=132
# note: 原创 RIFF，检验低音弦与闷音标记
s6f0 d=1/8
s6f0 d=1/8
s5f3 d=1/8
s6f0 d=1/8
s6f0 d=1/8
s5f5 d=1/8
s5f3 d=1/4
|
s6f0 d=1/4
s5f3 d=1/4
s5f5 d=1/2
"""

# ---------------------------------------------------------------------------
# 纽姆谱
# ---------------------------------------------------------------------------

FILES["neume/veni-creator.txt"] = """# title: Veni Creator Spiritus（纽姆片段）
# mode: Dorian
# clef: Treble
# note: 纽姆谱只记轮廓与分组，不记绝对音高
punctum syllable=Ve d=1/4
pes syllable=ni d=1/2
clivis syllable=Crea d=1/4
torculus syllable=tor d=1/2
|
virga syllable=Spi d=1/4
climacus syllable=ri d=1/4
scandicus syllable=tus d=1/4
porrectus syllable=Al d=1/4
"""

FILES["neume/dies-irae.txt"] = """# title: Dies Irae（纽姆片段）
# mode: Dorian
# clef: Treble
# note: 纽姆谱只记轮廓与分组，不记绝对音高
punctum syllable=Di d=1/4
punctum syllable=es d=1/4
pes syllable=ir d=1/2
clivis syllable=ae d=1/4
|
torculus syllable=Di d=1/4
clivis syllable=es d=1/4
porrectus syllable=il d=1/4
punctum syllable=la d=1/4
"""

# ---------------------------------------------------------------------------
# Sargam
# ---------------------------------------------------------------------------

FILES["sargam/raga-bhairav.txt"] = """# title: Raga Bhairav 上行
# raga: Bhairav
# tala: Teentaal
# tempo: ♩=72
# note: 用 Sa Re Ga Ma Pa Dha Ni 记相对音级
Sa d=1/4
Re d=1/4
Ga d=1/4
Ma d=1/4
|
Pa d=1/4
Dha d=1/4
Ni d=1/4
Sa d=1/4
"""

FILES["sargam/raga-des.txt"] = """# title: Raga Des 下行
# raga: Des
# tala: Jhaptal
# tempo: ♩=76
Ni d=1/4
Dha d=1/4
Pa d=1/4
Ma d=1/4
|
Ga d=1/4
Re d=1/4
Sa d=1/2
"""

# ---------------------------------------------------------------------------
# 锣鼓经
# ---------------------------------------------------------------------------

FILES["gonggu/sijitou.txt"] = """# title: 四击头
# pattern: 四击头
# tempo: ♩=144
# note: 象声字记打击乐，每字对应一件乐器
仓 d=1/4
才 d=1/4
仓 d=1/4
才 d=1/4
|
仓 d=1/4
台 d=1/4
仓 d=1/2
"""

FILES["gonggu/matui-er.txt"] = """# title: 马腿儿
# pattern: 马腿儿
# tempo: ♩=168
# note: 武场锣鼓点，乙为休止
仓 d=1/8
七 d=1/8
台 d=1/8
乙 d=1/8
仓 d=1/4
才 d=1/4
|
台 d=1/8
台 d=1/8
仓 d=1/4
乙 d=1/2
"""

# ---------------------------------------------------------------------------
# 数字低音
# ---------------------------------------------------------------------------

FILES["figuredbass/canon-basso.txt"] = """# title: 卡农低音与数字低音
# key: D Major
# time: 4/4
# clef: Bass
# note: 数字表示上方三度叠置的骨架，演奏者现场填内声部
D3 fig=5/3 d=1/2
A2 fig=5/3 d=1/2
B2 fig=6 d=1/2
F#2 fig=6/4 d=1/2
|
G2 fig=5/3 d=1/2
D2 fig=5/3 d=1/2
G2 fig=5/3 d=1/2
A2 fig=7 d=1/2
"""

FILES["figuredbass/handel-basso.txt"] = """# title: 亨德尔式低音骨架
# key: G Major
# time: 4/4
# clef: Bass
# note: 通奏低音的常见进行（I-vi-IV-V）
G2 fig=5/3 d=1/2
D3 fig=5/3 d=1/2
E3 fig=6 d=1/2
B2 fig=6/4 d=1/2
|
C3 fig=5/3 d=1/2
G2 fig=5/3 d=1/2
D3 fig=7 d=1/2
G2 fig=5/3 d=1/2
"""

# ---------------------------------------------------------------------------
# 图形谱
# ---------------------------------------------------------------------------

FILES["graphic/rain-study.txt"] = """# title: 雨的研究（图形谱）
# duration: 1'20"
# ensemble: 钢琴与预置电子
# note: 图形谱只给视觉提示，演奏者决定音高与时长
line x1=0 y1=10 x2=240 y2=60 pitchBand=high density=0.7 d=free
circle cx=120 cy=40 r=6 pitchBand=mid density=0.5 d=free
rect x1=40 y1=80 x2=200 y2=110 density=0.2 d=free
path points=0,120;60,90;120,130;180,100 pitchBand=low density=0.4 d=free
text x=210 y=140 value=sempre-dolce d=free
"""


def main() -> None:
    written = []
    for rel, text in FILES.items():
        path = SCORES / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        written.append(rel)

    sources = {
        "policy": "只收公有领域旋律、传统民歌与我原创的练习/示例片段；标注为「记谱示例」者非校勘定本。批量对接外部库（IMSLP / OpenScore / KernScores）前，须按各自许可逐条过滤并登记来源哈希。",
        "system": "ScoreIR corpus v2",
        "items": [
            {"file": "cmn/ode-to-joy.txt", "source": "Beethoven, Symphony No.9 主题", "license": "PD"},
            {"file": "cmn/twinkle.txt", "source": "传统儿歌", "license": "PD"},
            {"file": "cmn/canon-bass.txt", "source": "Pachelbel, Canon in D 低音线", "license": "PD"},
            {"file": "cmn/greensleeves.txt", "source": "英格兰民歌", "license": "PD (melody)"},
            {"file": "cmn/arpeggio-study.txt", "source": "原创练习", "license": "CC0"},
            {"file": "cmn/chromatic-scale.txt", "source": "原创练习", "license": "CC0"},
            {"file": "piano/block-chords.txt", "source": "原创练习", "license": "CC0"},
            {"file": "piano/hanon-1.txt", "source": "Hanon, Le Pianiste Virtuose No.1（前四小节）", "license": "PD"},
            {"file": "piano/minor-cadence.txt", "source": "原创练习", "license": "CC0"},
            {"file": "piano/december-rain.txt", "source": "《十二月的雨》原创钢琴曲", "license": "CC0"},
            {"file": "jianpu/liang-zhi-laohu.txt", "source": "传统儿歌", "license": "PD"},
            {"file": "jianpu/moli-hua.txt", "source": "江苏民歌《茉莉花》", "license": "PD (folk)"},
            {"file": "jianpu/kangding-qingge.txt", "source": "四川民歌《康定情歌》", "license": "PD (folk)"},
            {"file": "jianpu/songbie.txt", "source": "《送别》旋律（J.P. Ordway）", "license": "PD"},
            {"file": "gongche/nanqu-baban.txt", "source": "南曲八板，记谱示例", "license": "PD (traditional)"},
            {"file": "gongche/youyuan.txt", "source": "昆曲《牡丹亭·皂罗袍》片段，记谱示例", "license": "PD (traditional)"},
            {"file": "jianzipu/jiuyang-sandie.txt", "source": "《阳关三叠》片段，打谱标注示例", "license": "PD (traditional)"},
            {"file": "jianzipu/pingsha-luoyan.txt", "source": "《平沙落雁》片段，打谱标注示例", "license": "PD (traditional)"},
            {"file": "tab/twelve-bar-blues.txt", "source": "原创 RIFF", "license": "CC0"},
            {"file": "tab/fingerstyle-c.txt", "source": "原创练习", "license": "CC0"},
            {"file": "tab/pentatonic-rock.txt", "source": "原创 RIFF", "license": "CC0"},
            {"file": "neume/veni-creator.txt", "source": "Veni Creator Spiritus，纽姆示例", "license": "PD"},
            {"file": "neume/dies-irae.txt", "source": "Dies Irae 继叙咏，纽姆示例", "license": "PD"},
            {"file": "sargam/raga-bhairav.txt", "source": "Raga Bhairav 音阶", "license": "PD (traditional)"},
            {"file": "sargam/raga-des.txt", "source": "Raga Des 音阶", "license": "PD (traditional)"},
            {"file": "gonggu/sijitou.txt", "source": "京剧武场锣鼓点", "license": "PD (traditional)"},
            {"file": "gonggu/matui-er.txt", "source": "京剧武场锣鼓点", "license": "PD (traditional)"},
            {"file": "figuredbass/canon-basso.txt", "source": "Pachelbel Canon 低音 + 数字低音示例", "license": "PD"},
            {"file": "figuredbass/handel-basso.txt", "source": "I-vi-IV-V 通奏低音示例", "license": "CC0"},
            {"file": "graphic/rain-study.txt", "source": "原创图形谱", "license": "CC0"},
        ],
    }
    (ROOT / "corpus" / "sources.json").write_text(
        json.dumps(sources, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(written)} score files + corpus/sources.json")


if __name__ == "__main__":
    main()

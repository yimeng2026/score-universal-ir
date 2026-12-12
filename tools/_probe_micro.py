# -*- coding: utf-8 -*-
"""微分音播放实证：C5 / Cs5(quarter-sharp) / C#5 各 2 秒，测基频。
期望（真支持）：523.25 / 538.6 / 554.4 Hz；若 Cs5 落在两端 = 量化。"""
import io, sys, os, subprocess
import numpy as np
import soundfile as sf

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
OUT = r"D:\score-universal-ir\artifacts\probe"

notes = [("C5", 0.0), ("Cs5", 0.5), ("C#5", 1.0)]
parts = ""
for pid, (nm, al) in enumerate(notes):
    alter = f"<alter>{al}</alter>" if al else ""
    acc = ("<accidental>" + ("quarter-sharp" if al == 0.5 else "sharp") +
           "</accidental>") if al != 0.0 else ""
    parts += f'''<part id="P{pid}">
<measure number="1">
<attributes><divisions>2</divisions><time><beats>4</beats><beat-type>4</beat-type></time>
<clef><sign>G</sign><line>2</line></clef></attributes>
<direction placement="above"><direction-type><metronome><beat-unit>quarter</beat-unit><per-minute>60</per-minute></metronome></direction-type><sound tempo="60"/></direction>
<note><pitch><step>C</step>{alter}<octave>5</octave></pitch><duration>4</duration><voice>1</voice><type>half</type>{acc}</note>
<note><pitch><step>C</step>{alter}<octave>5</octave></pitch><duration>4</duration><voice>1</voice><type>half</type>{acc}</note>
</measure></part>
'''
# 只留第一个声部做纯频测量（避免混音），其余注释掉
xml = ('<?xml version="1.0" encoding="UTF-8"?>'
       '<score-partwise version="3.1"><part-list>'
       '<score-part id="P0"><part-name>Flute</part-name>'
       '<instrument-name>flute</instrument-name></score-part></part-list>'
       '<part id="P0">'
       '<measure number="1">'
       '<attributes><divisions>2</divisions><time><beats>4</beats><beat-type>4</beat-type></time>'
       '<clef><sign>G</sign><line>2</line></clef></attributes>'
       '<direction placement="above"><direction-type><metronome><beat-unit>quarter</beat-unit><per-minute>60</per-minute></metronome></direction-type><sound tempo="60"/></direction>'
       '<note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration><voice>1</voice><type>half</type></note>'
       '<note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration><voice>1</voice><type>half</type></note>'
       '</measure>'
       '<measure number="2">'
       '<note><pitch><step>C</step><alter>0.5</alter><octave>5</octave></pitch><duration>4</duration><voice>1</voice><type>half</type><accidental>quarter-sharp</accidental></note>'
       '<note><pitch><step>C</step><alter>0.5</alter><octave>5</octave></pitch><duration>4</duration><voice>1</voice><type>half</type><accidental>quarter-sharp</accidental></note>'
       '</measure>'
       '<measure number="3">'
       '<note><pitch><step>C</step><alter>1</alter><octave>5</octave></pitch><duration>4</duration><voice>1</voice><type>half</type><accidental>sharp</accidental></note>'
       '<note><pitch><step>C</step><alter>1</alter><octave>5</octave></pitch><duration>4</duration><voice>1</voice><type>half</type><accidental>sharp</accidental></note>'
       '</measure></part></score-partwise>')

open(OUT + r"\micro.musicxml", "w", encoding="utf-8").write(xml)
subprocess.run([r"C:\Program Files\MuseScore 4\bin\MuseScore4.exe",
                "-o", OUT + r"\micro.wav", OUT + r"\micro.musicxml"],
               timeout=1200, capture_output=True)

x, sr = sf.read(OUT + r"\micro.wav")
mono = x.mean(axis=1) if x.ndim > 1 else x
# 三段各 2 秒（60bpm 半音符 = 2s）
for i, nm in enumerate(("C5", "Cs5", "C#5")):
    seg = mono[i * 2 * sr + int(0.1 * sr): (i + 1) * 2 * sr - int(0.1 * sr)]
    seg = seg * np.hanning(len(seg))
    sp = np.abs(np.fft.rfft(seg))
    f = np.fft.rfftfreq(len(seg), 1 / sr)
    peak = f[np.argmax(sp)]
    print(f"{nm:4s} fundamental ≈ {peak:.1f} Hz")

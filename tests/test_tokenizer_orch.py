"""管弦乐 tokenizer 的往返与边界测试。

为什么这个测试文件看起来这么「单调」
------------------------------------
本模块的唯一硬指标是 `detokenize(tokenize(t)) == t`。它不会报错、不会崩、
不会让任何下游判据变红 —— 它只会让模型学到一个它没被训练过的分布，
或者让生成出来的谱面悄悄少几个事件。所以这里不做「抽查几份」，
而是：**每一条断言都对应一个曾经真的把往返打破的情形**。

历史（都是先写测试才发现的）：
1. `# tempo: ♩=150` 里的 `♩` 被 `<UNK>` 吃掉 → 自由文本必须转义成 ASCII。
2. `d=1` 与 `# part: pic` 不在枚举词表里 → 枚举必须能退化成字符流。
3. 相邻两个事件行被拼成一行 → 必须有显式的行边界 token。
4. `# name: 2nd + 3rd Flutes` 里的加号被去空格正则误伤 → 只在事件行内做替换。
5. 语料里真有 `C-1` 这种负八度音名 → 认不出的音高必须整体当原始串，
   不能拆成「音名 + 八度」。
"""

from __future__ import annotations

import unittest

from scoreir import tokenizer_orch as T


class TestRoundTrip(unittest.TestCase):
    def test_minimal(self):
        text = "# title: t\n# key: C major\n# time: 4/4\n# parts: fl\n" \
               "# part: fl\n# instrument: flute\n# clef: treble\n" \
               "C5 d=1/4\n|\nR d=1\n"
        v = T.build_vocab()
        self.assertEqual(T.detokenize(T.tokenize(text, v), v), text)

    def test_chord_keeps_plus_tight(self):
        text = "# part: hp\nC4+E4+G4 d=1/2\n"
        v = T.build_vocab()
        self.assertEqual(T.detokenize(T.tokenize(text, v), v), text)

    def test_non_ascii_in_header(self):
        """`♩` 这类字符丢了往返就破 —— 必须转义而不是丢成 <UNK>。"""
        text = "# tempo: ♩=150\n# title: 春节序曲\n"
        v = T.build_vocab()
        self.assertEqual(T.detokenize(T.tokenize(text, v), v), text)

    def test_off_vocab_duration_falls_back(self):
        """语料里真有 `53/1920` 这种时值，不在枚举里也必须往返。"""
        text = "# part: fl\nC5 d=53/1920\n"
        v = T.build_vocab()
        self.assertEqual(T.detokenize(T.tokenize(text, v), v), text)

    def test_off_vocab_part_id_falls_back(self):
        text = "# part: pic\n# instrument: piccolo\nC6 d=1/4\n"
        v = T.build_vocab()
        self.assertEqual(T.detokenize(T.tokenize(text, v), v), text)

    def test_off_vocab_instrument_falls_back(self):
        text = "# part: x\n# instrument: 竹笛\nC6 d=1/4\n"
        v = T.build_vocab()
        self.assertEqual(T.detokenize(T.tokenize(text, v), v), text)

    def test_malformed_pitch_kept_whole(self):
        """`C-1` 不能被拆成 `C` + `-1`。"""
        text = "# part: vc\nC-1 d=1/4\nD-1 d=1/4\n"
        v = T.build_vocab()
        self.assertEqual(T.detokenize(T.tokenize(text, v), v), text)

    def test_event_lines_do_not_merge(self):
        """没有行边界 token，两个事件会被拼成一行。"""
        text = "# part: fl\nC5 d=1/4\nD5 d=1/4\nE5 d=1/4\n"
        v = T.build_vocab()
        back = T.detokenize(T.tokenize(text, v), v)
        self.assertEqual(back, text)
        self.assertEqual(back.count("\n"), text.count("\n"))

    def test_plus_in_header_text_untouched(self):
        text = "# part: fl\n# name: 2nd + 3rd Flutes\nC5 d=1/4\n"
        v = T.build_vocab()
        self.assertEqual(T.detokenize(T.tokenize(text, v), v), text)

    def test_staff_attribute(self):
        text = "# part: hp\n# instrument: harp\nC4 d=1/4 staff=treble\n" \
               "C3 d=1/4 staff=bass\n"
        v = T.build_vocab()
        self.assertEqual(T.detokenize(T.tokenize(text, v), v), text)

    def test_ornament_attribute(self):
        text = "# part: fl\nE5 d=1/8 orn=trill\nF5 d=1/4 orn=grace:E4,grace:E4\n"
        v = T.build_vocab()
        self.assertEqual(T.detokenize(T.tokenize(text, v), v), text)

    def test_transpose_header(self):
        text = "# part: cl\n# instrument: clarinet\n# transpose: -2,-1\nC5 d=1/4\n"
        v = T.build_vocab()
        self.assertEqual(T.detokenize(T.tokenize(text, v), v), text)

    def test_backslash_in_text(self):
        """转义本身要能往返，否则含反斜杠的文本会被改写。"""
        text = "# title: a\\b\\u0041\n"
        v = T.build_vocab()
        self.assertEqual(T.detokenize(T.tokenize(text, v), v), text)

    def test_astral_plane_char(self):
        text = "# title: \U0001D11E\n"
        v = T.build_vocab()
        self.assertEqual(T.detokenize(T.tokenize(text, v), v), text)


class TestVocab(unittest.TestCase):
    def test_order_is_stable(self):
        """词表顺序变了就是换了模型 —— 两次构造必须完全一致。"""
        a = T.build_vocab()
        b = T.build_vocab()
        self.assertEqual(a.tokens, b.tokens)

    def test_special_tokens_present(self):
        v = T.build_vocab()
        for t in (T.PAD, T.BOS, T.EOS, T.UNK, T.BAR, T.PART, T.HDR,
                  T.EOL, T.RAW, T.REST, T.CHORD, T.ATTR):
            self.assertIn(t, v.index)

    def test_every_instrument_has_part_token(self):
        """乐器表是唯一事实源 —— 词表必须跟着它走。"""
        from scoreir import instruments as I
        v = T.build_vocab()
        for k in I.BY_KEY:
            self.assertIn(f"<I:{k}>", v.index)
            self.assertIn(f"<P:{k}>", v.index)

    def test_save_load_roundtrip(self):
        import tempfile
        from pathlib import Path
        v = T.build_vocab()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "vocab.json"
            T.save_vocab(p, v)
            v2 = T.load_vocab(p)
        self.assertEqual(v.tokens, v2.tokens)

    def test_unknown_id_maps_to_unk_not_crash(self):
        v = T.build_vocab()
        self.assertEqual(v.id_of("<N:Zz>"), v.index[T.UNK])


class TestNoSilentDrop(unittest.TestCase):
    def test_every_event_survives(self):
        """tokenize 前后事件数不变 —— 少一个事件审计查不出来。"""
        text = "# part: fl\nC5 d=1/4\nR d=1/4\nC4+E4 d=1/2\n|\nD5 d=1\n"
        v = T.build_vocab()
        back = T.detokenize(T.tokenize(text, v), v)
        n_before = sum(1 for l in text.splitlines()
                       if l.strip() and not l.startswith("#") and l.strip() != "|")
        n_after = sum(1 for l in back.splitlines()
                      if l.strip() and not l.startswith("#") and l.strip() != "|")
        self.assertEqual(n_before, n_after)


if __name__ == "__main__":
    unittest.main()

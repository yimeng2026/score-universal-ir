"""表情层：字面记号 → 跨度。纯函数，不涉及渲染。"""

from __future__ import annotations

import unittest

from scoreir import expression


def ev(*tokens: str, midis: list[int] | None = None) -> dict:
    return {"tokens": list(tokens), "midis": midis or []}


class TokenTest(unittest.TestCase):
    def test_flag_keys(self) -> None:
        self.assertEqual(expression.tokens({"slurStart": "true"}), ["slur:open"])
        self.assertEqual(expression.tokens({"slurEnd": "1"}), ["slur:close"])
        self.assertEqual(expression.tokens({"slurStart": "false"}), [])

    def test_key_without_value_counts_as_on(self) -> None:
        self.assertEqual(expression.tokens({"slurStart": None}), ["slur:open"])

    def test_slur_alias(self) -> None:
        self.assertEqual(expression.tokens({"slur": "start"}), ["slur:open"])
        self.assertEqual(expression.tokens({"slur": "end"}), ["slur:close"])
        self.assertEqual(expression.tokens({"slur": "stop"}), ["slur:close"])

    def test_cresc_aliases(self) -> None:
        for key in ("cresc", "crescendo"):
            self.assertIn("hairpin:cresc", expression.tokens({key: "true"}))
        for key in ("dim", "decresc", "diminuendo"):
            self.assertIn("hairpin:dim", expression.tokens({key: "true"}))

    def test_hairpin_symbol_form(self) -> None:
        self.assertEqual(expression.tokens({"hairpin": "<"}), ["hairpin:cresc"])
        self.assertEqual(expression.tokens({"hairpin": ">"}), ["hairpin:dim"])
        self.assertEqual(expression.tokens({"hairpin": "end"}), ["hairpin:close"])

    def test_phrase_and_rubato(self) -> None:
        self.assertIn("phrase", expression.tokens({"phrase": "true"}))
        self.assertIn("phrase", expression.tokens({"phraseBoundary": "1"}))
        # rubato 不是视觉记号，不该出现在 token 里
        self.assertEqual(expression.tokens({"rubato": "0.85"}), [])

    def test_unknown_fields_are_ignored(self) -> None:
        self.assertEqual(expression.tokens({"dynamic": "mf", "d": "1/4"}), [])
        self.assertEqual(expression.tokens({}), [])


class CollectSpanTest(unittest.TestCase):
    def test_simple_slur(self) -> None:
        events = [ev("slur:open"), ev(), ev(), ev("slur:close")]
        spans = expression.collect_spans(events)
        self.assertEqual(len(spans), 1)
        self.assertEqual((spans[0].kind, spans[0].start, spans[0].end), ("slur", 0, 3))
        self.assertFalse(spans[0].dangling)

    def test_nested_slur_closes_inner_first(self) -> None:
        # 栈语义：里层先收口，不能把外层提前关掉
        events = [ev("slur:open"), ev("slur:open"), ev("slur:close"), ev("slur:close")]
        spans = expression.collect_spans(events)
        got = sorted((s.start, s.end) for s in spans)
        self.assertEqual(got, [(0, 3), (1, 2)])

    def test_unclosed_slur_is_dangling_to_last(self) -> None:
        events = [ev("slur:open"), ev(), ev()]
        spans = expression.collect_spans(events)
        self.assertEqual((spans[0].start, spans[0].end), (0, 2))
        self.assertTrue(spans[0].dangling)

    def test_single_note_slur_is_dropped(self) -> None:
        events = [ev("slur:open", "slur:close"), ev()]
        self.assertEqual(expression.collect_spans(events), [])

    def test_hairpin_closes_at_boundary(self) -> None:
        events = [ev("hairpin:cresc"), ev(), ev("hairpin:close")]
        spans = expression.collect_spans(events)
        self.assertEqual(len(spans), 1)
        self.assertEqual(spans[0].label, "cresc")
        self.assertEqual((spans[0].start, spans[0].end), (0, 2))

    def test_phrase_closes_open_hairpin(self) -> None:
        # 写了渐强但忘了收口：乐句边界兜底，否则楔形会一直拖到曲末
        events = [ev("hairpin:cresc"), ev(), ev("phrase")]
        spans = expression.collect_spans(events)
        self.assertEqual((spans[0].start, spans[0].end), (0, 2))
        self.assertFalse(spans[0].dangling)

    def test_hairpin_running_to_end_is_dangling(self) -> None:
        events = [ev("hairpin:dim"), ev(), ev()]
        spans = expression.collect_spans(events)
        self.assertTrue(spans[0].dangling)
        self.assertEqual(spans[0].label, "dim")

    def test_repeated_cresc_does_not_restart(self) -> None:
        events = [ev("hairpin:cresc"), ev("hairpin:cresc"), ev("hairpin:close")]
        spans = expression.collect_spans(events)
        self.assertEqual(len(spans), 1)
        self.assertEqual(spans[0].start, 0)

    def test_tie_pairs_next_same_pitch(self) -> None:
        events = [ev("tie", midis=[60]), ev(midis=[64]), ev(midis=[60])]
        spans = expression.collect_spans(events)
        self.assertEqual(len(spans), 1)
        self.assertEqual((spans[0].kind, spans[0].start, spans[0].end), ("tie", 0, 2))

    def test_tie_without_match_is_dropped(self) -> None:
        events = [ev("tie", midis=[60]), ev(midis=[62])]
        self.assertEqual(expression.collect_spans(events), [])

    def test_analysis_form_is_accepted(self) -> None:
        # collect_spans 也能吃 analysis 字典（渲染器走的是 tokens 已展开的那条路）
        events = [{"analysis": {"slurStart": True}}, {"analysis": {}},
                  {"analysis": {"slurEnd": True}}]
        self.assertEqual(len(expression.collect_spans(events)), 1)

    def test_spans_sorted_by_position(self) -> None:
        events = [ev("slur:open"), ev("hairpin:cresc"), ev("slur:close"),
                  ev("hairpin:close")]
        spans = expression.collect_spans(events)
        self.assertEqual([(s.start, s.end) for s in spans], sorted(
            (s.start, s.end) for s in spans))


class ProfileTest(unittest.TestCase):
    def test_phrases_collected_from_marks(self) -> None:
        bundle = {"metadata": {}, "nodes": [
            {"id": "n1", "analysis": {"phrase": "true", "measure": 8}},
            {"id": "n2", "analysis": {"measure": 9}},
        ]}
        prof = expression.profile(bundle)
        self.assertEqual([p["node"] for p in prof["phrases"]], ["n1"])

    def test_rubato_values_surface(self) -> None:
        bundle = {"metadata": {}, "nodes": [
            {"id": "n1", "analysis": {"rubato": "0.85"}}]}
        prof = expression.profile(bundle)
        self.assertEqual(prof["rubato"][0]["value"], "0.85")

    def test_metadata_overrides(self) -> None:
        bundle = {"metadata": {"expression": {"voices": {"rh": 1.0, "lh": 0.8}}},
                  "nodes": []}
        self.assertEqual(expression.profile(bundle)["voices"]["lh"], 0.8)

    def test_summarize_counts(self) -> None:
        spans = [expression.Span("slur", 0, 1), expression.Span("slur", 2, 3),
                 expression.Span("tie", 4, 5)]
        self.assertEqual(expression.summarize(spans),
                         {"slur": 2, "tie": 1, "hairpin": 0})


if __name__ == "__main__":
    unittest.main()

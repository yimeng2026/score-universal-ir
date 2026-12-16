# -*- coding: utf-8 -*-
"""方面多标签 + 评价极性的双语弱标注规则（weak-rule-v1）。

这是试点基线的**弱监督来源**，不是人工真值：
- 方面：8 个固定 aspect，每个配中英词表/正则，多标签命中；
  MusicCaps 还会把官方 aspect_list 短语也过同一映射器。
- 极性：只收录**评价性**词语。情绪词（sad / 悲伤）归 emotion 方面，
  不自动等于 negative 极性——描述一段悲伤的音乐可以是正面评价。
- 否定：命中词前短窗口内的否定词会翻转该次命中（“not bad”→正面）。

所有函数都是纯函数，单元测试直接覆盖，不访问网络。
"""
from __future__ import annotations

import re
from typing import Any

from .common import ASPECTS

# ---------------------------------------------------------------------------
# 方面词表（英文用正则词边界；中文直接子串）
# ---------------------------------------------------------------------------
ASPECT_PATTERNS: dict[str, list[str]] = {
    "melody": [
        r"\bmelod(?:y|ic|ies|ically)\b", r"\btuneful\b", r"\btune\b",
        r"\bhook(?:s)?\b", r"\bcatch(?:y|ier|iest)\b", r"\bmotif(?:s)?\b",
        r"\brefrain\b", r"\bmelodic phrase\b", r"\bphrase(?:s|ing)?\b",
        r"\briff(?:s)?\b", r"\bmain theme\b", r"\btheme melody\b",
        r"\bcontour\b", r"\barpeggio(?:s)?\b", r"\bcountermelody\b",
        "旋律", "曲調", "曲调", "上口", "抓耳", "洗腦", "洗脑", "動機", "动机",
        "主旋律", "音调", "調子", "调子", "樂句", "乐句", "旋律線", "旋律线",
    ],
    "harmony": [
        r"\bharmon(?:y|ic|ics|ies|ize|ized|ization|izing)\b", r"\bchord(?:s|al|ing)?\b",
        r"\bchord progression\b", r"\bprogressions?\b", r"\bmodulat(?:e|es|ed|ion|ions|ing)\b",
        r"\bkey change\b", r"\bdissonan(?:ce|ces|t)\b", r"\bconsonan(?:ce|t)\b",
        r"\bcadence(?:s)?\b", r"\bvoicing(?:s)?\b", r"\bcounterpoint\b",
        r"\bpolyphon(?:y|ic)\b", r"\batonal\b", r"\bdiatonic\b", r"\bchromatic\b",
        r"\barpeggiated chord\b",
        "和聲", "和声", "和弦", "和音", "和聲進行", "和声进行", "调性", "調性",
        "轉調", "转调", "離調", "离调", "不協和", "不协和", "協和音", "协和",
        "終止式", "终止式", "低音進行", "低音进行", "配和聲", "配和声",
    ],
    "rhythm": [
        r"\brhythm(?:ic|ically|s)?\b", r"\bbeat(?:s)?\b", r"\btempo(?:s)?\b",
        r"\bgroov(?:e|es|y|ing)\b", r"\bsyncopat\w*", r"\bdrum patterns?\b",
        r"\bpercussive\b", r"\bpercussion\b", r"\bbackbeat\b", r"\bdownbeat\b",
        r"\bupbeat\b", r"\btime signature\b", r"\bpuls(?:e|es|ed|ing)\b",
        r"\bflow\b", r"\bdanceable\b", r"\bshuffle\b", r"\bpolyrhythm",
        "節奏", "节奏", "節拍", "节拍", "鼓點", "鼓点", "律動", "律动",
        "速度", "切分", "拍子", "鼓組", "鼓组", "打擊樂", "打击乐",
        "搖擺", "摇摆", "節奏感", "节奏感", "反拍", "重拍", "複節奏", "复节奏",
    ],
    "orchestration": [
        r"\borchestrat\w+", r"\borchestration\b", r"\barrangement(?:s)?\b",
        r"\binstrumentation\b", r"\blayer(?:ed|s|ing)?\b",
        r"\b(?:brass|string|woodwind|rhythm|horn|drum) section\b",
        r"\bbrass (?:hit|stab|entr|section)\w*", r"\bwoodwind\b", r"\btimpani\b",
        r"\bentr(?:y|ies|ance) of\b", r"\bbuild[- ]up\b", r"\bcrescendo\b",
        r"\bensemble\b", r"\bunison\b", r"\btutti\b", r"\bscoring\b",
        "配器", "編曲", "编曲", "聲部", "声部", "弦樂", "弦乐", "銅管", "铜管",
        "木管", "管弦", "層次感", "层次感", "層次", "层次", "編制", "编制",
        "樂器組合", "乐器组合", "齊奏", "齐奏", "合奏", "協奏", "协奏",
        "層層疊加", "层层叠加", "配器法", "樂隊", "乐队", "管弦樂", "管弦乐",
    ],
    "mixing": [
        r"\bmix(?:ed|ing|es|er)?\b", r"\bmixdown\b", r"\bmaster(?:ed|ing)?\b",
        r"\baudio[- ]quality\b", r"\bproduction quality\b", r"\bproduced by\b",
        r"\breverb(?:erant)?\b", r"\bdelay(?:ed)?\b", r"\becho(?:es|ed)?\b",
        r"\bpann(?:ed|ing|s)?\b", r"\bstereo (?:image|field|width)\b",
        r"\bloudness\b", r"\bdynamic range\b", r"\bvolume\b",
        r"\blevels?\b", r"\bbalanc(?:e|ed|ing)\b", r"\bcompress(?:ed|ion|or)\b",
        r"\bequaliz\w+", r"\beq\b", r"\bclipping\b", r"\blow[- ]quality\b",
        r"\bpoor[- ]quality\b", r"\brecording quality\b", r"\bsound quality\b",
        "混音", "母帶", "母带", "音質", "音质", "聲場", "声场", "混響", "混响",
        "迴響", "回响", "音量", "動態範圍", "动态范围", "製作水準", "制作水准",
        "製作精良", "制作精良", "錄製質量", "录制质量", "錄音質量", "录音质量",
        "均衡器", "壓縮器", "压缩", "聲像", "声像", "空間感", "空间感",
        # 注意：刻意不收裸词「錄音/录音」——会误命中「录音室专辑」；
        # 只收「錄音質量/錄製質量/录音质量」等明确指向制作质量的词组。
    ],
    "timbre": [
        r"\btimbre\b", r"\btone colou?r\b", r"\btonal quality\b", r"\btexture\b",
        r"\bsynth(?:esizer)? (?:lead|pad|bass|sound|tone)\b", r"\bsound design\b",
        r"\bdistorted\b", r"\bdistortion\b", r"\bwarm(?:th)?\b", r"\bcrisp(?:ness)?\b",
        r"\bbright(?:ness)?\b", r"\bdark(?:ness)?\b", r"\bmellow\b", r"\brich(?:ness)?\b",
        r"\bmetallic\b", r"\bbreathy\b", r"\bgravelly\b", r"\btinny\b", r"\bfuzzy\b",
        r"\bgritty\b", r"\bsharp tone\b", r"\bsoft tone\b", r"\bclean tone\b",
        "音色", "質感", "质感", "溫暖", "温暖", "清冷", "明亮", "灰暗",
        "粗糙", "細膩", "细腻", "金屬感", "金属感", "氣聲", "气声",
        "顆粒感", "颗粒感", "電子音色", "电子音色", "合成器音色", "失真",
        "音質特色", "聲音質感", "声音质感", "沙啞", "沙哑", "清亮", "渾厚", "浑厚",
    ],
    "emotion": [
        r"\bemotion(?:al|ally)?\b", r"\bmood\b", r"\bfeel(?:ing|ings|s)?\b",
        r"\batmospher(?:e|ic)\b", r"\bsad(?:ness|der|dest)?\b", r"\bhapp(?:y|iness|ier)\b",
        r"\bjoy(?:ful|ous)?\b", r"\bmelanchol\w+", r"\bhaunting\b", r"\beerie\b",
        r"\btense\b", r"\btension\b", r"\bdreamy\b", r"\bchill(?:y)?\b",
        r"\buplifting\b", r"\bbittersweet\b", r"\bnostalgic\b", r"\bepic\b",
        r"\bintimate\b", r"\benergetic\b", r"\bpeaceful\b", r"\baggressive\b",
        r"\banger\b", r"\bangry\b", r"\bfear(?:ful)?\b", r"\bheartbreak\b",
        r"\bsoulful\b", r"\btouching\b", r"\bmoving\b", r"\bpoignant\b",
        r"\bromantic\b", r"\bdark mood\b",
        "情緒", "情绪", "情感", "感情", "氛圍", "氛围", "氣氛", "气氛",
        "感人", "動人", "动人", "憂傷", "忧伤", "悲傷", "悲伤", "傷感", "伤感",
        "歡快", "欢快", "喜悅", "喜悦", "震撼", "共鳴", "共鸣", "好聽", "好听",
        "耐聽", "耐听", "動情", "动情", "深情", "憂鬱", "忧郁", "孤獨", "孤独",
        "溫柔", "温柔", "治癒", "治愈", "熱血", "热血", "激昂", "平靜", "平静",
        "緊張", "紧张", "夢幻", "梦幻", "懷舊", "怀旧", "哀傷", "哀伤",
        "溫馨", "温馨", "浪漫", "磅礴", "氣勢", "气势",
    ],
    "vocals": [
        r"\bvocals?\b", r"\bvoices?\b", r"\bsinging\b", r"\bsings?\b", r"\bsung\b",
        r"\bvocalist(?:s)?\b", r"\bsinger(?:s)?\b", r"\brapper(?:s)?\b",
        r"\brapping\b", r"\brap\b", r"\bchoir(?:s)?\b", r"\bchorus\b",
        r"\blyrics?\b", r"\bfemale vocal\b", r"\bmale vocal\b",
        r"\bbacking vocals?\b", r"\bhumming\b", r"\bspoken word\b",
        r"\bvocal harmon(?:y|ies)\b", r"\bfalsetto\b", r"\bverse\b",
        "人聲", "人声", "演唱", "唱功", "嗓音", "聲線", "声线", "歌喉",
        "合唱", "獨唱", "独唱", "主唱", "和聲伴唱", "和声伴唱", "歌詞", "歌词",
        "咬字", "吐字", "說唱", "说唱", "饒舌", "饶舌", "吟唱", "哼唱",
        "假聲", "假声", "高音", "轉音", "转音", "女聲", "女声", "男聲", "男声",
    ],
}

# 预编译：ASCII 模式忽略大小写；中文模式 compile 也无害。
_COMPILED_ASPECT: dict[str, list[re.Pattern[str]]] = {
    asp: [re.compile(p, re.IGNORECASE) for p in pats]
    for asp, pats in ASPECT_PATTERNS.items()
}

# ---------------------------------------------------------------------------
# 极性词表：只放“评价性”词，不放情绪/音色描述词
# ---------------------------------------------------------------------------
POSITIVE_TERMS: list[str] = [
    # en
    "good", "great", "excellent", "amazing", "outstanding", "superb", "brilliant",
    "beautiful", "gorgeous", "stunning", "fantastic", "wonderful", "lovely",
    "pleasant", "enjoyable", "impressive", "remarkable", "masterful", "masterpiece",
    "classic", "catchy", "strong", "solid", "smooth", "rich", "polished", "crisp",
    "clean", "flawless", "perfect", "best", "praise", "acclaim", "acclaimed",
    "compelling", "engaging", "memorable", "infectious", "elegant", "inventive",
    "innovative", "mature", "cohesive", "nuanced", "delightful", "refreshing",
    "exquisite", "superior", "stellar", "genius", "timeless", "essential",
    "no bad song", "not a bad",
    # zh
    "好聽", "好听", "動聽", "动听", "悅耳", "悦耳", "優秀", "优秀", "精彩",
    "出色", "絕佳", "绝佳", "極佳", "极佳", "優美", "优美", "經典", "经典",
    "驚艷", "惊艳", "喜歡", "喜欢", "真棒", "很棒", "甚好", "完美", "好評", "好评",
    "盛讚", "盛赞", "讚賞", "赞赏", "推崇", "傑作", "杰作", "上乘", "優質", "优质",
    "迷人", "動人", "动人", "感人", "成熟", "完整度高", "水準之上", "水准之上",
    "沒有一首爛歌", "没有一首烂歌", "耐聽", "耐听", "值得一聽", "值得一听",
]
NEGATIVE_TERMS: list[str] = [
    # en
    "bad", "poor", "weak", "awful", "terrible", "horrible", "dreadful",
    "disappointing", "disappointment", "dull", "boring", "bland", "generic",
    "forgettable", "messy", "clumsy", "awkward", "flat", "monotonous",
    "repetitive", "overlong", "uneven", "unremarkable", "lackluster", "lifeless",
    "stale", "dated", "overproduced", "undercooked", "shoddy", "harsh",
    "noisy", "low-quality", "poor-quality", "flaw", "flaws", "cliché", "cliche",
    "uninspired", "unimaginative", "tedious", "annoying", "cringey", "cheesy",
    "worst", "failure", "failed", "ruined", "mess",
    # zh
    "難聽", "难听", "差評", "差评", "糟糕", "乏味", "無聊", "无聊", "失望",
    "粗糙", "平庸", "混亂", "混乱", "刺耳", "不足", "缺陷", "缺點", "缺点",
    "敗筆", "败笔", "瑕疵", "老套", "冗長", "冗长", "單調", "单调", "呆板",
    "生硬", "拙劣", "粗糙", "不耐聽", "不耐听", "遜色", "逊色", "乏善可陳", "乏善可陈",
    "搶耳",  # 注意：在“遠不如…搶耳”中为中性偏正面词，靠否定/比较语境处理
]

# “搶耳/抢耳”本身是正面（抓耳），从负向表移除；上面保留会误伤，这里显式剔除。
NEGATIVE_TERMS = [t for t in NEGATIVE_TERMS if t not in {"搶耳"}]
POSITIVE_TERMS = [t for t in POSITIVE_TERMS if t not in {"no bad song", "not a bad"}]

_EN_NEGATORS = re.compile(
    r"\b(?:not|no|never|neither|nor|n't|hardly|barely|scarcely|without)\b[^.!?]{0,24}$",
    re.IGNORECASE,
)
_ZH_NEGATORS = ("并不", "並不", "不太", "不", "没", "沒有", "没有", "未", "別", "别",
                "無", "无", "非", "未免")
# 这些词首字虽是否定字，但词本身是正面评价，不能触发翻转。
_ZH_LEXICALIZED = ("不錯", "不错", "不俗", "不凡", "不朽", "不凡", "了不起")


def _term_pattern(term: str) -> re.Pattern[str]:
    if re.fullmatch(r"[a-z0-9 '\-]+", term):
        return re.compile(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", re.IGNORECASE)
    return re.compile(re.escape(term))


_POS_PATTERNS = [_term_pattern(t) for t in POSITIVE_TERMS]
_NEG_PATTERNS = [_term_pattern(t) for t in NEGATIVE_TERMS]


def map_aspects(text: str, extra_phrases: list[str] | None = None) -> list[str]:
    """文本（可再附加 MusicCaps 官方 aspect 短语）→ 命中的方面列表（按固定顺序）。"""
    haystack = (text or "").lower()
    if extra_phrases:
        haystack = haystack + "\n" + "\n".join(p.lower() for p in extra_phrases)
    hit: set[str] = set()
    for asp in ASPECTS:
        if any(pat.search(haystack) for pat in _COMPILED_ASPECT[asp]):
            hit.add(asp)
    return [a for a in ASPECTS if a in hit]


def aspect_evidence(text: str, extra_phrases: list[str] | None = None) -> dict[str, list[str]]:
    """同 map_aspects，但返回每个方面命中的词，供 manifest/provenance 审计。"""
    haystack = text or ""
    if extra_phrases:
        haystack = haystack + "\n" + "\n".join(extra_phrases)
    lowered = haystack.lower()
    evidence: dict[str, list[str]] = {}
    for asp in ASPECTS:
        matched: list[str] = []
        for pat in _COMPILED_ASPECT[asp]:
            m = pat.search(lowered)
            if m:
                matched.append(m.group(0))
        if matched:
            evidence[asp] = sorted(set(matched))[:8]
    return evidence


def _negated(prefix: str, lang: str) -> bool:
    if lang == "zh":
        tail = prefix[-8:]
        return any(n in tail for n in _ZH_NEGATORS)
    return bool(_EN_NEGATORS.search(prefix[-40:]))


def polarity(text: str) -> tuple[str, dict[str, Any]]:
    """评价极性规则。返回 (label, trace)；trace 记录命中与翻转，便于复核。"""
    s = text or ""
    lang = "zh" if re.search(r"[一-鿿]", s) else "en"
    pos_hits: list[str] = []
    neg_hits: list[str] = []
    flipped: list[str] = []

    for terms, patterns, bucket in (
        (POSITIVE_TERMS, _POS_PATTERNS, "pos"),
        (NEGATIVE_TERMS, _NEG_PATTERNS, "neg"),
    ):
        for term, pat in zip(terms, patterns):
            for m in pat.finditer(s):
                word = m.group(0)
                if lang == "zh" and word in _ZH_LEXICALIZED:
                    neg = False
                else:
                    neg = _negated(s[: m.start()], lang)
                if neg:
                    flipped.append(f"{'+' if bucket == 'pos' else '-'}:{word}")
                    # 翻转：正面词被否定 → 负向；负面词被否定 → 正向
                    (neg_hits if bucket == "pos" else pos_hits).append(word + "^")
                else:
                    (pos_hits if bucket == "pos" else neg_hits).append(word)

    n_pos, n_neg = len(pos_hits), len(neg_hits)
    if n_pos and n_neg:
        label = "mixed"
    elif n_pos:
        label = "positive"
    elif n_neg:
        label = "negative"
    else:
        label = "neutral"
    return label, {
        "method": "lexicon-negation-v1",
        "pos": sorted(set(pos_hits))[:10],
        "neg": sorted(set(neg_hits))[:10],
        "flipped": sorted(set(flipped))[:10],
        "lang_guess": lang,
    }


_WORK_TITLE = re.compile(r"《[^》]{0,60}》")


def mask_work_titles(text: str) -> str:
    """把《作品名》整体替换为等长空白，避免标题内词（如《饶舌争霸战》）污染标签。

    摘录原文不做修改；掩码只用于 aspect/polarity 规则匹配。
    """
    return _WORK_TITLE.sub(lambda m: " " * len(m.group(0)), text or "")


def label_text(text: str, extra_phrases: list[str] | None = None,
               mask_titles: bool = True) -> dict[str, Any]:
    """采集器便捷入口：一次产出 aspect / polarity 与溯源证据。

    mask_titles=True 时，规则只在《作品名》掩码后的文本上匹配；
    MusicCaps 的官方 aspect_list 是独立短语，不经过掩码。
    """
    matched_text = mask_work_titles(text) if mask_titles else (text or "")
    aspects = map_aspects(matched_text, extra_phrases)
    pol, trace = polarity(matched_text)
    ev = aspect_evidence(matched_text, extra_phrases)
    return {
        "aspect": aspects,
        "polarity": pol,
        "label_method": "musiccaps-aspect-list+weak-rule-v1" if extra_phrases else "weak-rule-v1",
        "polarity_method": trace["method"],
        "evidence": {"aspect_terms": ev, "polarity": trace},
    }

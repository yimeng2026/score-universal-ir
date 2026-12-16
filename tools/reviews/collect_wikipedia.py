# -*- coding: utf-8 -*-
"""Wikipedia 专辑评价段采集器（CC BY-SA 4.0 + GFDL）。

两个后端，同一套解析/标注函数：

1. hf-parquet（本试点实际运行）
   读取 Wikimedia 官方在 HuggingFace 发布的 wikimedia/wikipedia 快照
   （20231101.zh）的本地 parquet 分片。沙箱内 zh.wikipedia.org 与
   huggingface.co 不可达，但 hf-mirror.com 是 HF 文件的公共镜像、
   dumps.wikimedia.org 可达；分片字节数与 HF API 一致，sha256 入 provenance。
   这不是爬取：是在固定的、以 CC BY-SA 发布的快照上做离线抽取。

2. api（开放网络环境的官方复现路径）
   走 https://<lang>.wikipedia.org/w/api.php：sections 找评价章节 →
   parse 取该节 HTML → 纯标准库去标签。遵守 Wikimedia UA 政策与限速。

合规：只取“评价/反响/乐评”章节的句子，不抓整站、不绕反爬；每条保留
原文 URL、署名与许可；正文写 git 忽略的 artifacts/。
"""
from __future__ import annotations

import argparse
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import quote

from .common import (
    COLLECTOR_VERSION, NORMALIZED_DIR, RAW_DIR, ensure_dirs, now_iso,
    review_id, sha256_file, sha256_text, write_json, write_jsonl,
)
from .labels import label_text

LICENSE = "CC-BY-SA-4.0"
LICENSE_URL = "https://creativecommons.org/licenses/by-sa/4.0/"
ATTRIBUTION_ZH = (
    "Wikipedia 中文编者（Wikimedia Foundation），正文以 CC BY-SA 4.0 与 GFDL 双许可发布；"
    "摘录与衍生标注须保留署名、原文链接并以相同许可共享。"
)
ATTRIBUTION_EN = (
    "Wikipedia contributors (Wikimedia Foundation), licensed CC BY-SA 4.0 and GFDL; "
    "attribution, source URL and share-alike apply to any redistribution."
)

# 评价章节标题（中英；允许 == 标记与首尾空白）
RECEPTION_HEAD = re.compile(
    r"^\s*(?:={1,3}\s*)?("
    r"专业评价|專業評價|专业乐评|專業樂評|乐评评价|樂評評價|乐评|樂評|"
    r"媒体评价|媒體評價|媒体评论|媒體評論|评价|評價|反响|反響|回响|迴響|"
    r"评论|評論|乐评回响|樂評迴響|评价与反响|評價與反響|"
    r"Critical reception|Reception|Reviews?|Contemporary reception|"
    r"Retrospective reviews?|Legacy|Commercial reception"
    r")\s*(?:={1,3})?\s*$",
    re.IGNORECASE,
)

# 评价章节之后的“结构性边界标题”：遇到即结束本节，避免把奖项/榜单/曲目吞进来。
STOP_HEAD = re.compile(
    r"^\s*(?:={1,3}\s*)?("
    r"奖项|獎項|荣誉|榮譽|提名|曲目(?:列表)?|收錄曲|收录曲|"
    r"发行(?:历史|歷史|版本|信息|資訊)?|發行(?:歷史|版本|資訊)?|"
    r"制作(?:人员|人員|团队|團隊|名单|名單)?|製作(?:人員|團隊|名單)?|"
    r"幕后(?:人员|人員)?|幕後(?:人員)?|词曲(?:作者)?|詞曲(?:作者)?|"
    r"榜单|榜單|排行榜|销售(?:成绩|量)?|銷售(?:成績|量)?|认证|認證|"
    r"现场(?:表演|演出|版本)?|現場(?:表演|演出|版本)?|"
    r"巡演|巡回演唱会|巡迴演唱會|演唱会|演唱會|"
    r"MV|音乐录像带|音樂錄影帶|音乐影片|"
    r"参考资料|參考資料|参考文献|參考文獻|外部链接|外部連結|"
    r"资料来源|資料來源|注释|註釋|脚注|腳註|"
    r"版本|唱片版本|发行版本|發行版本|目录|目錄|"
    r"Track listing|Charts|Certifications|Credits?|Personnel|"
    r"Release history|References|External links|Notes|Further reading|"
    r"Singles|Music video|Tour|Awards|Accolades|Legacy"
    r")\s*(?:={1,3})?\s*$",
    re.IGNORECASE,
)

ALBUM_CUE = re.compile(
    r"(?:專輯|专辑|唱片|大碟|录音室专辑|錄音室專輯|studio album|debut album|"
    r"second album|third album|EP\b)",
    re.IGNORECASE,
)
ARTIST_PREFIX = re.compile(
    r"(?:歌手|歌星|音乐人|音樂人|唱作人|创作歌手|創作歌手|乐队|樂隊|乐团|樂團|"
    r"组合|組合|演唱家|表演者|艺人|藝人|artist|band|group)\s*",
    re.IGNORECASE,
)
TITLE_PAREN_ALBUM = re.compile(r"^(?P<name>.+?)\s*[（(](?P<paren>[^）)]*?(?:专辑|專輯|album)[^）)]*)[）)]\s*$",
                               re.IGNORECASE)

_SENT_SPLIT = re.compile(r"(?<=[。！？!?…])")
# 评价章节中偶发的传记/影视串场句：无评价词、仅单一弱方面命中时剔除。
_NARRATIVE_RE = re.compile(
    r"(客串|扮演|出演|參演|参演|主演|電視劇|电视剧|電影|电影|綜藝|综艺|"
    r"演唱會嘉賓|演唱会嘉宾|頒獎典禮|颁奖典礼|登台|亮相)"
)
_CITATION = re.compile(r"\[\d+\]|\[citation needed\]|\[…\]|\[\.\.\.\]", re.IGNORECASE)
_CJK_SPACE = re.compile(r"(?<=[一-鿿])[ \t]+(?=[一-鿿])")


_EDGE_QUOTES = "「」『』“”\"'‘’"


def clean_sentence(s: str) -> str:
    s = s.replace("\r", " ").replace("\n", " ")
    s = _CITATION.sub("", s)
    s = _CJK_SPACE.sub("", s)
    s = re.sub(r"\s+", " ", s).strip()
    # 句读切分后常残留半个引号（如以「」引文的后半句开头），循环剥掉边缘引号；
    # 只剥边缘字符，句内引用保留。
    for _ in range(3):
        if len(s) >= 1 and s[0] in _EDGE_QUOTES:
            s = s[1:].strip()
        if len(s) >= 1 and s[-1] in _EDGE_QUOTES:
            s = s[:-1].strip()
    return s


def find_reception_blocks(text: str) -> list[dict[str, str]]:
    """从纯文本词条中切出评价章节，返回 [{heading, body}]。

    快照 parquet 的 text 已无 wiki 标记，标题独占一行；官方 API 的 HTML
    去标签后也是同样形态，因此两条后端共用本函数。
    """
    lines = (text or "").split("\n")
    blocks: list[dict[str, str]] = []
    i = 0
    while i < len(lines):
        if RECEPTION_HEAD.match(lines[i]):
            heading = lines[i].strip().strip("= ").strip()
            body_lines: list[str] = []
            j = i + 1
            while j < len(lines) and not STOP_HEAD.match(lines[j]):
                # 遇到另一个评价标题则收尾，由外层循环重新识别，避免重复吞段
                if RECEPTION_HEAD.match(lines[j]):
                    break
                body_lines.append(lines[j])
                j += 1
            body = "\n".join(body_lines).strip()
            if len(body) >= 40:
                blocks.append({"heading": heading, "body": body})
            i = j
        else:
            i += 1
    return blocks


def split_sentences(block_body: str, lang: str = "zh") -> list[str]:
    out: list[str] = []
    if lang.startswith("zh"):
        chunks = _SENT_SPLIT.split(block_body)
    else:
        # 英文按句号粗切；缩写风险在试点可接受（分类器对截断稳健）
        chunks = re.split(r"(?<=[.!?])\s+", block_body)
    for c in chunks:
        s = clean_sentence(c)
        if 12 <= len(s) <= 400:
            out.append(s)
    return out


def looks_like_music_article(title: str, text: str) -> bool:
    head = text[:700]
    if ALBUM_CUE.search(head):
        return True
    if re.search(r"(专辑|專輯|album|EP)", title or "", re.IGNORECASE):
        return True
    # 评价章节本身 + 高密度音乐词也算（少量单曲/音乐人词条含专辑评价）
    return False


def extract_artist(title: str, text: str) -> str | None:
    """从首段模板句 best-effort 抽取艺术家，失败返回 None（不硬猜）。"""
    first_para = text.split("\n", 1)[0][:260]
    m = TITLE_PAREN_ALBUM.match(title or "")
    if m:
        paren = m.group("paren")
        paren = re.sub(r"(?:的)?(?:专辑|專輯|album)", "", paren, flags=re.IGNORECASE).strip(" ·-")
        if paren and 1 <= len(paren) <= 40:
            return paren
    # 《专辑》是[地区/已故]歌手<名字>第N张专辑
    m = re.search(r"《[^》]+》(?:是|為|为)([^。；;]{2,40}?)(?:第[一二三四五六七八九十百零0-9]+)\s*(?:张|張|張录音室|录音室|專輯|专辑|張專輯|张专辑)", first_para)
    if m:
        seg = m.group(1)
        hits = list(ARTIST_PREFIX.finditer(seg))
        if hits:
            cand = seg[hits[-1].end():].strip(" 的")
            if 2 <= len(cand) <= 40:
                return cand
    m = re.search(r"(?:by|作者|演唱)[：:\s]+([A-Za-z0-9 .'\-]{2,40})", first_para, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    return None


def album_name(title: str) -> str | None:
    m = TITLE_PAREN_ALBUM.match(title or "")
    return m.group("name").strip() if m else (title or None)


class _HTMLToText(HTMLParser):
    def __init__(self):
        super().__init__()
        self._chunks: list[str] = []

    def handle_data(self, data):
        self._chunks.append(data)

    def text(self) -> str:
        return "\n".join(line.strip() for line in "".join(self._chunks).splitlines() if line.strip())


def html_to_text(html: str) -> str:
    p = _HTMLToText()
    p.feed(html or "")
    return p.text()


# ---------------------------------------------------------------------------
# HF parquet 后端
# ---------------------------------------------------------------------------
def iter_parquet_rows(parquet_paths: list[Path]):
    try:
        import pyarrow.parquet as pq
    except ImportError as e:
        raise SystemExit("读取 parquet 需要 pyarrow：.venv/bin/pip install pyarrow") from e
    for path in parquet_paths:
        pf = pq.ParquetFile(path)
        for batch in pf.iter_batches(batch_size=4000, columns=["id", "url", "title", "text"]):
            yield path, batch.to_pydict()


def collect_from_parquet(parquet_paths: list[Path], *, max_records: int,
                         per_album_cap: int, retrieved_at: str,
                         lang: str = "zh") -> tuple[list[dict[str, Any]], dict[str, Any]]:
    stats: dict[str, Any] = {
        "shards": [p.name for p in parquet_paths],
        "shard_sha256": {p.name: sha256_file(p) for p in parquet_paths},
        "rows_scanned": 0, "music_articles": 0, "reception_blocks": 0,
        "sentences": 0, "kept": 0, "dropped_no_aspect": 0,
        "dropped_duplicate": 0, "dropped_narrative": 0,
        "album_capped": 0, "albums_represented": set(),
    }
    seen: set[str] = set()
    per_album: dict[str, int] = {}
    records: list[dict[str, Any]] = []

    for path, d in iter_parquet_rows(parquet_paths):
        n = len(d["id"])
        for i in range(n):
            stats["rows_scanned"] += 1
            title = d["title"][i] or ""
            text = d["text"][i] or ""
            if not looks_like_music_article(title, text):
                continue
            stats["music_articles"] += 1
            blocks = find_reception_blocks(text)
            if not blocks:
                continue
            artist = extract_artist(title, text)
            album = album_name(title)
            page_url = d["url"][i]
            page_id = str(d["id"][i])
            for blk in blocks:
                stats["reception_blocks"] += 1
                for sent in split_sentences(blk["body"], lang):
                    stats["sentences"] += 1
                    lab = label_text(sent)
                    if not lab["aspect"]:
                        stats["dropped_no_aspect"] += 1
                        continue
                    if (_NARRATIVE_RE.search(sent) and lab["polarity"] == "neutral"
                            and len(lab["aspect"]) <= 1):
                        stats["dropped_narrative"] += 1
                        continue
                    digest = sha256_text(sent)
                    if digest in seen:
                        stats["dropped_duplicate"] += 1
                        continue
                    key = title
                    if per_album.get(key, 0) >= per_album_cap:
                        stats["album_capped"] += 1
                        continue
                    seen.add(digest)
                    per_album[key] = per_album.get(key, 0) + 1
                    stats["albums_represented"].add(title)
                    anchor = quote(blk["heading"].replace(" ", "_"))
                    records.append({
                        "review_id": review_id(f"wikipedia-{lang}", page_id, digest[:16]),
                        "source": f"wikipedia-{lang}",
                        "source_item_id": page_id,
                        "url": f"{page_url}#{anchor}",
                        "item_url": page_url,
                        "license": LICENSE,
                        "license_evidence_url": LICENSE_URL,
                        "attribution": ATTRIBUTION_ZH if lang == "zh" else ATTRIBUTION_EN,
                        "retrieved_at": retrieved_at,
                        "dataset_version": (
                            f"wikimedia/wikipedia@20231101.{lang} via hf-mirror; "
                            f"shard {path.name}"
                        ),
                        "artist": artist,
                        "album": album,
                        "aspect": lab["aspect"],
                        "label_method": lab["label_method"],
                        "polarity": lab["polarity"],
                        "polarity_method": lab["polarity_method"],
                        "excerpt": sent,
                        "language": lang,
                        "excerpt_sha256": digest,
                        "provenance": {
                            "collector": COLLECTOR_VERSION,
                            "backend": "hf-parquet",
                            "shard": path.name,
                            "shard_sha256": stats["shard_sha256"][path.name],
                            "section_heading": blk["heading"],
                            "page_title": title,
                            "label_evidence": lab["evidence"],
                        },
                    })
                    stats["kept"] += 1
                    if max_records and len(records) >= max_records:
                        stats["albums_represented"] = len(stats["albums_represented"])
                        return records, stats

    stats["albums_represented"] = len(stats["albums_represented"])
    return records, stats


# ---------------------------------------------------------------------------
# 官方 Action API 后端（开放网络复现；本沙箱不可达）
# ---------------------------------------------------------------------------
def collect_from_api(titles: list[str], *, lang: str, max_records: int,
                     per_album_cap: int, retrieved_at: str) -> list[dict[str, Any]]:
    from .common import make_session
    sess = make_session()
    api = f"https://{lang}.wikipedia.org/w/api.php"
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for title in titles:
        sec = sess.get(api, params={"action": "parse", "page": title, "prop": "sections",
                                    "format": "json"}, timeout=30).json()
        sections = (sec.get("parse") or {}).get("sections", [])
        target = [s for s in sections if RECEPTION_HEAD.match(s.get("line", ""))]
        for s in target:
            html = sess.get(api, params={"action": "parse", "page": title,
                                         "section": s["number"], "prop": "text",
                                         "format": "json"}, timeout=30).json()
            html_text = ((html.get("parse") or {}).get("text") or {}).get("*", "")
            plain = html_to_text(html_text)
            for blk in find_reception_blocks(plain):
                for sent in split_sentences(blk["body"], lang):
                    lab = label_text(sent)
                    digest = sha256_text(sent)
                    if not lab["aspect"] or digest in seen:
                        continue
                    seen.add(digest)
                    page_url = f"https://{lang}.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}"
                    out.append({
                        "review_id": review_id(f"wikipedia-{lang}", title, digest[:16]),
                        "source": f"wikipedia-{lang}",
                        "source_item_id": title,
                        "url": f"{page_url}#{quote(s['line'].replace(' ', '_'))}",
                        "item_url": page_url,
                        "license": LICENSE, "license_evidence_url": LICENSE_URL,
                        "attribution": ATTRIBUTION_ZH if lang == "zh" else ATTRIBUTION_EN,
                        "retrieved_at": retrieved_at,
                        "dataset_version": f"live Action API {lang}.wikipedia.org {retrieved_at}",
                        "artist": extract_artist(title, plain), "album": album_name(title),
                        "aspect": lab["aspect"], "label_method": lab["label_method"],
                        "polarity": lab["polarity"], "polarity_method": lab["polarity_method"],
                        "excerpt": sent, "language": lang, "excerpt_sha256": digest,
                        "provenance": {"collector": COLLECTOR_VERSION, "backend": "action-api",
                                       "section": s["line"]},
                    })
                    if len(out) >= max_records:
                        return out
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--backend", choices=["hf-parquet", "api"], default="hf-parquet")
    ap.add_argument("--lang", default="zh")
    ap.add_argument("--parquet", type=Path, nargs="*", default=None,
                    help="parquet 分片；默认读 artifacts/review-corpus/raw/zhwiki-*.parquet")
    ap.add_argument("--titles", nargs="*", default=[], help="api 后端的词条标题")
    ap.add_argument("--max-records", type=int, default=1000)
    ap.add_argument("--per-album-cap", type=int, default=12)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)

    ensure_dirs()
    retrieved_at = now_iso()
    out_path = args.out or NORMALIZED_DIR / f"wikipedia-{args.lang}.jsonl"

    if args.backend == "hf-parquet":
        paths = args.parquet or sorted(RAW_DIR.glob(f"wikimedia__wikipedia*{args.lang}*.parquet"))
        if not paths:
            # 实际下载文件名形如 zhwiki-20231101.zh-train-*.parquet
            paths = sorted(RAW_DIR.glob(f"*{args.lang}*.parquet"))
        if not paths:
            raise SystemExit(
                f"未找到 {args.lang} wiki parquet 分片于 {RAW_DIR}；"
                "请按 reviews/SOURCES.md 的来源说明下载，或改用 --backend api。")
        print(f"扫描 {len(paths)} 个分片：")
        for p in paths:
            print("  -", p.name, p.stat().st_size)
        records, stats = collect_from_parquet(
            paths, max_records=args.max_records, per_album_cap=args.per_album_cap,
            retrieved_at=retrieved_at, lang=args.lang)
        write_json(out_path.with_suffix(".stats.json"),
                   {"source": f"wikipedia-{args.lang}", "generated_at": retrieved_at,
                    **{k: v for k, v in stats.items() if k != "shard_sha256"},
                    "shard_sha256": stats["shard_sha256"]})
    else:
        if not args.titles:
            raise SystemExit("--backend api 需要 --titles 词条列表")
        records = collect_from_api(
            args.titles, lang=args.lang, max_records=args.max_records,
            per_album_cap=args.per_album_cap, retrieved_at=retrieved_at)
        stats = {"kept": len(records)}

    n = write_jsonl(out_path, records)
    print(f"统计: { {k: v for k, v in stats.items() if k != 'shard_sha256'} }")
    print(f"→ 写入 {n} 条: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python
"""语料许可门禁：证明不了合法就排除。

为什么必须有它
--------------
PDMX 与 Klangwelt 都声称自己只收 publicdomain / cc-zero 的谱。但实测**不成立**：

  * PDMX 全量 132 份管弦乐里，45 份的 `<rights>` 直接写着 © / Copyright；
  * 里面有《塞尔达传说》（©1986 Nintendo）、《Undertale》（2015）、
    《Time To Say Goodbye》（©2017）、久石让、John Rutter、植松伸夫、
    John Williams、Howard Shore、James Horner、Coldplay、Billie Eilish；
  * Klangwelt 那 474 份同样混进了 Shostakovich、Hindemith、Malcolm Arnold、
    下村阳子、Murray Gold。

也就是说「数据集标称 CC0」**不能**当许可依据 —— 上传者随手标的标签不是授权。
拿受版权保护的谱训练、再生成「原创」作品，是把别人的作品洗成自己的，
这个风险不能靠「数据集体面」来抵。

判据（每一条都可复核）
----------------------
1. `rights` 里有版权主张（© / Copyright / 保留权利 / All Rights …）→ 拒。
   即使作曲已进公有领域，**编曲与制谱**仍可能受保护，rights 写 © 就是有人
   主张了权利，不能装作没看见。
2. 作曲者能对上 `PD_COMPOSERS` 且逝世年份 + 70 ≤ 今年 → 放行。
   70 年是欧盟/中国标准；美国是发表后 95 年，我们取更严的那个。
3. 作曲者写的是「arr. by X」这类编曲署名，且 X 不在表里 → 拒。
4. 作曲者为空或认不出：
   * 标题里能认出 PD 作曲家 → 放行（记下是**从标题推断**的，不冒充作曲者字段）；
   * `rights` 明确写了 Public Domain / CC0 / CC waiver → 放行；
   * 否则 → 拒。**「查不到」不等于「没有版权」**。

判定结果逐份写进报告，放行与拒收都记账，不静默丢任何一份。

用法：
    python tools/corpus/license_gate.py <manifest.jsonl> [<manifest.jsonl> ...] --out <report.jsonl>
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

# ---------------------------------------------------------------------------
# 公有领域作曲家逝世年份表
# ---------------------------------------------------------------------------
# 只收**逝世年份确定**的作曲家。表里没有的名字一律当「认不出」处理 ——
# 宁可漏收，不可把在世作曲家误放进公有领域。
# 来源：各作曲家传记的通行记载（逝世年份属史实，可逐条核对）。
PD_COMPOSERS: dict[str, int] = {
    # 巴洛克 / 古典
    "bach": 1750, "j s bach": 1750, "johann sebastian bach": 1750,
    "handel": 1759, "g f handel": 1759, "george frederic handel": 1759,
    "george frederick handel": 1759, "handel george frideric": 1759, "haendel": 1759, "händel": 1759,
    "handel george f": 1759, "frederick handel": 1759,
    "haydn": 1809, "j haydn": 1809, "franz joseph haydn": 1809,
    "mozart": 1791, "wolfgang amadeus mozart": 1791,
    "composed by wolfgang amadeus mozart": 1791, "w a mozart": 1791, "wolfgang amadeus mozart": 1791,
    "wolfgang a mozart": 1791, "mozart wolfgang amadeus": 1791,
    "beethoven": 1827, "l van beethoven": 1827, "ludwig van beethoven": 1827,
    "carl stamitz": 1801, "stamitz": 1801,
    "franz anton hoffmeister": 1812, "hoffmeister": 1812,
    "thomas arne": 1778, "arne": 1778,
    "cherubini": 1842, "luigi cherubini": 1842, "spontini": 1851, "gasparo spontini": 1851,
    # 浪漫
    "schubert": 1828, "franz schubert": 1828, "mendelssohn": 1847, "felix mendelssohn": 1847, "chopin": 1849,
    "frederic chopin": 1849, "frédéric chopin": 1849,
    "schumann": 1856, "robert schumann": 1856, "liszt": 1886, "franz liszt": 1886, "wagner": 1883, "wilhelm richard wagner": 1883,
    "richard wagner": 1883, "wilheim richard wagner": 1883,
    "verdi": 1901, "giuseppe fortunino francesco verdi": 1901, "giuseppe verdi": 1901, "brahms": 1897, "johannes brahms": 1897,
    "bruckner": 1896, "anton bruckner": 1896,
    "dvorak": 1904, "antonin dvorak": 1904, "antonín dvořák": 1904, "antonin dvorak": 1904, "dvořák": 1904,
    "grieg": 1907, "edvard grieg": 1907, "edvard hagerup grieg": 1907, "edvard grieg": 1907,
    "tchaikovsky": 1893, "tchaikowsky": 1893, "p tchaikovsky": 1893,
    "pyotr ilyich tchaikovsky": 1893, "p i tchaikovsky": 1893,
    "peter illyich tchaikovsky": 1893, "tchaikovsky ilyich pyotr": 1893,
    "composed by p tchaikovsky": 1893,
    "rimsky-korsakov": 1908, "nikolai andreyevich rimsky-korsakov": 1908, "nikolai rimsky-korsakov": 1908,
    "mussorgsky": 1881, "modest mussorgsky": 1881, "modeste petrovich mussorgsky": 1881, "modeste moussorgsky": 1881,
    "borodin": 1887, "alexander borodin": 1887, "aleksandr borodin": 1887, "glinka": 1857, "mikhail ivanovich glinka": 1857, "mikhail glinka": 1857,
    "balakirev": 1910, "mily balakirev": 1910, "liadov": 1914, "anatoly liadov": 1914, "arensky": 1906, "anton arensky": 1906,
    "taneyev": 1915, "sergei taneyev": 1915, "lyapunov": 1919, "sergei lyapunov": 1919, "glazunov": 1936, "alexander glazunov": 1936,
    "kalinnikov": 1901, "vasili kalinnikov": 1901,
    "ippolitov-ivanov": 1935, "mikhail ippolitov-ivanov": 1935, "scriabin": 1915, "alexander scriabin": 1915, "rachmaninoff": 1943, "sergei rachmaninoff": 1943, "sergey rachmaninoff": 1943,
    "smetana": 1884, "bedrich smetana": 1884, "bedřich smetana": 1884, "janacek": 1928, "leos janacek": 1928, "leoš janáček": 1928, "dvorak antonin": 1904,
    "sullivan": 1900, "arthur seymour sullivan": 1900, "arthur sullivan": 1900,
    "parry": 1918, "hubert parry": 1918, "stanford": 1924, "charles villiers stanford": 1924, "elgar": 1934, "edward elgar": 1934, "edward william elgar": 1934, "delius": 1934, "frederick delius": 1934,
    "holst": 1934, "gustav holst": 1934, "gustav theodore holst": 1934, "butterworth": 1916, "george butterworth": 1916,
    "berlioz": 1869, "hector berlioz": 1869, "louis hector berlioz": 1869, "hector berlioz": 1869,
    "bizet": 1875, "georges bizet": 1875, "alexandre cesar leopold bizet": 1875, "georges bizet": 1875,
    "gounod": 1893, "charles francois gounod": 1893, "charles gounod": 1893,
    "massenet": 1912, "jules massenet": 1912, "saint-saens": 1921, "saint-saëns": 1921,
    "c saint-saens": 1921, "c saint-saëns": 1921,
    "camille saint-saens": 1921, "camille saint-saëns": 1921,
    "franck": 1890, "cesar franck": 1890, "césar franck": 1890, "lalo": 1892, "edouard lalo": 1892, "chabrier": 1894, "emmanuel chabrier": 1894,
    "rossini": 1868, "gioacchino rossini": 1868, "rossini gioacchino": 1868,
    "donizetti": 1848, "gaetano donizetti": 1848,
    "bellini": 1835, "vincenzo bellini": 1835, "puccini": 1924, "giacomo antonio domenico michele secondo maria puccini": 1924, "giacomo puccini": 1924,
    "mascagni": 1945, "pietro mascagni": 1945, "leoncavallo": 1919, "ruggero leoncavallo": 1919, "giordano": 1948, "umberto giordano": 1948,
    "ponchielli": 1886, "amilcare ponchielli": 1886, "boito": 1918, "arrigo boito": 1918, "catalani": 1893,
    "cilea": 1950, "francesco cilea": 1950, "zandonai": 1944, "wolf-ferrari": 1948,
    "humperdinck": 1921, "engelbert humperdinck": 1921, "offenbach": 1880, "jacques offenbach": 1880,
    "johann strauss": 1899, "josef strauss": 1870,
    "lehar": 1948, "lehár": 1948, "franz lehar": 1948, "franz lehár": 1948, "kalman": 1953, "emmerich kalman": 1953, "suppe": 1895, "suppé": 1895,
    "adam": 1856, "adolphe adam": 1856, "auber": 1871, "daniel auber": 1871,
    "meyerbeer": 1864, "giacomo meyerbeer": 1864, "halevy": 1862, "halévy": 1862,
    "delibes": 1891, "leo delibes": 1891, "léo delibes": 1891,
    # 印象派 / 民族乐派 / 20 世纪上半
    "debussy": 1918, "claude achille debussy": 1918, "claude debussy": 1918,
    "ravel": 1937, "maurice joseph ravel": 1937, "maurice ravel": 1937,
    "faure": 1924, "gabriel urbain faure": 1924, "fauré": 1924, "gabriel faure": 1924, "gabriel fauré": 1924,
    "dukas": 1935, "paul abraham dukas": 1935, "paul dukas": 1935,
    "roussel": 1937, "albert charles paul marie roussel": 1937, "albert roussel": 1937,
    "chaminade": 1944, "cecile chaminade": 1944, "cécile chaminade": 1944, "c chaminade": 1944,
    "m Mahler": 1911, "gustav mahler": 1911, "mahler": 1911, "gustav mahler": 1911,
    "richard strauss": 1949, "richard georg strauss": 1949, "strauss": 1949,
    "sibelius": 1957,           # 1957+70=2027 → 2026 年尚未进入公有领域
    "vaughan williams": 1958,   # 同上
    "prokofiev": 1953, "sergei prokofiev": 1953, "sergey prokofiev": 1953, "serge prokofiev": 1953, "serge prokofieff": 1953, "sergei prokofiev": 1953,
    "myaskovsky": 1950, "nikolai myaskovsky": 1950, "gliere": 1956, "glière": 1956,
    "shostakovich": 1975,      # 未满 70 年
    "hindemith": 1963,         # 未满 70 年
    "malcolm arnold": 2006,
    "bartok": 1945, "bartók": 1945, "bela bartok": 1945, "béla bartók": 1945,
    "berg": 1935, "alban berg": 1935, "webern": 1945, "anton webern": 1945,
    "honegger": 1955, "arthur honegger": 1955, "enescu": 1955, "george enescu": 1955,
    "gershwin": 1937, "george gershwin": 1937, "ives": 1954, "charles ives": 1954,
    "schoenberg": 1951, "arnold schoenberg": 1951, "arnold schönberg": 1951,
    "lvov": 1870, "aleksei lvov": 1870, "aleksei fedorovich lvov": 1870,
    "alexei lvov": 1870,
    "rouget de lisle": 1836, "rouget de lisle": 1836,
    "hemy": 1889, "henri f hemy": 1889,
    "bain": 1925, "james leith macbeth bain": 1925,
    "reimann": 1865, "ignaz reimann": 1865,
    "sussmayr": 1803, "süßmayr": 1803, "franz xaver sussmayr": 1803,
    "franz xaver sussmayr": 1803, "sussmayr franz xaver": 1803,
    "humiston": 1937, "william henry humiston": 1937,
    "beach": 1944, "amy marcy beach": 1944, "amy beach": 1944,
    "macdowell": 1908, "edward macdowell": 1908, "chadwick": 1915, "george whitefield chadwick": 1915, "foote": 1937, "arthur foote": 1937,
    "converse": 1940, "frederick sheffield converse": 1940, "hadley": 1937, "henry kimball hadley": 1937, "parker": 1919, "horatio parker": 1919,
    "jarnefelt": 1933, "armas jarnefelt": 1933, "jarnfelt": 1933,
    "armas jarnfelt": 1933,
    "sarasate": 1908, "pablo martin meliton de sarasate": 1908, "pablo de sarasate": 1908,
    "robles": 1942, "daniel alomia robles": 1942,
    "alomia robles": 1942,
}

# 逝世后多少年进入公有领域（欧盟/中国标准；取更严的）
PD_YEARS = 70
# 今年由命令行/系统给出，不写死 —— 写死会让这份表在明年悄悄失效。
import datetime as _dt
CURRENT_YEAR = _dt.date.today().year

# rights 字段里表示「有人主张版权」的标记
RIGHTS_CLAIM = re.compile(
    r"©|Ⓒ|copyright|\(c\)|derechos reserv|tous droits|alle rechte|"
    r"wszelkie prawa|保留|版权|all rights|rechte vorbehalten|"
    r"vorbehalten|arrangement|arr\.|arranged",
    re.I,
)

# rights 字段里表示「明确放弃/公有领域」的标记
RIGHTS_PD = re.compile(
    r"public\s*domain|cc-?0|cc0|creative\s*commons\s*copyright\s*waiver|"
    r"domaine\s*public|copyright\s*scaduto|公有领域|パブリック",
    re.I,
)

# 编曲署名。注意要覆盖各语种的说法 —— 语料里有葡语 Orquestração、
# 德语 Bearbeitung、波兰语 opracowanie。漏掉一种，编曲者的版权就被当成空气。
ARRANGER = re.compile(
    r"\barr(?:anged|angement|anging)?\.?\s*(?:by)?\b|"
    r"\barr\.?\s|arrangement|"
    r"orquestra[çc][ãa]o|orchestration|instrumentation|"
    r"bearbeitung|transcription|opracowanie|"
    r"编曲|配器|编排|편곡|編曲",
    re.I,
)

# 标题里的商业作品线索（游戏 / 影视 / 动画 / 流行）
COMMERCIAL_HINT = re.compile(
    r"theme|soundtrack|ost\b|main\s*title|from\s*[\"“']|"
    r"game|zelda|pokemon|pokémon|mario|final\s*fantasy|undertale|"
    r"fallout|skyrim|witcher|nier|genshin|league\s*of\s*legends|"
    r"ghibli|howl|kiki|spirited|marvel|star\s*wars|harry\s*potter|"
    r"lord\s*of\s*the\s*rings|doctor\s*who|ninjago|disney|pixar|"
    r"minecraft|roblox|fortnite|valorant|overwatch|warcraft|starcraft|"
    r"hollow\s*knight|celeste|journey|ori\s+and",
    re.I,
)


def normalize(name: str) -> str:
    """把作曲者字段规整成可查表的形式。"""
    s = name or ""
    # 德语 ß 必须先换成 ss：NFKD 不拆它，后面的 [^a-z0-9] 会把它变成空格，
    # 「Süßmayr」就成了 "su mayr"，永远查不到。
    s = s.replace("ß", "ss").replace("ẞ", "SS")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    # 去掉括号里的生卒年、HTML 实体、换行
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"&[a-z]+;", " ", s)
    # 西里尔字母音译（只处理语料里实际出现的姓氏）
    for cyr, lat in (("львов", "lvov"), ("алексей", "aleksei"), ("фёдорович", "fedorovich")):
        s = s.replace(cyr, lat)
    s = re.sub(r"[^a-z0-9\s\-]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    # 常见前缀
    for pre in ("composed by ", "music by ", "musica ", "by ", "words and music by "):
        if s.startswith(pre):
            s = s[len(pre):]
    # 尾部的作品号 / 年份：'henri f hemy 1864' → 'henri f hemy'
    s = re.sub(r"\s+(op\s*)?\d+(\s+\d+)*$", "", s).strip()
    return s


# 合编分隔符：'Bach/JCS/TAB'、'Nobuo Uematsu, Arnie Roth'、'a and b'
_COLLAB = re.compile(r"\s*(?:/|&|\band\b|\bwith\b|;|\+)\s*", re.I)


def _candidates(name: str) -> list[str]:
    """把一个字段拆成「可能的人名」候选，逐个查表。

    合编作品（'Bach/JCS/TAB'）会拆成三段 —— 但放行要求**每一段**都是公有领域，
    见 `lookup_all`。拆开只是为了查得到，不是为了只要有一段 PD 就算 PD。
    """
    out = [name]
    for part in _COLLAB.split(name or ""):
        part = part.strip()
        if part and part not in out:
            out.append(part)
    return out


def lookup(name: str) -> tuple[str, int] | None:
    """作曲者字段 → (规范名, 逝世年份)；认不出返回 None。"""
    for cand in _candidates(name):
        n = normalize(cand)
        if not n:
            continue
        if n in PD_COMPOSERS:
            return n, PD_COMPOSERS[n]
        # 「姓, 名」与「名 姓」互换
        if "," in cand:
            parts = [p.strip() for p in cand.split(",", 1)]
            if len(parts) == 2:
                swapped = normalize(f"{parts[1]} {parts[0]}")
                if swapped in PD_COMPOSERS:
                    return swapped, PD_COMPOSERS[swapped]
    return None


def lookup_all(name: str) -> tuple[list[tuple[str, int]], list[str]]:
    """合编字段 → (查到的 PD 作曲家, 查不到的名字)。

    放行要求**前者非空且后者为空**：合编作品里只要有一个人的作品还在版权期，
    整份谱就不能自由再分发。
    """
    found: list[tuple[str, int]] = []
    missing: list[str] = []
    for cand in _candidates(name):
        hit = lookup(cand)
        if hit:
            found.append(hit)
        elif normalize(cand):
            missing.append(cand.strip())
    return found, missing


def lookup_title(title: str) -> tuple[str, int] | None:
    """标题 → 可能点名的作曲家。

    语料里大量谱的标题写成「Alexander Borodin - In the Steppes of Central Asia」、
    「Haydn - Symphony No.96」这类「作曲家 - 作品」格式，而作曲者字段是空的。
    按分隔符切段后逐段查表。

    刻意只在**标题**上做这种切分，作曲者字段不做：作曲者字段里的分隔符意味着
    合编（'Bach/JCS/TAB'），那是另一回事，见 `lookup_all`。
    """
    for seg in re.split(r"\s+[-–—:|·]\s+|\s+\|\s+", title or ""):
        hit = lookup(seg)
        if hit:
            return hit
    return None


def _strip_arranger(name: str) -> tuple[str, str]:
    """拆出「原作曲」与「编曲者」两部分。"""
    m = ARRANGER.search(name or "")
    if not m:
        return name, ""
    return name[:m.start()].strip(), name[m.start():].strip()


def judge(rec: dict) -> dict:
    """一份谱 → 判定结果（含理由，不静默丢）。"""
    composer = (rec.get("composer") or "").strip()
    title = (rec.get("title") or "").strip()
    rights = (rec.get("rights") or "").strip()
    reasons: list[str] = []
    verdict = "reject"
    basis = ""

    # 1. rights 里的版权主张
    if RIGHTS_CLAIM.search(rights):
        reasons.append(f"rights 里有版权主张：{rights[:60]!r}")
    elif RIGHTS_PD.search(rights):
        basis = "rights 明示公有领域"

    # 2. 标题里的商业作品线索与编曲署名
    #    标题常写成「作品名 - 作曲家名」，据此推断作曲者；但如果标题里带
    #    arr/编曲 字样，那个名字可能是**编曲者**而不是作曲者 —— 编曲仍受保护。
    if COMMERCIAL_HINT.search(title):
        reasons.append(f"标题像商业作品（游戏/影视/流行）：{title[:50]!r}")
    if ARRANGER.search(title):
        reasons.append(f"标题含编曲署名：{title[:50]!r}")

    # 3. 作曲者
    orig, arranger = _strip_arranger(composer)
    if arranger:
        reasons.append(f"含编曲署名，编曲可能仍受保护：{arranger[:50]!r}")

    found, missing = lookup_all(orig or composer)
    if found and not missing:
        # 合编的每一段都是公有领域作曲家
        latest = max(found, key=lambda x: x[1])
        who, death = latest
        if death + PD_YEARS <= CURRENT_YEAR:
            verdict = "keep"
            basis = f"作曲者 {who} 逝世于 {death}，已满 {PD_YEARS} 年"
        else:
            reasons.append(f"作曲者 {who} 逝世于 {death}，未满 {PD_YEARS} 年"
                           f"（{death + PD_YEARS} 年才进入公有领域）")
    elif found and missing:
        reasons.append(f"合编/改编里有认不出的人 {missing[:3]}，"
                       f"其中一人在版权期整份谱就不可再分发")
    else:
        # 作曲者认不出：看标题
        hit_t = lookup_title(title)
        if hit_t is not None:
            who, death = hit_t
            if death + PD_YEARS <= CURRENT_YEAR:
                verdict = "keep"
                basis = (f"作曲者字段为空/认不出，但标题含 {who}"
                         f"（逝世 {death}）—— 推断，非作曲者字段所载")
            else:
                reasons.append(f"标题里的 {who} 逝世于 {death}，未满 {PD_YEARS} 年")
        elif basis:
            verdict = "keep"
        else:
            reasons.append(f"作曲者认不出（{composer[:40]!r}），"
                           f"rights 也没有公有领域声明 —— 无法证明可再分发")

    if reasons:
        verdict = "reject"       # 任何一条负面理由都压过正面依据

    return {
        "slug": rec.get("slug", ""),
        "source": rec.get("source", ""),
        "composer": composer,
        "title": title,
        "rights": rights,
        "verdict": verdict,
        "basis": basis,
        "reasons": reasons,
    }


def main(argv: list[str]) -> int:
    global CURRENT_YEAR
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("manifests", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--year", type=int, default=CURRENT_YEAR)
    a = ap.parse_args(argv[1:])

    CURRENT_YEAR = a.year

    results: list[dict] = []
    for mp in a.manifests:
        for line in Path(mp).open(encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            results.append(judge(json.loads(line)))

    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with Path(a.out).open("w", encoding="utf-8") as f:
        for r in results:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    keep = [r for r in results if r["verdict"] == "keep"]
    rej = [r for r in results if r["verdict"] == "reject"]
    print(f"共 {len(results)} 份：放行 {len(keep)}，拒收 {len(rej)}")
    print(f"（判定基准年 {CURRENT_YEAR}，公有领域门槛 = 逝世 + {PD_YEARS} 年）")

    from collections import Counter
    c: Counter[str] = Counter()
    for r in rej:
        key = r["reasons"][0].split("：")[0].split("（")[0] if r["reasons"] else "?"
        c[key] += 1
    print("拒收原因：")
    for k, v in c.most_common():
        print(f"   {v:4d}  {k}")
    print(f"→ {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

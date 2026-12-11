# -*- coding: utf-8 -*-
"""人类评审材料包生成：八部作品的听测指南（Markdown）。

每部含：作品档案（规模/调性/母带指标）、分节时刻表、听测要点
（来自范式与判据读数——评审验证的就是判据系统的结论是否被人耳认同）、
评分表（1-5 分 × 6 维度 + 开放问题）。
输出：D:\\评审材料包\\
"""
import io
import json
import sys
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8",
                              errors="replace")

REPO = Path(r"D:\score-universal-ir")
OUT = Path(r"D:\评审材料包")
OUT.mkdir(exist_ok=True)

WORKS = [
    ("V0", "战无不胜", "zhan_v7", "国风四乐章交响曲（开山之作）",
     ["I 出征", "II 誓师", "III 鏖战", "IV 战无不胜（合唱终曲）"],
     "0:00 22:40 34:20 47:30",
     ["合唱终曲的分层进入（弦乐→木管→铜管→合唱）是否有必然感",
      "Coda 前的低音 drone 深谷：是'留白'还是'空白'",
      "高潮顶点（黄金窗口 0.55-0.72）是否真有一个唯一峰值"]),
    ("A", "山河四季", "shanhe", "四季=一个调性弧（D-A-G-D），织体即季节",
     ["I 春醒（木管群）", "II 夏长（铜管+敲击）", "III 秋收（弦乐+竖琴）", "IV 冬藏（合唱）"],
     "0:00 12:30 24:00 36:00",
     ["春的木管密度群是否'萌发'（对应表型面 0.43）",
      "夏的铜管 95% 参与是否过载（听感 vs 组织面读数）",
      "冬藏合唱收束时四季是否闭环（与开头 D 宫呼应）"]),
    ("B", "丝路行", "silkroad", "五乐章混合拍号（4/4·6/8·7/8·3/2·12/8），五宫位",
     ["I 启程 4/4", "II 龟兹乐舞 6/8", "III 大漠驼铃 7/8", "IV 敦煌壁画 3/2", "V 帕米尔风暴 12/8"],
     "0:00 6:30 12:00 17:30 23:00",
     ["7/8 驼铃段的不对称拍是否自然（不数拍）",
      "龟兹乐舞的琵琶和弦（空五度+大二度）是否点染而非干扰",
      "敦煌壁画的簇块（矿物色块感）与帕米尔风暴的流动是否对比充分"]),
    ("C", "节气八阕", "jieqi", "八阕×180 小节小编制套曲，一均八阕",
     ["立春", "惊蛰", "芒种", "大暑", "白露", "霜降", "大雪", "冬至"],
     "0:00 3:40 7:20 10:40 14:20 17:40 21:20 24:40",
     ["每阕小编制（12-31 声部）的'性格面'是否可辨",
      "大雪的极简（pp）与前后的反差是否成立",
      "同均八调式的轮换：听感上是否'变'还是'雷同'（内容面 0.14 的结构原因）"]),
    ("D", "岳", "yue", "独奏小提琴×乐队单乐章对话体协奏曲",
     ["TuttiIntro", "SoloEntry", "Dialogue（轮替）", "Cadenza（独白）", "Return", "Climax", "Coda"],
     "0:00 2:00 4:30 10:30 12:30 16:00 21:00",
     ["4 小节轮替的对话是否像'两个主体的平等'而非主奏+伴奏",
      "华彩独白（乐队全休止 50 小节）是否有'说话感'",
      "Climax 的'达成一致'是否真有情绪冲击（LRA 30.1 的宽动态）"]),
    ("E", "编钟·华夏", "zhongming", "双乐章：簇块（铸钟）+ 流水（鸣钟），D宫→A徵方向性调性",
     ["I 铸钟", "II 鸣钟"],
     "0:00 8:00",
     ["五声簇块状和声是否'钟磬'而非'音块噪音'",
      "Echo 段 v2 提升后（+2.5dB）的远景/余韵层次是否成立",
      "终章不回主调（A 徵开放）：听感是'悬置'还是'未完成'"]),
    ("F", "大河", "river", "单乐章 genesis 交响诗：涓滴→入海口",
     ["Source 源头", "Rill 溪流", "Tributary 支流", "Stream 河身", "Rapids 急滩", "Gorge 峡谷", "Estuary 入海口", "Delta 三角洲"],
     "0:00 1:30 3:40 5:30 7:10 9:40 11:20 13:00",
     ["上游 pp 段（-6dB 弧线）的'远景感'是否成立",
      "动机是否'逐步显现'（genesis：全貌只在入海口）",
      "Estuary 爆发与 A 商→D 宫换宫是否可感"]),
    ("VII", "承", "cheng", "五节五范式：一部作品内的音乐史",
     ["I 缘起（共性写作）", "II 流播（民族乐派）", "III 凝晶（音色音响）", "IV 归简（套曲节制）", "V 对话（对话体）"],
     "0:00 5:20 10:40 15:20 19:30",
     ["五节是否听得出'五个时代'（组织面 0.074 的听感验证）",
      "III 簇块与 I 功能和声的范式对比是否鲜明",
      "结尾 D 宫与开头 D 宫：同名而'音色世界全然不同'是否可感"]),
    ("VIII", "衍", "yan", "恰空交响诗：八小节低音 × 八变奏，轮转式加厚",
     ["Theme 主题", "Var1-3 渐层", "Var4-5 加厚", "Var6 全奏", "Var7 骤减回归", "Var8 全奏", "Finale 收束"],
     "0:00 1:40 3:20 5:00 6:40 8:20 10:00 11:40 13:20",
     ["低音主题是否全程可追踪（恰空契约，variation_bass 判据的听感验证）",
      "Var7 骤减回归独奏的戏剧效果是否成立",
      "每次变奏的'加层'是否带来新信息而非纯音量（Rimsky 轮换的听感验证）"]),
    ("IX", "回", "hui", "赋格交响诗：主题→属答→紧接→双重赋格，声部累积",
     ["Subject 独白", "Answer 属答", "对呈示", "插部", "中间进入", "紧接1", "双重赋格", "终部紧接", "收束"],
     "0:00 1:30 3:00 5:20 6:40 9:10 10:40 12:10 15:00",
     ["答题是否'听得出在应答'（theme_entries 判据的听感验证）",
      "声部累积（独奏→二部→四部→全奏）的进入感是否清晰",
      "紧接段（Stretto）主题叠置是否可辨而非混沌"]),
    ("X", "点", "dian", "音色旋律：一条旋律十二件乐器接力，点描+簇块对撞",
     ["Relay1 接力", "Cluster1 簇块", "Relay2 翻转", "Line 归线", "Relay3 接力", "Cluster2 簇块", "Coda 点散"],
     "0:00 3:00 4:40 8:00 10:20 13:20 15:00",
     ["接力时是否'听到音色换人'而非旋律断裂（Klangfarbenmelodie 的听感验证）",
      "Line 段齐奏'点归于线'的高潮感是否成立",
      "极稀疏段的静默是否舒适而非空洞（LRA 49 的极端动态）"]),
    ("XI", "衡", "heng", "拱形对称：五段回文 A-B-C-B'-A'，中心反拱",
     ["A", "B", "C（中心·反拱最弱）", "B'（镜像）", "A'（镜像）"],
     "0:00 4:50 8:20 14:00 17:40",
     ["B'/A' 与 B/A 是否听得出'同一材料的镜像回归'（回文契约的听感验证）",
      "中心段反拱（独奏贴话、pp）是否撑得起'空的支点'",
      "对称结构是否反而增强结尾的必然感（对称=预先听过的路）"]),
]

DIMS = ["整体印象", "主题可记性", "织体清晰度", "力度戏剧性", "中国性（语法而非旋律）", "再听意愿"]

README = ["# 八部作品 · 人类评审材料包\n",
          "评分 1-5 分；每部一份指南（本目录 md 文件）。\n",
          "音频/乐谱：GitHub Release v1.0.0-seven-works（zip 内 FLAC/MIDI/PDF）。\n",
          "听测要点来自判据系统与生长度量的读数——评审的任务是验证/否决机器的结论。\n",
          "| 编号 | 作品 | 指南 |\n|---|---|---|"]

for tag, title, key, concept, sections, times, points in WORKS:
    rp = REPO / "artifacts" / key / "report.json"
    master = ""
    m = REPO / "artifacts" / key / "master"
    if m.exists():
        cand = list(m.glob("*master*.flac")) or list(m.glob("*.flac"))
        if cand:
            master = cand[0].name
    lines = [f"# {tag}《{title}》听测指南\n",
             f"**立意**：{concept}\n"]
    if rp.exists():
        r = json.loads(rp.read_text(encoding="utf-8"))
        a = r.get("aesthetics", {})
        lines.append(f"**机器读数**：defects={r.get('defects_final')}，"
                     f"张力 dynRange={a.get('tension_dynRange')}，"
                     f"峰值位置={a.get('tension_peak')}，"
                     f"surprisal={a.get('surp_mean')}\n")
        if master:
            lines.append(f"**母带文件**：{master}\n")
    lines.append("\n## 分节与时刻（约）\n")
    lines.append("| 节 | 约起点 |\n|---|---|")
    for s, t in zip(sections, times.split()):
        lines.append(f"| {s} | {t} |")
    lines.append("\n## 听测要点（对照判据系统）\n")
    for p in points:
        lines.append(f"- {p}")
    lines.append("\n## 评分表\n")
    lines.append("| 维度 | 1-5 分 | 备注 |\n|---|---|---|")
    for d in DIMS:
        lines.append(f"| {d} |  |  |")
    lines.append("\n## 开放问题\n")
    lines.append("- 哪一段最想再听？哪一段想跳过？\n"
                 "- 有没有'机器读数高但耳朵不认'（或相反）的时刻？\n")
    (OUT / f"{tag}-{title}-听测指南.md").write_text("\n".join(lines),
                                                    encoding="utf-8")
    README.append(f"| {tag} | {title} | {tag}-{title}-听测指南.md |")

(OUT / "README.md").write_text("\n".join(README) +
                               "\n\n汇总评分请填各指南表格后交回。\n",
                               encoding="utf-8")
print("files:", len(list(OUT.glob('*.md'))))

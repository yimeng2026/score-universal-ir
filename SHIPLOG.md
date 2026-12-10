# 发布流水

每次 `tools/ship.py` 成功推送后自动追加，一条记录 = 一次可复现的交付。**最新在上。**

由脚本维护，手工改这里的文字会在下次推送时被追加而非覆盖，所以想长期保留的说明请写进 README 或 `docs/`。

条目按**日期与标题**在 `git log` 里定位，不记提交哈希 —— 哈希由内容算出，写进被提交的文件里只能得到「上一次的内容哈希」，用 amend 补写又会再改哈希，永远追不上。

---

## 2026-12-10 13:44 · v3.9.8：Capsule AI 产物复现胶囊（可验证/可重放/配方缺口如实报）
5 文件 · 873 项测试通过

- scoreir/capsule.py + tools/capsule.py：把生成命令+事实源+判据锚点(commit/rules/code 摘要)+产物哈希封成一个 zip；verify 逐文件 SHA-256 + 可选判据漂移；replay 换机器重跑生成器并比对 score.txt
- 诚实边界：配方不完整(LLM 无 drafts/无 argv/基线无副本)就明确返回不可重放，不拿近似生成冒充；工作区脏、Git Bash 路径被 MSYS 改写都显式告警
- 实测：v5 胶囊 30MB/5 文件(自动生成 480MB/4274 文件的错误已修：按扩展名而非目录名跳中间图片)；小产物的确定性重放 score.txt SHA-256 完全一致
- 回归 10 项：篡改/缺失/推断配方/LLM 缺草稿/基线内嵌/判据漂移/子进程绝对路径(踩到 cwd 与相对脚本路径双拼的鬼路径)
- docs/CAPSULE.md：定位、用法、诚实边界与实测记录；全量 873 项 + 335 子测试通过

- 成品 `examples/rendered_scores/baroque-ornaments/baroque-ornaments.pdf` — 1 页，52 KB，对象图自检通过
- 成品 `examples/rendered_scores/blues-12/blues-12.pdf` — 1 页，59 KB，对象图自检通过
- 成品 `examples/rendered_scores/cross-staff/cross-staff.pdf` — 1 页，60 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4-engraved/december-rain-v4-engraved.pdf` — 3 页，219 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过
- 成品 `examples/rendered_scores/etude-ostinato/etude-ostinato.pdf` — 1 页，58 KB，对象图自检通过
- 成品 `examples/rendered_scores/evening-star/evening-star.pdf` — 8 页，586 KB，对象图自检通过
- 成品 `examples/rendered_scores/glazed-night/glazed-night.pdf` — 2 页，156 KB，对象图自检通过
- 成品 `examples/rendered_scores/invention-c/invention-c.pdf` — 1 页，66 KB，对象图自检通过
- 成品 `examples/rendered_scores/night-voyage/night-voyage.pdf` — 3 页，242 KB，对象图自检通过
- 成品 `examples/rendered_scores/pedal-nocturne/pedal-nocturne.pdf` — 1 页，63 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v5/part-fl1.pdf` — 42 页，2501 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v5/part-sop.pdf` — 34 页，1090 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v5/part-timp.pdf` — 49 页，2447 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v6/part-fl1.pdf` — 32 页，2174 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v6/part-sop.pdf` — 25 页，857 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v6/part-timp.pdf` — 29 页，1074 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v7/part-fl1.pdf` — 32 页，2186 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v7/part-sop.pdf` — 25 页，847 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v7/part-vn1.pdf` — 32 页，2238 KB，对象图自检通过

## 2026-12-10 13:34 · v3.9.7 tension fix: dynamicRange 0.234->0.535 (+129%)
15 文件 · 872 项测试通过

- shape_tension_v7: 24-bar deep valley (low drone only) + 8-bar peak boost (octave displacement + C# chromatic) + staggered entrance
- audit still 0 defects, crowding max 10 (from 80), all 863 tests green
- 59/59 PDF verified, samples show valley(p110)/peak(p118) contrast

- 成品 `examples/rendered_scores/baroque-ornaments/baroque-ornaments.pdf` — 1 页，52 KB，对象图自检通过
- 成品 `examples/rendered_scores/blues-12/blues-12.pdf` — 1 页，59 KB，对象图自检通过
- 成品 `examples/rendered_scores/cross-staff/cross-staff.pdf` — 1 页，60 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4-engraved/december-rain-v4-engraved.pdf` — 3 页，219 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过
- 成品 `examples/rendered_scores/etude-ostinato/etude-ostinato.pdf` — 1 页，58 KB，对象图自检通过
- 成品 `examples/rendered_scores/evening-star/evening-star.pdf` — 8 页，586 KB，对象图自检通过
- 成品 `examples/rendered_scores/glazed-night/glazed-night.pdf` — 2 页，156 KB，对象图自检通过
- 成品 `examples/rendered_scores/invention-c/invention-c.pdf` — 1 页，66 KB，对象图自检通过
- 成品 `examples/rendered_scores/night-voyage/night-voyage.pdf` — 3 页，242 KB，对象图自检通过
- 成品 `examples/rendered_scores/pedal-nocturne/pedal-nocturne.pdf` — 1 页，63 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v5/part-fl1.pdf` — 42 页，2501 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v5/part-sop.pdf` — 34 页，1090 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v5/part-timp.pdf` — 49 页，2447 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v6/part-fl1.pdf` — 32 页，2174 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v6/part-sop.pdf` — 25 页，857 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v6/part-timp.pdf` — 29 页，1074 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v7/part-fl1.pdf` — 32 页，2186 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v7/part-sop.pdf` — 25 页，847 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v7/part-vn1.pdf` — 32 页，2238 KB，对象图自检通过

## 2026-12-10 11:13 · v6.1 速度意大利术语 + v5↔v6终曲材料逐段diff审计
7 文件 · 863 项测试通过

- 四乐章补标准速度术语(Allegro marziale/Andante cantabile/Presto feroce/Maestoso-Allegro con brio)入MusicXML与总谱页首，重渲染59/59校验通过
- MATERIAL-DIFF-v5-v6.md：实测证明终曲-359小节砍的是重复非发展，各段不同小节绝对量反升(Fugato铜管26->66/Fugue14->54)，五声契合恒1.00
- 据审计确定v7真实待办：按功能非均匀压缩/高潮前留白+分层进入/缩编总谱/真音频验证

- 成品 `examples/rendered_scores/baroque-ornaments/baroque-ornaments.pdf` — 1 页，52 KB，对象图自检通过
- 成品 `examples/rendered_scores/blues-12/blues-12.pdf` — 1 页，59 KB，对象图自检通过
- 成品 `examples/rendered_scores/cross-staff/cross-staff.pdf` — 1 页，60 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4-engraved/december-rain-v4-engraved.pdf` — 3 页，219 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过
- 成品 `examples/rendered_scores/etude-ostinato/etude-ostinato.pdf` — 1 页，58 KB，对象图自检通过
- 成品 `examples/rendered_scores/evening-star/evening-star.pdf` — 8 页，586 KB，对象图自检通过
- 成品 `examples/rendered_scores/glazed-night/glazed-night.pdf` — 2 页，156 KB，对象图自检通过
- 成品 `examples/rendered_scores/invention-c/invention-c.pdf` — 1 页，66 KB，对象图自检通过
- 成品 `examples/rendered_scores/night-voyage/night-voyage.pdf` — 3 页，242 KB，对象图自检通过
- 成品 `examples/rendered_scores/pedal-nocturne/pedal-nocturne.pdf` — 1 页，63 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v5/part-fl1.pdf` — 42 页，2501 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v5/part-sop.pdf` — 34 页，1090 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v5/part-timp.pdf` — 49 页，2447 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v6/part-fl1.pdf` — 32 页，2174 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v6/part-sop.pdf` — 25 页，857 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v6/part-timp.pdf` — 29 页，1074 KB，对象图自检通过

## 2026-12-10 10:53 · v3.9.6 进化环+多目标扫描留档（路线C收口）
4 文件 · 863 项测试通过

- 新增 scoreir/evolve.py：多目标联合奖励(结构+拥挤+张力+surprisal)+组相对全曲扫描
- consensus 增 use_broaden 开关，便于对照实验
- DESIGN-NOTES.md：可证伪A/B与多目标扫描的诚实实测(k无关/broaden不影响张力/拥挤80->0/张力回退=明亮调性权衡)

- 成品 `examples/rendered_scores/baroque-ornaments/baroque-ornaments.pdf` — 1 页，52 KB，对象图自检通过
- 成品 `examples/rendered_scores/blues-12/blues-12.pdf` — 1 页，59 KB，对象图自检通过
- 成品 `examples/rendered_scores/cross-staff/cross-staff.pdf` — 1 页，60 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4-engraved/december-rain-v4-engraved.pdf` — 3 页，219 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过
- 成品 `examples/rendered_scores/etude-ostinato/etude-ostinato.pdf` — 1 页，58 KB，对象图自检通过
- 成品 `examples/rendered_scores/evening-star/evening-star.pdf` — 8 页，586 KB，对象图自检通过
- 成品 `examples/rendered_scores/glazed-night/glazed-night.pdf` — 2 页，156 KB，对象图自检通过
- 成品 `examples/rendered_scores/invention-c/invention-c.pdf` — 1 页，66 KB，对象图自检通过
- 成品 `examples/rendered_scores/night-voyage/night-voyage.pdf` — 3 页，242 KB，对象图自检通过
- 成品 `examples/rendered_scores/pedal-nocturne/pedal-nocturne.pdf` — 1 页，63 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v5/part-fl1.pdf` — 42 页，2501 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v5/part-sop.pdf` — 34 页，1090 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v5/part-timp.pdf` — 49 页，2447 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v6/part-fl1.pdf` — 32 页，2166 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v6/part-sop.pdf` — 25 页，849 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v6/part-timp.pdf` — 29 页，1066 KB，对象图自检通过

## 2026-12-10 10:32 · v3.9.5 路线C引擎重构+国风《战无不胜》v6
19 文件 · 863 项测试通过

- 新增 verifier/adapters/router/consensus：独立判定器+风格适配器+步骤级难度路由+多视图共识(生成侧搜索)
- 可证伪A/B：纯多视图投票+0.3%(印证同源视图相关性)，verifier适应度驱动生成侧搜索+14.9%、0回退
- 导出层逐乐章换调号/拍号/速度：MusicXML 实测 fifths 2/1/3/2、beats 4/3/2、220处sound tempo
- v6 明亮国风D宫-G宫-A徴-D宫、终曲46%降到35%、武德颂词(首尾叠句)、全局审计0缺陷、55/55分谱渲染通过

- 成品 `examples/rendered_scores/baroque-ornaments/baroque-ornaments.pdf` — 1 页，52 KB，对象图自检通过
- 成品 `examples/rendered_scores/blues-12/blues-12.pdf` — 1 页，59 KB，对象图自检通过
- 成品 `examples/rendered_scores/cross-staff/cross-staff.pdf` — 1 页，60 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4-engraved/december-rain-v4-engraved.pdf` — 3 页，219 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过
- 成品 `examples/rendered_scores/etude-ostinato/etude-ostinato.pdf` — 1 页，58 KB，对象图自检通过
- 成品 `examples/rendered_scores/evening-star/evening-star.pdf` — 8 页，586 KB，对象图自检通过
- 成品 `examples/rendered_scores/glazed-night/glazed-night.pdf` — 2 页，156 KB，对象图自检通过
- 成品 `examples/rendered_scores/invention-c/invention-c.pdf` — 1 页，66 KB，对象图自检通过
- 成品 `examples/rendered_scores/night-voyage/night-voyage.pdf` — 3 页，242 KB，对象图自检通过
- 成品 `examples/rendered_scores/pedal-nocturne/pedal-nocturne.pdf` — 1 页，63 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v5/part-fl1.pdf` — 42 页，2501 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v5/part-sop.pdf` — 34 页，1090 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v5/part-timp.pdf` — 49 页，2447 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v6/part-fl1.pdf` — 32 页，2166 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v6/part-sop.pdf` — 25 页，849 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v6/part-timp.pdf` — 29 页，1066 KB，对象图自检通过

## 2026-12-09 22:37 · v3.9.4 交付入仓：战无不胜 v5 代表产物（总谱两页样张 + 女高音/长笛/定音鼓 A4 分谱 PDF，53/55 分谱已渲染完成）
6 文件 · 863 项测试通过

- examples/rendered_scores/zhan-v5：总谱 mv1 首页、mv4 高潮页样张（PNG）
- 分谱样张：sop（含歌词分配）、fl1、timp，各为多页矢量 A4 PDF
- 全量 55 分谱与总谱页图在本地 artifacts/zhan_v5 持续渲染，不入库（体积）

- 成品 `examples/rendered_scores/baroque-ornaments/baroque-ornaments.pdf` — 1 页，52 KB，对象图自检通过
- 成品 `examples/rendered_scores/blues-12/blues-12.pdf` — 1 页，59 KB，对象图自检通过
- 成品 `examples/rendered_scores/cross-staff/cross-staff.pdf` — 1 页，60 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4-engraved/december-rain-v4-engraved.pdf` — 3 页，219 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过
- 成品 `examples/rendered_scores/etude-ostinato/etude-ostinato.pdf` — 1 页，58 KB，对象图自检通过
- 成品 `examples/rendered_scores/evening-star/evening-star.pdf` — 8 页，586 KB，对象图自检通过
- 成品 `examples/rendered_scores/glazed-night/glazed-night.pdf` — 2 页，156 KB，对象图自检通过
- 成品 `examples/rendered_scores/invention-c/invention-c.pdf` — 1 页，66 KB，对象图自检通过
- 成品 `examples/rendered_scores/night-voyage/night-voyage.pdf` — 3 页，242 KB，对象图自检通过
- 成品 `examples/rendered_scores/pedal-nocturne/pedal-nocturne.pdf` — 1 页，63 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v5/part-fl1.pdf` — 42 页，2501 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v5/part-sop.pdf` — 34 页，1090 KB，对象图自检通过
- 成品 `examples/rendered_scores/zhan-v5/part-timp.pdf` — 49 页，2447 KB，对象图自检通过

## 2026-12-09 22:07 · v3.9.4：战无不胜 v5 重生成——采纳 v3.9.3 工具改进（Dev 段配器瘦身），0 缺陷，55 部全量 MusicXML
8 文件 · 863 项测试通过

- 合入 v3.9.3 改进：orchestration Dev 段 str_all→str_light、色彩递进（ww_all 0.55 入场、brass 0.80、mallet 提前收紧），pdfmerge/render/compose 同步更新
- test_svgs_to_pdfs_reuses 改为环境无关断言（True⇔磁盘存在非空 PDF；已有 p1.pdf 不被覆写），全量 863+308 通过
- compose 重生成 artifacts/zhan_v5：2000 小节/55 部/7573 作业，defects=0，43.7s，含总谱 MusicXML 44.7MB
- render_zhan 后台续渲染 A4 分谱（resume+workers4+verify），完成后出 parts-A4 包

- 成品 `examples/rendered_scores/baroque-ornaments/baroque-ornaments.pdf` — 1 页，52 KB，对象图自检通过
- 成品 `examples/rendered_scores/blues-12/blues-12.pdf` — 1 页，59 KB，对象图自检通过
- 成品 `examples/rendered_scores/cross-staff/cross-staff.pdf` — 1 页，60 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4-engraved/december-rain-v4-engraved.pdf` — 3 页，219 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过
- 成品 `examples/rendered_scores/etude-ostinato/etude-ostinato.pdf` — 1 页，58 KB，对象图自检通过
- 成品 `examples/rendered_scores/evening-star/evening-star.pdf` — 8 页，586 KB，对象图自检通过
- 成品 `examples/rendered_scores/glazed-night/glazed-night.pdf` — 2 页，156 KB，对象图自检通过
- 成品 `examples/rendered_scores/invention-c/invention-c.pdf` — 1 页，66 KB，对象图自检通过
- 成品 `examples/rendered_scores/night-voyage/night-voyage.pdf` — 3 页，242 KB，对象图自检通过
- 成品 `examples/rendered_scores/pedal-nocturne/pedal-nocturne.pdf` — 1 页，63 KB，对象图自检通过

## 2026-12-09 21:26 · v3.9.2：交接补 §11 展开部瘦身的采用流程（已实测，未启用）
2 文件 · 854 项测试通过

- §11 给出两行 diff、采用后各块声部数（19/26/31/43/50）、与现状的六项实测对照，以及四步采用流程
- 写明峰值位置与动态范围在这一改后不变（顶点在终曲尾声、低谷在第二乐章），避免把它误当成刷指标的开关
- 补断点续渲写法：判完成要「有 part-xx.pdf 且无 part-xx_p*.pdf」，只看存在会把半截分谱当完成
- §8 已知问题第 2 条改为指向 §11，标明本版保持现状

- 成品 `examples/rendered_scores/baroque-ornaments/baroque-ornaments.pdf` — 1 页，52 KB，对象图自检通过
- 成品 `examples/rendered_scores/blues-12/blues-12.pdf` — 1 页，59 KB，对象图自检通过
- 成品 `examples/rendered_scores/cross-staff/cross-staff.pdf` — 1 页，60 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4-engraved/december-rain-v4-engraved.pdf` — 3 页，219 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过
- 成品 `examples/rendered_scores/etude-ostinato/etude-ostinato.pdf` — 1 页，58 KB，对象图自检通过
- 成品 `examples/rendered_scores/evening-star/evening-star.pdf` — 8 页，586 KB，对象图自检通过
- 成品 `examples/rendered_scores/glazed-night/glazed-night.pdf` — 2 页，156 KB，对象图自检通过
- 成品 `examples/rendered_scores/invention-c/invention-c.pdf` — 1 页，66 KB，对象图自检通过
- 成品 `examples/rendered_scores/night-voyage/night-voyage.pdf` — 3 页，242 KB，对象图自检通过
- 成品 `examples/rendered_scores/pedal-nocturne/pedal-nocturne.pdf` — 1 页，63 KB，对象图自检通过

## 2026-12-09 20:40 · v3.9.1：张力密度项改为与编制规模无关，语料基线重标定
4 文件 · 854 项测试通过

- aesthetics.tension_arc：旧密度 min(1,事件数/16) 在 55 声部上 96.4% 的小节饱和，张力退化成只看平均音区；改为 fill(发声声部/全曲声部) 与 work(log 每声部音数, 8 音封顶) 各半
- 测试：新增编制无关性判据——同一段音乐从 2 声部加倍到 6 声部，张力不得漂移（旧口径会漂 0.087）
- 基线重标：同 seed/sample 重跑 measure_aesthetics → aesthetics-baseline-v2.json；peakPosition 中位 0.581→0.581、p90 0.875→0.947、dynamicRange 中位 0.168→0.136
- 实测结论：本曲 peakPosition 0.997（超 p90）、dynamicRange 0.333（超 p90）；五项由 5/5 变 3/5，超出项已定性为「展开部过满、峰值贴尾」而非度量噪声
- HANDOVER：改写已知问题 1/2 条，补「渲染无断点续渲，续渲用 --parts 差集」

- 成品 `examples/rendered_scores/baroque-ornaments/baroque-ornaments.pdf` — 1 页，52 KB，对象图自检通过
- 成品 `examples/rendered_scores/blues-12/blues-12.pdf` — 1 页，59 KB，对象图自检通过
- 成品 `examples/rendered_scores/cross-staff/cross-staff.pdf` — 1 页，60 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4-engraved/december-rain-v4-engraved.pdf` — 3 页，219 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过
- 成品 `examples/rendered_scores/etude-ostinato/etude-ostinato.pdf` — 1 页，58 KB，对象图自检通过
- 成品 `examples/rendered_scores/evening-star/evening-star.pdf` — 8 页，586 KB，对象图自检通过
- 成品 `examples/rendered_scores/glazed-night/glazed-night.pdf` — 2 页，156 KB，对象图自检通过
- 成品 `examples/rendered_scores/invention-c/invention-c.pdf` — 1 页，66 KB，对象图自检通过
- 成品 `examples/rendered_scores/night-voyage/night-voyage.pdf` — 3 页，242 KB，对象图自检通过
- 成品 `examples/rendered_scores/pedal-nocturne/pedal-nocturne.pdf` — 1 页，63 KB，对象图自检通过

## 2026-12-09 20:09 · v3.9.0：拆掉段落内的 8 小节循环，配器在段落内呼吸，总谱改 A2 开本
13 文件 · 853 项测试通过

- work_plan.harmony_for_section：句级模进(0,1,2,1)+句组级拱形模进(0,1,2,1,3,2,1,0)+句组对比进行+句末终止；实测不同小节 221→1400，最长连续重复 51→8
- orchestration：_RAMP 段内加厚、_ARCH 中段留白、色彩乐器按块轮换、_TIERS_MV 给慢板专属层级（誓师乐章必须是真的低谷）
- figure.pattern_for(texture=sparse)：慢板用长音/pedal，不再是震音墙；_band 给低八度移调乐器抬底，修掉低音大管 1639 个音的 clef_mismatch
- 总谱开本 A3-tall→A2：55 行谱表在 A3 上被压到 0.35 倍、谱号互相咬字；_fit 现在设 MIN_GAP_SCALE=0.55，并对单系统页面放大行距撑满页高
- dynamics_for：Coda 分三级 f/ff/fff，全曲唯一的 fff 落在尾声；尾声发卡线改 cresc
- tests：修 MergeTest 用例串扰（merge_svgs 会删同名 .pdf）、修 _fit 断言口径；859 项通过
- HANDOVER.md：按症状查 bug 的手册、判据地图、已知问题与下一步

- 成品 `examples/rendered_scores/baroque-ornaments/baroque-ornaments.pdf` — 1 页，52 KB，对象图自检通过
- 成品 `examples/rendered_scores/blues-12/blues-12.pdf` — 1 页，59 KB，对象图自检通过
- 成品 `examples/rendered_scores/cross-staff/cross-staff.pdf` — 1 页，60 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4-engraved/december-rain-v4-engraved.pdf` — 3 页，219 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过
- 成品 `examples/rendered_scores/etude-ostinato/etude-ostinato.pdf` — 1 页，58 KB，对象图自检通过
- 成品 `examples/rendered_scores/evening-star/evening-star.pdf` — 8 页，586 KB，对象图自检通过
- 成品 `examples/rendered_scores/glazed-night/glazed-night.pdf` — 2 页，156 KB，对象图自检通过
- 成品 `examples/rendered_scores/invention-c/invention-c.pdf` — 1 页，66 KB，对象图自检通过
- 成品 `examples/rendered_scores/night-voyage/night-voyage.pdf` — 3 页，242 KB，对象图自检通过
- 成品 `examples/rendered_scores/pedal-nocturne/pedal-nocturne.pdf` — 1 页，63 KB，对象图自检通过

## 2026-12-08 22:24 · v3.2.0：跨谱表记谱 + 踏板与装饰音判定规则文档
52 文件 · 513 项测试通过

- scoreir/crossstaff.py：声部→谱表与加线数公式只有一份，渲染与审计共用（三处各写一套就会出现「字面认 A、渲染认 B、判据认 C」）
- staff=treble|bass 显式跨谱表：加线基准、符干方向（指回本行）、符杠分组（不跨 78px 间隙）、弧线朝向四处同改，漏一处谱面不报错但读不懂
- 判据 4 条：staff_invalid / crossstaff_redundant / crossstaff_excess（跨过去要更多加线）+ 几何 crossstaff_ledger_missing；data-cross 让几何层认得出跨谱表符头
- 《交错》16 小节：常规 / 左手升进高音谱表 / 双手交叉三种情形，兼带踏板与装饰音，三层零缺陷；写谱脚本内置「越跨越远」自检
- docs/PEDAL_ORNAMENT_RULES.md：踏板与装饰音 12 条判据全文 + 配对状态机 + 五条原则 + 已知边界
- 顺带重渲 night-voyage / evening-star / glazed-night：三份 SVGS 的 metadata sha 与 .ped 样式早已过期，几何未变
- 测试 495 → 513；语料 57 份 / 267 样本 / 685 token / 57 IR

- 成品 `examples/rendered_scores/baroque-ornaments/baroque-ornaments.pdf` — 1 页，52 KB，对象图自检通过
- 成品 `examples/rendered_scores/blues-12/blues-12.pdf` — 1 页，59 KB，对象图自检通过
- 成品 `examples/rendered_scores/cross-staff/cross-staff.pdf` — 1 页，60 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4-engraved/december-rain-v4-engraved.pdf` — 3 页，219 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过
- 成品 `examples/rendered_scores/etude-ostinato/etude-ostinato.pdf` — 1 页，58 KB，对象图自检通过
- 成品 `examples/rendered_scores/evening-star/evening-star.pdf` — 8 页，586 KB，对象图自检通过
- 成品 `examples/rendered_scores/glazed-night/glazed-night.pdf` — 2 页，156 KB，对象图自检通过
- 成品 `examples/rendered_scores/invention-c/invention-c.pdf` — 1 页，66 KB，对象图自检通过
- 成品 `examples/rendered_scores/night-voyage/night-voyage.pdf` — 3 页，242 KB，对象图自检通过
- 成品 `examples/rendered_scores/pedal-nocturne/pedal-nocturne.pdf` — 1 页，63 KB，对象图自检通过

## 2026-12-08 21:59 · v3.1.0：踏板与装饰音 —— 不占拍的记号也要跨层一致、也要有判定器
37 文件 · 495 项测试通过

- 新增 scoreir/pedal_ornament.py：一份字面契约三层共用。ped=down/up/change（change 是同点抬+踩的半踏板换）；orn=grace:P5 / app:P5 / trill / mordent / mordent-lower / turn / arpeggio。全部挂在已有事件行上，不新增行类型、不占拍，engine 往返逐字不变。
- 踏板是整曲一条时间线，不分声部：右手踩、左手抬是同一个踏板，分声部配对会报两条假缺陷。渲染画标准 Ped. ───── * 于低音谱表下方，跨系统时上一行只画横线、下一行左端接着画；星号留在断口右侧不与直角叠成一团。倚音是主音左侧带斜线的小符头，tr/波音/回音画在符头上方。
- 新增判据 12 条，逐条有能触发它的样本：语义 7 条（踏板配对/悬空/重复/非法动作 + 装饰音未知/挂休止/倚音同名）、几何 3 条（踏板进谱表/掉出版面/装饰音压符头）、结构 2 条（踏板按乐句换不跨段、装饰音种类符合体裁）。所有新墨迹打 data-role：踏板线形状上是长横线，Q 波浪线形状上是圆滑线，按形状猜会把两者数错。
- 挖出一个真洞：谱表线是零高度 line，用要求正面积的矩形相交判「踏板穿过谱表」永远返回 None —— 判据一次都没判过。改为判踏板墨迹的纵向范围是否跨过这根谱线的 y。
- 「用了就得对，没用不扣分」：四部旧作品一个踏板记号都没有，新判据静默跳过。新增 romantic-miniature（必须写踏板、允许琶音）与 baroque-miniature（禁止踏板、限种类、至少两种）两个档位；两首 16 小节示例篇幅/编制/蓝图全同，只有风格与判据集不同，各自声明全零缺陷，互换档位各报一条硬缺陷。顺带修掉推断缺陷：两小节探针曾因『篇幅+rh,lh』凑够分数被判成十二小节布鲁斯，现在 <4 小节一律退回 generic。
- PDF 锁不再阻塞交付：december-rain-v4.pdf 被 WPS PDF 阅读器独占，重命名与覆盖都失败。改用 december-rain-v4-engraved/ 新路径重渲染三页 PDF+PNG+SVG，三件套一致，交付不再等用户关程序。
- README 新增 C⁷ 章；MANIFEST 3.1.0（21 子系统 / 12 部作品）。测试 472→495；语料 54→56 份 / 263 样本 / 679 token。

- 成品 `examples/rendered_scores/baroque-ornaments/baroque-ornaments.pdf` — 1 页，52 KB，对象图自检通过
- 成品 `examples/rendered_scores/blues-12/blues-12.pdf` — 1 页，59 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4-engraved/december-rain-v4-engraved.pdf` — 3 页，219 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过
- 成品 `examples/rendered_scores/etude-ostinato/etude-ostinato.pdf` — 1 页，58 KB，对象图自检通过
- 成品 `examples/rendered_scores/evening-star/evening-star.pdf` — 8 页，586 KB，对象图自检通过
- 成品 `examples/rendered_scores/glazed-night/glazed-night.pdf` — 2 页，156 KB，对象图自检通过
- 成品 `examples/rendered_scores/invention-c/invention-c.pdf` — 1 页，66 KB，对象图自检通过
- 成品 `examples/rendered_scores/night-voyage/night-voyage.pdf` — 3 页，242 KB，对象图自检通过
- 成品 `examples/rendered_scores/pedal-nocturne/pedal-nocturne.pdf` — 1 页，63 KB，对象图自检通过

## 2026-12-08 21:19 · v3.0.0：曲类档位与结构审计 —— 不同篇幅 / 内容 / 风格 / 种类各有一套结构与尺子
35 文件 · 472 项测试通过

- 新增 scoreir/forms.py：四维词表（篇幅/内容/风格/种类）+ 12 个曲类档位。每档自带可缩放段落蓝图（最大余数法摊到任意总长）、篇幅区间与编制，以及**默认全关**的 16 条结构判据 —— 不写 checks 就不会被夜曲的旧尺子偷偷量。蓝图对《长庚》212 小节、《夜航》92 小节逐段精确还原，旧谱一个字都不用改。
- 新增 scoreir/structure.py：在语义（读文本）与几何（读像素）之外补上结构层，按 FormSpec 编排 audit_sem/motifs 与 10 条新判据（蓝图、单顶点、调性弧共同音数、主题进入、变奏低音、和声方格、音型贯穿、歌词句读、音域、终止式）。16 条逐条配了能触发它的样本。
- 推断不是审判：未声明 # form-spec 的谱面只跑通用判据，体裁阈值降为 advisory（不扣分），也不核对蓝图；否则 50 小节早期小品被推断成「中型夜曲」后会立刻被 92 小节那首的覆盖率阈值判成缺陷。豁免必须显式且只豁免指定 code：blues-12 关闭 cross_relation，谱面里真的写出 8 处蓝调 ♭3/♮3 同响。
- 三首可运行证明（compositions/three_forms.py）：二部创意曲 24 小节（主题/答题/密接，无单顶点）、十二小节布鲁斯（和声方格）、固定音型练习曲 16 小节（动机覆盖率必须关）。四维组合与启用判据集两两不同；把 nocturne-medium 硬套回去，三首全部报错。各 1 页 A4 PDF，结构/语义/几何全零缺陷。
- 顺带修掉三个真 bug：① d=1 整全音符在 audit_sem 被解析成 dur=0（所有「同时发声」判据在柱式和弦上集体空转）、在 render_piano 被当成 1 拍（分数写法是 ×4，每小节只画一拍）；现在字面/语义/渲染三层同一套换算，语料 5 份谱受影响。② tonal_arc 原判「交集非空」，但两个七声音阶 7+7>12 必有交集，判据永远报零；改为数共同音个数（C→G 有 6、C→F# 只有 2）。③ variation_bass 拿绝对小节号 join 两段低音，全部落空报假缺陷；改按段内相对位置比。
- CLI 新增 forms / structure；README 新增 C⁶ 章；MANIFEST 3.0.0（20 子系统 / 10 部作品）。测试 417→472；语料 51→54 份 / 255 样本 / 661 token。

- 成品 `examples/rendered_scores/blues-12/blues-12.pdf` — 1 页，59 KB，对象图自检通过
- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过
- 成品 `examples/rendered_scores/etude-ostinato/etude-ostinato.pdf` — 1 页，58 KB，对象图自检通过
- 成品 `examples/rendered_scores/evening-star/evening-star.pdf` — 8 页，586 KB，对象图自检通过
- 成品 `examples/rendered_scores/glazed-night/glazed-night.pdf` — 2 页，156 KB，对象图自检通过
- 成品 `examples/rendered_scores/invention-c/invention-c.pdf` — 1 页，66 KB，对象图自检通过
- 成品 `examples/rendered_scores/night-voyage/night-voyage.pdf` — 3 页，242 KB，对象图自检通过

## 2026-12-08 20:22 · v2.9.0：《长庚》212 小节；交叉关系判据；字形锚点与字号按字形实测
107 文件 · 417 项测试通过

- 新曲《长庚》：升 f 小调 212 小节 / 十六段 / 八页 A4 / 1627 个音符。调性弧 f#→A→D→C#属持续→f#→F#，五次转调全走共同音；最高音 D6 只在 139–140 小节出现（66%）。
- 语义审计新增 cross_relation：同一时刻两声部把同一音名写成不同升降号。首战在《长庚》查出 28 处、在《夜航》查出 4 处，均归零。
- 动机判据先判节奏再判方向：倒影 194→80、碎片 116→229。倒影是旋律变形、保留原型节奏，先判方向会把上行八分音符记成倒影。
- 曲式解析器认数字段名（D1(24)）。原先整段被跳过，后段全部错位 42 小节，报出五条不存在的 phrase_missing。
- 字形锚点分开算：♯/♮ 视觉中心在基线上方 6.4px、♭ 的圆腹在 3.2px，共用一个 +5 必然一头偏；字号按谱间定（18→26px，墨迹 1.50 个谱间）。
- 弧线钳位改为按小节号横坐标反解 y(t)：原先钳弧顶、审计量字处弧高，两个数说的不是一件事。
- 测试 381→417；语料 50→51 份、243 条样本；《长庚》IR 入 corpus/ir。

- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过
- 成品 `examples/rendered_scores/evening-star/evening-star.pdf` — 8 页，586 KB，对象图自检通过
- 成品 `examples/rendered_scores/glazed-night/glazed-night.pdf` — 2 页，156 KB，对象图自检通过
- 成品 `examples/rendered_scores/night-voyage/night-voyage.pdf` — 3 页，242 KB，对象图自检通过

## 2026-12-08 18:06 · 修复白名单的 lstrip 陷阱：.gitignore 一直没能进仓库
3 文件 · 381 项测试通过

- allowed() 用 lstrip("./") 去前缀，而 lstrip 剥的是字符集 —— ".gitignore" 被剥成 "gitignore"，与白名单里的名字对不上，于是这个文件每次交付都被静默跳过
- 而它恰好是挡 .env / keys.json 的那一道：一个判据剥错了对象，最该进仓库的文件反而永远进不去

- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过
- 成品 `examples/rendered_scores/glazed-night/glazed-night.pdf` — 2 页，156 KB，对象图自检通过
- 成品 `examples/rendered_scores/night-voyage/night-voyage.pdf` — 3 页，241 KB，对象图自检通过

## 2026-12-08 18:04 · v2.8.0：《夜航》92 小节 + 动机统计：把「连贯」变成可数的数字
81 文件 · 381 项测试通过

- 新曲《夜航》f 小调夜曲，92 小节 / 725 事件 / 三页 A4，调性弧 f→Ab→Db→c→f→F（皮卡第三度收束），F6 顶点落在第 61 小节（66%）
- 新增 scoreir/motifs.py 与 cli motifs：原型 / 模进 / 碎片 / 倒影四形态分开数，覆盖率以小节为分母；三部作品对比 94% / 86% / 75%
- 渲染器四处修正（全是审计量出来的）：弧线按抛物线解出越过中间高音所需拱高、小节号逐小节让位、左手柱式顶音压到 E4、两声部每行最多四小节
- 审计器修归属 bug：±220px 窗口跨系统收音符，导致 ledger_excess 把别人的低音算成本系统的（一个音挂 18 根加线），八条误报随归属修正一起消失
- 测试 342 → 381；语料 50 份 / 237 样本 / 623 token
- 遗留：december-rain-v4.pdf 仍被占用进程锁定，无法替换；其 PNG/SVG 已回滚到与旧 PDF 同一版，三者保持一致

- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过
- 成品 `examples/rendered_scores/glazed-night/glazed-night.pdf` — 2 页，156 KB，对象图自检通过
- 成品 `examples/rendered_scores/night-voyage/night-voyage.pdf` — 3 页，241 KB，对象图自检通过

## 2026-12-08 17:32 · 语义审计 + 新曲《琉璃夜》：判意思，不判像素
30 文件 · 342 项测试通过

- scoreir/audit_sem.py 补上语义判定器：连音线中间隔着休止、圆滑线跨过换气点、渐强推到底没有落点 —— 这些错都能渲染出完全合法的 SVG，几何审计给零分，提模型来改也验不了。十一条判据，读谱面文本而不是渲染结果
- 它一上来就在已交付的谱子里查出三处真缺陷：第四稿把圆滑线跨在两小节全休止上、把「渐弱」写成从 p 收到 mp（越收越响）；第三稿的发卡线推到末端没有落点。三处都已修，test_audit_sem 现在盯着整个交付语料必须零缺陷
- 判据自检成对存在：FIXTURES（能触发）与 NEAR_MISSES（不该触发）。只会报警的判据不可信 —— 它可能对一切都报警，用「记得修」掩盖「根本没判对」
- 两条结构性修正：换气点按「音乐」判而不是按声部判（钢琴谱呼吸标在旋律行，左手跟着换气，逐声部要求会把整首伴奏判成错）；小节计数每个声部各算各的（全局计数会让第二声部小节号整体偏移，所有按小节判的判据全错且看不出来）
- 新曲《琉璃夜》c 小调夜曲 50 小节两页：左手分解音型、右手弱起加回音、发展段 bVI-bII-bIII 离调，最高音 Eb6 在第 28 小节（56%）落在黄金分割窗口。语义与几何两个审计都是 0 硬缺陷 0 警告
- 新曲逼出三个渲染器修正，全部由审计量出而非肉眼看出：圆滑线不再「挂符干另一侧」（大谱表上高音谱表下方就是低音谱表，会扎进左手和弦，一次交付三处 arc_runs_into_notehead 全是这个原因）；弧高随音程差放宽（八度跳进原来被画成斜直线）；旋律高过字位时小节号让位（缺一个字无损，压住符头是硬缺陷）
- 测试 319→342（+10 语义判据、+13 新曲）；MANIFEST 2.7.0 新增 C_semantic_audit 与作品登记；语料 49 份 / 598 token；CLI 加 sem

- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过
- 成品 `examples/rendered_scores/glazed-night/glazed-night.pdf` — 2 页，156 KB，对象图自检通过

## 2026-12-08 17:10 · 密钥通了：21 把里 13 把可用，enhanced 端到端跑通
6 文件 · 319 项测试通过

- 你给的文本比截图可信：我之前从图里读的 key2、key4 各读错 1 处和 3 处字符（l/I、0/O 混淆），所以那两把的 401 是我的转录错误，不是 key 坏了。这也说明「截图 OCR 出的凭据」不能当凭据用
- 21 把逐把体检：13–15 把可用，6 把 401 确属已吊销/无效，1 把连接超时；网关模型列表 285 个（gpt-5.5 / claude-opus-5 / kimi-k3 / deepseek-v4 系）
- enhanced 端到端跑通：gpt-5.5 两次提案平均 6.2s，把 ARC_CLEAR 3→4.5，警告 7→0（两轮均被采纳），第三轮想把 5.5 被「变差了」拒并回滚 —— 判定器仍然只有 audit 一处，模型只提案
- 修掉一个罚错对象的 bug：推理模型把预算全花在思考上时 HTTP 200 + finish_reason=length + 空正文，第一版归进「空回复」并按失败罚 key，一次体检把 15 把健康 key 里的 4 把判成坏的。现在截断不罚 key、直接报「提高 max_tokens」；体检把这种算可用；propose 默认预算 600→2000 并加 --max-tokens
- 测试 317→319（+2：截断不许判死 key、探活把截断算可用）；MANIFEST 2.6.2

- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过

## 2026-12-08 16:59 · 异构密钥池：端点跟着 key 走，并加逐把体检
6 文件 · 317 项测试通过

- 你给的六张截图实际是同一个文件（md5 相同），画面里只有 4 把 key，且是同一个网关。四把全部 401 Invalid token，所以「六张图都是 API」这条没法落地成更多可用的 key —— 但顺着它查出了一个真问题：我原来的客户端只有一个全局 baseUrl
- scoreir/llm.py 改成 Entry(key, baseUrl, model, name)，KeyPool 与 Client 都按 key 取端点与模型；配置支持 providers（一站一组 key）/ entries（逐 key 指定）/ 老的 apiKeys 三种写法。理由：手上有多个 API 时，用全局端点去问所有 key，别家的 key 会被发到这一家，回来的是 401 Invalid token —— 这个错和真的鉴权失败长得一模一样，最难查
- 新增 CLI llm-check：逐把体检，串行、每把只试一次。网关对「多次无效 token」是累加惩罚的，并发探活等于自杀。判定分档：密钥无效 / 地址不对(404，通常是漏了 /v1) / 不是 API(200 但回 HTML) / 被限流 / 连不上
- 实测：4 把 relayrouter key 0/4 可用（3 把 401、1 把 429），地址 https://api.relayrouter.app/v1 无误，裸域返回的是网页。enhanced 端到端仍不通，需重新签发 key；降级路径与体检本身可用
- 测试 310→317（+7 异构端点：各走各的端点、全局模型只作兜底、显式模型优先、死 key 不拖累其余、providers 展开、体检不漏明文、连不上也能给原因）；MANIFEST 2.6.1

- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过

## 2026-12-08 16:54 · 补测：提案方崩溃时循环必须中止而不是跟着崩
4 文件 · 310 项测试通过

- 网关 502 / 超时 / 密钥全失效都会让 proposer 抛异常。一次抖动不该作废整轮搜索，但连续抖动必须停 —— 否则进程和调用预算一起烧掉。run() 已实现该分支，此前没有测试盯着，补上
- 测试 309→310

- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过

## 2026-12-08 16:52 · 两档方案：普通用户零依赖离线，改造后用户接模型，共用同一判定器
11 文件 · 309 项测试通过

- scoreir/profiles.py 把「同一个项目两种人用」写成两份可查的契约（谁用/依赖/可复现性/提案来源/闸门/成本），而不是散在 if 里的开关；CLI 加 profile 子命令并排打印。核心不变式：两档共用 audit 与测试，增量能力可叠加、判据不能分叉
- enhanced 找不到密钥时明确降级为 plain 并打印原因 —— 静默降级最坏：用户以为模型在提方案，日志以为一切正常，实际跑的是占位器
- scoreir/llm.py 取自参考仓库 bloombloomgarden 的 provider-pool.ts 架构（借架构不借代码）：401 永久拉黑、429/5xx 指数退避、按在途数择 key、模型级省略 temperature、空回复按失败计、content 兼容字符串/分段/null；快照与 repr 只出掩码，密钥只从仓库外读（~/.scoreir/keys.json 或环境变量），.gitignore 挡住 .env/keys.json/*.key.json
- scoreir/workers.py 把骨架的 --worker 插槽接到模型上：块间不共享上下文，所以 worker 只需读任务返回乐谱文本；判定仍只在 assemble 一处
- 实测：四把密钥在该网关均返回 Invalid token，随后网关对来源 IP 施加 120s 惩罚，enhanced 端到端暂不可用；降级路径已按此实现并有测试覆盖（无密钥 → plain + 原因）
- 测试 281→309（+15 密钥池、+7 方案契约、+6 worker）；MANIFEST 2.6.0 新增 C_llm_pool / E_profiles

- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过

## 2026-12-08 16:36 · 提案层：让模型提，不让模型判
8 文件 · 281 项测试通过

- scoreir/propose.py 把「模型设计→自我评价→循环」拆成提案 / 判决 / 记忆三个互不信任的角色：提案是模型（它读得懂乐句），判决是 audit（只判几何，判定器必须与提案方分离），记忆是 JSONL 台账（上一条对话会滚走，台账不会，重启后判重仍生效）
- 每份提案强制带 expected：预言这次改动会让哪个指标、朝哪个方向、变多少，跑完比对预言与实测。预言连续落空的提案方，其理由不可采信 —— 这是把「自我评价」变成可测量值的唯一办法。预言「零变化」不计入命中率，否则自评能靠废话刷到 100%
- 四道闸门：结构闸（越出刻谱惯例区间直接拒，连渲染都不做）、贴边闸（值贴边界 2% 内即拒 —— 贴边不是找到最优，是说明最优在区间外）、重复闸（同一状态不重试，这是「混乱」的具体形态）、边际闸（改善低于 0.8px 即拒，看不见的改善等于没改善）
- 拱高在提案层只作地板不作目标（30px）：loop.py 的候选是手挑网格所以能当字典序第三项，模型不一样，给它连续可优化方向它会把 ARC_BULGE_MAX 推满，换来一堆肉眼分辨不出的「改进」。提案层的损失是约束满足，不是分数最大化
- 补上五个从没被验证过的检测器：system_overlap / system_tight 各扩 ±90px 取墨，窗口重叠时同一墨迹会跟自己比间距、恒为负，导致 tight 永远报不出来而 overlap 一有音落进中缝就误报 —— 改按中位线切分归属；另修 page_bottom_empty 场景下 audit() 对无音符页面抛 ValueError
- 测试 260→281（+4 判据自检、+17 提案层）；MANIFEST 2.5.1 新增 C_proposal_loop；CLI 加 propose

- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过

## 2026-12-08 16:23 · 修正交付脚本：流水不再记录提交哈希
4 文件 · 260 项测试通过

- 原实现是「先提交 → 写流水 → amend」，而 amend 会改哈希，写进 SHIPLOG.md 的永远是 amend 之前那个值（实测记成 138cca2，真实提交是 d1b3998）
- 改成提交前写流水、一次提交到底；条目只记日期标题、文件数、测试数、成品页数，凭标题在 git log 里定位
- 顺带修掉成品门禁的类型错配：deliverables 里含 PNG/SVG，第一版把它们也丢进 PDF 解析器，导致每次交付都被自己的门禁拦住

- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过

## 2026-12-08 16:15 · 审计器 + 参数搜索：查掉小节号被圆滑线切开的三处真缺陷
16 文件 · 260 项测试通过

- scoreir/audit.py 直接读交付的 SVG，把墨迹分成符头 / 弧线 / 小节号 / 谱表 / 加线 / 符干，数六类几何缺陷；弧线一律用取样点判定，用外框会把跨三小节的长弧误报成碰撞
- 查出并修掉第四稿三处真实缺陷：第 20、32、61 小节的圆滑线把小节号切成两半，而这份产物已经推到仓库。修法两处同时改 —— 小节号让到谱表上方 56px（BARNUM_DY），画弧时再对弧顶做一道上限钳位（ARC_CLEAR），只改一个会重新撞上
- scoreir/loop.py 以审计缺陷为损失做坐标下降：字典序比较（硬缺陷 → 警告 → 拱高均值），同分回滚，页数变化与渲染异常直接作废，搜完跑 260 项测试不绿则全部回滚
- 实测 62 组常数 3 秒评估完，硬缺陷 3→0，拱高均值 30.57→34.75px（拱高是反对票，防止搜索把弧线压成直线）；常数已最优时输出「没有找到严格更好的组合，不动」
- 三页成品按新常数重渲染替换，PDF 对象图自检通过；测试 233→260（+17 审计、+10 搜索）；MANIFEST 升 2.5.0，新增 C_product_audit / C_param_tuning

- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过

## 2026-12-08 15:58 · 交付脚本：成果过门禁后自动推送到 GitHub
4 文件 · 233 项测试通过

- tools/ship.py 用白名单判定「该推什么」：源码与语料、examples/ 下的成品进历史，artifacts/ 与 build/ 一律拒绝；人挑文件一定会漏，也一定会手滑把中间图塞进去，而 git 历史里的二进制删不干净
- 三道门禁：233 项测试必须 OK；所有已入库 PDF 过 pdfmerge.verify() 对象图自检（查存量而不只查本次改动，因为渲染器改坏时旧 PDF 不会自己变红）；单文件 5 MB 警告、45 MB 拒绝
- 推送前自动在 SHIPLOG.md 顶部追加流水（日期标题 / 测试数 / 成品页数 / 要点），并回填了 329db8f、e1f0710、641bbe7 三条历史
- MANIFEST 升 2.4.2，delivery.gates 把三道门禁写成契约；README 补「交付：一条命令推完」一节

- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过

## 2026-12-08 15:35 · 骨架-填充改成并行；《十二月的雨》扩成 77 小节、三页 A4
79 文件 · 233 项测试通过

- `scoreir/skeleton.py`：块之间不共享上下文，所以线程池并行；结果按 `task.index` 回收而不是按完成先后，否则拼出来的段序会随完成顺序抖动
- 逐块兜底：一个块抛异常只记进 `FillResult.error`，其余块照跑完，失败块由 `assemble` 显式报出，不会被当成空块静默拼进去
- 实测 6 块 × 80 ms：串行 484 ms → 4 路 164 ms（2.95×）
- 第四稿从 36 小节扩到 77 小节，曲式 `Intro-A-A'-B-C-A''-A'''-Coda`；最高音 D6 落在第 45 小节（58%），落在黄金分割窗口
- 左手织体抽成六种（quiet / arp / waltz / wide / drive / octave），`wide`/`octave` 只往**高**八度叠，避免低音把加线拖到谱表外三四条
- 21 个系统按 7/7/7 均衡分页，贪心会给 9+9+3 留半张白纸
- 成品 `examples/rendered_scores/december-rain-v4/december-rain-v4.pdf` — 3 页，218 KB，对象图自检通过

## 2026-12-08 15:09 · 圆滑线方向与高度：放在符干另一侧，内侧加一道不许越过谱表的限制
3 文件 · 233 项测试通过

- `_arc_xy` 接受 `ya`/`yb` 两端各自贴音符：原来两端等高，句尾那端会飘在音上方 20+ px
- 内侧 y 夹在 `staff_bot+10-bulge` 与 `staff_top-10+bulge` 之间；音符本身在谱表外时不夹，否则弧会被压成一字形
- 跨系统时进度按**所有段总长**归一：原来只把首尾两段算进总长，中间整行当 0，算出 1.11 / 2.56 这种进度
- 发卡线 `span=15`，每段强制 ≥6 px 锥度，下限 0.6 —— 下限 1.0 时看起来像两条平行线而不是渐强

## 2026-12-08 15:04 · v2.4：版面内核、表情层、宏指令与骨架-填充
99 文件 · 233 项测试通过

- 版面不再按固定 4 小节切：`spacing.plan_systems` 按弹性权重装填，疏密不同的小节获得不同行宽
- 弹性间距用 `log2` 增长而非线性：全音符宽度约为十六分音符的 3.6 倍（线性会给 16 倍）
- 表情层成为数据：`key=value` → 跨度 → 曲线，与音符层解耦，第二稿加表情不会改动任何一个音
- 宏指令 `%pattern` / `%motif` / `%motif_ref` / `%repeat` 在编译前文本级展开，展开结果与手写谱面同构，引擎无宏专用分支
- 骨架-填充 `scoreir/skeleton.py`：块不跨段、少写一小节必须被拒、接缝逐块校验

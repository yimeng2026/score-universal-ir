"""合规乐评语料试点：源审计、采集、弱标注、manifest 与基线分类器。

模块结构
--------
- common:    路径、统一 UA、哈希、时间与源注册表读取
- labels:    8 方面双语词表映射 + 评价极性规则（弱标注 v1）
- audit_sources: 逐个源抓 robots.txt 并做 robots 判定，落审计证据
- collect_musiccaps: MusicCaps (CC BY-SA 4.0) 采集与标准化
- collect_wikipedia: 维基专辑评价段采集（HF 快照后端 + 官方 API 后端）
- build_manifest: 合并去重、schema 校验、生成去正文 manifest 与分布摘要
- train_baseline: TF-IDF(词+字符) + OneVsRest 逻辑回归多标签基线
- render_docs: 从 sources.json / 审计结果 / rubric.json 生成 SOURCES.md / RUBRIC.md

设计约束：语料正文只写 artifacts/review-corpus/（已被 .gitignore 忽略），
git 只跟踪 manifest（无正文，含 sha256）、脚本、schema、文档与指标。
"""

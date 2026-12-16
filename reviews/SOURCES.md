# 乐评试点源清单与许可审计

- 审计策略：只收明确允许的源：robots.txt 机器信号 + 服务条款 + 内容许可三者同时满足；robots 未禁止不等于条款授权；无法核验许可的源不入库，只登记为未验证/不可获取。

- 反爬红线：不绕过反爬、不使用账号 Cookie/签名、不抓付费墙；需要密钥而环境没有密钥的源只做审计不采集；不在任何文件中写入访问令牌。

- 语料位置：语料正文只写 artifacts/review-corpus/（.gitignore 已忽略 artifacts/）或共享盘；git 只提交 manifest（去正文+sha256）、采集/审计/训练脚本、schema、dataset card、源清单、rubric、报告。

- 审计日期：2026-12-16（robots/端点证据见 [`audit/source_audit.json`](audit/source_audit.json) 与 [`audit/robots/`](audit/robots/)）

## 总览

| ID | 源 | 许可 | 试点 | 决定 | robots 审计 |
| --- | --- | --- | --- | --- | --- |
| `wikipedia-zh` | 中文维基百科（专辑评价段落，经 Wikimedia 官方 HF 数据集快照 wikimedia/wikipedia 20231101.zh 获取） | CC-BY-SA-4.0 | ✅ 入库 | accepted-via-redistribution-snapshot | 抓取失败（ConnectionError） |
| `wikipedia-en` | English Wikipedia (album reception sections) | CC-BY-SA-4.0 | ⛔ 未入库 | accepted-but-unreachable-in-sandbox | 抓取失败（ConnectionError） |
| `musiccaps` | MusicCaps（Google Research；Kaggle googleai/musiccaps，HF google/MusicCaps 镜像） | CC-BY-SA-4.0 | ✅ 入库 | accepted | — |
| `lp-musiccaps` | LP-MusicCaps（seungheondoh/LP-MusicCaps-MC 等） | MIT（仅 HF 卡片 YAML 声明） | ⛔ 未入库 | hold-unverified-derived-provenance | — |
| `mtg-jamendo` | MTG-Jamendo Dataset（MTG/UPF；Zenodo 3826813） | CC-BY-NC-SA-4.0（元数据）；代码 Apache-2.0；音频为 Jamendo 上各曲自有 CC 许可 | ⛔ 未入库 | audit-only-excluded-by-license-and-content-fit | — |
| `lastfm` | Last.fm API（含专辑/艺人信息、用户标签；无开放乐评正文批量授权） | 无开放内容许可/条款约束 | ⛔ 未入库 | unavailable-no-api-key-and-terms-gated | — |
| `musicbrainz` | MusicBrainz 公开 API（音乐元数据；无乐评正文） | CC0-1.0（MusicBrainz 数据，公有领域贡献） | ⛔ 未入库 | metadata-only-permitted-but-not-needed-v1 | HTTP 200 |
| `jamendo-api` | Jamendo API v3.0（CC 授权独立音乐的元数据/音频） | 无开放内容许可/条款约束 | ⛔ 未入库 | unavailable-no-client-id | HTTP 200 |
| `douban-music` | 豆瓣音乐（专辑/乐评/短评） | 无开放内容许可/条款约束 | ⛔ 未入库 | excluded-no-explicit-content-license-and-terms-restrict-automation | HTTP 200 |
| `netease-cloud-music` | 网易云音乐（乐评/歌曲评论） | 无开放内容许可/条款约束 | ⛔ 未入库 | excluded-robots-blocks-training-crawlers-and-terms-prohibit-scraping | HTTP 200 |
| `qq-music` | QQ 音乐（乐评/评论） | 无开放内容许可/条款约束 | ⛔ 未入库 | excluded-narrow-robots-allowlist-and-no-content-license | HTTP 200 |
| `kaggle-platform` | Kaggle 平台数据集（逐数据集核许可，不接受“平台可达=可用”） | 无开放内容许可/条款约束 | ⛔ 未入库 | per-dataset-review-required | HTTP 404 |
| `song-describer` | Song Describer Dataset（MTG/Jamendo  permissively licensed recordings 的众包描述，Zenodo 10072001） | 待逐文件核实（项目公告称录音为 permissively licensed；描述文本许可需以 Zenodo 记录与文件内 LICENSE 为准） | ⛔ 未入库 | identified-not-ingested-v1 | — |

## 逐源说明

### `wikipedia-zh` — 中文维基百科（专辑评价段落，经 Wikimedia 官方 HF 数据集快照 wikimedia/wikipedia 20231101.zh 获取）

- **决定**：`accepted-via-redistribution-snapshot`；试点入库：是
- **许可**：CC-BY-SA-4.0
- **附加许可**：GFDL（维基百科双许可历史文本）
- **署名要求**：署名“维基百科中文编者 / Wikipedia editors”，附许可链接与原文 URL；衍生摘录同样以 CC BY-SA 共享（SA 传染性）。本试点语料不分发正文（仅本地 artifacts），若未来随仓/发布语料包，必须附 attribution 与 SA 许可。
- **许可核验日期**：2026-12-16
- **链接与取证路径**：
  - home：<https://zh.wikipedia.org/>
  - robots：<https://zh.wikipedia.org/robots.txt>
  - terms：<https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use/zh>
  - license：<https://creativecommons.org/licenses/by-sa/4.0/deed.zh-hans>
  - dataset_card：<https://huggingface.co/datasets/wikimedia/wikipedia>
  - `access_route_used`：https://hf-mirror.com/datasets/wikimedia/wikipedia/resolve/main/20231101.zh/ (沙箱内 zh.wikipedia.org 与 huggingface.co DNS/TLS 不可达；dumps.wikimedia.org 与 hf-mirror.com 可达。hf-mirror 是 HuggingFace 文件的公共镜像，仅作传输通道，内容与许可不变；分片字节数与 HF API 一致并记录 sha256)
  - canonical_api_for_open_networks：<https://zh.wikipedia.org/w/api.php>
- **access.rate_limit**：官方 API 要求 descriptive User-Agent；不得高并发；本试点改用离线快照，无爬取压力
- **access.robots_note**：zh.wikipedia.org/robots.txt 对 /w/api.php 等开放；维基媒体 UA 政策要求可联系的 UA（已满足）
- **试点用途**：从快照的专辑条目正文中切分“評價/评价/樂評/反響”等章节，按句切分并做弱标注；每条记录原文 URL（zh.wikipedia.org/wiki/...）。
- **注意/未验证**：快照版本固定为 20231101.zh，非实时；章节切分与方面/极性均为规则弱标注，未经人工复核；仅采集含明确评价章节的专辑条目，不做全网爬取。

### `wikipedia-en` — English Wikipedia (album reception sections)

- **决定**：`accepted-but-unreachable-in-sandbox`；试点入库：否
- **许可**：CC-BY-SA-4.0
- **署名要求**：Wikipedia editors, CC BY-SA 4.0 + GFDL
- **许可核验日期**：2026-12-16
- **链接与取证路径**：
  - home：<https://en.wikipedia.org/>
  - robots：<https://en.wikipedia.org/robots.txt>
  - terms：<https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use>
  - license：<https://creativecommons.org/licenses/by-sa/4.0/>
  - canonical_api：<https://en.wikipedia.org/w/api.php>
  - snapshot_route：<https://hf-mirror.com/datasets/wikimedia/wikipedia (20231101.en 分片单文件约 0.4–1 GB，试点磁盘/时间不经济，未下载)>
- **access.rate_limit**：Wikimedia UA policy + 礼貌限速
- **试点用途**：采集器 tools/reviews/collect_wikipedia.py 已实现官方 Action API 后端（按 section 抓取 Reception/Critical reception）与解析函数（含离线测试夹具），在可访问维基百科的网络中可直接运行；本沙箱 en.wikipedia.org TLS 握手被阻断，故试点英文语料改用 MusicCaps。
- **注意/未验证**：未在本环境产出记录，记为“合规但当前环境不可达”，不伪造抓取结果。

### `musiccaps` — MusicCaps（Google Research；Kaggle googleai/musiccaps，HF google/MusicCaps 镜像）

- **决定**：`accepted`；试点入库：是
- **许可**：CC-BY-SA-4.0
- **⚠️ 许可纠正**：任务书预估为 CC BY 4.0；经 Kaggle 数据集页与 HF 卡片 YAML（license: cc-by-sa-4.0，converted_from: kaggle）双向核实，实际为 CC BY-SA 4.0（署名-相同方式共享）。google-research 代码仓 README 的 CC BY 4.0 针对该仓代码/其下数据集的一般声明，不能覆盖 MusicCaps 数据卡自身的 CC BY-SA 标注；以数据卡为准。
- **署名要求**：Google Research / MusicCaps authors (Andrea Agostinelli et al.), MusicCaps, CC BY-SA 4.0；引用 arXiv:2301.11325。
- **许可核验日期**：2026-12-16
- **链接与取证路径**：
  - canonical_dataset_card：<https://www.kaggle.com/datasets/googleai/musiccaps>
  - hf_dataset_card：<https://huggingface.co/datasets/google/MusicCaps>
  - robots_kaggle：<https://www.kaggle.com/robots.txt>
  - license：<https://creativecommons.org/licenses/by-sa/4.0/>
  - paper：<https://arxiv.org/abs/2301.11325>
  - `access_route_used`：https://hf-mirror.com/datasets/google/MusicCaps/resolve/main/musiccaps-public.csv （huggingface.co 在沙箱不可达；镜像文件 2,939,488 字节，sha256 8cc109ac507b5e5aed8ea73a5c8f897a9d0793f7397427e000adf4c05f6021c7）
- **试点用途**：caption 作为英文摘录；官方 aspect_list 与 caption 一起经规则映射到本项目 8 方面（label_method=musiccaps-aspect-list+weak-rule-v1）；数据集按设计不含 artist/album，两字段为 null；ytid 对应的 YouTube 片段仅作 item_url，不抓取音频/视频。
- **注意/未验证**：caption 是“声音描述”而非带评价极性的乐评，极性多为 neutral；aspect 映射为弱标签；CC BY-SA 对未来语料包有 SA 传染要求。

### `lp-musiccaps` — LP-MusicCaps（seungheondoh/LP-MusicCaps-MC 等）

- **决定**：`hold-unverified-derived-provenance`；试点入库：否
- **许可**：MIT（仅 HF 卡片 YAML 声明）
- **保留意见**：LP-MusicCaps 由 MusicCaps（CC BY-SA 4.0）、Magnatagatune、Million Song Dataset 等多源派生；卡片的 MIT 是否覆盖派生数据、以及上游 MTT/MSD 的条款是否允许再分发与商用，未逐源核实。派生数据的许可不能由下游卡片单方重授。
- **许可核验日期**：2026-12-16
- **链接与取证路径**：
  - hf_dataset_card：<https://huggingface.co/datasets/seungheondoh/LP-MusicCaps-MC>
  - card_via_mirror：<https://hf-mirror.com/datasets/seungheondoh/LP-MusicCaps-MC/resolve/main/README.md>
  - paper：<https://arxiv.org/abs/2307.16372>
- **试点用途**：不入库；列为“许可未验证项”。若未来使用，需：1) 逐子集（MC/MTT/MSD）核上游许可；2) 优先只使用 MusicCaps 派生部分并按 CC BY-SA 处理；3) 记录 LLM 生成性质，不得冒充人类乐评。
- **注意/未验证**：LLM 伪标注文本不得作为人工真值。

### `mtg-jamendo` — MTG-Jamendo Dataset（MTG/UPF；Zenodo 3826813）

- **决定**：`audit-only-excluded-by-license-and-content-fit`；试点入库：否
- **许可**：CC-BY-NC-SA-4.0（元数据）；代码 Apache-2.0；音频为 Jamendo 上各曲自有 CC 许可
- **保留意见**：官方明确“solely for non-commercial research and academic use”，商用需 Jamendo S.A. 书面授权；NC+SA 与本仓库公开/潜在商用的分发口径不兼容。且内容为 genre/instrument/mood 标签（词表），不是评价性段落，不能直接作为乐评摘录。
- **许可核验日期**：2026-12-16
- **链接与取证路径**：
  - home：<https://mtg.github.io/mtg-jamendo-dataset/>
  - zenodo：<https://zenodo.org/records/3826813>
  - github：<https://github.com/MTG/mtg-jamendo-dataset>
  - robots_zenodo：<https://zenodo.org/robots.txt>
  - license：<https://creativecommons.org/licenses/by-nc-sa/4.0/>
- **access.robots_note**：Zenodo robots 对 /api 总体 Disallow，但显式 Allow /api/records/*/files，Crawl-delay 10；审计期 API 一度因共享出口异常流量返回 403，重试恢复。
- **试点用途**：仅审计其标签体系作为方面词表设计参考（不复制其数据库内容）；不下载、不入库。
- **注意/未验证**：若纯学术非商用分支未来要做标签增强，需单独评估 NC/SA 并隔离分发。

### `lastfm` — Last.fm API（含专辑/艺人信息、用户标签；无开放乐评正文批量授权）

- **决定**：`unavailable-no-api-key-and-terms-gated`；试点入库：否
- **许可说明**：API 数据条款由 Last.fm 服务条款与 API TOS 约束，非开放内容许可；用户生成内容（标签/评论）版权不归平台可再授权。
- **许可核验日期**：2026-12-16
- **链接与取证路径**：
  - api_root：<https://ws.audioscrobbler.com/2.0/>
  - terms：<https://www.last.fm/api/tos>
  - api_docs：<https://www.last.fm/api>
- **access.auth_required**：True
- **access.auth_note**：必须申请 api_key；本环境不提供密钥，且按团队规定不使用/输出任何访问令牌。无密钥探测返回 HTTP 400（Invalid API key 类错误），符合预期。
- **试点用途**：不采集。未来在条款内可用于 artist/album 元数据归一与标签特征，不得抓取用户评论页；调用须带 key、遵守频率与缓存要求。
- **注意/未验证**：ws.audioscrobbler.com/robots.txt 为 404（该主机未发布 robots），这不构成对 API 之外抓取的许可。

### `musicbrainz` — MusicBrainz 公开 API（音乐元数据；无乐评正文）

- **决定**：`metadata-only-permitted-but-not-needed-v1`；试点入库：否
- **许可**：CC0-1.0（MusicBrainz 数据，公有领域贡献）
- **许可说明**：数据本身 CC0；但 API 访问受其使用规范约束。
- **许可核验日期**：2026-12-16
- **链接与取证路径**：
  - home：<https://musicbrainz.org/>
  - robots：<https://musicbrainz.org/robots.txt>
  - api_docs：<https://musicbrainz.org/doc/MusicBrainz_API>
  - license：<https://musicbrainz.org/doc/About/Data_License>
- **access.rate_limit**：文档要求 descriptive User-Agent（含联系手段）、约 1 请求/秒；robots.txt 对通用 Agent 写有 Disallow: /ws（API 路径），与 API 文档的程序化使用许可存在表面张力——稳妥解读：robots 管爬虫，API 文档管受控程序访问；v1 不调用 /ws 以彻底避免歧义。
- **access.robots_note**：robots 另 Disallow /rating/ /tag/ /search 等页面路径，Crawl-delay: 2。
- **试点用途**：v1 不采集（无评价正文；仅可做 artist/album 归一，而试点的两个源不依赖它）。后续如启用，只用具体 lookup/browse 端点、带联系 UA、限速并缓存。
- **注意/未验证**：不得把 CC0 元数据与第三方评论正文混为同一许可。

### `jamendo-api` — Jamendo API v3.0（CC 授权独立音乐的元数据/音频）

- **决定**：`unavailable-no-client-id`；试点入库：否
- **许可说明**：音频按曲目为各自 Creative Commons 许可；API 元数据使用受 Jamendo API 条款约束。
- **许可核验日期**：2026-12-16
- **链接与取证路径**：
  - api_root：<https://api.jamendo.com/v3.0/>
  - developer_portal：<https://developer.jamendo.com/>
  - robots：<https://developer.jamendo.com/robots.txt>
  - terms：<https://devportal.jamendo.com/api-terms-of-use>
- **access.auth_required**：True
- **access.auth_note**：需要 client_id（免费注册）；环境无凭据，裸调返回 code 5 Invalid Client Id。developer.jamendo.com/robots.txt 对 /v3.0 显式 Allow。
- **试点用途**：不采集；未来可作为合法音频/标签源（逐曲记录 CC 许可与 attribution），与乐评文本分开管理。
- **注意/未验证**：API 可用不等于可抓取网站评论/歌单内容。

### `douban-music` — 豆瓣音乐（专辑/乐评/短评）

- **决定**：`excluded-no-explicit-content-license-and-terms-restrict-automation`；试点入库：否
- **许可说明**：用户乐评版权归作者；平台与用户协议未向第三方授予批量抓取/再分发/训练的明确许可。
- **许可核验日期**：2026-12-16
- **链接与取证路径**：
  - home：<https://music.douban.com/>
  - robots：<https://music.douban.com/robots.txt>
  - terms：<https://www.douban.com/about/agreement>
- **access.robots_note**：music.douban.com/robots.txt 仅 Disallow /search、/j/、/new_subject 等，未显式禁止 /review 或 /subject 页面；但 robots 未禁 ≠ 服务条款授权，且站点有人机验证等反爬措施。
- **access.anti_scraping**：存在风控/验证码；明确禁止绕过。
- **试点用途**：不抓取、不入库；GitHub/Kaggle 上流传的“豆瓣乐评数据集”属他人抓取产物，底层评论无开放许可，按本项目 license_gate “证明不了合法就排除”原则同样不使用（即使可下载）。
- **注意/未验证**：若未来获得豆瓣或评论作者的书面授权，可另立授权采集通道。

### `netease-cloud-music` — 网易云音乐（乐评/歌曲评论）

- **决定**：`excluded-robots-blocks-training-crawlers-and-terms-prohibit-scraping`；试点入库：否
- **许可说明**：评论 UGC 无开放内容许可；服务条款禁止未经许可的自动化采集。
- **许可核验日期**：2026-12-16
- **链接与取证路径**：
  - home：<https://music.163.com/>
  - robots：<https://music.163.com/robots.txt>
  - terms：<https://music.163.com/html/terms/service.html>
- **access.robots_note**：robots.txt 显式对 GPTBot/CCBot/Google-Extended/Applebot-Extended/anthropic-ai/ClaudeBot/cohere-ai/Meta-ExternalAgent/FacebookBot 等训练/AI 爬虫 Disallow: /，并注释“Block all training crawlers”；普通 UA 也无采集授权。
- **试点用途**：不抓取评论、不使用第三方解析 API（如 NeteaseCloudMusicApi 类项目）绕过签名/鉴权。
- **注意/未验证**：技术可达 ≠ 合规可用；第三方聚合 API 不能补足平台授权。

### `qq-music` — QQ 音乐（乐评/评论）

- **决定**：`excluded-narrow-robots-allowlist-and-no-content-license`；试点入库：否
- **许可说明**：评论/乐评无开放许可。
- **许可核验日期**：2026-12-16
- **链接与取证路径**：
  - home：<https://y.qq.com/>
  - robots：<https://y.qq.com/robots.txt>
  - llms_txt：<https://y.qq.com/llms.txt>
- **access.robots_note**：robots 仅 Allow /n/ryqq_v2/ 下少量路径，明确 Disallow /n/ryqq_v2/search、/player、/playlist_edit 等；llms.txt 是站点面向检索的说明文件，不构成 UGC 批量再分发授权。
- **试点用途**：不采集。

### `kaggle-platform` — Kaggle 平台数据集（逐数据集核许可，不接受“平台可达=可用”）

- **决定**：`per-dataset-review-required`；试点入库：否
- **许可说明**：Kaggle 上每个数据集许可由上传者选择，差异极大（CC0/CC BY/CC BY-SA/CC BY-NC/其他/未指定）；必须逐个读 Dataset Card 的 License 段并记录证据，未指定许可的按“保留所有权利”处理。
- **许可核验日期**：2026-12-16
- **链接与取证路径**：
  - robots：<https://www.kaggle.com/robots.txt>
  - terms：<https://www.kaggle.com/terms>
- **access.auth_required**：True
- **试点用途**：不批量爬 Kaggle；后续候选（如各类豆瓣/网易云搬运集）若许可不明，一律不入库。

### `song-describer` — Song Describer Dataset（MTG/Jamendo  permissively licensed recordings 的众包描述，Zenodo 10072001）

- **决定**：`identified-not-ingested-v1`；试点入库：否
- **许可**：待逐文件核实（项目公告称录音为 permissively licensed；描述文本许可需以 Zenodo 记录与文件内 LICENSE 为准）
- **许可核验日期**：2026-12-16
- **链接与取证路径**：
  - zenodo：<https://zenodo.org/records/10072001>
  - announcement：<https://mtg.github.io/mtg-jamendo-dataset/>
- **试点用途**：v1 不采集；下一轮在网络稳定时核验 Zenodo 记录许可、sha256 与署名后可作为英文描述补充源。

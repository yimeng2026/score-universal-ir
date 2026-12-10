# IR 制度化升级 v3.9.9 —— 创作经验 → 引擎一级能力

> 来源：《战无不胜》v5→v7.1 全链创作与三轮外部评审的教训。
> 原则：**凡在作品里手工修过的东西，都要下沉为引擎的判据或工具**，否则教训只属于一首曲子。

## 教训 → 判据/工具 映射

| # | 教训（真实返工） | 证据 | IR 固化 |
|---|---|---|---|
| 1 | v7 深谷被渲染成 12:27 处 13 秒近静音，评审无法区分"有意留白/导出空白" | 评审 DOCX#9 第二优先级；实测 bar 1484+24 全休止 | `quality.silence_streak`：连续全休止 > 允许值即 WARN；**留白必须在档位显式声明**（`param silence_streak.allowed`），guofeng-v7 已声明 32 |
| 2 | 评审"机械动力学" | v5 全曲力度记号种类少 | `quality.dynamics_variety`：全曲 dyn 种类 < min_kinds 告警 |
| 3 | verifier 块级实测 vn1 音域利用 0.17（块状同度） | v6 评审 §三 | `quality.register_utilization`：全曲级非打击声部利用 < floor 告警 |
| 4 | "同源视图投票无效"（+0.3%）→ 生成侧搜索 +14.9% | 可证伪 A/B | 已固化于 consensus/evolve（v3.9.6）；本轮未改 |
| 5 | 音频过载 +11.88 dBTP / 高频 1.2% / 13s 静音 | 母带评审 | `mastering.py` + `tools/master.py` 门禁（v3.9.8）；本轮补 `silence_gaps` 进指标 |

## 落地改动（本 commit）
1. **新增 `scoreir/quality.py`**：三条判据 + 规范 docstring（每条注明来源教训）。
2. **`structure_orch.py`**：注册 quality 判据进统一审计。
3. **`forms.py`**：
   - `CHECK_CODES` 登记 quality 三码；
   - `FormSpec.level()`：`quality.*` 未显式配置时默认 **warn**（制度化：新质量判据全局默认开启，档位可显式 off）；
   - 档位 checks 自动填充同样默认 quality.* = warn；
   - `SYMPHONY_GUOFENG_V7` 显式声明深谷留白 `allowed=32`（示范"留白须声明"）。
4. **测试**：`test_quality.py` 5 项（三判据触发 + 健康谱不误伤 + 声明豁免）；`test_forms/test_structure` 契约更新。全库 873 通过。

## 实测判别力（防"判据存在但永远绿"）
- **v5**：19 条 `register_utilization` WARN —— 评审"块状同度"被全曲级量化坐实；v6 引擎修复后归零。
- **v7**：1 条 `silence_streak` @ bar 1484+24 —— 深谷 drone 写入未生效的真实缺陷被点名（v7.2 待修：drone 低能量但有内容，非死寂）。
- **v6**：0 WARN —— 干净基线。
- 三条判据全部有正/负对照测试。

## 已知边界（诚实）
- 判据全 WARN 级：不阻塞 ship（hard==0 仍可通过），但进入 `defects` 计数与 JSON 留痕，供迭代对照。
- register_utilization 的 48 半音跨度与"排除打击乐"是启发式；后续可接 instruments 的 per-instrument band 精确化。
- v7 深谷 drone 修复（v7.2）需动 fills 写入时机，涉及与 conform 的交互，单独一轮做。

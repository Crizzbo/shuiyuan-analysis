# Netflix（NASDAQ:NFLX）证据档案

## 1. 公司概况与证券标识

行业配置：`media_entertainment`；市场：`US`。身份状态：候选映射，独立证券身份核验未完成。

## 2. 商业模式与核心护城河

仅依据已有行业指标选择研究方向；尚未完成公司护城河、业务分部与竞争优势专项论证，不生成未经验证的定性评级。

## 3. 通用财务健康体检（Generic Financial Metrics）

本档案未对无来源的硬编码财务数值做健康评级。收入、资产负债、现金流及摊薄口径需要独立正式财报输入。

## 4. 行业专属驱动指标与输入状态

| 原子事实 | 值与单位 | 期间 | 范围 | 项目内证据 |
|---|---|---|---|---|
| `nflx_content_asset_additions_cf` | -17096617000 USD | 2025-01-01 → 2025-12-31 | consolidated_content_cashflow | [原文摘录](../../../data/financial/objects/47/47ac5adff8750a569906291784594671aee190f33324344b15254d672785f29d.json)；2025 10-K consolidated cash flows, annual 2025 column |
| `nflx_content_liability_change_cf` | -610838000 USD | 2025-01-01 → 2025-12-31 | consolidated_content_cashflow | [原文摘录](../../../data/financial/objects/47/47ac5adff8750a569906291784594671aee190f33324344b15254d672785f29d.json)；2025 10-K consolidated cash flows, annual 2025 column |
| `nflx_content_amortization` | 16422166000 USD | 2025-01-01 → 2025-12-31 | consolidated_content_cashflow | [原文摘录](../../../data/financial/objects/47/47ac5adff8750a569906291784594671aee190f33324344b15254d672785f29d.json)；2025 10-K consolidated cash flows, annual 2025 column |
| `nflx_content_amortization_driver3` | 16422166000 USD | 2025-01-01 → 2025-12-31 | consolidated_content_cashflow | [原文摘录](../../../data/financial/objects/d8/d8c0c310474860b376d573605e7dfe7dfa3efe7bc3ca386e1ed97fe2711a4c19.json)；2025 10-K consolidated cash flows, annual 2025 column |

| 行业驱动 | 输入状态 | 可计算 | 缺少槽位 |
|---|---|---|---|
| `media_entertainment_driver_1` | pending_input_binding | False | media_entertainment_driver_1__input_1, media_entertainment_driver_1__input_2, media_entertainment_driver_1__input_3 |
| `media_entertainment_driver_2` | partial_inputs | False | media_entertainment_driver_2__input_2 |
| `media_entertainment_driver_3` | input_complete | True | 所选口径槽位齐备 |

[行业输入分表](../../metrics/driver-inputs/media_entertainment.md)

## 5. 估值分层与交易策略

估值尚未评估，投资倾向和仓位为空。未启用未校准深跌阈值，单个行业观测不放行六步研究。

## 6. 核心催化剂与下行风险边界

待核对最新官方财报、行业驱动的缺失分子分母、同范围期间以及公司风险附注。事件发生日、概率和目标价没有完成取证，保持缺失。

观测快照：`data/financial/objects/be/bef784362db506c53f056e45ec284eaeffd4aafa7e4f2ab44d56329ec425daca.json`；台账快照：`data/financial/objects/a8/a8c9f68d3010f457715df6e1a5417adb8f811ab1c411bd75e25e2de4c018f37e.json`。

本文件为证据组织档案，存在文档不等于完成深度分析。

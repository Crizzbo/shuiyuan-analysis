# Philip Morris International（NYSE:PM）证据档案

## 1. 公司概况与证券标识

行业配置：`tobacco`；市场：`US`。身份状态：候选映射，独立证券身份核验未完成。

## 2. 商业模式与核心护城河

仅依据已有行业指标选择研究方向；尚未完成公司护城河、业务分部与竞争优势专项论证，不生成未经验证的定性评级。

## 3. 通用财务健康体检（Generic Financial Metrics）

本档案未对无来源的硬编码财务数值做健康评级。收入、资产负债、现金流及摊薄口径需要独立正式财报输入。

## 4. 行业专属驱动指标与输入状态

| 原子事实 | 值与单位 | 期间 | 范围 | 项目内证据 |
|---|---|---|---|---|
| `smoke_free_net_revenue` | 16900000000.0 USD | 2025-01-01 → 2025-12-31 | smoke_free_business | [原文摘录](../../../data/financial/objects/1c/1c09afeb706ab58f6aef3f896e582f47a2535989f75695366be43df357e76bf8.json)；Full-year 2025 PMI / Smoke-Free Business / Combustibles table |
| `smoke_free_gross_profit` | 11700000000.0 USD | 2025-01-01 → 2025-12-31 | smoke_free_business | [原文摘录](../../../data/financial/objects/1c/1c09afeb706ab58f6aef3f896e582f47a2535989f75695366be43df357e76bf8.json)；Full-year 2025 PMI / Smoke-Free Business / Combustibles table |
| `smoke_free_revenue_share` | 0.415 ratio | 2025-01-01 → 2025-12-31 | smoke_free_share_of_company_net_revenue | [原文摘录](../../../data/financial/objects/1c/1c09afeb706ab58f6aef3f896e582f47a2535989f75695366be43df357e76bf8.json)；Full-year 2025 PMI / Smoke-Free Business / Combustibles table |
| `pm_smoke_free_operating_income_2025` | 6800000000 USD | 2025-01-01 → 2025-12-31 | smoke_free_business | [原文摘录](../../../data/financial/objects/e0/e08bde100ba0709d738d6d36190a5acf2e34c98db41296add4b54a5bd0aa1c7f.json)；Philip Morris International Inc. Reports 2025 Fourth-Quarter and Full-Year Results, Segment Reporting |

| 行业驱动 | 输入状态 | 可计算 | 缺少槽位 |
|---|---|---|---|
| `tobacco_driver_1` | pending_input_binding | False | tobacco_driver_1__input_1, tobacco_driver_1__input_2 |
| `tobacco_driver_2` | pending_input_binding | False | tobacco_driver_2__input_1, tobacco_driver_2__input_2 |
| `tobacco_driver_3` | input_complete | True | 所选口径槽位齐备 |

[行业输入分表](../../metrics/driver-inputs/tobacco.md)

## 5. 估值分层与交易策略

估值尚未评估，投资倾向和仓位为空。未启用未校准深跌阈值，单个行业观测不放行六步研究。

## 6. 核心催化剂与下行风险边界

待核对最新官方财报、行业驱动的缺失分子分母、同范围期间以及公司风险附注。事件发生日、概率和目标价没有完成取证，保持缺失。

观测快照：`data/financial/objects/c3/c35f041b136b532ec3310ba8d52cdf130e0aded1b9e5726fe6521411dc271c96.json`；台账快照：`data/financial/objects/09/09ab149882d379b5433054e39c8392f963336e0345f4ad8f1f6136733d446882.json`。

本文件为证据组织档案，存在文档不等于完成深度分析。

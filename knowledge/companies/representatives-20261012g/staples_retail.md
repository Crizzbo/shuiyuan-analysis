# Costco（NASDAQ:COST）证据档案

## 1. 公司概况与证券标识

行业配置：`staples_retail`；市场：`US`。身份状态：候选映射，独立证券身份核验未完成。

## 2. 商业模式与核心护城河

仅依据已有行业指标选择研究方向；尚未完成公司护城河、业务分部与竞争优势专项论证，不生成未经验证的定性评级。

## 3. 通用财务健康体检（Generic Financial Metrics）

本档案未对无来源的硬编码财务数值做健康评级。收入、资产负债、现金流及摊薄口径需要独立正式财报输入。

## 4. 行业专属驱动指标与输入状态

| 原子事实 | 值与单位 | 期间 | 范围 | 项目内证据 |
|---|---|---|---|---|
| `annual_company_comparable_sales_growth` | 0.059 ratio | 2024-09-02 → 2025-08-31 | total_company_reported_including_gasoline_and_fx | [原文摘录](../../../data/financial/objects/48/48c1e98194922b27dcbf45d5210e4d3218a27452ba485ca5e5ba6a19a71e3ad9.json)；Comparable sales, total company, 52-week fiscal year column |
| `annual_adjusted_comparable_sales_growth` | 0.076 ratio | 2024-09-02 → 2025-08-31 | total_company_excluding_gasoline_price_and_fx | [原文摘录](../../../data/financial/objects/48/48c1e98194922b27dcbf45d5210e4d3218a27452ba485ca5e5ba6a19a71e3ad9.json)；Comparable sales, total company, 52-week fiscal year column |
| `cost_worldwide_traffic_growth_fy25` | 0.054 ratio | 2024-09-02 → 2025-08-31 | worldwide_comparable_traffic | [原文摘录](../../../data/financial/objects/cc/cced516feb4bc6b4cc8d589fe507880d8c49baba407735436e347b53d8372cb4.json)；Costco Wholesale Reports Fourth Quarter and Fiscal Year 2025 Operating Results; Operating Highlights table |
| `cost_us_traffic_growth_fy25` | 0.052 ratio | 2024-09-02 → 2025-08-31 | us_comparable_traffic | [原文摘录](../../../data/financial/objects/cc/cced516feb4bc6b4cc8d589fe507880d8c49baba407735436e347b53d8372cb4.json)；Costco Wholesale Reports Fourth Quarter and Fiscal Year 2025 Operating Results; Operating Highlights table |

| 行业驱动 | 输入状态 | 可计算 | 缺少槽位 |
|---|---|---|---|
| `staples_retail_driver_1` | input_complete | True | 所选口径槽位齐备 |
| `staples_retail_driver_2` | pending_input_binding | False | staples_retail_driver_2__input_1, staples_retail_driver_2__input_2 |
| `staples_retail_driver_3` | partial_inputs | False | staples_retail_driver_3__input_1 |

[行业输入分表](../../metrics/driver-inputs/staples_retail.md)

## 5. 估值分层与交易策略

估值尚未评估，投资倾向和仓位为空。未启用未校准深跌阈值，单个行业观测不放行六步研究。

## 6. 核心催化剂与下行风险边界

待核对最新官方财报、行业驱动的缺失分子分母、同范围期间以及公司风险附注。事件发生日、概率和目标价没有完成取证，保持缺失。

观测快照：`data/financial/objects/8a/8a3233d3a8a5e3dddf342f849e7ee2202a6880b95b271ff25657312b1c271767.json`；台账快照：`data/financial/objects/a0/a08435181e14ecbd8ce706ef9625ad80405853c53a98ee7f9a56a1b83a7ef1fc.json`。

本文件为证据组织档案，存在文档不等于完成深度分析。

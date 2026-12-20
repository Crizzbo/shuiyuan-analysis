# Walmart（NASDAQ:WMT）证据档案

## 1. 公司概况与证券标识

行业配置：`retail`；市场：`US`。身份状态：候选映射，独立证券身份核验未完成。

## 2. 商业模式与核心护城河

仅依据已有行业指标选择研究方向；尚未完成公司护城河、业务分部与竞争优势专项论证，不生成未经验证的定性评级。

## 3. 通用财务健康体检（Generic Financial Metrics）

本档案未对无来源的硬编码财务数值做健康评级。收入、资产负债、现金流及摊薄口径需要独立正式财报输入。

## 4. 行业专属驱动指标与输入状态

| 原子事实 | 值与单位 | 期间 | 范围 | 项目内证据 |
|---|---|---|---|---|
| `walmart_us_comparable_sales_growth` | 0.046 ratio | 2025-11-01 → 2026-01-30 | walmart_us_excluding_fuel | [原文摘录](../../../data/financial/objects/94/943646bf02d471646c25dca21dc5715533a9e124a7a0d6e48e4cafb5db509051.json)；Walmart U.S. comp sales and footnote 2; 13-week period ended January 30, 2026 |
| `wmt_cost_of_sales_fy25` | 516879000000 USD | 2024-02-01 → 2025-01-31 | consolidated_cost_of_sales | [原文摘录](../../../data/financial/objects/06/06cda9fc3a0390d8a967189c0ec34b7e32003761aa018dd3ddb0eff530a8c362.json)；Walmart Inc. Form 10-K Consolidated Statements of Income and Consolidated Balance Sheets |
| `wmt_average_inventories_fy25` | 55801500000 USD | 2024-02-01 → 2025-01-31 | consolidated_cost_of_sales | [原文摘录](../../../data/financial/objects/06/06cda9fc3a0390d8a967189c0ec34b7e32003761aa018dd3ddb0eff530a8c362.json)；Walmart Inc. Form 10-K Consolidated Statements of Income and Consolidated Balance Sheets |

| 行业驱动 | 输入状态 | 可计算 | 缺少槽位 |
|---|---|---|---|
| `retail_driver_1` | input_complete | True | 所选口径槽位齐备 |
| `retail_driver_2` | input_complete | True | 所选口径槽位齐备 |
| `retail_driver_3` | pending_input_binding | False | retail_driver_3__input_1, retail_driver_3__input_2 |

[行业输入分表](../../metrics/driver-inputs/retail.md)

## 5. 估值分层与交易策略

估值尚未评估，投资倾向和仓位为空。未启用未校准深跌阈值，单个行业观测不放行六步研究。

## 6. 核心催化剂与下行风险边界

待核对最新官方财报、行业驱动的缺失分子分母、同范围期间以及公司风险附注。事件发生日、概率和目标价没有完成取证，保持缺失。

观测快照：`data/financial/objects/db/db1a41a793cd912640aa5897df833351e47b133ee30163a1ef402ee895f21b40.json`；台账快照：`data/financial/objects/79/794bfe9efbb3c6c1f35bc3634a928d0e37e8e6a44a6ceab0142c7b0b708957db.json`。

本文件为证据组织档案，存在文档不等于完成深度分析。

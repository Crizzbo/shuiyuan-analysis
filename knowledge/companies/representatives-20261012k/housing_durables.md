# D.R. Horton（NYSE:DHI）证据档案

## 1. 公司概况与证券标识

行业配置：`housing_durables`；市场：`US`。身份状态：候选映射，独立证券身份核验未完成。

## 2. 商业模式与核心护城河

仅依据已有行业指标选择研究方向；尚未完成公司护城河、业务分部与竞争优势专项论证，不生成未经验证的定性评级。

## 3. 通用财务健康体检（Generic Financial Metrics）

本档案未对无来源的硬编码财务数值做健康评级。收入、资产负债、现金流及摊薄口径需要独立正式财报输入。

## 4. 行业专属驱动指标与输入状态

| 原子事实 | 值与单位 | 期间 | 范围 | 项目内证据 |
|---|---|---|---|---|
| `home_order_cancellation_rate` | 0.18 ratio | 2024-10-01 → 2025-09-30 | homebuilding_cancelled_sales_orders_over_gross_sales_orders | [原文摘录](../../../data/financial/objects/e7/e7db522b136244971df8865f695c5ea2de5df3b4d0da4690a9bb71b5018902aa.json)；Fiscal 2025 operating results; fiscal year ended September 30, 2025 |
| `homes_closed` | 84863 homes | 2024-10-01 → 2025-09-30 | homebuilding | [原文摘录](../../../data/financial/objects/e7/e7db522b136244971df8865f695c5ea2de5df3b4d0da4690a9bb71b5018902aa.json)；Fiscal 2025 operating results; fiscal year ended September 30, 2025 |
| `dhi_cancelled_sales_orders_fy25` | 18312 units | 2024-10-01 → 2025-09-30 | homebuilding_cancelled_sales_orders_over_gross_sales_orders | [原文摘录](../../../data/financial/objects/85/85dd5011e410278bc2a0d4cb268abdeb2e4ab31e85699b9e48b0900ccd32f3fb.json)；D.R. Horton Reports Fiscal 2025 Fourth Quarter and Full Year Results, Operational Data |

| 行业驱动 | 输入状态 | 可计算 | 缺少槽位 |
|---|---|---|---|
| `housing_durables_driver_1` | input_complete | True | 所选口径槽位齐备 |
| `housing_durables_driver_2` | input_complete | True | 所选口径槽位齐备 |
| `housing_durables_driver_3` | pending_input_binding | False | housing_durables_driver_3__input_1, housing_durables_driver_3__input_2 |

[行业输入分表](../../metrics/driver-inputs/housing_durables.md)

## 5. 估值分层与交易策略

估值尚未评估，投资倾向和仓位为空。未启用未校准深跌阈值，单个行业观测不放行六步研究。

## 6. 核心催化剂与下行风险边界

待核对最新官方财报、行业驱动的缺失分子分母、同范围期间以及公司风险附注。事件发生日、概率和目标价没有完成取证，保持缺失。

观测快照：`data/financial/objects/47/47d4fb3f67a7483d781bc48ddd67e21830864f1f2350df2f44d607f14023d680.json`；台账快照：`data/financial/objects/34/349a1d951138465d09f7f643958ed1b3bfc865b78081b0e3c849d7bfcd40a5ba.json`。

本文件为证据组织档案，存在文档不等于完成深度分析。

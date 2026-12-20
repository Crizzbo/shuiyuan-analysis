# EOG Resources（NYSE:EOG）证据档案

## 1. 公司概况与证券标识

行业配置：`oil_gas`；市场：`US`。身份状态：候选映射，独立证券身份核验未完成。

## 2. 商业模式与核心护城河

仅依据已有行业指标选择研究方向；尚未完成公司护城河、业务分部与竞争优势专项论证，不生成未经验证的定性评级。

## 3. 通用财务健康体检（Generic Financial Metrics）

本档案未对无来源的硬编码财务数值做健康评级。收入、资产负债、现金流及摊薄口径需要独立正式财报输入。

## 4. 行业专属驱动指标与输入状态

| 原子事实 | 值与单位 | 期间 | 范围 | 项目内证据 |
|---|---|---|---|---|
| `eog_crude_realized_price` | 65.63 USD_per_Bbl | 2025-01-01 → 2025-12-31 | composite_crude_condensate | [原文摘录](../../../data/financial/objects/31/31c7a62023a11e7226fdfc5d16d2ce67fd12a01dfd7af1151a366479fdb6eadb.json)；Volumes and Prices / Revenues, Costs and Margins per Boe; annual 2025 column |
| `eog_gas_realized_price` | 3.02 USD_per_Mcf | 2025-01-01 → 2025-12-31 | composite_natural_gas | [原文摘录](../../../data/financial/objects/31/31c7a62023a11e7226fdfc5d16d2ce67fd12a01dfd7af1151a366479fdb6eadb.json)；Volumes and Prices / Revenues, Costs and Margins per Boe; annual 2025 column |
| `eog_lease_well_cost` | 1675000000 USD | 2025-01-01 → 2025-12-31 | consolidated_reported_sales_cost_schedule | [原文摘录](../../../data/financial/objects/31/31c7a62023a11e7226fdfc5d16d2ce67fd12a01dfd7af1151a366479fdb6eadb.json)；Volumes and Prices / Revenues, Costs and Margins per Boe; annual 2025 column |
| `eog_gather_processing_cost` | 2134000000 USD | 2025-01-01 → 2025-12-31 | consolidated_reported_sales_cost_schedule | [原文摘录](../../../data/financial/objects/31/31c7a62023a11e7226fdfc5d16d2ce67fd12a01dfd7af1151a366479fdb6eadb.json)；Volumes and Prices / Revenues, Costs and Margins per Boe; annual 2025 column |
| `eog_gaap_ga_cost` | 820000000 USD | 2025-01-01 → 2025-12-31 | consolidated_reported_sales_cost_schedule | [原文摘录](../../../data/financial/objects/31/31c7a62023a11e7226fdfc5d16d2ce67fd12a01dfd7af1151a366479fdb6eadb.json)；Volumes and Prices / Revenues, Costs and Margins per Boe; annual 2025 column |
| `eog_production_other_tax` | 1234000000 USD | 2025-01-01 → 2025-12-31 | consolidated_reported_sales_cost_schedule | [原文摘录](../../../data/financial/objects/31/31c7a62023a11e7226fdfc5d16d2ce67fd12a01dfd7af1151a366479fdb6eadb.json)；Volumes and Prices / Revenues, Costs and Margins per Boe; annual 2025 column |
| `eog_sales_equivalent_volume` | 449800000.0 Boe | 2025-01-01 → 2025-12-31 | consolidated_reported_sales_cost_schedule | [原文摘录](../../../data/financial/objects/31/31c7a62023a11e7226fdfc5d16d2ce67fd12a01dfd7af1151a366479fdb6eadb.json)；Volumes and Prices / Revenues, Costs and Margins per Boe; annual 2025 column |
| `eog_reported_cash_operating_cost` | 10.28 USD_per_Boe | 2025-01-01 → 2025-12-31 | LOE_plus_GPT_plus_GA_excluding_production_tax | [原文摘录](../../../data/financial/objects/31/31c7a62023a11e7226fdfc5d16d2ce67fd12a01dfd7af1151a366479fdb6eadb.json)；Volumes and Prices / Revenues, Costs and Margins per Boe; annual 2025 column |

| 行业驱动 | 输入状态 | 可计算 | 缺少槽位 |
|---|---|---|---|
| `oil_gas_driver_1` | pending_input_binding | False | oil_gas_driver_1__input_1, oil_gas_driver_1__input_2 |
| `oil_gas_driver_2` | input_complete | False | 所选口径槽位齐备 |
| `oil_gas_driver_3` | pending_input_binding | False | oil_gas_driver_3__input_1, oil_gas_driver_3__input_2 |

[行业输入分表](../../metrics/driver-inputs/oil_gas.md)

## 5. 估值分层与交易策略

估值尚未评估，投资倾向和仓位为空。未启用未校准深跌阈值，单个行业观测不放行六步研究。

## 6. 核心催化剂与下行风险边界

待核对最新官方财报、行业驱动的缺失分子分母、同范围期间以及公司风险附注。事件发生日、概率和目标价没有完成取证，保持缺失。

观测快照：`data/financial/objects/47/47d4fb3f67a7483d781bc48ddd67e21830864f1f2350df2f44d607f14023d680.json`；台账快照：`data/financial/objects/34/349a1d951138465d09f7f643958ed1b3bfc865b78081b0e3c849d7bfcd40a5ba.json`。

本文件为证据组织档案，存在文档不等于完成深度分析。

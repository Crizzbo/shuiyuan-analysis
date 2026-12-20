# GE Vernova（NYSE:GEV）证据档案

## 1. 公司概况与证券标识

行业配置：`capital_goods`；市场：`US`。身份状态：候选映射，独立证券身份核验未完成。

## 2. 商业模式与核心护城河

仅依据已有行业指标选择研究方向；尚未完成公司护城河、业务分部与竞争优势专项论证，不生成未经验证的定性评级。

## 3. 通用财务健康体检（Generic Financial Metrics）

本档案未对无来源的硬编码财务数值做健康评级。收入、资产负债、现金流及摊薄口径需要独立正式财报输入。

## 4. 行业专属驱动指标与输入状态

| 原子事实 | 值与单位 | 期间 | 范围 | 项目内证据 |
|---|---|---|---|---|
| `company_new_orders` | 59300000000.0 USD | 2025-01-01 → 2025-12-31 | consolidated | [原文摘录](../../../data/financial/objects/e0/e01747fe6adf2a3a1bc043abfd8518b1117066ea4040e0b3855f98f5161cf623.json)；Full Year 2025 Highlights and segment descriptions; rounded billion USD |
| `company_order_period_revenue` | 38100000000.0 USD | 2025-01-01 → 2025-12-31 | consolidated | [原文摘录](../../../data/financial/objects/e0/e01747fe6adf2a3a1bc043abfd8518b1117066ea4040e0b3855f98f5161cf623.json)；Full Year 2025 Highlights and segment descriptions; rounded billion USD |
| `power_new_orders` | 32800000000.0 USD | 2025-01-01 → 2025-12-31 | power_segment | [原文摘录](../../../data/financial/objects/e0/e01747fe6adf2a3a1bc043abfd8518b1117066ea4040e0b3855f98f5161cf623.json)；Full Year 2025 Highlights and segment descriptions; rounded billion USD |
| `power_order_period_revenue` | 19800000000.0 USD | 2025-01-01 → 2025-12-31 | power_segment | [原文摘录](../../../data/financial/objects/e0/e01747fe6adf2a3a1bc043abfd8518b1117066ea4040e0b3855f98f5161cf623.json)；Full Year 2025 Highlights and segment descriptions; rounded billion USD |
| `wind_new_orders` | 7700000000.0 USD | 2025-01-01 → 2025-12-31 | wind_segment | [原文摘录](../../../data/financial/objects/e0/e01747fe6adf2a3a1bc043abfd8518b1117066ea4040e0b3855f98f5161cf623.json)；Full Year 2025 Highlights and segment descriptions; rounded billion USD |
| `wind_order_period_revenue` | 9100000000.0 USD | 2025-01-01 → 2025-12-31 | wind_segment | [原文摘录](../../../data/financial/objects/e0/e01747fe6adf2a3a1bc043abfd8518b1117066ea4040e0b3855f98f5161cf623.json)；Full Year 2025 Highlights and segment descriptions; rounded billion USD |
| `electrification_new_orders` | 19300000000.0 USD | 2025-01-01 → 2025-12-31 | electrification_segment | [原文摘录](../../../data/financial/objects/e0/e01747fe6adf2a3a1bc043abfd8518b1117066ea4040e0b3855f98f5161cf623.json)；Full Year 2025 Highlights and segment descriptions; rounded billion USD |
| `electrification_order_period_revenue` | 9600000000.0 USD | 2025-01-01 → 2025-12-31 | electrification_segment | [原文摘录](../../../data/financial/objects/e0/e01747fe6adf2a3a1bc043abfd8518b1117066ea4040e0b3855f98f5161cf623.json)；Full Year 2025 Highlights and segment descriptions; rounded billion USD |
| `company_backlog_rpo` | 150000000000 USD | 期末时点 → 2025-12-31 | consolidated_rpo | [原文摘录](../../../data/financial/objects/e0/e01747fe6adf2a3a1bc043abfd8518b1117066ea4040e0b3855f98f5161cf623.json)；Full Year 2025 Highlights and segment descriptions; rounded billion USD |

| 行业驱动 | 输入状态 | 可计算 | 缺少槽位 |
|---|---|---|---|
| `capital_goods_driver_1` | input_complete | True | 所选口径槽位齐备 |
| `capital_goods_driver_2` | partial_inputs | False | capital_goods_driver_2__input_2 |
| `capital_goods_driver_3` | pending_input_binding | False | capital_goods_driver_3__input_1, capital_goods_driver_3__input_2, capital_goods_driver_3__input_3 |

[行业输入分表](../../metrics/driver-inputs/capital_goods.md)

## 5. 估值分层与交易策略

估值尚未评估，投资倾向和仓位为空。未启用未校准深跌阈值，单个行业观测不放行六步研究。

## 6. 核心催化剂与下行风险边界

待核对最新官方财报、行业驱动的缺失分子分母、同范围期间以及公司风险附注。事件发生日、概率和目标价没有完成取证，保持缺失。

观测快照：`data/financial/objects/db/db1a41a793cd912640aa5897df833351e47b133ee30163a1ef402ee895f21b40.json`；台账快照：`data/financial/objects/79/794bfe9efbb3c6c1f35bc3634a928d0e37e8e6a44a6ceab0142c7b0b708957db.json`。

本文件为证据组织档案，存在文档不等于完成深度分析。

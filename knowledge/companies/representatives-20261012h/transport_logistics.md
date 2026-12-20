# Delta Air Lines（NYSE:DAL）证据档案

## 1. 公司概况与证券标识

行业配置：`transport_logistics`；市场：`US`。身份状态：候选映射，独立证券身份核验未完成。

## 2. 商业模式与核心护城河

仅依据已有行业指标选择研究方向；尚未完成公司护城河、业务分部与竞争优势专项论证，不生成未经验证的定性评级。

## 3. 通用财务健康体检（Generic Financial Metrics）

本档案未对无来源的硬编码财务数值做健康评级。收入、资产负债、现金流及摊薄口径需要独立正式财报输入。

## 4. 行业专属驱动指标与输入状态

| 原子事实 | 值与单位 | 期间 | 范围 | 项目内证据 |
|---|---|---|---|---|
| `annual_revenue_passenger_miles` | 249578000000 passenger_miles | 2025-01-01 → 2025-12-31 | consolidated_airline_passenger_traffic | [原文摘录](../../../data/financial/objects/93/937b67aca111dfe7b58175319096099db92b39a81e27cfd9a0f853eaf6f37d65.json)；Statistical Summary; annual 2025 column, not quarterly column |
| `annual_available_seat_miles` | 298045000000 seat_miles | 2025-01-01 → 2025-12-31 | consolidated_airline_passenger_capacity | [原文摘录](../../../data/financial/objects/93/937b67aca111dfe7b58175319096099db92b39a81e27cfd9a0f853eaf6f37d65.json)；Statistical Summary; annual 2025 column, not quarterly column |
| `annual_passenger_load_factor` | 0.84 ratio | 2025-01-01 → 2025-12-31 | consolidated_airline_passenger_traffic | [原文摘录](../../../data/financial/objects/93/937b67aca111dfe7b58175319096099db92b39a81e27cfd9a0f853eaf6f37d65.json)；Statistical Summary; annual 2025 column, not quarterly column |
| `annual_passenger_mile_yield` | 0.2074 USD_per_passenger_mile | 2025-01-01 → 2025-12-31 | consolidated_airline_passenger_revenue_yield | [原文摘录](../../../data/financial/objects/93/937b67aca111dfe7b58175319096099db92b39a81e27cfd9a0f853eaf6f37d65.json)；Statistical Summary; annual 2025 column, not quarterly column |

| 行业驱动 | 输入状态 | 可计算 | 缺少槽位 |
|---|---|---|---|
| `transport_logistics_driver_1` | input_complete | True | 所选口径槽位齐备 |
| `transport_logistics_driver_2` | pending_input_binding | False | transport_logistics_driver_2__input_1, transport_logistics_driver_2__input_2 |
| `transport_logistics_driver_3` | pending_input_binding | False | transport_logistics_driver_3__input_1, transport_logistics_driver_3__input_2 |

[行业输入分表](../../metrics/driver-inputs/transport_logistics.md)

## 5. 估值分层与交易策略

估值尚未评估，投资倾向和仓位为空。未启用未校准深跌阈值，单个行业观测不放行六步研究。

## 6. 核心催化剂与下行风险边界

待核对最新官方财报、行业驱动的缺失分子分母、同范围期间以及公司风险附注。事件发生日、概率和目标价没有完成取证，保持缺失。

观测快照：`data/financial/objects/a8/a83a1889403bb631423a0260786f8e725db92eb0ff02d0487f3a42186552c7b4.json`；台账快照：`data/financial/objects/f5/f5bb43102cd5a6f57d7f8ff4d6a878dab044f0f9f85f040fa95d18ba1e0b076d.json`。

本文件为证据组织档案，存在文档不等于完成深度分析。

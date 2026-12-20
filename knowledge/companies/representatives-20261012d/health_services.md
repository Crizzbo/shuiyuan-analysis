# HCA Healthcare（NYSE:HCA）证据档案

## 1. 公司概况与证券标识

行业配置：`health_services`；市场：`US`。身份状态：候选映射，独立证券身份核验未完成。

## 2. 商业模式与核心护城河

仅依据已有行业指标选择研究方向；尚未完成公司护城河、业务分部与竞争优势专项论证，不生成未经验证的定性评级。

## 3. 通用财务健康体检（Generic Financial Metrics）

本档案未对无来源的硬编码财务数值做健康评级。收入、资产负债、现金流及摊薄口径需要独立正式财报输入。

## 4. 行业专属驱动指标与输入状态

| 原子事实 | 值与单位 | 期间 | 范围 | 项目内证据 |
|---|---|---|---|---|
| `same_facility_admissions` | 2254279 admissions | 2025-01-01 → 2025-12-31 | same_facility | [原文摘录](../../../data/financial/objects/82/827a93fbcacd26318cf46747a09f6f08810795435b717691f3c06694712f0666.json)；Operating Statistics / Same Facility, annual 2025 column; annual consolidated income statement |
| `same_facility_equivalent_admissions` | 3987820 equivalent_admissions | 2025-01-01 → 2025-12-31 | same_facility | [原文摘录](../../../data/financial/objects/82/827a93fbcacd26318cf46747a09f6f08810795435b717691f3c06694712f0666.json)；Operating Statistics / Same Facility, annual 2025 column; annual consolidated income statement |
| `same_facility_revenue_per_equivalent_admission` | 18314 USD_per_equivalent_admission | 2025-01-01 → 2025-12-31 | same_facility | [原文摘录](../../../data/financial/objects/82/827a93fbcacd26318cf46747a09f6f08810795435b717691f3c06694712f0666.json)；Operating Statistics / Same Facility, annual 2025 column; annual consolidated income statement |
| `consolidated_salaries_benefits` | 32859000000 USD | 2025-01-01 → 2025-12-31 | consolidated_all_facilities | [原文摘录](../../../data/financial/objects/82/827a93fbcacd26318cf46747a09f6f08810795435b717691f3c06694712f0666.json)；Operating Statistics / Same Facility, annual 2025 column; annual consolidated income statement |
| `consolidated_healthcare_revenue` | 75600000000 USD | 2025-01-01 → 2025-12-31 | consolidated_all_facilities | [原文摘录](../../../data/financial/objects/82/827a93fbcacd26318cf46747a09f6f08810795435b717691f3c06694712f0666.json)；Operating Statistics / Same Facility, annual 2025 column; annual consolidated income statement |
| `reported_salaries_benefits_revenue_ratio` | 0.435 ratio | 2025-01-01 → 2025-12-31 | consolidated_all_facilities | [原文摘录](../../../data/financial/objects/82/827a93fbcacd26318cf46747a09f6f08810795435b717691f3c06694712f0666.json)；Operating Statistics / Same Facility, annual 2025 column; annual consolidated income statement |

| 行业驱动 | 输入状态 | 可计算 | 缺少槽位 |
|---|---|---|---|
| `health_services_driver_1` | partial_inputs | False | health_services_driver_1__input_2 |
| `health_services_driver_2` | pending_input_binding | False | health_services_driver_2__input_1, health_services_driver_2__input_2 |
| `health_services_driver_3` | input_complete | False | 所选口径槽位齐备 |

[行业输入分表](../../metrics/driver-inputs/health_services.md)

## 5. 估值分层与交易策略

估值尚未评估，投资倾向和仓位为空。未启用未校准深跌阈值，单个行业观测不放行六步研究。

## 6. 核心催化剂与下行风险边界

待核对最新官方财报、行业驱动的缺失分子分母、同范围期间以及公司风险附注。事件发生日、概率和目标价没有完成取证，保持缺失。

观测快照：`data/financial/objects/a4/a4f348496374b966627c05b50b0289152df9456d0ecba441dad2041f564adc2b.json`；台账快照：`data/financial/objects/41/41ee0860195d98e29bda9c2f05e5b2db82ecdc492ff9c98eeb8588ae0dfb5c0a.json`。

本文件为证据组织档案，存在文档不等于完成深度分析。

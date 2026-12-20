# Moderna（NASDAQ:MRNA）证据档案

## 1. 公司概况与证券标识

行业配置：`biotech`；市场：`US`。身份状态：候选映射，独立证券身份核验未完成。

## 2. 商业模式与核心护城河

仅依据已有行业指标选择研究方向；尚未完成公司护城河、业务分部与竞争优势专项论证，不生成未经验证的定性评级。

## 3. 通用财务健康体检（Generic Financial Metrics）

本档案未对无来源的硬编码财务数值做健康评级。收入、资产负债、现金流及摊薄口径需要独立正式财报输入。

## 4. 行业专属驱动指标与输入状态

| 原子事实 | 值与单位 | 期间 | 范围 | 项目内证据 |
|---|---|---|---|---|
| `mrna_cash_investments_reported` | 8100000000.0 USD | 期末时点 → 2025-12-31 | consolidated_cash_equivalents_and_investments | [原文摘录](../../../data/financial/objects/80/80eb83fad1d171c43680846687e1334d23d834514526ef458c4f1a28b1e10f63.json)；Cash Position paragraph, Dec.31 2025 actual, not 2026 outlook |
| `mrna_monthly_cash_burn_2025` | 200000000 USD | 2025-01-01 → 2025-12-31 | consolidated_cash_equivalents_and_investments | [原文摘录](../../../data/financial/objects/e9/e9522a029249e863e8b7d35a109fa3db4a3476b2e1af2648ebc80b5a5b7f158f.json)；Moderna Reports Fourth Quarter and Full Year 2025 Financial Results, Cash Runway and Burn Rate |
| `mrna_cash_runway_adjustments_2025` | 0 USD | 2025-01-01 → 2025-12-31 | consolidated_cash_equivalents_and_investments | [原文摘录](../../../data/financial/objects/e9/e9522a029249e863e8b7d35a109fa3db4a3476b2e1af2648ebc80b5a5b7f158f.json)；Moderna Reports Fourth Quarter and Full Year 2025 Financial Results, Cash Runway and Burn Rate |

| 行业驱动 | 输入状态 | 可计算 | 缺少槽位 |
|---|---|---|---|
| `biotech_driver_1` | pending_input_binding | False | biotech_driver_1__input_1, biotech_driver_1__input_2, biotech_driver_1__input_3, biotech_driver_1__input_4, biotech_driver_1__input_5 |
| `biotech_driver_2` | input_complete | True | 所选口径槽位齐备 |
| `biotech_driver_3` | pending_input_binding | False | biotech_driver_3__input_1, biotech_driver_3__input_2, biotech_driver_3__input_3, biotech_driver_3__input_4, biotech_driver_3__input_5 |

[行业输入分表](../../metrics/driver-inputs/biotech.md)

## 5. 估值分层与交易策略

估值尚未评估，投资倾向和仓位为空。未启用未校准深跌阈值，单个行业观测不放行六步研究。

## 6. 核心催化剂与下行风险边界

待核对最新官方财报、行业驱动的缺失分子分母、同范围期间以及公司风险附注。事件发生日、概率和目标价没有完成取证，保持缺失。

观测快照：`data/financial/objects/c3/c35f041b136b532ec3310ba8d52cdf130e0aded1b9e5726fe6521411dc271c96.json`；台账快照：`data/financial/objects/09/09ab149882d379b5433054e39c8392f963336e0345f4ad8f1f6136733d446882.json`。

本文件为证据组织档案，存在文档不等于完成深度分析。

# JPMorgan Chase（NYSE:JPM）证据档案

## 1. 公司概况与证券标识

行业配置：`banks`；市场：`US`。身份状态：候选映射，独立证券身份核验未完成。

## 2. 商业模式与核心护城河

仅依据已有行业指标选择研究方向；尚未完成公司护城河、业务分部与竞争优势专项论证，不生成未经验证的定性评级。

## 3. 通用财务健康体检（Generic Financial Metrics）

本档案未对无来源的硬编码财务数值做健康评级。收入、资产负债、现金流及摊薄口径需要独立正式财报输入。

## 4. 行业专属驱动指标与输入状态

| 原子事实 | 值与单位 | 期间 | 范围 | 项目内证据 |
|---|---|---|---|---|
| `jpm_managed_net_interest_income` | 95868000000 USD | 2025-01-01 → 2025-12-31 | firm_managed_tax_equivalent | [原文摘录](../../../data/financial/objects/42/42baa8a1e82c79809619213d8b6cf8e7a6c8a83fec002cc1a4b6c08b81c6d002.json)；2025 10-K net interest income/selected metrics/capital risk tables; footnote b for Q4 average LCR |
| `jpm_average_interest_earning_assets` | 3834359000000 USD | 2025-01-01 → 2025-12-31 | firm_managed_tax_equivalent | [原文摘录](../../../data/financial/objects/42/42baa8a1e82c79809619213d8b6cf8e7a6c8a83fec002cc1a4b6c08b81c6d002.json)；2025 10-K net interest income/selected metrics/capital risk tables; footnote b for Q4 average LCR |
| `jpm_managed_net_yield` | 0.0250 ratio | 2025-01-01 → 2025-12-31 | firm_managed_tax_equivalent | [原文摘录](../../../data/financial/objects/42/42baa8a1e82c79809619213d8b6cf8e7a6c8a83fec002cc1a4b6c08b81c6d002.json)；2025 10-K net interest income/selected metrics/capital risk tables; footnote b for Q4 average LCR |
| `jpm_firm_net_chargeoffs` | 9849000000 USD | 2025-01-01 → 2025-12-31 | firm_retained_loans | [原文摘录](../../../data/financial/objects/42/42baa8a1e82c79809619213d8b6cf8e7a6c8a83fec002cc1a4b6c08b81c6d002.json)；2025 10-K net interest income/selected metrics/capital risk tables; footnote b for Q4 average LCR |
| `jpm_firm_net_chargeoff_rate` | 0.0074 ratio | 2025-01-01 → 2025-12-31 | firm_retained_loans | [原文摘录](../../../data/financial/objects/42/42baa8a1e82c79809619213d8b6cf8e7a6c8a83fec002cc1a4b6c08b81c6d002.json)；2025 10-K net interest income/selected metrics/capital risk tables; footnote b for Q4 average LCR |
| `jpm_standardized_cet1` | 0.146 ratio | 期末时点 → 2025-12-31 | firm_standardized | [原文摘录](../../../data/financial/objects/42/42baa8a1e82c79809619213d8b6cf8e7a6c8a83fec002cc1a4b6c08b81c6d002.json)；2025 10-K net interest income/selected metrics/capital risk tables; footnote b for Q4 average LCR |
| `jpm_q4_average_lcr` | 1.11 ratio | 2025-10-01 → 2025-12-31 | firm_lcr_quarter_average | [原文摘录](../../../data/financial/objects/42/42baa8a1e82c79809619213d8b6cf8e7a6c8a83fec002cc1a4b6c08b81c6d002.json)；2025 10-K net interest income/selected metrics/capital risk tables; footnote b for Q4 average LCR |
| `jpm_firm_average_retained_loans_2025` | 1330946000000 USD | 2025-01-01 → 2025-12-31 | firm_retained_loans | [原文摘录](../../../data/financial/objects/8e/8e3c9f93db5504a764da21fef270b776b528130c8e2c7154197eb51a7755fcc5.json)；JPMorgan Chase & Co. Form 10-K for the Year Ended December 31, 2025, Selected Financial Data / Retained Loans Table |
| `jpm_nsfr_ratio_2025` | 1.16 ratio | 2025-10-01 → 2025-12-31 | firm_nsfr_ratio | [原文摘录](../../../data/financial/objects/06/06e21eb58e5d947e86a347627eafff4db3142eaf9474ed356271509b9cec2183.json)；JPMorgan Chase & Co. 2025 Form 10-K, Item 7 Management's Discussion and Analysis, Liquidity Risk Management - NSFR |

| 行业驱动 | 输入状态 | 可计算 | 缺少槽位 |
|---|---|---|---|
| `banks_driver_1` | input_complete | True | 所选口径槽位齐备 |
| `banks_driver_2` | input_complete | True | 所选口径槽位齐备 |
| `banks_driver_3` | input_complete | True | 所选口径槽位齐备 |

[行业输入分表](../../metrics/driver-inputs/banks.md)

## 5. 估值分层与交易策略

估值尚未评估，投资倾向和仓位为空。未启用未校准深跌阈值，单个行业观测不放行六步研究。

## 6. 核心催化剂与下行风险边界

待核对最新官方财报、行业驱动的缺失分子分母、同范围期间以及公司风险附注。事件发生日、概率和目标价没有完成取证，保持缺失。

观测快照：`data/financial/objects/c3/c35f041b136b532ec3310ba8d52cdf130e0aded1b9e5726fe6521411dc271c96.json`；台账快照：`data/financial/objects/09/09ab149882d379b5433054e39c8392f963336e0345f4ad8f1f6136733d446882.json`。

本文件为证据组织档案，存在文档不等于完成深度分析。

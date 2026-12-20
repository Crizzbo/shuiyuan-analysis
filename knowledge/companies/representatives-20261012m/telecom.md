# Verizon（NYSE:VZ）证据档案

## 1. 公司概况与证券标识

行业配置：`telecom`；市场：`US`。身份状态：候选映射，独立证券身份核验未完成。

## 2. 商业模式与核心护城河

仅依据已有行业指标选择研究方向；尚未完成公司护城河、业务分部与竞争优势专项论证，不生成未经验证的定性评级。

## 3. 通用财务健康体检（Generic Financial Metrics）

本档案未对无来源的硬编码财务数值做健康评级。收入、资产负债、现金流及摊薄口径需要独立正式财报输入。

## 4. 行业专属驱动指标与输入状态

| 原子事实 | 值与单位 | 期间 | 范围 | 项目内证据 |
|---|---|---|---|---|
| `vz_annual_total_capex` | 17000000000.0 USD | 2025-01-01 → 2025-12-31 | consolidated_total_capex | [原文摘录](../../../data/financial/objects/27/2761c03d567092211093e4e1d0decb3961522afb5a3533bced9252f7d6bad978.json)；Annual cash flow and capital expenditure paragraph |
| `vz_total_postpaid_phone_churn_q4` | 0.0102 ratio | 2025-10-01 → 2025-12-31 | total_wireless_retail_postpaid_phone | [原文摘录](../../../data/financial/objects/db/db2008deee36299b265dc4e1305311fdaf8119fb0f82d444bf1b754f184925d3.json)；官方4Q25财务补充表第10页，Total Wireless Operating and Financial Statistics，3 Mos. Ended 12/31/25列；完整PDF已下载 |
| `vz_core_prepaid_arpu_q4` | 32.90 USD_per_connection | 2025-10-01 → 2025-12-31 | core_prepaid_excludes_safelink | [原文摘录](../../../data/financial/objects/db/db2008deee36299b265dc4e1305311fdaf8119fb0f82d444bf1b754f184925d3.json)；官方4Q25财务补充表第10页，Total Wireless Operating and Financial Statistics，3 Mos. Ended 12/31/25列；完整PDF已下载 |
| `vz_q4_postpaid_phone_disconnects` | 769284 connections | 2025-10-01 → 2025-12-31 | total_wireless_retail_postpaid_phone | [原文摘录](../../../data/financial/objects/80/80604ab6ce364bb46ba7ef7060103b1b48dc17c8d4fb49de183a9238e6c81d1b.json)；Verizon Delivers Strong 2025 Results, Wireless Postpaid Phone Disconnects and Average Connections Walk |
| `vz_q4_postpaid_phone_average_connections` | 75420000 connections | 2025-10-01 → 2025-12-31 | total_wireless_retail_postpaid_phone | [原文摘录](../../../data/financial/objects/80/80604ab6ce364bb46ba7ef7060103b1b48dc17c8d4fb49de183a9238e6c81d1b.json)；Verizon Delivers Strong 2025 Results, Wireless Postpaid Phone Disconnects and Average Connections Walk |

| 行业驱动 | 输入状态 | 可计算 | 缺少槽位 |
|---|---|---|---|
| `telecom_driver_1` | pending_input_binding | False | telecom_driver_1__input_1, telecom_driver_1__input_2, telecom_driver_1__input_3 |
| `telecom_driver_2` | input_complete | True | 所选口径槽位齐备 |
| `telecom_driver_3` | pending_input_binding | False | telecom_driver_3__input_1, telecom_driver_3__input_2, telecom_driver_3__input_3 |

[行业输入分表](../../metrics/driver-inputs/telecom.md)

## 5. 估值分层与交易策略

估值尚未评估，投资倾向和仓位为空。未启用未校准深跌阈值，单个行业观测不放行六步研究。

## 6. 核心催化剂与下行风险边界

待核对最新官方财报、行业驱动的缺失分子分母、同范围期间以及公司风险附注。事件发生日、概率和目标价没有完成取证，保持缺失。

观测快照：`data/financial/objects/c3/c35f041b136b532ec3310ba8d52cdf130e0aded1b9e5726fe6521411dc271c96.json`；台账快照：`data/financial/objects/09/09ab149882d379b5433054e39c8392f963336e0345f4ad8f1f6136733d446882.json`。

本文件为证据组织档案，存在文档不等于完成深度分析。

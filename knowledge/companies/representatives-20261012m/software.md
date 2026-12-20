# Datadog（NASDAQ:DDOG）证据档案

## 1. 公司概况与证券标识

行业配置：`software`；市场：`US`。身份状态：候选映射，独立证券身份核验未完成。

## 2. 商业模式与核心护城河

仅依据已有行业指标选择研究方向；尚未完成公司护城河、业务分部与竞争优势专项论证，不生成未经验证的定性评级。

## 3. 通用财务健康体检（Generic Financial Metrics）

本档案未对无来源的硬编码财务数值做健康评级。收入、资产负债、现金流及摊薄口径需要独立正式财报输入。

## 4. 行业专属驱动指标与输入状态

| 原子事实 | 值与单位 | 期间 | 范围 | 项目内证据 |
|---|---|---|---|---|
| `ddog_annual_sbc_expense` | 750671000 USD | 2025-01-01 → 2025-12-31 | consolidated | [原文摘录](../../../data/financial/objects/e8/e859e3b67c7fc16eeba46924c6bba7acb305b97a19f987ee89cdfef3a252269f.json)；Condensed Statements / SBC reconciliation; annual 2025 column, in thousands |
| `ddog_weighted_diluted_eps_shares` | 363471000 shares | 2025-01-01 → 2025-12-31 | consolidated | [原文摘录](../../../data/financial/objects/e8/e859e3b67c7fc16eeba46924c6bba7acb305b97a19f987ee89cdfef3a252269f.json)；Condensed Statements / SBC reconciliation; annual 2025 column, in thousands |
| `ddog_actual_shares_outstanding_ye24` | 342118782 shares | 2024-01-01 → 2024-12-31 | class_a_and_b_actual_shares_outstanding | [原文摘录](../../../data/financial/objects/75/75b11651c9a4b5075bbb6a703aa7d3f6de6c461da5bba54bcd7db943c987940c.json)；Datadog, Inc. Form 10-K for the Year Ended December 31, 2024, Item 8 Consolidated Balance Sheets and Statements of Operations |
| `ddog_annual_sbc_expense_2024` | 570336000 USD | 2024-01-01 → 2024-12-31 | consolidated | [原文摘录](../../../data/financial/objects/75/75b11651c9a4b5075bbb6a703aa7d3f6de6c461da5bba54bcd7db943c987940c.json)；Datadog, Inc. Form 10-K for the Year Ended December 31, 2024, Item 8 Consolidated Balance Sheets and Statements of Operations |
| `ddog_weighted_diluted_eps_shares_2024` | 358636000 shares | 2024-01-01 → 2024-12-31 | consolidated | [原文摘录](../../../data/financial/objects/75/75b11651c9a4b5075bbb6a703aa7d3f6de6c461da5bba54bcd7db943c987940c.json)；Datadog, Inc. Form 10-K for the Year Ended December 31, 2024, Item 8 Consolidated Balance Sheets and Statements of Operations |

| 行业驱动 | 输入状态 | 可计算 | 缺少槽位 |
|---|---|---|---|
| `software_driver_1` | pending_input_binding | False | software_driver_1__input_1, software_driver_1__input_2 |
| `software_driver_2` | pending_input_binding | False | software_driver_2__input_1, software_driver_2__input_2, software_driver_2__input_3 |
| `software_driver_3` | input_complete | True | 所选口径槽位齐备 |

[行业输入分表](../../metrics/driver-inputs/software.md)

## 5. 估值分层与交易策略

估值尚未评估，投资倾向和仓位为空。未启用未校准深跌阈值，单个行业观测不放行六步研究。

## 6. 核心催化剂与下行风险边界

待核对最新官方财报、行业驱动的缺失分子分母、同范围期间以及公司风险附注。事件发生日、概率和目标价没有完成取证，保持缺失。

观测快照：`data/financial/objects/c3/c35f041b136b532ec3310ba8d52cdf130e0aded1b9e5726fe6521411dc271c96.json`；台账快照：`data/financial/objects/09/09ab149882d379b5433054e39c8392f963336e0345f4ad8f1f6136733d446882.json`。

本文件为证据组织档案，存在文档不等于完成深度分析。

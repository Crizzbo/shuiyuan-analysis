# Tokyo Electron（TYO:8035）证据档案

## 1. 公司概况与证券标识

行业配置：`semi_equipment`；市场：`JP`。身份状态：候选映射，独立证券身份核验未完成。

## 2. 商业模式与核心护城河

仅依据已有行业指标选择研究方向；尚未完成公司护城河、业务分部与竞争优势专项论证，不生成未经验证的定性评级。

## 3. 通用财务健康体检（Generic Financial Metrics）

本档案未对无来源的硬编码财务数值做健康评级。收入、资产负债、现金流及摊薄口径需要独立正式财报输入。

## 4. 行业专属驱动指标与输入状态

| 原子事实 | 值与单位 | 期间 | 范围 | 项目内证据 |
|---|---|---|---|---|
| `tel_annual_net_sales_fy24` | 1830500000000 JPY | 2023-04-01 → 2024-03-31 | consolidated_net_sales_fy24 | [原文摘录](../../../data/financial/objects/00/00e9fe39c25de53cc7150ae5ac71e50df93f5031f8f4a3914d3fb6252d2264cd.json)；Tokyo Electron Financial Results for the Fiscal Year Ended March 31, 2024, Consolidated Financial Results |
| `tel_annual_new_orders_fy24` | 1848200000000 JPY | 2023-04-01 → 2024-03-31 | consolidated_net_sales_fy24 | [原文摘录](../../../data/financial/objects/29/290159e93041ff4a41a2cc26e0000d3aa2a9a4af185924150a80ce69c551ed77.json)；Tokyo Electron Limited Financial Report for Fiscal Year Ended March 31, 2024, Orders and Net Sales Walk |

| 行业驱动 | 输入状态 | 可计算 | 缺少槽位 |
|---|---|---|---|
| `semi_equipment_driver_1` | input_complete | True | 所选口径槽位齐备 |
| `semi_equipment_driver_2` | pending_input_binding | False | semi_equipment_driver_2__input_1, semi_equipment_driver_2__input_2 |
| `semi_equipment_driver_3` | pending_input_binding | False | semi_equipment_driver_3__input_1, semi_equipment_driver_3__input_2, semi_equipment_driver_3__input_3 |

[行业输入分表](../../metrics/driver-inputs/semi_equipment.md)

## 5. 估值分层与交易策略

估值尚未评估，投资倾向和仓位为空。未启用未校准深跌阈值，单个行业观测不放行六步研究。

## 6. 核心催化剂与下行风险边界

待核对最新官方财报、行业驱动的缺失分子分母、同范围期间以及公司风险附注。事件发生日、概率和目标价没有完成取证，保持缺失。

观测快照：`data/financial/objects/c3/c35f041b136b532ec3310ba8d52cdf130e0aded1b9e5726fe6521411dc271c96.json`；台账快照：`data/financial/objects/09/09ab149882d379b5433054e39c8392f963336e0345f4ad8f1f6136733d446882.json`。

本文件为证据组织档案，存在文档不等于完成深度分析。

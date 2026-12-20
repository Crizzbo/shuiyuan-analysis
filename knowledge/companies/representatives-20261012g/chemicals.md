# Dow（NYSE:DOW）证据档案

## 1. 公司概况与证券标识

行业配置：`chemicals`；市场：`US`。身份状态：候选映射，独立证券身份核验未完成。

## 2. 商业模式与核心护城河

仅依据已有行业指标选择研究方向；尚未完成公司护城河、业务分部与竞争优势专项论证，不生成未经验证的定性评级。

## 3. 通用财务健康体检（Generic Financial Metrics）

本档案未对无来源的硬编码财务数值做健康评级。收入、资产负债、现金流及摊薄口径需要独立正式财报输入。

## 4. 行业专属驱动指标与输入状态

| 原子事实 | 值与单位 | 期间 | 范围 | 项目内证据 |
|---|---|---|---|---|
| `dow_psp_segment_net_sales_2024` | 21776000000 USD | 2024-01-01 → 2024-12-31 | packaging_and_specialty_plastics_segment | [原文摘录](../../../data/financial/objects/c0/c0c9f04e2c2958b9c75c2a8921d54ac48cab38dea9d8a658c576936acfd36408.json)；Dow Inc. Form 10-K for the Fiscal Year Ended December 31, 2024, Item 7 MD&A Segment Results |

| 行业驱动 | 输入状态 | 可计算 | 缺少槽位 |
|---|---|---|---|
| `chemicals_driver_1` | partial_inputs | False | chemicals_driver_1__input_2, chemicals_driver_1__input_3 |
| `chemicals_driver_2` | pending_input_binding | False | chemicals_driver_2__input_1, chemicals_driver_2__input_2 |
| `chemicals_driver_3` | pending_input_binding | False | chemicals_driver_3__input_1, chemicals_driver_3__input_2 |

[行业输入分表](../../metrics/driver-inputs/chemicals.md)

## 5. 估值分层与交易策略

估值尚未评估，投资倾向和仓位为空。未启用未校准深跌阈值，单个行业观测不放行六步研究。

## 6. 核心催化剂与下行风险边界

待核对最新官方财报、行业驱动的缺失分子分母、同范围期间以及公司风险附注。事件发生日、概率和目标价没有完成取证，保持缺失。

观测快照：`data/financial/objects/8a/8a3233d3a8a5e3dddf342f849e7ee2202a6880b95b271ff25657312b1c271767.json`；台账快照：`data/financial/objects/a0/a08435181e14ecbd8ce706ef9625ad80405853c53a98ee7f9a56a1b83a7ef1fc.json`。

本文件为证据组织档案，存在文档不等于完成深度分析。

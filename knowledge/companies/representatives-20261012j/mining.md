# Freeport-McMoRan（NYSE:FCX）证据档案

## 1. 公司概况与证券标识

行业配置：`mining`；市场：`US`。身份状态：候选映射，独立证券身份核验未完成。

## 2. 商业模式与核心护城河

仅依据已有行业指标选择研究方向；尚未完成公司护城河、业务分部与竞争优势专项论证，不生成未经验证的定性评级。

## 3. 通用财务健康体检（Generic Financial Metrics）

本档案未对无来源的硬编码财务数值做健康评级。收入、资产负债、现金流及摊薄口径需要独立正式财报输入。

## 4. 行业专属驱动指标与输入状态

| 原子事实 | 值与单位 | 期间 | 范围 | 项目内证据 |
|---|---|---|---|---|
| `fcx_copper_average_realized_price_2024` | 4.21 USD_per_pound | 2024-01-01 → 2024-12-31 | consolidated_copper_sales_2024 | [原文摘录](../../../data/financial/objects/19/199450b01d4d60a8db6f9d2d8de8e9225f14ca12d9d8e03fd795e4ade8d1dfbe.json)；Freeport-McMoRan Reports Fourth-Quarter and Year-End 2024 Results, Summary Operating Data |
| `fcx_consolidated_copper_sales_volume_2024` | 4100000000 pounds | 2024-01-01 → 2024-12-31 | consolidated_copper_sales_2024 | [原文摘录](../../../data/financial/objects/55/55956fc84056fb957061b78f39c990586f29f2215d9c8a1e1d4bdc3e924f3d2c.json)；Freeport-McMoRan Reports Fourth-Quarter and Year-End 2024 Results, Summary Operating Data |

| 行业驱动 | 输入状态 | 可计算 | 缺少槽位 |
|---|---|---|---|
| `mining_driver_1` | input_complete | True | 所选口径槽位齐备 |
| `mining_driver_2` | pending_input_binding | False | mining_driver_2__input_1, mining_driver_2__input_2 |
| `mining_driver_3` | pending_input_binding | False | mining_driver_3__input_1, mining_driver_3__input_2 |

[行业输入分表](../../metrics/driver-inputs/mining.md)

## 5. 估值分层与交易策略

估值尚未评估，投资倾向和仓位为空。未启用未校准深跌阈值，单个行业观测不放行六步研究。

## 6. 核心催化剂与下行风险边界

待核对最新官方财报、行业驱动的缺失分子分母、同范围期间以及公司风险附注。事件发生日、概率和目标价没有完成取证，保持缺失。

观测快照：`data/financial/objects/be/bef784362db506c53f056e45ec284eaeffd4aafa7e4f2ab44d56329ec425daca.json`；台账快照：`data/financial/objects/a8/a8c9f68d3010f457715df6e1a5417adb8f811ab1c411bd75e25e2de4c018f37e.json`。

本文件为证据组织档案，存在文档不等于完成深度分析。

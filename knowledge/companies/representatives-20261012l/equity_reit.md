# Prologis（NYSE:PLD）证据档案

## 1. 公司概况与证券标识

行业配置：`equity_reit`；市场：`US`。身份状态：候选映射，独立证券身份核验未完成。

## 2. 商业模式与核心护城河

仅依据已有行业指标选择研究方向；尚未完成公司护城河、业务分部与竞争优势专项论证，不生成未经验证的定性评级。

## 3. 通用财务健康体检（Generic Financial Metrics）

本档案未对无来源的硬编码财务数值做健康评级。收入、资产负债、现金流及摊薄口径需要独立正式财报输入。

## 4. 行业专属驱动指标与输入状态

| 原子事实 | 值与单位 | 期间 | 范围 | 项目内证据 |
|---|---|---|---|---|
| `cash_same_store_noi_growth` | 0.057 ratio | 2025-10-01 → 2025-12-31 | prologis_share_cash_same_store_noi | [原文摘录](../../../data/financial/objects/f1/f1d3e930a8c5a681fea4de926fe64fc032dfafeef9d0c08efe98b26d52cd0c2c.json)；OPERATING PERFORMANCE, 4Q25; Owned & Managed versus Prologis Share |
| `owned_managed_average_occupancy` | 0.953 ratio | 2025-10-01 → 2025-12-31 | owned_and_managed_operating_portfolio_average | [原文摘录](../../../data/financial/objects/f1/f1d3e930a8c5a681fea4de926fe64fc032dfafeef9d0c08efe98b26d52cd0c2c.json)；OPERATING PERFORMANCE, 4Q25; Owned & Managed versus Prologis Share |
| `owned_managed_end_occupancy` | 0.958 ratio | 期末时点 → 2025-12-31 | owned_and_managed_operating_portfolio_period_end | [原文摘录](../../../data/financial/objects/f1/f1d3e930a8c5a681fea4de926fe64fc032dfafeef9d0c08efe98b26d52cd0c2c.json)；OPERATING PERFORMANCE, 4Q25; Owned & Managed versus Prologis Share |
| `pld_q4_same_store_cash_noi` | 1281000000 USD | 2025-10-01 → 2025-12-31 | prologis_share_cash_same_store_noi | [原文摘录](../../../data/financial/objects/ed/edf83371eb019919c9c214206249c9d43aadd91b6429dafb2b774ba9514ffd82.json)；Prologis, Inc. Supplemental Information, 4Q25 Operating Performance, Same Store Analysis (Prologis Share) |

| 行业驱动 | 输入状态 | 可计算 | 缺少槽位 |
|---|---|---|---|
| `equity_reit_driver_1` | input_complete | True | 所选口径槽位齐备 |
| `equity_reit_driver_2` | pending_input_binding | False | equity_reit_driver_2__input_1, equity_reit_driver_2__input_2 |
| `equity_reit_driver_3` | pending_input_binding | False | equity_reit_driver_3__input_1, equity_reit_driver_3__input_2, equity_reit_driver_3__input_3, equity_reit_driver_3__input_4, equity_reit_driver_3__input_5, equity_reit_driver_3__input_6 |

[行业输入分表](../../metrics/driver-inputs/equity_reit.md)

## 5. 估值分层与交易策略

估值尚未评估，投资倾向和仓位为空。未启用未校准深跌阈值，单个行业观测不放行六步研究。

## 6. 核心催化剂与下行风险边界

待核对最新官方财报、行业驱动的缺失分子分母、同范围期间以及公司风险附注。事件发生日、概率和目标价没有完成取证，保持缺失。

观测快照：`data/financial/objects/16/16f5f74e8ca9934fccbea1c6154428dc64b61c719275096f6a2c5ec6d9f0e388.json`；台账快照：`data/financial/objects/77/7769728efd03e001478555b02d2d75948aa51e442375d157c8590451b827850a.json`。

本文件为证据组织档案，存在文档不等于完成深度分析。

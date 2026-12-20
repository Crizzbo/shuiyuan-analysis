# Chubb（NYSE:CB）证据档案

## 1. 公司概况与证券标识

行业配置：`insurance`；市场：`US`。身份状态：候选映射，独立证券身份核验未完成。

## 2. 商业模式与核心护城河

仅依据已有行业指标选择研究方向；尚未完成公司护城河、业务分部与竞争优势专项论证，不生成未经验证的定性评级。

## 3. 通用财务健康体检（Generic Financial Metrics）

本档案未对无来源的硬编码财务数值做健康评级。收入、资产负债、现金流及摊薄口径需要独立正式财报输入。

## 4. 行业专属驱动指标与输入状态

| 原子事实 | 值与单位 | 期间 | 范围 | 项目内证据 |
|---|---|---|---|---|
| `reported_pc_combined_ratio` | 0.812 ratio | 2025-10-01 → 2025-12-31 | company_property_and_casualty_reported_includes_cats_and_prior_development | [原文摘录](../../../data/financial/objects/75/75841bc63d1fc63aef356fecb6bbdc277df39456225f451d56e1ab664b69ea89.json)；Fourth quarter 2025 results highlights |
| `favorable_prior_period_reserve_development` | 268000000 USD | 2025-10-01 → 2025-12-31 | issuer_reported_favorable_prior_period_development_positive_is_favorable | [原文摘录](../../../data/financial/objects/75/75841bc63d1fc63aef356fecb6bbdc277df39456225f451d56e1ab664b69ea89.json)；Fourth quarter 2025 results highlights |
| `cb_pc_loss_ratio_q4` | 0.543 ratio | 2025-10-01 → 2025-12-31 | group_pc_excludes_life_includes_cats_ppd_crop_derivatives | [原文摘录](../../../data/financial/objects/12/12b7c2a0e4ed894ef51cc69f20b6e3073f154d6ad8976c642de2195e2e87a40a.json)；Summary Consolidated Financial Data: P&C combined ratio rows, first numeric column Q4 2025; Regulation G combined-ratio definition |
| `cb_pc_acquisition_ratio_q4` | 0.189 ratio | 2025-10-01 → 2025-12-31 | group_pc_excludes_life_includes_cats_ppd_crop_derivatives | [原文摘录](../../../data/financial/objects/12/12b7c2a0e4ed894ef51cc69f20b6e3073f154d6ad8976c642de2195e2e87a40a.json)；Summary Consolidated Financial Data: P&C combined ratio rows, first numeric column Q4 2025; Regulation G combined-ratio definition |
| `cb_pc_admin_ratio_q4` | 0.080 ratio | 2025-10-01 → 2025-12-31 | group_pc_excludes_life_includes_cats_ppd_crop_derivatives | [原文摘录](../../../data/financial/objects/12/12b7c2a0e4ed894ef51cc69f20b6e3073f154d6ad8976c642de2195e2e87a40a.json)；Summary Consolidated Financial Data: P&C combined ratio rows, first numeric column Q4 2025; Regulation G combined-ratio definition |
| `cb_pc_combined_ratio_q4` | 0.812 ratio | 2025-10-01 → 2025-12-31 | group_pc_excludes_life_includes_cats_ppd_crop_derivatives | [原文摘录](../../../data/financial/objects/12/12b7c2a0e4ed894ef51cc69f20b6e3073f154d6ad8976c642de2195e2e87a40a.json)；Summary Consolidated Financial Data: P&C combined ratio rows, first numeric column Q4 2025; Regulation G combined-ratio definition |

| 行业驱动 | 输入状态 | 可计算 | 缺少槽位 |
|---|---|---|---|
| `insurance_driver_1` | input_complete | True | 所选口径槽位齐备 |
| `insurance_driver_2` | input_complete | True | 所选口径槽位齐备 |
| `insurance_driver_3` | pending_input_binding | False | insurance_driver_3__input_1, insurance_driver_3__input_2, insurance_driver_3__input_3, insurance_driver_3__input_4 |

[行业输入分表](../../metrics/driver-inputs/insurance.md)

## 5. 估值分层与交易策略

估值尚未评估，投资倾向和仓位为空。未启用未校准深跌阈值，单个行业观测不放行六步研究。

## 6. 核心催化剂与下行风险边界

待核对最新官方财报、行业驱动的缺失分子分母、同范围期间以及公司风险附注。事件发生日、概率和目标价没有完成取证，保持缺失。

观测快照：`data/financial/objects/93/93e9a979f1d1980b7880fb5f051fa224974f7ce553ac0fe9d1d466c0e658297b.json`；台账快照：`data/financial/objects/bd/bd84fac828753d9dabd600c1eb43a8282437c16f4460025349bc2fa3e0cd2538.json`。

本文件为证据组织档案，存在文档不等于完成深度分析。

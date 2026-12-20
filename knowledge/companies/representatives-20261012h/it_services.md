# Accenture（NYSE:ACN）证据档案

## 1. 公司概况与证券标识

行业配置：`it_services`；市场：`US`。身份状态：候选映射，独立证券身份核验未完成。

## 2. 商业模式与核心护城河

仅依据已有行业指标选择研究方向；尚未完成公司护城河、业务分部与竞争优势专项论证，不生成未经验证的定性评级。

## 3. 通用财务健康体检（Generic Financial Metrics）

本档案未对无来源的硬编码财务数值做健康评级。收入、资产负债、现金流及摊薄口径需要独立正式财报输入。

## 4. 行业专属驱动指标与输入状态

| 原子事实 | 值与单位 | 期间 | 范围 | 项目内证据 |
|---|---|---|---|---|
| `acn_annual_new_bookings` | 84540000000.00 USD | 2025-09-01 → 2026-08-31 | consolidated | [原文摘录](../../../data/financial/objects/b4/b4e74ba81e9956746c0d587bffed1d84a789d24a1be80c21d4e0bec5553551ff.json)；Official FY2026 results PDF, page 4, annual bookings and revenues |
| `acn_consulting_new_bookings` | 40860000000.00 USD | 2025-09-01 → 2026-08-31 | consulting | [原文摘录](../../../data/financial/objects/b4/b4e74ba81e9956746c0d587bffed1d84a789d24a1be80c21d4e0bec5553551ff.json)；Official FY2026 results PDF, page 4, annual bookings and revenues |
| `acn_managed_new_bookings` | 43670000000.00 USD | 2025-09-01 → 2026-08-31 | managed_services | [原文摘录](../../../data/financial/objects/b4/b4e74ba81e9956746c0d587bffed1d84a789d24a1be80c21d4e0bec5553551ff.json)；Official FY2026 results PDF, page 4, annual bookings and revenues |

| 行业驱动 | 输入状态 | 可计算 | 缺少槽位 |
|---|---|---|---|
| `it_services_driver_1` | pending_input_binding | False | it_services_driver_1__input_1, it_services_driver_1__input_2 |
| `it_services_driver_2` | input_complete | True | 所选口径槽位齐备 |
| `it_services_driver_3` | pending_input_binding | False | it_services_driver_3__input_1, it_services_driver_3__input_2 |

[行业输入分表](../../metrics/driver-inputs/it_services.md)

## 5. 估值分层与交易策略

估值尚未评估，投资倾向和仓位为空。未启用未校准深跌阈值，单个行业观测不放行六步研究。

## 6. 核心催化剂与下行风险边界

待核对最新官方财报、行业驱动的缺失分子分母、同范围期间以及公司风险附注。事件发生日、概率和目标价没有完成取证，保持缺失。

观测快照：`data/financial/objects/a8/a83a1889403bb631423a0260786f8e725db92eb0ff02d0487f3a42186552c7b4.json`；台账快照：`data/financial/objects/f5/f5bb43102cd5a6f57d7f8ff4d6a878dab044f0f9f85f040fa95d18ba1e0b076d.json`。

本文件为证据组织档案，存在文档不等于完成深度分析。

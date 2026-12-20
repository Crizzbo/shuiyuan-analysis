# EOG 资源（NYSE:EOG）公司数据与取证缺口

旧版硬编码财务、估值区间和评级已撤销。本版不是完整深度研究。

## 1. 公司标识与研究范围

候选标识：US:EOG。显示名称来自原文件目录，独立证券身份和分类核验仍需完成。
本版已移除旧报告的模板假事实、未经登记财报和自动买入建议。制作日期不是原始财务日期。

## 2. 已核对的公司原始数据

1. 原油凝析油综合实现售价：65.63 USD_per_Bbl；期间 2025-01-01 至 2025-12-31；范围 composite_crude_condensate。
使用限制：按产品单独保存；套保排除规则待完整脚注核对，不代替收入和销售量输入
2. 天然气综合实现售价：3.02 USD_per_Mcf；期间 2025-01-01 至 2025-12-31；范围 composite_natural_gas。
使用限制：Mcf 不是 MMBtu；套保口径待完整脚注核对
3. 租赁及井运营成本：1675000000 USD；期间 2025-01-01 至 2025-12-31；范围 consolidated_reported_sales_cost_schedule。
使用限制：分别保存成本项目；现金性、生产税归属及开采范围待核，不自动求和为开采现金成本
4. 集输加工运输成本：2134000000 USD；期间 2025-01-01 至 2025-12-31；范围 consolidated_reported_sales_cost_schedule。
使用限制：分别保存成本项目；现金性、生产税归属及开采范围待核，不自动求和为开采现金成本
5. GAAP 管理费用：820000000 USD；期间 2025-01-01 至 2025-12-31；范围 consolidated_reported_sales_cost_schedule。
使用限制：分别保存成本项目；现金性、生产税归属及开采范围待核，不自动求和为开采现金成本
6. 非所得税税费：1234000000 USD；期间 2025-01-01 至 2025-12-31；范围 consolidated_reported_sales_cost_schedule。
使用限制：分别保存成本项目；现金性、生产税归属及开采范围待核，不自动求和为开采现金成本
7. 成本表油当量销售量：449800000.0 Boe；期间 2025-01-01 至 2025-12-31；范围 consolidated_reported_sales_cost_schedule。
使用限制：销售量不能替代储量表含实物权益产量；是否匹配开采成本待核
8. 报告单位现金运营成本：10.28 USD_per_Boe；期间 2025-01-01 至 2025-12-31；范围 LOE_plus_GPT_plus_GA_excluding_production_tax。
使用限制：公司定义包括管理费但排除生产税，与项目单位开采现金成本并非自动等价

## 3. 商业模式与行业驱动

行业观测见上表；尚未完成业务分部、护城河、供应商与客户结构的逐项取证。
报告比例和公式分子分母分别记录；公司库存不替代渠道库存，ARPA不替代ARPU。

## 4. 财务质量与风险

ROE需要同范围净利润与平均权益；存货周转需要匹配的平均存货和销售成本。缺失时不计算。
没有债务到期表、合同利率和受限现金证据，不宣称无偿付风险或固定低息债券占比。

## 5. 估值、假设与行动条件

未完成现金流正常化、股数/稀释及行业模型验证，本版估值和投资评级为空。
不把FCF默认为FCFF；不把CAPM股权成本命名为WACC；不输出未经校准的安全边际买入线。

## 6. 下一步取证与复核

最新完整三表与匹配股数
业务分部、行业归属与竞争证据
库存/账期原始分子分母与公司风险附注
债务期限、利率、受限现金、再融资压力输入
全周期现金流、估值模型及显式情景假设

## 7. 原文来源与可追溯位置

https://investors.eogresources.com/2026-02-24-EOG-Resources-Reports-Fourth-Quarter-and-Full-Year-2025-Results-Announces-2026-Capital-Plan
定位：Volumes and Prices / Revenues, Costs and Margins per Boe; annual 2025 column
本地证据：data/catalog/objects/31/31c7a62023a11e7226fdfc5d16d2ce67fd12a01dfd7af1151a366479fdb6eadb.blob


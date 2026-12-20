# 摩根大通（NYSE:JPM）公司数据与取证缺口

旧版硬编码财务、估值区间和评级已撤销。本版不是完整深度研究。

## 1. 公司标识与研究范围

候选标识：US:JPM。显示名称来自原文件目录，独立证券身份和分类核验仍需完成。
本版已移除旧报告的模板假事实、未经登记财报和自动买入建议。制作日期不是原始财务日期。

## 2. 已核对的公司原始数据

1. 年度税当量管理口径净利息收入：95868000000 USD；期间 2025-01-01 至 2025-12-31；范围 firm_managed_tax_equivalent。
使用限制：管理税当量口径而非 GAAP 报告口径；分母使用同表生息资产
2. 年度平均生息资产：3834359000000 USD；期间 2025-01-01 至 2025-12-31；范围 firm_managed_tax_equivalent。
使用限制：不是期末总资产，也不是剔除 Markets 资产
3. 年度管理口径净息收益率：0.0250 ratio；期间 2025-01-01 至 2025-12-31；范围 firm_managed_tax_equivalent。
使用限制：完全税当量口径；取整披露比例
4. 年度全集团净核销额：9849000000 USD；期间 2025-01-01 至 2025-12-31；范围 firm_retained_loans。
使用限制：匹配平均留存贷款分母待补；不能使用批发业务单独分母
5. 年度全集团净核销率：0.0074 ratio；期间 2025-01-01 至 2025-12-31；范围 firm_retained_loans。
使用限制：报告比例；平均留存贷款原始输入尚缺
6. 期末集团标准法 CET1 比率：0.146 ratio；期间 期末时点 至 2025-12-31；范围 firm_standardized。
使用限制：标准法集团而非银行子公司或高级法；风险资产及资本分子待补
7. 第四季度平均流动性覆盖率：1.11 ratio；期间 2025-10-01 至 2025-12-31；范围 firm_lcr_quarter_average。
使用限制：脚注限定第四季度平均，不能登记为全年平均；NSFR 实际值仍缺
8. 摩根大通 2025 全年全集团平均留存贷款：1330946000000 USD；期间 2025-01-01 至 2025-12-31；范围 firm_retained_loans。
使用限制：全财年合并全集团平均留存贷款（1,330,946 million USD）；与全集团净核销额完全同口径同期间
9. 摩根大通 2025 年末全集团净稳定资金比率 NSFR：1.16 ratio；期间 2025-10-01 至 2025-12-31；范围 firm_nsfr_ratio。
使用限制：2025 年末全集团净稳定资金比率 NSFR（116%）；巴塞尔 III 监管流动性指标，与标准化 CET1 14.6% 同年末截面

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

https://www.sec.gov/Archives/edgar/data/19617/000162828026008131/jpm-20251231.htm
定位：2025 10-K net interest income/selected metrics/capital risk tables; footnote b for Q4 average LCR
本地证据：data/catalog/objects/42/42baa8a1e82c79809619213d8b6cf8e7a6c8a83fec002cc1a4b6c08b81c6d002.blob
https://www.sec.gov/Archives/edgar/data/19617/000162828026008131/jpm-20251231.htm
定位：JPMorgan Chase & Co. Form 10-K for the Year Ended December 31, 2025, Selected Financial Data / Retained Loans Table
本地证据：data/catalog/objects/8e/8e3c9f93db5504a764da21fef270b776b528130c8e2c7154197eb51a7755fcc5.blob
https://www.sec.gov/Archives/edgar/data/19617/000162828026008131/jpm-20251231.htm
定位：JPMorgan Chase & Co. 2025 Form 10-K, Item 7 Management's Discussion and Analysis, Liquidity Risk Management - NSFR
本地证据：data/catalog/objects/06/06e21eb58e5d947e86a347627eafff4db3142eaf9474ed356271509b9cec2183.blob


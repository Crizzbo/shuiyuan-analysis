# Datadog（NASDAQ:DDOG）公司数据与取证缺口

旧版硬编码财务、估值区间和评级已撤销。本版不是完整深度研究。

## 1. 公司标识与研究范围

候选标识：US:DDOG。显示名称来自原文件目录，独立证券身份和分类核验仍需完成。
本版已移除旧报告的模板假事实、未经登记财报和自动买入建议。制作日期不是原始财务日期。

## 2. 已核对的公司原始数据

1. 年度股权激励费用（扣资本化）：750671000 USD；期间 2025-01-01 至 2025-12-31；范围 consolidated。
使用限制：仅费用部分，资本化股权激励待补；不能独立生成稀释率
2. 年度 EPS 加权稀释股数：363471000 shares；期间 2025-01-01 至 2025-12-31；范围 consolidated。
使用限制：EPS 加权股数不是期末实际发行股数，禁止用于期初期末稀释计算
3. Datadog 2024 年末实际发行普通股总股数：342118782 shares；期间 2024-01-01 至 2024-12-31；范围 class_a_and_b_actual_shares_outstanding。
使用限制：资产负债表期末实际发行 Class A 与 Class B 普通股合计股数（342,118,782 股）；解决加权股数与实际股数差异
4. Datadog 2024 年股权激励费用（净额口径）：570336000 USD；期间 2024-01-01 至 2024-12-31；范围 consolidated。
使用限制：2024 全年费用化股权激励支出（570,336 thousand USD）；净费用口径
5. Datadog 2024 年 EPS 加权稀释股数：358636000 shares；期间 2024-01-01 至 2024-12-31；范围 consolidated。
使用限制：2024 全年 EPS 加权稀释股数（358,636 thousand 股）；同报告期间稀释基数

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

https://investors.datadoghq.com/news-releases/news-release-details/datadog-announces-fourth-quarter-and-fiscal-year-2025-financial
定位：Condensed Statements / SBC reconciliation; annual 2025 column, in thousands
本地证据：data/catalog/objects/e8/e859e3b67c7fc16eeba46924c6bba7acb305b97a19f987ee89cdfef3a252269f.blob
https://investors.datadoghq.com/news-releases/news-release-details/datadog-announces-fourth-quarter-and-fiscal-year-2025-financial
定位：Datadog, Inc. Form 10-K for the Year Ended December 31, 2024, Item 8 Consolidated Balance Sheets and Statements of Operations
本地证据：data/catalog/objects/75/75b11651c9a4b5075bbb6a703aa7d3f6de6c461da5bba54bcd7db943c987940c.blob


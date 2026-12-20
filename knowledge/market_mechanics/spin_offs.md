# 分拆上市：母公司把子公司股票分给股东

> 分拆公告时母公司平均小幅上涨。完成后，不符合原指数标准的新公司会在正常交易首日被指数剔除，跟踪基金随之卖出；这种卖压是否压低股价，研究结论不一。期权一般不改行权价，而是把子公司股票并入合约交割内容。

整理日期：2026-12-20。本卡片只收用浏览器打开原文核对过的说法。下面的数字都是研究或官方资料报告的数，本系统还没有用自己的历史样本校准，不能当作交易阈值。

## 为什么会影响股价

- 分拆（spin-off）是母公司把子公司的股票按比例直接分给自己的股东，之后两家分开上市、分开估值。研究发现，分拆规模越大、税务或监管上越有利、越能让业务更聚焦的，公告时涨得越多。
- 新公司的规模、行业、分红等特征常与母公司不同。按固定风格投资或受投资范围限制的机构，有理由在分拆后卖掉新公司的股票。
- 指数规则带来一笔时间点明确的卖盘：标普道琼斯指数自 2015-10-01 起，把新公司先以零价格加入母公司所在的全部指数，等新公司正常交易后，不符合标准的再剔除，跟踪这些指数的基金按理随之卖出。

## 时间线：从公告到指数剔除

| 节点 | 内容 |
|---|---|
| 公告 | 母公司宣布分拆计划、分派比例。计划可能推迟、修改或取消 |
| 登记日 | 当天在册的母公司股东获得子公司股票 |
| 预发行交易 | 期权行业协会的例子：从登记日起到除权日之前，子公司股票以带“WI”的代码按“预发行”（when-issued）方式交易；同一期间母公司股票附“交股凭证”（due bill）交易，卖出者要把随后分到的子公司股票交给买方 |
| 派发日 | 子公司股票派到股东账户 |
| 除权日 | 美国规则：分派价值达到母公司股价 25% 及以上的，除权日为派发日之后的第一个营业日。从这天起，母公司股价不再包含子公司的价值 |
| 期权调整日 | 一般与除权日相同 |
| 指数加入 | 标普：除权日前一天收盘后，新公司以零价格加入母公司所在的所有指数 |
| 指数剔除 | 标普：新公司如果不符合某个指数的标准，在它正常交易的第一天按主板收盘价剔除。本卡片的推论：跟踪基金的卖盘因此集中在这一天收盘 |

标普的规则见 2015 年公告，之后细则可能有调整，以标普现行方法论为准（本卡片没有打开现行方法论）。

## 研究怎么说

“超额收益”指扣除大盘或对照组同期涨跌后多出来的部分。

| 研究 | 结论 |
|---|---|
| Veld 与 Veld-Merkoulova，《分拆创造价值：实证综述》，《国际管理评论杂志》2009 年第 11 卷第 4 期 | 汇总 26 项分拆公告事件研究：公告期平均超额收益 3.02%。规模大、税务或监管有利、提高业务聚焦的更高；后来真正完成的分拆，公告收益反而低于没完成的。早期研究发现的分拆后长期跑赢，在用更精细统计方法的后期研究里不再出现 |
| McConnell、Ozbilgin 与 Wahal，《事前看分拆》，《商业杂志》2001 年第 74 卷第 2 期 | 先转述：Cusatis 等人（1993）报告 1965～1988 年分拆后有大幅正超额收益。本文用 1989～1995 年样本事前检验：与对方用的配对公司基准、三因子模型比，策略跑不赢；与规模和账面市值比配对的组合比，通常跑赢。作者认为分拆后的长期收益不足以否定市场有效 |
| Brown 与 Brooke，《机构需求与价格压力：以分拆为例》，《金融分析师杂志》1993 年第 49 卷第 5 期 | 1980-01 至 1990-04 的 74 个上市分拆：新公司股价起初的下跌与机构卖出的程度显著相关，机构大宗交易造成的波动最大；这种卖压是暂时的 |
| Abarbanell、Bushee 与 Raedy，《机构投资者偏好与价格压力：以分拆为例》，《商业杂志》2003 年第 76 卷第 2 期 | 机构确实因为投资风格和受托限制在分拆后调仓；但总体上这种交易与母公司、子公司在分拆前后的异常价格变动无关，与“机构卖出会造成短期压价”的说法不一致 |

两项关于卖压的研究结论相反：前者样本较早、只有 74 个，后者认为总体看不到压价。分拆后的长期跑赢，也是早期研究有、后期研究没有。

## 对期权持有者意味着什么

- 影响集中在三个时点：公告日（母公司平均有小幅正超额收益，是多项研究的平均数）；除权日（母公司股价不再包含子公司价值，期权同时调整）；新公司正常交易首日（指数剔除按当天收盘价执行）。
- 期权怎么调整（期权行业协会的说明，个案由交易所和 OCC 代表组成的调整小组决定）：合约张数、行权价、乘数一般不变，代码加数字；每张合约的交割内容变成 100 股母公司加上按分派比例计算的子公司股票。调整后合约的报价同时反映两只股票的价格。
- 有些情况下，调整后的非标准合约会与标准的 100 股合约并存；同一行权价出现两个不同代码，两者价格可能差很多。看到“定价异常”的合约，先查是否调整过。
- 卖压是否真的压低新公司股价，研究结论不一致，不能认定一定会有短期下跌。
- 新公司直接进入母公司所在指数的（见下例），这笔被动卖盘就不存在。

## 实例：通用电气分拆 GE Vernova（2024 年）

| 日期 | 节点 | 说明 |
|---|---|---|
| 2024-03-27 | 标普公告 | GE Vernova 将于 2024-04-02 开盘前加入标普 500，取代 Dentsply Sirona；母公司改名 GE Aerospace，继续留在标普 500 和标普 100 |
| 2024-03-28 | OCC 第 54398 号备忘录 | 2024-04-02 起，GE 期权代码改为 GE1；行权价、合约张数不变，乘数仍为 100；每张交割 100 股 GE Aerospace 加 25 股 GE Vernova；两只股票的结算分配比例为 80% 和 20% |
| 2024-04-02 | 分拆完成、期权调整生效 | 新公司直接留在标普 500，跟踪标普 500 的基金不需要卖出它 |

对照：标普 2025-06-25 公告，Fortive 分拆出的 Ralliant 加入标普小盘 600（取代 Wolfspeed），而 Fortive 留在标普 500。本卡片的推论（未经标普当次公告确认）：按 2015 年规则，Ralliant 会先以零价格进入标普 500，正常交易首日因不符合标准被剔除，跟踪标普 500 的基金在那一天卖出，跟踪小盘 600 的基金则买入。

本卡片没有收录这些事件期间的股价数字。

## 怎么核实

- 母公司公告：分派比例、登记日、派发日、预发行交易的起止日期。
- 指数公司公告：新公司去哪个指数、母公司是否留下、剔除日期。
- OCC 信息备忘录（各期权交易所会转载）：新的交割内容、代码、生效日。
- 新公司正常交易首日的收盘竞价成交量，以及之后几天是否回升。

## 原文来源

2026-12-20 用浏览器打开以下原文核对：

| 发布方 | 标题 | 发布日期 | 地址 | 支持哪部分 |
|---|---|---|---|---|
| 斯特灵大学机构知识库（论文摘要页） | Value creation through spin-offs: A review of the empirical evidence | 2009-12 | `https://dspace.stir.ac.uk/handle/1893/1813` | 公告收益、长期收益 |
| 经济学文献索引 RePEc | Spin-Offs, Ex Ante（摘要页） | 2001 | `https://ideas.repec.org/a/ucp/jnlbus/v74y2001i2p245-80.html` | 长期收益之争 |
| 特许金融分析师协会 | Institutional Demand and Security Price Pressure: The Case of Corporate Spinoffs（摘要页） | 1993-09-01 | `https://rpc.cfainstitute.org/research/financial-analysts-journal/1993/institutional-demand-and-security-price-pressure-the-case-of-corporate-spinoffs` | 机构卖压 |
| 经济学文献索引 RePEc | Institutional Investor Preferences and Price Pressure: The Case of Corporate Spin-Offs（摘要页） | 2003 | `https://ideas.repec.org/a/ucp/jnlbus/v76y2003i2p233-262.html` | 机构卖压（相反结论） |
| 标普道琼斯指数 | S&P Dow Jones Indices Announces Change in Treatment of Spin-Offs in U.S. Indices | 2015-09-14 | `https://press.spglobal.com/2015-09-14-S-P-Dow-Jones-Indices-Announces-Change-in-Treatment-of-Spin-Offs-in-U-S-Indices` | 零价格加入、首日剔除 |
| 标普道琼斯指数 | GE Vernova and Solventum Set to Join S&P 500; Dentsply Sirona to Join S&P MidCap 400; Others to Join S&P SmallCap 600 | 2024-03-27 | `https://press.spglobal.com/2024-03-27-GE-Vernova-and-Solventum-Set-to-Join-S-P-500-Dentsply-Sirona-to-Join-S-P-MidCap-400-Others-to-Join-S-P-SmallCap-600` | GE 实例 |
| 标普道琼斯指数 | Ralliant Set to Join S&P SmallCap 600 | 2025-06-25 | `https://press.spglobal.com/2025-06-25-Ralliant-Set-to-Join-S-P-SmallCap-600` | 对照例 |
| MIAX 期权交易所（转载 OCC 第 54398 号备忘录） | General Electric Company – Distribution and Name Change | 2024-03-28 | `https://www.miaxglobal.com/sites/default/files/alert-files/GE_Dist_Symbol_NameChange_54398.pdf` | GE 期权调整 |
| 期权行业协会 OIC（OCC 设立的投资者教育机构） | Splits, Mergers, Spinoffs & Bankruptcies（常见问题） | 2026 | `https://www.optionseducation.org/referencelibrary/faq/splits-mergers-spinoffs-bankruptcies` | 期权调整、预发行与交股凭证、调整合约识别 |
| SEC 投资者教育网站 investor.gov | Ex-Dividend Dates: When Are You Entitled to Stock and Cash Dividends | 2026 | `https://www.investor.gov/introduction-investing/investing-basics/glossary/ex-dividend-dates-when-are-you-entitled-stock-and` | 分拆股票的除权日 |
| 美国金融业监管局 FINRA | Rule 11140. Transactions in Securities "Ex-Dividend," "Ex-Rights" or "Ex-Warrants" | 2024-05-28 | `https://www.finra.org/rules-guidance/rulebooks/finra-rules/11140` | 25% 规则 |

发布日期写“2026”的页面本身没有标发布日期，记的是本次核对年份；FINRA 规则记的是最近一次修订的生效日。

没打开、因此没收录的：Cusatis、Miles 与 Woolridge 1993 年的原始研究（经济学文献索引没有摘要，宾州州立大学的摘要页拒绝访问，本卡片只引用后续论文对它的转述）；标普现行《股票指数政策与做法》方法论（未打开，2015 年之后的细则变化未核）；纳斯达克指数关于分拆处理的征询结果文件（未打开）；Fortive 分拆当次标普关于 Ralliant 进出标普 500 的具体操作公告（未找到）。

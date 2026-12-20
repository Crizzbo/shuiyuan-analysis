# 分红与除息日：股价下调与看涨期权提前行权

> 从除息日起买入就拿不到这次分红，股价当天通常下调，但研究发现平均跌幅小于分红。美股 2024-05-28 起除息日一般就是登记日；深度价内看涨期权的提前行权集中在除息日前一天。

整理日期：2026-12-20。本卡片只收用浏览器打开原文核对过的说法。下面的数字都是研究或官方资料报告的数，本系统还没有用自己的历史样本校准，不能当作交易阈值。

## 为什么会影响股价

- 除息日之前买入的人能拿到这次分红，除息日及以后买入的拿不到。日本交易所集团的说明是：除息日的股价会下调相当于分红的金额。
- 普通的季度分红事先公告，期权和股票价格里通常已经考虑到它。期权清算公司（OCC）一般不为普通分红调整期权，理由正是普通分红可能已经计入买卖双方的预期。
- 大额分红规则不同：相当于股价 25% 及以上的，除息日推迟到派息日之后的第一个营业日；SEC 投资者网站提示，大额分红时股价可能在除息日下跌相当于分红的金额。

## 时间线：美国（2024-05-28 起成交后一个营业日结算）

美国股票结算周期 2017 年起是成交后两个营业日，2024-05-28 起改为一个营业日。

| 节点 | 内容 |
|---|---|
| 宣布日 | 公司公布分红金额、登记日、派息日 |
| 最后一个含息交易日 | 除息日的前一个营业日。这天买入可以拿到分红 |
| 除息日 | 登记日是营业日的，除息日就是登记日；登记日不是营业日的，取前一个营业日。这天起买入拿不到分红，卖出的人仍拿得到 |
| 登记日 | 公司按当天的股东名册确定谁收分红 |
| 派息日 | 现金到账 |
| 大额现金分红 | 相当于股价 25% 及以上：除息日为派息日之后的第一个营业日 |
| 股票股利（包括分拆子公司的股票） | 除息日一般为股票派发之后的第一个营业日；在此之前卖出的人要把随后到账的新股交给买方（附“交股凭证”，due bill） |

## 时间线：日本

| 节点 | 内容 |
|---|---|
| 结算周期 | 2019-07-16 成交的交易起，东京证券交易所等改为成交后第 2 个营业日交割 |
| 除息日（日本称“配当落”） | 登记日（权利确定日）的前一个营业日起，按不含分红的方式交易；当天股价下调相当于分红的金额 |
| 最后一个含权交易日 | 由此推算为登记日之前第 2 个营业日 |
| 3 月期决算集中 | 东京证券交易所统计：2026 年 3 月期决算、截至 5 月 31 日已公布股东大会日期的上市公司（内国公司）共 2,142 家 |

本卡片的推论（未经官方确认）：3 月期决算公司数量多，它们的期末分红和股东优待的登记日多半在 3 月末，中期分红多在 9 月末，所以 3 月、9 月月末前后除息、除权集中。交易所对分红登记日分布的统计，本卡片没有找到。

## 研究怎么说

| 研究 | 结论 |
|---|---|
| Frank 与 Jagannathan，《为什么股价跌得比分红少》，《金融经济学杂志》1998 年第 47 卷第 2 期 | 香港（分红和资本利得都不征税）：平均分红 0.12 港元，除息日平均只跌 0.06 港元。和美国一样跌得比分红少，作者用交易微观结构而不是税来解释 |
| Paudel、Silveri 与 Wu，《纳斯达克除息日表现》，《金融经济评论》2020 年第 38 卷第 2 期 | 纳斯达克上市公司除息日平均跌幅也小于分红，而且比现有理论预测的小得多；税的解释、短线交易的解释都得不到支持 |
| Hao、Kalay 与 Mayhew，《期权市场的除息日套利》，《金融研究评论》2010 年第 23 卷第 1 期 | 除息日前，相当一部分本应行权的看涨期权没有行权，期权卖方因此意外获利；短线交易者用一套复杂交易拿走其中很大部分，使最后一个含息交易日的期权成交量大增，成交量与流动性的常规关系被扭曲 |
| Pool、Stoll 与 Whaley，《看涨期权未行权》，《金融市场杂志》2008 年第 11 卷第 1 期（据作者所在学院新闻稿） | 1996-01 至 2006-06，季度分红至少 1 美分的股票：一半以上应在除息日前一天行权的深度价内看涨期权没有行权，涉及金额超过 4.91 亿美元，这部分钱几乎全被套利者拿走 |
| Huang、Rhee、Suzuki 与 Yasutake，《投资者看重股东优待吗》，《银行与金融杂志》2022 年第 143 卷 | 日本：有股东优待的股票在优待权利落日前后显著下跌，成交活跃；跌幅大于优待的估计成本 |

各研究的共同点是“平均跌幅小于分红”，但原因说法不一（税、交易微观结构、投资者心理），没有定论。

## 对期权持有者意味着什么

- 影响集中在两个日子：最后一个含息交易日（提前行权和被指派集中在这天）和除息日开盘（股价下调）。
- 普通分红：只要是按惯例定期派发的，不论金额大小，OCC 一般都算普通分红，不调整期权。所以除息日股价下调对看涨期权不利、对看跌期权有利，但这一下调事先可知，通常已在期权价格里。
- 特别分红：每股不到 0.125 美元的一般不调整；更大且被认定不属普通分红的，OCC 逐案决定是否调整，要看当次公告。
- 看涨期权持有人：只有在除息日之前行权，才拿得到这次分红。当分红大于期权剩余的时间价值时，深度价内看涨期权在除息日前一天行权更划算；研究显示很多持有人错过了这一点（1996～2006 年的数据）。
- 看涨期权卖方：除息日临近时被指派的可能性上升；被指派的卖方（不论有没有持股）要交出股票并承担这次分红。
- 日本股票：最后一个含权交易日是登记日之前第 2 个营业日，比美国现行规则早一天。

## 怎么核实

- 公司公告：分红金额、登记日、派息日，是否属于特别分红、是否达到股价的 25%。
- 交易所公布的除息日（美国现行规则下一般等于登记日）。
- OCC 是否针对这次分红发布调整备忘录。
- 深度价内看涨期权：除息日前一天的未平仓量与第二天的变化，可看出有多少被行权。
- 日本：登记日与交易所营业日历，倒推最后一个含权交易日。

## 原文来源

2026-12-20 用浏览器打开以下原文核对：

| 发布方 | 标题 | 发布日期 | 地址 | 支持哪部分 |
|---|---|---|---|---|
| SEC 投资者教育网站 investor.gov | Ex-Dividend Dates: When Are You Entitled to Stock and Cash Dividends | 2026 | `https://www.investor.gov/introduction-investing/investing-basics/glossary/ex-dividend-dates-when-are-you-entitled-stock-and` | 美国时间线、大额分红、股票股利 |
| SEC 投资者教育与倡导办公室 | New "T+1" Settlement Cycle – What Investors Need To Know: Investor Bulletin | 2024-03-27 | `https://www.investor.gov/introduction-investing/general-resources/news-alerts/alerts-bulletins/investor-bulletins/new-t1-settlement-cycle-what-investors-need-know-investor-bulletin` | 结算周期改为一天 |
| 美国金融业监管局 FINRA | Rule 11140. Transactions in Securities "Ex-Dividend," "Ex-Rights" or "Ex-Warrants" | 2024-05-28 | `https://www.finra.org/rules-guidance/rulebooks/finra-rules/11140` | 除息日规则、25% 规则 |
| 期权行业协会 OIC（OCC 设立的投资者教育机构） | Options Exercise（常见问题） | 2026 | `https://www.optionseducation.org/referencelibrary/faq/options-exercise` | 行权才能拿分红、卖方被指派 |
| 美国联邦公报（OCC 向 SEC 提交的规则修订公告） | Notice of Filing of Proposed Rule Change by The Options Clearing Corporation Concerning Adjustments to Cleared Contracts | 2025-10-01 | `https://www.federalregister.gov/d/2025-19099` | 普通分红不调整、0.125 美元门槛 |
| 经济学文献索引 RePEc | Why do stock prices drop by less than the value of the dividend? Evidence from a country without taxes（摘要页） | 1998 | `https://ideas.repec.org/a/eee/jfinec/v47y1998i2p161-188.html` | 研究数字 |
| 经济学文献索引 RePEc | Nasdaq ex-day behavior: An out-of-sample test（摘要页） | 2020 | `https://ideas.repec.org/a/wly/revfec/v38y2020i2p405-420.html` | 研究结论 |
| 经济学文献索引 RePEc | Ex-dividend Arbitrage in Option Markets（摘要页） | 2010 | `https://ideas.repec.org/a/oup/rfinst/v23y2010i1p271-303.html` | 提前行权 |
| 范德堡大学（作者所在学院新闻稿） | Retail investors losing big bucks by failing to exercise call options, Vanderbilt research shows | 2008-02-26 | `https://news.vanderbilt.edu/2008/02/26/retail-investors-losing-big-bucks-by-failing-to-exercise-call-options-vanderbilt-research-shows-58253/` | 提前行权研究数字 |
| 日本交易所集团 | 株式等の決済期間短縮化（T+2化） | 2024-07-05 | `https://www.jpx.co.jp/equities/clearing-settlement/tplus2-settlement-cycle/index.html` | 日本结算周期 |
| 日本交易所集团 | 用語集：権利落 | 2026 | `https://www.jpx.co.jp/glossary/ka/134.html` | 日本除权日 |
| 日本交易所集团 | 用語集：配当落 | 2026 | `https://www.jpx.co.jp/glossary/ha/351.html` | 日本除息日与股价下调 |
| 东京证券交易所 | 2026年3月期決算会社の定時株主総会開催日の集計結果について | 2026-06-05 | `https://www.jpx.co.jp/news/1021/20260605-01.html` | 3 月期决算公司数 |
| 经济学文献索引 RePEc | Do investors value shareholder perks? Evidence from Japan（摘要页） | 2022 | `https://ideas.repec.org/a/eee/jbfina/v143y2022ics0378426622001716.html` | 股东优待 |

发布日期写“2026”的页面本身没有标发布日期，记的是本次核对年份；FINRA 规则记的是最近一次修订的生效日；日本交易所集团结算周期页面记的是页面更新日。联邦公报里的 OCC 文件是规则修订提案，本卡片只引用其中对现行规则的描述。Pool 等人的数字来自作者所在学院的新闻稿，论文摘要页未能打开。

没打开、因此没收录的：Pool、Stoll 与 Whaley 论文的 SSRN 摘要页（安全验证拒绝访问）和期刊出版社页面（未获准访问）；Elton 与 Gruber 1970 年关于除息日与税率的研究（摘要页没有摘要）；德国经济学图书馆的书目页（机器人验证，未通过）。

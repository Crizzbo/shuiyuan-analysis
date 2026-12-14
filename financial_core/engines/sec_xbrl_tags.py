"""SEC EDGAR US-GAAP / IFRS / DEI 标准 XBRL 科目优先级标签表 (Layer 1: financial_core).

从 sec_edgar_collector 剥离的权威 XBRL 标签优先级字典，按报表精确程度降序排列。
"""

from typing import Any, Callable, Dict, NamedTuple, Optional, Sequence, Tuple

REVENUE_TAGS: Tuple[str, ...] = (
    "Revenues",
    "RevenuesNetOfInterestExpense",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "SalesRevenueNet",
    "SalesRevenueGoodsNet",
    "TotalRevenuesAndOtherIncome",
    "Revenue",
    "RevenueFromContractsWithCustomers",
    "RevenueFromSaleOfGoods",
    "RevenueAndOperatingIncome",
    "OperatingRevenue",
    "InterestAndDividendIncomeOperating",
    "InterestIncomeExpenseNet",
    "InterestIncomeOperating",
)

OPERATING_EXPENSES_TAGS: Tuple[str, ...] = (
    "CostsAndExpenses",
    "OperatingExpenses",
    "OperatingCostsAndExpenses",
    "CostAndExpenses",
    "TotalOperatingExpenses",
)

COGS_TAGS: Tuple[str, ...] = (
    "CostOfGoodsAndServicesSold",
    "CostOfRevenue",
    "CostOfGoodsSold",
    "CostOfSales",
)

# 只申报“营业成本（不含折旧摊销）”的公司（餐饮、矿业、部分硬件）：常规科目缺失时才用，毛利率比常规口径偏高，须注明
COGS_EXCL_DA_TAGS: Tuple[str, ...] = (
    "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization",
    "CostOfGoodsSoldExcludingDepreciationDepletionAndAmortization",
)
COGS_BASIS_EXCL_DA = "EXCLUDING_DEPRECIATION_AND_AMORTIZATION"
# 公司只列示毛利、不单列营业成本时，营业成本按恒等式“营业收入 − 毛利”得出（同一报告期、同一币种）
GROSS_PROFIT_TAGS: Tuple[str, ...] = ("GrossProfit",)
COGS_BASIS_FROM_GROSS_PROFIT = "REVENUE_MINUS_GROSS_PROFIT"
# 出租型公司（如公寓房地产信托）的租金收入单列在租赁准则科目下，不在客户合同收入里
CONTRACT_REVENUE_TAGS: Tuple[str, ...] = (
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
)
LESSOR_LEASE_INCOME_TAGS: Tuple[str, ...] = (
    "OperatingLeaseLeaseIncome",
    "OperatingLeasesIncomeStatementLeaseRevenue",
)
REVENUE_BASIS_CONTRACT_PLUS_LEASE = "CONTRACT_REVENUE_PLUS_LEASE_INCOME"
# 本年营业成本科目停用、改报“营业成本与费用”：往年两科目同数时才视为同一行接着用（各公司含义不一，有的是全部经营费用）
OPERATING_COSTS_SAME_LINE_TAGS: Tuple[str, ...] = ("OperatingCostsAndExpenses",)
COGS_BASIS_SAME_LINE_OPERATING_COSTS = "SAME_LINE_REPORTED_AS_OPERATING_COSTS"
# SEC 汇总数据只有分段成本时：营业成本取年报利润表页面摘录的分段成本合计（见 sec_filing_cost_excerpts）
COGS_BASIS_FILING_STATEMENT_EXCERPT = "FILING_STATEMENT_EXCERPT_SEGMENT_SUM"

OP_INCOME_TAGS: Tuple[str, ...] = (
    "OperatingIncomeLoss",
    "ProfitLossFromOperatingActivities",
    "OperatingProfit",
    "OperatingIncome",
    "ProfitLossBeforeTax",
)

NET_INCOME_TAGS: Tuple[str, ...] = (
    "NetIncomeLoss",
    "ProfitLoss",
    "ProfitLossAttributableToOwnersOfParent",
    "ProfitLossFromContinuingOperations",
)

CFO_TAGS: Tuple[str, ...] = (
    "NetCashProvidedByUsedInOperatingActivities",
    "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    "CashFlowsFromUsedInOperatingActivities",
)

CAPEX_TAGS: Tuple[str, ...] = (
    "PaymentsToAcquirePropertyPlantAndEquipment",
    "PaymentsToAcquireProductiveAssets",
    "PaymentsToAcquirePropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAsset",
    "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
    "PurchaseOfPropertyPlantAndEquipmentAndIntangibleAssets",
)

# 资本开支的补充科目：上面的主科目在当期都没有数时才用，输出里注明用的是哪些科目。
# 先看分项科目：同一份年报里这些是现金流量表上不同的行（如油气资产 + 其他固定资产），同一天有数的相加；
# 分项都没有，再用“购建减处置”的净额科目。
CAPEX_COMPONENT_TAGS: Tuple[str, ...] = (
    "PaymentsToAcquireOilAndGasPropertyAndEquipment",
    "PaymentsToAcquireOtherPropertyPlantAndEquipment",
    "PaymentsForCapitalImprovements",
    "PaymentsToAcquireOtherProductiveAssets",
    "PaymentsForSoftware",
)
# 分项都没有时，按顺序取第一个有数的单项科目（油气开发投入、国际准则下含无形资产的购建），最后才用净额科目
CAPEX_SINGLE_TAGS: Tuple[str, ...] = (
    "PaymentsToAcquireMachineryAndEquipment",
    "PaymentsToAcquireOilAndGasProperty",
    "PaymentsToExploreAndDevelopOilAndGasProperties",
    "PurchaseOfPropertyPlantAndEquipmentIntangibleAssetsOtherThanGoodwillInvestmentPropertyAndOtherNoncurrentAssets",
    "PaymentsForProceedsFromProductiveAssets",
)


# 现金流量表的资本开支用公司自定义科目（SEC 汇总数据里没有）时，最后才用分部披露的“长期资产增加额”合计。
# 2021 年以来 639 组两者都有的年报里，87% 与现金流量表资本开支相差不到 5%，中位数相同；
# 它按权责发生制统计（含已购未付），个别公司偏高。开关见 config/valuation_params.json financial_basis.capex_from_segment_additions
CAPEX_SEGMENT_ADDITIONS_TAG = "SegmentExpenditureAdditionToLongLivedAssets"


def fallback_capex(value_of: Callable[[Tuple[str, ...]], Optional[float]],
                   use_segment_additions: bool = False,
                   extra_tags: Sequence[str] = ()) -> Tuple[Optional[float], Optional[str]]:
    """主科目没有数时的资本开支：value_of(科目组) 返回同一报表日的数或 None。返回（金额，所用科目）。
    extra_tags（config financial_basis.capex_extra_fallback_tags）排在最后，按顺序取第一个有正数的。"""
    parts = [(tag, value_of((tag,))) for tag in CAPEX_COMPONENT_TAGS]
    parts = [(tag, abs(v)) for tag, v in parts if v is not None]
    if parts:
        return sum(v for _, v in parts), "+".join(tag for tag, _ in parts)
    for tag in CAPEX_SINGLE_TAGS:
        v = value_of((tag,))
        if v is not None:
            return abs(v), tag
    if use_segment_additions:
        v = value_of((CAPEX_SEGMENT_ADDITIONS_TAG,))
        if v is not None and v > 0:
            return abs(v), CAPEX_SEGMENT_ADDITIONS_TAG
    for tag in extra_tags:
        v = value_of((tag,))
        if v is not None and abs(v) > 0:
            return abs(v), tag
    return None, None


def capex_extra_fallback_tags(fin_basis: Dict[str, Any]) -> Tuple[str, ...]:
    """config financial_basis.capex_extra_fallback_tags（空表为旧做法）."""
    return tuple(str(t) for t in (fin_basis.get("capex_extra_fallback_tags") or ()))


def depreciation_tags(fin_basis: Dict[str, Any]) -> Tuple[str, ...]:
    """折旧科目：固定顺序之后接 config financial_basis.depreciation_extra_tags（国际准则公司用的科目；空表为旧做法）."""
    extra = tuple(str(t) for t in (fin_basis.get("depreciation_extra_tags") or ()) if t not in DEPRECIATION_TAGS)
    return DEPRECIATION_TAGS + extra

INTANGIBLE_CAPEX_TAGS: Tuple[str, ...] = (
    "PaymentsToAcquireIntangibleAssets",
    "PaymentsToAcquireIntangibleAssetsClassifiedAsInvestingActivities",
)

CASH_TAGS: Tuple[str, ...] = (
    "CashAndCashEquivalentsAtCarryingValue",
    "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
    "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsIncludingDisposalGroupAndDiscontinuedOperations",
    "CashEquivalentsAtCarryingValue",
    "CashAndShortTermInvestments",
    "CashAndCashEquivalents",
    "Cash",
)

# 可随时变现的短期投资：与现金一起抵减有息负债。按顺序取第一个当期有数的科目，不跨科目相加（后两项常是第一项的细分）
SHORT_TERM_INVESTMENT_TAGS: Tuple[str, ...] = (
    "ShortTermInvestments",
    "MarketableSecuritiesCurrent",
    "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
    # 英伟达 2026 财年年报起改用此科目（此前为 MarketableSecuritiesCurrent），漏读时净现金少算 300 多亿
    "DebtSecuritiesCurrent",
)
# 现金科目本身已含短期投资时（取到的就是这个科目的数），不再另加短期投资
CASH_INCLUDING_SHORT_TERM_TAGS: Tuple[str, ...] = ("CashAndShortTermInvestments",)

SHARES_TAGS: Tuple[str, ...] = (
    "WeightedAverageNumberOfDilutedSharesOutstanding",
    "WeightedAverageNumberOfOrdinarySharesIssued",
    "NumberOfSharesIssued",
    "NumberOfOrdinarySharesIssued",
    "WeightedAverageNumberOfSharesOutstandingBasic",
    "EntityCommonStockSharesOutstanding",
    "WeightedAverageShares",
    "AdjustedWeightedAverageShares",
)

INVENTORY_TAGS: Tuple[str, ...] = (
    "InventoryNet",
    "Inventories",
    "InventoryFinishedGoodsNetOfReserves",
)

TAX_EXPENSE_TAGS: Tuple[str, ...] = (
    "IncomeTaxExpenseBenefit",
    "IncomeTaxExpense",
)

PRETAX_INCOME_TAGS: Tuple[str, ...] = (
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
    "IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic",
    "ProfitLossBeforeTax",
)

INTEREST_EXPENSE_TAGS: Tuple[str, ...] = (
    "InterestExpense",
    "InterestExpenseNonoperating",  # 2023 年后不少公司（AT&T、英伟达）改用这个科目列示利息费用
    "InterestExpenseDebt",
    "InterestAndDebtExpense",
)

# —— 有息负债：按含义分组 ——
# 记 短借 = 短期借款（不含长期债务到期部分）；到期 = 长期债务一年内到期部分；长期 = 一年以上的长期债务。
# 则 一年内到期合计 = 短借 + 到期；长期债务含到期 = 长期 + 到期；有息负债合计 = 短借 + 到期 + 长期。
# 同组科目含义相同、只是包含范围有宽有窄（如是否含融资租赁），组内取最大的一个。
# 合计由 compose_debt 得出，不在含义不同的科目之间“取第一个”。
DEBT_ALL_TAGS: Tuple[str, ...] = (  # 已是合计：短期 + 长期
    "DebtAndFinanceLeaseObligations",
    "DebtAndCapitalLeaseObligations",
    "DebtLongtermAndShorttermCombinedAmount",
    "Borrowings",  # IFRS
)
DEBT_CURRENT_ALL_TAGS: Tuple[str, ...] = (  # 一年内到期合计：短借 + 到期
    "DebtCurrent",
    "CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings",  # IFRS（如巴里克 40-F）
)
SHORT_BORROWINGS_TAGS: Tuple[str, ...] = (  # 短借
    "ShortTermBorrowings",
    "ShortTermBankLoansAndNotesPayable",
    "CommercialPaper",
    "OtherShortTermBorrowings",
    "CurrentBorrowings",    # IFRS
    "ShorttermBorrowings",  # IFRS
)
LONG_DEBT_CURRENT_PORTION_TAGS: Tuple[str, ...] = (  # 到期
    "LongTermDebtCurrent",
    "LongTermDebtAndCapitalLeaseObligationsCurrent",
    "CurrentPortionOfLongtermBorrowings",  # IFRS
)
LONG_DEBT_NONCURRENT_TAGS: Tuple[str, ...] = (  # 长期
    "LongTermDebtNoncurrent",
    "LongTermDebtAndCapitalLeaseObligations",
    "NoncurrentBorrowings",
    "LongtermBorrowings",  # IFRS（如巴里克 40-F）
)
LONG_DEBT_WITH_CURRENT_TAGS: Tuple[str, ...] = (  # 长期债务含到期：长期 + 到期
    "LongTermDebtAndFinanceLeaseObligationsIncludingCurrentMaturities",
    "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
    "LongTermDebt",
)
# 单项债务工具：有的公司不列示上面的汇总科目，只按工具列示。各工具之间可能互相包含，
# 所以不相加，只取其中最大的一项，当作“至少有这么多”。
DEBT_INSTRUMENT_CURRENT_TAGS: Tuple[str, ...] = (
    "ConvertibleDebtCurrent", "SeniorNotesCurrent", "NotesPayableCurrent", "LoansPayableCurrent",
    "NotesAndLoansPayableCurrent", "LineOfCreditCurrent",
)
DEBT_INSTRUMENT_NONCURRENT_TAGS: Tuple[str, ...] = (
    "ConvertibleDebtNoncurrent", "ConvertibleLongTermNotesPayable", "SeniorLongTermNotes", "UnsecuredLongTermDebt",
    "SecuredLongTermDebt", "LongTermNotesPayable", "LongTermLoansPayable", "LongTermNotesAndLoans",
    "LongTermLineOfCredit", "OtherLongTermDebtNoncurrent",
)
DEBT_INSTRUMENT_ANY_TERM_TAGS: Tuple[str, ...] = (
    "SeniorNotes", "UnsecuredDebt", "SecuredDebt", "ConvertibleDebt", "ConvertibleNotesPayable", "NotesPayable",
    "LoansPayable", "NotesAndLoansPayable", "LineOfCredit", "OtherBorrowings", "SubordinatedDebt", "OtherLongTermDebt",
)

# 合计的得出方式（写入财报摘录结果，页面据此说明口径）
DEBT_BASIS_REPORTED_TOTAL = "REPORTED_TOTAL"                    # 财报直接列示合计
DEBT_BASIS_CURRENT_PLUS_NONCURRENT = "CURRENT_PLUS_NONCURRENT"  # 一年内到期 + 一年以上
DEBT_BASIS_LONG_PLUS_SHORT = "LONG_WITH_CURRENT_PLUS_SHORT"     # 长期债务含到期 + 短期借款
DEBT_BASIS_NONCURRENT_ONLY = "NONCURRENT_ONLY"                  # 只列示一年以上部分
DEBT_BASIS_CURRENT_ONLY = "CURRENT_ONLY"                        # 只列示一年内到期部分
DEBT_BASIS_SINGLE_INSTRUMENT = "SINGLE_INSTRUMENT"              # 只按单项债务工具列示，合计可能偏低
DEBT_BASIS_NOT_REPORTED = "NOT_REPORTED"                        # 财报没有任何有息负债科目
DEBT_BASIS_NONE_EVIDENT = "NONE_EVIDENT"                        # 没有有息负债科目，也没有利息费用：按没有有息负债计
# 合计覆盖了全部有息负债的得出方式；其余方式的合计可能偏低，页面按规则表登记的说明提示
DEBT_COMPLETE_BASES = (DEBT_BASIS_REPORTED_TOTAL, DEBT_BASIS_CURRENT_PLUS_NONCURRENT, DEBT_BASIS_LONG_PLUS_SHORT)
DEBT_SPLIT_TOLERANCE = 0.02  # 期限拆分两项相加与合计的差在此比例以内才给出拆分（差额多为未摊销的发行费用与折价）


class DebtFigures(NamedTuple):
    """同一个资产负债表日的有息负债。拆不出来的项为 None，不用零顶替。"""

    total: Optional[float]       # 有息负债合计
    short_term: Optional[float]  # 一年内到期（短期借款 + 长期债务到期部分）
    long_term: Optional[float]   # 一年以上
    basis: str                   # 合计的得出方式


def compose_debt(value_of: Callable[[Tuple[str, ...]], Optional[float]]) -> DebtFigures:
    """由同一报表日的各组科目得出有息负债合计与期限拆分。

    value_of(科目) 返回这些科目在目标报表日的数，没有则返回 None；本函数逐个科目询问。
    每个科目覆盖的都是全部有息负债的一部分，各种凑法通常只会少算，所以取其中最大的一种。
    同一笔债务被标两次造成的多算由两条拦下：金额完全相同只算一次；凑出的合计超过负债合计时，
    短期借款与长期债务到期部分改为只取较大的一项。年报、历史多年、最近季度三处摘录都调用本函数。
    """
    def widest(tags: Tuple[str, ...]) -> Optional[float]:
        found = [v for v in (value_of((tag,)) for tag in tags) if v is not None]
        return max(found) if found else None

    def largest(*values: Optional[float]) -> Optional[float]:
        found = [v for v in values if v is not None]
        return max(found) if found else None

    all_in = widest(DEBT_ALL_TAGS)
    current_all = widest(DEBT_CURRENT_ALL_TAGS)
    short_borrowings = widest(SHORT_BORROWINGS_TAGS)
    current_portion = widest(LONG_DEBT_CURRENT_PORTION_TAGS)
    noncurrent = widest(LONG_DEBT_NONCURRENT_TAGS)
    long_with_current = widest(LONG_DEBT_WITH_CURRENT_TAGS)
    instrument_any = widest(DEBT_INSTRUMENT_ANY_TERM_TAGS)
    instrument_current = widest(DEBT_INSTRUMENT_CURRENT_TAGS)
    instrument_noncurrent = widest(DEBT_INSTRUMENT_NONCURRENT_TAGS)
    ceiling = value_of(LIABILITIES_TAGS)
    if short_borrowings is not None and short_borrowings == current_portion:
        short_borrowings = None  # 金额完全相同：同一笔债务被标了两次，只算一次
    short_parts = [v for v in (short_borrowings, current_portion) if v is not None]
    short_complete = current_all is not None or current_portion is not None  # 一年内那一边含长期债务到期部分才算完整
    derived = None if long_with_current is None or current_portion is None else max(long_with_current - current_portion, 0.0)
    long_ = largest(noncurrent, derived)

    def attempt(parts_overlap: bool) -> Tuple[Optional[float], list]:
        """一种读法下的（一年内到期、各凑法的合计）；parts_overlap 表示短期借款已含长期债务到期部分。"""
        parts = None if not short_parts else (max(short_parts) if parts_overlap else sum(short_parts))
        short = largest(current_all, parts)
        found = []
        if all_in is not None:
            found.append((all_in, DEBT_BASIS_REPORTED_TOTAL))
        if short is not None and long_ is not None:
            found.append((short + long_, DEBT_BASIS_CURRENT_PLUS_NONCURRENT))
        if long_with_current is not None:
            found.append((long_with_current + (0.0 if parts_overlap else short_borrowings or 0.0), DEBT_BASIS_LONG_PLUS_SHORT))
        if long_ is not None:
            found.append((long_, DEBT_BASIS_NONCURRENT_ONLY))
        if short is not None:
            found.append((short, DEBT_BASIS_CURRENT_ONLY))
        single = largest(instrument_any, largest(instrument_noncurrent, long_, 0.0) + largest(instrument_current, short, 0.0))
        if single:
            found.append((single, DEBT_BASIS_SINGLE_INSTRUMENT))
        return short, found

    short, found = attempt(parts_overlap=False)
    if ceiling is not None and ceiling > 0 and found and max(found)[0] > ceiling:
        short, found = attempt(parts_overlap=True)
        found = [c for c in found if c[0] <= ceiling]
    if not found:
        return DebtFigures(None, None, None, DEBT_BASIS_NOT_REPORTED)
    total, basis = max(found, key=lambda c: c[0])  # 并列时排在前面的得出方式优先

    # 期限拆分：只知道一边时按 合计 = 一年内 + 一年以上 推出另一边；只有短期借款时一年内那一边不完整，不推
    if long_ is None and short_complete and short <= total:
        long_ = total - short
    elif short is None and long_ is not None and long_ <= total:
        short = total - long_
    if short is not None and long_ is not None and abs(short + long_ - total) <= DEBT_SPLIT_TOLERANCE * max(total, 1.0):
        return DebtFigures(total, short, long_, basis)
    return DebtFigures(total, None, None, basis)


DEPRECIATION_TAGS: Tuple[str, ...] = (
    "DepreciationDepletionAndAmortization",
    "DepreciationAndAmortization",
    "Depreciation",
    # 沃尔玛等现金流量表只报“折旧摊销及弃置义务增值”合计；增值部分很小，缺前三项时用它，不再当作没有折旧
    "DepreciationAmortizationAndAccretionNet",
)

# 少数股东权益与优先股：估值时从企业价值里扣除，剩余收益模型的账面净资产只算普通股东部分（2026-12-14.17 起）
# 归属母公司股东的净利润；年报只申报合并净利润（ProfitLoss，含少数股东）时，减去少数股东损益
PARENT_NET_INCOME_TAGS: Tuple[str, ...] = ("NetIncomeLoss", "ProfitLossAttributableToOwnersOfParent")
CONSOLIDATED_NET_INCOME_TAGS: Tuple[str, ...] = ("ProfitLoss",)
MINORITY_NET_INCOME_TAGS: Tuple[str, ...] = (
    "NetIncomeLossAttributableToNoncontrollingInterest",
    "ProfitLossAttributableToNoncontrollingInterest",
)
NET_INCOME_BASIS_MINUS_MINORITY = "CONSOLIDATED_MINUS_MINORITY"
# 年报净利润的兜底科目：上面的净利润科目在年报里都没有数时才用（BKNG 2011 年起年报只报“归属普通股股东净利润”，
# 通常的净利润科目只出现在委托书的高管薪酬表里），输出里注明口径
NET_INCOME_COMMON_FALLBACK_TAGS: Tuple[str, ...] = ("NetIncomeLossAvailableToCommonStockholdersBasic",)
NET_INCOME_BASIS_COMMON_FALLBACK = "AVAILABLE_TO_COMMON_STOCKHOLDERS"
PARENT_EQUITY_TAGS: Tuple[str, ...] = (
    "StockholdersEquity",
)
MINORITY_INTEREST_TAGS: Tuple[str, ...] = (
    "MinorityInterest",
)
# 优先股股息（年度流量；归属普通股的净利润 = 净利润 − 优先股股息）
PREFERRED_DIVIDEND_TAGS: Tuple[str, ...] = (
    "PreferredStockDividendsAndOtherAdjustments",
    "DividendsPreferredStock",
    "DividendsPreferredStockCash",
    "PreferredStockDividendsIncomeStatementImpact",
)
PREFERRED_EQUITY_TAGS: Tuple[str, ...] = (
    "PreferredStockValue",
    "PreferredStockIncludingAdditionalPaidInCapital",
    "PreferredStockValueOutstanding",
)

# 房地产信托的运营现金流（FFO，美国房地产信托协会口径）= 净利润 + 房产折旧摊销 − 出售房产收益 + 房产减值。
# 出售收益按顺序取第一个有数的科目（信托公司处置的基本都是房产）；减值只认房产减值科目
REAL_ESTATE_SALE_GAIN_TAGS: Tuple[str, ...] = (
    "GainsLossesOnSalesOfInvestmentRealEstate",
    "GainLossOnSaleOfProperties",
    "GainLossOnDispositionOfAssets",
    "GainLossOnDispositionOfAssets1",
    "GainLossOnSaleOfPropertyPlantEquipment",
)
REAL_ESTATE_IMPAIRMENT_TAGS: Tuple[str, ...] = (
    "ImpairmentOfRealEstate",
)

# 有限寿命无形资产摊销（主要是收购带来的客户关系、技术等）：永续期再投资上限可选加回（valuation_params.terminal_reinvestment）
ACQUIRED_INTANGIBLE_AMORTIZATION_TAGS: Tuple[str, ...] = (
    "AmortizationOfIntangibleAssets",
    "FiniteLivedIntangibleAssetsAmortizationExpense",
)
GOODWILL_TAGS: Tuple[str, ...] = (
    "Goodwill",
)

AR_TAGS: Tuple[str, ...] = (
    "AccountsReceivableNetCurrent",
    "ReceivablesNetCurrent",
    "AccountsReceivableNet",
)

CURRENT_ASSETS_TAGS: Tuple[str, ...] = (
    "AssetsCurrent",
    "CurrentAssets",
)

CURRENT_LIAB_TAGS: Tuple[str, ...] = (
    "LiabilitiesCurrent",
    "CurrentLiabilities",
)

RETAINED_EARNINGS_TAGS: Tuple[str, ...] = (
    "RetainedEarningsAccumulatedDeficit",
    "RetainedEarnings",
)

PPE_NET_TAGS: Tuple[str, ...] = (
    "PropertyPlantAndEquipmentNet",
    "PropertyPlantAndEquipment",
)

SGA_TAGS: Tuple[str, ...] = (
    "SellingGeneralAndAdministrativeExpense",
    "GeneralAndAdministrativeExpense",
)

SBC_TAGS: Tuple[str, ...] = (
    "AllocatedShareBasedCompensationExpense",
    "ShareBasedCompensation",
)

# 资产负债表平账科目（年报与季报平账校验共用）
ASSETS_TAGS: Tuple[str, ...] = ("Assets", "TotalAssets")
LIABILITIES_TAGS: Tuple[str, ...] = ("Liabilities", "TotalLiabilities", "NoncurrentLiabilitiesAndCurrentLiabilities")
EQUITY_TOTAL_TAGS: Tuple[str, ...] = (
    "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    "Equity",
    "TotalEquity",
)
EQUITY_PARENT_TAGS: Tuple[str, ...] = (
    "StockholdersEquity",
    "CommonStockholdersEquity",
    "EquityAttributableToOwnersOfParent",
)
TEMP_EQUITY_TAGS: Tuple[str, ...] = (
    "TemporaryEquityCarryingAmountIncludingPortionAttributableToNoncontrollingInterests",
    "TemporaryEquityCarryingAmountAttributableToParent",
    "RedeemableNoncontrollingInterestEquityCarryingAmount",
)
LIABILITIES_AND_EQUITY_TAGS: Tuple[str, ...] = (
    "LiabilitiesAndStockholdersEquity",
    "EquityAndLiabilities",
    "TotalEquityAndLiabilities",
    "LiabilitiesAndEquity",
)


def order_cost_tags_for_company(tags: Tuple[str, ...], namespaces) -> Tuple[str, ...]:
    """同一份年报里同时申报了多个营业成本科目时，按最新年报全年数从大到小排在前面。

    营业成本总额必然不小于其中任何一个分项：卡特彼勒同一份 10-K 里 CostOfGoodsAndServicesSold 只有 4900 万
    （某一分部的小项），CostOfRevenue 才是 447 亿的总额，按固定顺序取第一个会算出 99.9% 的毛利率与 13 万天的库存周转。
    只在两个以上科目落在同一个最新年报截止日时调整，其余情况保持原顺序。
    """
    latest = _latest_annual_by_tag(tags, namespaces)
    if len(latest) < 2:
        return tuple(tags)
    newest_end = max(k[0] for k, _ in latest.values())
    tied = [t for t in tags if t in latest and latest[t][0][0] == newest_end]
    if len(tied) < 2:
        return tuple(tags)
    ranked = sorted(tied, key=lambda t: -latest[t][1])
    return tuple(ranked) + tuple(t for t in tags if t not in ranked)


def order_depreciation_tags_for_company(tags: Tuple[str, ...], namespaces, min_share_of_largest: float) -> Tuple[str, ...]:
    """折旧摊销科目合理性检查：最新年报里排在前面的科目远小于同期另一个折旧科目时，改用大的那个。

    折旧摊销合计不会小于其中任何一项。瓦莱罗 2025 年报 DepreciationAndAmortization 只申报了 6,300 万
    （某一小项），同一年 Depreciation 23 亿、DepreciationAmortizationAndAccretionNet 31.6 亿，
    按固定顺序取第一个会把维持性资本开支几乎算成扩张投入。只在排在前面的科目不到最大者的
    min_share_of_largest 时调整，相差不大的保持原顺序（避免把含弃置义务增值的合计数换进来）。
    """
    latest = _latest_annual_by_tag(tags, namespaces)
    if len(latest) < 2:
        return tuple(tags)
    newest_end = max(k[0] for k, _ in latest.values())
    tied = [t for t in tags if t in latest and latest[t][0][0] == newest_end]
    if len(tied) < 2:
        return tuple(tags)
    largest = max(tied, key=lambda t: latest[t][1])
    if largest == tied[0] or latest[tied[0]][1] >= latest[largest][1] * min_share_of_largest:
        return tuple(tags)
    return (largest,) + tuple(t for t in tags if t != largest)


def _latest_annual_by_tag(tags: Tuple[str, ...], namespaces) -> dict:
    """各科目最新一份全年年报数：{科目: ((截止日, 提交日), 数值)}。"""
    from datetime import date

    latest = {}
    for tag in tags:
        for ns in namespaces or []:
            for unit_rows in ((ns or {}).get(tag) or {}).get("units", {}).values():
                for it in unit_rows:
                    if it.get("form") not in ("10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A"):
                        continue
                    if not it.get("start") or not it.get("end") or not isinstance(it.get("val"), (int, float)):
                        continue
                    try:
                        days = (date.fromisoformat(str(it["end"])[:10]) - date.fromisoformat(str(it["start"])[:10])).days
                    except ValueError:
                        continue
                    if days < 300:
                        continue
                    key = (str(it["end"])[:10], str(it.get("filed", "")))
                    if tag not in latest or key > latest[tag][0]:
                        latest[tag] = (key, float(it["val"]))
    return latest

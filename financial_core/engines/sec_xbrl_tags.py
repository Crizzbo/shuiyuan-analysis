"""SEC EDGAR US-GAAP / IFRS / DEI 标准 XBRL 科目优先级标签表 (Layer 1: financial_core).

从 sec_edgar_collector 剥离的权威 XBRL 标签优先级字典，按报表精确程度降序排列。
"""

from typing import Tuple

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

TOTAL_DEBT_TAGS: Tuple[str, ...] = (
    "LongTermDebtAndFinanceLeaseObligationsIncludingCurrentMaturities",
    "DebtAndFinanceLeaseObligations",
    "DebtAndCapitalLeaseObligations",
    "LongTermDebtAndCapitalLeaseObligations",
    "LongTermDebtNoncurrent",
    "LongTermDebt",
    "Borrowings",
    "NoncurrentBorrowings",
    "CurrentBorrowings",
)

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
    "InterestExpenseDebt",
    "InterestAndDebtExpense",
)

SHORT_TERM_DEBT_TAGS: Tuple[str, ...] = (
    "DebtCurrent",
    "ShortTermBorrowings",
    "LongTermDebtCurrent",
    "CurrentBorrowings",
    "CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings",  # IFRS（如巴里克 40-F）
)

LONG_TERM_DEBT_TAGS: Tuple[str, ...] = (
    "LongTermDebtNoncurrent",
    "LongTermDebtAndCapitalLeaseObligations",
    "LongTermDebt",
    "NoncurrentBorrowings",
    "LongtermBorrowings",  # IFRS（如巴里克 40-F）
)

DEPRECIATION_TAGS: Tuple[str, ...] = (
    "DepreciationDepletionAndAmortization",
    "DepreciationAndAmortization",
    "Depreciation",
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

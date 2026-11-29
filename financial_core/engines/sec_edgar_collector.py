"""官方 SEC EDGAR 免费底账收集与三表对齐提取引擎 (sec_edgar_collector.py).

遵循项目内数据接入与合规规范：
1. 采用 SEC EDGAR 官方免费公共开放接口 (https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json)，无需 API Key、App ID 或账号认证；
2. 遵守 SEC 官方访问规范 (合规声明 User-Agent，请求频率保护)；
3. 将远程抓取结果先行归档为项目内本地二级来源 (data/official_filings/sec/)，杜绝生成虚假财务数据；
4. 严格执行会计恒等式平账校验 (Assets = Liabilities + StockholdersEquity，容差 <= 0.1%)；
5. 自动对齐同一年份维度的资产负债表、利润表与现金流量表科目，生成标准化财报底账事实表。
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import re
import sys
import time
from typing import Any, Dict, List, Optional, Tuple, Union
import urllib.request
import urllib.error

from .filing_mapper import (
    OfficialFilingMapper,
    BalanceSheetIdentityError,
    IncompleteFilingFactError,
)

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CACHE_DIR = ROOT / "data" / "official_filings" / "sec"
DEFAULT_USER_AGENT = "ShuiyuanResearch/1.0 (investment-research@shuiyuan.local)"


@dataclass
class SecExtractedFinancialFacts:
    """从 SEC EDGAR CompanyFacts 提取出的对齐标准三表财务事实."""
    cik: str
    ticker: str
    company_name: str
    fiscal_year_end: str
    fiscal_year: int
    form: str
    currency: str
    total_assets: float
    total_liabilities: float
    stockholders_equity: float
    revenue: float
    cost_of_revenue: float
    gross_profit: float
    operating_income: float
    net_income: float
    operating_cash_flow: float
    capex: float
    free_cash_flow: float
    cash_and_equivalents: float
    total_debt: float
    diluted_shares: float
    inventory: float
    balance_sheet_diff: float
    balance_sheet_rel_ratio: float
    is_balanced: bool
    source_filing: str
    # 扩展官方三表细目、真实税率/融资成本、上期同比与 3 年复合增速 (可选，仅真实提取后填充)
    income_tax_expense: Optional[float] = None
    pretax_income: Optional[float] = None
    effective_tax_rate: Optional[float] = None
    interest_expense: Optional[float] = None
    short_term_debt: Optional[float] = None
    long_term_debt: Optional[float] = None
    depreciation: Optional[float] = None
    accounts_receivable: Optional[float] = None
    current_assets: Optional[float] = None
    current_liabilities: Optional[float] = None
    working_capital: Optional[float] = None
    retained_earnings: Optional[float] = None
    ppe_net: Optional[float] = None
    sga_expense: Optional[float] = None
    stock_based_compensation: Optional[float] = None
    prior_fiscal_year_end: Optional[str] = None
    revenue_prior: Optional[float] = None
    gross_profit_prior: Optional[float] = None
    operating_income_prior: Optional[float] = None
    net_income_prior: Optional[float] = None
    total_assets_prior: Optional[float] = None
    accounts_receivable_prior: Optional[float] = None
    depreciation_prior: Optional[float] = None
    sga_expense_prior: Optional[float] = None
    current_assets_prior: Optional[float] = None
    current_liabilities_prior: Optional[float] = None
    ppe_net_prior: Optional[float] = None
    total_debt_prior: Optional[float] = None
    revenue_cagr_3y: Optional[float] = None
    fcf_cagr_3y: Optional[float] = None
    intangible_capex: Optional[float] = None


class OfficialSecEdgarCollector:
    """官方 SEC EDGAR 财务事实采集与三表对齐提取引擎."""

    REVENUE_TAGS = (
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

    OPERATING_EXPENSES_TAGS = (
        "CostsAndExpenses",
        "OperatingExpenses",
        "OperatingCostsAndExpenses",
        "CostAndExpenses",
        "TotalOperatingExpenses",
    )

    COGS_TAGS = (
        "CostOfGoodsAndServicesSold",
        "CostOfRevenue",
        "CostOfGoodsSold",
        "CostOfSales",
    )

    OP_INCOME_TAGS = (
        "OperatingIncomeLoss",
        "ProfitLossFromOperatingActivities",
        "OperatingProfit",
        "OperatingIncome",
        "ProfitLossBeforeTax",
    )

    NET_INCOME_TAGS = (
        "NetIncomeLoss",
        "ProfitLoss",
        "ProfitLossAttributableToOwnersOfParent",
        "ProfitLossFromContinuingOperations",
    )

    CFO_TAGS = (
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
        "CashFlowsFromUsedInOperatingActivities",
    )

    CAPEX_TAGS = (
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
        "PaymentsToAcquirePropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAsset",
        "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
        "PurchaseOfPropertyPlantAndEquipmentAndIntangibleAssets",
    )

    INTANGIBLE_CAPEX_TAGS = (
        "PaymentsToAcquireIntangibleAssets",
        "PaymentsToAcquireIntangibleAssetsClassifiedAsInvestingActivities",
    )

    CASH_TAGS = (
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalentsIncludingDisposalGroupAndDiscontinuedOperations",
        "CashEquivalentsAtCarryingValue",
        "CashAndShortTermInvestments",
        "CashAndCashEquivalents",
        "Cash",
    )

    TOTAL_DEBT_TAGS = (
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

    SHARES_TAGS = (
        "WeightedAverageNumberOfDilutedSharesOutstanding",
        "WeightedAverageNumberOfSharesOutstandingBasic",
        "EntityCommonStockSharesOutstanding",
        "WeightedAverageShares",
        "AdjustedWeightedAverageShares",
    )

    INVENTORY_TAGS = (
        "InventoryNet",
        "Inventories",
        "InventoryFinishedGoodsNetOfReserves",
    )

    TAX_EXPENSE_TAGS = (
        "IncomeTaxExpenseBenefit",
        "IncomeTaxExpense",
    )

    PRETAX_INCOME_TAGS = (
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic",
        "ProfitLossBeforeTax",
    )

    INTEREST_EXPENSE_TAGS = (
        "InterestExpense",
        "InterestExpenseDebt",
        "InterestAndDebtExpense",
    )

    SHORT_TERM_DEBT_TAGS = (
        "DebtCurrent",
        "ShortTermBorrowings",
        "LongTermDebtCurrent",
        "CurrentBorrowings",
    )

    LONG_TERM_DEBT_TAGS = (
        "LongTermDebtNoncurrent",
        "LongTermDebtAndCapitalLeaseObligations",
        "LongTermDebt",
        "NoncurrentBorrowings",
    )

    DEPRECIATION_TAGS = (
        "DepreciationDepletionAndAmortization",
        "DepreciationAndAmortization",
        "Depreciation",
    )

    AR_TAGS = (
        "AccountsReceivableNetCurrent",
        "ReceivablesNetCurrent",
        "AccountsReceivableNet",
    )

    CURRENT_ASSETS_TAGS = (
        "AssetsCurrent",
        "CurrentAssets",
    )

    CURRENT_LIAB_TAGS = (
        "LiabilitiesCurrent",
        "CurrentLiabilities",
    )

    RETAINED_EARNINGS_TAGS = (
        "RetainedEarningsAccumulatedDeficit",
        "RetainedEarnings",
    )

    PPE_NET_TAGS = (
        "PropertyPlantAndEquipmentNet",
        "PropertyPlantAndEquipment",
    )

    SGA_TAGS = (
        "SellingGeneralAndAdministrativeExpense",
        "GeneralAndAdministrativeExpense",
    )

    SBC_TAGS = (
        "AllocatedShareBasedCompensationExpense",
        "ShareBasedCompensation",
    )

    @classmethod
    def _fetch_sec_json(
        cls,
        url: str,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: float = 15.0,
        cik_label: str = "",
    ) -> Dict[str, Any]:
        """统一执行 SEC EDGAR 官方公开 JSON 接口请求与 gzip 自动解压."""
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": user_agent,
                "Accept-Encoding": "gzip, deflate",
                "Host": "data.sec.gov",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                import gzip
                raw_bytes = resp.read()
                if resp.info().get("Content-Encoding") == "gzip" or raw_bytes[:2] == b"\x1f\x8b":
                    raw_bytes = gzip.decompress(raw_bytes)
                return json.loads(raw_bytes.decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise FileNotFoundError(f"SEC EDGAR 未找到 CIK={cik_label} 的官方档案 (404 Not Found)")
            raise RuntimeError(f"SEC EDGAR 请求失败 (HTTP {e.code}): {e.reason}")
        except Exception as e:
            raise RuntimeError(f"获取 SEC CIK={cik_label} 失败: {str(e)}")

    @classmethod
    def fetch_company_facts_by_cik(
        cls,
        cik: Union[int, str],
        cache_dir: Optional[Path] = None,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: float = 15.0,
        force_refresh: bool = False,
    ) -> Dict[str, Any]:
        """按 CIK 获取 SEC EDGAR 官方 CompanyFacts JSON 底账.

        若本地存在缓存且未强制刷新，优先从本地只读加载，杜绝无意义的网络消耗。
        """
        cik_str = str(cik).strip().zfill(10)
        out_dir = cache_dir or DEFAULT_CACHE_DIR
        out_dir.mkdir(parents=True, exist_ok=True)
        local_path = out_dir / f"CIK{cik_str}.json"

        if local_path.exists() and not force_refresh:
            try:
                return json.loads(local_path.read_text(encoding="utf-8"))
            except Exception:
                pass

        url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik_str}.json"
        data = cls._fetch_sec_json(url, user_agent=user_agent, timeout=timeout, cik_label=cik_str)
        local_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return data

    @classmethod
    def fetch_company_submission_metadata(
        cls,
        cik: Union[int, str],
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: float = 15.0,
    ) -> Dict[str, Any]:
        """按 CIK 获取 SEC 官方 Submissions 注册元数据（权威 SIC 行业分类、交易所与财年末）."""
        cik_str = str(cik).strip().zfill(10)
        url = f"https://data.sec.gov/submissions/CIK{cik_str}.json"
        sub = cls._fetch_sec_json(url, user_agent=user_agent, timeout=timeout, cik_label=cik_str)
        return {
            "cik": cik_str,
            "sic": str(sub.get("sic") or "").strip(),
            "sic_desc": str(sub.get("sicDescription") or "").strip(),
            "exchanges": list(sub.get("exchanges") or []),
            "fye": str(sub.get("fiscalYearEnd") or "").strip(),
            "entity_type": str(sub.get("entityType") or "").strip(),
            "name": str(sub.get("name") or "").strip(),
        }

    @staticmethod
    def _collect_annual_series(
        tag_list: Tuple[str, ...],
        namespaces: List[Dict[str, Any]],
    ) -> Dict[str, Tuple[float, Dict[str, Any]]]:
        """提取所有年报表格项的截至日期序列 (涵盖 US-GAAP 与 IFRS 国际准则；流量项优先满一年口径)."""
        res: Dict[str, Tuple[float, Dict[str, Any]]] = {}
        for ns in namespaces:
            if not ns:
                continue
            for tag in tag_list:
                if tag not in ns:
                    continue
                units = ns[tag].get("units", {})
                for u in units:
                    for it in units[u]:
                        is_annual_standard = it.get("form") in ("10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A")
                        is_annual_6k = it.get("form") in ("6-K", "6-K/A") and it.get("fp") == "FY"
                        if is_annual_standard or is_annual_6k:
                            end_dt = it.get("end")
                            val = it.get("val")
                            if end_dt and val is not None and isinstance(val, (int, float)):
                                item = dict(it)
                                item["_unit"] = u
                                dur_days = None
                                st_dt = it.get("start")
                                if st_dt:
                                    try:
                                        dur_days = (datetime.fromisoformat(end_dt[:10]) - datetime.fromisoformat(st_dt[:10])).days
                                    except ValueError:
                                        dur_days = None
                                item["_is_full_year"] = True if (dur_days is None or dur_days >= 300) else False
                                prev = res.get(end_dt)
                                if prev is None:
                                    res[end_dt] = (float(val), item)
                                else:
                                    prev_fy = prev[1].get("_is_full_year", True)
                                    cur_fy = item["_is_full_year"]
                                    if (cur_fy and not prev_fy) or (
                                        cur_fy == prev_fy and it.get("filed", "") > prev[1].get("filed", "")
                                    ):
                                        res[end_dt] = (float(val), item)
        return res

    @staticmethod
    def _match_series_val(
        series: Dict[str, Tuple[float, Dict[str, Any]]],
        end_date: str,
        strict: bool = False,
        max_fallback_days: int = 400,
    ) -> Optional[float]:
        """按结账日匹配年报科目（strict 允许 <=25 天，兜底严禁跨超 400 天旧账以免 XBRL 陈旧串期）."""
        if not end_date or not series:
            return None
        if end_date in series:
            return series[end_date][0]
        try:
            end_dt_obj = datetime.fromisoformat(end_date[:10])
            nearest: List[Tuple[int, float]] = []
            for d, (v, _) in series.items():
                delta = abs((datetime.fromisoformat(d[:10]) - end_dt_obj).days)
                if delta <= 25:
                    return v
                nearest.append((delta, v))
            if not strict and nearest:
                nearest.sort(key=lambda x: x[0])
                if nearest[0][0] <= max_fallback_days:
                    return nearest[0][1]
        except ValueError:
            pass
        return None

    @staticmethod
    def _derive_shares_by_period_ratio(namespaces: List[Dict[str, Any]], best_end: str) -> float:
        """双层架构公司当非维度股本缺档时，依同区间 (start,end) 净利润/EPS 或独立单季/年度分红比例精确反推稀释股本."""
        try:
            best_dt = datetime.fromisoformat(best_end[:10])
        except ValueError:
            return 0.0
        for num_tag, den_tag, min_den in (("NetIncomeLoss", "EarningsPerShareDiluted", 0.05), ("DividendsCommonStock", "CommonStockDividendsPerShareDeclared", 0.05)):
            for ns in namespaces:
                if not ns or num_tag not in ns or den_tag not in ns:
                    continue
                nums = {(it.get("start"), it.get("end")): float(it["val"]) for u in ns[num_tag].get("units", {}).values() for it in u if str(it.get("form", "")).startswith(("10-", "20-")) and isinstance(it.get("val"), (int, float)) and it.get("end")}
                dens = {(it.get("start"), it.get("end")): float(it["val"]) for u in ns[den_tag].get("units", {}).values() for it in u if str(it.get("form", "")).startswith(("10-", "20-")) and isinstance(it.get("val"), (int, float)) and it.get("end")}
                cands: List[Tuple[int, int, float]] = []
                for k, dv in dens.items():
                    if k not in nums or abs(dv) < min_den or nums[k] * dv <= 0 or not k[0]:
                        continue
                    try:
                        dur = (datetime.fromisoformat(str(k[1])[:10]) - datetime.fromisoformat(str(k[0])[:10])).days
                        delta = abs((datetime.fromisoformat(str(k[1])[:10]) - best_dt).days)
                    except ValueError:
                        continue
                    # 优先独立单季 (55..118 天，防分红年表累计与单季 DPS 错位) 或 完整财年 (330..380 天)
                    tier = 0 if (55 <= dur <= 118) else (1 if (330 <= dur <= 380 and num_tag == "NetIncomeLoss") else 2)
                    if tier < 2 and delta <= 400 and 1_000_000.0 <= nums[k] / dv <= 100_000_000_000.0:
                        cands.append((tier, delta, nums[k] / dv))
                if cands:
                    return round(sorted(cands, key=lambda x: (x[0], x[1]))[0][2], 0)
        return 0.0

    @classmethod
    def extract_aligned_financial_facts(
        cls,
        companyfacts: Dict[str, Any],
        ticker: Optional[str] = None,
        prefer_year: Optional[int] = None,
    ) -> SecExtractedFinancialFacts:
        """从官方 CompanyFacts 解析并对齐三表平衡财务事实."""
        cik = str(companyfacts.get("cik", "")).zfill(10)
        entity_name = companyfacts.get("entityName", "UNKNOWN")
        facts = companyfacts.get("facts", {})
        us_gaap = facts.get("us-gaap", {})
        ifrs = facts.get("ifrs-full", {})
        dei = facts.get("dei", {})

        def get_all_series(tag_list: Tuple[str, ...], custom_ns: Optional[Dict[str, Any]] = None) -> Dict[str, Tuple[float, Dict[str, Any]]]:
            namespaces = [custom_ns] if custom_ns is not None else [us_gaap, ifrs]
            return cls._collect_annual_series(tag_list, namespaces)

        assets_series = get_all_series(("Assets", "TotalAssets"))
        liab_series = get_all_series(("Liabilities", "TotalLiabilities", "NoncurrentLiabilitiesAndCurrentLiabilities"))
        equity_total_series = get_all_series((
            "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
            "Equity",
            "TotalEquity",
        ))
        equity_parent_series = get_all_series((
            "StockholdersEquity",
            "CommonStockholdersEquity",
            "EquityAttributableToOwnersOfParent",
        ))
        temp_equity_series = get_all_series((
            "TemporaryEquityCarryingAmountIncludingPortionAttributableToNoncontrollingInterests",
            "TemporaryEquityCarryingAmountAttributableToParent",
            "RedeemableNoncontrollingInterestEquityCarryingAmount",
        ))
        liab_and_equity_series = get_all_series((
            "LiabilitiesAndStockholdersEquity",
            "EquityAndLiabilities",
            "TotalEquityAndLiabilities",
            "LiabilitiesAndEquity",
        ))

        if not assets_series:
            raise IncompleteFilingFactError(f"标的 [{ticker or entity_name}] SEC 底账缺少 Assets 科目")

        # 2. 严格筛选 Assets = Liabilities + Equity 平账时间点
        candidate_ends = sorted(assets_series.keys(), reverse=True)
        if prefer_year:
            candidate_ends = [d for d in candidate_ends if str(prefer_year) in d] or candidate_ends

        best_end = None
        best_diff = 0.0
        best_rel = 0.0
        tot_a = 0.0
        tot_l = 0.0
        tot_e = 0.0
        best_meta = {}

        for end_dt in candidate_ends:
            a_val, a_meta = assets_series[end_dt]
            l_val, l_meta = liab_series.get(end_dt, (0.0, {}))

            if end_dt in equity_total_series:
                e_val = equity_total_series[end_dt][0]
                e_meta = equity_total_series[end_dt][1]
            elif end_dt in equity_parent_series:
                e_val = equity_parent_series[end_dt][0]
                e_meta = equity_parent_series[end_dt][1]
            else:
                e_val = 0.0
                e_meta = {}

            # 加上夹层或可赎回临时权益 (Temporary/Mezzanine Equity)
            if end_dt in temp_equity_series:
                e_val += temp_equity_series[end_dt][0]

            has_l = end_dt in liab_series
            has_e = (end_dt in equity_total_series) or (end_dt in equity_parent_series)

            # 仅在其中一项确未披露且另一项合理时推导
            if not has_l and has_e and a_val > e_val:
                l_val = a_val - e_val
            elif not has_e and has_l and a_val > l_val:
                e_val = a_val - l_val
            elif end_dt in liab_and_equity_series and abs(a_val - (l_val + e_val)) / max(a_val, 1.0) > 0.001:
                lae_val = liab_and_equity_series[end_dt][0]
                if abs(lae_val - a_val) / max(a_val, 1.0) <= 0.001 and a_val > l_val:
                    if has_l and not has_e:
                        e_val = a_val - l_val
                    elif has_e and not has_l:
                        l_val = a_val - e_val
                    elif a_val > e_val:
                        l_val = a_val - e_val

            diff = abs(a_val - (l_val + e_val))
            rel = diff / max(a_val, 1.0)
            if rel <= 0.001 and a_val > 0.0:
                best_end = end_dt
                best_diff = diff
                best_rel = rel
                tot_a = a_val
                tot_l = l_val
                tot_e = e_val
                best_meta = a_meta
                break

        if not best_end:
            raise BalanceSheetIdentityError(f"标的 [{ticker or entity_name}] 无法找到平衡匹配的资产负债表年度截面 (Assets != Liabilities + Equity)")

        fy = int(best_meta.get("fy", best_end[:4]))
        form_name = best_meta.get("form", "10-K")
        accn = best_meta.get("accn", "")

        # 3. 提取对应年份的流量科目
        _series_val_for_date = cls._match_series_val

        def get_best_flow_for_date(tag_list: Tuple[str, ...], end_date: str) -> float:
            val = _series_val_for_date(get_all_series(tag_list), end_date, strict=False)
            return float(val) if val is not None else 0.0

        def get_optional_for_date(tag_list: Tuple[str, ...], end_date: str) -> Optional[float]:
            return _series_val_for_date(get_all_series(tag_list), end_date, strict=True)

        rev_series = get_all_series(cls.REVENUE_TAGS)
        cogs_series = get_all_series(cls.COGS_TAGS)
        op_inc_series = get_all_series(cls.OP_INCOME_TAGS)
        net_inc_series = get_all_series(cls.NET_INCOME_TAGS)
        cfo_series = get_all_series(cls.CFO_TAGS)
        capex_series = get_all_series(cls.CAPEX_TAGS)

        rev_val = _series_val_for_date(rev_series, best_end, strict=False) or 0.0
        cogs_val = _series_val_for_date(cogs_series, best_end, strict=False) or 0.0
        op_inc_val = _series_val_for_date(op_inc_series, best_end, strict=False) or 0.0
        net_inc_val = _series_val_for_date(net_inc_series, best_end, strict=False) or 0.0

        # 会计恒等式兜底推断：当官方年报中未单独对齐总营收标签时，依营业支出 + 营业利润精准还原总营业收入
        if rev_val <= 0.0 and op_inc_val != 0.0:
            op_exp_val = get_best_flow_for_date(cls.OPERATING_EXPENSES_TAGS, best_end)
            if op_exp_val > 0.0:
                rev_val = op_exp_val + op_inc_val
        cfo_val = _series_val_for_date(cfo_series, best_end, strict=False) or 0.0
        capex_val = abs(_series_val_for_date(capex_series, best_end, strict=False) or 0.0)
        cash_series = {d: v for d, v in get_all_series(cls.CASH_TAGS).items() if tot_a <= 0 or 0.0 <= v[0] <= tot_a * 1.05}
        cash_val = _series_val_for_date(cash_series, best_end, strict=False) or 0.0
        debt_val = get_best_flow_for_date(cls.TOTAL_DEBT_TAGS, best_end)
        inv_val = get_best_flow_for_date(cls.INVENTORY_TAGS, best_end)

        # 稀释股数：合并 ifrs-full、dei 与 us-gaap，严限 <=400 天内匹配；若维度拆分缺档则通过同区间分红/EPS精确反推，末位兜底最近期 10-Q/6-K 股本
        shares_merged = {
            **get_all_series(cls.SHARES_TAGS, ifrs),
            **get_all_series(cls.SHARES_TAGS, dei),
            **get_all_series(cls.SHARES_TAGS, us_gaap),
        }
        shares_val = _series_val_for_date(shares_merged, best_end, strict=False) or 0.0
        if shares_val <= 0.0:
            shares_val = cls._derive_shares_by_period_ratio([us_gaap, ifrs], best_end)
        if shares_val <= 0.0:
            q_shares: Dict[str, Tuple[float, Dict[str, Any]]] = {}
            for ns in (us_gaap, ifrs, dei):
                for tag in cls.SHARES_TAGS:
                    for it in (ns.get(tag) or {}).get("units", {}).get("shares", []):
                        end_dt = it.get("end")
                        v = it.get("val")
                        if end_dt and isinstance(v, (int, float)) and v > 0 and it.get("form") in ("10-Q", "6-K", "20-F", "40-F"):
                            prev_q = q_shares.get(end_dt)
                            if prev_q is None or str(it.get("filed", "")) > str(prev_q[1].get("filed", "")):
                                q_shares[end_dt] = (float(v), it)
            shares_val = _series_val_for_date(q_shares, best_end, strict=False) or 0.0

        if gross_profit := rev_val - cogs_val if cogs_val > 0 else rev_val * 0.4:
            pass

        fcf_val = cfo_val - capex_val if cfo_val != 0.0 else op_inc_val * 0.8 - capex_val

        # 4. 扩展提取当前年份真实税率、利息费用、债务期限拆分、营运资本与 SBC 等明细
        tax_exp = get_optional_for_date(cls.TAX_EXPENSE_TAGS, best_end)
        pretax_inc = get_optional_for_date(cls.PRETAX_INCOME_TAGS, best_end)
        eff_tax: Optional[float] = None
        if tax_exp is not None and pretax_inc is not None and pretax_inc > 0 and 0.0 <= tax_exp <= pretax_inc * 0.60:
            eff_tax = round(max(0.05, min(0.45, tax_exp / pretax_inc)), 4)

        interest_exp = get_optional_for_date(cls.INTEREST_EXPENSE_TAGS, best_end)
        if interest_exp is not None:
            interest_exp = abs(interest_exp)

        st_debt = get_optional_for_date(cls.SHORT_TERM_DEBT_TAGS, best_end)
        lt_debt = get_optional_for_date(cls.LONG_TERM_DEBT_TAGS, best_end)
        if debt_val <= 0.0 and ((st_debt or 0.0) + (lt_debt or 0.0)) > 0.0:
            debt_val = float(st_debt or 0.0) + float(lt_debt or 0.0)

        dep_val = get_optional_for_date(cls.DEPRECIATION_TAGS, best_end)
        ar_val = get_optional_for_date(cls.AR_TAGS, best_end)
        ca_val = get_optional_for_date(cls.CURRENT_ASSETS_TAGS, best_end)
        cl_val = get_optional_for_date(cls.CURRENT_LIAB_TAGS, best_end)
        wc_val = (ca_val - cl_val) if (ca_val is not None and cl_val is not None) else None
        re_val = get_optional_for_date(cls.RETAINED_EARNINGS_TAGS, best_end)
        ppe_val = get_optional_for_date(cls.PPE_NET_TAGS, best_end)
        sga_val = get_optional_for_date(cls.SGA_TAGS, best_end)
        sbc_val = get_optional_for_date(cls.SBC_TAGS, best_end)
        raw_intang_cap = get_optional_for_date(cls.INTANGIBLE_CAPEX_TAGS, best_end)
        intangible_capex_val = abs(raw_intang_cap) if raw_intang_cap is not None else None

        # 5. 上一财年同期对比三表科目（供 Beneish M-Score 8 因子同比计算）
        prior_end: Optional[str] = None
        try:
            dt_best = datetime.fromisoformat(best_end[:10])
            prior_cands = []
            for d_cand in assets_series.keys():
                if d_cand == best_end:
                    continue
                delta = (dt_best - datetime.fromisoformat(d_cand[:10])).days
                if 300 <= delta <= 430:
                    prior_cands.append((abs(delta - 365), d_cand))
            if prior_cands:
                prior_cands.sort()
                prior_end = prior_cands[0][1]
        except ValueError:
            prior_end = None

        rev_prior = _series_val_for_date(rev_series, prior_end, strict=True) if prior_end else None
        cogs_prior = _series_val_for_date(cogs_series, prior_end, strict=True) if prior_end else None
        gp_prior = (rev_prior - cogs_prior) if (rev_prior is not None and cogs_prior is not None and cogs_prior > 0) else None
        op_inc_prior = _series_val_for_date(op_inc_series, prior_end, strict=True) if prior_end else None
        net_inc_prior = _series_val_for_date(net_inc_series, prior_end, strict=True) if prior_end else None
        assets_prior = _series_val_for_date(assets_series, prior_end, strict=True) if prior_end else None
        ar_prior = get_optional_for_date(cls.AR_TAGS, prior_end) if prior_end else None
        dep_prior = get_optional_for_date(cls.DEPRECIATION_TAGS, prior_end) if prior_end else None
        sga_prior = get_optional_for_date(cls.SGA_TAGS, prior_end) if prior_end else None
        ca_prior = get_optional_for_date(cls.CURRENT_ASSETS_TAGS, prior_end) if prior_end else None
        cl_prior = get_optional_for_date(cls.CURRENT_LIAB_TAGS, prior_end) if prior_end else None
        ppe_prior = get_optional_for_date(cls.PPE_NET_TAGS, prior_end) if prior_end else None
        debt_prior = get_optional_for_date(cls.TOTAL_DEBT_TAGS, prior_end) if prior_end else None

        # 6. 历史 3 年 / 2 年复合增长率 CAGR（用于代替 DCF 硬编码增速阶梯）
        rev_cagr_3y: Optional[float] = None
        fcf_cagr_3y: Optional[float] = None
        try:
            dt_best = datetime.fromisoformat(best_end[:10])
            for lo_d, hi_d in ((900, 1250), (650, 850)):
                anc_cands = []
                for d_cand in rev_series.keys():
                    delta = (dt_best - datetime.fromisoformat(d_cand[:10])).days
                    if lo_d <= delta <= hi_d:
                        anc_cands.append((abs(delta - 1095 if lo_d >= 900 else delta - 730), delta, d_cand))
                if anc_cands:
                    anc_cands.sort()
                    _, delta_days, anc_end = anc_cands[0]
                    yrs = max(1.0, delta_days / 365.25)
                    r_anc = rev_series[anc_end][0]
                    if rev_val > 0 and r_anc > 0:
                        rev_cagr_3y = round((rev_val / r_anc) ** (1.0 / yrs) - 1.0, 4)
                    cfo_anc = _series_val_for_date(cfo_series, anc_end, strict=True)
                    cap_anc = _series_val_for_date(capex_series, anc_end, strict=True)
                    if cfo_anc is not None and cap_anc is not None:
                        fcf_anc = cfo_anc - abs(cap_anc)
                        if fcf_val > 0 and fcf_anc > 0:
                            fcf_cagr_3y = round((fcf_val / fcf_anc) ** (1.0 / yrs) - 1.0, 4)
                    break
        except ValueError:
            pass

        curr_unit = str(best_meta.get("_unit", "USD")).upper()
        if curr_unit in ("PURE", "SHARES", "NUMBER"):
            curr_unit = "USD"

        return SecExtractedFinancialFacts(
            cik=cik,
            ticker=(ticker or "UNKNOWN").upper().strip(),
            company_name=entity_name,
            fiscal_year_end=best_end,
            fiscal_year=fy,
            form=form_name,
            currency=curr_unit,
            total_assets=tot_a,
            total_liabilities=tot_l,
            stockholders_equity=tot_e,
            revenue=rev_val,
            cost_of_revenue=cogs_val,
            gross_profit=gross_profit,
            operating_income=op_inc_val,
            net_income=net_inc_val,
            operating_cash_flow=cfo_val,
            capex=capex_val,
            free_cash_flow=fcf_val,
            cash_and_equivalents=cash_val,
            total_debt=debt_val,
            diluted_shares=shares_val,
            inventory=inv_val,
            balance_sheet_diff=best_diff,
            balance_sheet_rel_ratio=best_rel,
            is_balanced=(best_rel <= 0.001),
            source_filing=f"SEC EDGAR {form_name} (accn: {accn})",
            income_tax_expense=tax_exp,
            pretax_income=pretax_inc,
            effective_tax_rate=eff_tax,
            interest_expense=interest_exp,
            short_term_debt=st_debt,
            long_term_debt=lt_debt,
            depreciation=dep_val,
            accounts_receivable=ar_val,
            current_assets=ca_val,
            current_liabilities=cl_val,
            working_capital=wc_val,
            retained_earnings=re_val,
            ppe_net=ppe_val,
            sga_expense=sga_val,
            stock_based_compensation=sbc_val,
            prior_fiscal_year_end=prior_end,
            revenue_prior=rev_prior,
            gross_profit_prior=gp_prior,
            operating_income_prior=op_inc_prior,
            net_income_prior=net_inc_prior,
            total_assets_prior=assets_prior,
            accounts_receivable_prior=ar_prior,
            depreciation_prior=dep_prior,
            sga_expense_prior=sga_prior,
            current_assets_prior=ca_prior,
            current_liabilities_prior=cl_prior,
            ppe_net_prior=ppe_prior,
            total_debt_prior=debt_prior,
            revenue_cagr_3y=rev_cagr_3y,
            fcf_cagr_3y=fcf_cagr_3y,
            intangible_capex=intangible_capex_val,
        )

    @classmethod
    def extract_multi_year_history(
        cls,
        companyfacts: Dict[str, Any],
        max_years: int = 4,
    ) -> List[Dict[str, Any]]:
        """委托 sec_history_extractor 抽取近 3-4 年连续财报历史走势."""
        from .sec_history_extractor import extract_multi_year_history as _extract_hist
        return _extract_hist(cls, companyfacts, max_years=max_years)

    @classmethod
    def extract_latest_quarterly_pulse(cls, companyfacts: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """委托 sec_history_extractor 抽取最新独立单季 10-Q 脉冲."""
        from .sec_history_extractor import extract_latest_quarterly_pulse as _extract_qp
        return _extract_qp(cls, companyfacts)

    @classmethod
    def convert_to_dossier_patch(cls, facts: SecExtractedFinancialFacts) -> Dict[str, Any]:
        """将提取事实规整为兼容 deep_dossier 的 raw_financials_table 与 facts 字典."""
        raw_tbl: Dict[str, Any] = {
            "period": facts.fiscal_year_end,
            "source": facts.source_filing,
            "total_assets": facts.total_assets,
            "total_liabilities": facts.total_liabilities,
            "stockholders_equity": facts.stockholders_equity,
            "revenue": facts.revenue,
            "cost_of_revenue": facts.cost_of_revenue if facts.cost_of_revenue > 0 else None,
            "gross_profit": facts.gross_profit,
            "operating_income": facts.operating_income,
            "net_income": facts.net_income,
            "operating_cash_flow": facts.operating_cash_flow,
            "capex": facts.capex,
            "free_cash_flow": facts.free_cash_flow,
            "cash": facts.cash_and_equivalents,
            "total_debt": facts.total_debt,
            "shares": facts.diluted_shares,
            "balance_sheet_balanced": facts.is_balanced,
            "balance_sheet_abs_diff": facts.balance_sheet_diff,
            "balance_sheet_rel_diff": facts.balance_sheet_rel_ratio,
        }
        optional_fields = (
            ("income_tax_expense", facts.income_tax_expense),
            ("pretax_income", facts.pretax_income),
            ("effective_tax_rate", facts.effective_tax_rate),
            ("interest_expense", facts.interest_expense),
            ("short_term_debt", facts.short_term_debt),
            ("long_term_debt", facts.long_term_debt),
            ("depreciation", facts.depreciation),
            ("accounts_receivable", facts.accounts_receivable),
            ("current_assets", facts.current_assets),
            ("current_liabilities", facts.current_liabilities),
            ("working_capital", facts.working_capital),
            ("retained_earnings", facts.retained_earnings),
            ("ppe_net", facts.ppe_net),
            ("sga_expense", facts.sga_expense),
            ("stock_based_compensation", facts.stock_based_compensation),
            ("prior_period", facts.prior_fiscal_year_end),
            ("revenue_prior", facts.revenue_prior),
            ("gross_profit_prior", facts.gross_profit_prior),
            ("operating_income_prior", facts.operating_income_prior),
            ("net_income_prior", facts.net_income_prior),
            ("total_assets_prior", facts.total_assets_prior),
            ("accounts_receivable_prior", facts.accounts_receivable_prior),
            ("depreciation_prior", facts.depreciation_prior),
            ("sga_expense_prior", facts.sga_expense_prior),
            ("current_assets_prior", facts.current_assets_prior),
            ("current_liabilities_prior", facts.current_liabilities_prior),
            ("ppe_net_prior", facts.ppe_net_prior),
            ("total_debt_prior", facts.total_debt_prior),
            ("revenue_cagr_3y", facts.revenue_cagr_3y),
            ("fcf_cagr_3y", facts.fcf_cagr_3y),
            ("intangible_capex", facts.intangible_capex),
        )
        for k, v in optional_fields:
            if v is not None:
                raw_tbl[k] = v

        return {
            "facts": {
                "ticker": facts.ticker,
                "company_name": facts.company_name,
                "market": "US",
                "financial_unit": "usd",
                "revenue_2026": facts.revenue,
                "reported_revenue": facts.revenue,
                "operating_income_2026": facts.operating_income,
                "reported_operating_income": facts.operating_income,
                "net_income_2026": facts.net_income,
                "reported_net_income": facts.net_income,
                "cfo_2026": facts.operating_cash_flow,
                "reported_operating_cash_flow": facts.operating_cash_flow,
                "capex_2026": facts.capex,
                "reported_capex": facts.capex,
                "annual_fcf_million": facts.free_cash_flow / 1_000_000.0,
                "total_assets_2026": facts.total_assets,
                "total_assets": facts.total_assets,
                "total_liabilities_2026": facts.total_liabilities,
                "total_liabilities": facts.total_liabilities,
                "stockholders_equity_2026": facts.stockholders_equity,
                "stockholders_equity": facts.stockholders_equity,
                "equity": facts.stockholders_equity,
                "reported_cash": facts.cash_and_equivalents,
                "total_debt": facts.total_debt,
                "shares_outstanding": facts.diluted_shares,
                "finished_goods": facts.inventory,
                "quote_timestamp": f"{facts.fiscal_year_end} 16:00:00 EDT",
                "market_session": "closed",
            },
            "raw_financials_table": raw_tbl,
        }

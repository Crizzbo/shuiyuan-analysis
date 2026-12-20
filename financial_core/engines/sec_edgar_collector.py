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

from .filing_mapper import (
    OfficialFilingMapper,
    BalanceSheetIdentityError,
    IncompleteFilingFactError,
)
from . import sec_filing_cost_excerpts as _filing_excerpts
from . import sec_filing_capex_excerpts as _capex_excerpts
from . import sec_xbrl_tags as _tags
from .data_hygiene import data_hygiene_flag
from .valuation_params import load_valuation_params

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CACHE_DIR = ROOT / "data" / "official_filings" / "sec"
# 财报来源标记：三表取自 SEC 官方 XBRL 底账（companyfacts）。人工整理的批量档案没有此标记。
OFFICIAL_SEC_PROVENANCE = "SEC_EDGAR_COMPANYFACTS"
# deprecated（2026-12-03）：原值为虚构联系邮箱，不符合 SEC 访问规范；在线拉取已停用，仅保留参数签名兼容。
DEFAULT_USER_AGENT = ""

# 52/53 周财年的公司结账日会落在次年 1 月头两周（如强生 2022-01-02 结束的是 2021 财年），按前一年算
EARLY_JANUARY_FISCAL_CUTOFF_DAY = 14


def fiscal_year_from_period_end(period_end: str) -> Optional[int]:
    """按结账日给财年编号：结账日所在年份，1 月头两周结账的算前一年。日期无法解析时返回 None。"""
    try:
        end = datetime.fromisoformat(str(period_end)[:10])
    except ValueError:
        return None
    if end.month == 1 and end.day <= EARLY_JANUARY_FISCAL_CUTOFF_DAY:
        return end.year - 1
    return end.year


class SecOnlineAccessDisabledError(RuntimeError):
    """零配置政策（2026-12-03 用户确认）：不在线访问 SEC EDGAR。

    SEC 要求自动化访问声明真实联系身份，属于“身份配置”，与零配置政策冲突。
    已归档在 data/official_filings/sec/ 的原件仍可只读解析；缺原件的标的转入 AI 浏览器补数。
    """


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
    capex: Optional[float]  # 年报没有资本开支科目时为 None（未披露），不当成 0
    free_cash_flow: Optional[float]  # 经营现金流或资本开支缺一项即为 None
    cash_and_equivalents: Optional[float]
    total_debt: Optional[float]  # 有利息费用却没有有息负债科目时为 None（有债务但没列出来）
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
    cost_of_revenue_basis: Optional[str] = None  # None 为常规口径；COGS_BASIS_EXCL_DA 为不含折旧摊销
    revenue_basis: Optional[str] = None  # None 为常规口径；REVENUE_BASIS_CONTRACT_PLUS_LEASE 为合同收入加租赁收入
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
    total_debt_basis: str = _tags.DEBT_BASIS_NOT_REPORTED  # 有息负债合计的得出方式，取值见 sec_xbrl_tags.DEBT_BASIS_*
    net_income_basis: str = "REPORTED"  # REPORTED：归属母公司净利润；CONSOLIDATED_MINUS_MINORITY：合并净利润减少数股东损益
    operating_income_basis: str = "REPORTED"  # REPORTED：年报单列；PRETAX_PLUS_INTEREST：未单列，按税前利润 + 利息费用推算
    capex_basis: Optional[str] = None  # None 为主科目；否则为补充科目名
    short_term_investments: Optional[float] = None  # 可随时变现的短期投资（现金科目已含时为 None）
    real_estate_sale_gain: Optional[float] = None  # 出售房产收益（亏损为负），房地产信托算运营现金流时扣除
    real_estate_impairment: Optional[float] = None  # 房产减值，房地产信托算运营现金流时加回
    acquired_intangible_amortization: Optional[float] = None  # 无形资产摊销（主要是收购所得），永续期再投资上限可选加回
    goodwill: Optional[float] = None  # 商誉，新增投资回报率可选不计入投入资本
    parent_equity: Optional[float] = None  # 归属母公司股东权益（含优先股、不含少数股东）
    minority_interest: Optional[float] = None  # 少数股东权益
    preferred_equity: Optional[float] = None  # 优先股账面值
    preferred_dividends: Optional[float] = None  # 年度优先股股息


def effective_tax_rate(tax_expense: Optional[float], pretax_income: Optional[float]) -> Optional[float]:
    """实际税率 = 所得税 / 税前利润；税前亏损或税额异常（超过税前利润六成）时不给，
    结果限在 cost_of_capital.effective_tax_rate_bounds（与估值同一来源）。"""
    if tax_expense is None or pretax_income is None or pretax_income <= 0 or not 0.0 <= tax_expense <= pretax_income * 0.60:
        return None
    lo, hi = load_valuation_params()["cost_of_capital"]["effective_tax_rate_bounds"]
    return round(max(lo, min(hi, tax_expense / pretax_income)), 4)


class OfficialSecEdgarCollector:
    """官方 SEC EDGAR 财务事实采集与三表对齐提取引擎."""

    REVENUE_TAGS = _tags.REVENUE_TAGS
    OPERATING_EXPENSES_TAGS = _tags.OPERATING_EXPENSES_TAGS
    COGS_TAGS = _tags.COGS_TAGS
    OP_INCOME_TAGS = _tags.OP_INCOME_TAGS
    NET_INCOME_TAGS = _tags.NET_INCOME_TAGS
    CFO_TAGS = _tags.CFO_TAGS
    CAPEX_TAGS = _tags.CAPEX_TAGS
    INTANGIBLE_CAPEX_TAGS = _tags.INTANGIBLE_CAPEX_TAGS
    CASH_TAGS = _tags.CASH_TAGS
    SHARES_TAGS = _tags.SHARES_TAGS
    INVENTORY_TAGS = _tags.INVENTORY_TAGS
    TAX_EXPENSE_TAGS = _tags.TAX_EXPENSE_TAGS
    PRETAX_INCOME_TAGS = _tags.PRETAX_INCOME_TAGS
    INTEREST_EXPENSE_TAGS = _tags.INTEREST_EXPENSE_TAGS
    DEPRECIATION_TAGS = _tags.DEPRECIATION_TAGS
    AR_TAGS = _tags.AR_TAGS
    CURRENT_ASSETS_TAGS = _tags.CURRENT_ASSETS_TAGS
    CURRENT_LIAB_TAGS = _tags.CURRENT_LIAB_TAGS
    RETAINED_EARNINGS_TAGS = _tags.RETAINED_EARNINGS_TAGS
    PPE_NET_TAGS = _tags.PPE_NET_TAGS
    SGA_TAGS = _tags.SGA_TAGS
    SBC_TAGS = _tags.SBC_TAGS

    @classmethod
    def _fetch_sec_json(
        cls,
        url: str,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout: float = 15.0,
        cik_label: str = "",
    ) -> Dict[str, Any]:
        """deprecated（2026-12-03）：零配置政策下停用在线请求，直接抛出 SecOnlineAccessDisabledError。

        原实现（urllib 直连 data.sec.gov + gzip 解压）见 Git 历史提交 7c635ad9。
        """
        raise SecOnlineAccessDisabledError(
            f"零配置政策：已停用 SEC 在线拉取（CIK={cik_label or '-'}）。"
            "请经 AI 浏览器下载官方原件并导入 data/official_filings/sec/ 后再解析。"
        )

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
        prefer_currency: Optional[str] = None,
    ) -> Dict[str, Tuple[float, Dict[str, Any]]]:
        """提取所有年报表格项的截至日期序列 (涵盖 US-GAAP 与 IFRS 国际准则；流量项优先满一年口径)."""
        res: Dict[str, Tuple[float, Dict[str, Any]]] = {}
        pref_u = prefer_currency.upper() if prefer_currency else None
        for ns in namespaces:
            if not ns:
                continue
            for tag in tag_list:
                if tag not in ns:
                    continue
                units = ns[tag].get("units", {})
                if pref_u and pref_u in units:
                    iter_units = [pref_u]
                else:
                    iter_units = list(units.keys())
                for u in iter_units:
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
    def _match_series_meta(
        series: Dict[str, Tuple[float, Dict[str, Any]]],
        end_date: str,
    ) -> Optional[Dict[str, Any]]:
        """按结账日（相差不超过 25 天）取年报科目的原始条目，取不到返回 None."""
        if not end_date or not series:
            return None
        if end_date in series:
            return series[end_date][1]
        try:
            end_dt_obj = datetime.fromisoformat(end_date[:10])
            for d, (_, meta) in series.items():
                if abs((datetime.fromisoformat(d[:10]) - end_dt_obj).days) <= 25:
                    return meta
        except ValueError:
            pass
        return None

    @staticmethod
    def _same_line_in_earlier_year(
        cogs_series: Dict[str, Tuple[float, Dict[str, Any]]],
        op_cost_series: Dict[str, Tuple[float, Dict[str, Any]]],
        best_end: str,
    ) -> bool:
        """往年（本财年之前）有满一年的营业成本，且同一天“营业成本与费用”与之相同（差不超过 0.5），说明两者是同一行."""
        for day, (cost, meta) in cogs_series.items():
            if day >= best_end or not meta.get("_is_full_year", True) or day not in op_cost_series:
                continue
            other, other_meta = op_cost_series[day]
            if other_meta.get("_is_full_year", True) and cost > 0 and abs(other - cost) <= 0.5:
                return True
        return False

    @classmethod
    def _lessor_revenue_parts(
        cls,
        get_all_series: Any,
        primary_ccy: str,
        best_end: str,
        rev_val: float,
    ) -> Tuple[Optional[float], float]:
        """出租型公司营收拆分：没有总营收科目、所取营收就是同期客户合同收入，且同期租赁收入比它还大时，
        返回 (租赁收入, 合同收入)；否则返回 (None, 0)。只认同一财年的全年数。"""
        def full_year_strict(tags: Tuple[str, ...]) -> Optional[float]:
            series = get_all_series(tags, prefer_ccy=primary_ccy)
            full_year = {d: vm for d, vm in series.items() if vm[1].get("_is_full_year", True)}
            return cls._match_series_val(full_year, best_end, strict=True)

        total_tags = tuple(t for t in cls.REVENUE_TAGS if t not in _tags.CONTRACT_REVENUE_TAGS)
        if full_year_strict(total_tags) is not None:
            return None, 0.0
        contract_val = full_year_strict(_tags.CONTRACT_REVENUE_TAGS)
        if contract_val is None or abs(contract_val - rev_val) > 0.5:
            return None, 0.0
        lease_val = full_year_strict(_tags.LESSOR_LEASE_INCOME_TAGS)
        if lease_val is None or lease_val <= contract_val:
            return None, 0.0
        return float(lease_val), float(contract_val)

    @staticmethod
    def _derive_shares_by_period_ratio(namespaces: List[Dict[str, Any]], best_end: str) -> float:
        """双层架构公司当非维度股本缺档时，依同区间 (start,end) 净利润/EPS 或独立单季/年度分红比例精确反推稀释股本."""
        try:
            best_dt = datetime.fromisoformat(best_end[:10])
        except ValueError:
            return 0.0
        for num_tag, den_tag, min_den in (
            ("NetIncomeLoss", "EarningsPerShareDiluted", 0.05),
            ("ProfitLoss", "DilutedEarningsLossPerShare", 0.05),
            ("DividendsCommonStock", "CommonStockDividendsPerShareDeclared", 0.05),
        ):
            for ns in namespaces:
                if not ns or num_tag not in ns or den_tag not in ns:
                    continue
                nums = {(it.get("start"), it.get("end")): float(it["val"]) for u in ns[num_tag].get("units", {}).values() for it in u if str(it.get("form", "")).startswith(("10-", "20-", "40-", "6-")) and isinstance(it.get("val"), (int, float)) and it.get("end")}
                dens = {(it.get("start"), it.get("end")): float(it["val"]) for u in ns[den_tag].get("units", {}).values() for it in u if str(it.get("form", "")).startswith(("10-", "20-", "40-", "6-")) and isinstance(it.get("val"), (int, float)) and it.get("end")}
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
                    tier = 0 if (55 <= dur <= 118) else (1 if (330 <= dur <= 380 and num_tag in ("NetIncomeLoss", "ProfitLoss")) else 2)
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

        def get_all_series(
            tag_list: Tuple[str, ...],
            custom_ns: Optional[Dict[str, Any]] = None,
            prefer_ccy: Optional[str] = None,
        ) -> Dict[str, Tuple[float, Dict[str, Any]]]:
            namespaces = [custom_ns] if custom_ns is not None else [us_gaap, ifrs]
            return cls._collect_annual_series(tag_list, namespaces, prefer_currency=prefer_ccy)

        assets_series = get_all_series(_tags.ASSETS_TAGS)
        liab_series = get_all_series(_tags.LIABILITIES_TAGS)
        equity_total_series = get_all_series(_tags.EQUITY_TOTAL_TAGS)
        equity_parent_series = get_all_series(_tags.EQUITY_PARENT_TAGS)
        temp_equity_series = get_all_series(_tags.TEMP_EQUITY_TAGS)
        liab_and_equity_series = get_all_series(_tags.LIABILITIES_AND_EQUITY_TAGS)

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

        # 财年按资产负债表结账日推算：companyfacts 的 fy 是报送这条数据的年报所属财年，
        # 往年对比数会带上后一份年报的 fy（如 Federal Realty 2025-12-31 的数标成 2024）
        fy_from_end = fiscal_year_from_period_end(best_end) if data_hygiene_flag("fiscal_year_from_period_end") else None
        fy = fy_from_end if fy_from_end is not None else int(best_meta.get("fy", best_end[:4]))
        form_name = best_meta.get("form", "10-K")
        accn = best_meta.get("accn", "")
        raw_unit = str(best_meta.get("_unit", "USD")).upper()
        primary_ccy = raw_unit if (len(raw_unit) == 3 and raw_unit.isalpha() and raw_unit not in ("PURE", "SHARES")) else "USD"

        # 提取同币种一致的流量、现金流与稀释股本科目
        _series_val_for_date = cls._match_series_val

        def get_best_flow_for_date(tag_list: Tuple[str, ...], end_date: str) -> float:
            val = _series_val_for_date(get_all_series(tag_list, prefer_ccy=primary_ccy), end_date, strict=False)
            return float(val) if val is not None else 0.0

        def get_optional_for_date(tag_list: Tuple[str, ...], end_date: str) -> Optional[float]:
            return _series_val_for_date(get_all_series(tag_list, prefer_ccy=primary_ccy), end_date, strict=True)

        rev_series = get_all_series(cls.REVENUE_TAGS, prefer_ccy=primary_ccy)
        cogs_series = get_all_series(_tags.order_cost_tags_for_company(cls.COGS_TAGS, [us_gaap, ifrs]), prefer_ccy=primary_ccy)
        op_inc_series = get_all_series(cls.OP_INCOME_TAGS, prefer_ccy=primary_ccy)
        net_inc_series = get_all_series(cls.NET_INCOME_TAGS, prefer_ccy=primary_ccy)
        cfo_series = get_all_series(cls.CFO_TAGS, prefer_ccy=primary_ccy)
        capex_series = get_all_series(cls.CAPEX_TAGS, prefer_ccy=primary_ccy)

        fin_basis = load_valuation_params()["financial_basis"]
        rev_val = _series_val_for_date(rev_series, best_end, strict=False) or 0.0
        revenue_basis: Optional[str] = None
        if fin_basis["lessor_revenue_adds_lease_income"] and rev_val > 0.0:
            lease_val, contract_val = cls._lessor_revenue_parts(
                get_all_series, primary_ccy, best_end, rev_val)
            if lease_val is not None:
                rev_val = contract_val + lease_val
                revenue_basis = _tags.REVENUE_BASIS_CONTRACT_PLUS_LEASE
        # 营业收入取到本财年的数时，营业成本只认与它同一期间的数：满一年，或与营业收入起止日相同
        # （不借相邻年份或年报附带的单季数；个别公司全年数的起始日申报有误，营收与成本同错时仍算同一期间）
        rev_meta = cls._match_series_meta(rev_series, best_end)
        same_period_cost = bool(fin_basis["cost_of_revenue_same_period_only"]) and rev_meta is not None

        def _cost_val(series: Dict[str, Tuple[float, Dict[str, Any]]]) -> float:
            if same_period_cost:
                same_period = {d: vm for d, vm in series.items()
                               if vm[1].get("_is_full_year", True) or vm[1].get("start") == rev_meta.get("start")}
                return _series_val_for_date(same_period, best_end, strict=True) or 0.0
            return _series_val_for_date(series, best_end, strict=False) or 0.0

        cogs_val = _cost_val(cogs_series)
        cogs_basis: Optional[str] = None
        if cogs_val <= 0:
            excl_da_series = get_all_series(_tags.COGS_EXCL_DA_TAGS, prefer_ccy=primary_ccy)
            excl_da_val = _cost_val(excl_da_series)
            if excl_da_val > 0:
                cogs_series, cogs_val, cogs_basis = excl_da_series, excl_da_val, _tags.COGS_BASIS_EXCL_DA
        if cogs_val <= 0:
            # 只列示毛利的公司：营业成本 = 营业收入 − 毛利。两者须是同一天的数，且毛利落在 0 与营业收入之间
            gp_series = get_all_series(_tags.GROSS_PROFIT_TAGS, prefer_ccy=primary_ccy)
            gp_val = _series_val_for_date(gp_series, best_end, strict=True)
            if gp_val is not None and 0.0 < gp_val < rev_val:
                cogs_basis = _tags.COGS_BASIS_FROM_GROSS_PROFIT
                cogs_val = rev_val - gp_val
                # 各期营业成本同样由该期营业收入减毛利得出，供上一期比较使用
                cogs_series = {day: (rev_series[day][0] - gp, meta) for day, (gp, meta) in gp_series.items()
                               if day in rev_series and 0.0 < gp < rev_series[day][0]}
        if cogs_val <= 0 and same_period_cost and fin_basis["cost_of_revenue_from_same_line_operating_costs"]:
            # 本年营业成本科目停用、改报“营业成本与费用”时：只有往年两个科目是同一个数（公司自己表明是同一行），才接着用
            op_cost_series = get_all_series(_tags.OPERATING_COSTS_SAME_LINE_TAGS, prefer_ccy=primary_ccy)
            op_cost_val = _cost_val(op_cost_series)
            if 0.0 < op_cost_val < rev_val and cls._same_line_in_earlier_year(cogs_series, op_cost_series, best_end):
                cogs_val, cogs_basis = op_cost_val, _tags.COGS_BASIS_SAME_LINE_OPERATING_COSTS
                cogs_series = {**op_cost_series, **cogs_series}
        excerpt_files = fin_basis["cost_of_revenue_filing_excerpt_files"] if fin_basis["cost_of_revenue_from_filing_excerpts"] else ()
        excerpt_tol = float(fin_basis["cost_of_revenue_filing_excerpt_revenue_tolerance"])
        if cogs_val <= 0 and excerpt_files:
            # SEC 汇总数据只有分段成本、没有合计数：用年报利润表页面摘录的分段成本合计，摘录里的总营收须与此处营业收入一致
            excerpt_cost = _filing_excerpts.cost_of_revenue(cik, best_end, rev_val, excerpt_files, excerpt_tol)
            if excerpt_cost is not None:
                cogs_val, cogs_basis = excerpt_cost, _tags.COGS_BASIS_FILING_STATEMENT_EXCERPT
        # 营业利润、净利润、经营现金流、存货、股数只认同一结账日（相差不超过 25 天）的数；此前取不到时
        # 会借最近 400 天内的数，迪尔 2025 财年没报营业利润就用了 2024 财年的 90.39 亿（开关见 financial_basis）
        core_strict = bool(fin_basis.get("core_lines_same_period_only", True))
        op_inc_val = _series_val_for_date(op_inc_series, best_end, strict=core_strict) or 0.0
        net_inc_val = _series_val_for_date(net_inc_series, best_end, strict=core_strict) or 0.0
        net_inc_basis = "REPORTED"
        if _series_val_for_date(net_inc_series, best_end, strict=core_strict) is None:
            # 年报里通常的净利润科目都没有数：改用“归属普通股股东净利润”，并把这个科目补到缺数的年份
            common_series = get_all_series(_tags.NET_INCOME_COMMON_FALLBACK_TAGS, prefer_ccy=primary_ccy)
            common_val = _series_val_for_date(common_series, best_end, strict=True)
            if common_val is not None:
                net_inc_val = common_val
                net_inc_basis = _tags.NET_INCOME_BASIS_COMMON_FALLBACK
                net_inc_series = {**common_series, **net_inc_series}
        if fin_basis.get("net_income_excludes_minority_interest"):
            # 年报没有申报归属母公司的净利润、只有合并净利润（含少数股东）时，减去少数股东损益
            # （FCX 2025 年报：合并 41.5 亿，其中少数股东 19.5 亿，归属母公司 22.0 亿）
            parent_ni = _series_val_for_date(get_all_series(_tags.PARENT_NET_INCOME_TAGS, prefer_ccy=primary_ccy),
                                             best_end, strict=True)
            consolidated_ni = _series_val_for_date(get_all_series(_tags.CONSOLIDATED_NET_INCOME_TAGS, prefer_ccy=primary_ccy),
                                                   best_end, strict=True)
            minority_ni = _series_val_for_date(get_all_series(_tags.MINORITY_NET_INCOME_TAGS, prefer_ccy=primary_ccy),
                                               best_end, strict=True)
            if (parent_ni is None and consolidated_ni is not None and minority_ni
                    and abs(consolidated_ni - net_inc_val) <= max(1.0, abs(consolidated_ni) * 1e-6)):
                net_inc_val = consolidated_ni - minority_ni
                net_inc_basis = _tags.NET_INCOME_BASIS_MINUS_MINORITY

        # 会计恒等式兜底推断：当官方年报中未单独对齐总营收标签时，依营业支出 + 营业利润精准还原总营业收入
        if rev_val <= 0.0 and op_inc_val != 0.0:
            op_exp_val = get_best_flow_for_date(cls.OPERATING_EXPENSES_TAGS, best_end)
            if op_exp_val > 0.0:
                rev_val = op_exp_val + op_inc_val
        cfo_val = _series_val_for_date(cfo_series, best_end, strict=core_strict) or 0.0
        # 没有资本开支科目时记为未披露，不当成 0（当成 0 会把整笔经营现金流都算成自由现金流）
        # 顺序：主科目当期 → 补充科目当期 → 主科目相邻一年（改了科目名的公司不会拿到上一年的旧数）
        raw_capex = _series_val_for_date(capex_series, best_end, strict=True)
        capex_basis: Optional[str] = None
        if raw_capex is None:
            raw_capex, capex_basis = _tags.fallback_capex(
                lambda group: _series_val_for_date(get_all_series(group, prefer_ccy=primary_ccy), best_end, strict=True),
                use_segment_additions=bool(fin_basis.get("capex_from_segment_additions", False)),
                extra_tags=_tags.capex_extra_fallback_tags(fin_basis))
        if raw_capex is None and fin_basis.get("capex_from_filing_excerpts"):
            raw_capex = _capex_excerpts.capital_expenditure(
                cik, best_end, cfo_val, fin_basis.get("capex_filing_excerpt_files") or (),
                float(fin_basis.get("capex_filing_excerpt_cfo_tolerance", 0.001)))
            capex_basis = _capex_excerpts.EXCERPT_BASIS if raw_capex is not None else None
        if raw_capex is None:
            raw_capex = _series_val_for_date(capex_series, best_end, strict=False)
        capex_val = abs(raw_capex) if raw_capex is not None else None
        cash_series = {d: v for d, v in get_all_series(cls.CASH_TAGS).items() if tot_a <= 0 or 0.0 <= v[0] <= tot_a * 1.05}
        raw_cash = _series_val_for_date(cash_series, best_end, strict=False)
        cash_val = float(raw_cash) if raw_cash is not None else None
        # 短期投资（同一报表日、按科目顺序取第一个有数的）；现金科目取到的就是“现金及短期投资”合计时不再另加
        sti_val: Optional[float] = None
        cash_incl_sti = get_optional_for_date(_tags.CASH_INCLUDING_SHORT_TERM_TAGS, best_end)
        if not (cash_incl_sti is not None and cash_val is not None and abs(cash_incl_sti - cash_val) < 1.0):
            for sti_tag in _tags.SHORT_TERM_INVESTMENT_TAGS:
                sti_raw = get_optional_for_date((sti_tag,), best_end)
                if sti_raw is not None and sti_raw > 0 and (tot_a <= 0 or sti_raw <= tot_a):
                    sti_val = float(sti_raw)
                    break
        # 有息负债：同一报表日的各组科目按含义相加（口径见 sec_xbrl_tags.compose_debt），不跨日期借数
        debt = _tags.compose_debt(lambda tag_group: get_optional_for_date(tag_group, best_end))
        debt_val: Optional[float] = float(debt.total) if debt.total is not None else None
        debt_basis = debt.basis
        if core_strict:
            inv_val = float(get_optional_for_date(cls.INVENTORY_TAGS, best_end) or 0.0)
        else:
            inv_val = get_best_flow_for_date(cls.INVENTORY_TAGS, best_end)

        # 稀释股数：合并 ifrs-full、dei 与 us-gaap，严限 <=400 天内匹配；若维度拆分缺档则通过同区间分红/EPS精确反推，末位兜底最近期 10-Q/6-K 股本
        shares_merged = {
            **get_all_series(cls.SHARES_TAGS, ifrs),
            **get_all_series(cls.SHARES_TAGS, dei),
            **get_all_series(cls.SHARES_TAGS, us_gaap),
        }
        shares_val = _series_val_for_date(shares_merged, best_end, strict=core_strict) or 0.0
        if shares_val <= 0.0:
            shares_val = cls._derive_shares_by_period_ratio([us_gaap, ifrs], best_end)
        if shares_val <= 0.0:
            q_shares: Dict[str, Tuple[int, float, Dict[str, Any]]] = {}
            valid_forms = ("10-Q", "10-Q/A", "6-K", "6-K/A", "20-F", "20-F/A", "40-F", "40-F/A", "10-K", "10-K/A")
            for ns in (us_gaap, ifrs, dei):
                for tag_rank, tag in enumerate(cls.SHARES_TAGS):
                    for it in (ns.get(tag) or {}).get("units", {}).get("shares", []):
                        end_dt = it.get("end")
                        v = it.get("val")
                        if end_dt and isinstance(v, (int, float)) and v > 0 and it.get("form") in valid_forms:
                            prev_q = q_shares.get(end_dt)
                            if prev_q is None or tag_rank < prev_q[0] or (
                                tag_rank == prev_q[0] and str(it.get("filed", "")) > str(prev_q[2].get("filed", ""))
                            ):
                                q_shares[end_dt] = (tag_rank, float(v), it)
            shares_val = _series_val_for_date({d: (val, meta) for d, (_, val, meta) in q_shares.items()}, best_end, strict=False) or 0.0

        gross_profit = (rev_val - cogs_val) if cogs_val > 0 else 0.0

        # 没有经营现金流就没有自由现金流：不拿营业利润折算代替，输出时标为未披露
        fcf_val = cfo_val - capex_val if (cfo_val != 0.0 and capex_val is not None) else None

        # 4. 扩展提取当前年份真实税率、利息费用、债务期限拆分、营运资本与 SBC 等明细
        tax_exp = get_optional_for_date(cls.TAX_EXPENSE_TAGS, best_end)
        pretax_inc = get_optional_for_date(cls.PRETAX_INCOME_TAGS, best_end)
        eff_tax = effective_tax_rate(tax_exp, pretax_inc)

        interest_exp = get_optional_for_date(cls.INTEREST_EXPENSE_TAGS, best_end)
        if interest_exp is not None:
            interest_exp = abs(interest_exp)

        # 没有任何有息负债科目时：利息费用很少（阈值见 config/valuation_params.json financial_basis），按没有有息负债计；
        # 利息更多说明有债务只是没列出来，记为未披露，不当成 0
        no_debt_cap = load_valuation_params()["financial_basis"]["no_debt_max_interest_to_assets"] * max(tot_a, 0.0)
        if debt_val is None and debt_basis == _tags.DEBT_BASIS_NOT_REPORTED and float(interest_exp or 0.0) <= no_debt_cap:
            debt_val, debt_basis = 0.0, _tags.DEBT_BASIS_NONE_EVIDENT

        # 部分公司（如金矿）年报不单列营业利润：不当作 0，按税前利润 + 利息费用推算并注明口径
        op_inc_basis = "REPORTED"
        if _series_val_for_date(op_inc_series, best_end, strict=core_strict) is None and pretax_inc is not None:
            op_inc_val = float(pretax_inc) + float(interest_exp or 0.0)
            op_inc_basis = "PRETAX_PLUS_INTEREST"

        st_debt, lt_debt = debt.short_term, debt.long_term

        dep_tags = _tags.depreciation_tags(fin_basis)
        if fin_basis.get("depreciation_tag_sanity_check"):
            dep_tags = _tags.order_depreciation_tags_for_company(
                dep_tags, [us_gaap, ifrs], float(fin_basis["depreciation_min_share_of_largest"]))
        dep_val = get_optional_for_date(dep_tags, best_end)
        if dep_val is None and fin_basis.get("capex_from_filing_excerpts"):
            dep_val = _capex_excerpts.depreciation(
                cik, best_end, cfo_val, fin_basis.get("capex_filing_excerpt_files") or (),
                float(fin_basis.get("capex_filing_excerpt_cfo_tolerance", 0.001)))
        parent_eq_val = get_optional_for_date(_tags.PARENT_EQUITY_TAGS, best_end)
        nci_val = get_optional_for_date(_tags.MINORITY_INTEREST_TAGS, best_end)
        pref_val = get_optional_for_date(_tags.PREFERRED_EQUITY_TAGS, best_end)
        pref_div_raw = get_optional_for_date(_tags.PREFERRED_DIVIDEND_TAGS, best_end)
        pref_div_val = abs(pref_div_raw) if pref_div_raw is not None else None
        re_gain_val = get_optional_for_date(_tags.REAL_ESTATE_SALE_GAIN_TAGS, best_end)
        re_impair_raw = get_optional_for_date(_tags.REAL_ESTATE_IMPAIRMENT_TAGS, best_end)
        re_impair_val = abs(re_impair_raw) if re_impair_raw is not None else None
        amort_raw = get_optional_for_date(_tags.ACQUIRED_INTANGIBLE_AMORTIZATION_TAGS, best_end)
        amort_val = abs(amort_raw) if amort_raw is not None else None
        goodwill_val = get_optional_for_date(_tags.GOODWILL_TAGS, best_end)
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
        if cogs_basis == _tags.COGS_BASIS_FILING_STATEMENT_EXCERPT and prior_end:
            # 本年成本取自摘录时，上一年也按同一份摘录（同口径）；摘录没有上一年时不借成本科目里的单季数
            cogs_prior = _filing_excerpts.cost_of_revenue(cik, prior_end, rev_prior, excerpt_files, excerpt_tol)
        gp_prior = (rev_prior - cogs_prior) if (rev_prior is not None and cogs_prior is not None and cogs_prior > 0) else None
        op_inc_prior = _series_val_for_date(op_inc_series, prior_end, strict=True) if prior_end else None
        net_inc_prior = _series_val_for_date(net_inc_series, prior_end, strict=True) if prior_end else None
        assets_prior = _series_val_for_date(assets_series, prior_end, strict=True) if prior_end else None
        ar_prior = get_optional_for_date(cls.AR_TAGS, prior_end) if prior_end else None
        dep_prior = get_optional_for_date(dep_tags, prior_end) if prior_end else None
        sga_prior = get_optional_for_date(cls.SGA_TAGS, prior_end) if prior_end else None
        ca_prior = get_optional_for_date(cls.CURRENT_ASSETS_TAGS, prior_end) if prior_end else None
        cl_prior = get_optional_for_date(cls.CURRENT_LIAB_TAGS, prior_end) if prior_end else None
        ppe_prior = get_optional_for_date(cls.PPE_NET_TAGS, prior_end) if prior_end else None
        debt_prior = _tags.compose_debt(lambda tag_group: get_optional_for_date(tag_group, prior_end)).total if prior_end else None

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
                        if fcf_val is not None and fcf_val > 0 and fcf_anc > 0:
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
            cost_of_revenue_basis=cogs_basis,
            revenue_basis=revenue_basis,
            operating_income=op_inc_val,
            net_income=net_inc_val,
            operating_cash_flow=cfo_val,
            capex=capex_val,
            free_cash_flow=fcf_val,
            cash_and_equivalents=cash_val,
            total_debt=debt_val,
            total_debt_basis=debt_basis,
            capex_basis=capex_basis,
            short_term_investments=sti_val,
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
            real_estate_sale_gain=re_gain_val,
            real_estate_impairment=re_impair_val,
            acquired_intangible_amortization=amort_val,
            goodwill=goodwill_val,
            parent_equity=parent_eq_val,
            minority_interest=nci_val,
            preferred_equity=pref_val,
            preferred_dividends=pref_div_val,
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
            operating_income_basis=op_inc_basis,
            net_income_basis=net_inc_basis,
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
            "provenance": OFFICIAL_SEC_PROVENANCE,
            "reporting_currency": facts.currency,
            "currency": facts.currency,
            "total_assets": facts.total_assets,
            "total_liabilities": facts.total_liabilities,
            "stockholders_equity": facts.stockholders_equity,
            "revenue": facts.revenue,
            "cost_of_revenue": facts.cost_of_revenue if facts.cost_of_revenue > 0 else None,
            # 营业成本未披露时毛利同样未披露（不记成 0，否则会被当成 0% 毛利率）
            "gross_profit": facts.gross_profit if facts.cost_of_revenue > 0 else None,
            "cost_of_revenue_basis": facts.cost_of_revenue_basis,
            "revenue_basis": facts.revenue_basis,
            "operating_income": facts.operating_income,
            "operating_income_basis": facts.operating_income_basis,
            "net_income": facts.net_income,
            "net_income_basis": facts.net_income_basis,
            "operating_cash_flow": facts.operating_cash_flow,
            "capex": facts.capex,
            "free_cash_flow": facts.free_cash_flow,
            "cash": facts.cash_and_equivalents,
            "total_debt": facts.total_debt,
            "total_debt_basis": facts.total_debt_basis,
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
            ("capex_basis", facts.capex_basis),
            ("short_term_investments", facts.short_term_investments),
            ("real_estate_sale_gain", facts.real_estate_sale_gain),
            ("real_estate_impairment", facts.real_estate_impairment),
            ("acquired_intangible_amortization", facts.acquired_intangible_amortization),
            ("goodwill", facts.goodwill),
            ("parent_equity", facts.parent_equity),
            ("minority_interest", facts.minority_interest),
            ("preferred_equity", facts.preferred_equity),
            ("preferred_dividends", facts.preferred_dividends),
        )
        for k, v in optional_fields:
            if v is not None:
                raw_tbl[k] = v

        return {
            "facts": {
                "ticker": facts.ticker,
                "company_name": facts.company_name,
                "market": "US",
                "financial_unit": str(facts.currency or "USD").lower(),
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
                "annual_fcf_million": facts.free_cash_flow / 1_000_000.0 if facts.free_cash_flow is not None else None,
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

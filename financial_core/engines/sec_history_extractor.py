# -*- coding: utf-8 -*-
"""SEC EDGAR 多年期财报趋势与单季 10-Q 脉冲独立提取器."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from . import sec_filing_cost_excerpts as _filing_excerpts
from . import sec_filing_capex_excerpts as _capex_excerpts
from . import sec_xbrl_tags as _tags
from .data_hygiene import data_hygiene_flag
from .sec_edgar_collector import effective_tax_rate, fiscal_year_from_period_end
from .valuation_params import load_valuation_params


def _resolve_primary_filing_currency(facts: Dict[str, Any]) -> Optional[str]:
    """探测财报主体资产负债表主计价币种，防止多币种双报科目混算."""
    for ns_name in ("ifrs-full", "us-gaap"):
        ns = facts.get(ns_name) or {}
        for tag in ("Assets", "TotalAssets", "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax"):
            units = (ns.get(tag) or {}).get("units") or {}
            best_score: Optional[Tuple[str, int, int]] = None
            best_ccy: Optional[str] = None
            for u, items in units.items():
                cu = str(u).upper()
                if len(cu) != 3 or not cu.isalpha() or cu in ("PURE", "SHARES"):
                    continue
                for it in items:
                    form_s = str(it.get("form") or "")
                    if form_s in ("10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A"):
                        is_foreign_form = form_s.startswith(("20-", "40-"))
                        pref_rank = 1 if ((is_foreign_form and cu != "USD") or (not is_foreign_form and cu == "USD")) else 0
                        score = (str(it.get("end") or ""), pref_rank, len(items))
                        if best_score is None or score > best_score:
                            best_score = score
                            best_ccy = cu
            if best_ccy:
                return best_ccy
    return None


SAME_PERIOD_TOLERANCE_DAYS = 25  # 结账日相差在此以内视为同一财年
SPLIT_SIZED_JUMP = (2.0 / 3.0, 1.5)  # 股数一年内变动超出此范围，按可能的拆股/合股处理


MIN_FULL_YEAR_DAYS = 300  # 期间短于此不算完整财年
YOY_GAP_DAYS = (300, 400)  # 相邻两期结账日相隔在此范围内才算同比


def _days_apart(a: str, b: str) -> int:
    return abs((datetime.fromisoformat(a[:10]) - datetime.fromisoformat(b[:10])).days)


def _duration_days(start: Any, end: Any) -> Optional[int]:
    if not start or not end:
        return None
    try:
        return _days_apart(str(start), str(end))
    except ValueError:
        return None


def _is_consecutive_year(prev_end: str, cur_end: str) -> bool:
    gap = _duration_days(prev_end, cur_end)
    return gap is not None and YOY_GAP_DAYS[0] <= gap <= YOY_GAP_DAYS[1]


def _share_counts_by_filing(namespaces: List[Dict[str, Any]], tags: Tuple[str, ...]) -> List[Tuple[str, Dict[str, float]]]:
    """每份年报里报告的全年加权股数：[(报送日期, {结账日: 股数})]，按报送日期新到旧。

    一份年报会同时列出最近两三个财年的股数，且拆股后的年报会按拆股后口径重述往年数字；
    同一份年报内的数字口径一致，用来计算股本同比，才不会把拆股当成增发。
    """
    filings: Dict[Tuple[str, str], Tuple[str, Dict[str, float]]] = {}
    for ns in namespaces:
        for tag in tags:
            for items in ((ns.get(tag) or {}).get("units") or {}).values():
                for it in items:
                    start, end, val = it.get("start"), it.get("end"), it.get("val")
                    if (it.get("form") not in ("10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A")
                            or not start or not end or not isinstance(val, (int, float)) or val <= 0
                            or _days_apart(start, end) < 300):
                        continue
                    key = (tag, str(it.get("accn") or it.get("filed") or ""))
                    filed, by_end = filings.setdefault(key, (str(it.get("filed") or ""), {}))
                    by_end[end] = float(val)
    return sorted(filings.values(), key=lambda f: f[0], reverse=True)


def _same_filing_ratio(filings: List[Tuple[str, Dict[str, float]]], prev_end: str, cur_end: str) -> Optional[float]:
    """最近一份同时报告两个财年股数的年报中，后一年/前一年的比值；找不到时返回 None。"""
    def pick(by_end: Dict[str, float], target: str) -> Optional[float]:
        hits = [v for e, v in by_end.items() if _days_apart(e, target) <= SAME_PERIOD_TOLERANCE_DAYS]
        return hits[0] if hits else None

    for _, by_end in filings:
        prev_v, cur_v = pick(by_end, prev_end), pick(by_end, cur_end)
        if prev_v and cur_v:
            return cur_v / prev_v
    return None


def extract_multi_year_history(
    collector_cls: Any,
    companyfacts: Dict[str, Any],
    max_years: int = 4,
) -> List[Dict[str, Any]]:
    """从已归档 CompanyFacts JSON 抽取近 3-4 个完整财年三表关键走势（营收/毛利率/营业利润率/FCF/股本/ROIC）."""
    facts = companyfacts.get("facts", {})
    namespaces = [facts.get("us-gaap", {}), facts.get("ifrs-full", {})]
    dei = facts.get("dei", {})
    primary_ccy = _resolve_primary_filing_currency(facts)

    def _ann(tags: Tuple[str, ...], ns_list: Optional[List[Dict[str, Any]]] = None, use_ccy: bool = True):
        return collector_cls._collect_annual_series(
            tags, ns_list if ns_list is not None else namespaces, prefer_currency=(primary_ccy if use_ccy else None)
        )

    rev_s = _ann(collector_cls.REVENUE_TAGS)
    if not rev_s:
        return []
    cogs_s = _ann(_tags.order_cost_tags_for_company(collector_cls.COGS_TAGS, namespaces))
    op_s = _ann(collector_cls.OP_INCOME_TAGS)
    ni_s = _ann(collector_cls.NET_INCOME_TAGS)
    # 通常的净利润科目缺数的年份用“归属普通股股东净利润”补上（见 sec_xbrl_tags.NET_INCOME_COMMON_FALLBACK_TAGS）
    ni_s = {**_ann(_tags.NET_INCOME_COMMON_FALLBACK_TAGS), **ni_s}
    cfo_s = _ann(collector_cls.CFO_TAGS)
    cap_s = _ann(collector_cls.CAPEX_TAGS)
    _extra_capex_tags = _tags.capex_extra_fallback_tags(load_valuation_params()["financial_basis"])
    cap_fallback_s = {tag: _ann((tag,)) for tag in
                      _tags.CAPEX_COMPONENT_TAGS + _tags.CAPEX_SINGLE_TAGS + (_tags.CAPEX_SEGMENT_ADDITIONS_TAG,) + _extra_capex_tags}
    intang_s = _ann(collector_cls.INTANGIBLE_CAPEX_TAGS)
    cash_s = _ann(collector_cls.CASH_TAGS)
    debt_series: Dict[Tuple[str, ...], Any] = {}  # 有息负债各组科目的年度序列，按组缓存

    def _debt_at(end_dt: str) -> Optional[float]:
        """该财年末的有息负债合计（口径见 sec_xbrl_tags.compose_debt）。"""
        def value_of(tag_group: Tuple[str, ...]) -> Optional[float]:
            if tag_group not in debt_series:
                debt_series[tag_group] = _ann(tag_group)
            return collector_cls._match_series_val(debt_series[tag_group], end_dt, strict=True)
        return _tags.compose_debt(value_of).total

    eq_s = _ann(("StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", "Equity"))
    tax_s = _ann(collector_cls.TAX_EXPENSE_TAGS)
    pre_s = _ann(collector_cls.PRETAX_INCOME_TAGS)
    sh_s = {**_ann(collector_cls.SHARES_TAGS, [dei], False), **_ann(collector_cls.SHARES_TAGS, namespaces, False)}

    fiscal_keys = data_hygiene_flag("history_fiscal_period_keys")
    by_year: Dict[int, str] = {}
    for end_dt, (_, meta) in rev_s.items():
        if not meta.get("_is_full_year", True):
            continue
        if fiscal_keys:
            # 按财年编号归行：1 月头两周结账的 52/53 周财年算前一年（强生 2022-01-02 是 2021 财年），
            # 不足 300 天的过渡期不当完整财年；同一财年有两段（改结账日后重述的 12 个月）取结账日晚的
            dur = _duration_days(meta.get("start"), end_dt)
            if dur is not None and dur < MIN_FULL_YEAR_DAYS:
                continue
            yr = fiscal_year_from_period_end(end_dt) or int(meta.get("fy") or 0)
        else:
            yr = int(str(end_dt)[:4]) if str(end_dt)[:4].isdigit() else int(meta.get("fy") or 0)
        if yr > 1990 and (yr not in by_year or end_dt > by_year[yr]):
            by_year[yr] = end_dt

    # 营业成本与估值同一规则（config/valuation_params.json financial_basis）：只认与营业收入同一期间的数，
    # 不拿年报里附带的单季数当全年；汇总数据只有分段成本时用年报利润表页面摘录的合计
    fin_basis = load_valuation_params()["financial_basis"]
    same_period_cost = bool(fin_basis["cost_of_revenue_same_period_only"])
    excerpt_files = fin_basis["cost_of_revenue_filing_excerpt_files"] if fin_basis["cost_of_revenue_from_filing_excerpts"] else ()
    cik = str(companyfacts.get("cik", "")).zfill(10)

    selected_years = sorted(by_year.keys())[-(max_years + 1):]
    rows: List[Dict[str, Any]] = []
    for yr in selected_years:
        end_dt = by_year[yr]
        rev, meta = rev_s[end_dt]
        row_cogs_s = cogs_s
        if same_period_cost:
            row_cogs_s = {d: vm for d, vm in cogs_s.items()
                          if vm[1].get("_is_full_year", True) or vm[1].get("start") == meta.get("start")}
        cogs = collector_cls._match_series_val(row_cogs_s, end_dt, strict=True)
        if (cogs is None or cogs <= 0) and excerpt_files:
            cogs = _filing_excerpts.cost_of_revenue(
                cik, end_dt, rev, excerpt_files, float(fin_basis["cost_of_revenue_filing_excerpt_revenue_tolerance"]))
        gp = (rev - cogs) if (cogs is not None and cogs > 0) else None
        ebit = collector_cls._match_series_val(op_s, end_dt, strict=True)
        ni = collector_cls._match_series_val(ni_s, end_dt, strict=True)
        cfo = collector_cls._match_series_val(cfo_s, end_dt, strict=True)
        cap = collector_cls._match_series_val(cap_s, end_dt, strict=True)
        if cap is None:
            cap, _ = _tags.fallback_capex(
                lambda group, d=end_dt: collector_cls._match_series_val(cap_fallback_s[group[0]], d, strict=True),
                use_segment_additions=bool(fin_basis.get("capex_from_segment_additions", False)),
                extra_tags=_extra_capex_tags)
        if cap is None and fin_basis.get("capex_from_filing_excerpts"):
            cap = _capex_excerpts.capital_expenditure(
                cik, end_dt, cfo, fin_basis.get("capex_filing_excerpt_files") or (),
                float(fin_basis.get("capex_filing_excerpt_cfo_tolerance", 0.001)))
        icx = abs(collector_cls._match_series_val(intang_s, end_dt, strict=True) or 0.0)
        # 资本开支未披露时自由现金流也记未披露，不把整笔经营现金流当成自由现金流
        fcf = (cfo - abs(cap)) if (cfo is not None and cap is not None) else None
        cash = collector_cls._match_series_val(cash_s, end_dt, strict=True)
        debt = _debt_at(end_dt)
        eq = collector_cls._match_series_val(eq_s, end_dt, strict=True)
        shares = collector_cls._match_series_val(sh_s, end_dt, strict=True)
        tax_e = collector_cls._match_series_val(tax_s, end_dt, strict=True)
        pre_i = collector_cls._match_series_val(pre_s, end_dt, strict=True)
        # 与估值同一口径：实际税率规则与区间见 sec_edgar_collector.effective_tax_rate，取不到时用美国法定税率
        eff_tax = effective_tax_rate(tax_e, pre_i)
        if eff_tax is None:
            eff_tax = load_valuation_params()["cost_of_capital"]["statutory_tax_rate"]["US"]
        inv_cap = (eq + (debt or 0.0) - (cash or 0.0)) if eq is not None else None
        roic_pct = round((ebit * (1.0 - eff_tax) / inv_cap) * 100.0, 2) if (ebit is not None and inv_cap and inv_cap > 1e6) else None
        rows.append({
            "fiscal_year": yr,
            "period_end": end_dt,
            "form": str(meta.get("form") or "10-K"),
            "currency": str(meta.get("_unit") or primary_ccy or "USD").upper(),
            "revenue": rev,
            "gross_margin_pct": round((gp / rev) * 100.0, 2) if (gp is not None and rev > 0) else None,
            "operating_margin_pct": round((ebit / rev) * 100.0, 2) if (ebit is not None and rev > 0) else None,
            "net_income": ni,
            "free_cash_flow": fcf,
            "fcf_margin_pct": round((fcf / rev) * 100.0, 2) if (fcf is not None and rev > 0) else None,
            "intangible_capex": icx if icx > 0 else None,
            "diluted_shares": shares,
            "cash": cash,
            "total_debt": debt,
            "roic_pct": roic_pct,
            "revenue_yoy_pct": None,
            "fcf_yoy_pct": None,
            "shares_yoy_pct": None,
        })

    share_filings = _share_counts_by_filing(namespaces, collector_cls.SHARES_TAGS)
    share_ratios: Dict[int, float] = {}
    for idx in range(1, len(rows)):
        prev, cur = rows[idx - 1], rows[idx]
        if fiscal_keys and not _is_consecutive_year(prev["period_end"], cur["period_end"]):
            # 相邻两行结账日不是相隔约一年（中间缺年、改结账日的过渡期），不算同比
            continue
        if prev["revenue"] and prev["revenue"] > 0 and cur["revenue"] is not None:
            cur["revenue_yoy_pct"] = round(((cur["revenue"] - prev["revenue"]) / prev["revenue"]) * 100.0, 2)
        if prev["free_cash_flow"] and prev["free_cash_flow"] > 0 and cur["free_cash_flow"] is not None:
            cur["fcf_yoy_pct"] = round(((cur["free_cash_flow"] - prev["free_cash_flow"]) / abs(prev["free_cash_flow"])) * 100.0, 2)
        ratio = _same_filing_ratio(share_filings, prev["period_end"], cur["period_end"])
        if ratio is None and prev["diluted_shares"] and cur["diluted_shares"]:
            # 没有同一份年报对照（如只报期末股数）时，变动在拆股量级以内才直接相除；更大的跳变可能是拆股，不硬算
            raw = cur["diluted_shares"] / prev["diluted_shares"]
            ratio = raw if SPLIT_SIZED_JUMP[0] < raw < SPLIT_SIZED_JUMP[1] else None
        if ratio is not None:
            share_ratios[idx] = ratio
            cur["shares_yoy_pct"] = round((ratio - 1.0) * 100.0, 2)

    # 往年股数统一折算到最新一年的口径（拆股后可比），仅在逐年都有同一份年报对照时折算
    for idx in range(len(rows) - 1, 0, -1):
        cur, prev = rows[idx], rows[idx - 1]
        if idx not in share_ratios or not cur["diluted_shares"] or not prev["diluted_shares"]:
            break
        restated = cur["diluted_shares"] / share_ratios[idx]
        if abs(restated / prev["diluted_shares"] - 1.0) > 0.01:
            prev["diluted_shares"] = restated
            prev["shares_restated_to_latest_basis"] = True

    return rows[-max_years:]


def extract_latest_quarterly_pulse(collector_cls: Any, companyfacts: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """从 CompanyFacts 提取最新单季 10-Q/10-K 营收与同比增速 (隔离 55~118 天单季并严格保持单币种)."""
    facts = companyfacts.get("facts", {})
    namespaces = [facts.get("us-gaap", {}), facts.get("ifrs-full", {})]
    primary_ccy = _resolve_primary_filing_currency(facts)

    def _collect_quarters_by_ccy(tag_list: Tuple[str, ...]) -> Dict[str, Dict[str, Tuple[float, Dict[str, Any]]]]:
        by_ccy: Dict[str, Dict[str, Tuple[float, Dict[str, Any]]]] = {}
        for ns in namespaces:
            for tag in tag_list:
                for u, items in (ns.get(tag) or {}).get("units", {}).items():
                    ccy_u = str(u).upper()
                    if len(ccy_u) != 3 or not ccy_u.isalpha() or ccy_u in ("PURE", "SHARES"):
                        continue
                    qmap = by_ccy.setdefault(ccy_u, {})
                    for it in items:
                        fr = str(it.get("frame") or "")
                        if not (len(fr) == 8 and fr.startswith("CY") and fr[2:6].isdigit() and fr[6] == "Q" and fr[7] in "1234"):
                            continue
                        st_dt, end_dt, val = it.get("start"), it.get("end"), it.get("val")
                        if not end_dt or not isinstance(val, (int, float)):
                            continue
                        if st_dt:
                            try:
                                days = (datetime.fromisoformat(end_dt[:10]) - datetime.fromisoformat(st_dt[:10])).days
                                if not (55 <= days <= 118):
                                    continue
                            except ValueError:
                                continue
                        prev = qmap.get(fr)
                        if prev is None or str(it.get("filed", "")) > str(prev[1].get("filed", "")):
                            qmap[fr] = (float(val), it)
        return by_ccy

    rev_by_ccy = _collect_quarters_by_ccy(collector_cls.REVENUE_TAGS)
    if not rev_by_ccy:
        return None
    if primary_ccy and rev_by_ccy.get(primary_ccy):
        chosen_ccy = primary_ccy
    else:
        chosen_ccy = max(rev_by_ccy.keys(), key=lambda c: (sorted(rev_by_ccy[c].keys())[-1], len(rev_by_ccy[c])))
    rev_q = rev_by_ccy[chosen_ccy]
    latest_fr = sorted(rev_q.keys())[-1]
    rev_cur, meta_cur = rev_q[latest_fr]
    yr_cur = int(latest_fr[2:6])
    prior_fr = f"CY{yr_cur - 1}Q{latest_fr[7]}"
    rev_yoy = None
    if prior_fr in rev_q and rev_q[prior_fr][0] > 0:
        rev_yoy = round(((rev_cur - rev_q[prior_fr][0]) / rev_q[prior_fr][0]) * 100.0, 2)

    op_q = _collect_quarters_by_ccy(collector_cls.OP_INCOME_TAGS).get(chosen_ccy, {})
    ni_q = _collect_quarters_by_ccy(collector_cls.NET_INCOME_TAGS).get(chosen_ccy, {})
    ebit_cur = op_q[latest_fr][0] if latest_fr in op_q else None
    ni_cur = ni_q[latest_fr][0] if latest_fr in ni_q else None
    return {
        "frame": latest_fr,
        "period_end": str(meta_cur.get("end") or ""),
        "form": str(meta_cur.get("form") or "10-Q"),
        "currency": chosen_ccy,
        "revenue": rev_cur,
        "revenue_yoy_pct": rev_yoy,
        "operating_income": ebit_cur,
        "operating_margin_pct": round((ebit_cur / rev_cur) * 100.0, 2) if (ebit_cur is not None and rev_cur > 0) else None,
        "net_income": ni_cur,
    }

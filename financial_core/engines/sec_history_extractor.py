# -*- coding: utf-8 -*-
"""SEC EDGAR 多年期财报趋势与单季 10-Q 脉冲独立提取器."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple


def extract_multi_year_history(
    collector_cls: Any,
    companyfacts: Dict[str, Any],
    max_years: int = 4,
) -> List[Dict[str, Any]]:
    """从已归档 CompanyFacts JSON 抽取近 3-4 个完整财年三表关键走势（营收/毛利率/营业利润率/FCF/股本/ROIC）."""
    facts = companyfacts.get("facts", {})
    namespaces = [facts.get("us-gaap", {}), facts.get("ifrs-full", {})]
    dei = facts.get("dei", {})
    rev_s = collector_cls._collect_annual_series(collector_cls.REVENUE_TAGS, namespaces)
    if not rev_s:
        return []
    cogs_s = collector_cls._collect_annual_series(collector_cls.COGS_TAGS, namespaces)
    op_s = collector_cls._collect_annual_series(collector_cls.OP_INCOME_TAGS, namespaces)
    ni_s = collector_cls._collect_annual_series(collector_cls.NET_INCOME_TAGS, namespaces)
    cfo_s = collector_cls._collect_annual_series(collector_cls.CFO_TAGS, namespaces)
    cap_s = collector_cls._collect_annual_series(collector_cls.CAPEX_TAGS, namespaces)
    intang_s = collector_cls._collect_annual_series(collector_cls.INTANGIBLE_CAPEX_TAGS, namespaces)
    cash_s = collector_cls._collect_annual_series(collector_cls.CASH_TAGS, namespaces)
    debt_s = collector_cls._collect_annual_series(collector_cls.TOTAL_DEBT_TAGS, namespaces)
    st_debt_s = collector_cls._collect_annual_series(collector_cls.SHORT_TERM_DEBT_TAGS, namespaces)
    lt_debt_s = collector_cls._collect_annual_series(collector_cls.LONG_TERM_DEBT_TAGS, namespaces)
    eq_s = collector_cls._collect_annual_series(("StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", "Equity"), namespaces)
    tax_s = collector_cls._collect_annual_series(collector_cls.TAX_EXPENSE_TAGS, namespaces)
    pre_s = collector_cls._collect_annual_series(collector_cls.PRETAX_INCOME_TAGS, namespaces)
    sh_s = {**collector_cls._collect_annual_series(collector_cls.SHARES_TAGS, [dei]), **collector_cls._collect_annual_series(collector_cls.SHARES_TAGS, namespaces)}

    by_year: Dict[int, str] = {}
    for end_dt, (_, meta) in rev_s.items():
        if not meta.get("_is_full_year", True):
            continue
        yr = int(str(end_dt)[:4]) if str(end_dt)[:4].isdigit() else int(meta.get("fy") or 0)
        if yr > 1990 and (yr not in by_year or end_dt > by_year[yr]):
            by_year[yr] = end_dt

    selected_years = sorted(by_year.keys())[-(max_years + 1):]
    rows: List[Dict[str, Any]] = []
    for yr in selected_years:
        end_dt = by_year[yr]
        rev, meta = rev_s[end_dt]
        cogs = collector_cls._match_series_val(cogs_s, end_dt, strict=True)
        gp = (rev - cogs) if (cogs is not None and cogs > 0) else None
        ebit = collector_cls._match_series_val(op_s, end_dt, strict=True)
        ni = collector_cls._match_series_val(ni_s, end_dt, strict=True)
        cfo = collector_cls._match_series_val(cfo_s, end_dt, strict=True)
        cap = abs(collector_cls._match_series_val(cap_s, end_dt, strict=True) or 0.0)
        icx = abs(collector_cls._match_series_val(intang_s, end_dt, strict=True) or 0.0)
        fcf = (cfo - cap) if cfo is not None else None
        cash = collector_cls._match_series_val(cash_s, end_dt, strict=True)
        debt = collector_cls._match_series_val(debt_s, end_dt, strict=True)
        if not debt or debt <= 0:
            st_v = collector_cls._match_series_val(st_debt_s, end_dt, strict=True) or 0.0
            lt_v = collector_cls._match_series_val(lt_debt_s, end_dt, strict=True) or 0.0
            if st_v + lt_v > 0:
                debt = st_v + lt_v
        eq = collector_cls._match_series_val(eq_s, end_dt, strict=True)
        shares = collector_cls._match_series_val(sh_s, end_dt, strict=True)
        tax_e = collector_cls._match_series_val(tax_s, end_dt, strict=True)
        pre_i = collector_cls._match_series_val(pre_s, end_dt, strict=True)
        eff_tax = (max(0.05, min(0.40, tax_e / pre_i)) if (tax_e is not None and pre_i and pre_i > 0 and 0 <= tax_e <= pre_i * 0.6) else 0.21)
        inv_cap = (eq + (debt or 0.0) - (cash or 0.0)) if eq is not None else None
        roic_pct = round((ebit * (1.0 - eff_tax) / inv_cap) * 100.0, 2) if (ebit is not None and inv_cap and inv_cap > 1e6) else None
        rows.append({
            "fiscal_year": yr,
            "period_end": end_dt,
            "form": str(meta.get("form") or "10-K"),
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

    for idx in range(1, len(rows)):
        prev, cur = rows[idx - 1], rows[idx]
        if prev["revenue"] and prev["revenue"] > 0 and cur["revenue"] is not None:
            cur["revenue_yoy_pct"] = round(((cur["revenue"] - prev["revenue"]) / prev["revenue"]) * 100.0, 2)
        if prev["free_cash_flow"] and prev["free_cash_flow"] > 0 and cur["free_cash_flow"] is not None:
            cur["fcf_yoy_pct"] = round(((cur["free_cash_flow"] - prev["free_cash_flow"]) / abs(prev["free_cash_flow"])) * 100.0, 2)
        if prev["diluted_shares"] and prev["diluted_shares"] > 0 and cur["diluted_shares"] is not None:
            cur["shares_yoy_pct"] = round(((cur["diluted_shares"] - prev["diluted_shares"]) / prev["diluted_shares"]) * 100.0, 2)

    return rows[-max_years:]


def extract_latest_quarterly_pulse(collector_cls: Any, companyfacts: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """从 CompanyFacts 提取最新单季 10-Q/10-K 营收与同比增速 (严格隔离 55~118 天独立单季口径)."""
    facts = companyfacts.get("facts", {})
    namespaces = [facts.get("us-gaap", {}), facts.get("ifrs-full", {})]

    def _collect_quarters(tag_list: Tuple[str, ...]) -> Dict[str, Tuple[float, Dict[str, Any]]]:
        qmap: Dict[str, Tuple[float, Dict[str, Any]]] = {}
        for ns in namespaces:
            for tag in tag_list:
                for u, items in (ns.get(tag) or {}).get("units", {}).items():
                    if str(u).upper() not in ("USD", "EUR", "JPY", "CAD", "GBP"):
                        continue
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
        return qmap

    rev_q = _collect_quarters(collector_cls.REVENUE_TAGS)
    if not rev_q:
        return None
    latest_fr = sorted(rev_q.keys())[-1]
    rev_cur, meta_cur = rev_q[latest_fr]
    yr_cur = int(latest_fr[2:6])
    prior_fr = f"CY{yr_cur - 1}Q{latest_fr[7]}"
    rev_yoy = None
    if prior_fr in rev_q and rev_q[prior_fr][0] > 0:
        rev_yoy = round(((rev_cur - rev_q[prior_fr][0]) / rev_q[prior_fr][0]) * 100.0, 2)

    op_q = _collect_quarters(collector_cls.OP_INCOME_TAGS)
    ni_q = _collect_quarters(collector_cls.NET_INCOME_TAGS)
    ebit_cur = op_q[latest_fr][0] if latest_fr in op_q else None
    ni_cur = ni_q[latest_fr][0] if latest_fr in ni_q else None
    return {
        "frame": latest_fr,
        "period_end": str(meta_cur.get("end") or ""),
        "form": str(meta_cur.get("form") or "10-Q"),
        "revenue": rev_cur,
        "revenue_yoy_pct": rev_yoy,
        "operating_income": ebit_cur,
        "operating_margin_pct": round((ebit_cur / rev_cur) * 100.0, 2) if (ebit_cur is not None and rev_cur > 0) else None,
        "net_income": ni_cur,
    }

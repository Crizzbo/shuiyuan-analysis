# -*- coding: utf-8 -*-
"""25 大专业量化与金融估值模型全息计算套件 (comprehensive_finance_suite.py).

严格遵循《AGENTS.md》与《CLAUDE.md》：
1. 全面汇集系统内 25 大经过严格数理证明与工程实现的专业金融模型；
2. 涵盖七大投研核心领域：
   - 估值走廊模型群 (多阶段DCF、反向DCF、EBO剩余收益、固定DCF、NAV净资产、乘数估值、REITs桥接、巴菲特股东盈余)
   - 资本成本与杜邦拆解群 (WACC资本成本、杜邦五因子分解)
   - 信用与破产预警群 (Merton结构化违约距离、Altman Z-Score破产预警)
   - 法证与舞弊排查群 (Beneish M-Score 8因子舞弊排雷、资产负债表刚性平账自检)
   - 微观流动性与波动率群 (Amihud价格冲击、GARCH(1,1)条件异方差、卡尔曼滤波均值回归)
   - 资产配置与衍生品群 (Black-Litterman贝叶斯收缩、CRR美式期权二叉树、SVI波动率曲面、蒙特卡洛多路径模拟、组合量化绩效)
   - 趋势选股与形态收敛群 (Minervini SEPA第二阶段与VCP收缩形态、投资现金流IRR/NPV、不定期XIRR)
3. 真实数据打通铁律：全量模型 100% 动态消费标的官方三表底稿、日线行情现价与宏观折现率，严禁静态假造数字；
4. 严格边界防御：所有模型均受有限责任下界、除零除负防御与浮点溢出截断保护；
5. 持久化落盘与单一事实来源 (SSOT)：结果输出至 data/indicators/finance_calc_latest.json，供终端全模块直接复用。
"""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Optional

from financial_core.engines.cost_of_debt import resolve_cost_of_debt
from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway
from financial_core.engines.valuation_params import load_valuation_params

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


SUITE_ENGINE_VERSION = "2026.12.13-interp1"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _pending_model_entry(
    model_id: str,
    name_zh: str,
    category: str,
    theory_origin: str,
    reason_text: str,
    missing_reasons: List[str],
    flag_key: str = "requires_filing_data",
) -> Dict[str, Any]:
    """当官方三表、报价或日线序列尚未齐备时，严格拒绝对模型编造虚假默认值."""
    return {
        "model_id": model_id,
        "name_zh": name_zh,
        "category": category,
        "status": "REQUIRES_FILING_DATA",
        "execution_ms": 0.0,
        "theory_origin": theory_origin,
        "output_summary": reason_text,
        "details": {flag_key: True, "missing_reasons": list(missing_reasons)},
    }


def _non_corporate_model_entry(
    model_id: str,
    name_zh: str,
    category: str,
    theory_origin: str,
    reason_text: str = "非企业经营实体（ETF/贵金属信托/市场指数）无企业经营三表或债务结构，物理不适用本模型。",
    ticker: str = "",
) -> Dict[str, Any]:
    """统一生成非运营企业实体（ETF/信托/指数）的明确不适用契约卡片."""
    return {
        "model_id": model_id,
        "name_zh": name_zh,
        "category": category,
        "status": "NOT_APPLICABLE_NON_CORPORATE",
        "execution_ms": 0.0,
        "theory_origin": theory_origin,
        "output_summary": reason_text,
        "details": {
            "status": "NOT_APPLICABLE_NON_CORPORATE",
            "ticker": ticker,
            "data_completeness": "NOT_APPLICABLE",
        },
    }


def quote_basis_fingerprint(quotes_map: Dict[str, Any], ticker: str) -> Dict[str, Any]:
    """核算所依据的报价状态（时效判定、交易时段、价格、来源批次）。

    报价是否有效由时效门禁按“当前时间”判定：同一份行情，周五盘中算作有效，
    到周一可能已过期。核算结果落盘时记下这份状态，读取缓存时按当前时间重新判定，
    不一致即重算，避免把旧时段的“有效报价”结论当作当前结论展示。
    """
    quote = quotes_map.get(ticker) or {}
    return {
        "data_status": quote.get("data_status"),
        "session_type": quote.get("session_type"),
        "is_valid": bool(quote.get("is_valid")),
        "price": quote.get("price"),
        "source_file": quote.get("source_file"),
    }


def _extract_company_real_inputs(ticker: str, svc: Optional[Any] = None) -> Dict[str, Any]:
    """从官方底账、行情数据源与历史日线中穿透提取企业真实财务与量价事实 (零虚假补数)."""
    import re
    from finance_tools.governance_and_pipeline.service import calculate
    from financial_core.engines.company_facts_normalizer import build_normalized_company_facts
    from financial_core.engines.multi_asset_screening_engine import AssetClassClassifier
    from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway
    from finance_tools.governance_and_pipeline.company_names import company_identity
    from financial_reporting.terminal_mixins._common import (
        resolve_empirical_risk_profile,
        resolve_verified_archive_quote_fallback,
    )
    from financial_reporting.valuation_anchor import capital_inputs, corridor_anchor, residual_income_anchor
    from financial_core.engines.valuation_profile import resolve_valuation_profile
    from financial_reporting.watersource_terminal_service import WatersourceTerminalService

    clean_ticker = (ticker or "NVDA").strip().upper()
    is_valid_ticker = bool(
        re.fullmatch(r"[A-Z0-9.\-\^]{1,12}", clean_ticker)
        and clean_ticker not in ("UNKNOWN", "UNKNOWN_CO", "US_JP_UNIVERSE", "NONE")
    )
    is_jp = QuoteFreshnessGateway.market_of_ticker(clean_ticker) == "JP"
    currency_symbol = "¥" if is_jp else "$"

    svc = svc or WatersourceTerminalService()
    quotes_map, _ = svc._read_latest_raw_quotes()
    quote = quotes_map.get(clean_ticker) or {}
    market = quote.get("market") or ("JP" if is_jp else "US")
    is_jp = market == "JP"
    currency_symbol = "¥" if is_jp else "$"

    price: Optional[float] = None
    raw_p = quote.get("price") if (quote.get("is_valid") and quote.get("price")) else None
    if raw_p is not None:
        try:
            cand_p = float(raw_p)
            if cand_p > 0:
                price = cand_p
        except (TypeError, ValueError):
            price = None
    expected_currency = "JPY" if is_jp else "USD"
    if (price is None or price <= 0) and is_valid_ticker and bool(quotes_map):
        arch_q = resolve_verified_archive_quote_fallback(svc, clean_ticker, market, expected_currency, quotes_map)
        if arch_q:
            price = float(arch_q["price"])
    has_real_price = is_valid_ticker and price is not None and price > 0

    ohlcv_entry = svc._load_single_ticker_ohlcv(clean_ticker)
    if not ohlcv_entry:
        ohlcv_index = svc._load_ohlcv_archive_index()
        ohlcv_entry = ohlcv_index.get(clean_ticker) or ohlcv_index.get(clean_ticker.removesuffix(".T"))
    ohlcv_bars: List[Dict[str, Any]] = []
    if ohlcv_entry and len(ohlcv_entry[1]) >= 2:
        ohlcv_bars = [b for b in ohlcv_entry[1] if b.get("close") and float(b["close"]) > 0]
    has_real_ohlcv = is_valid_ticker and len(ohlcv_bars) >= 30

    dossier = UnifiedDataCollectionGateway.load_verified_batch_dossier(clean_ticker) if is_valid_ticker else None
    raw_table = (dossier or {}).get("raw_financials_table") or {}
    overview = (dossier or {}).get("overview") or {}

    try:
        from finance_tools.governance_and_pipeline.financial_analysis_gateway import FinancialAnalysisGateway
        ind_rep = FinancialAnalysisGateway.get_instance().analyze_industry(clean_ticker)
        industry_id = str(getattr(ind_rep, "industry_id", "") or overview.get("industry_id") or "")
    except Exception:
        industry_id = str(overview.get("industry_id") or "")

    nf = build_normalized_company_facts(
        ticker=clean_ticker,
        market=market,
        display_currency=expected_currency,
        raw_table=raw_table,
        dossier=dossier,
        cur_price=float(price) if (price and float(price) > 0) else None,
        quotes_map=quotes_map,
        data_dir=svc.data_dir,
        is_financial_industry=(industry_id in ("banks", "insurance")),
    )
    rev, gross_profit, op_inc, net_inc = nf.revenue, nf.gross_profit, nf.operating_income, nf.net_income
    ocf, capex, fcf = nf.operating_cash_flow, nf.capex, nf.free_cash_flow
    assets, equity, liabilities = nf.total_assets, nf.stockholders_equity, nf.total_liabilities
    cash, debt, shares = nf.cash, nf.total_debt, nf.diluted_shares
    raw_table = nf.normalized_table
    # 银行、保险、托管与券商：年报多不单列资本开支，与个股估值页同样按经营现金流列示（这些公司按剩余收益估值，不用这个数）
    suite_vp = load_valuation_params()
    if (fcf is None and ocf is not None and suite_vp["financial_basis"].get("suite_financials_use_operating_cash_flow", True)
            and industry_id and resolve_valuation_profile(clean_ticker, industry_id)["financial_balance_sheet"]):
        fcf = ocf

    missing_reasons: List[str] = []
    if not is_valid_ticker:
        missing_reasons.append("非有效股票代码/非上市实体")
    if not has_real_price:
        missing_reasons.append("实时或最近收盘有效报价")
    if rev is None or net_inc is None or op_inc is None:
        missing_reasons.append("利润表核心营收与盈利")
    if assets is None or equity is None or liabilities is None or cash is None or debt is None:
        missing_reasons.append("资产负债表与债务结构")
    if fcf is None or shares is None or shares <= 0:
        missing_reasons.append("自由现金流或稀释总股本")

    if nf.adr_currency_blocked:
        missing_reasons.append(f"SEC 20-F/40-F 财报原币种 [{nf.adr_currency_blocked}] 与交易币种 [{expected_currency}] 不一致，已拦截混合测算")
    if nf.adr_ratio_unregistered:
        missing_reasons.append("境外公司在美上市证券与普通股的换股比例未登记，已拦截按股测算")

    has_real_filings = (
        is_valid_ticker
        and not nf.adr_currency_blocked
        and not nf.adr_ratio_unregistered
        and rev is not None and op_inc is not None and net_inc is not None and fcf is not None
        and assets is not None and assets > 0 and equity is not None and liabilities is not None
        and cash is not None and debt is not None and shares is not None and shares > 0
    )

    # 宏观无风险利率与 ERP（严格与 ValuationMixin 同源，支持 MOF JGB10Y & FRED/TNX）
    rf_rate: Optional[float] = None
    if hasattr(svc, "_resolve_risk_free_baseline"):
        rf_rate, _, _ = svc._resolve_risk_free_baseline(market, quotes_map=quotes_map)
    if rf_rate is None and is_jp:
        missing_reasons.append("JPY 币种无风险利率官方归档")

    from financial_reporting.market_calibration import fear_index_reading, resolve_cost_of_capital_choice

    raw_vix = fear_index_reading(quotes_map)
    identity = company_identity(clean_ticker, market)
    comp_name_resolved = identity["display_name"]
    is_non_corp = AssetClassClassifier.is_non_corporate_instrument(clean_ticker, identity["official_name"] or comp_name_resolved)
    emp_risk = resolve_empirical_risk_profile(svc, clean_ticker, market, preloaded_bars=ohlcv_bars)
    # 贝塔与风险溢价与个股估值同一取值规则（行业收缩贝塔；中性用市场隐含风险溢价）
    # 税率区间、法定税率、永续增速与折现率最小间隔与个股估值同一来源（config/valuation_params.json）
    vp = load_valuation_params()
    vp_market = "JP" if is_jp else "US"
    tax_lo, tax_hi = vp["cost_of_capital"]["effective_tax_rate_bounds"]
    raw_eff_tax = nf.effective_tax_rate
    tax_rate = (round(max(tax_lo, min(tax_hi, raw_eff_tax)), 4) if raw_eff_tax is not None
                else vp["cost_of_capital"]["statutory_tax_rate"][vp_market])
    tax_basis = "XBRL_EFFECTIVE" if raw_eff_tax is not None else "STATUTORY_FALLBACK"
    pre_market_cap = (price or 0.0) * (shares or 0.0)
    choice = resolve_cost_of_capital_choice(
        svc, ticker=clean_ticker, market=market, industry_id=industry_id, quote=quote, raw_vix=raw_vix,
        preloaded_bars=ohlcv_bars,
        debt_to_equity=max(0.0, debt or 0.0) / pre_market_cap if pre_market_cap > 0 else None,
        tax_rate=tax_rate,
    )
    beta, beta_basis, macro_erp = choice.beta, choice.beta_basis, choice.base_erp
    # 个股页展示的那一份估值（当日快照优先）：有则无风险利率、贝塔与资本成本全部取自它，与估值区间同一口径
    display_valuation = None
    if has_real_filings and has_real_price and not is_non_corp and hasattr(svc, "resolve_display_valuation"):
        display_valuation, _, _ = svc.resolve_display_valuation(clean_ticker, quotes_map=quotes_map, as_of_iso=None, market=market)
    page_capital = capital_inputs(display_valuation)
    if page_capital:
        rf_rate = page_capital["risk_free_rate"]
        if isinstance(page_capital["beta"], (int, float)):
            beta = float(page_capital["beta"])
    realized_vol_pct = emp_risk.get("realized_vol_60d_pct")

    terminal_growth = vp["discount"]["terminal_growth"][vp_market]
    min_gap = vp["discount"]["min_gap_over_terminal_growth"]

    raw_rev_cagr = nf.revenue_cagr_3y
    raw_fcf_cagr = nf.fcf_cagr_3y
    blended_cagr: Optional[float] = None
    if raw_rev_cagr is not None and raw_fcf_cagr is not None:
        blended_cagr = 0.6 * raw_rev_cagr + 0.4 * raw_fcf_cagr
    elif raw_rev_cagr is not None:
        blended_cagr = raw_rev_cagr
    elif raw_fcf_cagr is not None:
        blended_cagr = raw_fcf_cagr

    if vp["growth"].get("suite_fallback_from_base_rates") and not is_jp and raw_rev_cagr is not None:
        # 个股页没有现金流折现估值时：与个股估值同一份历史规律表（中性情景营收路径，不含现金转化率回归），不另用一套分档
        from financial_core.engines.valuation_corridor_builder import base_revenue_growth_path
        growth_rates = base_revenue_growth_path(industry_id, raw_rev_cagr, terminal_growth, op_inc, rev, vp)
        growth_basis = "OFFICIAL_BASE_RATES"
    elif blended_cagr is not None:
        g1 = round(max(0.02, min(0.28, blended_cagr)), 4)
        g2 = round(max(terminal_growth + 0.005, g1 * 0.78 + terminal_growth * 0.22), 4)
        g3 = round(max(terminal_growth + 0.005, g1 * 0.58 + terminal_growth * 0.42), 4)
        growth_rates = [g1, g2, g3]
        growth_basis = "XBRL_HISTORICAL_CAGR"
    else:
        # 没有历史增速时不按代码分档给默认增速；个股页有现金流折现估值时下面会改用它的增长路径
        growth_rates = []
        growth_basis = "NO_HISTORICAL_GROWTH"

    scale = 1e6 if (has_real_filings and shares > 1e6 and abs(rev) > 1e6) else 1.0
    rev_m = (rev / scale) if rev is not None else 0.0
    cogs_m = (nf.cost_of_revenue / scale) if nf.cost_of_revenue is not None else 0.0
    gross_profit_m = (gross_profit / scale) if gross_profit is not None else 0.0
    op_inc_m = (op_inc / scale) if op_inc is not None else 0.0
    net_inc_m = (net_inc / scale) if net_inc is not None else 0.0
    fcf_m = (fcf / scale) if fcf is not None else 0.0
    assets_m = (assets / scale) if assets is not None else 0.0
    equity_m = (equity / scale) if equity is not None else 0.0
    liabilities_m = (liabilities / scale) if liabilities is not None else 0.0
    cash_m = (cash / scale) if cash is not None else 0.0
    debt_m = (debt / scale) if debt is not None else 0.0
    shares_m = (shares / scale) if shares is not None else 0.0
    if capex is not None:
        capex_m = abs(capex) / scale
    elif ocf is not None and fcf is not None:
        capex_m = max(0.0, abs(ocf - fcf) / scale)
    else:
        capex_m = 0.0

    ex_f = nf.extra_fields
    ar_m = (ex_f["accounts_receivable"] / scale) if ex_f.get("accounts_receivable") is not None else 0.0
    dep_m = (nf.depreciation / scale) if nf.depreciation is not None else 0.0
    net_debt_m = debt_m - cash_m
    market_cap_m = (price * shares_m) if (has_real_price and shares_m > 0) else 0.0

    def _scaled(val: Optional[float]) -> Optional[float]:
        return (val / scale) if val is not None else None

    interest_exp_m = _scaled(nf.interest_expense)
    st_debt_m = _scaled(nf.short_term_debt)
    lt_debt_m = _scaled(nf.long_term_debt)
    ca_m = _scaled(ex_f.get("current_assets"))
    cl_m = _scaled(ex_f.get("current_liabilities"))
    wc_m = _scaled(ex_f.get("working_capital"))
    re_m = _scaled(ex_f.get("retained_earnings"))
    ppe_m = _scaled(ex_f.get("ppe_net"))
    sga_m = _scaled(ex_f.get("sga_expense"))
    sbc_m = _scaled(nf.stock_based_compensation)

    rev_prior_m = _scaled(ex_f.get("revenue_prior"))
    gp_prior_m = _scaled(ex_f.get("gross_profit_prior"))
    assets_prior_m = _scaled(ex_f.get("total_assets_prior"))
    ar_prior_m = _scaled(ex_f.get("accounts_receivable_prior"))
    dep_prior_m = _scaled(ex_f.get("depreciation_prior"))
    sga_prior_m = _scaled(ex_f.get("sga_expense_prior"))
    ca_prior_m = _scaled(ex_f.get("current_assets_prior"))
    cl_prior_m = _scaled(ex_f.get("current_liabilities_prior"))
    ppe_prior_m = _scaled(ex_f.get("ppe_net_prior"))
    debt_prior_m = _scaled(ex_f.get("total_debt_prior"))

    base_wacc: Optional[float] = None
    wacc_detail: Dict[str, Any] = {}
    cost_of_debt_basis = "HEURISTIC_SPREAD"
    if page_capital:
        wacc_detail = page_capital["wacc_detail"]
        cost_of_debt_basis = wacc_detail.get("cost_of_debt_basis") or cost_of_debt_basis
        base_wacc = wacc_detail["value"]
    elif has_real_filings and has_real_price and rf_rate is not None and market_cap_m > 0:
        try:
            mr = round(rf_rate + macro_erp, 5)
            # 与估值页同一口径：报表利息率与按利息覆盖倍数查得的信用利差取较高者（financial_core/engines/cost_of_debt.py）
            kd_res = resolve_cost_of_debt(
                risk_free_rate=rf_rate, market="JP" if is_jp else "US", industry_id=industry_id,
                interest_expense=interest_exp_m, debt=debt_m, operating_income=op_inc_m if op_inc is not None else None,
            )
            kd = kd_res.rate
            cost_of_debt_basis = kd_res.basis
            w_res = calculate("wacc", {
                "market_equity": market_cap_m,
                "market_debt": max(0.0, debt_m),
                "risk_free_rate": rf_rate,
                "beta": beta,
                "market_return": mr,
                "cost_of_debt": kd,
                "tax_rate": tax_rate,
            })["result"]
            wacc_detail = {
                **dict(w_res),
                "tax_basis": tax_basis,
                "cost_of_debt_basis": cost_of_debt_basis,
                "growth_basis": growth_basis,
            }
            base_wacc = round(max(terminal_growth + min_gap, float(w_res["value"])), 4)
        except Exception:
            base_wacc = None

    corridor_dcf_anchor = corridor_anchor(display_valuation, scale)
    corridor_ri_anchor = residual_income_anchor(display_valuation)
    # 个股页有现金流折现估值时，增长路径、永续增速与折现率全部取自它：25 项指标里的各个现金流模型与估值区间同一套
    if corridor_dcf_anchor:
        growth_rates = list(corridor_dcf_anchor["growth_rates"])
        growth_basis = (wacc_detail.get("growth_basis") if page_capital else None) or "VALUATION_CORRIDOR"
        terminal_growth = corridor_dcf_anchor["terminal_growth"]
        base_wacc = corridor_dcf_anchor["discount_rate"]

    return {
        "ticker": clean_ticker,
        "company_name": comp_name_resolved,
        "industry_id": industry_id,
        "is_valid_ticker": is_valid_ticker,
        "is_non_corporate": is_non_corp,
        "has_real_price": has_real_price,
        "quote_basis": quote_basis_fingerprint(quotes_map, clean_ticker),
        "has_real_filings": has_real_filings,
        "corridor_ri_anchor": corridor_ri_anchor,
        "has_real_ohlcv": has_real_ohlcv,
        "missing_reasons": missing_reasons,
        "price": price,
        "is_jp": is_jp,
        "market": market,
        "currency_symbol": currency_symbol,
        "rf_rate": rf_rate,
        "macro_erp": macro_erp,
        "beta": beta,
        "beta_basis": beta_basis,
        "realized_vol_pct": realized_vol_pct,
        "tax_rate": tax_rate,
        "tax_basis": tax_basis,
        "cost_of_debt_basis": cost_of_debt_basis,
        "terminal_growth": terminal_growth,
        "growth_rates": growth_rates,
        "growth_basis": growth_basis,
        "base_wacc": base_wacc,
        "wacc_detail": wacc_detail,
        "rev_m": rev_m,
        "cogs_m": cogs_m,
        "gross_profit_m": gross_profit_m,
        "op_inc_m": op_inc_m,
        "net_inc_m": net_inc_m,
        "ocf_m": (ocf / scale) if ocf is not None else None,  # 只有报表操纵筛查使用；缺失即不计算，不以零顶替
        "fcf_m": fcf_m,
        "assets_m": assets_m,
        "equity_m": equity_m,
        "liabilities_m": liabilities_m,
        "cash_m": cash_m,
        "debt_m": debt_m,
        "net_debt_m": net_debt_m,
        "shares_m": shares_m,
        "capex_m": capex_m,
        "ar_m": ar_m,
        "dep_m": dep_m,
        "st_debt_m": st_debt_m,
        "lt_debt_m": lt_debt_m,
        "ca_m": ca_m,
        "cl_m": cl_m,
        "wc_m": wc_m,
        "re_m": re_m,
        "ppe_m": ppe_m,
        "sga_m": sga_m,
        "sbc_m": sbc_m,
        "rev_prior_m": rev_prior_m,
        "gp_prior_m": gp_prior_m,
        "assets_prior_m": assets_prior_m,
        "ar_prior_m": ar_prior_m,
        "dep_prior_m": dep_prior_m,
        "sga_prior_m": sga_prior_m,
        "ca_prior_m": ca_prior_m,
        "cl_prior_m": cl_prior_m,
        "ppe_prior_m": ppe_prior_m,
        "debt_prior_m": debt_prior_m,
        "scale": scale,
        "market_cap_m": market_cap_m,
        "ohlcv_bars": ohlcv_bars,
        "ohlcv_tier": ohlcv_entry[0] if ohlcv_entry else None,
        "corridor_dcf_anchor": corridor_dcf_anchor,
    }


def suite_cache_dir(data_dir: Path) -> Path:
    """25 模型核算结果的落盘目录（读写同一入口，测试可替换为临时目录）。"""
    return Path(data_dir) / "indicators"


def run_all_25_financial_models(ticker: str = "NVDA", svc: Optional[Any] = None) -> Dict[str, Any]:
    """全自动带入底层财报、最新报价与历史日线，执行 25 大专业金融模型核算 (缺数时严守零虚构红线)."""
    start_time = time.perf_counter()
    models_results: List[Dict[str, Any]] = []

    facts = _extract_company_real_inputs(ticker, svc=svc)
    clean_ticker = facts["ticker"]
    sym = facts["currency_symbol"]
    can_calc_filings = facts["has_real_filings"] and facts["has_real_price"]
    can_calc_capm = can_calc_filings and facts["base_wacc"] is not None

    from finance_tools.governance_and_pipeline.service import calculate
    from ._suite_models_valuation import compute_valuation_and_credit_models
    from ._suite_models_quant import compute_quant_and_timing_models

    models_part1, real_bars, real_returns, real_dates = compute_valuation_and_credit_models(
        facts, calculate, _pending_model_entry, _non_corporate_model_entry
    )
    models_part2 = compute_quant_and_timing_models(
        facts, real_bars, real_returns, real_dates, svc,
        _pending_model_entry, _non_corporate_model_entry, _utc_now_iso,
    )
    models_results = models_part1 + models_part2
    if facts.get("is_non_corporate"):
        _non_corp_corp_only_ids = {
            "multistage_dcf", "reverse_dcf", "residual_income", "wacc",
            "fixed_dcf", "nav", "multiple_valuation", "three_statement_identity",
            "buffett_owner_earnings", "reit_bridge", "cashflow_irr", "dated_cashflow_xirr",
            "monte_carlo_var",
        }
        models_results = [
            _non_corporate_model_entry(
                m["model_id"], m["name_zh"], m["category"], m.get("theory_origin", ""), ticker=clean_ticker
            )
            if (m.get("status") == "REQUIRES_FILING_DATA" and m.get("model_id") in _non_corp_corp_only_ids)
            else m
            for m in models_results
        ]

    total_time_ms = round((time.perf_counter() - start_time) * 1000, 2)
    as_of = _utc_now_iso()

    try:
        from financial_reporting.model_parameter_interpreter import get_model_interpretation
    except ImportError:
        try:
            from .model_parameter_interpreter import get_model_interpretation
        except ImportError:
            get_model_interpretation = None

    if get_model_interpretation:
        for m in models_results:
            interp = get_model_interpretation(m["model_id"], m.get("details", {}), ticker=clean_ticker, facts=facts)
            m["executive_takeaway"] = interp.get("executive_takeaway", "")
            m["parameter_interpretations"] = interp.get("parameter_interpretations", [])
            m["core_param_reflection"] = interp.get("core_param_reflection", "")

    # 已核验 = 输入全部为实测值；按估算输入计算 = 算出了结果但有输入是代理变量或固定假设
    verified_count = sum(1 for m in models_results if m.get("status") == "CALCULATED_VERIFIED")
    estimated_count = sum(1 for m in models_results if m.get("status") == "CALCULATED_ESTIMATED")
    calculated_count = verified_count + estimated_count
    if verified_count >= 20:
        suite_status = "CALCULATED_VERIFIED"
    elif calculated_count >= 20:
        suite_status = "CALCULATED_ESTIMATED"
    else:
        suite_status = "PARTIAL_PENDING_FILINGS" if calculated_count > 0 else "INSUFFICIENT_DATA"
    suite_summary = {
        "engine_version": SUITE_ENGINE_VERSION,
        "suite_status": suite_status,
        "as_of": as_of,
        "ticker": clean_ticker,
        "quote_basis": facts["quote_basis"],
        "total_models": len(models_results),
        "executed_count": len(models_results),
        "verified_count": verified_count,
        "estimated_count": estimated_count,
        "calculated_count": calculated_count,
        "total_execution_ms": total_time_ms,
        "categories_covered": [
            "估值走廊模型群",
            "资本成本与杜邦拆解群",
            "信用与破产预警群",
            "法证与舞弊排查群",
            "微观流动性与波动率群",
            "资产配置与衍生品群",
            "趋势选股与形态收敛群",
        ],
        "models": models_results,
    }

    # 持久化到数据总账 (SSOT)，严格禁止为非股票实体或非合法代码写入落盘缓存
    if facts["is_valid_ticker"]:
        try:
            cache_dir = suite_cache_dir(getattr(svc, "data_dir", None) or ROOT / "data")
            out_file = cache_dir / f"finance_calc_{clean_ticker}.json"
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_text(json.dumps(suite_summary, ensure_ascii=False, indent=2), encoding="utf-8")

            main_file = cache_dir / "finance_calc_latest.json"
            main_file.write_text(json.dumps(suite_summary, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    return suite_summary


# 向下兼容别名
run_all_24_financial_models = run_all_25_financial_models


if __name__ == "__main__":
    res = run_all_25_financial_models()
    print(f"成功执行 {res['total_models']} 个专业金融模型，总耗时 {res['total_execution_ms']} ms")
    for m in res["models"]:
        print(f"  [{m['model_id']}] {m['name_zh']} -> {m['output_summary']}")

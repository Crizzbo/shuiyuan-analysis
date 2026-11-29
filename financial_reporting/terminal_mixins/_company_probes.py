"""个股全息定量探针组装辅助模块 (KMV 信用、OHLCV/SEPA、Beneish 法证、Reverse-DCF 与 DIO).

从 company_analysis_mixin 剥离四大独立定量探针构造逻辑，降低单文件体量与圈复杂度，
保持主流程作为清晰的资产分类与数据门禁协调者。
"""

from __future__ import annotations

from statistics import fmean
from typing import Any, Dict, List, Optional, Tuple

from financial_core.engines.company_facts_normalizer import NormalizedCompanyFacts
from financial_core.engines.filing_mapper import OfficialFilingMapper
from financial_core.engines.sepa_buy_signal_engine import extract_vcp_contractions

from ._common import resolve_empirical_risk_profile


def build_credit_kmv_probe(
    service: Any,
    *,
    clean_ticker: str,
    market: str,
    expected_ccy: str,
    asset_cat_value: str,
    is_non_corp: bool,
    nf: NormalizedCompanyFacts,
    cur_price: Optional[float],
    quotes_map: Dict[str, Dict[str, Any]],
    as_of_iso: str,
    arch_entry: Optional[Tuple[str, List[Dict[str, Any]]]],
    gw: Any,
) -> Dict[str, Any]:
    """构造 KMV-Merton 结构化信用违约距离探针."""
    if is_non_corp:
        return {
            "status": "NOT_APPLICABLE_NON_CORPORATE",
            "asset_class": asset_cat_value,
            "note": "非运营企业主体（ETF/指数/贵金属信托）无企业有息债务与违约风险结构，不适用 KMV-Merton 信用违约模型",
        }
    if nf.adr_currency_blocked:
        return {
            "status": "CURRENCY_MISMATCH_BLOCKED",
            "note": f"财报币种 [{nf.adr_currency_blocked}] 尚未与市场计价币种 [{expected_ccy}] 对齐，已拦截 KMV 跨币种混算",
        }

    num_shares = nf.diluted_shares
    num_assets = nf.total_assets
    num_debt = nf.total_debt
    num_liab = nf.total_liabilities
    dyn_credit_rf, _, _ = service._resolve_risk_free_baseline(market, quotes_map=quotes_map, as_of_iso=as_of_iso)
    ready = bool(cur_price and num_shares and num_assets and num_debt is not None and num_liab is not None)
    if ready and dyn_credit_rf is None and market == "JP":
        return {
            "status": "REQUIRES_JP_RF_BASELINE",
            "note": "暂缺官方 JPY 10年期国债无风险利率基准 (JGB 10Y)，已隔离美债 ^TNX 跨币种混算",
        }
    if not (ready and dyn_credit_rf is not None):
        return {
            "status": "REQUIRES_COMPLETE_BALANCE_SHEET_AND_SHARES",
            "note": "缺少完整有息负债或总股本底账，暂不执行信用违约模型测算",
        }

    try:
        emp_risk = resolve_empirical_risk_profile(
            service, clean_ticker, market, preloaded_bars=arch_entry[1] if arch_entry else None
        )
        eq_vol_pct = emp_risk.get("realized_vol_60d_pct")
        eq_vol = round(max(0.12, min(1.50, float(eq_vol_pct) / 100.0)), 4) if eq_vol_pct is not None else 0.35
        vol_basis = emp_risk.get("volatility_basis", "DEFAULT_35PCT_NO_OHLCV")
        mkt_cap = float(cur_price or 0.0) * float(num_shares or 0.0)
        raw_st_debt = nf.short_term_debt
        raw_lt_debt = nf.long_term_debt
        if raw_st_debt is not None or raw_lt_debt is not None:
            st_debt = float(raw_st_debt if raw_st_debt is not None else max(0.0, float(num_debt) - float(raw_lt_debt or 0.0)))
            lt_debt = float(raw_lt_debt if raw_lt_debt is not None else max(0.0, float(num_debt) - st_debt))
        else:
            st_debt = float(num_debt) * 0.30
            lt_debt = float(num_debt) * 0.70
        cre = gw.analyze_credit(
            symbol=clean_ticker,
            raw_financials={
                "TotalAssets": num_assets,
                "ShortTermDebt": st_debt,
                "LongTermDebtNoncurrent": lt_debt,
            },
            equity_market_cap=mkt_cap,
            equity_volatility=eq_vol,
            risk_free_rate=dyn_credit_rf,
            as_of_date=as_of_iso[:10],
        )
        return {
            "status": "COMPUTED_FROM_SEC_AND_QUOTE",
            "equity_volatility_pct": round(eq_vol * 100.0, 2),
            "volatility_basis": vol_basis,
            "volatility_basis_zh": (
                f"实测 60D 日线年化波动率 ({eq_vol * 100.0:.1f}%)"
                if eq_vol_pct is not None
                else "日线样本不足 22 日 · 采用 35.0% 默认波动率"
            ),
            **cre,
        }
    except Exception as exc:
        return {"status": "INSUFFICIENT_INPUTS", "note": str(exc)}


def build_ohlcv_sepa_probe(
    *,
    clean_ticker: str,
    market: str,
    cur_price: Optional[float],
    quote_info: Optional[Dict[str, Any]],
    arch_entry: Optional[Tuple[str, List[Dict[str, Any]]]],
    universe_entry: Optional[Dict[str, Any]],
    sepa_record: Optional[Dict[str, Any]],
) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """构造 K 线技术均线序列、SEPA 阶段诊断与实盘交易执行计划."""
    recent_closes: List[float] = []
    recent_dates: List[str] = []
    ohlcv_bars: List[Dict[str, Any]] = []
    technical_summary: Dict[str, Any] = {}
    has_ohlc_bars = False
    has_volume_bars = False
    trading_execution_plan: Optional[Dict[str, Any]] = None
    archive_period = ""
    ohlcv_status = "REQUIRES_HISTORICAL_OHLCV_BARS"
    ohlcv_note = "当前本地仅落盘最新基准报价与官方三表原档，缺少 250 日 K 线序列；物理动力学半衰期与 VCP 需补充日线 OHLCV 后实时计算。"

    if arch_entry:
        src_tier, arch_bars = arch_entry
        ref_quote_px = (
            cur_price
            if (isinstance(cur_price, (int, float)) and cur_price > 0)
            else ((quote_info or {}).get("raw_price") or (quote_info or {}).get("previous_close"))
        )
        last_arch_close = arch_bars[-1]["close"] if arch_bars else 0.0
        scale_mismatch = (
            src_tier == "daily_archive"
            and isinstance(ref_quote_px, (int, float))
            and ref_quote_px > 0
            and last_arch_close > 0
            and not (0.55 <= (float(ref_quote_px) / float(last_arch_close)) <= 1.85)
        )
        if scale_mismatch:
            ohlcv_status = "UNIT_MISMATCH_BLOCKED"
            ohlcv_note = (
                f"已触发量纲护栏：本地 K 线收盘基准 ({last_arch_close}) 与最新行情基准 ({ref_quote_px}) "
                "存在拆股或单位差异，已拦截曲线混算。"
            )
        else:
            from financial_core.engines.trade_execution_engine import (
                build_technical_series_with_mas,
                build_trading_execution_plan,
            )

            tech_payload = build_technical_series_with_mas(arch_bars, max_bars=250)
            ohlcv_bars = tech_payload["bars"]
            technical_summary = tech_payload["summary"]
            has_ohlc_bars = bool(tech_payload["has_ohlc"])
            has_volume_bars = bool(tech_payload["has_volume"])
            tail_bars = arch_bars[-60:]
            recent_closes = [round(b["close"], 4) for b in tail_bars]
            recent_dates = [b["date"] for b in tail_bars]
            archive_period = (
                f"{ohlcv_bars[0]['date']} ~ {ohlcv_bars[-1]['date']}"
                if ohlcv_bars
                else (f"{recent_dates[0]} ~ {recent_dates[-1]}" if recent_dates else "")
            )

            if src_tier == "daily_archive" and len(arch_bars) >= 60:
                closes_all = [b["close"] for b in arch_bars]
                last_c = closes_all[-1]
                ma50 = round(fmean(closes_all[-50:]), 2)
                ma150 = round(fmean(closes_all[-150:]), 2) if len(closes_all) >= 150 else round(fmean(closes_all), 2)
                ma200 = round(fmean(closes_all[-200:]), 2) if len(closes_all) >= 200 else ma150
                ma200_prev = round(fmean(closes_all[-220:-20]), 2) if len(closes_all) >= 220 else ma200
                high_52w = round(max(b["high"] for b in arch_bars[-250:]), 2)
                low_52w = round(min(b["low"] for b in arch_bars[-250:]), 2)
                raw_60d_piv = round(max(b["high"] for b in arch_bars[-60:]), 2)
                scr_piv = (universe_entry or {}).get("pivot_price")
                scr_rs = (universe_entry or {}).get("rs_rank")
                pivot_px = (
                    round(float(scr_piv), 2)
                    if isinstance(scr_piv, (int, float)) and scr_piv > 0 and 0.4 <= (last_c / float(scr_piv)) <= 2.5
                    else raw_60d_piv
                )
                is_stage2 = bool(
                    len(closes_all) >= 150
                    and last_c > ma50
                    and ma50 > ma150
                    and (len(closes_all) < 200 or (ma150 > ma200 and ma200 >= ma200_prev))
                )
                has_intraday_ohlcv = any((b["high"] > b["low"]) or (b["volume"] > 0) for b in arch_bars[-20:])
                if has_intraday_ohlcv:
                    contractions = extract_vcp_contractions(arch_bars)
                    if len(contractions) >= 2:
                        vcp_code = f"{min(12, max(4, len(tail_bars) // 5))}W {int(round(contractions[0]['drop_pct']))}/{int(round(contractions[-1]['drop_pct']))} {len(contractions)}T"
                    else:
                        vcp_code = f"{len(tail_bars)}D 实测"
                    ohlcv_status = "SEPA_OHLCV_LIVE"
                    ohlcv_note = f"基于 {len(arch_bars)} 个交易日真实日线 OHLCV（截至 {recent_dates[-1]}）测算均线与波动收敛结构。"
                    sig_str = "STAGE_2_UPTREND" if is_stage2 else "CONSOLIDATING_OR_BASING"
                else:
                    contractions = []
                    vcp_code = "仅收盘序列 (待同步 OHLCV)"
                    ohlcv_status = "SEPA_CLOSE_TREND_ONLY"
                    ohlcv_note = (
                        f"当前为基于 {len(arch_bars)} 个交易日批量收盘序列（截至 {recent_dates[-1]}）的均线趋势定位，"
                        "未含盘中高低点与真实成交量，暂不测算日内 VCP 收缩与地量抽干。"
                    )
                    sig_str = "CLOSE_TREND_ALIGNED" if is_stage2 else "CONSOLIDATING_OR_BASING"
                sepa_record = {
                    "as_of_date": recent_dates[-1],
                    "currency": "JPY" if market == "JP" else "USD",
                    "current_price": round(last_c, 2),
                    "pivot_price": pivot_px,
                    "rs_rank": float(scr_rs) if isinstance(scr_rs, (int, float)) else None,
                    "ma_50": ma50,
                    "ma_150": ma150,
                    "ma_200": ma200,
                    "high_52w": high_52w,
                    "low_52w": low_52w,
                    "is_stage_2": is_stage2,
                    "vcp_contraction_footprint": vcp_code,
                    "contractions": contractions,
                    "price_basis": "ohlcv" if has_intraday_ohlcv else "close_series",
                    "signal": sig_str,
                }
                try:
                    trading_execution_plan = build_trading_execution_plan(
                        ticker=clean_ticker,
                        market=market,
                        bars=arch_bars,
                        current_price=ref_quote_px if (isinstance(ref_quote_px, (int, float)) and ref_quote_px > 0) else last_c,
                        sepa_record=sepa_record,
                    )
                except Exception:
                    trading_execution_plan = None
            elif len(arch_bars) >= 5:
                ohlcv_status = "HISTORICAL_ARCHIVE_SERIES"
                ohlcv_note = f"当前仅存历史归档 K 线（{archive_period}，共 {len(arch_bars)} 日）；图表真实反映归档期内收盘轨迹，实盘 VCP 需拉取近期日线。"

    ohlcv_probe = {
        "status": ohlcv_status,
        "sepa_telemetry": sepa_record,
        "recent_closes": recent_closes,
        "recent_dates": recent_dates,
        "ohlcv_bars": ohlcv_bars,
        "has_ohlc": has_ohlc_bars,
        "has_volume": has_volume_bars,
        "total_bars": len(ohlcv_bars),
        "technical_summary": technical_summary,
        "archive_period": archive_period,
        "currency": "JPY" if market == "JP" else "USD",
        "note": ohlcv_note,
    }
    return ohlcv_probe, sepa_record, trading_execution_plan


def build_forensics_m_score_probe(
    *,
    clean_ticker: str,
    asset_cat_value: str,
    is_non_corp: bool,
    has_audited_statement: bool,
    nf: NormalizedCompanyFacts,
    raw_table: Dict[str, Any],
    sec_rec: Optional[Dict[str, Any]],
    as_of_iso: str,
    gw: Any,
) -> Dict[str, Any]:
    """构造法证财务质量 (Beneish M-Score 8 因子) 探针，隔离非企业实体与缺底稿主体."""
    if is_non_corp or asset_cat_value == "Broad_Or_Sector_ETF":
        return {
            "status": "NOT_APPLICABLE_NON_CORPORATE",
            "asset_class": asset_cat_value,
            "data_completeness": "NOT_APPLICABLE",
            "comparison_basis_zh": "非运营企业主体（ETF/指数/贵金属信托）不编制营业收入与应收账款三表，Beneish M-Score 舞弊模型物理不适用。",
            "note": "已拦截 ETF/商品信托无财务底稿的伪舞弊打分；请结合费率摩擦、折溢价与宏观实际利率画像评估。",
        }
    num_rev = nf.revenue
    num_assets = nf.total_assets
    if not has_audited_statement or not ((num_rev and num_rev > 0) or (num_assets and num_assets > 0)):
        return {
            "status": "NOT_APPLICABLE_NO_FILINGS",
            "asset_class": asset_cat_value,
            "data_completeness": "MISSING_FILINGS",
            "comparison_basis_zh": "本地暂缺该标的经审计官方三表原档（缺少营收与资产负债表基数），严禁输出默认空值推演的伪 M-Score。",
            "note": "已拦截缺官方财报底账标的的假阳性/假阴性法证打分；需先补充 SEC 10-K/10-Q 或东证有价证券报告书。",
        }

    ex_f = nf.extra_fields
    prev_rev = ex_f.get("revenue_prior") or (sec_rec or {}).get("revenue_prior")
    prev_assets = ex_f.get("total_assets_prior") or (sec_rec or {}).get("total_assets_prior")
    if nf.fx_multiplier != 1.0:
        if prev_rev is None and (sec_rec or {}).get("revenue_prior") is not None:
            prev_rev = round(float(sec_rec["revenue_prior"]) * nf.fx_multiplier, 2)
        if prev_assets is None and (sec_rec or {}).get("total_assets_prior") is not None:
            prev_assets = round(float(sec_rec["total_assets_prior"]) * nf.fx_multiplier, 2)
    has_two_periods = bool(prev_rev and prev_rev > 0 and prev_assets and prev_assets > 0)

    num_gp = nf.gross_profit
    num_cogs = nf.cost_of_revenue
    if num_cogs is None and num_rev is not None and num_gp is not None:
        num_cogs = max(0.0, num_rev - num_gp)

    raw_for_forensics: Dict[str, Any] = {
        "Revenue": num_rev,
        "curr_sales": num_rev,
        "GrossProfit": num_gp,
        "TotalAssets": num_assets,
        "curr_total_assets": num_assets,
        "OperatingIncome": nf.operating_income,
        "NetIncome": nf.net_income,
        "curr_net_income": nf.net_income,
        "FreeCashFlow": nf.free_cash_flow,
    }
    opt_curr_map = {
        "curr_cogs": num_cogs,
        "CostOfRevenue": num_cogs,
        "curr_receivables": ex_f.get("accounts_receivable"),
        "curr_current_assets": ex_f.get("current_assets"),
        "curr_ppe_net": ex_f.get("ppe_net"),
        "curr_depreciation": nf.depreciation,
        "curr_sga": ex_f.get("sga_expense"),
        "curr_long_term_debt": nf.long_term_debt or nf.total_debt,
        "curr_current_liabilities": ex_f.get("current_liabilities"),
        "curr_cfo": nf.operating_cash_flow,
    }
    for k, v in opt_curr_map.items():
        if v is not None:
            raw_for_forensics[k] = v
    raw_for_forensics.setdefault("AccountsReceivableNetCurrent", opt_curr_map.get("curr_receivables") or 0.0)
    raw_for_forensics.setdefault("DepreciationAndAmortization", opt_curr_map.get("curr_depreciation") or 0.0)
    if has_two_periods:
        prev_gp = ex_f.get("gross_profit_prior")
        prev_cogs = OfficialFilingMapper.parse_optional_financial_number(
            raw_table.get("cost_of_revenue_prior") or raw_table.get("cogs_prior"), "cost_of_revenue_prior"
        )
        if prev_cogs is None and prev_rev and prev_gp is not None:
            prev_cogs = max(0.0, prev_rev - prev_gp)
        opt_prev_map = {
            "PrevRevenue": prev_rev,
            "prev_sales": prev_rev,
            "PrevTotalAssets": prev_assets,
            "prev_total_assets": prev_assets,
            "prev_cogs": prev_cogs,
            "prev_receivables": ex_f.get("accounts_receivable_prior"),
            "prev_current_assets": ex_f.get("current_assets_prior"),
            "prev_ppe_net": ex_f.get("ppe_net_prior"),
            "prev_depreciation": ex_f.get("depreciation_prior"),
            "prev_sga": ex_f.get("sga_expense_prior"),
            "prev_long_term_debt": ex_f.get("total_debt_prior"),
            "prev_current_liabilities": ex_f.get("current_liabilities_prior"),
        }
        for k, v in opt_prev_map.items():
            if v is not None:
                raw_for_forensics[k] = v
    try:
        forensics_res = gw.analyze_forensics(
            symbol=clean_ticker,
            raw_financials=raw_for_forensics,
            as_of_date=as_of_iso[:10],
        )
        if forensics_res:
            return {
                **forensics_res,
                "status": "COMPUTED_VERIFIED" if has_two_periods else "SINGLE_PERIOD_PARTIAL",
                "data_completeness": "FULL_TWO_PERIOD" if has_two_periods else "SINGLE_PERIOD_PARTIAL",
                "comparison_basis_zh": (
                    "连续两期官方三表同比法证核算 (SEC/Batch 2Y XBRL)"
                    if has_two_periods
                    else "单期财报推演基准（缺连续两年应收/折旧/资产同比明细，先验对比系数按 0.90x 稳健锚定；仅供参考而非独立舞弊定性）"
                ),
                "asset_class": asset_cat_value,
            }
    except Exception as exc:
        return {"status": "UNAVAILABLE", "note": f"法证探针分析跳过: {exc}"}
    return {}


def build_reverse_dcf_and_dio_probes(
    service: Any,
    *,
    market: str,
    expected_ccy: str,
    is_non_corp: bool,
    nf: NormalizedCompanyFacts,
    cur_price: Optional[float],
    quotes_map: Dict[str, Dict[str, Any]],
    as_of_iso: str,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """构造反向 DCF 隐含增速与实体存货周转天数 (DIO) 探针."""
    eval_price = float(cur_price) if (cur_price and float(cur_price) > 0) else 0.0
    sym_pref = "¥" if market == "JP" else "$"
    num_fcf = nf.free_cash_flow
    num_shares = nf.diluted_shares

    if is_non_corp:
        reverse_dcf_probe: Dict[str, Any] = {
            "status": "NOT_APPLICABLE_NON_CORPORATE",
            "note": "非运营企业实体（ETF/指数/贵金属信托）不编制企业自由现金流，不适用反向 DCF 隐含增速推演。",
        }
    elif nf.adr_currency_blocked:
        reverse_dcf_probe = {
            "status": "CURRENCY_MISMATCH_BLOCKED",
            "note": f"财报原币种 [{nf.adr_currency_blocked}] 与盘口币种 [{expected_ccy}] 不一致，已拦截反向 DCF 混算。",
        }
    elif eval_price > 0 and num_fcf and num_shares and num_fcf > 0 and num_shares > 0:
        dyn_rf, _, _ = service._resolve_risk_free_baseline(market, quotes_map=quotes_map, as_of_iso=as_of_iso)
        if dyn_rf is None:
            reverse_dcf_probe = {
                "status": "REQUIRES_JP_RF_BASELINE",
                "note": "暂缺官方 JPY 10年期国债无风险利率基准，已严格隔离美债 ^TNX 跨币种混算（请在估值参数栏手动输入 JGB 无风险利率推演）。",
            }
        else:
            try:
                from finance_tools.forensics_and_valuation.valuation import reverse_dcf

                net_d = float(nf.total_debt or 0.0) - float(nf.cash or 0.0)
                t_g = 0.015 if market == "JP" else 0.025
                discount_r = max(t_g + 0.02, min(0.15, dyn_rf + 0.055))
                rev_res = reverse_dcf(
                    target_price=eval_price,
                    cash_flow=float(num_fcf),
                    years=5,
                    discount_rate=discount_r,
                    terminal_growth=t_g,
                    shares=float(num_shares),
                    scope="FCFF",
                    net_debt=net_d,
                    lower=-0.4,
                    upper=0.9,
                )
                if rev_res.get("status") == "converged":
                    implied_g = round(float(rev_res["implied_growth"]) * 100.0, 2)
                    reverse_dcf_probe = {
                        "status": "CONVERGED",
                        "target_price": eval_price,
                        "currency": "JPY" if market == "JP" else "USD",
                        "implied_fcf_growth_5y_pct": implied_g,
                        "discount_rate_pct": round(discount_r * 100.0, 2),
                        "terminal_growth_pct": round(t_g * 100.0, 2),
                        "iterations": rev_res.get("iterations", 0),
                        "summary_zh": f"当前市价 {sym_pref}{eval_price:,.2f} 隐含未来 5 年自由现金流需维持年化 {implied_g}% 复合高增速 (基于 WACC {discount_r*100:.1f}%)",
                    }
                else:
                    reverse_dcf_probe = {
                        "status": rev_res.get("status", "OUT_OF_BOUNDS"),
                        "note": "当前股价超出 5 年 -40%~+90% FCF 增速收敛区间",
                    }
            except Exception as exc:
                reverse_dcf_probe = {"status": "INSUFFICIENT_INPUTS", "note": str(exc)}
    else:
        reverse_dcf_probe = {
            "status": "REQUIRES_POSITIVE_FCF_AND_PRICE",
            "note": "需具备真实正向自由现金流、现价与总股本底账方可反推增长预期",
        }

    num_inv = nf.inventory
    num_rev = nf.revenue
    num_gp = nf.gross_profit
    if is_non_corp:
        inventory_probe: Dict[str, Any] = {
            "status": "NOT_APPLICABLE_NON_CORPORATE",
            "note": "非运营企业实体（ETF/指数/贵金属信托）不适用实体存货周转天数 (DIO) 测算",
        }
    elif num_inv is not None and num_rev and num_rev > 0:
        raw_cogs = nf.cost_of_revenue
        if raw_cogs is not None and raw_cogs > 0:
            cogs = raw_cogs
            cogs_basis = "XBRL_COST_OF_REVENUE"
        elif num_gp is not None:
            cogs = num_rev - num_gp
            cogs_basis = "REVENUE_MINUS_GP"
        else:
            cogs = num_rev * 0.55
            cogs_basis = "DEFAULT_45PCT_GM_PROXY"
        dio = round((num_inv / cogs) * 365.0, 1) if cogs > 0 else None
        inventory_probe = {
            "status": "COMPUTED",
            "inventory_val": num_inv,
            "cogs_basis": cogs_basis,
            "estimated_dio_days": dio,
            "inventory_to_revenue_pct": round((num_inv / num_rev) * 100.0, 2),
            "dio_health": "DIO 处于健康周转区间" if (dio and dio < 150) else "DIO 存货偏高需防范滞销与跌价",
        }
    else:
        inventory_probe = {
            "status": "NOT_APPLICABLE_OR_NO_INVENTORY",
            "note": "该标的无大额实体存货或三表未单独披露存货细目（轻资产/服务型）",
        }

    return reverse_dcf_probe, inventory_probe

# -*- coding: utf-8 -*-
"""全资产池索引、个股深度档案与关联事件下钻领域 Mixin."""
from __future__ import annotations

import json
import math
from statistics import fmean
from typing import Any, Dict, List, Optional

from financial_core.engines.filing_mapper import OfficialFilingMapper
from financial_core.engines.multi_asset_screening_engine import AssetClassClassifier
from finance_tools.governance_and_pipeline.financial_analysis_gateway import FinancialAnalysisGateway
from financial_reporting.ai_research_agent import AIEngineAdapter, AIResearchAgent
from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway

from financial_core.engines.sepa_buy_signal_engine import extract_vcp_contractions
from ._common import TICKER_ZH_FALLBACK, _safe_read_json, _utc_now_iso, load_sec_history_and_quarter, resolve_empirical_risk_profile

from ._company_screener_mixin import _CompanyScreenerMixin, _extract_real_contractions


class TerminalCompanyAnalysisMixin(_CompanyScreenerMixin):
    """个股深度档案、量化探针与实盘仓位风控台 Mixin."""

    def get_company_analysis(self, ticker: str) -> Dict[str, Any]:
        """新方法编排：定量诊断探针 + AI 质性商业解构 + 三态情景估值走廊（严禁机械打分）."""
        import re
        clean_ticker = ticker.strip().upper()
        readiness = self._read_readiness_snapshot()
        quotes_map, as_of_iso = self._read_latest_raw_quotes()
        quote_info = quotes_map.get(clean_ticker)

        dossier = UnifiedDataCollectionGateway.load_verified_batch_dossier(clean_ticker)
        is_tradable_symbol = bool(
            re.fullmatch(r"[A-Z0-9.\-\^]{1,12}", clean_ticker)
            and clean_ticker not in ("UNKNOWN", "UNKNOWN_CO", "US_JP_UNIVERSE", "ALL", "NONE", "FED", "FOMC", "ECB", "BOJ")
        )
        if not is_tradable_symbol and quote_info is None and dossier is None:
            return self._envelope(
                {
                    "ticker": clean_ticker,
                    "market": "MACRO",
                    "company_name": ticker.strip() or clean_ticker,
                    "is_tradable_entity": False,
                    "entity_warning": f"“{ticker.strip()}”属于宏观/机构实体标签而非可交易上市股票，不提供个股财报或 DCF 估值。",
                    "asset_category": "Macro_Entity",
                    "multi_asset_profile": None,
                    "scoring_disabled": True,
                    "quote": None,
                    "industry_profile": None,
                    "ai_qualitative_analysis": None,
                    "three_state_scenario_corridor": None,
                    "corridor_status": {"available": False, "basis": "NON_TRADABLE_ENTITY", "note": "宏观实体/新闻机构主体不适用个股估值走廊"},
                    "quantitative_probes": {
                        "financial_audit": {"has_audited_statement": False, "source_filing": "不适用（宏观/机构实体）", "period": None, "currency": "USD", "balance_sheet_balanced": None, "metrics": {}},
                        "credit_kmv_probe": {"status": "NOT_APPLICABLE", "note": "非上市公司实体"},
                        "timing_and_ohlcv_probe": {"status": "NOT_APPLICABLE", "recent_closes": [], "recent_dates": [], "sepa_snapshot": None},
                        "forensics_m_score_probe": {"status": "NOT_APPLICABLE"},
                        "reverse_dcf_probe": {"status": "NOT_APPLICABLE"},
                        "inventory_dio_probe": {"status": "NOT_APPLICABLE"},
                    },
                    "automated_valuation": None,
                    "automated_valuation_issue": "宏观机构或非股票代码实体不执行个股 DCF 估值",
                    "events_analysis": self.get_company_events(clean_ticker, ticker.strip()),
                },
                as_of=as_of_iso,
                source="EntityGuard",
                status="NON_TRADABLE_ENTITY",
            )

        sepa_record = None  # 仅可接入经过真实 OHLCV 验证的批次
        universe_entry = self._get_universe_entry(clean_ticker) if hasattr(self, "_get_universe_entry") else None

        # 2. 检索真实官方 SEC/批次财报底账
        sec_prog = _safe_read_json(self.data_dir / "pipeline_state" / "sec_collection_progress.json", {})
        sec_rec = (sec_prog.get("records", {}) if isinstance(sec_prog, dict) else {}).get(clean_ticker)

        market = (
            (quote_info or {}).get("market")
            or (universe_entry or {}).get("market")
            or ((dossier or {}).get("overview", {}) or {}).get("market")
            or ("JP" if clean_ticker.isdigit() else "US")
        )
        company_name = (
            (quote_info or {}).get("company_name")
            or (universe_entry or {}).get("company_name")
            or ((dossier or {}).get("overview", {}) or {}).get("company_name")
            or (sec_rec or {}).get("company_name")
            or TICKER_ZH_FALLBACK.get(clean_ticker, clean_ticker)
        )

        # 3. 调用既有行业知识网关
        gw = FinancialAnalysisGateway.get_instance()
        ind_rep = gw.analyze_industry(clean_ticker)

        # 4. 核验财报平账与计算纯事实财务比率
        raw_table = (dossier or {}).get("raw_financials_table") or {}
        facts = (dossier or {}).get("facts") or {}
        financial_probe: Dict[str, Any] = {
            "has_audited_statement": bool(raw_table or sec_rec),
            "source_filing": raw_table.get("source") or (sec_rec or {}).get("source_filing") or "本地无完整三表原档（待补数）",
            "period": raw_table.get("period") or ((sec_rec or {}).get("fiscal_year_end") if sec_rec else None),
            "currency": "JPY" if market == "JP" else "USD",
            "balance_sheet_balanced": None,
            "metrics": {},
        }

        def _safe_parse_num(val: Any) -> Optional[float]:
            if val is None or val == "":
                return None
            try:
                n = OfficialFilingMapper.parse_financial_number(val)
                return float(n) if (n is not None and not math.isnan(n)) else None
            except Exception:
                try:
                    return float(val)
                except Exception:
                    return None

        rev = raw_table.get("revenue") or (sec_rec or {}).get("revenue")
        gp = raw_table.get("gross_profit")
        ebit = raw_table.get("operating_income")
        ni = raw_table.get("net_income")
        ocf = raw_table.get("operating_cash_flow")
        capex = raw_table.get("capex")
        fcf = raw_table.get("free_cash_flow")
        assets = raw_table.get("total_assets") or (sec_rec or {}).get("total_assets")
        liab = raw_table.get("total_liabilities")
        eq = raw_table.get("stockholders_equity") if raw_table.get("stockholders_equity") is not None else raw_table.get("equity")
        cash = raw_table.get("cash") if raw_table.get("cash") is not None else raw_table.get("cash_and_equivalents")
        debt = raw_table.get("total_debt")
        shares = raw_table.get("shares") or facts.get("shares_outstanding")

        num_rev = _safe_parse_num(rev)
        num_gp = _safe_parse_num(gp)
        num_ebit = _safe_parse_num(ebit)
        num_ni = _safe_parse_num(ni)
        num_ocf = _safe_parse_num(ocf)
        num_capex = _safe_parse_num(capex)
        num_fcf = _safe_parse_num(fcf)
        if num_fcf is None and num_ocf is not None and num_capex is not None:
            num_fcf = num_ocf - abs(num_capex)
        num_assets = _safe_parse_num(assets)
        num_liab = _safe_parse_num(liab)
        num_eq = _safe_parse_num(eq)
        if num_liab is None and market == "JP" and num_assets is not None and num_eq is not None and num_assets >= num_eq:
            num_liab = num_assets - num_eq
            liab = num_liab
        num_cash = _safe_parse_num(cash)
        num_debt = _safe_parse_num(debt)
        num_shares = _safe_parse_num(shares)

        if num_assets is not None and num_liab is not None and num_eq is not None and num_assets > 0:
            is_bal, abs_diff, rel_ratio = OfficialFilingMapper.verify_balance_sheet_identity(
                total_assets=num_assets,
                total_liabilities=num_liab,
                stockholders_equity=num_eq,
            )
            financial_probe["balance_sheet_balanced"] = is_bal
            financial_probe["balance_sheet_abs_diff"] = round(abs_diff, 2)
            financial_probe["balance_sheet_rel_pct"] = round(rel_ratio * 100.0, 4)
        elif sec_rec and sec_rec.get("is_balanced") is not None:
            financial_probe["balance_sheet_balanced"] = bool(sec_rec.get("is_balanced"))
            financial_probe["balance_sheet_abs_diff"] = sec_rec.get("balance_sheet_diff", 0.0)

        metrics_dict: Dict[str, Any] = {
            "revenue": rev,
            "gross_profit": gp,
            "operating_income": ebit,
            "net_income": ni,
            "operating_cash_flow": ocf,
            "capex": capex,
            "free_cash_flow": fcf if fcf is not None else num_fcf,
            "total_assets": assets,
            "total_liabilities": liab,
            "stockholders_equity": eq,
            "total_debt": debt,
            "cash": cash,
            "shares": shares,
            "net_cash": (num_cash - num_debt) if (num_cash is not None and num_debt is not None) else None,
            "gross_margin_pct": round((num_gp / num_rev) * 100.0, 2) if (num_gp is not None and num_rev and num_rev > 0) else None,
            "operating_margin_pct": round((num_ebit / num_rev) * 100.0, 2) if (num_ebit is not None and num_rev and num_rev > 0) else None,
            "fcf_conversion_pct": round((num_fcf / num_ni) * 100.0, 2) if (num_fcf is not None and num_ni and num_ni != 0) else None,
            "roe_pct": round((num_ni / num_eq) * 100.0, 2) if (num_ni is not None and num_eq and num_eq > 0) else None,
            "debt_to_equity_pct": round((num_debt / num_eq) * 100.0, 2) if (num_debt is not None and num_eq and num_eq > 0) else None,
            "raw_table": raw_table,
        }
        financial_probe["metrics"] = metrics_dict
        sec_hist, sec_q = (
            load_sec_history_and_quarter(self.data_dir, clean_ticker, max_years=4)
            if (market == "US" and financial_probe["has_audited_statement"])
            else ([], None)
        )
        financial_probe["historical_series"] = sec_hist
        financial_probe["latest_quarter"] = sec_q
        scheduler = getattr(self, "scheduler", None)
        if scheduler is not None:
            financial_probe["scheduled_calculation"] = scheduler.latest_company_financial_metric(clean_ticker)

        asset_cat = AssetClassClassifier.classify(clean_ticker, company_name)
        is_non_corp = AssetClassClassifier.is_non_corporate_instrument(clean_ticker, company_name)
        arch_entry = self._load_single_ticker_ohlcv(clean_ticker)

        # 若标的未列入 raw 报价切片，但历史日线归档已存在最新收盘基准且通过交易日时效验证，则诚实注入 PREVIOUS_CLOSE
        cur_price = quote_info["price"] if quote_info and quote_info["is_valid"] else None
        archive_quote_fallback: Optional[Dict[str, Any]] = None
        if cur_price is None and quote_info is None and arch_entry and arch_entry[0] == "daily_archive":
            arch_bars_preview = arch_entry[1] or []
            if arch_bars_preview:
                last_bar = arch_bars_preview[-1]
                prev_bar = arch_bars_preview[-2] if len(arch_bars_preview) >= 2 else None
                last_close = float(last_bar.get("close") or 0.0)
                last_dt = str(last_bar.get("date") or "")[:10]
                if last_close > 0 and last_dt:
                    from datetime import datetime, timezone
                    ts_suffix = "T06:30:00Z" if market == "JP" else "T21:00:00Z"
                    arch_ts_iso = f"{last_dt}{ts_suffix}"
                    is_wknd = datetime.now(timezone.utc).weekday() in (5, 6)
                    ver = UnifiedDataCollectionGateway.verify_and_prepare_quote(
                        clean_ticker,
                        market,
                        last_close,
                        arch_ts_iso,
                        "JPY" if market == "JP" else "USD",
                        max_staleness_hours=96.0 if is_wknd else None,
                    )
                    if ver.get("is_valid"):
                        cur_price = round(last_close, 4)
                        prev_cl = float(prev_bar["close"]) if (prev_bar and prev_bar.get("close")) else None
                        chg = round(last_close - prev_cl, 4) if (prev_cl and prev_cl > 0) else None
                        chg_pct = round(((last_close - prev_cl) / prev_cl) * 100.0, 2) if (prev_cl and prev_cl > 0) else None
                        archive_quote_fallback = {
                            "ticker": clean_ticker,
                            "market": market,
                            "company_name": company_name,
                            "price": cur_price,
                            "previous_close": prev_cl,
                            "change": chg,
                            "change_percent": chg_pct,
                            "currency": "JPY" if market == "JP" else "USD",
                            "data_status": "PREVIOUS_CLOSE",
                            "session_type": "previous_close_baseline",
                            "is_valid": True,
                            "timestamp_iso": arch_ts_iso,
                            "timestamp_formatted": f"{last_dt} 收盘基准 (OHLCV归档)",
                            "source": "Yahoo Finance 历史归档日线 (前收盘基准)",
                        }

        # 5. KMV-Merton 信用违约探针（非企业实体拦截 + 实测 60D 日线波动率注入 + 同币种无风险利率）
        credit_probe: Dict[str, Any]
        if is_non_corp:
            credit_probe = {
                "status": "NOT_APPLICABLE_NON_CORPORATE",
                "asset_class": asset_cat.value,
                "note": "非运营企业主体（ETF/指数/贵金属信托）无企业有息债务与违约风险结构，不适用 KMV-Merton 信用违约模型",
            }
        else:
            dyn_credit_rf, _, _ = self._resolve_risk_free_baseline(market, quotes_map=quotes_map, as_of_iso=as_of_iso)
            if cur_price and num_shares and num_assets and num_debt is not None and num_liab is not None and dyn_credit_rf is None and market == "JP":
                credit_probe = {
                    "status": "REQUIRES_JP_RF_BASELINE",
                    "note": "暂缺官方 JPY 10年期国债无风险利率基准 (JGB 10Y)，已隔离美债 ^TNX 跨币种混算",
                }
            elif cur_price and num_shares and num_assets and num_debt is not None and num_liab is not None and dyn_credit_rf is not None:
                try:
                    emp_risk = resolve_empirical_risk_profile(
                        self, clean_ticker, market, preloaded_bars=arch_entry[1] if arch_entry else None
                    )
                    eq_vol_pct = emp_risk.get("realized_vol_60d_pct")
                    eq_vol = round(max(0.12, min(1.50, float(eq_vol_pct) / 100.0)), 4) if eq_vol_pct is not None else 0.35
                    vol_basis = emp_risk.get("volatility_basis", "DEFAULT_35PCT_NO_OHLCV")
                    num_cur_price = _safe_parse_num(cur_price) or 0.0
                    mkt_cap = num_cur_price * num_shares
                    raw_st_debt = _safe_parse_num(raw_table.get("short_term_debt"))
                    raw_lt_debt = _safe_parse_num(raw_table.get("long_term_debt"))
                    if raw_st_debt is not None or raw_lt_debt is not None:
                        st_debt = float(raw_st_debt if raw_st_debt is not None else max(0.0, num_debt - float(raw_lt_debt or 0.0)))
                        lt_debt = float(raw_lt_debt if raw_lt_debt is not None else max(0.0, num_debt - st_debt))
                        debt_split_basis = "XBRL_EXACT_MATURITY"
                    else:
                        st_debt = num_debt * 0.30
                        lt_debt = num_debt * 0.70
                        debt_split_basis = "STANDARD_30_70_FALLBACK"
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
                    credit_probe = {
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
                    credit_probe = {"status": "INSUFFICIENT_INPUTS", "note": str(exc)}
            else:
                credit_probe = {
                    "status": "REQUIRES_COMPLETE_BALANCE_SHEET_AND_SHARES",
                    "note": "缺少完整有息负债或总股本底账，暂不执行信用违约模型测算",
                }

        # 6. 调用 AI 投研适配器产出纯商业语言质性研判（显式剥离机械打分字段）
        audited_facts_for_ai = {
            "revenue": rev,
            "gross_profit": gp,
            "operating_income": ebit,
            "net_income": ni,
            "free_cash_flow": fcf,
            "total_assets": assets,
            "total_liabilities": liab,
            "stockholders_equity": eq,
            "cash": cash,
            "total_debt": debt,
            "gross_margin_pct": metrics_dict.get("gross_margin_pct"),
            "roe_pct": metrics_dict.get("roe_pct"),
            "fcf_conversion_pct": metrics_dict.get("fcf_conversion_pct"),
            "revenue_cagr_3y": raw_table.get("revenue_cagr_3y") or (sec_rec or {}).get("revenue_cagr_3y"),
            "source_filing": financial_probe.get("source_filing"),
            "period": financial_probe.get("period"),
            "currency": financial_probe.get("currency"),
        }
        ai_raw = AIEngineAdapter.get_analysis(
            ticker=clean_ticker,
            market=market,
            company_name=company_name,
            industry_name=ind_rep.industry_name_zh,
            audited_facts=audited_facts_for_ai,
            live_mode=False,
            industry_id=ind_rep.industry_id,
        )
        # 严格过滤机械分数字段，保证完全按用户要求输出文字分析与商业逻辑
        ai_qualitative = {k: v for k, v in ai_raw.items() if k != "qualitative_scores"}
        ai_qualitative["analysis_mode"] = "LOCAL_DETERMINISTIC_AI_SYNTHESIS_NO_SCORING"

        # 7. 构建三态情景估值走廊（仅当有真实现价 + 真实 FCF/股或同量纲 SEPA 枢轴走廊时构建，不瞎猜价格或混用汇率）
        scenario_cards: Optional[Dict[str, Any]] = None
        corridor_basis = "UNAVAILABLE"
        corridor_note = "缺少同币种三表自由现金流或对齐后的枢轴走廊基准，暂不展示价格走廊。"
        if cur_price and float(cur_price) > 0:
            p_now = float(cur_price)
            floor_v = None
            fair_v = None
            target_v = None
            if market in ("US", "JP") and num_fcf is not None and num_shares is not None and num_fcf > 0 and num_shares > 0:
                net_cash_ps = ((num_cash or 0.0) - (num_debt or 0.0)) / num_shares
                fcf_ps = num_fcf / num_shares
                mults = (16.0, 22.0, 28.0) if market == "JP" else (18.0, 25.0, 32.0)
                floor_v = max(1.0, round(fcf_ps * mults[0] + net_cash_ps, 2))
                fair_v = max(floor_v, round(fcf_ps * mults[1] + net_cash_ps, 2))
                target_v = max(fair_v, round(fcf_ps * mults[2] + net_cash_ps, 2))
                src_tag = "SEC" if market == "US" else "EDINET/决算短信"
                corridor_basis = f"{src_tag}_FCF_PER_SHARE_SENSITIVITY ({int(mults[0])}x / {int(mults[1])}x / {int(mults[2])}x + NetCash)"
                corridor_note = f"已基于{src_tag}官方同币种现金流与稀释股本生成透明自由现金流敏感性估值走廊。"
            elif sepa_record and sepa_record.get("pivot_price"):
                sepa_latest = float(sepa_record.get("latest_price") or p_now)
                ratio = sepa_latest / p_now if p_now > 0 else 0.0
                if 0.4 <= ratio <= 2.5:
                    piv = float(sepa_record["pivot_price"])
                    floor_v = round(min(p_now, piv) * 0.88, 2)
                    fair_v = round(piv, 2)
                    target_v = round(piv * 1.25, 2)
                    corridor_basis = "SEPA_PIVOT_STRUCTURAL_BAND (-12%止损底线 / 枢轴突破 / +25%目标)"
                    corridor_note = "已基于同量纲 SEPA 第二阶段枢轴位构筑战术观察走廊。"
                else:
                    corridor_basis = "UNIT_MISMATCH_BLOCKED"
                    corridor_note = (
                        f"已触发量纲护栏：SEPA 筛选价格 ({sepa_latest}) 与最新行情报价 ({p_now} {market}) 存在量纲或复权/币种差异，"
                        "已拦截混算估值走廊，请先通过 AI 浏览器或 EDINET 补齐官方同币种财报原档。"
                    )

            if floor_v is not None and fair_v is not None and target_v is not None:
                try:
                    scenario_cards = AIResearchAgent.synthesize_three_state_scenario_cards(
                        quote_data={
                            "current_price": p_now,
                            "pessimistic_floor": floor_v,
                            "fair_anchor": fair_v,
                            "optimistic_target": target_v,
                        },
                        ai_analysis=ai_qualitative,
                        param_adjustments={"supply_chain_risk_multiplier": 1.0},
                    )
                    scenario_cards["corridor_basis"] = corridor_basis
                    scenario_cards["corridor_note"] = corridor_note
                except Exception:
                    scenario_cards = None

        # 8. 时机与历史 K 线序列边界诚实声明（复用单票全量 250 日 OHLCV 归档序列）
        clean_sym = clean_ticker[:-2] if clean_ticker.endswith((".T", "_T")) else clean_ticker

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
                    if isinstance(scr_piv, (int, float)) and scr_piv > 0 and 0.4 <= (last_c / float(scr_piv)) <= 2.5:
                        pivot_px = round(float(scr_piv), 2)
                    else:
                        pivot_px = raw_60d_piv
                    is_stage2 = bool(
                        len(closes_all) >= 150
                        and last_c > ma50
                        and ma50 > ma150
                        and (len(closes_all) < 200 or (ma150 > ma200 and ma200 >= ma200_prev))
                    )
                    has_intraday_ohlcv = any(
                        (b["high"] > b["low"]) or (b["volume"] > 0) for b in arch_bars[-20:]
                    )
                    if has_intraday_ohlcv:
                        contractions = _extract_real_contractions(arch_bars)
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

        data_status = (quote_info or {}).get("data_status") or (
            "PREVIOUS_CLOSE" if financial_probe["has_audited_statement"] or sepa_record else "PARTIAL"
        )

        # 8b. 法证质量与财务舞弊探针 (Beneish M-Score 8 因子 — 非企业实体/缺底稿强拦截)
        forensics_probe: Dict[str, Any] = {}
        if is_non_corp or asset_cat.value == "Broad_Or_Sector_ETF":
            forensics_probe = {
                "status": "NOT_APPLICABLE_NON_CORPORATE",
                "asset_class": asset_cat.value,
                "data_completeness": "NOT_APPLICABLE",
                "comparison_basis_zh": "非运营企业主体（ETF/指数/贵金属信托）不编制营业收入与应收账款三表，Beneish M-Score 舞弊模型物理不适用。",
                "note": "已拦截 ETF/商品信托无财务底稿的伪舞弊打分；请结合费率摩擦、折溢价与宏观实际利率画像评估。",
            }
        elif not financial_probe.get("has_audited_statement") or not ((num_rev and num_rev > 0) or (num_assets and num_assets > 0)):
            forensics_probe = {
                "status": "NOT_APPLICABLE_NO_FILINGS",
                "asset_class": asset_cat.value,
                "data_completeness": "MISSING_FILINGS",
                "comparison_basis_zh": "本地暂缺该标的经审计官方三表原档（缺少营收与资产负债表基数），严禁输出默认空值推演的伪 M-Score。",
                "note": "已拦截缺官方财报底账标的的假阳性/假阴性法证打分；需先补充 SEC 10-K/10-Q 或东证有价证券报告书。",
            }
        else:
            prev_rev = _safe_parse_num(
                raw_table.get("revenue_prior")
                or raw_table.get("prev_revenue")
                or raw_table.get("prior_revenue")
                or (sec_rec or {}).get("revenue_prior")
                or (sec_rec or {}).get("prev_revenue")
            )
            prev_assets = _safe_parse_num(
                raw_table.get("total_assets_prior")
                or raw_table.get("prev_total_assets")
                or raw_table.get("prior_total_assets")
                or (sec_rec or {}).get("total_assets_prior")
                or (sec_rec or {}).get("prev_total_assets")
            )
            has_two_periods = bool(prev_rev and prev_rev > 0 and prev_assets and prev_assets > 0)
            num_cogs = _safe_parse_num(raw_table.get("cost_of_revenue") or raw_table.get("cogs"))
            if num_cogs is None and num_rev is not None and num_gp is not None:
                num_cogs = max(0.0, num_rev - num_gp)
            raw_for_forensics: Dict[str, Any] = {
                "Revenue": num_rev,
                "curr_sales": num_rev,
                "GrossProfit": num_gp,
                "TotalAssets": num_assets,
                "curr_total_assets": num_assets,
                "OperatingIncome": num_ebit,
                "NetIncome": num_ni,
                "curr_net_income": num_ni,
                "FreeCashFlow": num_fcf,
            }
            opt_curr_map = {
                "curr_cogs": num_cogs,
                "CostOfRevenue": num_cogs,
                "curr_receivables": _safe_parse_num(raw_table.get("accounts_receivable") or (sec_rec or {}).get("accounts_receivable")),
                "curr_current_assets": _safe_parse_num(raw_table.get("current_assets")),
                "curr_ppe_net": _safe_parse_num(raw_table.get("ppe_net")),
                "curr_depreciation": _safe_parse_num(raw_table.get("depreciation")),
                "curr_sga": _safe_parse_num(raw_table.get("sga_expense") or raw_table.get("sga")),
                "curr_long_term_debt": _safe_parse_num(raw_table.get("long_term_debt") or raw_table.get("total_debt")),
                "curr_current_liabilities": _safe_parse_num(raw_table.get("current_liabilities")),
                "curr_cfo": _safe_parse_num(raw_table.get("operating_cash_flow") or raw_table.get("cfo")),
            }
            for k, v in opt_curr_map.items():
                if v is not None:
                    raw_for_forensics[k] = v
            raw_for_forensics.setdefault("AccountsReceivableNetCurrent", opt_curr_map.get("curr_receivables") or 0.0)
            raw_for_forensics.setdefault("DepreciationAndAmortization", opt_curr_map.get("curr_depreciation") or 0.0)
            if has_two_periods:
                prev_gp = _safe_parse_num(raw_table.get("gross_profit_prior"))
                prev_cogs = _safe_parse_num(raw_table.get("cost_of_revenue_prior") or raw_table.get("cogs_prior"))
                if prev_cogs is None and prev_rev and prev_gp is not None:
                    prev_cogs = max(0.0, prev_rev - prev_gp)
                opt_prev_map = {
                    "PrevRevenue": prev_rev,
                    "prev_sales": prev_rev,
                    "PrevTotalAssets": prev_assets,
                    "prev_total_assets": prev_assets,
                    "prev_cogs": prev_cogs,
                    "prev_receivables": _safe_parse_num(raw_table.get("accounts_receivable_prior")),
                    "prev_current_assets": _safe_parse_num(raw_table.get("current_assets_prior")),
                    "prev_ppe_net": _safe_parse_num(raw_table.get("ppe_net_prior")),
                    "prev_depreciation": _safe_parse_num(raw_table.get("depreciation_prior")),
                    "prev_sga": _safe_parse_num(raw_table.get("sga_expense_prior") or raw_table.get("sga_prior")),
                    "prev_long_term_debt": _safe_parse_num(raw_table.get("long_term_debt_prior") or raw_table.get("total_debt_prior")),
                    "prev_current_liabilities": _safe_parse_num(raw_table.get("current_liabilities_prior")),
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
                    completeness = "FULL_TWO_PERIOD" if has_two_periods else "SINGLE_PERIOD_PARTIAL"
                    basis_zh = (
                        "连续两期官方三表同比法证核算 (SEC/Batch 2Y XBRL)"
                        if has_two_periods
                        else "单期财报推演基准（缺连续两年应收/折旧/资产同比明细，先验对比系数按 0.90x 稳健锚定；仅供参考而非独立舞弊定性）"
                    )
                    forensics_probe = {
                        **forensics_res,
                        "status": "COMPUTED_VERIFIED" if has_two_periods else "SINGLE_PERIOD_PARTIAL",
                        "data_completeness": completeness,
                        "comparison_basis_zh": basis_zh,
                        "asset_class": asset_cat.value,
                    }
            except Exception as e:
                forensics_probe = {"status": "UNAVAILABLE", "note": f"法证探针分析跳过: {e}"}

        # 8c. 反向 DCF 市场隐含 FCF 复合年化增速探针（非企业实体拦截 + 同币种无风险利率绑定）
        reverse_dcf_probe: Dict[str, Any] = {}
        eval_price = float(cur_price) if (cur_price and float(cur_price) > 0) else (float(quote_info.get("raw_price") or 0.0) if quote_info else 0.0)
        sym_pref = "¥" if market == "JP" else "$"
        if is_non_corp:
            reverse_dcf_probe = {
                "status": "NOT_APPLICABLE_NON_CORPORATE",
                "note": "非运营企业实体（ETF/指数/贵金属信托）不编制企业自由现金流，不适用反向 DCF 隐含增速推演。",
            }
        elif eval_price > 0 and num_fcf and num_shares and num_fcf > 0 and num_shares > 0:
            dyn_rf, _, _ = self._resolve_risk_free_baseline(market, quotes_map=quotes_map, as_of_iso=as_of_iso)

            if dyn_rf is None:
                reverse_dcf_probe = {
                    "status": "REQUIRES_JP_RF_BASELINE",
                    "note": "暂缺官方 JPY 10年期国债无风险利率基准，已严格隔离美债 ^TNX 跨币种混算（请在估值参数栏手动输入 JGB 无风险利率推演）。",
                }
            else:
                try:
                    from finance_tools.forensics_and_valuation.valuation import reverse_dcf
                    p_target = eval_price
                    net_d = float(num_debt or 0.0) - float(num_cash or 0.0)
                    t_g = 0.015 if market == "JP" else 0.025
                    discount_r = max(t_g + 0.02, min(0.15, dyn_rf + 0.055))
                    rev_res = reverse_dcf(
                        target_price=p_target,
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
                            "target_price": p_target,
                            "currency": "JPY" if market == "JP" else "USD",
                            "implied_fcf_growth_5y_pct": implied_g,
                            "discount_rate_pct": round(discount_r * 100.0, 2),
                            "terminal_growth_pct": round(t_g * 100.0, 2),
                            "iterations": rev_res.get("iterations", 0),
                            "summary_zh": f"当前市价 {sym_pref}{p_target:,.2f} 隐含未来 5 年自由现金流需维持年化 {implied_g}% 复合高增速 (基于 WACC {discount_r*100:.1f}%)",
                        }
                    else:
                        reverse_dcf_probe = {
                            "status": rev_res.get("status", "OUT_OF_BOUNDS"),
                            "note": "当前股价超出 5 年 -40%~+90% FCF 增速收敛区间",
                        }
                except Exception as e:
                    reverse_dcf_probe = {"status": "INSUFFICIENT_INPUTS", "note": str(e)}
        else:
            reverse_dcf_probe = {
                "status": "REQUIRES_POSITIVE_FCF_AND_PRICE",
                "note": "需具备真实正向自由现金流、现价与总股本底账方可反推增长预期",
            }

        # 8d. 存货周期与 DIO 运转效率探针
        inventory_probe: Dict[str, Any] = {}
        inv = raw_table.get("inventory") or (sec_rec or {}).get("inventory") or facts.get("finished_goods")
        num_inv = _safe_parse_num(inv)
        if is_non_corp:
            inventory_probe = {
                "status": "NOT_APPLICABLE_NON_CORPORATE",
                "note": "非运营企业实体（ETF/指数/贵金属信托）不适用实体存货周转天数 (DIO) 测算",
            }
        elif num_inv is not None and num_rev and num_rev > 0:
            raw_cogs = _safe_parse_num(raw_table.get("cost_of_revenue"))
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

        # 9. 嵌入全自动带入底层事实的多阶段 DCF、WACC 与杜邦估值模型
        auto_val_res = None
        auto_valuation_issue = None
        try:
            val_code, val_payload = self.auto_calculate_company_valuation(clean_ticker)
            if val_code == 200 and val_payload.get("ok"):
                auto_val_res = val_payload.get("data")
            else:
                auto_valuation_issue = (val_payload.get("error") or {}).get("message")
        except Exception:
            auto_valuation_issue = "自动估值执行失败"

        # 10. 关联突发舆情与业务冲击事件 (News & Event Radar Linkage)
        events_analysis = self.get_company_events(clean_ticker, company_name)

        # 11. 买方多资产自适应分类与穿透画像（复用已计算 asset_cat 与行情表）
        multi_asset_profile = self._build_multi_asset_profile(
            clean_ticker=clean_ticker,
            company_name=company_name,
            market=market,
            cur_price=cur_price,
            asset_cat=asset_cat,
            quotes_map=quotes_map,
        )

        fallback_spark = self._build_price_sparkline(
            clean_ticker,
            current_price=cur_price,
            prev_close=(quote_info or {}).get("previous_close") or (quote_info or {}).get("raw_price"),
            current_date=(quote_info or {}).get("timestamp_iso"),
            is_valid_current=bool(cur_price and cur_price > 0),
        )
        knowledge_context = (
            self.get_company_knowledge_context(
                ticker=clean_ticker,
                industry_id=getattr(ind_rep, "industry_id", "") or "",
                industry_name_zh=getattr(ind_rep, "industry_name_zh", "") or "",
                sector_name_zh=getattr(ind_rep, "sector_name_zh", "") or "",
            )
            if hasattr(self, "get_company_knowledge_context")
            else None
        )
        trader_position_context = self._build_trader_position_context(clean_ticker, cur_price) if hasattr(self, "_build_trader_position_context") else None
        from ._common import build_industry_peers_and_benchmark

        num_cogs_eff = _safe_parse_num(raw_table.get("cost_of_revenue") or raw_table.get("cogs"))
        if num_cogs_eff is None and num_rev is not None and num_gp is not None:
            num_cogs_eff = max(0.0, float(num_rev) - float(num_gp))
        actual_dio_val = inventory_probe.get("estimated_dio_days") if isinstance(inventory_probe, dict) else None
        industry_peers, company_vs_industry = build_industry_peers_and_benchmark(
            self,
            clean_ticker,
            market,
            ind_rep,
            num_rev,
            num_cogs_eff,
            float(actual_dio_val) if isinstance(actual_dio_val, (int, float)) else None,
            limit=8,
        )
        return self._envelope(
            {
                "ticker": clean_ticker,
                "market": market,
                "company_name": company_name,
                "asset_category": asset_cat.value,
                "multi_asset_profile": multi_asset_profile,
                "scoring_disabled": True,
                "quote": quote_info
                or archive_quote_fallback
                or {
                    "ticker": clean_ticker,
                    "market": market,
                    "price": cur_price,
                    "currency": "JPY" if market == "JP" else "USD",
                    "data_status": "PREVIOUS_CLOSE" if cur_price else "NOT_CONFIGURED",
                    "timestamp_iso": as_of_iso,
                    "timestamp_formatted": f"筛选底账基准价 {cur_price}" if cur_price else "未进入 24 只高频行情列表",
                    **fallback_spark,
                },
                "industry_profile": {
                    "industry_id": ind_rep.industry_id,
                    "industry_name_zh": ind_rep.industry_name_zh,
                    "sector_name_zh": ind_rep.sector_name_zh,
                    "macro_sector_id": ind_rep.macro_sector_id,
                    "macro_sector_name_zh": ind_rep.macro_sector_name_zh,
                    "description": ind_rep.description,
                    "key_drivers": ind_rep.key_drivers,
                    "accounting_focus": ind_rep.accounting_focus,
                    "moat_types": ind_rep.moat_types,
                    "risk_factors": ind_rep.risk_factors,
                    "causal_sensitivities": ind_rep.causal_sensitivities,
                    "representative_tickers": ind_rep.representative_tickers,
                    "economic_structure": ind_rep.economic_structure,
                    "supply_chain_dynamics": ind_rep.supply_chain_dynamics,
                    "financial_guardrails": ind_rep.financial_guardrails,
                    "forensic_audit_rules": ind_rep.forensic_audit_rules,
                    "causal_scenarios": ind_rep.causal_scenarios,
                    "sec_sic": getattr(ind_rep, "sec_sic", None),
                    "sec_sic_desc": getattr(ind_rep, "sec_sic_desc", None),
                    "company_vs_industry": company_vs_industry,
                },
                "industry_peers": industry_peers,
                "knowledge_context": knowledge_context,
                "trading_execution_plan": trading_execution_plan,
                "trader_position_context": trader_position_context,
                "ai_qualitative_analysis": ai_qualitative,
                "three_state_scenario_corridor": scenario_cards,
                "corridor_status": {
                    "available": scenario_cards is not None,
                    "basis": corridor_basis,
                    "note": corridor_note,
                },
                "quantitative_probes": {
                    "financial_audit": financial_probe,
                    "credit_kmv_probe": credit_probe,
                    "timing_and_ohlcv_probe": ohlcv_probe,
                    "forensics_m_score_probe": forensics_probe,
                    "reverse_dcf_probe": reverse_dcf_probe,
                    "inventory_dio_probe": inventory_probe,
                },
                "automated_valuation": auto_val_res,
                "automated_valuation_issue": auto_valuation_issue,
                "events_analysis": events_analysis,
            },
            as_of=(quote_info or {}).get("timestamp_iso", as_of_iso),
            source="FinancialAnalysisGateway + AIEngineAdapter + AIDossierSynthesizer + SEC",
            status=data_status,
        )

    def _build_trader_position_context(self, clean_ticker: str, cur_price: Optional[float]) -> Optional[Dict[str, Any]]:
        """提取当前标的的在途实盘持仓与盯盘预警，直接映射至 K 线主图坐标叠加."""
        if not hasattr(self, "trader_workspace"):
            return None
        try:
            from financial_reporting.trader_workspace_store import normalize_trader_ticker

            norm_tk = normalize_trader_ticker(clean_ticker)
            open_pos_list: List[Dict[str, Any]] = []
            ref_px = float(cur_price) if isinstance(cur_price, (int, float)) and cur_price > 0 else None
            for pos in self.trader_workspace.list_positions():
                if pos.get("status") == "OPEN" and normalize_trader_ticker(pos.get("ticker", "")) == norm_tk:
                    e_px = float(pos["entry_price"])
                    s_px = float(pos["stop_price"])
                    t_px = float(pos["target_price"]) if pos.get("target_price") is not None else None
                    shs = int(pos["shares"])
                    u_risk = max(1e-6, e_px - s_px)
                    open_pos_list.append({
                        "position_id": pos["position_id"],
                        "shares": shs,
                        "entry_price": e_px,
                        "stop_price": s_px,
                        "target_price": t_px,
                        "unrealized_pnl": round((ref_px - e_px) * shs, 2) if ref_px is not None else None,
                        "unrealized_pnl_pct": round(((ref_px - e_px) / e_px) * 100.0, 2) if (ref_px is not None and e_px > 0) else None,
                        "r_multiple": round((ref_px - e_px) / u_risk, 2) if ref_px is not None else None,
                        "opened_at": pos.get("opened_at"),
                    })

            wl_alert = None
            for w_row in self.trader_workspace.list_watchlist():
                if normalize_trader_ticker(w_row.get("ticker", "")) == norm_tk:
                    if w_row.get("alert_above") is not None or w_row.get("alert_below") is not None:
                        wl_alert = {
                            "alert_above": w_row.get("alert_above"),
                            "alert_below": w_row.get("alert_below"),
                        }
                    break

            return {
                "has_open_position": len(open_pos_list) > 0,
                "open_positions": open_pos_list,
                "watchlist_alert": wl_alert,
            }
        except Exception:
            return None

    def calculate_position_size_api(self, body: Dict[str, Any]) -> Tuple[int, Dict[str, Any]]:
        """实盘仓位与单笔最大风险风控计算接口（边界校验 + 严格返回金融核心引擎结果）."""
        from financial_core.engines.trade_execution_engine import calculate_position_sizing_plan

        try:
            account_capital = float(body.get("account_capital"))
            risk_budget_pct = float(body.get("risk_budget_pct"))
            entry_price = float(body.get("entry_price"))
            stop_price = float(body.get("stop_price"))
            target_raw = body.get("target_price")
            target_price = float(target_raw) if (target_raw is not None and str(target_raw).strip() != "") else None
            market = str(body.get("market") or "US").strip().upper()
            profile = str(body.get("profile") or "Standard_Institutional").strip()
            plan = calculate_position_sizing_plan(
                account_capital=account_capital,
                risk_budget_pct=risk_budget_pct,
                entry_price=entry_price,
                stop_price=stop_price,
                market=market,
                target_price=target_price,
                profile=profile,
            )
            return 200, self._envelope(
                plan,
                as_of=_utc_now_iso(),
                source="financial_core.engines.trade_execution_engine.calculate_position_sizing_plan",
                status="FRESH",
            )
        except (TypeError, ValueError) as exc:
            return self.error_envelope("INVALID_POSITION_INPUT", str(exc), status_code=400)

    # =========================================================================
    # 流水线启停控制台、运行历史与看板桥接
    # =========================================================================


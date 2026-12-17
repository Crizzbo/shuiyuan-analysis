# -*- coding: utf-8 -*-
"""全资产池索引、个股深度档案与关联事件下钻领域 Mixin."""
from __future__ import annotations

import json
import math
from statistics import fmean
from typing import Any, Dict, List, Optional

from financial_core.engines.company_facts_normalizer import (
    build_normalized_company_facts,
    build_statement_metrics_dict,
    scale_sec_history_and_quarter_for_adr,
)
from financial_core.engines.multi_asset_screening_engine import AssetClassClassifier
from financial_core.engines.valuation_params import is_official_filing
from finance_tools.governance_and_pipeline.company_names import company_identity, company_name_index, display_name
from finance_tools.governance_and_pipeline.financial_analysis_gateway import FinancialAnalysisGateway
from financial_reporting.ai_research_agent import AIEngineAdapter, AIResearchAgent
from financial_reporting.analysis_snapshot import snapshot_for_display
from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway
from financial_reporting.quote_freshness_label import freshness_label, load_freshness_labels
from financial_reporting.valuation_anchor import corridor_anchor
from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway
from financial_reporting.prospectus_facts import load_prospectus_summary

from ._common import (
    _safe_read_json,
    _utc_now_iso,
    load_sec_history_and_quarter,
    resolve_verified_archive_quote_fallback,
)
from ._company_probes import (
    build_credit_kmv_probe,
    build_forensics_m_score_probe,
    build_ohlcv_sepa_probe,
    build_reverse_dcf_and_dio_probes,
)

from ._company_screener_mixin import _CompanyScreenerMixin


class TerminalCompanyAnalysisMixin(_CompanyScreenerMixin):
    """个股深度档案、量化探针与实盘仓位风控台 Mixin."""

    def resolve_display_valuation(
        self, ticker: str, *, quotes_map: Dict[str, Dict[str, Any]], as_of_iso: Optional[str], market: str
    ) -> tuple:
        """页面展示用的那一份估值：(估值结果或 None, 无法估值的原因或 None, 来源说明)。

        个股页的估值区间、25 项指标与市场隐含增速都只读这一份（valuation_anchor 取参数）。
        优先展示当日分析快照（收盘后生成、只追加），保证同一交易日内结论不随打开时间变化；
        没有对应当前交易日的快照时才现场试算，并在页面标明“实时试算”。
        快照里的公司名是生成当时写入的，读出后按名称表重查（只改返回的副本，快照文件不动）。
        """
        snapshot = snapshot_for_display(self.data_dir, ticker, quotes_map.get(ticker) or {}, market)
        if snapshot and snapshot["is_current"]:
            source = {"kind": "SNAPSHOT", **{k: snapshot.get(k) for k in (
                "trading_date", "generated_at", "valuation_params_version", "snapshot_file")}}
            valuation = snapshot["valuation"]
            if isinstance(valuation, dict):
                valuation = {**valuation, "company_name": display_name(ticker, market)}
            return valuation, (snapshot.get("blocked_reason") or {}).get("message"), source
        source = {"kind": "LIVE", "stale_snapshot_date": (snapshot or {}).get("trading_date")}
        try:
            code, payload = self.auto_calculate_company_valuation(ticker, quotes_map=quotes_map, as_of_iso=as_of_iso)
        except Exception:
            return None, "自动估值执行失败", source
        if code == 200 and payload.get("ok"):
            return payload.get("data"), None, source
        return None, (payload.get("error") or {}).get("message"), source

    def get_company_names(self) -> Dict[str, Any]:
        """名称表只读接口：前端的悬停卡、快捷标的与事件实体跳转都用这一份名字。"""
        return self._envelope(company_name_index(), as_of="", source="config/company_names.json", status="OK")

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
            or QuoteFreshnessGateway.market_of_ticker(clean_ticker)
        )
        # 显示名统一查名称表（表外用官方登记名）；行情归档里存的旧名不再采用
        identity = company_identity(clean_ticker, market)
        company_name = identity["display_name"]
        # 名称表、官方登记名单、标的池、行情、档案、财报底账都查不到的代码，如实提示“查无此代码”，不让空壳页面看起来像正常结果
        unknown_ticker = (
            identity["name_source"] == "TICKER"
            and not quote_info and universe_entry is None and dossier is None and sec_rec is None
        )
        unknown_ticker_warning = (
            f"名称表、官方登记名单、行情与财报底账里都查不到“{clean_ticker}”，请核对代码是否输错；以下各栏均无数据。"
            if unknown_ticker else None
        )
        # 资产类别按名称关键词判断，用信息更完整的官方登记名，没有时用显示名
        classify_name = identity["official_name"] or company_name

        # 3. 调用既有行业知识网关
        gw = FinancialAnalysisGateway.get_instance()
        ind_rep = gw.analyze_industry(clean_ticker)

        # 4. 统一通过 SSOT 标准化归口引擎对齐币种、20-F ADR 汇价/股本比、拆股与东证恒等式
        raw_table_in = (dossier or {}).get("raw_financials_table") or {}
        # 三表是否来自官方底账：有档案三表看其来源标记；只有 SEC 采集记录时即 SEC 官方
        filing_verified = is_official_filing(raw_table_in.get("provenance")) if raw_table_in else sec_rec is not None
        facts = (dossier or {}).get("facts") or {}
        asset_cat = AssetClassClassifier.classify(clean_ticker, classify_name)
        is_non_corp = AssetClassClassifier.is_non_corporate_instrument(clean_ticker, classify_name)
        is_financial_ind = getattr(ind_rep, "industry_id", "") in ("banks", "insurance")
        expected_ccy = "JPY" if market == "JP" else "USD"

        cur_price = quote_info["price"] if quote_info and quote_info.get("is_valid") else None
        archive_quote_fallback: Optional[Dict[str, Any]] = None
        if cur_price is None and quote_info is None:
            arch_q = resolve_verified_archive_quote_fallback(self, clean_ticker, market, expected_ccy, quotes_map)
            if arch_q:
                cur_price = float(arch_q["price"])
                archive_quote_fallback = {
                    "ticker": clean_ticker,
                    "market": market,
                    "company_name": company_name,
                    "price": cur_price,
                    "previous_close": arch_q.get("previous_close"),
                    "change": arch_q.get("change"),
                    "change_percent": arch_q.get("change_percent"),
                    "currency": expected_ccy,
                    "data_status": arch_q.get("data_status") or "PREVIOUS_CLOSE",
                    "session_type": "previous_close_baseline",
                    "is_valid": True,
                    "timestamp_iso": arch_q.get("timestamp_iso") or as_of_iso,
                    "timestamp_formatted": arch_q.get("timestamp_formatted") or "收盘基准 (OHLCV归档)",
                    "source": "Yahoo Finance 历史归档日线 (前收盘基准)",
                }

        nf = build_normalized_company_facts(
            ticker=clean_ticker,
            market=market,
            display_currency=expected_ccy,
            raw_table=raw_table_in,
            dossier=dossier,
            sec_rec=sec_rec,
            cur_price=float(cur_price) if (cur_price and float(cur_price) > 0) else None,
            quotes_map=quotes_map,
            data_dir=self.data_dir,
            is_financial_industry=is_financial_ind,
        )
        raw_table = nf.normalized_table
        num_rev = nf.revenue
        num_gp = nf.gross_profit
        num_ebit = nf.operating_income
        num_ni = nf.net_income
        num_fcf = nf.free_cash_flow
        num_assets = nf.total_assets
        num_liab = nf.total_liabilities
        num_eq = nf.stockholders_equity
        num_cash = nf.cash
        num_debt = nf.total_debt
        num_shares = nf.diluted_shares

        stmt_currency = nf.adr_currency_blocked or nf.display_currency
        metrics_dict = build_statement_metrics_dict(nf)
        metrics_dict["currency"] = stmt_currency
        financial_probe: Dict[str, Any] = {
            "has_audited_statement": nf.has_audited_statement,
            "source_filing": nf.source_filing if nf.has_audited_statement else "本地无完整三表原档（待补数）",
            "filing_verified": bool(nf.has_audited_statement and filing_verified),
            "period": nf.period_end if nf.has_audited_statement else None,
            "currency": stmt_currency,
            "balance_sheet_balanced": nf.is_balanced,
            "metrics": metrics_dict,
        }
        # 刚上市、还没有年报的公司展示招股书摘要；不进入估值
        prospectus = None if nf.has_audited_statement else load_prospectus_summary(self.data_dir, clean_ticker)
        if prospectus:
            financial_probe.update(prospectus=prospectus, source_filing=prospectus["source_label_zh"])
        if nf.balance_diff is not None:
            financial_probe["balance_sheet_abs_diff"] = nf.balance_diff
        if nf.balance_rel_ratio is not None:
            financial_probe["balance_sheet_rel_pct"] = round(nf.balance_rel_ratio * 100.0, 4)

        sec_hist, sec_q = (
            load_sec_history_and_quarter(self.data_dir, clean_ticker, max_years=4)
            if (market == "US" and nf.has_audited_statement)
            else ([], None)
        )
        sec_hist, sec_q = scale_sec_history_and_quarter_for_adr(
            sec_hist, sec_q, nf.fx_multiplier, nf.shares_ratio, nf.display_currency
        )
        financial_probe["historical_series"] = sec_hist
        financial_probe["latest_quarter"] = sec_q
        scheduler = getattr(self, "scheduler", None)
        if scheduler is not None:
            financial_probe["scheduled_calculation"] = scheduler.latest_company_financial_metric(clean_ticker)

        arch_entry = self._load_single_ticker_ohlcv(clean_ticker)

        credit_probe = build_credit_kmv_probe(
            self,
            clean_ticker=clean_ticker,
            market=market,
            expected_ccy=expected_ccy,
            asset_cat_value=asset_cat.value,
            is_non_corp=is_non_corp,
            nf=nf,
            cur_price=cur_price,
            quotes_map=quotes_map,
            as_of_iso=as_of_iso,
            arch_entry=arch_entry,
            gw=gw,
        )

        auto_val_res, auto_valuation_issue, valuation_source = self.resolve_display_valuation(
            clean_ticker, quotes_map=quotes_map, as_of_iso=as_of_iso, market=market
        )
        if prospectus:
            auto_valuation_issue = prospectus["valuation_note_zh"]
        audited_facts_for_ai = {
            "debt_strain": ((auto_val_res or {}).get("underlying_facts") or {}).get("debt_strain"),
            "revenue": num_rev,
            "gross_profit": num_gp,
            "operating_income": num_ebit,
            "net_income": num_ni,
            "free_cash_flow": num_fcf,
            "total_assets": num_assets,
            "total_liabilities": num_liab,
            "stockholders_equity": num_eq,
            "cash": num_cash,
            "total_debt": num_debt,
            "gross_margin_pct": metrics_dict.get("gross_margin_pct"),
            "roe_pct": metrics_dict.get("roe_pct"),
            "fcf_conversion_pct": metrics_dict.get("fcf_conversion_pct"),
            "revenue_cagr_3y": raw_table.get("revenue_cagr_3y") or (sec_rec or {}).get("revenue_cagr_3y"),
            "source_filing": financial_probe.get("source_filing"),
            "filing_verified": financial_probe["filing_verified"],
            "period": financial_probe.get("period"),
            "currency": financial_probe.get("currency"),
            # SEC 给出的最新年报财年，仅当它与本次三表同一期时才传入，用于标注精选档案文字的撰写口径
            "fiscal_year": (sec_rec or {}).get("fiscal_year")
            if (sec_rec or {}).get("fiscal_year_end") == financial_probe.get("period")
            else None,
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
            if not nf.adr_currency_blocked and not nf.adr_ratio_unregistered and market in ("US", "JP") and num_fcf is not None and num_shares is not None and num_fcf > 0 and num_shares > 0:
                net_cash_ps = ((num_cash or 0.0) - (num_debt or 0.0)) / num_shares
                fcf_ps = num_fcf / num_shares
                mults = (16.0, 22.0, 28.0) if market == "JP" else (18.0, 25.0, 32.0)
                floor_v = max(1.0, round(fcf_ps * mults[0] + net_cash_ps, 2))
                fair_v = max(floor_v, round(fcf_ps * mults[1] + net_cash_ps, 2))
                target_v = max(fair_v, round(fcf_ps * mults[2] + net_cash_ps, 2))
                verified = financial_probe["filing_verified"]
                corridor_basis = f"{'SEC' if verified else 'MANUAL'}_FCF_PER_SHARE_SENSITIVITY ({int(mults[0])}x / {int(mults[1])}x / {int(mults[2])}x + NetCash)"
                corridor_note = (
                    "已基于 SEC 官方同币种现金流与稀释股本生成透明自由现金流敏感性估值走廊。" if verified
                    else "已基于人工整理三表（未与原件核对）的同币种现金流与稀释股本生成自由现金流敏感性估值走廊，仅供参考。"
                )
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

        ohlcv_probe, sepa_record, trading_execution_plan = build_ohlcv_sepa_probe(
            clean_ticker=clean_ticker,
            market=market,
            cur_price=cur_price,
            quote_info=quote_info,
            arch_entry=arch_entry,
            universe_entry=universe_entry,
            sepa_record=sepa_record,
        )
        data_status = (quote_info or {}).get("data_status") or (
            "PREVIOUS_CLOSE" if financial_probe["has_audited_statement"] or sepa_record else "PARTIAL"
        )
        forensics_probe = build_forensics_m_score_probe(
            clean_ticker=clean_ticker,
            asset_cat_value=asset_cat.value,
            is_non_corp=is_non_corp,
            has_audited_statement=bool(financial_probe.get("has_audited_statement")),
            nf=nf,
            raw_table=raw_table,
            sec_rec=sec_rec,
            as_of_iso=as_of_iso,
            gw=gw,
        )
        reverse_dcf_probe, inventory_probe = build_reverse_dcf_and_dio_probes(
            market=market,
            expected_ccy=expected_ccy,
            is_non_corp=is_non_corp,
            nf=nf,
            cur_price=cur_price,
            anchor=corridor_anchor(auto_val_res),
        )

        events_analysis = self.get_company_events(clean_ticker, company_name)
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

        num_cogs_eff = nf.cost_of_revenue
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
            cost_basis=(nf.normalized_table or {}).get("cost_of_revenue_basis"),
            revenue_basis=(nf.normalized_table or {}).get("revenue_basis"),
        )
        # 存货快慢与行业对标同一句结论（按本行业健康线与警戒线），公司页各处不再各说各的
        if isinstance(inventory_probe, dict) and isinstance(company_vs_industry, dict) and company_vs_industry.get("dio_verdict"):
            inventory_probe["dio_health"] = company_vs_industry["dio_verdict"]
        display_quote = quote_info or archive_quote_fallback or {
            "ticker": clean_ticker,
            "market": market,
            "price": cur_price,
            "currency": "JPY" if market == "JP" else "USD",
            "data_status": "PREVIOUS_CLOSE" if cur_price else "NOT_CONFIGURED",
            "timestamp_iso": as_of_iso,
            "timestamp_formatted": f"筛选底账基准价 {cur_price}" if cur_price else "未进入 24 只高频行情列表",
            **fallback_spark,
        }
        # 时效标签按 config/quote_freshness_labels.json 生成；复制一份再加字段，不改动行情缓存里的原记录
        display_quote = {**display_quote, "company_name": company_name, "freshness": freshness_label(
            display_quote.get("data_status"), display_quote.get("timestamp_iso"), market, load_freshness_labels())}
        return self._envelope(
            {
                "ticker": clean_ticker,
                "market": market,
                "company_name": company_name,
                "identity_status": "UNKNOWN_TICKER" if unknown_ticker else "KNOWN",
                **({"entity_warning": unknown_ticker_warning} if unknown_ticker_warning else {}),
                "asset_category": asset_cat.value,
                "multi_asset_profile": multi_asset_profile,
                "scoring_disabled": True,
                "quote": display_quote,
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
                "valuation_source": valuation_source,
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
            if hasattr(self, "get_dashboard_summary"):
                try:
                    hs = (self.get_dashboard_summary().get("data") or {}).get("holistic_synthesis")
                    if isinstance(hs, dict) and hs.get("suggested_equity_exposure_pct") is not None:
                        exp_pct = float(hs["suggested_equity_exposure_pct"])
                        plan["holistic_regime_budget"] = {
                            "overall_stance": hs.get("overall_stance"),
                            "overall_stance_zh": hs.get("overall_stance_zh"),
                            "recommended_strategy_model": hs.get("recommended_strategy_model"),
                            "suggested_equity_exposure_pct": exp_pct,
                            "regime_equity_cap_amount": round(account_capital * (exp_pct / 100.0), 2),
                        }
                except Exception:
                    pass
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


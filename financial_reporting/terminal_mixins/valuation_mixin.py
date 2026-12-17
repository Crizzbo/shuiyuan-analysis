# -*- coding: utf-8 -*-
"""公司估值计算与模型参数推演领域 Mixin."""
from __future__ import annotations

import json
import math
from typing import Any, Dict, Optional, Tuple

from financial_core.engines.company_facts_normalizer import build_normalized_company_facts
from financial_core.engines.filing_mapper import OfficialFilingMapper
from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway
from financial_core.engines.industry_taxonomy_bridge import IndustryTaxonomyBridge
from financial_core.engines.multi_asset_screening_engine import AssetClassClassifier
from financial_core.engines.prediction_ledger import PredictionLedger
from financial_core.engines.reit_and_relative_valuation import (
    analyze_roic_and_multiples,
    assemble_valuation_payload,
    build_equity_only_relative_fallback,
    build_relative_multiples_fallback,
    compute_reit_ffo_valuation,
)
from financial_core.engines.base_rate_paths import nopat_conversion
from financial_core.engines.cost_of_debt import resolve_cost_of_debt
from financial_core.engines.debt_strain import assess_debt_strain
from financial_core.engines.data_hygiene import data_hygiene_flag
from financial_core.engines.valuation_params import is_official_filing, load_valuation_params
from financial_core.engines.valuation_profile import resolve_valuation_profile
from financial_core.engines.valuation_corridor_builder import (
    add_back_growth_capex,
    build_growth_and_discount_scenarios,
    calibrate_owner_fcf,
    compute_profitability_ratios,
    execute_corridor_valuation,
)
from finance_tools.governance_and_pipeline.company_names import company_identity, display_name
from finance_tools.governance_and_pipeline.financial_analysis_gateway import FinancialAnalysisGateway
from finance_tools.governance_and_pipeline.service import calculate
from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway, load_sec_history_and_quarter
from financial_reporting.market_calibration import (
    fear_index_reading,
    resolve_cost_of_capital_choice,
    usd_market_cap_for_size_tier,
)

from ._common import (
    _safe_read_json,
    _utc_now_iso,
    detect_sec_adr_share_mismatch,
    resolve_empirical_risk_profile,
    resolve_verified_archive_quote_fallback,
)





# classify_us_ticker 的非普通股类别
_NON_COMMON_KIND_ZH = {"preferred": "优先股", "warrant": "权证", "unit": "单位（股票加权证）", "right": "认购权"}

class TerminalValuationMixin:
    """公司估值计算与模型参数推演领域 Mixin."""
    def get_finance_companies(self) -> Dict[str, Any]:
        """获取支持全自动带入财报底账与行情进行金融估值的标的列表."""
        # 核心标的：代码、市场、币种、缺实测风险系数时的人工参考值。名称查名称表，行业取行业归类
        core_universe = [
            ("NVDA", "US", "USD", 1.45),
            ("AAPL", "US", "USD", 1.15),
            ("MSFT", "US", "USD", 1.20),
            ("AMD", "US", "USD", 1.50),
            ("AVGO", "US", "USD", 1.30),
            ("GOOGL", "US", "USD", 1.18),
            ("META", "US", "USD", 1.25),
            ("PLTR", "US", "USD", 1.60),
            ("TSM", "US", "USD", 1.25),
            ("8035", "JP", "JPY", 1.35),
            ("6857", "JP", "JPY", 1.40),
            ("9984", "JP", "JPY", 1.30),
        ]
        industry_gw = FinancialAnalysisGateway.get_instance()
        quotes_map, as_of_iso = self._read_latest_raw_quotes()
        sec_prog = _safe_read_json(self.data_dir / "pipeline_state" / "sec_collection_progress.json", {})
        sec_records = sec_prog.get("records", {}) if isinstance(sec_prog, dict) else {}
        dossiers_idx = UnifiedDataCollectionGateway.load_all_verified_dossiers_indexed()

        items = []
        seen_tickers = set()
        for ticker, market, currency, beta in core_universe:
            seen_tickers.add(ticker)
            sector_zh = industry_gw.analyze_industry(ticker).industry_name_zh
            q = quotes_map.get(ticker) or {}
            sec_rec = sec_records.get(ticker)
            dossier = dossiers_idx.get(ticker) or UnifiedDataCollectionGateway.load_verified_batch_dossier(ticker)
            raw_t = (dossier or {}).get("raw_financials_table") or {}
            has_filing = bool(sec_rec is not None or raw_t)
            emp = resolve_empirical_risk_profile(self, ticker, market)
            eff_beta = float(emp["empirical_beta"]) if emp.get("empirical_beta") is not None else beta
            price = q.get("price")
            is_valid = bool(q.get("is_valid"))
            items.append({
                "ticker": ticker,
                "company_name": display_name(ticker, market),
                "market": market,
                "currency": currency,
                "sector_zh": sector_zh,
                "beta": eff_beta,
                "beta_basis": emp.get("beta_basis", "CURATED_HEURISTIC"),
                "price": price if is_valid else None,
                "formatted_price": q.get("formatted_price") or (f"{currency} {price}" if price else "—"),
                "has_quote": is_valid,
                "has_filing": has_filing,
                "fiscal_year": (sec_rec or {}).get("fiscal_year") or (dossier or {}).get("overview", {}).get("fiscal_period") or None,
                "is_balanced": (sec_rec or {}).get("is_balanced") if sec_rec else raw_t.get("balance_sheet_balanced"),
                "data_status": q.get("data_status", "PREVIOUS_CLOSE" if is_valid else "ARCHIVED_BASELINE"),
                "is_core": True,
            })

        extra_tickers = sorted((set(sec_records.keys()) | set(dossiers_idx.keys())) - seen_tickers)
        for tk in extra_tickers:
            sec_rec = sec_records.get(tk)
            dossier = dossiers_idx.get(tk)
            ov = (dossier or {}).get("overview") or {}
            raw_t = (dossier or {}).get("raw_financials_table") or {}
            market = "JP" if QuoteFreshnessGateway.market_of_ticker(tk) == "JP" else str(ov.get("market") or "US")
            currency = "JPY" if market == "JP" else "USD"
            q = quotes_map.get(tk) or {}
            price = q.get("price")
            is_valid = bool(q.get("is_valid"))
            comp_name = display_name(tk, market)
            sector_zh = str(ov.get("sector") or ov.get("industry") or ("东证核心标的" if market == "JP" else "SEC EDGAR 官方建档标的"))
            has_filing = bool(sec_rec is not None or raw_t)
            bal_flag = (sec_rec or {}).get("is_balanced")
            if bal_flag is None:
                bal_flag = raw_t.get("balance_sheet_balanced")  # 档案没写就是“未核验”，不默认通过
            items.append({
                "ticker": tk,
                "company_name": comp_name,
                "market": market,
                "currency": currency,
                "sector_zh": sector_zh,
                "beta": None,  # 列表不逐只回归；个股估值时按统一取值规则计算
                "beta_basis": "NOT_COMPUTED",
                "price": price if is_valid else None,
                "formatted_price": q.get("formatted_price") or (f"{currency} {price}" if price else "—"),
                "has_quote": is_valid,
                "has_filing": has_filing,
                "fiscal_year": (sec_rec or {}).get("fiscal_year") or ov.get("fiscal_period") or None,
                "is_balanced": bal_flag,
                "data_status": q.get("data_status", "PREVIOUS_CLOSE" if is_valid else "ARCHIVED_BASELINE"),
                "is_core": False,
            })

        return self._envelope(
            {
                "companies": items,
                "total_count": len(items),
                "core_count": len(core_universe),
                "sec_archived_count": len(sec_records),
            },
            as_of=as_of_iso,
            source="sec_collection_progress + verified_dossiers + google-finance/raw",
            status="AUTOMATED_VALUATION_UNIVERSE",
        )

    def get_finance_models(self, ticker: str = "NVDA") -> Dict[str, Any]:
        """获取系统内全量 25 个专业量化与金融估值模型计算结果 (支持针对标的真实动态核算)."""
        clean_ticker = (ticker or "NVDA").strip().upper()
        # 若未缓存、版本号过期或最新行情快照目录/价格已更新，调用 25 模型套件重新核算
        from financial_reporting.comprehensive_finance_suite import (
            SUITE_ENGINE_VERSION,
            quote_basis_fingerprint,
            run_all_25_financial_models,
            suite_cache_dir,
        )
        raw_dir = self.data_dir / "google-finance" / "raw"
        try:
            raw_mtime = raw_dir.stat().st_mtime if raw_dir.exists() else 0.0
        except OSError:
            raw_mtime = 0.0

        cache_dir = suite_cache_dir(self.data_dir)
        current_quote_basis = quote_basis_fingerprint(self._read_latest_raw_quotes()[0], clean_ticker)
        for cache_path, cache_src in (
            (cache_dir / f"finance_calc_{clean_ticker}.json", f"data/indicators/finance_calc_{clean_ticker}.json"),
            (cache_dir / "finance_calc_latest.json", "data/indicators/finance_calc_latest.json"),
        ):
            if not cache_path.is_file():
                continue
            try:
                if raw_mtime > cache_path.stat().st_mtime:
                    continue
                cached = _safe_read_json(cache_path, {})
                if (
                    cached.get("total_models") in (24, 25)
                    and cached.get("ticker") == clean_ticker
                    and cached.get("engine_version") == SUITE_ENGINE_VERSION
                    and cached.get("quote_basis") == current_quote_basis  # 报价时效状态未变（时间推移也会改变）
                ):
                    return self._envelope(
                        cached,
                        as_of=cached.get("as_of", _utc_now_iso()),
                        source=cache_src,
                        status=cached.get("suite_status", "CALCULATED_VERIFIED"),
                    )
            except Exception:
                continue

        suite_data = run_all_25_financial_models(ticker=clean_ticker, svc=self)
        return self._envelope(
            suite_data,
            as_of=suite_data.get("as_of", _utc_now_iso()),
            source="financial_reporting.comprehensive_finance_suite",
            status=suite_data.get("suite_status", "CALCULATED_VERIFIED"),
        )

    def _persistent_cash_conversion(
        self, ticker: str, market: str, start_conversion: Optional[float], revenue: Optional[float],
        reported_fcf: Optional[float], diagnostics: list,
    ) -> bool:
        """自由现金流长期稳定高于利润的公司（如订阅收入预收、收购摊销压低利润），转化率不按全市场规律回落。

        条件见参数 growth.persistent_conversion：当年转化率不低于 min_start_conversion，
        近 years 年年报自由现金流都为正，自由现金流率最低与最高之比不低于 min_margin_ratio，且当年落在这一区间附近。
        满足时返回 True，现金流随营收增长（同营业利润率过低时的做法）。
        """
        cfg = (load_valuation_params().get("growth") or {}).get("persistent_conversion") or {}
        if not cfg.get("enabled") or market != "US" or start_conversion is None:
            return False
        if start_conversion < float(cfg["min_start_conversion"]) or not revenue or revenue <= 0 or not reported_fcf or reported_fcf <= 0:
            return False
        years = int(cfg["years"])
        history, _ = load_sec_history_and_quarter(self.data_dir, ticker, max_years=years)
        rows = [r for r in history if isinstance(r.get("free_cash_flow"), (int, float)) and isinstance(r.get("revenue"), (int, float))]
        rows = rows[-years:]
        if len(rows) < years or any(float(r["free_cash_flow"]) <= 0 or float(r["revenue"]) <= 0 for r in rows):
            return False
        margins = [float(r["free_cash_flow"]) / float(r["revenue"]) for r in rows]
        lo, hi = min(margins), max(margins)
        if lo / hi < float(cfg["min_margin_ratio"]):
            return False
        cur = reported_fcf / revenue
        if not lo * 0.8 <= cur <= hi * 1.25:
            return False
        diagnostics.append(
            f"现金流长期高于利润：当年现金转化率 {start_conversion:.2f}，但近 {len(rows)} 年年报自由现金流率一直在 "
            f"{lo * 100:.0f}% 到 {hi * 100:.0f}% 之间，不是一次性的；转化率不按全市场规律回落，现金流随营收增长"
        )
        return True

    def _recurring_intangible_capex(self, ticker: str, market: str) -> bool:
        """近几年年报每年都有无形资产投入、最大不超过最小的若干倍（owner_fcf.deduct_recurring_intangible_capex）。

        经常性的软件开发、平台投入是维持业务的支出；一次性的频谱、牌照收购金额忽大忽小，不算。"""
        cfg = load_valuation_params()["owner_fcf"].get("deduct_recurring_intangible_capex") or {}
        if market != "US" or not cfg.get("enabled"):
            return False
        years = int(cfg.get("years", 3))
        history, _ = load_sec_history_and_quarter(self.data_dir, ticker, max_years=years)
        values = [r.get("intangible_capex") for r in history][-years:]
        if len(values) < years or any(not isinstance(v, (int, float)) or v <= 0 for v in values):
            return False
        return max(values) <= min(values) * float(cfg.get("max_to_min", 2.0))

    def _mid_cycle_cash_flow(
        self, ticker: str, market: str, industry_id: str, current_fcf: float, currency_symbol: str, diagnostics: list,
        *, is_cyclical: Optional[bool] = None, owner_adjustment: float = 0.0, current_weight: Optional[float] = None,
        fx_multiplier: float = 1.0,
    ) -> Optional[float]:
        """周期行业的周期中位现金流：近几年 SEC 年报自由现金流的平均。

        高于中位时作保守情景基数（只往下压）；cyclical.two_sided 开启时低谷也返回，作乐观情景基数。
        cyclical.same_basis_mid_cycle 开启时，历史平均加上本年对报表现金流所做的同一调整（owner_adjustment），
        与调整后的当前值同一口径。
        """
        cyc = load_valuation_params()["cyclical"]
        # 细分业务可另定中性情景里当前现金流的权重（如炼油偏向五年平均）
        w = cyc["current_weight_in_base"] if current_weight is None else current_weight
        if is_cyclical is None:
            is_cyclical = industry_id in cyc["industries"]
        if market != "US" or not is_cyclical or current_fcf <= 0:
            return None
        history, _ = load_sec_history_and_quarter(self.data_dir, ticker, max_years=cyc["mid_cycle_years"])
        flows = [float(r["free_cash_flow"]) for r in history if isinstance(r.get("free_cash_flow"), (int, float))]
        flows = flows[-cyc["mid_cycle_years"]:]
        # 境外公司年报按申报币种，当前现金流已换成显示币种；历史平均按同一汇率换算（data_hygiene.history_cash_flow_fx）
        if abs(fx_multiplier - 1.0) > 1e-9 and data_hygiene_flag("history_cash_flow_fx"):
            flows = [v * fx_multiplier for v in flows]
        if len(flows) < cyc["min_years"]:
            return None
        mid = sum(flows) / len(flows)
        if cyc.get("same_basis_mid_cycle"):
            mid += float(owner_adjustment or 0.0)
        if cyc.get("two_sided") and mid > current_fcf > 0:
            diagnostics.append(
                f"周期低谷：近 {len(flows)} 年年报自由现金流平均 {currency_symbol}{mid / 1e9:.2f}B"
                f"（与本年同一口径），高于当前 {currency_symbol}{current_fcf / 1e9:.2f}B；"
                f"保守情景按当前现金流，乐观情景按周期中位，中性按两者加权（当前占 {w * 100:.0f}%），"
                "不把低谷当成常态"
            )
            return round(mid, 2)
        if not 0 < mid < current_fcf:
            return None
        diagnostics.append(
            f"周期中位现金流：近 {len(flows)} 年年报自由现金流平均 {currency_symbol}{mid / 1e9:.2f}B"
            f"（当前 {currency_symbol}{current_fcf / 1e9:.2f}B），作为保守情景的现金流基数；"
            f"中性情景按两者加权（当前占 {w * 100:.0f}%），不押注行业景气一直停在高位"
        )
        return round(mid, 2)

    def auto_calculate_company_valuation(
        self,
        ticker: str,
        adjustments: Optional[Dict[str, Any]] = None,
        *,
        quotes_map: Optional[Dict[str, Any]] = None,
        as_of_iso: Optional[str] = None,
        skip_ledger_verify: bool = False,
    ) -> Tuple[int, Dict[str, Any]]:
        """全自动带入底层财报、最新行情与宏观基准，执行多阶段 DCF 走廊、WACC 与杜邦比率核算."""
        clean_ticker = ticker.strip().upper()
        if not clean_ticker:
            return self.error_envelope("MISSING_TICKER", "股票代码不能为空", status_code=400)

        adjustments = adjustments or {}

        def _parse_adj_float(key: str) -> Optional[float]:
            raw_v = adjustments.get(key)
            if raw_v is None or raw_v == "":
                return None
            if isinstance(raw_v, bool):
                raise ValueError(f"调整参数 {key} 必须为数值")
            try:
                num = float(raw_v)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"调整参数 {key} 非法: {raw_v}") from exc
            if not math.isfinite(num):
                raise ValueError(f"调整参数 {key} 不可为 NaN/Inf")
            return num

        try:
            adj_beta = _parse_adj_float("beta")
            adj_tax_rate = _parse_adj_float("tax_rate")
            adj_cost_of_debt = _parse_adj_float("cost_of_debt")
            adj_discount_rate = _parse_adj_float("discount_rate")
            adj_terminal_growth = _parse_adj_float("terminal_growth")
            adj_cash_flow = _parse_adj_float("cash_flow")
            adj_rf = _parse_adj_float("risk_free_rate")
            # 手填贝塔须为正数（负贝塔会让股权成本低于无风险利率）
            if adj_beta is not None and not 0.0 < adj_beta <= 5.0:
                raise ValueError(f"贝塔须在 0 到 5 之间（填的是 {adj_beta:g}）")
        except ValueError as exc:
            return self.error_envelope("INVALID_VALUATION_ADJUSTMENT", str(exc), 400)

        # 读取最新有效行情报价（严格拦截 stale_blocked，仅回退至已核验日线收盘归档）
        if quotes_map is None:
            quotes_map, as_of_iso = self._read_latest_raw_quotes()
        else:
            as_of_iso = as_of_iso or _utc_now_iso()
        quote_info = quotes_map.get(clean_ticker) or {}
        market = quote_info.get("market") or QuoteFreshnessGateway.market_of_ticker(clean_ticker)
        currency = "JPY" if market == "JP" else "USD"
        cur_price = float(quote_info["price"]) if quote_info.get("is_valid") and quote_info.get("price") else None

        if (cur_price is None or cur_price <= 0) and bool(quotes_map):
            arch_quote = resolve_verified_archive_quote_fallback(self, clean_ticker, market, currency, quotes_map)
            if arch_quote:
                cur_price = float(arch_quote["price"])
                quote_info = {**quote_info, **arch_quote}

        # 2. 从官方财报底账提取三表事实（非企业实体拦截）
        dossier = UnifiedDataCollectionGateway.load_verified_batch_dossier(clean_ticker)
        # 估值优先用最近四个季度（有可用季报时），否则用最近年报；口径写入估值结果
        ttm_table = (dossier or {}).get("trailing_twelve_months_table")
        raw_table = ttm_table or (dossier or {}).get("raw_financials_table") or {}
        basis = {
            "financial_basis": "TTM" if ttm_table else "ANNUAL",
            "financial_basis_label": f"最近四个季度（截至 {ttm_table['period']}）" if ttm_table else "最近财年",
            "annual_period": (ttm_table or {}).get("annual_period"),
            "financial_basis_note": (dossier or {}).get("financial_basis_note"),
        }
        # 显示名统一查名称表（表外用官方登记名）；是否非企业实体按官方登记名判断，没有时用显示名
        identity = company_identity(clean_ticker, market)
        company_name = identity["display_name"]
        if AssetClassClassifier.is_non_corporate_instrument(clean_ticker, identity["official_name"] or company_name):
            return self.error_envelope(
                "VALUATION_NOT_APPLICABLE_NON_CORPORATE",
                f"标的 [{clean_ticker}] 为指数/ETF/贵金属信托等非企业经营实体，不适用单体公司现金流折现 (DCF) 模型。",
                422,
            )

        # 优先股、权证、单位、认购权与普通股共用一家公司的财报，按普通股算出来的每股价值对它们没有意义
        if market == "US" and (load_valuation_params().get("listing") or {}).get("block_non_common_securities"):
            from financial_core.engines.universe_filter_engine import classify_us_ticker
            from ._common import sec_primary_listing

            sec_kind = classify_us_ticker(clean_ticker, identity["official_name"] or "")
            if sec_kind in _NON_COMMON_KIND_ZH:
                primary = sec_primary_listing(self.data_dir).get(clean_ticker)
                pointer = f"，公司估值请看普通股 {primary}" if primary and primary != clean_ticker else ""
                return self.error_envelope(
                    "VALUATION_NOT_APPLICABLE_NON_COMMON",
                    f"{clean_ticker} 是{_NON_COMMON_KIND_ZH[sec_kind]}，不是普通股，不按公司现金流估每股价值{pointer}。",
                    422,
                )

        if cur_price is None or cur_price <= 0:
            return self.error_envelope("VALUATION_INPUT_BLOCKED", "等待通过时效核验的行情，暂缓自动估值", 422)

        resolved_ind = IndustryTaxonomyBridge().resolve_industry_from_ticker_or_sector(clean_ticker, "")
        # 估值处理按细分业务（valuation_params.model_routing）：炼油按周期、保险经纪按现金流、托管银行与券商按净资产回报等
        val_profile = resolve_valuation_profile(clean_ticker, resolved_ind.industry_id)
        is_financial_ind = val_profile["financial_balance_sheet"]
        is_cyclical_val = val_profile["cyclical"]

        nf = build_normalized_company_facts(
            ticker=clean_ticker,
            market=market,
            display_currency=currency,
            raw_table=raw_table,
            dossier=dossier,
            cur_price=cur_price,
            quotes_map=quotes_map,
            data_dir=self.data_dir,
            is_financial_industry=is_financial_ind,
        )
        if nf.adr_currency_blocked:
            return self.error_envelope(
                "VALUATION_CURRENCY_MISMATCH",
                f"{clean_ticker} 的财报以 {nf.adr_currency_blocked} 计价，股价以 {currency} 计价；"
                f"还没有可用的汇率或换股比例登记，暂不估值，也不把 {nf.adr_currency_blocked} 金额当 {currency} 显示。",
                422,
            )
        if nf.adr_ratio_unregistered:
            return self.error_envelope(
                "VALUATION_ADR_RATIO_UNREGISTERED",
                f"{clean_ticker} 是在美上市的境外公司，一份美国上市证券对应几股普通股还没核实登记；"
                "按 1 份 = 1 股算可能差几倍，暂不估值。",
                422,
            )

        adr_fx_diag = nf.adr_fx_diag
        jp_enrich_diag = nf.jp_enrich_diag
        jp_split_diag = nf.jp_split_diag
        debt_unverified_equity_only = nf.debt_unverified_equity_only
        raw_table = nf.normalized_table

        capex_proxy_val: Optional[float] = None
        proxy_ratio = 1.0
        try:
            filing = UnifiedDataCollectionGateway.ingest_company_financials(clean_ticker, market, nf.normalized_table)
            assets, liabilities, equity = (filing[key] for key in (
                "total_assets", "total_liabilities", "stockholders_equity"))
            rev, op_inc, net_inc, gross_prof, cash, debt, fcf = (filing[key] for key in (
                "revenue", "operating_income", "net_income", "gross_profit",
                "cash_and_equivalents", "total_debt", "free_cash_flow"))
            if fcf is None and filing["operating_cash_flow"] is not None and filing["capex"] is not None:
                fcf = filing["operating_cash_flow"] - abs(filing["capex"])
            # 最近四季营业利润被一次性费用（收购在研项目、无形资产减值）压到年报一半以下时，盈利锚改用年报全年数
            ttm_anchor_diag = None
            ttm_fb = load_valuation_params()["financial_basis"].get("ttm_earnings_anchor_fallback") or {}
            annual_tbl = (dossier or {}).get("raw_financials_table") or {}
            annual_op = annual_tbl.get("operating_income")
            if (ttm_table and ttm_fb.get("enabled", True) and op_inc is not None and annual_op
                    and annual_op > 0 and op_inc < float(ttm_fb.get("max_ratio", 0.7)) * annual_op):
                fx_mult = float(nf.fx_multiplier or 1.0)
                ttm_op_shown = op_inc
                op_inc = float(annual_op) * fx_mult
                if annual_tbl.get("net_income") is not None:
                    net_inc = float(annual_tbl["net_income"]) * fx_mult
                ttm_anchor_diag = (
                    f"最近四个季度营业利润 {ttm_op_shown / 1e8:,.1f} 亿只有上一财年（{annual_tbl.get('period')}）"
                    f"{op_inc / 1e8:,.1f} 亿的 {ttm_op_shown / op_inc:.0%}，多半是收购在研项目或减值等一次性费用；"
                    "利润率、税后经营利润与再投资按上一财年全年数计，现金流仍按最近四个季度")
            # 银行、保险按剩余收益估值，不用自由现金流；年报多不单列资本开支，按经营现金流列示，仅作参考
            financial_cash_flow_note = None
            if fcf is None and is_financial_ind and filing["operating_cash_flow"] is not None:
                fcf = filing["operating_cash_flow"]
                financial_cash_flow_note = "年报未单列资本开支，现金流一栏按经营现金流列示；银行与保险按剩余收益估值，不用这个数"
            # 权益型房地产信托按运营现金流（FFO）估值，不用自由现金流；资本开支用自定义科目时不因此停估
            reit_params = load_valuation_params().get("reit", {})
            if (fcf is None and resolved_ind.industry_id == "equity_reit" and reit_params.get("allow_missing_capex")
                    and not adjustments.get("force_dcf") and filing["operating_cash_flow"] is not None):
                fcf = filing["operating_cash_flow"]
                financial_cash_flow_note = "年报资本开支用公司自定义科目，现金流一栏按经营现金流列示；房地产信托按运营现金流（FFO）估值，不用这个数"
            # 资本开支用自定义科目、年报和摘录都取不到时：按折旧 × 行业资本开支/折旧比估计（financial_basis.capex_from_depreciation_proxy）
            proxy_cfg = load_valuation_params()["financial_basis"].get("capex_from_depreciation_proxy") or {}
            if (fcf is None and filing["capex"] is None and proxy_cfg.get("enabled") and not is_financial_ind
                    and resolved_ind.industry_id != "equity_reit" and filing["operating_cash_flow"] is not None
                    and (nf.depreciation or 0.0) > 0):
                proxy_ratio = float((proxy_cfg.get("by_industry") or {}).get(
                    resolved_ind.industry_id, proxy_cfg.get("default_ratio", 1.0)))
                capex_proxy_val = float(nf.depreciation) * proxy_ratio
                fcf = filing["operating_cash_flow"] - capex_proxy_val
            shares = nf.diluted_shares
            if any(value is None for value in (op_inc, net_inc, cash, fcf, shares)) or shares <= 0:
                raise ValueError("等待补全现金流、资本结构或股本")
            if debt is None and not debt_unverified_equity_only and not is_financial_ind:
                raise ValueError("等待补全资本结构或有息债务")
            source_filing = filing.get("source_filing") or nf.source_filing
            period_end = nf.period_end
            if not source_filing or not period_end:
                raise ValueError("缺少财报原档引用或财报期")
            if not skip_ledger_verify:
                ledger_valid, ledger_error = PredictionLedger(
                    db_path=self.data_dir / "ledger" / "predictions_ledger.sqlite3").verify_integrity()
                if not ledger_valid:
                    raise ValueError(f"预测账本验签失败：{ledger_error}")
        except (ValueError, TypeError, KeyError) as exc:
            return self.error_envelope("VALUATION_INPUT_BLOCKED", f"暂缓自动估值：{exc}", 422)

        adr_share_issue = detect_sec_adr_share_mismatch(
            source_filing, cur_price * shares, cash, rev, fcf,
            is_financial=is_financial_ind and bool(
                (load_valuation_params().get("adr") or {}).get("share_check_financials_revenue_only", False)),
        )
        if adr_share_issue:
            return self.error_envelope(
                "VALUATION_ADR_SHARE_MISMATCH",
                f"标的 [{clean_ticker}] 为跨境 {source_filing} 申报主体，{adr_share_issue}，存在美股 ADR/ADS 换股比错配（如 10:1/20:1），已拦截以防百倍估值失真。",
                422,
            )

        is_low_pe_split_drift = (
            net_inc > 50_000_000
            and not adjustments
            and (
                cur_price * shares < net_inc * 0.65
                or (equity > 0 and (net_inc / equity) > 0.08 and cur_price * shares < net_inc * 3.5)
            )
        )
        if is_low_pe_split_drift:
            return self.error_envelope(
                "VALUATION_INPUT_BLOCKED",
                "暂缓自动估值：最新股本与总市值数量级严重失真（隐含市盈率畸低，疑似拆股或历史股数未更新），已拦截以防误判",
                422,
            )

        is_balanced = True  # 不平的三表已在上面 ingest_company_financials 的刚性平账自检处被拦截
        balance_diff = round(assets - liabilities - equity, 2)
        sti = nf.short_term_investments  # 可随时变现的短期投资，与现金一起抵减有息负债（金融业为 None）
        net_debt: Optional[float] = (debt - cash - (sti or 0.0)) if debt is not None else None

        custom_rf = adj_rf
        risk_free_rate: Optional[float] = None
        rate_as_of = ""
        rate_source_label = ""

        if custom_rf is not None and str(custom_rf).strip() != "":
            rf_val = float(custom_rf)
            if rf_val > 0.25:
                rf_val = rf_val / 100.0
            if not (0.0 < rf_val < 0.25):
                return self.error_envelope("VALUATION_INPUT_BLOCKED", "自定义无风险利率须位于 (0%, 25%) 之间", 422)
            risk_free_rate = round(rf_val, 5)
            rate_as_of = as_of_iso[:10]
            rate_source_label = f"{risk_free_rate:.2%}（用户交互参数试算）"
        else:
            risk_free_rate, rate_as_of, rate_source_label = self._resolve_risk_free_baseline(
                market, quotes_map=quotes_map, as_of_iso=as_of_iso,
            )

        if risk_free_rate is None:
            return self.error_envelope(
                "VALUATION_INPUT_BLOCKED",
                f"等待与标的币种 ({currency}) 匹配的无风险利率官方归档；三表与现价已完备，可在下方输入参考无风险利率立即试算",
                422,
            )

        coc = load_valuation_params()["cost_of_capital"]  # 资本成本假设（config/valuation_params.json）
        raw_vix = fear_index_reading(quotes_map)
        currency_symbol = "$" if currency == "USD" else "¥"
        small_cap_add = 0.0
        valuation_diagnostics = []
        if financial_cash_flow_note:
            valuation_diagnostics.append(financial_cash_flow_note)
        if basis["financial_basis_note"]:
            valuation_diagnostics.append(basis["financial_basis_note"])
        if adr_fx_diag:
            valuation_diagnostics.append(adr_fx_diag)
        if jp_enrich_diag:
            valuation_diagnostics.append(jp_enrich_diag)
        if jp_split_diag:
            valuation_diagnostics.append(jp_split_diag)
        if ttm_anchor_diag:
            valuation_diagnostics.append(ttm_anchor_diag)
        # 口径整理的其余说明（金融子公司借款、其他股份类别等）此前没有显示
        for note in nf.diagnostics:
            if note and note not in valuation_diagnostics and note not in (adr_fx_diag, jp_enrich_diag, jp_split_diag):
                valuation_diagnostics.append(note)
        pre_mcap_usd, fx_notice = usd_market_cap_for_size_tier(cur_price * shares, market, quotes_map)
        if pre_mcap_usd > 0 and adj_discount_rate is None:
            if fx_notice:
                valuation_diagnostics.append(fx_notice)
            for tier in coc["small_cap_premium"]:  # 由小到大，命中第一档即止
                if pre_mcap_usd < tier["market_cap_usd_below"]:
                    small_cap_add = tier["add"]
                    if tier["notice"]:
                        valuation_diagnostics.append(
                            f"小盘流动性溢价：美元折算市值低于 ${tier['market_cap_usd_below'] / 1e9:.0f}B，"
                            f"股权风险溢价额外上调 +{tier['add'] * 100:.1f}%"
                        )
                    break
        raw_eff_tax = nf.effective_tax_rate
        if adj_tax_rate is not None:
            tax_rate = adj_tax_rate
            tax_basis = "USER_CUSTOM"
        elif raw_eff_tax is not None:
            tax_lo, tax_hi = coc["effective_tax_rate_bounds"]
            tax_rate = round(max(tax_lo, min(tax_hi, raw_eff_tax)), 4)
            tax_basis = "XBRL_EFFECTIVE"
        else:
            tax_rate = coc["statutory_tax_rate"][market]
            tax_basis = "STATUTORY_FALLBACK"
        # 贝塔（向行业收缩，并按本公司负债换算杠杆）与双轨风险溢价：与模型套件共用同一取值规则
        choice = resolve_cost_of_capital_choice(
            self, ticker=clean_ticker, market=market, industry_id=resolved_ind.industry_id, quote=quote_info,
            raw_vix=raw_vix, small_cap_add=small_cap_add, adj_beta=adj_beta,
            debt_to_equity=max(0.0, debt or 0.0) / (cur_price * shares) if cur_price * shares > 0 else None,
            tax_rate=tax_rate,
        )
        valuation_diagnostics.extend(choice.notices)
        beta, beta_basis, beta_basis_zh = choice.beta, choice.beta_basis, choice.beta_basis_zh
        base_erp, long_run_erp_total, calibration = choice.base_erp, choice.long_run_erp, choice.calibration
        emp_risk = resolve_empirical_risk_profile(self, clean_ticker, market)
        market_equity = cur_price * shares
        market_debt = max(0.0, debt or 0.0)

        raw_depreciation = nf.depreciation
        raw_capex_val = nf.capex if capex_proxy_val is None else capex_proxy_val
        if capex_proxy_val is not None:
            valuation_diagnostics.append(
                f"年报资本开支用公司自定义科目，数据里取不到；按折旧 {currency_symbol}{raw_depreciation / 1e9:,.2f}B × "
                f"行业资本开支/折旧比 {proxy_ratio:.2f} 估为 {currency_symbol}{capex_proxy_val / 1e9:,.2f}B，自由现金流按此估计")
        reported_fcf = fcf
        # 扩张期资本开支只按折旧扣维持性开支；加回后现金转化率路径不高于当年值（见 maintenance_capex.cap_conversion_at_start_after_add_back）
        # 按折旧估出的资本开支本来就是行业常态水平，不再加回
        growth_capex = None
        if adj_cash_flow is None and capex_proxy_val is None:
            fcf, growth_capex = add_back_growth_capex(
                fcf=fcf, capex=raw_capex_val, depreciation=raw_depreciation, operating_income=op_inc, net_income=net_inc,
                industry_id=resolved_ind.industry_id, currency_symbol=currency_symbol, diagnostics=valuation_diagnostics,
                is_cyclical=is_cyclical_val,
            )
        # 当年现金转化率按自由现金流计算，再作用于下方校准后的股东自由现金流。
        # 历史规律表按未调整的报表现金流统计，转化率回升里本来就含资本开支回落；已按折旧加回扩张开支时再回升一次会重复计入
        start_conversion = None if adj_cash_flow is not None else nopat_conversion(fcf, op_inc, rev)
        cap_conversion_at_start = bool(
            growth_capex is not None and load_valuation_params()["maintenance_capex"]["cap_conversion_at_start_after_add_back"]
        )
        fcf, intangible_capex_adjusted, sbc_adjusted = calibrate_owner_fcf(
            fcf=fcf,
            net_inc=net_inc,
            adj_cash_flow=adj_cash_flow,
            depreciation=raw_depreciation,
            capex=raw_capex_val,
            intangible_capex=nf.intangible_capex,
            sbc=nf.stock_based_compensation,
            intangible_recurring=self._recurring_intangible_capex(clean_ticker, market),
            currency_symbol=currency_symbol,
            diagnostics=valuation_diagnostics,
        )
        # 转化率起点与路径作用的现金流同一口径（growth.conversion_start_after_owner_adjustments）：
        # 报表现金流远超利润时，校准里已压过一次，起点仍按调整前计会让转化率路径再压一次
        if adj_cash_flow is None and load_valuation_params()["growth"].get("conversion_start_after_owner_adjustments"):
            start_conversion = nopat_conversion(fcf, op_inc, rev)
        if adj_cash_flow is None and self._persistent_cash_conversion(
            clean_ticker, market, start_conversion, rev, reported_fcf, valuation_diagnostics,
        ):
            start_conversion = None
            cap_conversion_at_start = False


        raw_int_exp = nf.interest_expense
        # 债务成本随杠杆抬高：报表利息率与“按利息覆盖倍数查得的信用利差”取较高者（financial_core/engines/cost_of_debt.py）
        kd_res = resolve_cost_of_debt(
            risk_free_rate=risk_free_rate, market=market, industry_id=resolved_ind.industry_id,
            interest_expense=raw_int_exp, debt=debt, operating_income=op_inc, user_rate=adj_cost_of_debt,
        )
        cost_of_debt = kd_res.rate
        kd_basis = kd_res.basis
        if kd_basis == "COVERAGE_SYNTHETIC":
            valuation_diagnostics.append(
                f"债务成本按偿债能力：营业利润是利息的 {kd_res.interest_coverage:.1f} 倍，同等偿债能力的公司借钱约需比国债利率高 "
                f"{kd_res.coverage_spread * 100:.2f} 个百分点，税前债务成本按 {cost_of_debt * 100:.2f}% 计（高于报表利息率 {raw_int_exp / debt * 100:.2f}%）"
            )

        def _wacc(beta_value: float, premium: float) -> Dict[str, Any]:
            return calculate("wacc", {
                "market_equity": market_equity,
                "market_debt": market_debt,
                "risk_free_rate": risk_free_rate,
                "beta": beta_value,
                "market_return": round(risk_free_rate + premium, 5),
                "cost_of_debt": cost_of_debt,
                "tax_rate": tax_rate,
            })

        mature_beta = choice.mature_beta if choice.mature_beta is not None else coc["mature_beta"]
        try:
            wacc_calc = _wacc(beta, base_erp)  # 中性：本股贝塔 × 市场隐含风险溢价
            long_run_calc = _wacc(beta, long_run_erp_total)  # 市场估值回落参考价用
            long_run_wacc = float(long_run_calc["result"]["value"])
            base_terminal_wacc = float(_wacc(mature_beta, base_erp)["result"]["value"])
            long_run_terminal_wacc = float(_wacc(mature_beta, long_run_erp_total)["result"]["value"])
        except (ValueError, TypeError, ArithmeticError) as exc:
            return self.error_envelope("WACC_CALCULATION_FAILED", f"资本成本计算失败：{exc}", 422)

        raw_rev_cagr = nf.revenue_cagr_3y
        mid_cycle_cash_flow = self._mid_cycle_cash_flow(
            clean_ticker, market, resolved_ind.industry_id, fcf, currency_symbol, valuation_diagnostics,
            is_cyclical=is_cyclical_val, owner_adjustment=fcf - reported_fcf,
            current_weight=val_profile["current_weight_in_base"], fx_multiplier=float(nf.fx_multiplier or 1.0),
        ) if adj_cash_flow is None else None
        try:
            scenario_params = build_growth_and_discount_scenarios(
                clean_ticker=clean_ticker,
                market=market,
                industry_id=resolved_ind.industry_id,
                rev=rev,
                op_inc=op_inc,
                net_debt=net_debt,
                market_equity=market_equity,
                risk_free_rate=risk_free_rate,
                base_wacc=float(wacc_calc["result"]["value"]),
                long_run_wacc=long_run_wacc,
                base_terminal_wacc=base_terminal_wacc,
                long_run_terminal_wacc=long_run_terminal_wacc,
                raw_growth=adjustments.get("growth_rates"),
                raw_rev_cagr=raw_rev_cagr,
                raw_fcf_cagr=nf.fcf_cagr_3y,
                adj_discount_rate=adj_discount_rate,
                adj_terminal_growth=adj_terminal_growth,
                diagnostics=valuation_diagnostics,
                start_conversion=start_conversion,
                mid_cycle_cash_flow=mid_cycle_cash_flow,
                cap_conversion_at_start=cap_conversion_at_start,
                is_cyclical=is_cyclical_val,
                terminal_growth_cap=val_profile["terminal_growth"],
                current_weight_in_base=val_profile["current_weight_in_base"],
                book_value_model=bool(val_profile["residual_income"]) and not adjustments.get("force_dcf"),
            )
        except (TypeError, ValueError) as exc:
            return self.error_envelope("INVALID_VALUATION_ADJUSTMENT", f"调整参数 growth_rates 非法: {exc}", 400)

        growth_basis = scenario_params["growth_basis"]
        base_discount_rate = scenario_params["base_discount_rate"]
        raw_sbc = nf.stock_based_compensation

        ratios_dict = compute_profitability_ratios(
            calculate,
            rev=rev,
            gross_prof=gross_prof,
            op_inc=op_inc,
            net_inc=net_inc,
            assets=assets,
            equity=equity,
            fcf=fcf,
        )

        wacc_val_dec = float(wacc_calc["result"]["value"])
        ke_val_dec = float(wacc_calc["result"]["cost_of_equity"])
        multiples_dict = analyze_roic_and_multiples(
            op_inc=op_inc,
            tax_rate=tax_rate,
            equity=equity,
            net_debt=net_debt if debt is not None else None,
            assets=assets,
            rev=rev,
            fcf=fcf,
            market_equity=market_equity,
            wacc_value=wacc_val_dec,
            intangible_capex_adjusted=intangible_capex_adjusted,
            sbc_adjusted=sbc_adjusted,
            raw_sbc=raw_sbc,
        )
        if multiples_dict.get("roic_distorted_by_buyback") and multiples_dict.get("nopat_to_assets_pct") is not None:
            valuation_diagnostics.append(
                f"大额回购净资产缩水校准：账面投入资本 ROIC ({multiples_dict.get('roic_pct')}%) 易受库藏股分母效应放大，"
                f"建议对照总资产回报锚 NOPAT/总资产 ({multiples_dict['nopat_to_assets_pct']}%)"
            )

        debt_fmt = (
            (f"{currency_symbol}{debt / 1e9:.2f} B" if debt >= 1e9 else f"{currency_symbol}{debt / 1e6:.2f} M")
            if debt is not None
            else "未拆有息负债"
        )
        net_cash_label = (
            "摘要未单独列示有息负债 (已防误设零负债)"
            if net_debt is None
            else ("净现金结构 (现金 > 债务)" if net_debt < 0 else "净负债结构")
        )
        base_underlying_facts: Dict[str, Any] = {
            "source_filing": source_filing,
            # 三表来源：官方底账加载器写入的标记；人工整理档案或来源不明一律标 UNVERIFIED
            "filing_provenance": raw_table.get("provenance") or "UNVERIFIED",
            "filing_verified": is_official_filing(raw_table.get("provenance")),
            "period_end": period_end,
            **basis,
            # 扩张期资本开支加回金额（None 表示未触发）；报表自由现金流为资本开支全额扣除后的数
            "growth_capex_added_back": growth_capex,
            "capex_to_depreciation": round(abs(raw_capex_val) / raw_depreciation, 2) if growth_capex else None,
            "reported_free_cash_flow": reported_fcf,
            "revenue_cagr_3y": raw_rev_cagr,
            "free_cash_flow": fcf,
            "free_cash_flow_formatted": f"{currency_symbol}{fcf / 1e9:.2f} B" if abs(fcf) >= 1e9 else f"{currency_symbol}{fcf / 1e6:.2f} M",
            "diluted_shares": shares,
            "shares_formatted": f"{shares / 1e9:.2f} B 股" if shares >= 1e9 else f"{shares / 1e6:.2f} M 股",
            "cash": cash,
            "cash_formatted": f"{currency_symbol}{cash / 1e9:.2f} B" if cash >= 1e9 else f"{currency_symbol}{cash / 1e6:.2f} M",
            "short_term_investments": sti,
            "total_debt": debt,
            "debt_formatted": debt_fmt,
            "net_debt": net_debt,
            "net_cash_status": net_cash_label,
            "total_assets": assets,
            "total_liabilities": liabilities,
            "stockholders_equity": equity,
            "revenue": rev,
            "operating_income": op_inc,
            "net_income": net_inc,
            "is_balanced": is_balanced,
            "balance_sheet_diff": balance_diff,
            "balance_sheet_status": "资产负债表严格平账 (Assets = Liabilities + Equity)" if is_balanced else f"平账偏差 {balance_diff}",
            "risk_free_rate": risk_free_rate,
            "risk_free_rate_label": rate_source_label,
            "market_equity": market_equity,
            "market_debt": market_debt,
            # 偿债吃紧（None 表示不吃紧或缺数）：三种估值方式、列表页、公司页与日报共用这一份结论
            "debt_strain": assess_debt_strain(
                operating_income=op_inc, interest_expense=raw_int_exp, net_debt=net_debt, market_equity=market_equity,
                book_value_model=bool(val_profile["residual_income"]) and not adjustments.get("force_dcf"),
            ),
        }
        wacc_block = {
            "wacc_pct": round(wacc_val_dec * 100.0, 2),
            "cost_of_equity_pct": round(ke_val_dec * 100.0, 2),
            "after_tax_cost_of_debt_pct": round(float(wacc_calc["result"]["after_tax_cost_of_debt"]) * 100.0, 2),
            "equity_weight_pct": round(float(wacc_calc["result"]["equity_weight"]) * 100.0, 2),
            "debt_weight_pct": round(float(wacc_calc["result"]["debt_weight"]) * 100.0, 2),
            "beta": round(beta, 2),
            "beta_basis": beta_basis,
            "beta_basis_zh": beta_basis_zh,
            "realized_vol_60d_pct": emp_risk.get("realized_vol_60d_pct"),
            "tax_rate_pct": round(tax_rate * 100.0, 1),
            "tax_basis": tax_basis,
            "pretax_cost_of_debt_pct": round(cost_of_debt * 100.0, 2),
            "kd_basis": kd_basis,
            "interest_coverage": kd_res.interest_coverage,
            "growth_basis": growth_basis,
            "base_rates_version": scenario_params["base_rates_version"],
            "discount_rate_used_pct": round(base_discount_rate * 100.0, 2),
            "terminal_discount_rate_pct": round(scenario_params["base_terminal_discount_rate"] * 100.0, 2),
            "equity_risk_premium_pct": round(base_erp * 100.0, 2),
            "erp_basis": choice.erp_basis,
            "erp_basis_zh": choice.erp_basis_zh,
            "long_run_equity_risk_premium_pct": round(long_run_erp_total * 100.0, 2),
            "long_run_wacc_pct": round(long_run_wacc * 100.0, 2),
            "market_premium_over_long_run_pct": (calibration or {}).get("market_premium_over_long_run_pct"),
            "market_calibration_file": (calibration or {}).get("calibration_file"),
        }
        rf_src_note = "MOF JGB 10Y" if market == "JP" else "US Treasury DGS10 / ^TNX"

        use_reit_ffo = (
            resolved_ind.industry_id == "equity_reit"
            and not debt_unverified_equity_only
            and not adjustments.get("force_dcf")
        )
        reit_res = (
            compute_reit_ffo_valuation(
                net_income=net_inc,
                depreciation=raw_depreciation,
                operating_cash_flow=filing.get("operating_cash_flow"),
                shares=shares,
                cur_price=cur_price,
                risk_free_rate=risk_free_rate,
                net_debt=float(net_debt or 0.0),
                assets=assets,
                market_equity=market_equity,
                raw_rev_cagr=raw_rev_cagr,
                currency_symbol=currency_symbol,
                custom_discount_rate=adj_discount_rate,
                custom_terminal_growth=adj_terminal_growth,
                sale_gain=(nf.extra_fields.get("real_estate_sale_gain")
                           if reit_params.get("ffo_excludes_property_gains") else None),
                impairment=(nf.extra_fields.get("real_estate_impairment")
                            if reit_params.get("ffo_excludes_property_gains") else None),
                cost_of_equity=ke_val_dec if reit_params.get("multiple_from_cost_of_equity") else None,
                growth_cap=(float(load_valuation_params()["discount"]["terminal_growth"].get(market, 0.025))
                            if reit_params.get("multiple_from_cost_of_equity") else None),
                multiple_caps=((reit_params.get("market_multiple_caps") or {})
                               if (reit_params.get("market_multiple_caps") or {}).get("enabled") and market == "US"
                               and adj_discount_rate is None else None),
                preferred_dividends=(nf.extra_fields.get("preferred_dividends")
                                     if reit_params.get("ffo_deducts_preferred_dividends", True) else None),
            )
            if use_reit_ffo
            else None
        )

        use_residual_income = (
            not reit_res
            and val_profile["residual_income"]
            and not adjustments.get("force_dcf")
            and equity > 0
            and shares > 0
        )

        if reit_res is not None:
            valuation_diagnostics.append(reit_res["diagnostic"])
            multiples_dict["p_to_ffo"] = reit_res["p_to_ffo"]
            multiples_dict["implied_cap_rate_pct"] = reit_res["implied_cap_rate_pct"]
            base_underlying_facts.update({
                "ffo": reit_res["ffo"],
                "ffo_per_share": reit_res["ffo_per_share"],
                "p_to_ffo": reit_res["p_to_ffo"],
                "implied_cap_rate_pct": reit_res["implied_cap_rate_pct"],
            })
            wacc_block["growth_basis"] = f"REIT_FFO_{reit_res['ffo_basis']}"
            wacc_block["discount_rate_used_pct"] = round(reit_res["base_discount_rate"] * 100.0, 2)
            res_payload = assemble_valuation_payload(
                ticker=clean_ticker, company_name=company_name, market=market, currency=currency,
                currency_symbol=currency_symbol, valuation_mode="REIT_FFO",
                valuation_model="REIT_FFO_CAP_RATE",
                valuation_model_zh="REIT 权益运营现金流与资本化率模型 (P/FFO · Cap Rate)",
                industry_id=resolved_ind.industry_id, industry_name_zh=resolved_ind.industry_name_zh,
                cur_price=cur_price, quote_timestamp=quote_info.get("timestamp_iso", as_of_iso),
                underlying_facts=base_underlying_facts, valuation_corridor=reit_res["corridor"],
                capital_cost_wacc=wacc_block, profitability_ratios=ratios_dict,
                valuation_multiples=multiples_dict, valuation_diagnostics=valuation_diagnostics,
                method_version="reit_ffo_cap_rate_v1", input_sha256=None,
                implementation_path="financial_core/engines/reit_and_relative_valuation.py",
            )
            return 200, self._envelope(
                res_payload, as_of=as_of_iso,
                source=f"Official Filing + Google Finance Quotes + {rf_src_note} + REIT P/FFO Engine",
                status="AUTOMATED_VALUATION",
            )

        if not use_residual_income and (debt_unverified_equity_only or (fcf <= 0 and adj_cash_flow is None)):
            if debt_unverified_equity_only:
                rel_fallback = build_equity_only_relative_fallback(
                    market_equity=market_equity, net_inc=net_inc, equity=equity, rev=rev, fcf=fcf,
                    op_inc=op_inc, assets=assets, tax_rate=tax_rate, ratios=ratios_dict, currency_symbol=currency_symbol,
                )
                multiples_dict = rel_fallback["valuation_multiples"]
                base_underlying_facts["total_debt"] = None
                base_underlying_facts["debt_formatted"] = "未拆有息负债"
                base_underlying_facts["net_debt"] = None
                base_underlying_facts["net_cash_status"] = "摘要未单独列示有息负债 (已防误设零负债)"
            else:
                rel_fallback = build_relative_multiples_fallback(
                    fcf=fcf, multiples=multiples_dict, ratios=ratios_dict, currency_symbol=currency_symbol,
                )
            valuation_diagnostics.append(rel_fallback["relative_valuation_note"])
            res_payload = assemble_valuation_payload(
                ticker=clean_ticker, company_name=company_name, market=market, currency=currency,
                currency_symbol=currency_symbol, valuation_mode=rel_fallback["valuation_mode"],
                valuation_model=rel_fallback["valuation_model"], valuation_model_zh=rel_fallback["valuation_model_zh"],
                industry_id=resolved_ind.industry_id, industry_name_zh=resolved_ind.industry_name_zh,
                cur_price=cur_price, quote_timestamp=quote_info.get("timestamp_iso", as_of_iso),
                underlying_facts=base_underlying_facts, valuation_corridor=None,
                capital_cost_wacc=wacc_block, profitability_ratios=ratios_dict,
                valuation_multiples=multiples_dict, valuation_diagnostics=valuation_diagnostics,
                method_version="relative_multiples_v1", input_sha256=None,
                implementation_path="financial_core/engines/reit_and_relative_valuation.py",
                relative_valuation_note=rel_fallback["relative_valuation_note"],
            )
            return 200, self._envelope(
                res_payload, as_of=as_of_iso,
                source=f"Official Filing + Google Finance Quotes + {rf_src_note} + Relative Multiples Engine",
                status="AUTOMATED_VALUATION",
            )

        valuation_mode = "RESIDUAL_INCOME" if use_residual_income else "DCF"
        valuation_model = "RESIDUAL_INCOME_PB_ROE" if use_residual_income else "MULTISTAGE_FCFF_DCF"
        valuation_model_zh = (
            "剩余收益超额回报模型 (Residual Income / P/B-ROE · 适用银行、保险、托管与券商、受监管公用事业)"
            if use_residual_income
            else "多阶段企业自由现金流折现模型 (Multistage FCFF DCF)"
        )

        # 企业自由现金流口径：年报的“经营现金流 − 资本开支”已经扣过利息，折现后再减净负债会把债务算两遍。
        # 加回税后利息，还原成付息前的现金流；用户自填现金流时按所填数字，不再调整
        after_tax_interest = 0.0
        if (not use_residual_income and adj_cash_flow is None and raw_int_exp is not None and raw_int_exp > 0
                and debt is not None and debt > 0):
            addback_int = raw_int_exp
            # 利息费用里含金融子公司、客户存款等不在有息负债里的利息时，加回不超过“有息负债 × 税前债务成本”
            # （capital_structure.interest_addback_cap_at_debt_rate）
            int_cap = debt * cost_of_debt
            if (load_valuation_params().get("capital_structure") or {}).get("interest_addback_cap_at_debt_rate", True) \
                    and raw_int_exp > int_cap > 0:
                addback_int = int_cap
                valuation_diagnostics.append(
                    f"报表利息 {currency_symbol}{raw_int_exp / 1e9:.2f}B 高于有息负债 {currency_symbol}{debt / 1e9:.2f}B × "
                    f"债务成本 {cost_of_debt * 100:.2f}%，多出的部分多半是金融子公司或其他负债的利息；只加回后者"
                )
            after_tax_interest = round(addback_int * (1.0 - tax_rate), 2)
            valuation_diagnostics.append(
                f"现金流加回税后利息 {currency_symbol}{after_tax_interest / 1e9:.2f}B（利息费用按税率 {tax_rate * 100:.0f}% 扣税后），"
                "因为后面会整体扣掉净负债，避免利息和债务各扣一次"
            )

        # 永续期再投资上限（参数 terminal_reinvestment）：永续增长要持续投入，终值现金流不高于
        # 末年税后营业利润 ×（1 − 永续增速 ÷ 新增投资回报率）；新增投资回报率取永续期折现率与现有投入资本回报率中较高者
        terminal_reinvestment = None
        reinvest_cfg = load_valuation_params()["terminal_reinvestment"]
        if (reinvest_cfg["enabled"] and not use_residual_income
                and adj_cash_flow is None and growth_basis != "USER_CUSTOM" and op_inc is not None and op_inc > 0):
            roc_pct = multiples_dict.get("roic_pct")
            if roc_pct is None:
                roc_pct = multiples_dict.get("nopat_to_assets_pct")
            roc = float(roc_pct) / 100.0 if roc_pct is not None else None
            # 加回无形资产摊销（参数 add_back_acquired_amortization）：收购所得无形资产的摊销是会计费用，维持现有业务不用再花钱
            amort = nf.extra_fields.get("acquired_intangible_amortization") if reinvest_cfg.get("add_back_acquired_amortization") else None
            amort = float(amort) if (amort is not None and 0.0 < float(amort) < float(rev or 0.0)) else 0.0
            nopat_base = (op_inc + amort) * (1.0 - tax_rate)
            invested = (float(equity) + float(net_debt)) if (debt is not None and net_debt is not None) else None
            if amort > 0 and roc_pct == multiples_dict.get("roic_pct") and invested and invested > 1e6 and roc is not None:
                roc = nopat_base / invested  # 回报率与利润同一口径
            # 新增投资回报率不计商誉（参数 return_on_new_capital_excludes_goodwill）：商誉是过去收购的溢价，内生增长不需要再付
            goodwill = nf.extra_fields.get("goodwill") if reinvest_cfg.get("return_on_new_capital_excludes_goodwill") else None
            # 靠预收保费运转的管理式医疗不扣商誉（参数 goodwill_kept_industries / goodwill_kept_tickers，2026-12-14.27 起用户定）：
            # 扣掉商誉后投入资本很小，回报率会被放大到几十个百分点，上限几乎不起作用
            goodwill_kept = (resolved_ind.industry_id in (reinvest_cfg.get("goodwill_kept_industries") or [])
                             or clean_ticker in (reinvest_cfg.get("goodwill_kept_tickers") or []))
            if goodwill_kept:
                goodwill = None
            roc_ex_goodwill = None
            if (goodwill is not None and float(goodwill) > 0 and invested is not None
                    and not multiples_dict.get("roic_distorted_by_buyback") and invested - float(goodwill) > 1e6):
                roc_ex_goodwill = nopat_base / (invested - float(goodwill))
                roc = roc_ex_goodwill
            if goodwill_kept and reinvest_cfg.get("return_on_new_capital_excludes_goodwill") and roc is not None:
                valuation_diagnostics.append(
                    f"管理式医疗靠预收保费运转，扣掉商誉后投入资本很小，新增投资回报率按含商誉的投入资本计 {roc * 100:.1f}%"
                )
            terminal_reinvestment = {
                "nopat": round(nopat_base, 2),
                "return_on_capital": round(roc, 6) if roc is not None else None,
            }
            if amort > 0 or roc_ex_goodwill is not None:
                valuation_diagnostics.append(
                    "永续期再投资上限口径："
                    + (f"税后营业利润加回无形资产摊销 {currency_symbol}{amort / 1e9:.2f}B（收购所得无形资产的摊销是会计费用，不需要再花钱）" if amort > 0 else "")
                    + ("；" if amort > 0 and roc_ex_goodwill is not None else "")
                    + (f"现有投入资本回报率按扣除商誉 {currency_symbol}{float(goodwill) / 1e9:.2f}B 后的投入资本计 {roc_ex_goodwill * 100:.1f}%"
                       "（商誉是过去收购的溢价，内生增长的新增投资不需要再付）" if roc_ex_goodwill is not None else "")
                )

        if val_profile["profile_id"]:
            valuation_diagnostics.append(
                f"估值按细分业务：{val_profile['profile_name_zh']}，"
                + ("按净资产与回报（剩余收益）估值" if use_residual_income else "按自由现金流折现估值")
                + ("，按周期行业处理现金流与增速" if is_cyclical_val else "，不按行业周期处理")
            )

        # 普通股股东之外的索取权（valuation_params.equity_claims）：少数股东权益、优先股
        claims_cfg = load_valuation_params()["equity_claims"]
        nci_amt = nf.extra_fields.get("minority_interest") if claims_cfg.get("deduct_minority_interest") else None
        pref_amt = nf.extra_fields.get("preferred_equity") if claims_cfg.get("deduct_preferred_equity") else None
        nci_amt = float(nci_amt) if isinstance(nci_amt, (int, float)) and nci_amt > 0 else 0.0
        pref_amt = float(pref_amt) if isinstance(pref_amt, (int, float)) and pref_amt > 0 else 0.0
        if claims_cfg.get("deduct_minority_interest"):
            # 报表股东权益（含少数股东与夹层权益）与母公司股东权益的差额，即不属于母公司股东的部分；
            # 少数股东权益没有单列科目时用这个差额
            parent_eq = nf.extra_fields.get("parent_equity")
            if isinstance(parent_eq, (int, float)) and 0 < parent_eq < equity:
                nci_amt = max(nci_amt, round(equity - float(parent_eq), 2))
        pref_div = nf.extra_fields.get("preferred_dividends") if pref_amt else None
        pref_div = float(pref_div) if isinstance(pref_div, (int, float)) and pref_div > 0 else 0.0
        other_claims = 0.0
        ri_equity = equity
        ri_net_inc = net_inc
        ri_params = val_profile["residual_income_params"]
        if use_residual_income:
            common_eq = round(equity - nci_amt - pref_amt, 2)
            if ri_params.get("use_common_equity") and (nci_amt or pref_amt) and 0 < common_eq < equity:
                ri_equity = common_eq
                # 净利润已是归属母公司的数；扣掉优先股股息才是普通股股东的回报
                ri_net_inc = round(net_inc - pref_div, 2) if pref_div else net_inc
                valuation_diagnostics.append(
                    f"净资产按普通股口径：报表股东权益 {currency_symbol}{equity / 1e9:.2f}B 扣除"
                    + (f"少数股东权益 {currency_symbol}{nci_amt / 1e9:.2f}B、" if nci_amt else "")
                    + (f"优先股 {currency_symbol}{pref_amt / 1e9:.2f}B、" if pref_amt else "")
                    + f"按 {currency_symbol}{common_eq / 1e9:.2f}B 计每股净资产和回报"
                    + (f"；净利润同样扣除优先股股息 {currency_symbol}{pref_div / 1e9:.2f}B" if pref_div else "")
                )
        elif nci_amt or pref_amt:
            other_claims = round(nci_amt + pref_amt, 2)
            valuation_diagnostics.append(
                "企业价值里先扣除不属于普通股股东的部分："
                + "、".join(
                    p for p in (
                        f"少数股东权益 {currency_symbol}{nci_amt / 1e9:.2f}B" if nci_amt else "",
                        f"优先股 {currency_symbol}{pref_amt / 1e9:.2f}B" if pref_amt else "",
                    ) if p
                )
                + "（按账面值），再除以普通股股数"
            )

        try:
            corridor_res = execute_corridor_valuation(
                calculate,
                use_residual_income=use_residual_income,
                cur_price=cur_price,
                currency_symbol=currency_symbol,
                shares=shares,
                equity=ri_equity,
                net_inc=ri_net_inc,
                fcf=fcf,
                net_debt=net_debt,
                after_tax_interest=after_tax_interest,
                other_claims=other_claims,
                residual_income_params=ri_params,
                ke_val_dec=ke_val_dec,
                long_run_ke_dec=float(long_run_calc["result"]["cost_of_equity"]),
                adj_discount_rate=adj_discount_rate,
                scenarios=scenario_params,
                terminal_reinvestment=terminal_reinvestment,
            )
        except Exception as exc:
            return self.error_envelope("DCF_CALCULATION_FAILED", f"多阶段 DCF 估值计算失败: {exc}", 400)
        below_zero = corridor_res.get("scenarios_below_zero") or []
        if below_zero:
            names = {"base": "中性", "conservative": "保守", "optimistic": "乐观"}
            valuation_diagnostics.append(
                "、".join(names[n] for n in below_zero)
                + "情景算出的每股价值为负（现金流折现值不够覆盖净负债"
                + ("、少数股东权益与优先股" if other_claims else "")
                + "），按 0 显示，不是估值为零的意思"
            )
        reinvest_info = corridor_res["corridor_block"]["base_fair_value"].get("terminal_reinvestment")
        if reinvest_info and reinvest_info["terminal_cash_flow_ratio"] < 1.0:
            base_block = corridor_res["corridor_block"]["base_fair_value"]
            valuation_diagnostics.append(
                f"永续期再投资：永续增长 {base_block['terminal_growth_pct']:.1f}% 需要持续投入，新增投资回报率按 "
                f"{reinvest_info['return_on_new_capital_pct']:.1f}%（永续期折现率与现有投入资本回报率取高者），"
                f"终值现金流不高于末年税后营业利润的 {(1.0 - base_block['terminal_growth_pct'] / reinvest_info['return_on_new_capital_pct']) * 100:.0f}%，"
                f"按第 10 年现金流的 {reinvest_info['terminal_cash_flow_ratio'] * 100:.0f}% 计"
            )

        wacc_block["growth_basis"] = corridor_res["growth_basis"]
        wacc_block["discount_rate_used_pct"] = round(corridor_res["base_discount_rate"] * 100.0, 2)
        res_payload = assemble_valuation_payload(
            ticker=clean_ticker, company_name=company_name, market=market, currency=currency,
            currency_symbol=currency_symbol, valuation_mode=valuation_mode,
            valuation_model=valuation_model, valuation_model_zh=valuation_model_zh,
            industry_id=resolved_ind.industry_id, industry_name_zh=resolved_ind.industry_name_zh,
            cur_price=cur_price, quote_timestamp=quote_info.get("timestamp_iso", as_of_iso),
            underlying_facts=base_underlying_facts, valuation_corridor=corridor_res["corridor_block"],
            capital_cost_wacc=wacc_block, profitability_ratios=ratios_dict,
            valuation_multiples=multiples_dict, valuation_diagnostics=valuation_diagnostics,
            method_version=corridor_res["method_version"],
            input_sha256=corridor_res["input_sha256"],
            implementation_path=corridor_res["implementation_path"],
        )

        return 200, self._envelope(
            res_payload,
            as_of=as_of_iso,
            source=f"Official Filing + Google Finance Quotes + {rf_src_note} + SSOT Valuation Engine",
            status="AUTOMATED_VALUATION",
        )



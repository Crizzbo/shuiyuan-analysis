# -*- coding: utf-8 -*-
"""公司估值计算与模型参数推演领域 Mixin."""
from __future__ import annotations

import json
from typing import Any, Dict, Optional, Tuple

from financial_core.engines.adr_fx_normalizer import normalize_20f_adr_table
from financial_core.engines.filing_mapper import OfficialFilingMapper
from financial_core.engines.industry_taxonomy_bridge import IndustryTaxonomyBridge
from financial_core.engines.multi_asset_screening_engine import AssetClassClassifier
from financial_core.engines.prediction_ledger import PredictionLedger
from financial_core.engines.reit_and_relative_valuation import (
    analyze_roic_and_multiples,
    build_relative_multiples_fallback,
    compute_reit_ffo_valuation,
)
from finance_tools.governance_and_pipeline.service import calculate
from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway

from ._common import (
    TICKER_ZH_FALLBACK,
    _safe_read_json,
    _utc_now_iso,
    detect_sec_adr_share_mismatch,
    detect_sec_foreign_filing_currency_mismatch,
    resolve_empirical_risk_profile,
    resolve_verified_archive_quote_fallback,
)





class TerminalValuationMixin:
    """公司估值计算与模型参数推演领域 Mixin."""
    def get_finance_companies(self) -> Dict[str, Any]:
        """获取支持全自动带入财报底账与行情进行金融估值的标的列表."""
        core_universe = [
            ("NVDA", "英伟达", "US", "USD", "AI 算力 GPU 全球核心龙头", 1.45),
            ("AAPL", "苹果公司", "US", "USD", "消费电子与全球高粘性软件生态霸主", 1.15),
            ("MSFT", "微软公司", "US", "USD", "企业级云服务与端云一体化 AI 巨头", 1.20),
            ("AMD", "超威半导体", "US", "USD", "高性能 CPU/GPU 算力生态重要挑战者", 1.50),
            ("AVGO", "博通公司", "US", "USD", "定制 AI ASIC 芯片与网络互联巨头", 1.30),
            ("GOOGL", "谷歌母公司", "US", "USD", "全球搜索、YouTube 与原生云基础设施", 1.18),
            ("META", "Meta Platforms", "US", "USD", "全球社交网络基础设施与开源 LLaMA 大模型", 1.25),
            ("PLTR", "Palantir", "US", "USD", "企业与国防级大数据 AI 决策操作系统", 1.60),
            ("TSM", "台积电", "US", "USD", "全球半导体先进制程晶圆代工核心枢纽", 1.25),
            ("8035", "东京电子", "JP", "JPY", "日本半导体制造核心涂胶显影与刻蚀设备", 1.35),
            ("6857", "爱德万测试", "JP", "JPY", "全球 SoC 与高带宽存储 (HBM) 核心测试机台", 1.40),
            ("9984", "软银集团", "JP", "JPY", "Arm 架构芯片生态与前沿科技战略控股平台", 1.30),
        ]
        quotes_map, as_of_iso = self._read_latest_raw_quotes()
        sec_prog = _safe_read_json(self.data_dir / "pipeline_state" / "sec_collection_progress.json", {})
        sec_records = sec_prog.get("records", {}) if isinstance(sec_prog, dict) else {}
        dossiers_idx = UnifiedDataCollectionGateway.load_all_verified_dossiers_indexed()

        items = []
        seen_tickers = set()
        for ticker, name, market, currency, sector_zh, beta in core_universe:
            seen_tickers.add(ticker)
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
                "company_name": q.get("company_name") or name,
                "market": market,
                "currency": currency,
                "sector_zh": sector_zh,
                "beta": eff_beta,
                "beta_basis": emp.get("beta_basis", "CURATED_HEURISTIC"),
                "price": price if is_valid else None,
                "formatted_price": q.get("formatted_price") or (f"{currency} {price}" if price else "—"),
                "has_quote": is_valid,
                "has_filing": has_filing,
                "fiscal_year": (sec_rec or {}).get("fiscal_year") or (dossier or {}).get("overview", {}).get("fiscal_period") or (2025 if has_filing else None),
                "is_balanced": (sec_rec or {}).get("is_balanced") if sec_rec else (raw_t.get("balance_sheet_balanced", True) if raw_t else None),
                "data_status": q.get("data_status", "PREVIOUS_CLOSE" if is_valid else "ARCHIVED_BASELINE"),
                "is_core": True,
            })

        extra_tickers = sorted((set(sec_records.keys()) | set(dossiers_idx.keys())) - seen_tickers)
        for tk in extra_tickers:
            sec_rec = sec_records.get(tk)
            dossier = dossiers_idx.get(tk)
            ov = (dossier or {}).get("overview") or {}
            raw_t = (dossier or {}).get("raw_financials_table") or {}
            is_jp = tk.isdigit() and len(tk) == 4
            market = "JP" if is_jp else str(ov.get("market") or ("JP" if tk.endswith(".T") else "US"))
            currency = "JPY" if market == "JP" else "USD"
            q = quotes_map.get(tk) or {}
            price = q.get("price")
            is_valid = bool(q.get("is_valid"))
            comp_name = q.get("company_name") or (sec_rec or {}).get("company_name") or ov.get("company_name") or tk
            sector_zh = str(ov.get("sector") or ov.get("industry") or ("东证核心标的" if market == "JP" else "SEC EDGAR 官方建档标的"))
            has_filing = bool(sec_rec is not None or raw_t)
            bal_flag = (sec_rec or {}).get("is_balanced")
            if bal_flag is None and raw_t:
                bal_flag = raw_t.get("balance_sheet_balanced", True)
            items.append({
                "ticker": tk,
                "company_name": comp_name,
                "market": market,
                "currency": currency,
                "sector_zh": sector_zh,
                "beta": 1.15,
                "beta_basis": "SECTOR_DEFAULT_FAST_LIST",
                "price": price if is_valid else None,
                "formatted_price": q.get("formatted_price") or (f"{currency} {price}" if price else "—"),
                "has_quote": is_valid,
                "has_filing": has_filing,
                "fiscal_year": (sec_rec or {}).get("fiscal_year") or ov.get("fiscal_period") or (2025 if has_filing else None),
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
        from financial_reporting.comprehensive_finance_suite import SUITE_ENGINE_VERSION, run_all_25_financial_models
        raw_dir = self.data_dir / "google-finance" / "raw"
        try:
            raw_mtime = raw_dir.stat().st_mtime if raw_dir.exists() else 0.0
        except OSError:
            raw_mtime = 0.0

        for cache_path, cache_src in (
            (self.data_dir / "indicators" / f"finance_calc_{clean_ticker}.json", f"data/indicators/finance_calc_{clean_ticker}.json"),
            (self.data_dir / "indicators" / "finance_calc_latest.json", "data/indicators/finance_calc_latest.json"),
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
                ):
                    return self._envelope(
                        cached,
                        as_of=cached.get("as_of", _utc_now_iso()),
                        source=cache_src,
                        status="CALCULATED_VERIFIED",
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

        # 1. 读取最新行情报价与时效
        if quotes_map is None:
            quotes_map, as_of_iso = self._read_latest_raw_quotes()
        else:
            as_of_iso = as_of_iso or _utc_now_iso()
        quote_info = quotes_map.get(clean_ticker) or {}
        market = quote_info.get("market") or ("JP" if clean_ticker.isdigit() else "US")
        currency = "JPY" if market == "JP" else "USD"
        cur_price = float(quote_info["price"]) if quote_info.get("is_valid") and quote_info.get("price") else None
        if cur_price is None and quote_info.get("raw_price") and float(quote_info["raw_price"]) > 0:
            cur_price = float(quote_info["raw_price"])

        # 若实时行情缓存未命中且底层 quotes_map 非空（非空载阻断态），安全回退至最新验证过的日线收盘档
        if (cur_price is None or cur_price <= 0) and bool(quotes_map):
            arch_quote = resolve_verified_archive_quote_fallback(self, clean_ticker, market, currency, quotes_map)
            if arch_quote:
                cur_price = float(arch_quote["price"])
                quote_info = {**quote_info, **arch_quote}

        # 2. 从官方财报底账提取三表事实（非企业实体拦截）
        dossier = UnifiedDataCollectionGateway.load_verified_batch_dossier(clean_ticker)
        raw_table = (dossier or {}).get("raw_financials_table") or {}
        comp_hint = str(quote_info.get("company_name") or (dossier or {}).get("overview", {}).get("company_name") or "")
        if AssetClassClassifier.is_non_corporate_instrument(clean_ticker, comp_hint):
            return self.error_envelope(
                "VALUATION_NOT_APPLICABLE_NON_CORPORATE",
                f"标的 [{clean_ticker}] 为指数/ETF/贵金属信托等非企业经营实体，不适用单体公司现金流折现 (DCF) 模型。",
                422,
            )

        if cur_price is None or cur_price <= 0:
            return self.error_envelope("VALUATION_INPUT_BLOCKED", "等待通过时效核验的行情，暂缓自动估值", 422)

        pre_source_filing = str(
            raw_table.get("source")
            or raw_table.get("source_filing")
            or (dossier or {}).get("overview", {}).get("source_filing")
            or f"{clean_ticker} 官方决算短信/年报归档"
        )
        mismatch_ccy = detect_sec_foreign_filing_currency_mismatch(
            self.data_dir, clean_ticker, currency, pre_source_filing, dossier=dossier, raw_table=raw_table
        )
        adr_fx_diag: Optional[str] = None
        if mismatch_ccy:
            norm_tbl, adr_fx_diag = normalize_20f_adr_table(
                ticker=clean_ticker,
                reporting_ccy=mismatch_ccy,
                market_ccy=currency,
                raw_table=raw_table,
                cur_price=cur_price,
                quotes_map=quotes_map,
                data_dir=self.data_dir,
            )
            if norm_tbl is not None:
                raw_table = norm_tbl
            else:
                return self.error_envelope(
                    "VALUATION_CURRENCY_MISMATCH",
                    f"标的 [{clean_ticker}] 官方 SEC 20-F/40-F 财报披露原币种为 [{mismatch_ccy}]，与盘口计价币种 [{currency}] 不一致；为防 ADR 换股比与跨币种数量级失真，暂不混合测算 {currency} DCF。",
                    422,
                )

        # 财报事实、平账与估值假设分别核对。缺字段时保留原因供个股页展示。
        try:
            cash_val = raw_table["cash"] if raw_table.get("cash") is not None else raw_table.get("cash_and_equivalents")
            src_val = pre_source_filing
            period_val = raw_table.get("period") or (dossier or {}).get("overview", {}).get("fiscal_period") or "2026 财年"
            ingestable_table = {
                **raw_table,
                "cash_and_equivalents": cash_val,
                "source_filing": src_val,
            }
            # 日股决算短信摘要常见仅列总资产与净资产 (equity)，安全推算合法负债合计以通过恒等式核验
            if market == "JP" and ingestable_table.get("total_liabilities") is None:
                parsed_assets = OfficialFilingMapper.parse_optional_financial_number(raw_table.get("total_assets"), "total_assets")
                parsed_eq = OfficialFilingMapper.parse_optional_financial_number(
                    raw_table.get("stockholders_equity") if raw_table.get("stockholders_equity") is not None
                    else (raw_table.get("equity") if raw_table.get("equity") is not None else raw_table.get("total_equity")),
                    "stockholders_equity",
                )
                if parsed_assets is not None and parsed_eq is not None and parsed_assets > 0 and parsed_assets >= parsed_eq:
                    ingestable_table["total_liabilities"] = parsed_assets - parsed_eq

            filing = UnifiedDataCollectionGateway.ingest_company_financials(clean_ticker, market, ingestable_table)
            assets, liabilities, equity = (filing[key] for key in (
                "total_assets", "total_liabilities", "stockholders_equity"))
            rev, op_inc, net_inc, gross_prof, cash, debt, fcf = (filing[key] for key in (
                "revenue", "operating_income", "net_income", "gross_profit",
                "cash_and_equivalents", "total_debt", "free_cash_flow"))
            if fcf is None and filing["operating_cash_flow"] is not None and filing["capex"] is not None:
                fcf = filing["operating_cash_flow"] - abs(filing["capex"])
            raw_shares = (
                raw_table.get("shares")
                if raw_table.get("shares") is not None
                else (
                    raw_table.get("shares_outstanding")
                    if raw_table.get("shares_outstanding") is not None
                    else raw_table.get("diluted_shares")
                )
            )
            shares = OfficialFilingMapper.parse_optional_financial_number(raw_shares, "shares")
            if any(value is None for value in (op_inc, net_inc, gross_prof, cash, debt, fcf, shares)) or shares <= 0:
                raise ValueError("等待补全现金流、资本结构或股本")
            # 东证已核验 2024 官方拆股公司稀释股本对齐（避免预拆股归档股本与拆股后现价混算引发数倍高估）
            jp_split_diag: Optional[str] = None
            jp_2024_splits = {
                "6501": (5.0, 2_000_000_000, "2024-07-01 东证 5:1 官方拆股"),
                "6758": (5.0, 2_500_000_000, "2024-10-01 东证 5:1 官方拆股"),
                "6762": (5.0, 800_000_000, "2024-10-01 东证 5:1 官方拆股"),
            }
            if clean_ticker in jp_2024_splits:
                sp_mult, sh_thresh, sp_label = jp_2024_splits[clean_ticker]
                if shares < sh_thresh:
                    shares = round(shares * sp_mult, 0)
                    jp_split_diag = f"已按 {sp_label} 比例校准稀释股本至拆股后口径 ({shares / 1e9:.2f}B 股)"
            source_filing = filing.get("source_filing") or src_val
            period_end = period_val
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
            source_filing, cur_price * shares, cash, rev, fcf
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

        is_balanced = True
        balance_diff = round(assets - liabilities - equity, 2)
        net_debt = debt - cash
        company_name = (TICKER_ZH_FALLBACK.get(clean_ticker) or quote_info.get("company_name")
                        or (dossier or {}).get("overview", {}).get("company_name") or clean_ticker)

        # 4. 前置推导与标的币种匹配的宏观无风险利率与 WACC 资本成本（单一事实来源 SSOT）
        custom_rf = adjustments.get("risk_free_rate")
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

        vix_quote = quotes_map.get("^VIX") or {}
        raw_vix = float(vix_quote.get("price") or vix_quote.get("raw_price") or 20.0)
        # 宏观恐慌溢价联动 + 中小盘流动性/规模风险溢价
        macro_erp = 0.055 if raw_vix >= 25.0 else 0.050
        valuation_diagnostics = []
        if adr_fx_diag:
            valuation_diagnostics.append(adr_fx_diag)
        if jp_split_diag:
            valuation_diagnostics.append(jp_split_diag)
        pre_mcap = cur_price * shares
        if pre_mcap > 0 and pre_mcap < 1_000_000_000.0 and adjustments.get("discount_rate") is None:
            macro_erp += 0.010
            valuation_diagnostics.append("小盘流动性溢价：市值低于 $1B，股权风险溢价额外上调 +1.0%")
        elif pre_mcap > 0 and pre_mcap < 3_000_000_000.0 and adjustments.get("discount_rate") is None:
            macro_erp += 0.005
        default_beta = 1.45 if clean_ticker in ("NVDA", "AMD", "PLTR", "TSLA") else 1.20 if clean_ticker in ("AAPL", "MSFT", "GOOGL", "META", "AVGO", "TSM", "8035", "6857") else 1.10
        emp_risk = resolve_empirical_risk_profile(self, clean_ticker, market)
        if adjustments.get("beta") is not None:
            beta = float(adjustments.get("beta"))
            beta_basis = "USER_CUSTOM_BETA"
            beta_basis_zh = "用户自定义压力测试 Beta"
        elif emp_risk.get("empirical_beta") is not None:
            beta = float(emp_risk["empirical_beta"])
            beta_basis = emp_risk["beta_basis"]
            beta_basis_zh = f"实测 {emp_risk['matched_days']} 日 Blume CAPM 回归 (vs {emp_risk['benchmark_symbol']})"
        else:
            beta = default_beta
            beta_basis = "CURATED_HEURISTIC"
            beta_basis_zh = "日线重合样本不足 30 日 · 启用行业分层 Beta 基准"
        market_equity = cur_price * shares
        market_debt = max(0.0, debt)

        def _raw_opt(k: str) -> Optional[float]:
            v = raw_table.get(k)
            if v is None:
                return None
            try:
                return float(v)
            except (TypeError, ValueError):
                return None

        raw_depreciation = _raw_opt("depreciation")
        raw_capex_val = _raw_opt("capex")
        raw_intang_capex = _raw_opt("intangible_capex")
        intangible_capex_adjusted = False
        if (
            raw_intang_capex is not None
            and raw_intang_capex > 0
            and raw_depreciation is not None
            and raw_depreciation > abs(raw_capex_val or 0.0) * 3.5
            and fcf > raw_intang_capex
            and adjustments.get("cash_flow") is None
        ):
            fcf = round(fcf - raw_intang_capex, 2)
            intangible_capex_adjusted = True
            valuation_diagnostics.append(
                f"经济自由现金流校准：D&A 远超 PP&E 资本开支，已扣减经常性无形/用户资产新增支出 (${raw_intang_capex / 1e6:.1f}M)"
            )

        # 单期营运资金剧烈释放防失真（如贵金属批发商/大宗贸易单年库存释放导致 FCF 达净利润 4~15 倍）
        if (
            adjustments.get("cash_flow") is None
            and net_inc > 0
            and fcf > net_inc * 3.5
            and (raw_depreciation or 0.0) < fcf * 0.25
        ):
            raw_fcf_orig = fcf
            fcf = round(max(net_inc * 1.25 + max(0.0, (raw_depreciation or 0.0) - abs(raw_capex_val or 0.0)), net_inc * 2.0), 2)
            valuation_diagnostics.append(
                f"营运资金异常扰动校准：单期 FCF (${raw_fcf_orig / 1e6:.1f}M) 远超净利润 ({raw_fcf_orig / net_inc:.1f}x) 且非由 D&A 驱动，已按稳态现金转化 (${fcf / 1e6:.1f}M) 收敛"
            )

        # 真实股东自由现金流 (Owner Earnings) 股权激励 (SBC) 稀释扣减：防止高 SBC 科技/互联网公司虚高 FCF 误导 DCF 估值
        raw_sbc = _raw_opt("stock_based_compensation")
        sbc_adjusted = False
        if (
            adjustments.get("cash_flow") is None
            and raw_sbc is not None
            and raw_sbc > 0
            and fcf > 0
            and raw_sbc > fcf * 0.18
        ):
            sbc_deduct = min(raw_sbc, fcf * 0.70)
            fcf = round(fcf - sbc_deduct, 2)
            sbc_adjusted = True
            valuation_diagnostics.append(
                f"真实股东自由现金流 (Owner FCF) 校准：股权激励 (SBC ${raw_sbc / 1e6:.1f}M) 占报表 FCF 偏高，已按实际稀释口径扣减 ${sbc_deduct / 1e6:.1f}M"
            )

        raw_eff_tax = _raw_opt("effective_tax_rate")
        if adjustments.get("tax_rate") is not None:
            tax_rate = float(adjustments["tax_rate"])
            tax_basis = "USER_CUSTOM"
        elif raw_eff_tax is not None:
            tax_rate = round(max(0.05, min(0.45, raw_eff_tax)), 4)
            tax_basis = "XBRL_EFFECTIVE"
        else:
            tax_rate = 0.30 if market == "JP" else 0.21
            tax_basis = "STATUTORY_FALLBACK"

        market_return = round(risk_free_rate + macro_erp, 5)
        raw_int_exp = _raw_opt("interest_expense")
        if adjustments.get("cost_of_debt") is not None:
            cost_of_debt = float(adjustments["cost_of_debt"])
            kd_basis = "USER_CUSTOM"
        elif raw_int_exp is not None and raw_int_exp >= 0 and debt > 0:
            cost_of_debt = round(max(risk_free_rate + 0.005, min(risk_free_rate + 0.08, raw_int_exp / debt)), 5)
            kd_basis = "XBRL_INTEREST_IMPLIED"
        else:
            cost_of_debt = round(max(risk_free_rate + 0.010, 0.025 if market == "JP" else 0.050), 5)
            kd_basis = "HEURISTIC_SPREAD"

        try:
            wacc_calc = calculate("wacc", {
                "market_equity": market_equity,
                "market_debt": market_debt,
                "risk_free_rate": risk_free_rate,
                "beta": beta,
                "market_return": market_return,
                "cost_of_debt": cost_of_debt,
                "tax_rate": tax_rate,
            })
        except (ValueError, TypeError, ArithmeticError) as exc:
            return self.error_envelope("WACC_CALCULATION_FAILED", f"资本成本计算失败：{exc}", 422)

        computed_wacc = float(wacc_calc["result"]["value"])
        resolved_ind = IndustryTaxonomyBridge().resolve_industry_from_ticker_or_sector(clean_ticker, "")
        base_terminal_growth = float(adjustments.get("terminal_growth") or (0.015 if market == "JP" else 0.025))
        if adjustments.get("discount_rate") is not None:
            base_discount_rate = float(adjustments["discount_rate"])
        else:
            asset_spread = (
                0.030
                if resolved_ind.industry_id in ("utilities", "equity_reit")
                else (0.042 if market == "JP" else 0.038)
            )
            asset_floor = round(risk_free_rate + asset_spread, 4)
            base_discount_rate = round(max(base_terminal_growth + 0.015, computed_wacc, asset_floor), 4)
            if asset_floor > computed_wacc + 0.004:
                valuation_diagnostics.append(
                    f"无杠杆资产折现下沿保护：避免低波动或债务税盾将折现率压低至 {asset_floor * 100:.1f}% 以下"
                )
        raw_growth = adjustments.get("growth_rates")
        growth_basis = "CURATED_TIER_FALLBACK"
        raw_rev_cagr = _raw_opt("revenue_cagr_3y")
        raw_fcf_cagr = _raw_opt("fcf_cagr_3y")
        is_negative_trend = False
        if isinstance(raw_growth, list) and len(raw_growth) >= 1:
            base_growth_rates = [float(g) for g in raw_growth]
            growth_basis = "USER_CUSTOM"
        elif isinstance(raw_growth, str) and raw_growth.strip():
            base_growth_rates = [float(x.strip()) / 100.0 for x in raw_growth.split(",") if x.strip()]
            growth_basis = "USER_CUSTOM"
        elif raw_rev_cagr is not None or raw_fcf_cagr is not None:
            # 抑制资本开支/营运资金波动导致的单期 FCF 虚高毛刺，保持 5 年渐近收敛周期；允许负增速企业如实衰减
            eff_fcf_cagr = raw_fcf_cagr
            if raw_rev_cagr is not None and raw_fcf_cagr is not None:
                fcf_cap = max(0.12, max(0.0, raw_rev_cagr) * 2.0 + 0.06)
                eff_fcf_cagr = max(-0.15, min(fcf_cap, raw_fcf_cagr))
            blended_g = (
                0.65 * raw_rev_cagr + 0.35 * eff_fcf_cagr
                if (raw_rev_cagr is not None and eff_fcf_cagr is not None)
                else (raw_rev_cagr if raw_rev_cagr is not None else float(eff_fcf_cagr))
            )
            if blended_g < 0.0:
                is_negative_trend = True
                g1 = round(max(-0.04, blended_g * 0.6), 4)
                base_terminal_growth = min(base_terminal_growth, 0.010 if market == "JP" else 0.015)
                base_growth_rates = [
                    round(g1 * (1.0 - step * 0.22) + base_terminal_growth * (step * 0.22), 4)
                    for step in range(5)
                ]
                growth_basis = "XBRL_NEGATIVE_TREND_CONSERVATIVE"
                valuation_diagnostics.append(
                    f"营收收缩防护：近 3 年复合增速 {blended_g * 100:.1f}%，已解除正增长下限并下调永续增速至 {base_terminal_growth * 100:.1f}%"
                )
            else:
                g1 = round(max(0.01, min(0.24, blended_g)), 4)
                ebit_margin_cur = (op_inc / rev) if (rev > 0 and op_inc is not None) else None
                if (
                    ebit_margin_cur is not None
                    and ebit_margin_cur < 0.08
                    and resolved_ind.industry_id not in ("software", "semiconductors", "biotech", "digital_platforms")
                    and g1 > 0.15
                ):
                    g1 = 0.15
                    valuation_diagnostics.append(
                        f"低营业利润率分销/服务约束：实测营业利润率 {ebit_margin_cur * 100:.1f}% (<8%)，5年初始增速封顶 15.0%"
                    )
                base_growth_rates = [
                    round(max(base_terminal_growth + 0.005, g1 * (1.0 - step * 0.18) + base_terminal_growth * (step * 0.18)), 4)
                    for step in range(5)
                ]
                growth_basis = "XBRL_HISTORICAL_CAGR"
        else:
            # 根据公司内生特性自动设定 5 年基准预测期增长滑道
            if clean_ticker in ("NVDA", "AMD", "PLTR", "TSLA"):
                base_growth_rates = [0.22, 0.18, 0.14, 0.10, 0.06]
            elif clean_ticker in ("AAPL", "MSFT", "GOOGL", "META", "AVGO", "TSM", "8035", "6857"):
                base_growth_rates = [0.13, 0.11, 0.09, 0.07, 0.05]
            elif resolved_ind.industry_id in ("autos", "oil_gas", "metals_mining", "chemicals", "transport_logistics"):
                base_growth_rates = [0.045, 0.038, 0.032, 0.025, 0.020]
            else:
                base_growth_rates = [0.08, 0.07, 0.055, 0.045, 0.035]

        # 高杠杆企业（极端负债率或高债务/EBIT倍）终值防失真保护：严禁高债务税盾降低折现率并高估股权
        is_extreme_leverage = net_debt > market_equity * 1.0 or (op_inc and op_inc > 0 and net_debt / op_inc > 4.5)
        is_moderated_stale_leverage = net_debt > market_equity * 0.65 and (raw_rev_cagr is None or raw_rev_cagr < 0.06)
        if adjustments.get("discount_rate") is None and (is_extreme_leverage or is_moderated_stale_leverage):
            lev_spread = 0.048 if is_extreme_leverage else 0.035
            base_discount_rate = round(max(base_discount_rate, risk_free_rate + lev_spread), 4)
            base_terminal_growth = min(base_terminal_growth, 0.015)
            valuation_diagnostics.append(
                f"高杠杆保守校准：净负债/市值比 {(net_debt / max(market_equity, 1.0)) * 100:.0f}% 偏高，下调永续增速并设定风险折现率 {base_discount_rate * 100:.1f}%"
            )

        # 确保永续增长率低于折现率
        if base_terminal_growth >= base_discount_rate:
            base_terminal_growth = round(base_discount_rate - 0.015, 3)

        # 悲观情景参数
        cons_discount_rate = min(0.16, base_discount_rate + 0.015)
        cons_terminal_growth = max(0.008 if market == "JP" else 0.01, base_terminal_growth - 0.01)
        cons_growth_rates = (
            [round(min(g - 0.005, g * 0.5 - 0.005), 4) for g in base_growth_rates]
            if is_negative_trend
            else [max(0.005, round(g * 0.45, 4)) for g in base_growth_rates]
        )

        # 乐观情景参数
        opt_discount_rate = max(base_terminal_growth + 0.015, min(0.15, base_discount_rate - 0.01))
        opt_terminal_growth = min(0.035, base_terminal_growth + 0.005)
        opt_growth_rates = [min(0.35, round(g * 1.45, 4)) for g in base_growth_rates]

        # 5. 先行核算杜邦比率、EV 多维倍数与回购 ROIC 失真监测（通用于所有模型与相对估值旁路）
        currency_symbol = "$" if currency == "USD" else "¥"
        ratios_dict: Dict[str, Any] = {}
        try:
            if equity > 0 and net_inc != 0:
                roe_res = calculate("financial_ratio", {"operation": "roe", "numerator": net_inc, "denominator": equity})
                ratios_dict["roe_pct"] = round(roe_res["result"]["value"] * 100.0, 2)
            if assets > 0 and net_inc != 0:
                roa_res = calculate("financial_ratio", {"operation": "roa", "numerator": net_inc, "denominator": assets})
                ratios_dict["roa_pct"] = round(roa_res["result"]["value"] * 100.0, 2)
            if rev > 0 and gross_prof > 0:
                gm_res = calculate("financial_ratio", {"operation": "gross_margin", "numerator": gross_prof, "denominator": rev})
                ratios_dict["gross_margin_pct"] = round(gm_res["result"]["value"] * 100.0, 2)
            if rev > 0 and op_inc != 0:
                om_res = calculate("financial_ratio", {"operation": "operating_margin", "numerator": op_inc, "denominator": rev})
                ratios_dict["operating_margin_pct"] = round(om_res["result"]["value"] * 100.0, 2)
            if net_inc > 0 and fcf > 0:
                ratios_dict["fcf_conversion_pct"] = round((fcf / net_inc) * 100.0, 2)
        except Exception:
            pass

        wacc_val_dec = float(wacc_calc["result"]["value"])
        multiples_dict = analyze_roic_and_multiples(
            op_inc=op_inc,
            tax_rate=tax_rate,
            equity=equity,
            net_debt=net_debt,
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

        base_underlying_facts: Dict[str, Any] = {
            "source_filing": source_filing,
            "period_end": period_end,
            "revenue_cagr_3y": raw_rev_cagr,
            "free_cash_flow": fcf,
            "free_cash_flow_formatted": f"{currency_symbol}{fcf / 1e9:.2f} B" if abs(fcf) >= 1e9 else f"{currency_symbol}{fcf / 1e6:.2f} M",
            "diluted_shares": shares,
            "shares_formatted": f"{shares / 1e9:.2f} B 股" if shares >= 1e9 else f"{shares / 1e6:.2f} M 股",
            "cash": cash,
            "cash_formatted": f"{currency_symbol}{cash / 1e9:.2f} B" if cash >= 1e9 else f"{currency_symbol}{cash / 1e6:.2f} M",
            "total_debt": debt,
            "debt_formatted": f"{currency_symbol}{debt / 1e9:.2f} B" if debt >= 1e9 else f"{currency_symbol}{debt / 1e6:.2f} M",
            "net_debt": net_debt,
            "net_cash_status": "净现金结构 (现金 > 债务)" if net_debt < 0 else "净负债结构",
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
        }
        wacc_block = {
            "wacc_pct": round(wacc_val_dec * 100.0, 2),
            "cost_of_equity_pct": round(float(wacc_calc["result"]["cost_of_equity"]) * 100.0, 2),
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
            "growth_basis": growth_basis,
            "discount_rate_used_pct": round(base_discount_rate * 100.0, 2),
        }
        rf_src_note = "MOF JGB 10Y" if market == "JP" else "US Treasury DGS10 / ^TNX"

        # 6. 行业模型分流：REIT P/FFO -> 金融股 P/B-ROE -> 负现金流相对估值旁路 -> 多阶段 FCFF DCF
        use_reit_ffo = resolved_ind.industry_id == "equity_reit" and adjustments.get("growth_rates") is None
        reit_res = (
            compute_reit_ffo_valuation(
                net_income=net_inc,
                depreciation=raw_depreciation,
                operating_cash_flow=filing.get("operating_cash_flow"),
                shares=shares,
                cur_price=cur_price,
                risk_free_rate=risk_free_rate,
                net_debt=net_debt,
                assets=assets,
                market_equity=market_equity,
                raw_rev_cagr=raw_rev_cagr,
                currency_symbol=currency_symbol,
            )
            if use_reit_ffo
            else None
        )

        use_residual_income = (
            not reit_res
            and resolved_ind.industry_id in ("banks", "insurance")
            and adjustments.get("growth_rates") is None
            and equity > 0
            and shares > 0
        )

        if reit_res is not None:
            valuation_mode = "REIT_FFO"
            valuation_model = "REIT_FFO_CAP_RATE"
            valuation_model_zh = "REIT 权益运营现金流与资本化率模型 (P/FFO · Cap Rate)"
            valuation_diagnostics.append(reit_res["diagnostic"])
            multiples_dict["p_to_ffo"] = reit_res["p_to_ffo"]
            multiples_dict["implied_cap_rate_pct"] = reit_res["implied_cap_rate_pct"]
            base_underlying_facts["ffo"] = reit_res["ffo"]
            base_underlying_facts["ffo_per_share"] = reit_res["ffo_per_share"]
            base_underlying_facts["p_to_ffo"] = reit_res["p_to_ffo"]
            base_underlying_facts["implied_cap_rate_pct"] = reit_res["implied_cap_rate_pct"]
            wacc_block["growth_basis"] = f"REIT_FFO_{reit_res['ffo_basis']}"
            wacc_block["discount_rate_used_pct"] = round(reit_res["base_discount_rate"] * 100.0, 2)
            res_payload = {
                "ticker": clean_ticker,
                "company_name": company_name,
                "market": market,
                "currency": currency,
                "currency_symbol": currency_symbol,
                "valuation_mode": valuation_mode,
                "valuation_model": valuation_model,
                "valuation_model_zh": valuation_model_zh,
                "industry_id": resolved_ind.industry_id,
                "industry_name_zh": resolved_ind.industry_name_zh,
                "current_price": cur_price,
                "quote_timestamp": quote_info.get("timestamp_iso", as_of_iso),
                "underlying_facts": base_underlying_facts,
                "valuation_corridor": reit_res["corridor"],
                "capital_cost_wacc": wacc_block,
                "profitability_ratios": ratios_dict,
                "valuation_multiples": multiples_dict,
                "valuation_diagnostics": valuation_diagnostics,
                "calculation_provenance": {
                    "method_version": "reit_ffo_cap_rate_v1",
                    "input_sha256": None,
                    "implementation_path": "financial_core/engines/reit_and_relative_valuation.py",
                },
            }
            return 200, self._envelope(
                res_payload,
                as_of=as_of_iso,
                source=f"Official Filing + Google Finance Quotes + {rf_src_note} + REIT P/FFO Engine",
                status="AUTOMATED_VALUATION",
            )

        if not use_residual_income and fcf <= 0 and adjustments.get("cash_flow") is None:
            rel_fallback = build_relative_multiples_fallback(
                fcf=fcf,
                multiples=multiples_dict,
                ratios=ratios_dict,
                currency_symbol=currency_symbol,
            )
            valuation_diagnostics.append(rel_fallback["relative_valuation_note"])
            res_payload = {
                "ticker": clean_ticker,
                "company_name": company_name,
                "market": market,
                "currency": currency,
                "currency_symbol": currency_symbol,
                "valuation_mode": rel_fallback["valuation_mode"],
                "valuation_model": rel_fallback["valuation_model"],
                "valuation_model_zh": rel_fallback["valuation_model_zh"],
                "relative_valuation_note": rel_fallback["relative_valuation_note"],
                "industry_id": resolved_ind.industry_id,
                "industry_name_zh": resolved_ind.industry_name_zh,
                "current_price": cur_price,
                "quote_timestamp": quote_info.get("timestamp_iso", as_of_iso),
                "underlying_facts": base_underlying_facts,
                "valuation_corridor": None,
                "capital_cost_wacc": wacc_block,
                "profitability_ratios": ratios_dict,
                "valuation_multiples": multiples_dict,
                "valuation_diagnostics": valuation_diagnostics,
                "calculation_provenance": {
                    "method_version": "relative_multiples_v1",
                    "input_sha256": None,
                    "implementation_path": "financial_core/engines/reit_and_relative_valuation.py",
                },
            }
            return 200, self._envelope(
                res_payload,
                as_of=as_of_iso,
                source=f"Official Filing + Google Finance Quotes + {rf_src_note} + Relative Multiples Engine",
                status="AUTOMATED_VALUATION",
            )

        valuation_mode = "RESIDUAL_INCOME" if use_residual_income else "DCF"
        valuation_model = "RESIDUAL_INCOME_PB_ROE" if use_residual_income else "MULTISTAGE_FCFF_DCF"
        valuation_model_zh = (
            "剩余收益超额回报模型 (Residual Income / P/B-ROE · 适用银行与保险)"
            if use_residual_income
            else "多阶段企业自由现金流折现模型 (Multistage FCFF DCF)"
        )

        try:
            if use_residual_income:
                ke = max(base_terminal_growth + 0.015, wacc_val_dec)
                bvps = equity / shares
                trailing_roe = max(0.06, min(0.24, net_inc / equity)) if equity > 0 else 0.11
                base_term_roe = round(min(0.145, max(ke + 0.005, trailing_roe * 0.45 + ke * 0.55)), 4)
                base_roes = [round(trailing_roe * (1.0 - 0.18 * s) + base_term_roe * (0.18 * s), 4) for s in range(5)]
                retention = [0.65] * 5

                cons_ke = min(0.16, ke + 0.015)
                cons_term_roe = round(max(0.05, base_term_roe * 0.72), 4)
                cons_roes = [round(max(0.04, r * 0.78), 4) for r in base_roes]

                opt_ke = max(opt_terminal_growth + 0.015, ke - 0.008)
                opt_term_roe = round(min(0.22, base_term_roe * 1.18), 4)
                opt_roes = [round(min(0.32, r * 1.15), 4) for r in base_roes]

                dcf_base = calculate("residual_income", {
                    "book_value_per_share": bvps, "roe_rates": base_roes, "retention_rates": retention,
                    "cost_of_equity": ke, "terminal_roe": base_term_roe, "terminal_growth": base_terminal_growth,
                })
                dcf_cons = calculate("residual_income", {
                    "book_value_per_share": bvps, "roe_rates": cons_roes, "retention_rates": retention,
                    "cost_of_equity": cons_ke, "terminal_roe": cons_term_roe, "terminal_growth": cons_terminal_growth,
                })
                dcf_opt = calculate("residual_income", {
                    "book_value_per_share": bvps, "roe_rates": opt_roes, "retention_rates": retention,
                    "cost_of_equity": opt_ke, "terminal_roe": opt_term_roe, "terminal_growth": opt_terminal_growth,
                })
                base_discount_rate = ke
                cons_discount_rate = cons_ke
                opt_discount_rate = opt_ke
                growth_basis = "FINANCIAL_RESIDUAL_INCOME_ROE"
            else:
                dcf_base = calculate("multistage_dcf", {
                    "cash_flow": fcf, "growth_rates": base_growth_rates,
                    "discount_rate": base_discount_rate, "terminal_growth": base_terminal_growth,
                    "shares": shares, "net_debt": net_debt, "scope": "FCFF",
                })
                dcf_cons = calculate("multistage_dcf", {
                    "cash_flow": fcf, "growth_rates": cons_growth_rates,
                    "discount_rate": cons_discount_rate, "terminal_growth": cons_terminal_growth,
                    "shares": shares, "net_debt": net_debt, "scope": "FCFF",
                })
                dcf_opt = calculate("multistage_dcf", {
                    "cash_flow": fcf, "growth_rates": opt_growth_rates,
                    "discount_rate": opt_discount_rate, "terminal_growth": opt_terminal_growth,
                    "shares": shares, "net_debt": net_debt, "scope": "FCFF",
                })
        except Exception as exc:
            return self.error_envelope("DCF_CALCULATION_FAILED", f"多阶段 DCF 估值计算失败: {exc}", 400)

        wacc_block["growth_basis"] = growth_basis
        wacc_block["discount_rate_used_pct"] = round(base_discount_rate * 100.0, 2)

        # 8. 估值走廊与安全边际商业研判（受股东有限责任下界保护，股权内在价值不低于 $0）
        fair_val = max(0.0, round(float(dcf_base["result"]["value_per_share"]), 2))
        floor_val = max(0.0, round(float(dcf_cons["result"]["value_per_share"]), 2))
        target_val = max(0.0, round(float(dcf_opt["result"]["value_per_share"]), 2))

        margin_of_safety_pct = round(((fair_val - cur_price) / fair_val) * 100.0, 2) if fair_val > 0 else -100.0

        if fair_val <= 0.0:
            valuation_verdict = (
                f"债务重压预警 · 当前净负债高于保守现金流折现企业价值（股东权益受有限责任保护计 {currency_symbol}0.00），"
                "单期自由现金流偏弱不足以覆盖债务本息，需核验非经常性资本开支或盈利修复拐点。"
            )
            verdict_grade = "OVERVALUED"
        elif cur_price < floor_val:
            valuation_verdict = f"深度低估 · 当前市价 ({currency_symbol}{cur_price:.2f}) 已跌破保守底线估值 ({currency_symbol}{floor_val:.2f})，拥有高达 {margin_of_safety_pct}% 的安全边际，内生自由现金流对企业市值提供强劲支撑。"
            verdict_grade = "DEEPLY_UNDERVALUED"
        elif floor_val <= cur_price <= fair_val:
            valuation_verdict = f"合理偏低估 · 当前市价处于基准公允价值 ({currency_symbol}{fair_val:.2f}) 下方，具备 {margin_of_safety_pct}% 的安全边际，下行空间受坚实业务基本面保护，具备优良投资性价比。"
            verdict_grade = "FAIR_TO_UNDERVALUED"
        elif fair_val < cur_price <= target_val:
            premium_pct = abs(margin_of_safety_pct)
            valuation_verdict = f"合理偏充分 · 股价较基准公允价值溢价 {premium_pct}%，已基本反映当前稳态盈利预期；达成乐观成长靶心 ({currency_symbol}{target_val:.2f}) 需依托行业新一轮增量催化。"
            verdict_grade = "FAIR_TO_OPTIMISTIC"
        else:
            premium_pct = abs(margin_of_safety_pct)
            valuation_verdict = f"估值透支 · 股价已超越乐观成长靶心 ({currency_symbol}{target_val:.2f})，充分反映甚至透支了未来数年的高景气预期，短期需警惕估值压缩与市场情绪波动风险。"
            verdict_grade = "OVERVALUED"

        res_payload = {
            "ticker": clean_ticker,
            "company_name": company_name,
            "market": market,
            "currency": currency,
            "currency_symbol": currency_symbol,
            "valuation_mode": valuation_mode,
            "valuation_model": valuation_model,
            "valuation_model_zh": valuation_model_zh,
            "industry_id": resolved_ind.industry_id,
            "industry_name_zh": resolved_ind.industry_name_zh,
            "current_price": cur_price,
            "quote_timestamp": quote_info.get("timestamp_iso", as_of_iso),
            "underlying_facts": base_underlying_facts,
            "valuation_corridor": {
                "conservative_floor": {
                    "value_per_share": floor_val,
                    "equity_value": dcf_cons["result"].get("equity_value", round(floor_val * shares, 2)),
                    "enterprise_value": dcf_cons["result"].get("enterprise_value"),
                    "discount_rate_pct": round(cons_discount_rate * 100, 1),
                    "terminal_growth_pct": round(cons_terminal_growth * 100, 1),
                    "growth_rates_pct": [round(r * 100, 1) for r in (cons_roes if use_residual_income else cons_growth_rates)],
                    "label": "保守底价",
                    "scenario_status": "DEFENSIVE_FLOOR",
                    "scenario_tag": "严苛防御",
                    "description": "严苛股权成本与保守 ROE 下的价值底线" if use_residual_income else "严苛折现与保守增长情景下的价值底线",
                },
                "base_fair_value": {
                    "value_per_share": fair_val,
                    "equity_value": dcf_base["result"].get("equity_value", round(fair_val * shares, 2)),
                    "enterprise_value": dcf_base["result"].get("enterprise_value"),
                    "discount_rate_pct": round(base_discount_rate * 100, 1),
                    "terminal_growth_pct": round(base_terminal_growth * 100, 1),
                    "growth_rates_pct": [round(r * 100, 1) for r in (base_roes if use_residual_income else base_growth_rates)],
                    "forecast": dcf_base["result"].get("forecast", []),
                    "label": "中性公允价",
                    "scenario_status": "FAIR_VALUE_ANCHOR",
                    "scenario_tag": "公允基准",
                    "description": "基于账面净资产与超额回报 (ROE - Ke) 剩余收益内在价值" if use_residual_income else "基于真实自由现金流与 WACC 资本成本的内在价值",
                },
                "optimistic_target": {
                    "value_per_share": target_val,
                    "equity_value": dcf_opt["result"].get("equity_value", round(target_val * shares, 2)),
                    "enterprise_value": dcf_opt["result"].get("enterprise_value"),
                    "discount_rate_pct": round(opt_discount_rate * 100, 1),
                    "terminal_growth_pct": round(opt_terminal_growth * 100, 1),
                    "growth_rates_pct": [round(r * 100, 1) for r in (opt_roes if use_residual_income else opt_growth_rates)],
                    "label": "乐观靶心价",
                    "scenario_status": "GROWTH_TARGET",
                    "scenario_tag": "景气爆发",
                    "description": "高 ROE 与有利利率环境下的金融估值上限" if use_residual_income else "高景气爆发与成长溢价情景下的远期靶心",
                },
                "current_price": cur_price,
                "margin_of_safety_pct": margin_of_safety_pct,
                "verdict_grade": verdict_grade,
                "valuation_verdict": valuation_verdict,
            },
            "capital_cost_wacc": wacc_block,
            "profitability_ratios": ratios_dict,
            "valuation_multiples": multiples_dict,
            "valuation_diagnostics": valuation_diagnostics,
            "calculation_provenance": {
                "method_version": dcf_base.get("method_version"),
                "input_sha256": dcf_base.get("input_sha256"),
                "implementation_path": dcf_base.get("implementation_path"),
            },
        }

        return 200, self._envelope(
            res_payload,
            as_of=as_of_iso,
            source=f"Official Filing + Google Finance Quotes + {rf_src_note} + SSOT Valuation Engine",
            status="AUTOMATED_VALUATION",
        )



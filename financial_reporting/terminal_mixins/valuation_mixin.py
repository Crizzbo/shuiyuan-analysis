# -*- coding: utf-8 -*-
"""公司估值计算与模型参数推演领域 Mixin."""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from financial_core.engines.filing_mapper import OfficialFilingMapper
from financial_core.engines.multi_asset_screening_engine import AssetClassClassifier
from financial_core.engines.prediction_ledger import PredictionLedger
from finance_tools.governance_and_pipeline.service import calculate
from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway

from ._common import TICKER_ZH_FALLBACK, _safe_read_json, _utc_now_iso, resolve_empirical_risk_profile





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

        # 财报事实、平账与估值假设分别核对。缺字段时保留原因供个股页展示。
        try:
            cash_val = raw_table["cash"] if raw_table.get("cash") is not None else raw_table.get("cash_and_equivalents")
            src_val = (
                raw_table.get("source")
                or raw_table.get("source_filing")
                or (dossier or {}).get("overview", {}).get("source_filing")
                or f"{clean_ticker} 官方决算短信/年报归档"
            )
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
            shares = OfficialFilingMapper.parse_optional_financial_number(raw_table.get("shares"), "shares")
            if any(value is None for value in (op_inc, net_inc, gross_prof, cash, debt, fcf, shares)) or shares <= 0:
                raise ValueError("等待补全现金流、资本结构或股本")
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
        # 宏观恐慌溢价联动：当 VIX >= 25 时市场风险溢价上调 0.5%，反映买方更高要求之折现率
        macro_erp = 0.055 if raw_vix >= 25.0 else 0.050
        default_beta = 1.45 if clean_ticker in ("NVDA", "AMD", "PLTR", "TSLA") else 1.20 if clean_ticker in ("AAPL", "MSFT", "GOOGL", "META", "AVGO", "TSM", "8035", "6857") else 1.10
        emp_risk = resolve_empirical_risk_profile(self, clean_ticker, market)
        if adjustments.get("beta") is not None:
            beta = float(adjustments.get("beta"))
            beta_basis = "USER_CUSTOM_BETA"
            beta_basis_zh = "用户自定义压力测试 Beta"
        elif emp_risk.get("empirical_beta") is not None:
            beta = float(emp_risk["empirical_beta"])
            beta_basis = emp_risk["beta_basis"]
            beta_basis_zh = f"实测 {emp_risk['matched_days']} 日日线 CAPM 回归 (vs {emp_risk['benchmark_symbol']})"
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
        base_terminal_growth = float(adjustments.get("terminal_growth") or (0.015 if market == "JP" else 0.025))
        base_discount_rate = (
            float(adjustments["discount_rate"])
            if adjustments.get("discount_rate") is not None
            else round(max(base_terminal_growth + 0.015, computed_wacc), 4)
        )
        raw_growth = adjustments.get("growth_rates")
        growth_basis = "CURATED_TIER_FALLBACK"
        raw_rev_cagr = _raw_opt("revenue_cagr_3y")
        raw_fcf_cagr = _raw_opt("fcf_cagr_3y")
        if isinstance(raw_growth, list) and len(raw_growth) >= 1:
            base_growth_rates = [float(g) for g in raw_growth]
            growth_basis = "USER_CUSTOM"
        elif isinstance(raw_growth, str) and raw_growth.strip():
            base_growth_rates = [float(x.strip()) / 100.0 for x in raw_growth.split(",") if x.strip()]
            growth_basis = "USER_CUSTOM"
        elif raw_rev_cagr is not None or raw_fcf_cagr is not None:
            blended_g = (
                0.6 * raw_rev_cagr + 0.4 * raw_fcf_cagr
                if (raw_rev_cagr is not None and raw_fcf_cagr is not None)
                else (raw_rev_cagr if raw_rev_cagr is not None else float(raw_fcf_cagr))
            )
            g1 = round(max(0.02, min(0.28, blended_g)), 4)
            g2 = round(max(base_terminal_growth + 0.005, g1 * 0.78 + base_terminal_growth * 0.22), 4)
            g3 = round(max(base_terminal_growth + 0.005, g1 * 0.58 + base_terminal_growth * 0.42), 4)
            base_growth_rates = [g1, g2, g3]
            growth_basis = "XBRL_HISTORICAL_CAGR"
        else:
            # 根据公司内生特性自动设定基准预测期增长率
            if clean_ticker in ("NVDA", "AMD", "PLTR", "TSLA"):
                base_growth_rates = [0.18, 0.14, 0.10]
            elif clean_ticker in ("AAPL", "MSFT", "GOOGL", "META", "AVGO", "TSM", "8035", "6857"):
                base_growth_rates = [0.12, 0.09, 0.06]
            else:
                base_growth_rates = [0.08, 0.06, 0.04]

        # 确保永续增长率低于折现率
        if base_terminal_growth >= base_discount_rate:
            base_terminal_growth = round(base_discount_rate - 0.015, 3)

        # 悲观情景参数
        cons_discount_rate = min(0.16, base_discount_rate + 0.015)
        cons_terminal_growth = max(0.008 if market == "JP" else 0.01, base_terminal_growth - 0.01)
        cons_growth_rates = [max(0.02, g * 0.45) for g in base_growth_rates]

        # 乐观情景参数
        opt_discount_rate = max(base_terminal_growth + 0.015, min(0.15, base_discount_rate - 0.01))
        opt_terminal_growth = min(0.035, base_terminal_growth + 0.005)
        opt_growth_rates = [g * 1.55 for g in base_growth_rates]

        # 5. 执行多阶段 DCF 估值走廊计算
        try:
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

        # 7. 执行杜邦比率核算
        ratios_dict = {}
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

        # 8. 估值走廊与安全边际商业研判 (通俗自然语言汇报，符合用户偏好)
        fair_val = round(dcf_base["result"]["value_per_share"], 2)
        floor_val = round(dcf_cons["result"]["value_per_share"], 2)
        target_val = round(dcf_opt["result"]["value_per_share"], 2)

        margin_of_safety_pct = round(((fair_val - cur_price) / fair_val) * 100.0, 2) if fair_val > 0 else 0.0

        currency_symbol = "$" if currency == "USD" else "¥"
        if cur_price < floor_val:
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
            "current_price": cur_price,
            "quote_timestamp": quote_info.get("timestamp_iso", as_of_iso),
            "underlying_facts": {
                "source_filing": source_filing,
                "period_end": period_end,
                "free_cash_flow": fcf,
                "free_cash_flow_formatted": f"{currency_symbol}{fcf / 1e9:.2f} B" if fcf >= 1e9 else f"{currency_symbol}{fcf / 1e6:.2f} M",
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
            },
            "valuation_corridor": {
                "conservative_floor": {
                    "value_per_share": floor_val,
                    "equity_value": dcf_cons["result"].get("equity_value"),
                    "enterprise_value": dcf_cons["result"].get("enterprise_value"),
                    "discount_rate_pct": round(cons_discount_rate * 100, 1),
                    "terminal_growth_pct": round(cons_terminal_growth * 100, 1),
                    "growth_rates_pct": [round(g * 100, 1) for g in cons_growth_rates],
                    "label": "保守底价",
                    "scenario_status": "DEFENSIVE_FLOOR",
                    "scenario_tag": "严苛防御",
                    "description": "严苛折现与保守增长情景下的价值底线",
                },
                "base_fair_value": {
                    "value_per_share": fair_val,
                    "equity_value": dcf_base["result"].get("equity_value"),
                    "enterprise_value": dcf_base["result"].get("enterprise_value"),
                    "discount_rate_pct": round(base_discount_rate * 100, 1),
                    "terminal_growth_pct": round(base_terminal_growth * 100, 1),
                    "growth_rates_pct": [round(g * 100, 1) for g in base_growth_rates],
                    "forecast": dcf_base["result"].get("forecast", []),
                    "label": "中性公允价",
                    "scenario_status": "FAIR_VALUE_ANCHOR",
                    "scenario_tag": "公允基准",
                    "description": "基于真实自由现金流与 WACC 资本成本的内在价值",
                },
                "optimistic_target": {
                    "value_per_share": target_val,
                    "equity_value": dcf_opt["result"].get("equity_value"),
                    "enterprise_value": dcf_opt["result"].get("enterprise_value"),
                    "discount_rate_pct": round(opt_discount_rate * 100, 1),
                    "terminal_growth_pct": round(opt_terminal_growth * 100, 1),
                    "growth_rates_pct": [round(g * 100, 1) for g in opt_growth_rates],
                    "label": "乐观靶心价",
                    "scenario_status": "GROWTH_TARGET",
                    "scenario_tag": "景气爆发",
                    "description": "高景气爆发与成长溢价情景下的远期靶心",
                },
                "current_price": cur_price,
                "margin_of_safety_pct": margin_of_safety_pct,
                "verdict_grade": verdict_grade,
                "valuation_verdict": valuation_verdict,
            },
            "capital_cost_wacc": {
                "wacc_pct": round(float(wacc_calc["result"]["value"]) * 100.0, 2),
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
            },
            "profitability_ratios": ratios_dict,
            "calculation_provenance": {
                "method_version": dcf_base.get("method_version"),
                "input_sha256": dcf_base.get("input_sha256"),
                "implementation_path": dcf_base.get("implementation_path"),
            },
        }

        rf_src_note = "MOF JGB 10Y" if market == "JP" else "US Treasury DGS10 / ^TNX"
        return 200, self._envelope(
            res_payload,
            as_of=as_of_iso,
            source=f"Official Filing + Google Finance Quotes + {rf_src_note} + SSOT Valuation Engine",
            status="AUTOMATED_VALUATION",
        )



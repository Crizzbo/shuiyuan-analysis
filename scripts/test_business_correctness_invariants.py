# -*- coding: utf-8 -*-
"""基于 pstack 行为测试原则的业务正确性与金融数学不变量测试套件.

遵循 `principle-test-behavior-not-implementation`：
1. 仅通过公开契约接口驱动真实引擎计算，不绑定内部私有实现或中间步骤；
2. 每条用例均验证一项真实买方投研不变量（数学单调性、有限责任下界、
   SBC/无形资本开支防虚胖、ADR 量级守卫、资产负债平账、SEPA 盈亏比边界），
   确保代码一旦破坏业务正确性即刻失败，而内部重构时保持通过。
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from finance_tools.governance_and_pipeline.service import calculate
from financial_core.engines.adr_fx_normalizer import compute_adr_normalization_details
from financial_core.engines.company_facts_normalizer import build_normalized_company_facts
from financial_core.engines.filing_mapper import BalanceSheetIdentityError
from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway
from financial_core.engines.sepa_buy_signal_engine import SepaBuySignalEngine
from financial_core.engines.valuation_corridor_builder import (
    build_growth_and_discount_scenarios,
    calibrate_owner_fcf,
    execute_corridor_valuation,
)
from scripts.test_support.frozen_clock import pinned_to_quote_archive


@pinned_to_quote_archive
class TestBusinessCorrectnessPstack(unittest.TestCase):
    """验证水源投研核心金融引擎的业务正确性与数学不变量."""

    def test_01_owner_fcf_calibration_guards_sbc_intangibles_and_wc_spikes(self) -> None:
        """不变量 1: 真实股东自由现金流 (Owner FCF) 防虚胖三重校准."""
        # 1a. SBC 必须全额扣减，避免把员工股权稀释算作股东现金流
        diag_sbc = []
        fcf_after_sbc, intang_flag, sbc_flag = calibrate_owner_fcf(
            fcf=100_000_000.0,
            net_inc=80_000_000.0,
            adj_cash_flow=None,
            depreciation=10_000_000.0,
            capex=-10_000_000.0,
            intangible_capex=None,
            sbc=25_000_000.0,  # 25% > 18%
            currency_symbol="$",
            diagnostics=diag_sbc,
        )
        self.assertTrue(sbc_flag)
        self.assertFalse(intang_flag)
        self.assertEqual(fcf_after_sbc, 75_000_000.0)

        # 1b. 低 SBC 同样全额扣减（参数 owner_fcf.sbc_deduct_above_fcf_share = 0，2026-12-14.11 起取消 18% 门槛）
        diag_low_sbc = []
        fcf_unchanged, _, sbc_flag_low = calibrate_owner_fcf(
            fcf=100_000_000.0,
            net_inc=80_000_000.0,
            adj_cash_flow=None,
            depreciation=10_000_000.0,
            capex=-10_000_000.0,
            intangible_capex=None,
            sbc=10_000_000.0,  # 10%
            currency_symbol="$",
            diagnostics=diag_low_sbc,
        )
        self.assertTrue(sbc_flag_low)
        self.assertEqual(fcf_unchanged, 90_000_000.0)

        # 1c. 单期营运资金异常脉冲 (FCF > 3.5x NetIncome 且非高折旧驱动) 必须向稳态收敛
        diag_wc = []
        fcf_converged, _, _ = calibrate_owner_fcf(
            fcf=500_000_000.0,
            net_inc=100_000_000.0,
            adj_cash_flow=None,
            depreciation=20_000_000.0,  # < 25% FCF
            capex=-15_000_000.0,
            intangible_capex=None,
            sbc=None,
            currency_symbol="$",
            diagnostics=diag_wc,
        )
        self.assertLess(fcf_converged, 500_000_000.0)
        self.assertGreaterEqual(fcf_converged, 200_000_000.0)

    def test_02_valuation_corridor_monotonicity_discount_floor_and_limited_liability(self) -> None:
        """不变量 2: 三态估值走廊严格单调 (Floor < Base < Optimistic) 与有限责任下界 (>= 0)."""
        diag = []
        scenarios = build_growth_and_discount_scenarios(
            clean_ticker="TESTCO",
            market="US",
            industry_id="software",
            rev=10_000_000_000.0,
            op_inc=3_000_000_000.0,
            net_debt=-2_000_000_000.0,  # 净现金 20 亿
            market_equity=50_000_000_000.0,
            risk_free_rate=0.045,
            base_wacc=0.06,  # 市场隐含回报下的资本成本：中性价不受资产风险下限约束
            long_run_wacc=0.07,  # 长期常规回报下仍低于 Rf + 3.8% = 8.3%，市场回落参考价应被安全底线抬升
            base_terminal_wacc=0.065,
            long_run_terminal_wacc=0.075,
            raw_growth=None,
            raw_rev_cagr=0.15,
            raw_fcf_cagr=0.16,
            adj_discount_rate=None,
            adj_terminal_growth=None,
            diagnostics=diag,
        )
        # 三情景只变经营结果：折现率与永续增速统一用中性值（市场隐含资本成本）；
        # 市场回落参考价用长期常规回报并守住 Rf + 3.8% 安全底线；各情景折现率都高于永续增速至少 150bps
        self.assertEqual(scenarios["base_discount_rate"], 0.06)
        for prefix in ("cons", "opt"):
            for key in ("discount_rate", "terminal_discount_rate", "terminal_growth"):
                self.assertEqual(scenarios[f"{prefix}_{key}"], scenarios[f"base_{key}"], key)
        self.assertGreaterEqual(scenarios["normalized_discount_rate"], 0.083)
        self.assertGreaterEqual(scenarios["normalized_terminal_discount_rate"], scenarios["base_terminal_discount_rate"])
        for prefix in ("base", "cons", "opt"):
            for key in (f"{prefix}_discount_rate", f"{prefix}_terminal_discount_rate"):
                self.assertGreaterEqual(scenarios[key] - scenarios[f"{prefix}_terminal_growth"], 0.015 - 1e-9, key)

        res_net_cash = execute_corridor_valuation(
            calculate,
            use_residual_income=False,
            cur_price=40.0,
            currency_symbol="$",
            shares=1_000_000_000.0,
            equity=15_000_000_000.0,
            net_inc=2_500_000_000.0,
            fcf=2_500_000_000.0,
            net_debt=-2_000_000_000.0,
            ke_val_dec=0.09,
            long_run_ke_dec=0.11,
            adj_discount_rate=None,
            scenarios=scenarios,
        )
        corr = res_net_cash["corridor_block"]
        floor_v = corr["conservative_floor"]["value_per_share"]
        base_v = corr["base_fair_value"]["value_per_share"]
        opt_v = corr["optimistic_target"]["value_per_share"]
        self.assertLess(floor_v, base_v)
        self.assertLess(base_v, opt_v)
        normalized = corr["market_normalized_value"]  # 市场估值回落参考价：低于中性价、单独列示
        self.assertLess(normalized["value_per_share"], base_v)
        self.assertGreaterEqual(normalized["discount_rate_pct"], 8.3)

        # 净现金 vs 等额净负债对称性检验：净负债 20 亿的每股公允价应严格低于净现金 20 亿
        res_net_debt = execute_corridor_valuation(
            calculate,
            use_residual_income=False,
            cur_price=40.0,
            currency_symbol="$",
            shares=1_000_000_000.0,
            equity=15_000_000_000.0,
            net_inc=2_500_000_000.0,
            fcf=2_500_000_000.0,
            net_debt=2_000_000_000.0,
            ke_val_dec=0.09,
            long_run_ke_dec=0.11,
            adj_discount_rate=None,
            scenarios=scenarios,
        )
        self.assertAlmostEqual(
            base_v - res_net_debt["corridor_block"]["base_fair_value"]["value_per_share"],
            4.0,  # (4B net debt delta) / 1B shares = $4.00/sh
            delta=0.05,
        )

        # 极端债务吞噬企业价值时必须守住股东有限责任下界 ($0.00)，绝不出现负股价
        res_insolvent = execute_corridor_valuation(
            calculate,
            use_residual_income=False,
            cur_price=10.0,
            currency_symbol="$",
            shares=1_000_000_000.0,
            equity=1_000_000_000.0,
            net_inc=100_000_000.0,
            fcf=100_000_000.0,
            net_debt=500_000_000_000.0,
            ke_val_dec=0.09,
            long_run_ke_dec=0.11,
            adj_discount_rate=None,
            scenarios=scenarios,
        )
        self.assertEqual(res_insolvent["corridor_block"]["base_fair_value"]["value_per_share"], 0.0)
        self.assertEqual(res_insolvent["corridor_block"]["verdict_grade"], "OVERVALUED")

        # 负 ROE 剩余收益模型严禁出现 保守底价 > 中性公允价 的倒挂，且文案必须匹配剩余收益语境
        res_neg_ri = execute_corridor_valuation(
            calculate,
            use_residual_income=True,
            cur_price=30.0,
            currency_symbol="$",
            shares=100_000_000.0,
            equity=500_000_000.0,
            net_inc=-60_000_000.0,  # trailing ROE = -12% < Ke
            fcf=10_000_000.0,
            net_debt=None,
            ke_val_dec=0.10,
            long_run_ke_dec=0.12,
            adj_discount_rate=None,
            scenarios=scenarios,
        )
        ri_corr = res_neg_ri["corridor_block"]
        self.assertLessEqual(
            ri_corr["conservative_floor"]["value_per_share"],
            ri_corr["base_fair_value"]["value_per_share"],
        )
        self.assertLessEqual(
            ri_corr["base_fair_value"]["value_per_share"],
            ri_corr["optimistic_target"]["value_per_share"],
        )
        self.assertIn("剩余收益", ri_corr["valuation_verdict"])
        self.assertEqual(ri_corr["conservative_floor"]["discount_rate_pct"], ri_corr["base_fair_value"]["discount_rate_pct"])
        self.assertLessEqual(ri_corr["market_normalized_value"]["value_per_share"], ri_corr["base_fair_value"]["value_per_share"])

        # 负增长衰退标的：乐观增长率必须严格高于基准，保守增长率必须严格低于基准（严禁对负增速乘 1.45 倒挂）
        neg_sc = build_growth_and_discount_scenarios(
            clean_ticker="DECLINE",
            market="US",
            industry_id="general",
            rev=1_000_000_000.0,
            op_inc=100_000_000.0,
            net_debt=0.0,
            market_equity=2_000_000_000.0,
            risk_free_rate=0.04,
            base_wacc=0.09,
            long_run_wacc=0.10,
            base_terminal_wacc=0.085,
            long_run_terminal_wacc=0.095,
            raw_growth=None,
            raw_rev_cagr=-0.08,
            raw_fcf_cagr=-0.08,
            adj_discount_rate=None,
            adj_terminal_growth=None,
            diagnostics=[],
        )
        # 三情景永续增速统一，第 10 年收敛到同一增速：前 5 年严格分开，之后不倒挂
        for year, (c_g, b_g, o_g) in enumerate(zip(
            neg_sc["cons_growth_rates"],
            neg_sc["base_growth_rates"],
            neg_sc["opt_growth_rates"],
        )):
            self.assertLessEqual(c_g, b_g)
            self.assertGreaterEqual(o_g, b_g)
            if year < 5:
                self.assertLess(c_g, b_g)
                self.assertGreater(o_g, b_g)

    def test_03_adr_fx_normalization_handles_weekend_raw_price_and_blocks_ratio_mismatch(self) -> None:
        """不变量 3: 20-F ADR 周末汇率回退折算与跨币种百倍量级熔断守卫."""
        with tempfile.TemporaryDirectory() as tmpdir:
            data_dir = Path(tmpdir)
            reg_dir = data_dir / "universe"
            reg_dir.mkdir(parents=True, exist_ok=True)
            (reg_dir / "adr_ratio_registry.json").write_text(
                json.dumps({
                    "entries": {
                        "TSM": {
                            "reporting_currency": "TWD",
                            "ordinary_shares_per_adr": 5.0,
                            "shares_basis": "ordinary",
                            "fx_pair": "USDTWD",
                            "fx_convention": "quote_per_usd",
                        }
                    }
                }),
                encoding="utf-8",
            )

            # 周末行情环境下 USDTWD 为 STALE_BLOCKED，但存在真实 raw_price=32.5
            quotes_weekend = {
                "USDTWD": {"is_valid": False, "price": None, "raw_price": 32.5},
            }
            raw_twd = {
                "revenue": 2_600_000_000_000.0,  # 2.6T TWD -> $80B USD
                "cash_and_equivalents": 1_625_000_000_000.0,  # 1.625T TWD -> $50B USD
                "shares": 25_000_000_000.0,  # 25B ordinary -> 5B ADS
            }
            ok_res = compute_adr_normalization_details(
                ticker="TSM",
                reporting_ccy="TWD",
                market_ccy="USD",
                raw_table=raw_twd,
                cur_price=180.0,  # MCap = $900B USD
                quotes_map=quotes_weekend,
                data_dir=data_dir,
            )
            self.assertIsNotNone(ok_res)
            self.assertEqual(ok_res["normalized_table"]["shares"], 5_000_000_000.0)
            self.assertAlmostEqual(ok_res["normalized_table"]["revenue"], 80_000_000_000.0, delta=1e6)

            # 若错误传入仅 1B 普通股却声明 1 ADR=5 股（导致市值虚缩、现金 > 1.25x 市值），量级守卫必须熔断
            bad_ratio_tbl = {
                "revenue": 2_600_000_000_000.0,
                "cash_and_equivalents": 1_625_000_000_000.0,  # $50B cash
                "shares": 1_000_000_000.0,  # /5 = 200M ADS * $180 = $36B MCap -> cash > 1.25 * MCap
            }
            blocked_res = compute_adr_normalization_details(
                ticker="TSM",
                reporting_ccy="TWD",
                market_ccy="USD",
                raw_table=bad_ratio_tbl,
                cur_price=180.0,
                quotes_map=quotes_weekend,
                data_dir=data_dir,
            )
            self.assertIsNone(blocked_res)

    def test_04_normalized_facts_enforces_balance_sheet_identity_and_jp_batch_contract(self) -> None:
        """不变量 4: 资产负债恒等式平账自检与东证批量档案 vs 无财报壳公司隔离."""
        jp_dossier = {
            "file_name": "batch_2_jp_8035.json",
            "overview": {
                "ticker": "8035",
                "market": "JP",
                "revenue_mix": "FY2024 合并营收 1 兆 8,305 亿日元",
            },
            "raw_financials_table": {
                "revenue": "1,830,520 百万円",
                "total_assets": "2,260,000 百万円",
                "total_liabilities": 562_000_000_000.0,
                "equity": "1,698,000 百万円",
                "shares": 465_000_000.0,
            },
        }
        nf_ok = build_normalized_company_facts(
            ticker="8035",
            market="JP",
            display_currency="JPY",
            raw_table=jp_dossier["raw_financials_table"],
            dossier=jp_dossier,
        )
        self.assertTrue(nf_ok.has_audited_statement)
        self.assertEqual(nf_ok.period_end, "FY2024")
        self.assertTrue(nf_ok.is_balanced)
        self.assertEqual(nf_ok.balance_diff, 0.0)

        # 破坏资产负债恒等式后必须立即抛出 BalanceSheetIdentityError 硬拦截
        broken_tbl = dict(jp_dossier["raw_financials_table"])
        broken_tbl["total_liabilities"] = 900_000_000_000.0
        with self.assertRaises(BalanceSheetIdentityError):
            build_normalized_company_facts(
                ticker="8035",
                market="JP",
                display_currency="JPY",
                raw_table=broken_tbl,
                dossier=jp_dossier,
            )

        # 无三表底稿且无 SEC 记录的壳公司绝不允许伪造已审计状态
        nf_empty = build_normalized_company_facts(
            ticker="SHELL",
            market="US",
            display_currency="USD",
            raw_table=None,
            dossier=None,
            sec_rec=None,
        )
        self.assertFalse(nf_empty.has_audited_statement)

    def test_05_quote_freshness_gateway_weekend_and_stale_contracts(self) -> None:
        """不变量 5: 周末前收盘合法放行 vs 超 24 小时陈旧缓存刚性阻断."""
        weekend_res = QuoteFreshnessGateway.verify_quote(
            price=150.49,
            currency="$",
            quote_timestamp="2026-11-29T15:00:00Z",  # 周日
            market="US",
            current_time_iso="2026-11-29T16:00:00Z",
        )
        self.assertTrue(weekend_res.is_valid)
        self.assertEqual(weekend_res.session_status, "previous_close_baseline")

        stale_res = QuoteFreshnessGateway.verify_quote(
            price=150.49,
            currency="$",
            quote_timestamp="2026-11-24T15:00:00Z",
            market="US",
            current_time_iso="2026-11-27T15:00:00Z",  # 工作日超 72h 滞后
        )
        self.assertFalse(stale_res.is_valid)
        self.assertEqual(stale_res.session_status, "stale_blocked")

    def test_06_sepa_price_boundaries_preserve_stop_chase_and_3r_reward_invariants(self) -> None:
        """不变量 6: SEPA 交易边界严格维持 止损 < 枢轴 < 追高上限 < 3R靶心."""
        engine = SepaBuySignalEngine()
        bounds = engine.calculate_sepa_price_boundaries(
            val_pivot_price=100.0,
            val_current_price=101.5,
            currency_symbol="$",
        )
        self.assertLess(bounds.val_stop_loss_price, 100.0)
        self.assertLessEqual(bounds.val_stop_loss_price, bounds.val_recommended_stop_price)
        self.assertLess(bounds.val_recommended_stop_price, 100.0)
        self.assertGreater(bounds.val_extended_limit_price, 100.0)
        self.assertGreater(bounds.val_target_profit_price, bounds.val_extended_limit_price)

        # 非法负股价必须触发有限责任下界异常
        with self.assertRaises(ValueError):
            engine.calculate_sepa_price_boundaries(val_pivot_price=100.0, val_current_price=-1.0)

    def test_07_cross_module_dcf_ssot_and_screener_live_mos_parity(self) -> None:
        """不变量 7: Suite-25 多阶段 DCF 与左侧估值走廊 100% 同源，且选股池 MoS 实时对齐最新报价."""
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService
        from financial_reporting.comprehensive_finance_suite import run_all_25_financial_models

        svc = WatersourceTerminalService(PROJECT_ROOT)
        ca = svc.get_company_analysis("ADT").get("data", {})
        corridor_fv = ((ca.get("automated_valuation") or {}).get("valuation_corridor") or {}).get("base_fair_value", {}).get("value_per_share")
        s25 = run_all_25_financial_models("ADT", svc=svc)
        s25_dcf = next(m for m in s25.get("models", []) if m.get("model_id") == "multistage_dcf")
        s25_fv = (s25_dcf.get("details") or {}).get("value_per_share")
        self.assertIsNotNone(corridor_fv)
        self.assertIsNotNone(s25_fv)
        self.assertAlmostEqual(float(s25_fv), float(corridor_fv), places=2)

        cands = svc.get_analytics_candidates(tickers=["NVDA", "ADT"], page_size=10).get("data", {}).get("candidates", [])
        for c in cands:
            fv = c.get("fair_value")
            px = c.get("latest_price")
            mos = c.get("margin_of_safety_pct")
            if isinstance(fv, (int, float)) and fv > 0 and isinstance(px, (int, float)) and px > 0 and mos is not None:
                expected_mos = round(((float(fv) - float(px)) / float(fv)) * 100.0, 1)
                self.assertAlmostEqual(float(mos), expected_mos, places=1)

    def test_08_watchlist_live_mos_and_non_corporate_guard(self) -> None:
        """不变量 8: 自选盯盘实时重算安全边际，且非企业实体(GLD)不误报待补公司财报."""
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService
        from financial_reporting.comprehensive_finance_suite import run_all_25_financial_models

        svc = WatersourceTerminalService(PROJECT_ROOT)
        wl_items = svc.get_watchlist_monitor().get("data", {}).get("items", [])
        for it in wl_items:
            fv = it.get("fair_value")
            px = it.get("price")
            mos = it.get("margin_of_safety_pct")
            if isinstance(fv, (int, float)) and fv > 0 and isinstance(px, (int, float)) and px > 0 and mos is not None:
                expected_mos = round(((float(fv) - float(px)) / float(fv)) * 100.0, 1)
                self.assertAlmostEqual(float(mos), expected_mos, places=1)

        gld_s25 = run_all_25_financial_models("GLD", svc=svc)
        gld_dcf = next(m for m in gld_s25.get("models", []) if m.get("model_id") == "multistage_dcf")
        self.assertEqual(gld_dcf.get("status"), "NOT_APPLICABLE_NON_CORPORATE")
        gld_bl = next(m for m in gld_s25.get("models", []) if m.get("model_id") == "black_litterman")
        self.assertEqual(gld_bl.get("status"), "CALCULATED_ESTIMATED")  # 基准权重与观点置信度为设定值
        self.assertEqual(
            [m["model_id"] for m in gld_s25.get("models", []) if m.get("status") == "REQUIRES_FILING_DATA"],
            [],
        )


if __name__ == "__main__":
    unittest.main()

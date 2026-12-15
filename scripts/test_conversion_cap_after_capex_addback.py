# -*- coding: utf-8 -*-
"""已按折旧加回扩张期资本开支的公司，现金转化率路径不再按历史规律回升。

历史规律表（config/valuation_base_rates.json fcf_conversion）按未调整的报表自由现金流统计，
低起点公司之后的转化率回升里本来就含资本开支回落。估值已把超出折旧的资本开支加回，
再按规律回升一次会重复计入（DUK 曾因此前 5 年现金流增速平均约 15%）。回落照常。

运行：python3 -m unittest scripts.test_conversion_cap_after_capex_addback
只用合成输入，不读 data/。
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.valuation_corridor_builder import (  # noqa: E402
    _base_rate_scenario,
    build_growth_and_discount_scenarios,
)
from financial_core.engines.valuation_params import load_valuation_params  # noqa: E402


class ConversionCapTest(unittest.TestCase):
    def test_low_start_rises_without_cap(self) -> None:
        out = _base_rate_scenario(0.034, 0.53, "p50", "p50", 0.015, 10)
        self.assertGreater(max(out["fcf_conversion"]), 0.53 + 0.1)
        self.assertGreater(out["cash_flow_growth"][0], out["revenue_growth"][0] + 0.05)

    def test_low_start_stays_flat_with_cap(self) -> None:
        out = _base_rate_scenario(0.034, 0.53, "p50", "p50", 0.015, 10, cap_conversion_at_start=True)
        self.assertTrue(all(c <= 0.53 + 1e-9 for c in out["fcf_conversion"]))
        # 转化率不变时现金流随营收增长
        for g, r in zip(out["cash_flow_growth"], out["revenue_growth"]):
            self.assertAlmostEqual(g, r, places=3)

    def test_high_start_still_falls_with_cap(self) -> None:
        free = _base_rate_scenario(0.10, 1.3, "p50", "p50", 0.025, 10)
        capped = _base_rate_scenario(0.10, 1.3, "p50", "p50", 0.025, 10, cap_conversion_at_start=True)
        self.assertEqual(free["fcf_conversion"], capped["fcf_conversion"])
        self.assertLess(capped["fcf_conversion"][-1], 1.3)

    def test_rule_is_in_config_and_noted(self) -> None:
        self.assertTrue(load_valuation_params()["maintenance_capex"]["cap_conversion_at_start_after_add_back"])
        notes: list = []
        build_growth_and_discount_scenarios(
            clean_ticker="TEST", rev=30e9, op_inc=9e9, net_debt=10e9,
            market="US", industry_id="regulated_utilities", market_equity=80e9, risk_free_rate=0.043,
            base_wacc=0.07, long_run_wacc=0.07, base_terminal_wacc=0.07, long_run_terminal_wacc=0.07,
            raw_growth=None, raw_rev_cagr=0.034, raw_fcf_cagr=None, adj_discount_rate=None, adj_terminal_growth=None,
            diagnostics=notes, start_conversion=0.53, cap_conversion_at_start=True,
        )
        self.assertTrue(any("只回落不回升" in n for n in notes), notes)


if __name__ == "__main__":
    unittest.main()

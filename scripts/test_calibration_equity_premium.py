# -*- coding: utf-8 -*-
"""市场反推的风险溢价按股东口径：整家公司回报先按市值与负债权重换成股东回报，再减无风险利率。"""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.market_calibration_math import (  # noqa: E402
    CapitalLeg,
    CashFlowStream,
    aggregate_value,
    enterprise_return_from_equity_return,
    equity_return_from_enterprise_return,
)
from financial_core.engines.valuation_params import load_valuation_params  # noqa: E402
from financial_reporting import market_calibration as mc  # noqa: E402


class TestEquityReturnMath(unittest.TestCase):
    def test_debt_lowers_enterprise_return_below_equity_return(self) -> None:
        legs = [CapitalLeg(80.0, 20.0, 0.04)]
        # 0.8 × 股东回报 + 0.2 × 4% = 8%  →  股东回报 9%
        self.assertAlmostEqual(equity_return_from_enterprise_return(0.08, legs), 0.09, places=10)

    def test_round_trip(self) -> None:
        legs = [CapitalLeg(500.0, 120.0, 0.035), CapitalLeg(300.0, 0.0, 0.03), CapitalLeg(50.0, 60.0, 0.05)]
        ke = equity_return_from_enterprise_return(0.075, legs)
        self.assertAlmostEqual(enterprise_return_from_equity_return(ke, legs), 0.075, places=10)

    def test_no_debt_means_same_return(self) -> None:
        legs = [CapitalLeg(100.0, 0.0, 0.04), CapitalLeg(40.0, 0.0, 0.05)]
        self.assertAlmostEqual(equity_return_from_enterprise_return(0.081, legs), 0.081, places=12)

    def test_no_equity_returns_none(self) -> None:
        self.assertIsNone(equity_return_from_enterprise_return(0.08, []))


def _valued(cash_flows, equity, debt, net_debt, kd_pct):
    return {
        "valuation_model": "MULTISTAGE_FCFF_DCF",
        "underlying_facts": {"filing_provenance": "SEC_EDGAR_COMPANYFACTS", "net_debt": net_debt,
                             "market_equity": equity, "market_debt": debt, "risk_free_rate": 0.04},
        "capital_cost_wacc": {"after_tax_cost_of_debt_pct": kd_pct},
        "valuation_corridor": {"base_fair_value": {"terminal_growth_pct": 2.5,
                                                   "forecast": [{"cash_flow": cf} for cf in cash_flows]}},
    }


class _Svc:
    """三家公司：两家有负债，一家没有。价格让整家公司的回报正好是 8%。"""

    COMPANIES = {
        "AAA": ((60.0, 63.0, 66.0, 69.0, 72.0), 800.0, 200.0, 150.0, 3.6),
        "BBB": ((30.0, 31.0, 32.0, 33.0, 34.0), 500.0, 0.0, -50.0, 3.0),
        "CCC": ((20.0, 21.0, 22.0, 23.0, 24.0), 150.0, 120.0, 100.0, 4.5),
    }

    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        rows = {}
        for tk, (cfs, eq, debt, nd, kd) in self.COMPANIES.items():
            stream = CashFlowStream(cash_flows=cfs, terminal_growth=0.025, enterprise_value=1.0)
            ev = aggregate_value([stream], 0.08)  # 让 8% 恰好使现值等于企业价值
            rows[tk] = _valued(cfs, ev - nd, debt, nd, kd)
        self.rows = rows

    def _read_latest_raw_quotes(self):
        quotes = {t: {"is_valid": True, "market": "US", "price": 10.0, "timestamp_iso": "2026-12-04T21:00:00Z"}
                  for t in self.rows}
        return quotes, "2026-12-04T21:00:00Z"

    def auto_calculate_company_valuation(self, ticker, **_kw):
        return 200, {"ok": True, "data": self.rows[ticker]}


class TestCalibrationUsesEquityPremium(unittest.TestCase):
    def _build(self):
        svc = _Svc(ROOT / "data")
        params = load_valuation_params()
        patched = dict(params, market_implied=dict(params["market_implied"], min_constituents=3))
        with patch("financial_reporting.market_calibration.load_valuation_params", return_value=patched), \
                patch("financial_reporting.terminal_mixins._common.resolve_empirical_risk_profile", return_value={}), \
                patch("financial_reporting.terminal_mixins._common.sec_primary_listing", return_value={}):
            return svc, mc.build_market_calibration(svc, "US")

    def test_premium_is_equity_return_minus_risk_free(self) -> None:
        svc, out = self._build()
        self.assertEqual(out["schema"], "market_calibration.v2")
        self.assertEqual(out["status"], "SOLVED", out)
        self.assertAlmostEqual(out["implied_return"], 0.08, places=5)
        legs = [mc.constituent_leg(row) for row in svc.rows.values()]
        expected_ke = equity_return_from_enterprise_return(out["implied_return"], legs)
        self.assertAlmostEqual(out["implied_equity_return"], expected_ke, places=10)
        self.assertAlmostEqual(out["implied_erp"], expected_ke - 0.04, places=10)
        # 有负债时股东要求的回报高于整家公司的回报，溢价比旧算法（8% − 4%）高
        self.assertGreater(out["implied_erp"], out["implied_return"] - 0.04 + 0.001)

    def test_old_schema_premium_is_not_used(self) -> None:
        old = {"schema": "market_calibration.v1", "status": "SOLVED", "implied_erp": 0.03}
        self.assertIsNone(mc.usable_implied_erp(old))
        self.assertEqual(mc.usable_implied_erp(dict(old, schema=mc.SCHEMA)), 0.03)

    def test_leg_needs_debt_and_cost(self) -> None:
        row = _valued((1.0,), 100.0, 20.0, 10.0, 4.0)
        self.assertEqual(mc.constituent_leg(row), CapitalLeg(100.0, 20.0, 0.04))
        row["capital_cost_wacc"] = {}
        self.assertIsNone(mc.constituent_leg(row))


if __name__ == "__main__":
    unittest.main()

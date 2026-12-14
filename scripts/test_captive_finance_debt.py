# -*- coding: utf-8 -*-
"""旗下金融子公司（GM Financial）的借款不计入净负债，金融资产净投入同口径从自由现金流里扣。"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines import company_facts_normalizer as cfn  # noqa: E402
from financial_core.engines.valuation_params import load_valuation_params  # noqa: E402

REG = json.loads((ROOT / "config" / "captive_finance_debt.json").read_text(encoding="utf-8"))


def _table(debt=131_574_000_000.0, fcf=14_398_000_000.0):
    return {
        "source_filing": "SEC EDGAR 10-K (accn: 0001467858-26-000013)",
        "period_end": "2025-12-31",
        "reporting_currency": "USD",
        "revenue": 185_528_000_000.0,
        "net_income": 1_949_000_000.0,
        "total_assets": 281_284_000_000.0,
        "total_liabilities": 218_116_000_000.0,
        "stockholders_equity": 63_168_000_000.0,
        "cash": 20_134_000_000.0,
        "total_debt": debt,
        "free_cash_flow": fcf,
        "shares": 910_000_000.0,
    }


def _build(ticker, table, params=None):
    with tempfile.TemporaryDirectory() as tmp:
        ctx = patch.object(cfn, "load_valuation_params", return_value=params) if params is not None else None
        if ctx:
            ctx.start()
        try:
            return cfn.build_normalized_company_facts(
                ticker=ticker, market="US", display_currency="USD",
                raw_table=table, dossier=None, cur_price=84.13, quotes_map={}, data_dir=Path(tmp),
            )
        finally:
            if ctx:
                ctx.stop()


def _params(on):
    base = load_valuation_params()
    return dict(base, capital_structure=dict(base.get("capital_structure") or {}, exclude_captive_finance_debt=on))


class CaptiveFinanceDebtTests(unittest.TestCase):
    def test_registry_matches_filing_excerpt(self):
        gm = REG["companies"]["GM"]
        self.assertEqual(gm["finance_debt"], (35_012 + 79_018) * 1_000_000)
        self.assertEqual(gm["industrial_debt"], (656 + 15_591) * 1_000_000)
        net_invest = -36_745 + 35_109 + 2_005 - 15_793 + 10_095
        debt_change = (35_012 + 79_018) - (37_291 + 76_973)
        self.assertEqual(gm["finance_cash_flow_adjustment"], (net_invest + debt_change) * 1_000_000)
        self.assertIn("10-K", gm["source"])
        self.assertTrue((ROOT / "data" / "browser-search" / "sec-captive-finance-reviewed-20261214.json").exists())

    def test_gm_debt_and_fcf_adjusted(self):
        nf = _build("GM", _table())
        self.assertAlmostEqual(nf.total_debt, 131_574_000_000.0 - 114_030_000_000.0, delta=1)
        self.assertAlmostEqual(nf.free_cash_flow, 14_398_000_000.0 - 5_563_000_000.0, delta=1)
        self.assertLess(nf.net_debt, 0)

    def test_skip_when_debt_basis_differs(self):
        nf = _build("GM", _table(debt=20_000_000_000.0))
        self.assertAlmostEqual(nf.total_debt, 20_000_000_000.0, delta=1)
        self.assertAlmostEqual(nf.free_cash_flow, 14_398_000_000.0, delta=1)

    def test_unregistered_and_switch_off(self):
        self.assertAlmostEqual(_build("TSLA", _table()).total_debt, 131_574_000_000.0, delta=1)
        nf = _build("GM", _table(), params=_params(False))
        self.assertAlmostEqual(nf.total_debt, 131_574_000_000.0, delta=1)
        self.assertAlmostEqual(nf.free_cash_flow, 14_398_000_000.0, delta=1)

    def test_config_default_on(self):
        self.assertTrue(load_valuation_params()["capital_structure"]["exclude_captive_finance_debt"])


if __name__ == "__main__":
    unittest.main()

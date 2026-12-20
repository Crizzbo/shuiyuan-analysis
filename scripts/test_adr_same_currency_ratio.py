# -*- coding: utf-8 -*-
"""在美上市境外公司（20-F/40-F）换股比例：财报已用美元时也按登记比例折股，未登记的不估值。"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines import company_facts_normalizer as cfn  # noqa: E402
from financial_core.engines.adr_fx_normalizer import same_currency_adr_share_ratio  # noqa: E402
from financial_core.engines.valuation_params import load_valuation_params  # noqa: E402
from financial_reporting.terminal_mixins._common import detect_sec_adr_share_mismatch  # noqa: E402


def _table(source: str = "SEC EDGAR 20-F (accn: 0000000000-26-000001)", shares: float = 17_000_000_000.0):
    return {
        "source_filing": source,
        "period_end": "2025-12-31",
        "reporting_currency": "USD",
        "revenue": 60_000_000_000.0,
        "net_income": 20_000_000_000.0,
        "total_assets": 3_000_000_000_000.0,
        "total_liabilities": 2_800_000_000_000.0,
        "stockholders_equity": 200_000_000_000.0,
        "cash": 250_000_000_000.0,
        "shares": shares,
    }


def _build(ticker: str, table, params=None):
    with tempfile.TemporaryDirectory() as tmp:
        ctx = patch.object(cfn, "load_valuation_params", return_value=params) if params is not None else None
        if ctx:
            ctx.start()
        try:
            return cfn.build_normalized_company_facts(
                ticker=ticker, market="US", display_currency="USD",
                raw_table=table, dossier=None, cur_price=60.0, quotes_map={}, data_dir=Path(tmp),
            )
        finally:
            if ctx:
                ctx.stop()


def _params(**adr):
    base = load_valuation_params()
    return dict(base, adr=dict(base.get("adr") or {}, **adr))


class SameCurrencyRatioTests(unittest.TestCase):
    def test_registry_lookup(self):
        data_dir = Path(tempfile.gettempdir())
        self.assertEqual(same_currency_adr_share_ratio("HSBC", "USD", data_dir), 5.0)
        self.assertEqual(same_currency_adr_share_ratio("BHP", "USD", data_dir), 2.0)
        self.assertIsNone(same_currency_adr_share_ratio("HSBC", "EUR", data_dir))
        self.assertIsNone(same_currency_adr_share_ratio("ZZZQ", "USD", data_dir))

    def test_usd_reporter_shares_folded_into_adrs(self):
        nf = _build("HSBC", _table())
        self.assertAlmostEqual(nf.diluted_shares, 17_000_000_000.0 / 5, delta=1)
        self.assertEqual(nf.shares_ratio, 5.0)
        self.assertFalse(nf.adr_ratio_unregistered)
        self.assertIsNone(nf.adr_currency_blocked)

    def test_ratio_one_leaves_shares(self):
        nf = _build("AZN", _table(shares=1_550_000_000.0))
        self.assertAlmostEqual(nf.diluted_shares, 1_550_000_000.0, delta=1)
        self.assertEqual(nf.shares_ratio, 1.0)

    def test_switch_off_keeps_old_behaviour(self):
        nf = _build("HSBC", _table(), params=_params(apply_same_currency_ratio=False))
        self.assertAlmostEqual(nf.diluted_shares, 17_000_000_000.0, delta=1)
        self.assertEqual(nf.shares_ratio, 1.0)

    def test_unregistered_foreign_filer_flagged(self):
        self.assertTrue(_build("ZZZQ", _table()).adr_ratio_unregistered)
        self.assertTrue(_build("ZZZQ", _table(source="SEC EDGAR 40-F (accn: 1)")).adr_ratio_unregistered)

    def test_otc_ordinary_and_domestic_not_flagged(self):
        self.assertFalse(_build("HBCYF", _table()).adr_ratio_unregistered)
        self.assertFalse(_build("ZZZQ", _table(source="SEC EDGAR 10-K (accn: 1)")).adr_ratio_unregistered)

    def test_block_switch_off(self):
        nf = _build("ZZZQ", _table(), params=_params(block_unregistered_foreign_filers=False))
        self.assertFalse(nf.adr_ratio_unregistered)

    def test_config_defaults(self):
        adr = load_valuation_params()["adr"]
        self.assertTrue(adr["apply_same_currency_ratio"])
        self.assertTrue(adr["block_unregistered_foreign_filers"])
        self.assertTrue(adr["share_check_financials_revenue_only"])


class NewRegistryEntriesTests(unittest.TestCase):
    """2026-12-14 按 20-F、40-F 封面补登的 8 家。"""

    def test_new_entries_ratio_and_source(self):
        from financial_core.engines.adr_fx_normalizer import lookup_adr_registry_entry
        data_dir = Path(tempfile.gettempdir())
        expected = {"AER": 1, "BN": 1, "TRI": 1, "NU": 1, "EQNR": 1, "MNDY": 1, "GLBE": 1, "PBR-A": 2, "PBR": 2}
        for tk, ratio in expected.items():
            meta = lookup_adr_registry_entry(tk, data_dir)
            self.assertIsNotNone(meta, tk)
            self.assertEqual(float(meta["ordinary_shares_per_adr"]), float(ratio), tk)
            self.assertTrue("20-F" in meta["source"] or "40-F" in meta["source"], tk)
            self.assertEqual(meta["reporting_currency"], "USD", tk)
            self.assertFalse(_build(tk, _table(shares=1_000_000_000.0)).adr_ratio_unregistered, tk)


class OtherShareClassTests(unittest.TestCase):
    """Petrobras 普通股与优先股同权，股数按合计再折成存托凭证份数。"""

    COMMON = 7_442_231_382.0
    PREF = 5_446_501_379.0

    def test_preferred_added_then_folded(self):
        nf = _build("PBR", _table(shares=self.COMMON))
        self.assertAlmostEqual(nf.diluted_shares, (self.COMMON + self.PREF) / 2, delta=1)
        nf_a = _build("PBR-A", _table(shares=self.COMMON))
        self.assertAlmostEqual(nf_a.diluted_shares, (self.COMMON + self.PREF) / 2, delta=1)

    def test_not_added_when_filing_already_has_total(self):
        nf = _build("PBR", _table(shares=self.COMMON + self.PREF))
        self.assertAlmostEqual(nf.diluted_shares, (self.COMMON + self.PREF) / 2, delta=1)

    def test_switch_off_keeps_common_only(self):
        nf = _build("PBR", _table(shares=self.COMMON), params=_params(add_registered_other_share_classes=False))
        self.assertAlmostEqual(nf.diluted_shares, self.COMMON / 2, delta=1)

    def test_config_default_on(self):
        self.assertTrue(load_valuation_params()["adr"]["add_registered_other_share_classes"])


class ShareMismatchCheckTests(unittest.TestCase):
    def test_bank_cash_above_market_cap_not_flagged(self):
        src = "SEC EDGAR 20-F (accn: 1)"
        mcap, cash, rev, fcf = 206e9, 250e9, 60e9, 150e9
        self.assertIsNotNone(detect_sec_adr_share_mismatch(src, mcap, cash, rev, fcf))
        self.assertIsNone(detect_sec_adr_share_mismatch(src, mcap, cash, rev, fcf, is_financial=True))

    def test_bank_revenue_still_checked(self):
        self.assertIsNotNone(detect_sec_adr_share_mismatch("SEC EDGAR 20-F (accn: 1)", 10e9, 1e9, 70e9, 1e9, is_financial=True))


if __name__ == "__main__":
    unittest.main()

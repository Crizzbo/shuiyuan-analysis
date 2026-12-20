# -*- coding: utf-8 -*-
"""支付平台（美客多）的现金流按公司披露的口径计，不把用户存款当成股东的钱；三家矿业公司换股比例已登记。"""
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
from financial_core.engines import sec_filing_capex_excerpts as ex  # noqa: E402
from financial_core.engines.valuation_params import load_valuation_params  # noqa: E402

MELI = json.loads((ROOT / "config" / "captive_finance_debt.json").read_text(encoding="utf-8"))["payment_platforms"]["MELI"]
M = 1_000_000.0


def _table(period="2026-09-30", revenue=38_523 * M, fcf=12_254 * M, debt=4_570 * M, source="SEC EDGAR 10-Q (accn: 0001099590-26-000029)"):
    return {
        "source_filing": source, "period_end": period, "reporting_currency": "USD", "revenue": revenue,
        "operating_income": 2_859 * M, "net_income": 1_890 * M, "total_assets": 57_254 * M,
        "total_liabilities": 49_054 * M, "stockholders_equity": 8_200 * M, "cash": 4_162 * M,
        "total_debt": debt, "free_cash_flow": fcf, "shares": 50_697_106.0,
    }


def _build(ticker, table):
    with tempfile.TemporaryDirectory() as tmp:
        return cfn.build_normalized_company_facts(
            ticker=ticker, market="US", display_currency="USD", raw_table=table, dossier=None,
            cur_price=1418.38, quotes_map={}, data_dir=Path(tmp),
        )


class PlatformFinanceBasisTests(unittest.TestCase):
    def test_registry_matches_filing_excerpt(self):
        # 最近四个季度 = 2025 全年 − 2025 前三季 + 2026 前三季（公司披露的调整后自由现金流与营收）
        self.assertEqual(MELI["adjusted_free_cash_flow"], (1_481 - 718 + 443) * M)
        self.assertEqual(MELI["revenue"], (28_893 - 20_134 + 29_764) * M)
        # 借款合计扣掉证券化借款（4,164）与存款凭证（2,109 + 974 + 36）
        self.assertEqual(MELI["corporate_debt"], (6_909 + 6_281 - 4_164 - 2_109 - 974 - 36) * M)
        self.assertTrue((ROOT / "data" / "browser-search" / "sec-platform-finance-reviewed-20261217.json").exists())

    def test_meli_cash_flow_and_debt_follow_company_disclosure(self):
        nf = _build("MELI", _table())
        self.assertAlmostEqual(nf.free_cash_flow, 1_206 * M, delta=1)
        self.assertAlmostEqual(nf.normalized_table["free_cash_flow"], 1_206 * M, delta=1)
        self.assertAlmostEqual(nf.total_debt, 5_907 * M, delta=1)
        self.assertAlmostEqual(nf.net_debt, (5_907 - 4_162) * M, delta=1)
        self.assertTrue(any("用户" in d and "2026-09-30" in d for d in nf.diagnostics))

    def test_next_quarter_keeps_the_ratio_and_says_it_is_stale(self):
        nf = _build("MELI", _table(period="2026-12-31", revenue=42_000 * M, fcf=15_000 * M, debt=9_000 * M))
        self.assertAlmostEqual(nf.free_cash_flow, 42_000 * M * 1_206 / 38_523, delta=2)
        self.assertTrue(any("尚未按" in d for d in nf.diagnostics))

    def test_other_companies_and_switch_off_unchanged(self):
        self.assertAlmostEqual(_build("AMZN", _table()).free_cash_flow, 12_254 * M, delta=1)
        base = load_valuation_params()
        off = dict(base, capital_structure=dict(base["capital_structure"], exclude_captive_finance_debt=False))
        with patch.object(cfn, "load_valuation_params", return_value=off):
            nf = _build("MELI", _table())
        self.assertAlmostEqual(nf.free_cash_flow, 12_254 * M, delta=1)
        self.assertAlmostEqual(nf.total_debt, 4_570 * M, delta=1)


class MinerShareRatioTests(unittest.TestCase):
    def test_three_miners_list_common_shares_directly(self):
        reg = json.loads((ROOT / "config" / "adr_ratio_registry.json").read_text(encoding="utf-8"))["entries"]
        for tk, accn in (("B", "0001193125-26-079253"), ("AEM", "0001104659-26-032153"), ("WPM", "0001193125-26-134908")):
            self.assertIn(accn, reg[tk]["source"], tk)
            table = _table(source=f"SEC EDGAR 40-F (accn: {accn})")
            nf = _build(tk, table)
            self.assertFalse(nf.adr_ratio_unregistered, tk)
            self.assertAlmostEqual(nf.diluted_shares, table["shares"], delta=1, msg=tk)

    def test_wheaton_stream_purchases_count_as_capex(self):
        fin = load_valuation_params()["financial_basis"]
        files, tol = fin["capex_filing_excerpt_files"], fin["capex_filing_excerpt_cfo_tolerance"]
        for year, cfo, capex, dep in ((2025, 1_904_981, 1_341_369, 305_167), (2024, 1_027_581, 628_234 + 26_981, 248_303),
                                      (2023, 750_809, 663_528 + 1_000 + 6_833, 215_926), (2022, 743_424, 151_929 + 1_500, 233_539),
                                      (2021, 845_145, 520_891 + 1_500 + 3_571, 256_685)):
            args = ("1323404", f"{year}-12-31", cfo * 1_000.0, files, tol)
            self.assertEqual(ex.capital_expenditure(*args), capex * 1_000)
            self.assertEqual(ex.depreciation(*args), dep * 1_000)
        # 经营现金流对不上就不用；没有摘录折旧的公司（康菲）返回 None
        self.assertIsNone(ex.depreciation("1323404", "2025-12-31", 1_000_000_000.0, files, tol))
        self.assertIsNone(ex.depreciation("1163165", "2025-12-31", 19_796_000_000.0, files, tol))


if __name__ == "__main__":
    unittest.main()

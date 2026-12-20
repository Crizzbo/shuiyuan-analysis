# -*- coding: utf-8 -*-
"""市场反推的公司去重与股本核对回归（估值参数 2026-12-06.4）：
- 主交易代码取 SEC company_tickers 名单里该公司（CIK）排在最前的代码；
- 市场反推每家公司只计一次：优先股、票据、其他股份类别、场外重复挂牌不计入并计数；
- 沿用年报时，年报股本与最新报告封面流通股相差超过 2 倍（拆股、合股、单位错误）改用封面数（BKNG 1 拆 25）。
只在项目 .cache 临时目录与内存数据上运行，不读写 data/。
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.sec_trailing_twelve_months import annual_shares_after_corporate_action  # noqa: E402
from financial_core.engines.valuation_params import load_valuation_params  # noqa: E402
from financial_reporting import market_calibration as mc  # noqa: E402
from financial_reporting.terminal_mixins._common import sec_primary_listing  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402

RULES = load_valuation_params()["financial_basis"]
# SEC 名单顺序：普通股在前，优先股与场外重复挂牌在后
SEC_TICKERS = {"0": {"cik_str": 37996, "ticker": "F", "title": "FORD"},
               "1": {"cik_str": 1652044, "ticker": "GOOGL", "title": "ALPHABET"},
               "2": {"cik_str": 1497645, "ticker": "INN", "title": "SUMMIT HOTEL"},
               "3": {"cik_str": 37996, "ticker": "F-PB", "title": "FORD"},
               "4": {"cik_str": 1652044, "ticker": "GOOG", "title": "ALPHABET"},
               "5": {"cik_str": 1497645, "ticker": "INN-PE", "title": "SUMMIT HOTEL"}}


def _valued():
    return {"valuation_model": "MULTISTAGE_FCFF_DCF",
            "underlying_facts": {"filing_provenance": "SEC_EDGAR_COMPANYFACTS", "net_debt": 50.0, "market_equity": 2000.0,
                                 "market_debt": 150.0, "risk_free_rate": 0.04},
            "capital_cost_wacc": {"after_tax_cost_of_debt_pct": 3.8},
            "valuation_corridor": {"base_fair_value": {"terminal_growth_pct": 2.5,
                                                       "forecast": [{"cash_flow": 100.0}, {"cash_flow": 120.0}]}}}


class _Svc:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self.valued = []

    def _read_latest_raw_quotes(self):
        quotes = {t: {"is_valid": True, "market": "US", "price": 10.0, "timestamp_iso": "2026-12-04T21:00:00Z"}
                  for t in ("F", "F-PB", "GOOGL", "GOOG", "INN-PE", "NVDA")}
        return quotes, "2026-12-04T21:00:00Z"

    def auto_calculate_company_valuation(self, ticker, **_kw):
        self.valued.append(ticker)
        return 200, {"ok": True, "data": _valued()}


class TestPrimaryListing(unittest.TestCase):
    def setUp(self):
        self.dir = project_temp(self, "listing_")
        (self.dir / "universe").mkdir()
        (self.dir / "universe" / "sec_company_tickers.json").write_text(json.dumps(SEC_TICKERS), encoding="utf-8")

    def test_first_listed_ticker_is_primary(self):
        primary = sec_primary_listing(self.dir)
        self.assertEqual({t: primary[t] for t in ("F", "F-PB", "GOOG", "GOOGL", "INN-PE")},
                         {"F": "F", "F-PB": "F", "GOOG": "GOOGL", "GOOGL": "GOOGL", "INN-PE": "INN"})

    def test_calibration_counts_each_company_once(self):
        svc = _Svc(self.dir)
        with patch("financial_reporting.terminal_mixins._common.resolve_empirical_risk_profile", return_value={}):
            out = mc.build_market_calibration(svc, "US")
        # F-PB、GOOG、INN-PE 不计入；INN 普通股没有行情时整家公司不计，不拿优先股顶替；名单外的 NVDA 照常计入
        self.assertEqual(sorted(svc.valued), ["F", "GOOGL", "NVDA"])
        self.assertEqual((out["constituents"], out["excluded_secondary_listings"]), (3, 3))


def _facts(cover_rows):
    return {"facts": {"dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": cover_rows}}}}}


ANNUAL = {"period": "2025-12-31", "shares": 32_639_000.0}


class TestAnnualSharesAfterCorporateAction(unittest.TestCase):
    def test_split_after_annual_uses_latest_cover(self):
        facts = _facts([
            {"end": "2026-02-10", "val": 31_673_346.0, "form": "10-K", "filed": "2026-02-18"},
            {"end": "2026-04-20", "val": 774_878_436.0, "form": "10-Q", "filed": "2026-04-28"},
            {"end": "2026-07-27", "val": 751_380_500.0, "form": "10-Q", "filed": "2026-08-04"},
        ])
        shares, note = annual_shares_after_corporate_action(facts, ANNUAL, RULES)
        self.assertEqual(shares, 751_380_500.0)
        self.assertIn("拆股", note)
        self.assertIn("2026-07-27", note)

    def test_no_change_when_close_or_missing(self):
        close = _facts([{"end": "2026-07-27", "val": 31_000_000.0, "form": "10-Q", "filed": "2026-08-04"}])
        before_annual = _facts([{"end": "2025-10-20", "val": 800_000_000.0, "form": "10-Q", "filed": "2025-10-28"}])
        for facts in (close, before_annual, {"facts": {}}):
            self.assertEqual(annual_shares_after_corporate_action(facts, ANNUAL, RULES), (None, None))
        self.assertEqual(annual_shares_after_corporate_action(close, {"period": "2025-12-31"}, RULES), (None, None))


class TestConfig(unittest.TestCase):
    def test_version(self):
        self.assertGreaterEqual(load_valuation_params()["version"], "2026-12-06.4")


if __name__ == "__main__":
    unittest.main()

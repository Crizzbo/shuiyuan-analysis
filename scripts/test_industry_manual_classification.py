# -*- coding: utf-8 -*-
"""手工行业归类与“本行业不比毛利率”（2026-12-14，用户选定）。

- 底账没有官方行业代码、但已下载年报的公司按主营手工归类（config/industry_manual_classification.json），
  配置写明是手工归类；公司页按它归行业，行业成员名单把它排在官方归类之后；
- 知识库样本按同行排除配置剔除不可比的公司（如半导体行业里的太阳能公司）；
- 银行、保险、资管、公用事业、运输、电信、油服不比毛利率：知识库不重算区间，行业卡、对标、研报都写原因。
只用内存数据，不读写 data/。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from financial_core.engines.industry_taxonomy_bridge import IndustryTaxonomyBridge as Bridge  # noqa: E402
import refresh_industry_benchmarks as rib  # noqa: E402

MANUAL = json.loads((ROOT / "config" / "industry_manual_classification.json").read_text(encoding="utf-8"))
EXCL = json.loads((ROOT / "config" / "industry_peer_exclusions.json").read_text(encoding="utf-8"))
SEVEN = ("banks", "insurance", "asset_management", "regulated_utilities", "transport_logistics", "telecom", "energy_services")


class _ResetCaches(unittest.TestCase):
    def setUp(self) -> None:
        self._saved = (Bridge._MANUAL_CACHE, Bridge._INDUSTRY_TICKERS_CACHE, Bridge._UNIVERSE_META_CACHE)

    def tearDown(self) -> None:
        Bridge._MANUAL_CACHE, Bridge._INDUSTRY_TICKERS_CACHE, Bridge._UNIVERSE_META_CACHE = self._saved


class TestManualConfig(unittest.TestCase):
    def test_config_says_it_is_manual(self) -> None:
        self.assertIn("手工", MANUAL["说明"])
        self.assertIn("不是官方行业代码", MANUAL["说明"])
        self.assertTrue(MANUAL["enabled"])

    def test_every_ticker_has_one_known_industry(self) -> None:
        seen = []
        for ind_id, tickers in MANUAL["industries"].items():
            self.assertIn(ind_id, Bridge._RECORDS)
            seen.extend(tickers)
        self.assertEqual(len(seen), len(set(seen)))
        self.assertFalse(set(seen) & set(Bridge._EXPLICIT_TICKER_MAP))


class TestCompanyPageIndustry(_ResetCaches):
    def test_manual_classification_wins_over_keyword_guess(self) -> None:
        b = Bridge()
        for tk, ind in (("LNG", "midstream"), ("ENPH", "capital_goods"), ("ALNY", "biotech"),
                        ("TXG", "medical_devices"), ("AZN", "pharma"), ("BHP", "mining")):
            self.assertEqual(b.resolve_industry_from_ticker_or_sector(tk, "").industry_id, ind, tk)

    def test_switch_off_restores_official_only(self) -> None:
        Bridge._MANUAL_CACHE = None
        with mock.patch("financial_core.engines.industry_taxonomy_bridge.json.loads", return_value={"enabled": False}):
            self.assertEqual(Bridge.get_manual_classification(), {})


class TestJapanReitsAndNewCompanies(unittest.TestCase):
    """2026-12-14.3：东证 J-REIT 按市场区分归房地产信托，基础设施基金除外；派拉蒙天舞归媒体娱乐."""

    def setUp(self) -> None:
        self._saved = (Bridge._JPX_REIT_CACHE, Bridge._MANUAL_CACHE)

    def tearDown(self) -> None:
        Bridge._JPX_REIT_CACHE, Bridge._MANUAL_CACHE = self._saved

    def test_config_explains_rule_and_source(self) -> None:
        cfg = MANUAL["jpx_reit_segment"]
        self.assertTrue(cfg["enabled"])
        self.assertIn("インフラ", cfg["exclude_name_keywords"])
        self.assertIn("jpx_company_tickers.json", cfg["说明"])
        self.assertIn("enabled 设为 false", cfg["说明"])

    def test_reits_resolve_and_infra_funds_do_not(self) -> None:
        Bridge._JPX_REIT_CACHE = None
        b = Bridge()
        self.assertEqual(b.resolve_industry_from_ticker_or_sector("TYO:8951", "").industry_id, "equity_reit")
        self.assertEqual(b.resolve_industry_from_ticker_or_sector("8951", "").industry_id, "equity_reit")
        self.assertNotEqual(b.resolve_industry_from_ticker_or_sector("TYO:9282", "").industry_id, "equity_reit")
        self.assertGreaterEqual(len(Bridge.get_jpx_reit_codes()), 50)

    def test_switch_off_restores_general(self) -> None:
        Bridge._JPX_REIT_CACHE = None
        real = json.loads
        def fake(text, *a, **k):
            d = real(text, *a, **k)
            if isinstance(d, dict) and "jpx_reit_segment" in d:
                d = {**d, "jpx_reit_segment": {**d["jpx_reit_segment"], "enabled": False}}
            return d
        with mock.patch("financial_core.engines.industry_taxonomy_bridge.json.loads", side_effect=fake):
            self.assertEqual(Bridge.get_jpx_reit_codes(), frozenset())

    def test_paramount_skydance_is_media(self) -> None:
        b = Bridge()
        for tk in ("PSKY", "SKYD"):
            self.assertEqual(b.resolve_industry_from_ticker_or_sector(tk, "").industry_id, "media_entertainment", tk)


class TestMembership(_ResetCaches):
    def test_unlabelled_but_classified_tickers_join_after_official(self) -> None:
        Bridge._MANUAL_CACHE = {"AZN": "pharma", "ZZZ": "pharma"}
        Bridge._INDUSTRY_TICKERS_CACHE = None
        Bridge._UNIVERSE_META_CACHE = {"LLY": ("Health Care", "GICS:Pharmaceuticals", ""), "AZN": ("", "", ""),
                                       "NVO": ("", "", "")}
        with mock.patch.object(Bridge, "_get_universe_meta", return_value=("", "", "")):
            rows = Bridge().get_representative_tickers("pharma", limit=None)
        self.assertEqual(rows[-2:], ["AZN", "NVO"])  # 手工归类与固定名单都排在官方归类之后
        self.assertNotIn("ZZZ", rows)  # 底账里没有的代码不加


class TestSamplesFollowPeerExclusions(unittest.TestCase):
    def test_excluded_ticker_and_name_keyword_are_left_out(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sec = Path(tmp) / "official_filings" / "sec"
            sec.mkdir(parents=True)
            names = {1: "NVIDIA CORP", 2: "FIRST SOLAR, INC.", 3: "SOLAREDGE"}
            for cik, name in names.items():
                (sec / f"CIK{cik:010d}.json").write_text(json.dumps({"entityName": name}), encoding="utf-8")
            facts = SimpleNamespace(revenue=100.0, cost_of_revenue=40.0, inventory=10.0, fiscal_year=2025)
            with mock.patch("financial_reporting.terminal_mixins._common.sec_size_rank", return_value={"NVDA": 1, "FSLR": 2, "SEDG": 3}), \
                 mock.patch("financial_reporting.terminal_mixins._common.sec_ticker_cik", return_value={"NVDA": 1, "FSLR": 2, "SEDG": 3}), \
                 mock.patch.object(Bridge, "get_representative_tickers", return_value=["NVDA", "FSLR", "SEDG"]), \
                 mock.patch("financial_core.engines.sec_edgar_collector.OfficialSecEdgarCollector.extract_aligned_financial_facts", return_value=facts):
                all_rows = rib.collect_samples(Path(tmp), "semiconductors", 25)
                kept = rib.collect_samples(Path(tmp), "semiconductors", 25,
                                           {"tickers": ["SEDG"], "name_keywords": ["solar"]})
        self.assertEqual([r["ticker"] for r in all_rows], ["NVDA", "FSLR", "SEDG"])
        self.assertEqual([r["ticker"] for r in kept], ["NVDA"])

    def test_semiconductor_exclusions_are_configured(self) -> None:
        self.assertIn("FSLR", EXCL["industries"]["semiconductors"]["tickers"])


class TestSevenIndustriesDoNotCompareGrossMargin(unittest.TestCase):
    def test_config(self) -> None:
        na = EXCL["gross_margin_not_applicable"]["industries"]
        omit = EXCL["peer_metrics"]["omit_by_industry"]
        for ind in SEVEN:
            self.assertIn("毛利率不适用", na[ind], ind)
            self.assertIn("gross_margin_pct", omit[ind], ind)
            self.assertEqual(Bridge.gross_margin_not_applicable_reason(ind), na[ind])
        self.assertIsNone(Bridge.gross_margin_not_applicable_reason("semiconductors"))

    def test_knowledge_band_is_not_recomputed(self) -> None:
        profile = {"economic_structure": {"typical_cogs_ratio": 0.7, "typical_markup_ratio": 1.1, "typical_gross_margin_range": [0.25, 0.4]},
                   "financial_guardrails": {"dio_healthy_days": 0.0, "dio_warning_days": 0.0}}
        rows = [{"ticker": f"T{i}", "fiscal_year": 2025, "gross_margin_pct": 60.0 + i, "dio_days": None} for i in range(10)]
        new = rib.compute_update(profile, rows, EXCL["knowledge_benchmarks"], "2026-12-14", "原因")
        self.assertEqual(new["economic_structure"]["typical_gross_margin_range"], [0.25, 0.4])
        gm = new["benchmark_source"]["gross_margin"]
        self.assertFalse(gm["verified"])
        self.assertTrue(gm["not_applicable"])
        self.assertEqual(gm["basis_zh"], "本行业不比毛利率：原因")

    def test_reading_says_not_applicable(self) -> None:
        from financial_core.stock_analysis.readings import industry_gross_margin
        rule = SimpleNamespace(id="industry_gross_margin", group="g", label="行业毛利率", unit="%")
        pack = SimpleNamespace(industry=SimpleNamespace(mapped=True, gross_margin_range=(0.25, 0.4),
                                                       gross_margin_not_applicable_reason="原因"))
        reading = industry_gross_margin(pack, rule, None)
        self.assertEqual(reading.state.name, "NOT_APPLICABLE")
        self.assertIn("本行业不比毛利率", reading.explanation)

    def test_company_page_verdict_and_no_band(self) -> None:
        from financial_reporting.terminal_mixins._common import build_industry_peers_and_benchmark
        ind = SimpleNamespace(industry_id="telecom", industry_name_zh="电信", representative_tickers=(),
                              economic_structure={"typical_gross_margin_range_pct": [25.0, 40.0]}, financial_guardrails={})
        _, bench = build_industry_peers_and_benchmark(SimpleNamespace(data_dir=ROOT / ".cache"), "TEST", "US", ind, 100.0, 60.0, None)
        self.assertEqual(bench["gross_margin_status"], "NOT_APPLICABLE")
        self.assertIsNone(bench["industry_gross_margin_range_pct"])


if __name__ == "__main__":
    unittest.main()

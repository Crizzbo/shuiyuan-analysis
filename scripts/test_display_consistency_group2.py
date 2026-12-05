# -*- coding: utf-8 -*-
"""页面口径一致性回归（第二组）：
- 公司家数与财报覆盖率由同一入口按底账计算，分母是美股公司数；
- 同行列表剔除场外挂牌、同一公司多代码与行业排除配置里不可比的公司；
- 请求耗时给中位数与 95% 分位，不被少数冷启动重计算拉偏；
- 精选档案文字引用的财年早于最新年报时明确提示；
- 日报安全买入价不低于悲观底价。
全部使用临时目录与内存数据，不读写真实 data/。
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_reporting.ai_research_agent import AIEngineAdapter  # noqa: E402
from financial_reporting.terminal_mixins import _common  # noqa: E402
from scripts import daily_briefing_input as dbi  # noqa: E402
from scripts.serve_watersource_terminal import WatersourceHTTPServer  # noqa: E402


def _write(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


class TestUniverseCounts(unittest.TestCase):
    def test_coverage_uses_company_denominator(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            # 3 个代码、2 家公司（第 0、1 个代码同属一家）
            _write(d / "universe" / "sec_company_tickers.json", {
                "0": {"cik_str": 1, "ticker": "AAA"},
                "1": {"cik_str": 1, "ticker": "AAA.B"},
                "2": {"cik_str": 2, "ticker": "BBB"},
            })
            _write(d / "universe" / "jpx_company_tickers.json", [{"code": "7203"}, {"code": "6758"}])
            # 已归档 2 份财报，其中 1 份的公司不在标的池里
            _write(d / "official_filings" / "sec" / "CIK0000000001.json", {})
            _write(d / "official_filings" / "sec" / "CIK0000000999.json", {})
            uc = _common.universe_counts(d)
        self.assertEqual(uc["us_tickers"], 3)
        self.assertEqual(uc["us_companies"], 2)
        self.assertEqual(uc["jp_companies"], 2)
        self.assertEqual(uc["total_tickers"], 5)
        self.assertEqual(uc["us_filing_files"], 2)
        self.assertEqual(uc["us_filings_covered"], 1)
        self.assertEqual(uc["us_filings_coverage_pct"], 50.0)


class TestPeerFiltering(unittest.TestCase):
    def test_otc_duplicate_and_excluded_companies_removed(self):
        universe = [
            {"ticker": "NVDA", "company_name": "NVIDIA", "has_sec_filing": True},
            {"ticker": "AMD", "company_name": "Advanced Micro Devices", "has_sec_filing": True},
            {"ticker": "ATEYY", "company_name": "Advantest ADR", "has_sec_filing": True},
            {"ticker": "ADTTF", "company_name": "Advantest", "has_sec_filing": True},
            {"ticker": "FSLR", "company_name": "First Solar", "has_sec_filing": True},
            {"ticker": "XSOL", "company_name": "X Solar Power Corp", "has_sec_filing": True},
            {"ticker": "INTC", "company_name": "Intel", "has_sec_filing": True},
            {"ticker": "INTC.W", "company_name": "Intel when-issued", "has_sec_filing": False},
        ]
        registry = {"records": {
            "NVDA": {"cik": "1", "exchanges": ["Nasdaq"]},
            "AMD": {"cik": "2", "exchanges": ["Nasdaq"]},
            "ATEYY": {"cik": "3", "exchanges": ["OTC"]},
            "ADTTF": {"cik": "3", "exchanges": ["OTC"]},
            "FSLR": {"cik": "4", "exchanges": ["Nasdaq"]},
            "XSOL": {"cik": "5", "exchanges": ["NYSE"]},
            "INTC": {"cik": "6", "exchanges": ["Nasdaq"]},
            "INTC.W": {"cik": "6", "exchanges": ["Nasdaq"]},
        }}
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            _write(d / "universe" / "sec_sic_registry.json", registry)
            svc = SimpleNamespace(data_dir=d, _get_full_universe_index=lambda: universe)
            ind_rep = SimpleNamespace(industry_id="semiconductors", representative_tickers=("AMD", "INTC"),
                                      economic_structure={}, financial_guardrails={})
            with mock.patch(
                "financial_core.engines.industry_taxonomy_bridge.IndustryTaxonomyBridge.get_representative_tickers",
                return_value=[u["ticker"] for u in universe],
            ):
                peers, _ = _common.build_industry_peers_and_benchmark(svc, "NVDA", "US", ind_rep, None, None, None)
        self.assertEqual(sorted(p["ticker"] for p in peers), ["AMD", "INTC"])


class TestLatencyMetrics(unittest.TestCase):
    def test_median_not_skewed_by_cold_requests(self):
        srv = object.__new__(WatersourceHTTPServer)
        import threading
        from collections import deque
        srv._metrics_lock = threading.Lock()
        srv._requests_total = 0
        srv._errors_5xx = 0
        srv._latency_ms_sum = 0.0
        srv._recent_latencies_ms = deque(maxlen=500)
        for _ in range(95):
            srv.record_request(200, 20.0)
        for _ in range(5):
            srv.record_request(200, 60000.0)
        snap = srv.metrics_snapshot()
        metrics = snap.get("http_metrics", snap)
        self.assertEqual(metrics["median_latency_ms"], 20.0)
        self.assertGreater(metrics["p95_latency_ms"], 20.0)
        self.assertGreater(metrics["avg_latency_ms"], 1000.0)


class TestNarrativeBasisNotice(unittest.TestCase):
    analysis = {"revenue_mix": "FY2024 营业收入 609.22 亿美元，FY2025 增速 87%"}

    def test_stale_text_flagged(self):
        notice = AIEngineAdapter.narrative_basis_notice(self.analysis, {"fiscal_year": 2026, "period": "2026-01-25"})
        self.assertEqual(notice["cited_fiscal_year"], 2025)
        self.assertEqual(notice["latest_fiscal_year"], 2026)
        self.assertIn("FY2026", notice["text"])
        self.assertIn("2026-01-25", notice["text"])

    def test_current_or_unknown_not_flagged(self):
        self.assertIsNone(AIEngineAdapter.narrative_basis_notice(self.analysis, {"fiscal_year": 2025}))
        self.assertIsNone(AIEngineAdapter.narrative_basis_notice(self.analysis, {"fiscal_year": None}))
        self.assertIsNone(AIEngineAdapter.narrative_basis_notice({"revenue_mix": "无年份"}, {"fiscal_year": 2026}))


class TestSafeEntryNotBelowFloor(unittest.TestCase):
    @staticmethod
    def _snap(floor_ratio: float):
        def sc(v):
            return {"value_per_share": v, "discount_rate_pct": 9.0, "terminal_growth_pct": 2.5,
                    "growth_rates_pct": [5.0], "revenue_growth_pct": [5.0]}
        return {
            "ticker": "TTT", "market": "US",
            "quote": {"price": 400.0, "timestamp_iso": "2026-12-04T21:00:00+00:00", "source_file": "x.json"},
            "valuation": {
                "company_name": "T", "valuation_model_zh": "三阶段现金流折现", "industry_name_zh": "汽车",
                "capital_cost_wacc": {"growth_basis": "OFFICIAL_BASE_RATES"},
                "valuation_corridor": {"conservative_floor": sc(100.0 * floor_ratio), "base_fair_value": sc(100.0),
                                       "optimistic_target": sc(130.0), "margin_of_safety_pct": -75.0},
                "underlying_facts": {"revenue": 1e10, "operating_income": 1e9, "source_filing": "10-K"},
            },
        }

    def test_floor_binds_when_pessimistic_case_is_mild(self):
        params = dbi.load_params()
        card = dbi.valuation_card(self._snap(0.84), params, None)
        self.assertAlmostEqual(card["_safe_entry"], 84.0)
        self.assertIn("悲观情景价值", card["margin_of_safety_trigger"])

    def test_discount_binds_when_pessimistic_case_is_deep(self):
        params = dbi.load_params()
        card = dbi.valuation_card(self._snap(0.6), params, None)
        self.assertAlmostEqual(card["_safe_entry"], 100.0 * (1 - params["cards"]["safe_entry_margin"]))
        self.assertIn("中性公允价打", card["margin_of_safety_trigger"])


if __name__ == "__main__":
    unittest.main()

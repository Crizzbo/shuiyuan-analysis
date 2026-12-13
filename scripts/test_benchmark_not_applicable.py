# -*- coding: utf-8 -*-
"""行业归类修正与“无合适基准”回归（同行排除配置 2026-12-06.1）：
- IONQ（量子计算机整机）按科技硬件、软银 9984（投资控股）按资产管理对比；
- IREN（比特币挖矿与算力租赁）、MSTR（持有比特币）保留官方登记的金融服务归类，但不做行业对比、不列同行，
  日报不提示行业偏离；资产管理同行列表剔除这两家。
只用内存数据，不读写 data/。
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.industry_taxonomy_bridge import IndustryTaxonomyBridge  # noqa: E402
from financial_reporting.terminal_mixins._common import build_industry_peers_and_benchmark  # noqa: E402
from scripts import daily_briefing_input as dbi  # noqa: E402
from scripts.test_daily_briefing_and_settlement import snap  # noqa: E402

CONFIG = json.loads((ROOT / "config" / "industry_peer_exclusions.json").read_text(encoding="utf-8"))


class TestMapping(unittest.TestCase):
    def test_overrides(self):
        bridge = IndustryTaxonomyBridge()
        self.assertEqual(bridge.resolve_industry_from_ticker_or_sector("IONQ", "").industry_id, "hardware")
        self.assertEqual(bridge.resolve_industry_from_ticker_or_sector("9984", "").industry_id, "asset_management")


class _Svc:
    data_dir = ROOT / ".cache"


class TestNotApplicable(unittest.TestCase):
    def test_no_benchmark_and_no_peers(self):
        industry = SimpleNamespace(industry_id="asset_management", representative_tickers=(),
                                   economic_structure={"typical_gross_margin_range_pct": [35.0, 65.0]},
                                   financial_guardrails={})
        peers, bench = build_industry_peers_and_benchmark(_Svc(), "IREN", "US", industry, 500.0, 150.0, None)
        self.assertEqual(peers, [])
        self.assertEqual(bench["gross_margin_status"], "NOT_APPLICABLE")
        self.assertIn("比特币挖矿", bench["gross_margin_verdict"])
        self.assertIsNone(bench["actual_gross_margin_pct"])

    def test_briefing_silent(self):
        s = snap("MSTR", 100.0, 160.0)
        s["industry_benchmark"] = {"gross_margin_status": "NOT_APPLICABLE", "dio_status": None}
        self.assertIsNone(dbi.industry_deviation_note(s, dbi.load_params()))

    def test_config(self):
        self.assertGreaterEqual(CONFIG["version"], "2026-12-06.1")
        self.assertEqual(sorted(CONFIG["benchmark_not_applicable"]["tickers"]), ["IREN", "MSTR"])
        self.assertEqual(CONFIG["industries"]["asset_management"]["tickers"], ["IREN", "MSTR"])


if __name__ == "__main__":
    unittest.main()

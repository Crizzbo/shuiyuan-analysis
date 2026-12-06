# -*- coding: utf-8 -*-
"""日报行业偏离提示回归（日报参数 2026-12-06.3）：
- 毛利率比行业常态下沿低 5 个百分点以上、或库存周转超过行业警戒线：推荐卡与初筛体检“需复核”写明，只提示不拦截；
- 周期行业毛利、矿山工艺库存、营业成本未披露、差距不足 5 个百分点、旧快照没有行业对比：不提示；
- 快照一次读取公司页，同时记录风险探针与行业对比。
只用内存数据，不读写 data/。
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_reporting.analysis_snapshot import company_page_summary  # noqa: E402
from scripts import daily_briefing_input as dbi  # noqa: E402
from scripts.test_daily_briefing_and_settlement import build, snap  # noqa: E402

PARAMS = dbi.load_params()


def with_bench(ticker, price=100.0, base=160.0, **bench):
    s = snap(ticker, price, base)
    s["industry_benchmark"] = {"industry_id": "semiconductors", "industry_name_zh": "前沿半导体",
                               "industry_gross_margin_range_pct": [45.0, 65.0], "industry_dio_warning_days": 160.0,
                               "gross_margin_status": "WITHIN", "actual_gross_margin_pct": 50.0,
                               "dio_status": "HEALTHY", "actual_dio_days": 60.0, **bench}
    return s


class TestDeviationRules(unittest.TestCase):
    def test_notes(self):
        note = dbi.industry_deviation_note(with_bench("LOW", gross_margin_status="BELOW", actual_gross_margin_pct=38.0,
                                                      dio_status="WARNING", actual_dio_days=210.0), PARAMS)
        self.assertIn("毛利率 38.0%，低于前沿半导体常态下沿 45%", note)
        self.assertIn("库存周转 210 天，超过前沿半导体警戒线 160 天", note)
        self.assertIn("不拦截", note)
        self.assertIn("未经统计校准", note)

    def test_silent_cases(self):
        cases = {
            "small_gap": {"gross_margin_status": "BELOW", "actual_gross_margin_pct": 42.0},
            "cyclical": {"gross_margin_status": "CYCLICAL", "actual_gross_margin_pct": 20.0},
            "mine_inventory": {"dio_status": "PROCESS_INVENTORY", "actual_dio_days": 300.0},
            "undisclosed": {"gross_margin_status": "UNDISCLOSED", "actual_gross_margin_pct": None},
            "normal": {},
        }
        for name, bench in cases.items():
            self.assertIsNone(dbi.industry_deviation_note(with_bench(name.upper(), **bench), PARAMS), name)
        self.assertIsNone(dbi.industry_deviation_note(snap("OLD", 100.0, 160.0), PARAMS))  # 旧快照


class TestBriefingIntegration(unittest.TestCase):
    def test_card_keeps_recommendation_with_note(self):
        data = build([with_bench("SLOW", dio_status="WARNING", actual_dio_days=200.0)])
        self.assertEqual([c["ticker"] for c in data["recommended_stocks"]], ["SLOW"])  # 只提示，不拦截
        self.assertIn("库存周转 200 天", data["recommended_stocks"][0]["industry_note"])

    def test_screening_checkup_lists_deviation(self):
        pick = {"ticker": "LOW", "company_name": "Low Margin", "stage_zh": "观察池", "latest_price": 100.0,
                "pivot_price": None, "rs_rank": None}
        item = dbi.screening_checkup_item(
            pick, with_bench("LOW", gross_margin_status="BELOW", actual_gross_margin_pct=30.0), "US", PARAMS)
        self.assertTrue(any(f.startswith("行业对比：") for f in item["review_flags"]))


class _Svc:
    def get_company_analysis(self, ticker):
        return {"ok": True, "data": {
            "quantitative_probes": {},
            "industry_profile": {"industry_id": "mining", "industry_name_zh": "金属与采矿", "company_vs_industry": {
                "gross_margin_status": "CYCLICAL", "actual_gross_margin_pct": 64.3, "gross_margin_verdict": "长文本",
                "industry_gross_margin_range_pct": [25.0, 50.0], "dio_status": "PROCESS_INVENTORY",
                "actual_dio_days": 186.0, "industry_dio_warning_days": 95.0, "cost_of_revenue_basis": None}}}}


class TestSnapshotSummary(unittest.TestCase):
    def test_one_page_read_records_both(self):
        out = company_page_summary(_Svc(), "NEM")
        self.assertEqual(out["risk_probes"]["status"], "RECORDED")
        bench = out["industry_benchmark"]
        self.assertEqual((bench["industry_id"], bench["gross_margin_status"], bench["dio_status"]),
                         ("mining", "CYCLICAL", "PROCESS_INVENTORY"))
        self.assertNotIn("gross_margin_verdict", bench)  # 只记判断所需字段


class TestConfig(unittest.TestCase):
    def test_params(self):
        self.assertGreaterEqual(PARAMS["version"], "2026-12-06.3")
        self.assertEqual(PARAMS["industry_deviation"]["gross_margin_gap_points"], 5.0)


if __name__ == "__main__":
    unittest.main()

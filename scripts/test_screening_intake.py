# -*- coding: utf-8 -*-
"""初筛入选 → 估值体检回归（日报参数 2026-12-06.1）：
- 只取日线截至当日、主板挂牌、股价与成交额达标、不在核心名单的公司；基金不估值；
- 买点就绪优先，观察池只取相对强度达标的、按离突破价由近到远排，合计不超过上限，未入选原因如实计数；
- 收盘后流水线：写入选公司快照、缺财报登记补数清单；日报出体检一节，入选估值入账并标注，对账时单独统计；
- 有官方财报的去估值，没有的待补；
- 体检逐只说明趋势与估值，两者不一致时如实并列；低利润率的现金流折现结果提示复核。
只用内存数据与临时目录，不读写真实 data/。
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts import daily_briefing_input as dbi  # noqa: E402
from scripts import screening_intake as si  # noqa: E402

PARAMS = dbi.load_params()
RULE = PARAMS["screening_intake"]
DAY = "2026-12-04"


def _row(ticker, *, stage="Watchlist_Forming", rs=90.0, price=50.0, vol=1_000_000, day=DAY, cat="Growth_Equity", market="US"):
    return {"ticker": ticker, "market": market, "company_name": ticker, "decision_action": stage, "rs_rank": rs,
            "latest_price": price, "pivot_price": price * 1.05, "avg_vol_50d": vol, "input_last_date": day, "asset_category": cat}


LISTING = {t: {"cik": str(i), "exchanges": ["Nasdaq"]} for i, t in enumerate("ABCDEFGHIJKLMNOP", start=1)}
LISTING["OTCX"] = {"cik": "99", "exchanges": ["OTC"]}


class TestSelectIntake(unittest.TestCase):
    def test_filters_and_reasons(self):
        screening = {
            "pivot_ready_candidates": [_row("A", stage=si.PIVOT_READY, rs=70.0)],
            "watchlist_candidates": [
                _row("B", rs=99.0), _row("C", day="2026-12-03"), _row("D", cat="Broad_Or_Sector_ETF"),
                _row("CORE"), _row("OTCX"), _row("E", price=2.0, vol=50_000_000), _row("F", vol=100),
                _row("7203", market="JP", price=3000.0, vol=1_000_000),
            ],
        }
        out = si.select_intake(screening, "US", DAY, listing={**LISTING, "CORE": {"cik": "1", "exchanges": ["NYSE"]}},
                               core={"CORE"}, params=RULE)
        self.assertEqual([p["ticker"] for p in out["selected"]], ["A", "B"])  # 买点就绪排在相对强度更高的观察池之前
        self.assertEqual(out["selected"][0]["sibling_tickers"], ["CORE"])  # 测试登记里 CORE 与 A 同属一家公司
        self.assertEqual(out["selected"][0]["stage_zh"], "买点就绪")
        self.assertEqual(out["skipped"], {si.SKIP_STALE: 1, si.SKIP_FUND: 1, si.SKIP_CORE: 1, si.SKIP_NOT_LISTED: 1,
                                          si.SKIP_PRICE: 1, si.SKIP_TURNOVER: 1})

    def test_watchlist_ranked_by_distance_to_pivot_and_capped(self):
        rows = [{**_row(t, rs=90.0), "pivot_price": 50.0 * (1 + 0.01 * (i + 1))} for i, t in enumerate("BCDEFGHIJKLMNOP")]
        rows.append({**_row("A", rs=RULE["min_rs_rank"] - 1), "pivot_price": 50.0})  # 离突破价最近，但相对强度不足
        out = si.select_intake({"watchlist_candidates": rows}, "US", DAY, listing=LISTING, core=set(), params=RULE)
        picked = [p["ticker"] for p in out["selected"]]
        self.assertEqual(picked, list("BCDEFGHI")[: RULE["max_watchlist"]])  # 离突破价由近到远
        self.assertEqual(out["skipped"][si.SKIP_WEAK_RS], 1)
        self.assertEqual(out["skipped"][si.SKIP_OVER_LIMIT], 15 - RULE["max_watchlist"])

    def test_filing_split(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "CIK0000000001.json").write_text("{}", encoding="utf-8")
            picks = [{"ticker": "A"}, {"ticker": "B"}]
            self.assertEqual(si.split_by_filing(picks, "US", listing=LISTING, filings_dir=Path(tmp)),
                             {"has_filing": ["A"], "needs_filing": ["B"]})
            self.assertEqual(si.split_by_filing([{"ticker": "7203"}], "JP", listing=LISTING, filings_dir=Path(tmp)),
                             {"has_filing": [], "needs_filing": ["7203"]})


def _snap(price=120.0, op_inc=1e9, mode="DCF", corridor=True):
    def sc(v):
        return {"value_per_share": v, "discount_rate_pct": 9.0, "terminal_growth_pct": 2.5,
                "growth_rates_pct": [5.0], "revenue_growth_pct": [5.0]}
    return {
        "ticker": "TTT", "market": "US", "status": "VALUED",
        "quote": {"price": price, "timestamp_iso": "2026-12-04T21:00:00+00:00", "source_file": "x.json"},
        "valuation": {
            "company_name": "T Corp", "valuation_mode": mode, "valuation_model_zh": "模型", "industry_name_zh": "行业",
            "capital_cost_wacc": {"growth_basis": "OFFICIAL_BASE_RATES"},
            "valuation_corridor": ({"conservative_floor": sc(60.0), "base_fair_value": sc(100.0), "optimistic_target": sc(150.0),
                                    "margin_of_safety_pct": -20.0} if corridor else None),
            "underlying_facts": {"revenue": 1e10, "operating_income": op_inc, "source_filing": "10-K",
                                 "filing_provenance": "SEC_EDGAR_COMPANYFACTS"},
            "profitability_ratios": {"operating_margin_pct": -30.0}, "valuation_multiples": {"ev_to_sales": 12.34},
        },
    }


PICK = {"ticker": "TTT", "company_name": "TTT", "stage_zh": "买点就绪", "latest_price": 120.0, "pivot_price": 125.0, "rs_rank": 99.7}


class TestCheckup(unittest.TestCase):
    def test_trend_and_valuation_side_by_side(self):
        item = dbi.screening_checkup_item(PICK, _snap(), "US", PARAMS)
        self.assertEqual(item["rating"], "HOLD")
        self.assertEqual(item["verdict"], RULE["verdicts"]["HOLD"])
        self.assertIn("距突破价 $125.00 还差 +4.2%", item["trend"])
        self.assertIn("强于约 99%", item["trend"])  # 不写“强于 100%”
        self.assertIn("安全买入价 $75.00", item["valuation"])
        self.assertEqual(item["review_flags"], [])
        twin = dbi.screening_checkup_item({**PICK, "sibling_tickers": ["TTTB"]}, _snap(), "US", PARAMS)
        self.assertTrue(any("另有交易代码 TTTB" in f for f in twin["review_flags"]))

    def test_low_margin_flagged_and_relative_mode(self):
        low = dbi.screening_checkup_item(PICK, _snap(op_inc=5e7), "US", PARAMS)
        self.assertTrue(any("营业利润率仅 0.5%" in f for f in low["review_flags"]))
        rel = dbi.screening_checkup_item(PICK, _snap(mode="RELATIVE_MULTIPLES", corridor=False), "US", PARAMS)
        self.assertEqual(rel["verdict_code"], "RELATIVE")
        self.assertIn("企业价值约为营收的 12.3 倍", rel["valuation"])

    def test_missing_filing_and_summary_counts(self):
        intake = {"market": "US", "trading_date": DAY, "selected": [PICK, {**PICK, "ticker": "NOF"}],
                  "needs_filing": ["NOF"], "skipped": {si.SKIP_STALE: 3}}
        sec = dbi.screening_checkup(intake, {"TTT": _snap(price=160.0)}, PARAMS)
        self.assertEqual([i["verdict_code"] for i in sec["items"]], ["REDUCE", "NEEDS_FILING"])
        self.assertIn("超出乐观情景 1 只", sec["summary"])
        self.assertIn("缺官方财报 1 只", sec["summary"])
        self.assertIn("日线未更新到当日 3 只", sec["summary"])
        self.assertEqual(sec["needs_filing"], ["NOF"])


if __name__ == "__main__":
    unittest.main()


class TestPipelineWiring(unittest.TestCase):
    def test_run_intake_writes_snapshots_and_gap_manifest(self):
        from scripts.test_daily_briefing_and_settlement import snap as bsnap
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "screening").mkdir()
            (d / "screening" / "qualified_candidates.json").write_text(json.dumps({"watchlist_candidates": [
                _row("A", rs=95.0), _row("NOF", rs=95.0)]}), encoding="utf-8")
            (d / "official_filings" / "sec").mkdir(parents=True)
            (d / "official_filings" / "sec" / "CIK0000000001.json").write_text("{}", encoding="utf-8")
            listing = {"A": {"cik": "1", "exchanges": ["NYSE"]}, "NOF": {"cik": "2", "exchanges": ["Nasdaq"]}}
            written = []
            day_snap = {**bsnap("A", 50.0, 60.0), "trading_date": DAY}
            with mock.patch("financial_reporting.terminal_mixins._common.sec_listing_registry", return_value=listing), \
                    mock.patch("financial_reporting.analysis_snapshot.build_snapshot", return_value=day_snap), \
                    mock.patch("financial_reporting.analysis_snapshot.write_snapshot", side_effect=lambda _d, s: written.append(s["ticker"])):
                intake = si.run_intake(object(), "US", DAY, data_dir=d, params=PARAMS,
                                       gap_manifest_path=d / "browser-search" / "replenishment_tasks.json")
            manifest = json.loads((d / "browser-search" / "replenishment_tasks.json").read_text(encoding="utf-8"))
        self.assertEqual(written, ["A"])
        self.assertEqual(intake["needs_filing"], ["NOF"])
        self.assertEqual([t["ticker"] for t in manifest["tasks"]], ["NOF"])
        self.assertIn("缺官方财报 1 只已登记补数清单", si.intake_message(intake))

    def test_briefing_section_and_tagged_ledger_cards(self):
        from scripts.cloud_daily_pipeline import render_briefing_html
        from scripts.test_daily_briefing_and_settlement import DAY as BDAY, build, snap as bsnap
        pick = {**PICK, "ticker": "SCR", "stage_zh": "买点就绪"}
        intake = {"market": "US", "trading_date": BDAY, "selected": [pick], "has_filing": ["SCR"], "needs_filing": [],
                  "skipped": {}}
        data = build([bsnap("CORE", 50.0, 100.0), bsnap("SCR", 120.0, 100.0)], intake=intake)
        self.assertEqual([c["ticker"] for c in data["recommended_stocks"]], ["CORE"])  # 入选公司不挤占推荐卡
        self.assertEqual([c["ticker"] for c in data["screening_valuations"]], ["SCR"])
        self.assertTrue(data["screening_valuations"][0]["tactical_action"].startswith(dbi.SCREENING_TAG))
        self.assertEqual(data["screening_checkup"]["items"][0]["verdict_code"], "HOLD")
        self.assertIn("当日初筛入选 1 只", data["ai_executive_summary"])
        self.assertNotIn("screening_checkup", build([bsnap("CORE", 50.0, 100.0)]))  # 没有入选名单不出这一节
        page = render_briefing_html({**data, "market_sentiment_and_options": {
            **data["market_sentiment_and_options"], "put_call_ratio": "-"}})
        self.assertIn("初筛入选 · 估值体检", page)

    def test_settlement_tags_screening_origin(self):
        from financial_core.engines.prediction_ledger import PredictionLedger
        from financial_core.engines.retrospective_review_engine import HistoricalPredictionSnapshot
        from scripts import settle_predictions as sp
        from scripts.test_daily_briefing_and_settlement import ROOT, close_file
        from scripts.test_support.fixtures import project_temp

        tmp = project_temp(self, "settle-origin-")
        ledger = PredictionLedger(db_path=tmp / "ledger.sqlite3", evidence_root=ROOT)
        _, source = close_file(tmp, "US", "2026-10-01", {"SCR": 100.0, "CORE": 100.0})
        for t in ("SCR", "CORE"):
            ledger.record_prediction(HistoricalPredictionSnapshot(
                prediction_id=f"PRED-2026-10-01-{t}", prediction_date="2026-10-01", market="US", ticker=t, company_name=t,
                baseline_price=100.0, rating="HOLD", safe_entry_trigger=90.0, pessimistic_floor=80.0, pessimistic_event="悲观",
                neutral_fair_value=120.0, optimistic_target=150.0, optimistic_event="乐观", tactical_action="分批",
                baseline_source=source))
        days = ["2026-10-01"]
        while len(days) < PARAMS["settlement"]["horizon_trading_days"] + 1:
            days.append(sp.ExchangeCalendarEngine.get_next_trading_day("US", days[-1]).isoformat())
        bars = [sp.Bar(d, 100.0, 101.0, 99.0) for d in days]
        summary = sp.settle_market(ledger, "US", series=lambda _m, _c: bars, params=PARAMS,
                                   unverified=lambda _m, _d: frozenset(), exclusions={},
                                   origins=lambda _m, _d: frozenset({"SCR"}))
        self.assertEqual(summary["settled"], 2)
        self.assertEqual(summary["screening_settled"], 1)
        self.assertEqual({i["ticker"]: i["origin"] for i in summary["settled_items"]}, {"SCR": si.ORIGIN, "CORE": "CORE"})
        self.assertIn("其中初筛入选 1 条", sp.settlement_message(summary))

"""每日研报自动生成与预测账本到期对账回归。

覆盖：推荐卡准入与排序、评级分档、价格原样保留、要闻过滤（排除公司例行申报）、输入只写一次、
收盘汇总可作入账价格出处、到期对账（区间、触及、在途、无成交价、无出处旧记录）、
财报未经官方来源核实的估值不入账，此前已入账的同类记录对账后不计入复盘成绩。
全部离线：账本、行情文件、事件库写入项目 .cache 临时目录，不读写 data/。
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys
from threading import Barrier
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.prediction_contract import (  # noqa: E402
    REVIEW_PREMATURE, REVIEW_UNVERIFIED_FILING, archived_price, build_review_scorecard, verify_baseline_evidence,
)
from financial_core.engines.prediction_ledger import PredictionLedger  # noqa: E402
from financial_core.engines.retrospective_review_engine import HistoricalPredictionSnapshot  # noqa: E402
from scripts import daily_briefing_input as dbi  # noqa: E402
from scripts import settle_predictions as sp  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402

DAY = "2026-12-03"
PARAMS = dbi.load_params()


def scenario(value, growth=5.0):
    return {"value_per_share": value, "discount_rate_pct": 9.0, "terminal_growth_pct": 2.5,
            "growth_rates_pct": [growth], "revenue_growth_pct": [growth]}


def snap(ticker, price, base, *, provenance="SEC_EDGAR_COMPANYFACTS", op_income=2e9, cagr=0.05, net_debt=-1e9,
         mode="DCF", source="data/market_close/2026-12-03/US__x.json"):
    return {
        "ticker": ticker, "market": "US", "status": "VALUED", "trading_date": DAY,
        "quote": {"price": price, "timestamp_iso": "2026-12-03T21:00:00+00:00", "source_file": source},
        "valuation": {
            "company_name": f"{ticker} Inc", "valuation_mode": mode, "valuation_model_zh": "三阶段现金流折现",
            "industry_name_zh": "软件", "capital_cost_wacc": {"growth_basis": "OFFICIAL_BASE_RATES"},
            "valuation_corridor": {"conservative_floor": scenario(base * 0.6, 2.0), "base_fair_value": scenario(base),
                                   "optimistic_target": scenario(base * 1.5, 9.0),
                                   "margin_of_safety_pct": (base / price - 1.0) * 100},
            "underlying_facts": {"filing_provenance": provenance, "revenue": 1e10, "operating_income": op_income,
                                 "net_debt": net_debt, "revenue_cagr_3y": cagr, "source_filing": "10-K 2025",
                                 "net_cash_status": "净现金"},
        },
    }


def build(snaps, **kw):
    inputs = {"snapshots": snaps, "calibration": None, "close": None, "screening": {}}
    return dbi.build_briefing_input("US", DAY, inputs=inputs, quotes={}, news=[], params=PARAMS, **kw)


class TestCardSelection(unittest.TestCase):
    def test_only_qualified_near_entry_cards_sorted_by_margin(self):
        data = build([
            snap("AAA", 100.0, 140.0),                          # 安全买入价 105，可进卡
            snap("BBB", 100.0, 160.0),                          # 安全边际更高，排前
            snap("CCC", 100.0, 110.0),                          # 离安全买入价远
            snap("DDD", 100.0, 160.0, provenance="BROWSER"),    # 非官方年报
            snap("EEE", 100.0, 160.0, op_income=0.0),           # 缺营业利润
            snap("FFF", 100.0, 160.0, cagr=-0.03, net_debt=5e9),  # 营收下滑且有净负债
        ])
        self.assertEqual([c["ticker"] for c in data["recommended_stocks"]], ["BBB", "AAA"])
        self.assertEqual([c["ticker"] for c in data["tracked_valuations"]], ["CCC", "EEE", "FFF"])  # DDD 不入账
        reasons = data["generation"]["card_exclusions"]
        self.assertEqual(reasons["CCC"], "现价离安全买入价较远")
        self.assertTrue(reasons["DDD"].startswith(dbi.UNVERIFIED_FILING_REASON))
        self.assertIn("不入账", reasons["DDD"])
        self.assertIn("1 只（DDD）财报未经官方来源核实，估值不入账", data["ai_executive_summary"])
        self.assertIn("营业利润", reasons["EEE"])
        self.assertIn("营收下滑", reasons["FFF"])
        self.assertNotIn("_safe_entry", data["recommended_stocks"][0])  # 内部排序字段不外泄

    def test_cards_capped_and_overflow_still_recorded(self):
        data = build([snap(f"T{i}", 100.0, 150.0 + i) for i in range(7)])
        self.assertEqual(len(data["recommended_stocks"]), PARAMS["cards"]["max_cards"])
        self.assertEqual(len(data["tracked_valuations"]), 7 - PARAMS["cards"]["max_cards"])

    def test_no_corridor_or_stale_snapshot_is_not_recorded(self):
        odd = snap("NOC", 100.0, 150.0)
        odd["valuation"]["valuation_corridor"] = None
        old = snap("OLD", 100.0, 150.0)
        old["trading_date"] = "2026-12-02"
        data = build([odd, old])
        self.assertEqual(data["recommended_stocks"] + data["tracked_valuations"], [])
        self.assertIn("NOC", data["generation"]["card_exclusions"])
        self.assertIn("今日推荐 0 只", data["ai_executive_summary"])

    def test_card_text_keeps_archived_price_and_unknown_indicators_are_declared(self):
        data = build([snap("AAA", 150.57, 210.0)])
        card = data["recommended_stocks"][0]
        self.assertTrue(card["current_price"].startswith("$150.57 [2026-12-03T21:00:00+00:00"))
        self.assertEqual(card["rating"], "买入 (BUY)")
        self.assertIn("同类公司历史规律", card["pessimistic_deduction"]["trigger_event"])
        self.assertEqual(data["macro_and_liquidity"]["us_2y_yield"], dbi.NO_SOURCE)
        self.assertTrue(data["ai_executive_summary"].startswith(dbi.PROGRAM_TAG))

    def test_market_fallback_line_only_when_lower_than_neutral(self):
        s = snap("AAA", 100.0, 140.0)
        s["valuation"]["valuation_corridor"]["market_normalized_value"] = {"value_per_share": 90.0, "discount_rate_pct": 11.5}
        card = build([s])["recommended_stocks"][0]
        self.assertIn("折现率 11.5%", card["market_risk_note"])
        self.assertIn("$90.00（较现价 -10.0%）", card["market_risk_note"])
        s["valuation"]["valuation_corridor"]["market_normalized_value"] = None
        self.assertNotIn("market_risk_note", build([s])["recommended_stocks"][0])

    def test_rating_and_vix_tiers(self):
        # 安全买入价 75、乐观价 170：现价落在哪一段决定评级
        self.assertEqual([dbi.rating_for(p, 75.0, 170.0, PARAMS) for p in (60, 75, 120, 170, 171)],
                         ["BUY", "BUY", "HOLD", "HOLD", "REDUCE"])
        self.assertEqual([dbi.vix_level(x, PARAMS) for x in (12, 18.46, 25, 35)], ["平静", "正常", "偏紧张", "恐慌"])
        self.assertEqual(dbi.money(8536.0, "JP"), "¥8,536.0")


class TestOfficialNews(unittest.TestCase):
    def test_only_recent_official_events_without_company_filings(self):
        db = project_temp(self, "radar-") / "radar.sqlite3"
        edgar = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=8-K&output=atom"
        rows = [
            ("BOJ 研究报告", "P2", "Thu, 03 Dec 2026 06:00:00 GMT", "https://www.boj.or.jp/rss", "Confirmed_Fact"),
            ("FOMC 声明", "P0", "Thu, 03 Dec 2026 19:00:00 GMT", "https://www.federalreserve.gov/feeds", "Confirmed_Fact"),
            ("8-K/A - Acme Corp (0000001) (Filer)", "P1", "Thu, 03 Dec 2026 20:00:00 GMT", edgar, "Confirmed_Fact"),
            # 公司博客、媒体报道、未登记来源：入库时即使写了“已核实”也不进要闻
            ("公司博客", "P0", "Thu, 03 Dec 2026 20:00:00 GMT", "https://blogs.nvidia.com/feed/", "Confirmed_Fact"),
            ("媒体报道", "P0", "Thu, 03 Dec 2026 20:00:00 GMT", "https://feeds.a.dj.com/rss/RSSMarketsMain.xml", "Confirmed_Fact"),
            ("名字像官方的未登记来源", "P0", "Thu, 03 Dec 2026 20:00:00 GMT", "https://sec.gov.example.com/feed", "Confirmed_Fact"),
            ("被判为传闻的官方来源条目", "P0", "Thu, 03 Dec 2026 20:00:00 GMT", "https://www.federalreserve.gov/feeds", "Unverified_Rumor"),
            ("旧闻", "P0", "Mon, 30 Nov 2026 20:00:00 GMT", "https://www.federalreserve.gov/feeds", "Confirmed_Fact"),
        ]
        with sqlite3.connect(db) as conn:
            # 入库的摘要与重要性故意写成与新闻无关的模板，验证读取时按原文重算、不沿用
            conn.execute("CREATE TABLE radar_events (title, micro_physical_impact, severity_level, published_at, "
                         "source_name, url, verification_status, raw_content)")
            conn.executemany("INSERT INTO radar_events VALUES (?, '码头工人全线罢工', ?, ?, ?, 'u', ?, '')", rows)
        now = datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc)
        news = {m: dbi.load_official_news(db, now, PARAMS["news"], m) for m in ("US", "JP")}
        self.assertEqual({m: [n["title"] for n in v] for m, v in news.items()},
                         {"US": ["FOMC 声明"], "JP": ["BOJ 研究报告"]})  # 各市场只取本国机构
        self.assertEqual(news["US"][0]["impact"], "美联储发布：FOMC 声明。")
        self.assertEqual(news["JP"][0]["impact"], "日本央行发布：BOJ 研究报告。")


class TestWriteOnceAndPublish(unittest.TestCase):
    def test_input_written_once_and_reused_on_rerun(self):
        tmp = project_temp(self, "briefing-")
        path = tmp / "x.json"
        self.assertTrue(dbi.write_once(path, {"a": 1}))
        self.assertFalse(dbi.write_once(path, {"a": 2}))
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"a": 1})

    def test_failed_preparation_leaves_no_published_input(self):
        root = project_temp(self, "briefing-write-failure-")
        path = root / "US_briefing_input.json"
        with self.assertRaises(TypeError):
            dbi.write_once(path, {"complete": True, "bad": object()})
        self.assertFalse(path.exists())
        with patch.object(dbi.os, "fsync", side_effect=OSError("模拟写入中断")):
            with self.assertRaises(OSError):
                dbi.write_once(path, {"complete": True})
        self.assertEqual(list(root.iterdir()), [])
        self.assertTrue(dbi.write_once(path, {"complete": True}))
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"complete": True})

    def test_concurrent_publishers_keep_first_complete_input(self):
        root = project_temp(self, "briefing-concurrent-")
        path = root / "US_briefing_input.json"
        ready = Barrier(4)

        def write(index):
            ready.wait(timeout=5)
            return dbi.write_once(path, {"publisher": index})

        with ThreadPoolExecutor(max_workers=4) as pool:
            written = list(pool.map(write, range(4)))
        self.assertEqual(written.count(True), 1)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {"publisher": written.index(True)})
        self.assertEqual(list(root.iterdir()), [path])

    def test_publish_reuses_existing_input_without_reading_quotes(self):
        data_dir = project_temp(self, "briefing-pub-")
        built = build([snap("AAA", 100.0, 140.0)])
        dbi.write_once(data_dir / "briefings" / DAY / "US_briefing_input.json", built)

        class NoQuotes:
            def _read_latest_raw_quotes(self):
                raise AssertionError("已有当日输入时不应重新生成")

        calls = []

        def run(market, day, *, input_dir, current_time_iso):
            calls.append((market, day, input_dir.name))
            return {"status": "SUCCESS", "ledger_entries": [{"ticker": "AAA"}], "artifacts_generated": []}

        out = dbi.publish_daily_briefing("US", DAY, svc=NoQuotes(), data_dir=data_dir, run_pipeline=run,
                                         now=datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc))
        self.assertEqual(calls, [("US", DAY, DAY)])
        self.assertEqual((out["input_created"], out["cards"], out["ledger_entries"]), (False, ["AAA"], 1))

    def test_publish_recovers_truncated_legacy_input_and_reuses_recovery(self):
        data_dir = project_temp(self, "briefing-recovery-")
        original = data_dir / "briefings" / DAY / "US_briefing_input.json"
        original.parent.mkdir(parents=True)
        truncated = b'{"header": {"market": "US",'
        original.write_bytes(truncated)
        payload = build([snap("AAA", 100.0, 140.0), snap("BBB", 100.0, 150.0, provenance="BROWSER")])
        payload["screening_valuations"] = [{"ticker": "CCC"}]
        recovery = original.parent / ".recovered" / original.name

        class Quotes:
            reads = 0

            def _read_latest_raw_quotes(self):
                self.reads += 1
                return {}, ""

        calls = []

        def run(_market, _day, *, input_dir, current_time_iso):
            calls.append(input_dir)
            self.assertEqual(json.loads(recovery.read_text(encoding="utf-8")), payload)
            return {"status": "SUCCESS", "ledger_entries": [], "artifacts_generated": []}

        service = Quotes()
        with patch.object(dbi, "build_briefing_input", return_value=payload) as build_input:
            first, repeated = [
                dbi.publish_daily_briefing(
                    "US", DAY, svc=service, data_dir=data_dir, run_pipeline=run,
                    now=datetime(2026, 12, 4, 8, tzinfo=timezone.utc), archive_db=data_dir / "no-archive.sqlite3",
                )
                for _ in range(2)
            ]
        build_input.assert_called_once()
        self.assertEqual(service.reads, 1)
        self.assertEqual(calls, [recovery.parent, recovery.parent])
        self.assertEqual((first["input_created"], repeated["input_created"]), (True, False))
        self.assertEqual(original.read_bytes(), truncated)
        self.assertEqual(sp.screening_origin_loader(data_dir / "briefings")("US", DAY), {"CCC"})
        self.assertEqual(sp.unverified_filing_loader(data_dir / "briefings")("US", DAY), {"BBB"})


def close_file(directory, market, day, closes):
    payload = {"schema": "market_close.v1", "market": market, "trading_date": day,
               "close_time_utc": f"{day}T21:00:00+00:00",
               "closes": {t: {"close": c, "previous_close": c} for t, c in closes.items()}}
    path = Path(directory) / f"{market}_{day}_close.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path, path.resolve().relative_to(ROOT).as_posix()


class TestMarketCloseAsEvidence(unittest.TestCase):
    def test_close_summary_is_a_valid_baseline_source(self):
        tmp = project_temp(self, "close-evidence-")
        path, rel = close_file(tmp, "US", DAY, {"AAA": 150.57})
        payload = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(archived_price(payload, "AAA"), 150.57)
        self.assertIsNone(archived_price(payload, "ZZZ"))
        verify_baseline_evidence(ROOT, rel, "AAA", 150.57)
        with self.assertRaises(ValueError):
            verify_baseline_evidence(ROOT, rel, "AAA", 151.0)

    def test_briefing_pipeline_accepts_close_summary_card(self):
        from scripts.cloud_daily_pipeline import _verify_card

        tmp = project_temp(self, "close-card-")
        _, rel = close_file(tmp, "US", DAY, {"AAA": 150.57})
        card = {"ticker": "AAA", "quote_source_path": rel, "current_price": "$150.57 [2026-12-03T21:00:00+00:00 收盘基准]"}
        self.assertEqual(_verify_card(dict(card), "US", "2026-12-04T08:00:00+00:00"), 150.57)
        with self.assertRaises(ValueError):  # 日股卡片不能引用美股收盘汇总
            _verify_card(dict(card), "JP", "2026-12-04T08:00:00+00:00")


class TestSettlement(unittest.TestCase):
    def setUp(self):
        self.tmp = project_temp(self, "settle-")
        self.ledger = PredictionLedger(db_path=self.tmp / "ledger.sqlite3", evidence_root=ROOT)
        _, self.source = close_file(self.tmp, "US", "2026-10-01", {"AAA": 100.0, "BBB": 100.0, "NEW": 100.0, "GONE": 100.0})
        self.bars = {}

    def _predict(self, ticker, day="2026-10-01"):
        self.ledger.record_prediction(HistoricalPredictionSnapshot(
            prediction_id=f"PRED-{day}-{ticker}", prediction_date=day, market="US", ticker=ticker,
            company_name=ticker, baseline_price=100.0, rating="BUY", safe_entry_trigger=90.0, pessimistic_floor=80.0,
            pessimistic_event="悲观", neutral_fair_value=120.0, optimistic_target=150.0, optimistic_event="乐观",
            tactical_action="分批", baseline_source=self.source))

    def _series(self, ticker, closes, start="2026-10-01"):
        days = [start]
        while len(days) < len(closes):
            days.append(sp.ExchangeCalendarEngine.get_next_trading_day("US", datetime.fromisoformat(days[-1]).date()).isoformat())
        self.bars[ticker] = [sp.Bar(d, c, c * 1.01, c * 0.99) for d, c in zip(days, closes)]

    def _settle(self, unverified=lambda _m, _d: frozenset()):
        return sp.settle_market(self.ledger, "US", series=lambda _m, code: self.bars.get(code, []), params=PARAMS,
                                unverified=unverified)

    def test_due_predictions_settled_against_benchmark(self):
        horizon = PARAMS["settlement"]["horizon_trading_days"]
        self._series("SPY", [100.0] * horizon + [105.0])
        self._series("AAA", [100.0] + [88.0] * (horizon - 1) + [130.0])  # 期间碰到安全买入价，到期在区间内
        self._series("BBB", [100.0] * horizon + [160.0])                 # 到期高于乐观靶心
        self._series("GONE", [100.0, 99.0])                              # 很快停牌，到期无成交价
        for t in ("AAA", "BBB", "GONE"):
            self._predict(t)
        self._predict("NEW", day=self.bars["SPY"][-3].day)               # 还没到期

        summary = self._settle()
        self.assertEqual({k: summary[k] for k in ("settled", "not_due", "no_price", "untraceable")},
                         {"settled": 2, "not_due": 1, "no_price": 1, "untraceable": 0})
        items = {i["ticker"]: i for i in summary["settled_items"]}
        self.assertEqual(items["AAA"]["corridor_status"], "WITHIN_CORRIDOR")
        self.assertEqual((items["AAA"]["realized_return_pct"], items["AAA"]["excess_alpha_pct"]), (30.0, 25.0))
        self.assertEqual(items["BBB"]["corridor_status"], "ABOVE_TARGET")
        self.assertEqual([p.ticker for p in self.ledger.get_unsettled_predictions("US")], ["GONE", "NEW"])
        self.assertTrue(self.ledger.verify_integrity().is_valid)
        self.assertEqual(self._settle()["settled"], 0)  # 已结案的不重复对账

    def test_unverified_filing_records_settled_but_left_out_of_scorecard(self):
        horizon = PARAMS["settlement"]["horizon_trading_days"]
        self._series("SPY", [100.0] * (horizon + 1))
        for t in ("AAA", "BBB"):
            self._series(t, [100.0] * horizon + [110.0])
            self._predict(t)
        briefings = self.tmp / "briefings"
        (briefings / "2026-10-01").mkdir(parents=True)
        (briefings / "2026-10-01" / "US_briefing_input.json").write_text(json.dumps({"generation": {"card_exclusions": {
            "BBB": dbi.UNVERIFIED_FILING_REASON, "CCC": "现价离安全买入价较远"}}}, ensure_ascii=False), encoding="utf-8")

        summary = self._settle(sp.unverified_filing_loader(briefings))
        self.assertEqual((summary["settled"], summary["unverified_filing"]), (2, 1))
        self.assertIn("其中财报未核实 1 条，不计入复盘成绩", sp.settlement_message(summary))
        card = build_review_scorecard(self.ledger.get_review_rows(), lambda *_: 100.0)
        self.assertEqual((card["total_reviews"], card["verified_reviews"]), (2, 1))
        self.assertEqual([(e["reason"], e["count"]) for e in card["excluded"]], [(REVIEW_UNVERIFIED_FILING, 1)])
        self.assertTrue(self.ledger.verify_integrity().is_valid)
        self.assertEqual(sp.unverified_filing_loader(briefings)("US", "2026-10-02"), frozenset())  # 当日无日报输入

    def test_prematurely_resolved_prediction_settled_at_maturity_and_premature_review_excluded(self):
        horizon = PARAMS["settlement"]["horizon_trading_days"]
        self._series("SPY", [100.0] * (horizon + 1))
        self._series("AAA", [101.0] + [102.0] * horizon)
        self._predict("AAA")
        day1 = self.bars["AAA"][1].day
        # 模拟旧的一日对账：第二天就写盘面结果和复盘记录（没有到期规则字段）
        self.ledger.record_outcome("PRED-2026-10-01-AAA", sp.ActualMarketOutcome(
            outcome_date=day1, current_price=102.0, quote_timestamp=day1, benchmark_return_pct=0.0, realized_catalysts=[]))
        self.ledger.record_review({"prediction_id": "PRED-2026-10-01-AAA", "review_id": "REV-OLD", "review_date": day1,
                                   "realized_return_pct": 2.0, "excess_alpha_pct": 2.0, "corridor_hit": True})
        card = build_review_scorecard(self.ledger.get_review_rows(), lambda *_: 100.0)
        self.assertEqual(card["verified_reviews"], 0)
        self.assertEqual([e["reason"] for e in card["excluded"]], [REVIEW_PREMATURE])
        self.assertEqual([p.ticker for p in self.ledger.get_unsettled_predictions("US")], ["AAA"])

        self.assertEqual(self._settle()["settled"], 1)  # 到期照常对账
        card = build_review_scorecard(self.ledger.get_review_rows(), lambda *_: 100.0)
        self.assertEqual((card["total_reviews"], card["verified_reviews"]), (2, 1))
        self.assertEqual(self.ledger.get_outcome("PRED-2026-10-01-AAA").outcome_date, self.bars["SPY"][-1].day)
        self.assertEqual(self.ledger.get_unsettled_predictions("US"), [])
        self.assertTrue(self.ledger.verify_integrity().is_valid)

    def test_maturity_counts_trading_days(self):
        self.assertEqual(sp.maturity_day("US", "2026-11-25", 1), "2026-11-27")  # 跳过感恩节

    def test_untraceable_legacy_records_are_counted_not_settled(self):
        legacy = HistoricalPredictionSnapshot(
            prediction_id="OLD", prediction_date="2026-01-02", market="US", ticker="AAA", company_name="AAA",
            baseline_price=100.0, rating="BUY", safe_entry_trigger=90.0, pessimistic_floor=80.0, pessimistic_event="",
            neutral_fair_value=120.0, optimistic_target=150.0, optimistic_event="", tactical_action="")

        class Legacy:
            def get_unsettled_predictions(self, _market):
                return [legacy]

            def verify_integrity(self):
                return type("R", (), {"is_valid": True})()

        self._series("SPY", [100.0, 101.0])
        summary = sp.settle_market(Legacy(), "US", series=lambda _m, code: self.bars.get(code, []), params=PARAMS,
                                   unverified=lambda _m, _d: frozenset())
        self.assertEqual((summary["untraceable"], summary["settled"]), (1, 0))
        self.assertIn("无买入价出处的旧记录 1 条未对账", sp.settlement_message(summary))


if __name__ == "__main__":
    unittest.main()

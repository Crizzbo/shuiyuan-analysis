# -*- coding: utf-8 -*-
"""回到合理价要多久：碰到目标价的机会、下次财报日的推算（应已发布 / 推算日刚过 / 今后）、估值可信度提示、
行情与日线时效提示、波动为 0 时按缺输入处理、申报日的读取。

全部用手工构造的事实包与临时目录，不读真实行情、不联网。
"""

from __future__ import annotations

import copy
import json
import math
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import scripts.test_stock_analysis_trunk as trunk  # noqa: E402  只借用它的事实包样板，不把它的用例引进来
from financial_core.stock_analysis import (  # noqa: E402
    Bar, BarsFact, FactState, QuoteFact, ReadingState, ReportFiling, ReportsFact, analyze, load_rules, parse_rules,
)
from financial_core.stock_analysis.models import touch_chance  # noqa: E402
from financial_core.stock_analysis.readings import NO_SCHEDULE_NOTE  # noqa: E402
from financial_core.stock_analysis.rules import RULES_PATH  # noqa: E402
from financial_reporting.stock_analysis import fact_pack_builder  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402

DAILY_MOVE = 0.02  # 每天涨跌 2%，年化波动约 32%


def swinging_bars(count: int = 260) -> BarsFact:
    """来回震荡的日线：涨一天、跌一天，幅度固定，波动率已知。"""
    closes = [100.0 * math.exp(DAILY_MOVE * (i % 2)) for i in range(count)]
    bars = tuple(Bar(f"2026-01-{i:03d}", c, c, c, c, 1000.0) for i, c in enumerate(closes))
    return BarsFact(state=FactState.AVAILABLE, bars=bars, as_of="2026-12-11", source="测试日线")


def reports(*rows) -> ReportsFact:
    return ReportsFact(FactState.AVAILABLE, tuple(ReportFiling(*r) for r in rows), "测试财报底账")


LAST_YEAR = reports(("2025-08-27", "10-Q", "Q2"), ("2025-11-19", "10-Q", "Q3"), ("2026-02-25", "10-K", "FY"),
                    ("2026-05-20", "10-Q", "Q1"), ("2026-08-26", "10-Q", "Q2"))


def run(**changes):
    """默认：现价 100，三种情景 80 / 120 / 160，估值所用财报截至 2026-07-26，今天 2026-12-13。"""
    pack = trunk.make_pack(**{"bars": swinging_bars(), "reports": LAST_YEAR, **changes})
    reading = next(r for r in analyze(pack).readings if r.id == "value_convergence")
    return reading, reading.detail.get("convergence") or {}


class TouchChanceTests(unittest.TestCase):
    def test_known_value(self):
        # 目标价恰好在一个标准差之外：机会 = 2 ×（1 − 0.8413）≈ 31.7%
        target = 100.0 * math.exp(0.3 * math.sqrt(365 / 365))
        self.assertAlmostEqual(touch_chance(100.0, target, 0.3, 365), 0.3173, places=3)

    def test_already_there_and_monotonic(self):
        self.assertEqual(touch_chance(100.0, 100.0, 0.3, 30), 1.0)
        chances = [touch_chance(100.0, 150.0, 0.3, d) for d in (30, 90, 365)]
        self.assertEqual(chances, sorted(chances))
        self.assertLess(touch_chance(100.0, 150.0, 0.2, 90), touch_chance(100.0, 150.0, 0.5, 90))

    def test_up_and_down_are_symmetric_in_ratio(self):
        self.assertAlmostEqual(touch_chance(100.0, 200.0, 0.4, 180), touch_chance(100.0, 50.0, 0.4, 180))


class ConvergenceReadingTests(unittest.TestCase):
    def test_price_inside_range_targets_the_middle_case(self):
        reading, c = run()
        self.assertEqual(reading.state, ReadingState.COMPUTED)
        self.assertAlmostEqual(reading.value, 0.2)
        self.assertEqual([t["label"] for t in c["targets"]], ["中性情景价"])
        self.assertEqual([h["days"] for h in c["horizons"]], [30, 60, 90, 180, 365])
        chances = [h["chances"][0]["chance"] for h in c["horizons"]]
        self.assertEqual(chances, sorted(chances))
        self.assertIn("现价要涨 20.0% 才到中性情景价", reading.verdict_text)
        self.assertIn("没有历史样本核对", reading.caveat)

    def test_nearer_bound_comes_first(self):
        _, below = run(quote=QuoteFact(FactState.AVAILABLE, price=70.0, as_of="2026-12-11", label="测试", source="测试行情"))
        _, above = run(quote=QuoteFact(FactState.AVAILABLE, price=200.0, as_of="2026-12-11", label="测试", source="测试行情"))
        self.assertEqual([t["label"] for t in below["targets"]], ["保守情景价", "中性情景价"])
        self.assertEqual([t["label"] for t in above["targets"]], ["乐观情景价", "中性情景价"])
        self.assertEqual(above["direction"], "down")
        # 离得更近的情景价，碰到的机会更大
        self.assertGreater(above["horizons"][2]["chances"][0]["chance"], above["horizons"][2]["chances"][1]["chance"])

    def test_tiny_chance_is_not_written_as_zero(self):
        reading, c = run(quote=QuoteFact(FactState.AVAILABLE, price=400.0, as_of="2026-12-11", label="测试", source="测试行情"))
        self.assertLess(c["horizons"][2]["chances"][-1]["chance"], 0.005)
        self.assertEqual(c["horizons"][2]["chances"][-1]["text"], "不到 1%")
        self.assertIn("90 天内碰到中性情景价的机会不到 1%", reading.verdict_text)

    def test_report_dates_follow_last_year(self):
        reading, c = run()
        self.assertEqual(c["schedule"][0], {"date": "2026-11-18", "label": "第三季报", "basis": "按去年 2025-11-19 的申报日推算",
                                            "status": "overdue", "when": "应已发布，本地未收录"})
        self.assertEqual(c["schedule"][1], {"date": "2027-02-24", "label": "年报", "basis": "按去年 2026-02-25 的申报日推算",
                                            "status": "upcoming", "when": "估计 · 73 天后"})
        self.assertEqual(c["schedule_note"], "")
        self.assertEqual(c["horizons"][2]["checkpoints"], ["年报（约 2027-02-24）"])
        self.assertTrue(any("第三季报约在 2026-11-18 发布，本地财报还没有收录" in d for d in c["doubts"]))
        self.assertEqual(c["doubts_title"], "估值可信度低，先核对再看时间")
        self.assertTrue(reading.verdict_text.startswith("估值可信度低"))
        self.assertIn("下一个验证点是年报，约 2027-02-24（73 天后）", reading.verdict_text)

    def test_recently_passed_date_is_not_an_upcoming_checkpoint(self):
        # 去年 12-10 申报 → 推算今年 12-09，今天 12-13：已过 4 天、还在 7 天宽限期内
        rows = LAST_YEAR.items + (ReportFiling("2025-12-10", "10-Q", "Q4"),)
        reading, c = run(reports=ReportsFact(FactState.AVAILABLE, rows, "测试财报底账"))
        recent = [e for e in c["schedule"] if e["status"] == "recent"]
        self.assertEqual([(e["date"], e["when"]) for e in recent], [("2026-12-09", "推算日已过 4 天，可能已发布、本地尚未收录")])
        self.assertFalse(any("天后" in e["when"] and e["date"] < "2026-12-13" for e in c["schedule"]))
        self.assertTrue(all("2026-12-09" not in x for h in c["horizons"] for x in h["checkpoints"]))
        self.assertIn("推算约在 2026-12-09，可能已发布、本地尚未收录", reading.verdict_text)
        self.assertIn("下一个验证点是年报", reading.verdict_text)

    def test_collected_report_is_not_overdue(self):
        rows = LAST_YEAR.items + (ReportFiling("2026-11-20", "10-Q", "Q3"),)
        _, c = run(reports=ReportsFact(FactState.AVAILABLE, rows, "测试财报底账"))
        self.assertEqual([e for e in c["schedule"] if e["status"] == "overdue"], [])
        self.assertEqual(c["doubts"], [])

    def test_flat_prices_are_missing_input_not_a_crash(self):
        flat = BarsFact(state=FactState.AVAILABLE, as_of="2026-12-11", source="测试日线",
                        bars=tuple(Bar(f"2026-01-{i:03d}", 100.0, 100.0, 100.0, 100.0, 1000.0) for i in range(260)))
        reading, _ = run(bars=flat)
        self.assertEqual(reading.state, ReadingState.MISSING_INPUT)
        self.assertIn("收盘价一直没变", reading.missing[0])

    def test_stale_quote_and_bars_are_flagged(self):
        stale_quote = QuoteFact(FactState.STALE, price=100.0, as_of="2026-12-01", label="测试", source="测试行情")
        reading, _ = run(quote=stale_quote, bars=replace(swinging_bars(), state=FactState.STALE, as_of="2026-12-01"))
        self.assertIn("行情已过期", reading.caveat)
        self.assertIn("日线只到 2026-12-01", reading.caveat)

    def test_doubts_for_old_statements_and_far_gap(self):
        base = trunk.make_pack().valuation
        _, c = run(valuation=replace(base, period_end="2026-01-01"),
                   quote=QuoteFact(FactState.AVAILABLE, price=400.0, as_of="2026-12-11", label="测试", source="测试行情"))
        self.assertTrue(any("截至 2026-01-01 的财报" in d for d in c["doubts"]))
        self.assertTrue(any("高于乐观情景价 2.5 倍" in d for d in c["doubts"]))

    def test_missing_inputs_are_named(self):
        short, _ = run(bars=swinging_bars(100))
        self.assertEqual(short.missing, ("至少 251 个交易日的日线",))
        no_val, _ = run(valuation=replace(trunk.make_pack().valuation, state=FactState.MISSING, blocked_reason="官方财报"))
        self.assertEqual(no_val.missing, ("官方财报",))
        _, no_reports = run(reports=ReportsFact(FactState.MISSING))
        self.assertEqual((no_reports["schedule"], no_reports["schedule_note"]), ([], NO_SCHEDULE_NOTE))

    def test_horizons_must_run_short_to_long(self):
        raw = json.loads(RULES_PATH.read_text(encoding="utf-8"))
        broken = copy.deepcopy(raw)
        broken["convergence"]["horizons_days"] = [90, 30]
        with self.assertRaises(ValueError):
            parse_rules(broken)
        self.assertEqual(load_rules().convergence["horizons_days"], raw["convergence"]["horizons_days"])


class ReportFilingReaderTests(unittest.TestCase):
    def test_reads_periodic_filings_once_each(self):
        root = project_temp(self, "report-dates-")
        (root / "universe").mkdir(parents=True)
        (root / "official_filings" / "sec").mkdir(parents=True)
        (root / "universe" / "sec_company_tickers.json").write_text(
            json.dumps({"0": {"cik_str": 42, "ticker": "TEST", "title": "TEST CORP"}}), encoding="utf-8")
        rows = [{"filed": "2026-05-20", "form": "10-Q", "fp": "Q1"}, {"filed": "2026-05-20", "form": "10-Q", "fp": "Q1"},
                {"filed": "2026-02-25", "form": "10-K", "fp": "FY"}, {"filed": "2026-03-01", "form": "10-K/A", "fp": "FY"},
                {"filed": "2026-04-01", "form": "8-K", "fp": "Q1"}]
        facts = {"facts": {"us-gaap": {"Revenues": {"units": {"USD": rows}}, "Assets": {"units": {"USD": rows[:1]}}}}}
        (root / "official_filings" / "sec" / "CIK0000000042.json").write_text(json.dumps(facts), encoding="utf-8")
        got = fact_pack_builder._filing_facts(root, "TEST")[0]
        self.assertEqual(got.state, FactState.AVAILABLE)
        self.assertEqual([(r.filed, r.form, r.fiscal_period) for r in got.items],
                         [("2026-02-25", "10-K", "FY"), ("2026-05-20", "10-Q", "Q1")])
        self.assertEqual(fact_pack_builder._filing_facts(root, "OTHER")[0].state, FactState.MISSING)


if __name__ == "__main__":
    unittest.main()

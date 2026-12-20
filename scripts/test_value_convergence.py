# -*- coding: utf-8 -*-
"""回到合理价要多久：碰到目标价的机会、乐观与悲观的快慢（被拉向中性情景价时机会到 50%、75% 的日子）、
下次财报日的推算（应已发布 / 推算日刚过 / 今后）、估值可信度提示、行情与日线时效提示、波动为 0 时按缺输入处理、申报日的读取。

全部用手工构造的事实包与临时目录，不读真实行情、不联网。
"""

from __future__ import annotations

import copy
from datetime import date, timedelta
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
from financial_core.stock_analysis.models import days_to_reach, reach_chance, touch_chance  # noqa: E402
from financial_core.stock_analysis.readings import NO_SCHEDULE_NOTE  # noqa: E402
from financial_core.stock_analysis.rules import RULES_PATH  # noqa: E402
from financial_reporting.stock_analysis import fact_pack_builder  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402

DAILY_MOVE = 0.02  # 每天涨跌 2%，年化波动约 32%


def swinging_bars(count: int = 260) -> BarsFact:
    """来回震荡的日线：涨一天、跌一天，幅度固定，波动率已知。"""
    closes = [100.0 * math.exp(DAILY_MOVE * (i % 2)) for i in range(count)]
    bars = tuple(Bar(day, c, c, c, c, 1000.0) for day, c in zip(trunk.trading_days(count), closes))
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


class ReachChanceTests(unittest.TestCase):
    """被拉向中性情景价时碰到它的机会：精确解与它的反解。"""

    def test_no_pull_is_the_plain_touch_chance(self):
        for days in (30, 365):
            self.assertEqual(reach_chance(100.0, 150.0, 0.3, days), touch_chance(100.0, 150.0, 0.3, days))
            self.assertEqual(reach_chance(100.0, 150.0, 0.3, days, None), touch_chance(100.0, 150.0, 0.3, days))

    def test_days_to_reach_inverts_reach_chance(self):
        for half in (None, 183, 730):
            for target in (60.0, 150.0):
                for chance in (0.25, 0.5, 0.75):
                    days = days_to_reach(100.0, target, 0.3, chance, half)
                    self.assertAlmostEqual(reach_chance(100.0, target, 0.3, days, half), chance, places=9)
        self.assertEqual(days_to_reach(100.0, 100.0, 0.3, 0.5, 183), 0.0)

    def test_faster_pull_reaches_sooner(self):
        days = [days_to_reach(100.0, 150.0, 0.3, 0.5, half) for half in (183, 730, None)]
        self.assertEqual(days, sorted(days))
        self.assertGreater(reach_chance(100.0, 150.0, 0.3, 90, 183), touch_chance(100.0, 150.0, 0.3, 90))

    def test_matches_an_independent_simulation(self):
        """独立核对精确解：逐步模拟被拉向 150 的股价（每天 4 步、2 万条路径、固定种子），数一年内碰到 150 的比例。"""
        import numpy as np
        rng = np.random.default_rng(20261219)
        price, anchor, vol, half, days, steps = 100.0, 150.0, 0.3, 183, 365, 4
        pull, dt, center = math.log(2) / (half / 365), 1 / 365 / steps, math.log(anchor / price)
        goal = center - 0.5826 * vol * math.sqrt(dt)  # 逐步检查会漏掉两步之间碰到的，按常用的连续性修正把目标挪近
        x, hit = np.zeros(20000), np.zeros(20000, dtype=bool)
        for _ in range(days * steps):
            x += pull * (center - x) * dt + vol * math.sqrt(dt) * rng.standard_normal(x.size)
            hit |= x >= goal
        self.assertAlmostEqual(float(hit.mean()), reach_chance(price, anchor, vol, days, half), delta=0.02)


class PaceTests(unittest.TestCase):
    """回到中性情景价的快慢：行与列来自规则表，日子按机会到比例的当天向上取整，超过上限不写日子。"""

    def test_rows_follow_the_rules(self):
        reading, c = run()
        paces = load_rules().convergence["paces"]
        self.assertEqual([(p["label"], p["assumption"]) for p in c["paces"]], [(p["label"], p["assumption"]) for p in paces])
        self.assertEqual(c["pace_columns"], ["机会到 50%", "机会到 75%"])
        self.assertEqual((c["pace_target"]["label"], c["pace_target"]["price"]), ("中性情景价", 120.0))
        halfway = [p["points"][0]["days"] for p in c["paces"]]
        self.assertEqual(halfway, sorted(halfway))  # 乐观早于悲观，悲观早于市场不认这个估值
        today = date(2026, 12, 13)
        for row, pace in zip(c["paces"], paces):
            for x in row["points"]:
                if x["days"] is None:  # 超过上限：机会到这个比例要三年以上
                    self.assertGreater(days_to_reach(100.0, 120.0, c["volatility"], x["chance"], pace["half_life_days"]), 1100)
                    self.assertEqual((x["date"], x["text"]), (None, "3 年内不到"))
                    continue
                self.assertEqual(x["date"], (today + timedelta(days=x["days"])).isoformat())
                self.assertEqual(x["text"], f"约 {x['date']}（{x['days']} 天后）")
                self.assertGreaterEqual(reach_chance(100.0, 120.0, c["volatility"], x["days"], pace["half_life_days"]), x["chance"])
                self.assertLess(reach_chance(100.0, 120.0, c["volatility"], x["days"] - 1, pace["half_life_days"]), x["chance"])
        dates = [p["points"][0]["date"] for p in c["paces"]]
        self.assertIn(f"碰到中性情景价的机会到 50%：乐观约 {dates[0]}，悲观约 {dates[1]}，市场不认这个估值约 {dates[2]}",
                      reading.verdict_text)
        self.assertIn("乐观、悲观的回归速度是假设，还没有历史样本核对", reading.caveat)
        self.assertIn("回得快就是跌得快", c["pace_note"])

    def test_beyond_the_limit_has_no_date(self):
        _, c = run(quote=QuoteFact(FactState.AVAILABLE, price=400.0, as_of="2026-12-11", label="测试", source="测试行情"))
        self.assertEqual(c["pace_target"]["move"], 120.0 / 400.0 - 1.0)
        slow = c["paces"][1]["points"]
        self.assertEqual([(x["days"], x["date"], x["text"]) for x in slow], [(None, None, "3 年内不到")] * 2)
        self.assertIsNotNone(c["paces"][0]["points"][0]["date"])  # 拉得快时三年内还能过半

    def test_names_come_from_the_rules(self):
        raw = json.loads(RULES_PATH.read_text(encoding="utf-8"))
        raw["convergence"]["paces"] = [{"label": "快", "half_life_days": 100, "assumption": "差距 100 天收回一半"},
                                       {"label": "不回归", "half_life_days": None, "assumption": "只靠波动"}]
        pack = trunk.make_pack(bars=swinging_bars(), reports=LAST_YEAR)
        reading = next(r for r in analyze(pack, parse_rules(raw)).readings if r.id == "value_convergence")
        c = reading.detail["convergence"]
        self.assertEqual([p["label"] for p in c["paces"]], ["快", "不回归"])
        self.assertIn("碰到中性情景价的机会到 50%：快约 ", reading.verdict_text)
        self.assertIn("快的回归速度是假设", reading.caveat)
        self.assertIn("所以“不回归”也有机会碰到", c["pace_note"])

    def test_bad_pace_rules_are_rejected(self):
        raw = json.loads(RULES_PATH.read_text(encoding="utf-8"))
        ok = raw["convergence"]["paces"]
        broken = [
            ("paces", [ok[1], ok[0], ok[2]]),          # 慢的排在快的前面
            ("paces", [ok[2], ok[0], ok[1]]),          # 不回归的没放最后
            ("paces", [ok[0], ok[2], dict(ok[2])]),    # 不回归的两种
            ("paces", [{**ok[0], "assumption": ""}]),  # 缺中文假设
            ("paces", [{**ok[0], "half_life_days": 0}]),
            ("pace_chances", [0.75, 0.5]),
            ("pace_chances", [0.5, 1.0]),
            ("pace_max_days", 0),
        ]
        for key, value in broken:
            bad = copy.deepcopy(raw)
            bad["convergence"][key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                parse_rules(bad)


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
        self.assertIn("悲观 3 年内不到，市场不认这个估值 3 年内不到", reading.verdict_text)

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
                        bars=tuple(Bar(day, 100.0, 100.0, 100.0, 100.0, 1000.0) for day in trunk.trading_days(260)))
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

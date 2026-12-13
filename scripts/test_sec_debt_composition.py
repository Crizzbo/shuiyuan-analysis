# -*- coding: utf-8 -*-
"""有息负债口径回归：合计与期限拆分只由 sec_xbrl_tags.compose_debt 一处得出。

- 一年内到期的长期债务计入合计（英伟达 2026 财年的列示方式）；
- 财报直接列示合计、只列示长期债务含到期、只按单项工具列示、完全不列示，各有确定的得出方式；
- 同一笔债务被标两次不重复计算，凑出的合计不超过负债合计；
- 年报、历史多年、最近季度三处摘录口径一致；
- 合计可能偏低的得出方式，个股分析规则表都登记了页面说明。
全部使用内存里的合成财报，不读写 data/。
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines import sec_xbrl_tags as tags  # noqa: E402
from financial_core.engines.sec_edgar_collector import OfficialSecEdgarCollector  # noqa: E402
from financial_core.engines.sec_history_extractor import extract_multi_year_history  # noqa: E402
from financial_core.engines.sec_trailing_twelve_months import build_trailing_twelve_months  # noqa: E402
from financial_core.engines.valuation_params import load_valuation_params  # noqa: E402
from financial_core.stock_analysis import load_rules  # noqa: E402


def compose(reported: dict) -> tags.DebtFigures:
    """按“科目 → 金额”的字典得出有息负债；一组科目取第一个有数的。"""
    return tags.compose_debt(lambda group: next((reported[t] for t in group if t in reported), None))


class TestComposeDebt(unittest.TestCase):
    def test_current_portion_of_long_term_debt_counts(self):
        # 英伟达 2026 财年：长期债务含到期 8468 = 一年以上 7469 + 一年内到期 999
        debt = compose({"LongTermDebt": 8468.0, "LongTermDebtNoncurrent": 7469.0, "LongTermDebtCurrent": 999.0, "DebtCurrent": 999.0})
        self.assertEqual((debt.total, debt.short_term, debt.long_term), (8468.0, 999.0, 7469.0))
        self.assertIn(debt.basis, tags.DEBT_COMPLETE_BASES)
        # 上一年没有一年内到期的部分：两个科目同为 8463
        prior = compose({"LongTermDebt": 8463.0, "LongTermDebtNoncurrent": 8463.0})
        self.assertEqual((prior.total, prior.short_term, prior.long_term), (8463.0, 0.0, 8463.0))

    def test_reported_total_and_split_by_difference(self):
        # 合计与一年内到期都有：一年以上 = 合计 − 一年内到期
        debt = compose({"DebtLongtermAndShorttermCombinedAmount": 996.0, "DebtCurrent": 499.0})
        self.assertEqual((debt.total, debt.short_term, debt.long_term, debt.basis), (996.0, 499.0, 497.0, tags.DEBT_BASIS_REPORTED_TOTAL))
        # 财报里的“合计”只是某一小项时，按期限相加的口径更完整
        partial = compose({"DebtLongtermAndShorttermCombinedAmount": 2.0, "DebtCurrent": 21.0, "LongTermDebtAndCapitalLeaseObligations": 6991.0})
        self.assertEqual((partial.total, partial.basis), (7012.0, tags.DEBT_BASIS_CURRENT_PLUS_NONCURRENT))

    def test_long_term_debt_with_short_borrowings_gives_total_without_split(self):
        # 只知道长期债务（含到期）与短期借款：合计可得，到期部分未列示，不给期限拆分
        debt = compose({"LongTermDebt": 56387.0, "ShortTermBorrowings": 1371.0})
        self.assertEqual((debt.total, debt.short_term, debt.long_term, debt.basis), (57758.0, None, None, tags.DEBT_BASIS_LONG_PLUS_SHORT))

    def test_same_debt_tagged_twice_counts_once(self):
        debt = compose({"ShortTermBorrowings": 1596.9, "LongTermDebtCurrent": 1596.9, "LongTermDebtNoncurrent": 40.5})
        self.assertAlmostEqual(debt.total, 1637.4)

    def test_total_never_exceeds_liabilities(self):
        # 短期借款 900 已含长期债务到期的 800：两项相加（再加一年以上 100）会超过负债合计，改为只取较大的一项
        reported = {"ShortTermBorrowings": 900.0, "LongTermDebtCurrent": 800.0, "LongTermDebtNoncurrent": 100.0, "LongTermDebt": 900.0}
        self.assertEqual(compose(reported).total, 1800.0)
        capped = compose({**reported, "Liabilities": 1500.0})
        self.assertEqual((capped.total, capped.short_term, capped.long_term), (1000.0, 900.0, 100.0))

    def test_single_instruments_and_nothing_reported(self):
        notes = compose({"SeniorLongTermNotes": 16910.0, "SeniorNotesCurrent": 1299.0, "LongTermLoansPayable": 686.0})
        self.assertEqual((notes.total, notes.basis), (18209.0, tags.DEBT_BASIS_SINGLE_INSTRUMENT))
        self.assertNotIn(notes.basis, tags.DEBT_COMPLETE_BASES)
        none = compose({})
        self.assertEqual(none, tags.DebtFigures(None, None, None, tags.DEBT_BASIS_NOT_REPORTED))

    def test_every_incomplete_basis_has_a_page_note(self):
        bases = {getattr(tags, name) for name in dir(tags) if name.startswith("DEBT_BASIS_")}
        self.assertEqual(set(load_rules().labels["debt_basis_notes"]), bases - set(tags.DEBT_COMPLETE_BASES))


# ------------------------------------------------------------------ 三处摘录口径一致

YEARS = (("2024-01-01", "2024-12-31", 2024, "K24", "2025-02-20"), ("2025-01-01", "2025-12-31", 2025, "K25", "2026-02-20"))
Q_START, Q_END, PRIOR_Q_END = "2026-01-01", "2026-06-30", "2025-06-30"


def _annual(values, flow):
    return [{"end": end, "val": val, "form": "10-K", "fy": fy, "fp": "FY", "filed": filed, "accn": accn, **({"start": start} if flow else {})}
            for (start, end, fy, accn, filed), val in zip(YEARS, values) if val is not None]


def _usd(rows):
    return {"units": {"USD": rows}}


def _companyfacts():
    flow = lambda a, b, prior_ytd, ytd: _usd(_annual((a, b), True) + [  # noqa: E731
        {"start": "2025-01-01", "end": PRIOR_Q_END, "val": prior_ytd, "form": "10-Q", "fy": 2025, "fp": "Q2", "filed": "2025-08-01", "accn": "Q25"},
        {"start": Q_START, "end": Q_END, "val": ytd, "form": "10-Q", "fy": 2026, "fp": "Q2", "filed": "2026-08-01", "accn": "Q26"}])
    instant = lambda a, b, q=None: _usd(_annual((a, b), False) + (  # noqa: E731
        [{"end": Q_END, "val": q, "form": "10-Q", "filed": "2026-08-01", "accn": "Q26"}] if q is not None else []))
    gaap = {
        "Revenues": flow(900.0, 1000.0, 450.0, 600.0), "CostOfRevenue": flow(380.0, 400.0, 180.0, 230.0),
        "OperatingIncomeLoss": flow(180.0, 200.0, 90.0, 150.0), "NetIncomeLoss": flow(130.0, 150.0, 70.0, 110.0),
        "NetCashProvidedByUsedInOperatingActivities": flow(240.0, 260.0, 120.0, 170.0),
        "PaymentsToAcquirePropertyPlantAndEquipment": flow(50.0, 60.0, 25.0, 45.0),
        "Assets": instant(18000.0, 20000.0, 24000.0), "Liabilities": instant(11000.0, 12000.0, 13000.0),
        "StockholdersEquity": instant(7000.0, 8000.0, 11000.0),
        "CashAndCashEquivalentsAtCarryingValue": instant(280.0, 300.0, 420.0),
        # 2024：没有一年内到期的部分；2025：999 转入一年内到期；2026 年二季度末：已偿还，只剩一年以上的 7469
        "LongTermDebt": instant(8463.0, 8468.0, 7469.0),
        "LongTermDebtNoncurrent": instant(8463.0, 7469.0, 7469.0),
        "LongTermDebtCurrent": instant(None, 999.0),
        "WeightedAverageNumberOfDilutedSharesOutstanding": {"units": {"shares": [
            {"start": "2024-01-01", "end": "2024-12-31", "val": 100.0, "form": "10-K", "filed": "2025-02-20"},
            {"start": "2025-01-01", "end": "2025-12-31", "val": 100.0, "form": "10-K", "filed": "2026-02-20"},
            {"start": Q_START, "end": Q_END, "val": 99.0, "form": "10-Q", "filed": "2026-08-01"}]}},
    }
    return {"cik": 1, "entityName": "TEST CO", "facts": {"us-gaap": gaap}}


class TestExtractionsShareOneBasis(unittest.TestCase):
    def setUp(self):
        self.raw = _companyfacts()
        self.facts = OfficialSecEdgarCollector.extract_aligned_financial_facts(self.raw, ticker="TEST")
        self.table = OfficialSecEdgarCollector.convert_to_dossier_patch(self.facts)["raw_financials_table"]

    def test_annual_extraction(self):
        self.assertEqual(self.facts.fiscal_year_end, "2025-12-31")
        self.assertEqual((self.facts.total_debt, self.facts.short_term_debt, self.facts.long_term_debt), (8468.0, 999.0, 7469.0))
        self.assertEqual(self.facts.total_debt_prior, 8463.0)
        self.assertEqual((self.table["total_debt"], self.table["short_term_debt"], self.table["long_term_debt"]), (8468.0, 999.0, 7469.0))
        self.assertIn(self.table["total_debt_basis"], tags.DEBT_COMPLETE_BASES)

    def test_multi_year_history(self):
        history = {row["fiscal_year"]: row["total_debt"] for row in extract_multi_year_history(OfficialSecEdgarCollector, self.raw)}
        self.assertEqual(history, {2024: 8463.0, 2025: 8468.0})

    def test_latest_quarter(self):
        ttm, note = build_trailing_twelve_months(self.raw, dict(self.table), load_valuation_params()["financial_basis"])
        self.assertIsNotNone(ttm, note)
        self.assertEqual((ttm["total_debt"], ttm["short_term_debt"], ttm["long_term_debt"]), (7469.0, 0.0, 7469.0))
        # 表里写明哪些时点科目确实取自季度末，供个股分析判断能不能用季度末的数
        self.assertEqual(set(ttm["quarter_end_items"]), {"cash", "total_debt", "shares"})
        self.assertNotIn("有息负债", note)


if __name__ == "__main__":
    unittest.main()

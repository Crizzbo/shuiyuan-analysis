# -*- coding: utf-8 -*-
"""日报标注公司深度档案截至财年回归：
- 档案文字引用的最近财年早于最新已审计年报：推荐卡注明两者财年，说明卡片估值按最新官方财报；
- 档案未过时、没有档案、旧快照：不标注；
- 快照从公司页同一出处（basis_notice）记录财年，不记提示长文本。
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


def stale(ticker, cited=2024, latest=2025):
    s = snap(ticker, 100.0, 160.0)
    s["dossier_basis"] = {"cited_fiscal_year": cited, "latest_fiscal_year": latest, "latest_period_end": f"{latest}-06-30"}
    return s


class TestDossierNote(unittest.TestCase):
    def test_stale_dossier_marked_on_card(self):
        data = build([stale("MSFT")])
        note = data["recommended_stocks"][0]["dossier_note"]
        self.assertIn("停在 FY2024", note)
        self.assertIn("最新已审计年报为 FY2025", note)

    def test_silent_cases(self):
        self.assertIsNone(dbi.dossier_basis_note(snap("OLD", 100.0, 160.0)))  # 旧快照 / 档案未过时
        self.assertIsNone(dbi.dossier_basis_note({**snap("NA", 100.0, 160.0), "dossier_basis": None}))
        data = build([snap("FRESH", 100.0, 160.0)])
        self.assertNotIn("dossier_note", data["recommended_stocks"][0])


class _Svc:
    def __init__(self, notice):
        self.notice = notice

    def get_company_analysis(self, ticker):
        return {"ok": True, "data": {"quantitative_probes": {}, "ai_qualitative_analysis": (
            {"basis_notice": self.notice} if self.notice else {})}}


class TestSnapshotRecordsYears(unittest.TestCase):
    def test_years_only(self):
        out = company_page_summary(_Svc({"cited_fiscal_year": 2024, "latest_fiscal_year": 2025,
                                         "latest_period_end": "2025-06-30", "text": "长文本"}), "MSFT")
        self.assertEqual(out["dossier_basis"], {"cited_fiscal_year": 2024, "latest_fiscal_year": 2025,
                                                "latest_period_end": "2025-06-30"})
        self.assertIsNone(company_page_summary(_Svc(None), "NVDA")["dossier_basis"])


if __name__ == "__main__":
    unittest.main()

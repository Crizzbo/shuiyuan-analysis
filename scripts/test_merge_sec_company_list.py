# -*- coding: utf-8 -*-
"""把 SEC 最新名单并入本地名册：只补主要交易所的主代码、只增不删、改代码后新代码成为主代码。"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_reporting.terminal_mixins._common import sec_primary_listing, sec_size_rank  # noqa: E402
from scripts.merge_sec_company_list import fill_industry_ledger, merge_new_companies  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402


def _row(cik, code):
    return {"cik_str": cik, "ticker": code, "title": f"{code} INC"}


LOCAL = [_row(1, "BIG"), _row(2, "MID"), _row(3, "OLD"), _row(4, "SML"), _row(5, "OTCF"), _row(3, "OLDW")]
SEC = [
    [1, "BIG INC", "BIG", "NYSE"], [10, "FRESH INC", "FRSH", "Nasdaq"], [2, "MID INC", "MID", "NYSE"],
    [3, "NEWNAME INC", "NEWN", "Nasdaq"], [5, "UPLIST INC", "UPLS", "NYSE"], [4, "SML INC", "SML", "NYSE"],
    [11, "FILED ONLY INC", "FILD", None], [12, "FOREIGN PLC", "FRGNY", "OTC"],
    [5, "UPLIST INC", "OTCF", "OTC"], [1, "BIG INC", "BIG-PA", "NYSE"], [10, "FRESH INC", "FRSHW", "Nasdaq"],
]


class MergeTests(unittest.TestCase):
    def setUp(self):
        self.merged, self.added = merge_new_companies(LOCAL, SEC)
        self.codes = [r["ticker"] for r in self.merged]

    def test_adds_only_main_codes_on_main_exchanges(self):
        self.assertEqual({a["ticker"]: (a["kind"], a["old_code"]) for a in self.added},
                         {"FRSH": ("NEW", None), "NEWN": ("RENAMED", "OLD"), "UPLS": ("NEW_MAIN_CODE", "OTCF")})

    def test_nothing_is_removed_or_reordered(self):
        self.assertEqual([r for r in self.merged if r in LOCAL], LOCAL)
        self.assertEqual(len(self.codes), len(set(self.codes)))

    def test_running_twice_adds_nothing(self):
        again, added = merge_new_companies(self.merged, SEC)
        self.assertEqual((again, added), (self.merged, []))

    def test_new_code_becomes_the_main_code(self):
        root = project_temp(self, "company-list-")
        (root / "universe").mkdir(parents=True)
        (root / "universe" / "sec_company_tickers.json").write_text(
            json.dumps({str(i): r for i, r in enumerate(self.merged)}), encoding="utf-8")
        primary, rank = sec_primary_listing(root), sec_size_rank(root)
        self.assertEqual([primary[c] for c in ("OLD", "OLDW", "OTCF", "FRSH")], ["NEWN", "NEWN", "UPLS", "FRSH"])
        self.assertLess(rank["FRSH"], rank["SML"])

    def test_industry_ledger_keeps_what_is_there(self):
        ledger = {"count": 1, "records": {"BIG": {"cik": "0000000001", "sic": "1000"}}}
        kept = copy.deepcopy(ledger["records"]["BIG"])
        info = {"sic": "2834", "sic_desc": "Pharmaceutical Preparations", "exchanges": ["Nasdaq"], "fye": "1231"}
        count = fill_industry_ledger(ledger, SEC, {"1": info, "3": info, "5": info, "10": {**info, "sic": ""}})
        self.assertEqual((count, ledger["count"]), (2, 3))
        self.assertEqual(set(ledger["records"]), {"BIG", "NEWN", "UPLS"})  # 只登记主代码，旧代码与附属证券不登记
        self.assertEqual(ledger["records"]["BIG"], kept)
        self.assertEqual(ledger["records"]["NEWN"], {"cik": "0000000003", **info})


if __name__ == "__main__":
    unittest.main()

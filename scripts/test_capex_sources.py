# -*- coding: utf-8 -*-
"""资本开支取不到的公司（2026-12-14.30）。

1. 补充科目：飞机租赁公司的“飞机购置付款”、国际准则公司固定资产附注的本年新增，排在已有补充科目之后；
2. 国际准则公司的折旧科目；
3. 年报现金流量表页面摘录（康菲、菲利普斯 66、NextEra）：经营现金流对得上才用；
4. 仍取不到时，估值按“折旧 × 行业资本开支/折旧比”估资本开支，诊断里注明；开关关掉恢复旧做法；
5. 比值、依据在估值参数页列出。
"""

import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_core.engines import sec_filing_capex_excerpts as ex  # noqa: E402
from financial_core.engines import sec_xbrl_tags as tags  # noqa: E402
from financial_core.engines import sec_edgar_collector as sec  # noqa: E402
from financial_core.engines.valuation_params import load_base_valuation_params  # noqa: E402

SEC_DIR = PROJECT_ROOT / "data" / "official_filings" / "sec"
EXCERPTS = ["data/browser-search/sec-capex-reviewed-20261214.json"]


def _facts(cik: int):
    path = SEC_DIR / f"CIK{cik:010d}.json"
    if not path.is_file():
        raise unittest.SkipTest(f"缺少 {path.name}")
    return json.loads(path.read_text(encoding="utf-8"))


def _params(**fin_overrides):
    params = copy.deepcopy(load_base_valuation_params())
    params["financial_basis"].update(fin_overrides)
    return params


class FallbackTags(unittest.TestCase):
    def test_extra_tags_come_last_in_order(self):
        values = {"PaymentsForFlightEquipment": -50.0, "AdditionsOtherThanThroughBusinessCombinationsPropertyPlantAndEquipment": 70.0}
        value_of = lambda group: values.get(group[0])  # noqa: E731
        self.assertEqual(tags.fallback_capex(value_of), (None, None))
        extra = ("PaymentsForFlightEquipment", "AdditionsOtherThanThroughBusinessCombinationsPropertyPlantAndEquipment")
        self.assertEqual(tags.fallback_capex(value_of, extra_tags=extra), (50.0, "PaymentsForFlightEquipment"))
        values["PaymentsToAcquireMachineryAndEquipment"] = 10.0
        self.assertEqual(tags.fallback_capex(value_of, extra_tags=extra), (10.0, "PaymentsToAcquireMachineryAndEquipment"))

    def test_depreciation_tags_extend_only_when_configured(self):
        self.assertEqual(tags.depreciation_tags({}), tags.DEPRECIATION_TAGS)
        got = tags.depreciation_tags({"depreciation_extra_tags": ["DepreciationAndAmortisationExpense", "Depreciation"]})
        self.assertEqual(got, tags.DEPRECIATION_TAGS + ("DepreciationAndAmortisationExpense",))

    def test_config_lists_the_new_sources(self):
        fin = load_base_valuation_params()["financial_basis"]
        self.assertIn("PaymentsForFlightEquipment", fin["capex_extra_fallback_tags"])
        self.assertIn("DepreciationAndAmortisationExpense", fin["depreciation_extra_tags"])
        self.assertTrue(fin["capex_from_filing_excerpts"])
        proxy = fin["capex_from_depreciation_proxy"]
        self.assertTrue(proxy["enabled"])
        self.assertTrue(0.5 <= proxy["default_ratio"] <= 1.5)
        self.assertGreater(proxy["by_industry"]["regulated_utilities"], 1.5)


class FilingExcerpts(unittest.TestCase):
    def test_used_only_when_operating_cash_flow_matches(self):
        self.assertEqual(ex.capital_expenditure("1163165", "2025-12-31", 19_796_000_000, EXCERPTS, 0.001), 12_553_000_000)
        self.assertIsNone(ex.capital_expenditure("1163165", "2025-12-31", 18_000_000_000, EXCERPTS, 0.001))
        self.assertIsNone(ex.capital_expenditure("1163165", "2022-12-31", 19_796_000_000, EXCERPTS, 0.001))
        # NextEra：四行相加，不扣出售收入
        self.assertEqual(ex.capital_expenditure("753308", "2025-12-31", 12_485_000_000, EXCERPTS, 0.001),
                         (8_719 + 15_332 + 553 + 2) * 1_000_000)

    def test_collector_reads_excerpt_and_switch_restores_old(self):
        raw = _facts(1163165)  # COP
        facts = sec.OfficialSecEdgarCollector.extract_aligned_financial_facts(raw)
        self.assertEqual((facts.capex, facts.capex_basis), (12_553_000_000, ex.EXCERPT_BASIS))
        with patch.object(sec, "load_valuation_params", return_value=_params(capex_from_filing_excerpts=False)):
            old = sec.OfficialSecEdgarCollector.extract_aligned_financial_facts(raw)
        self.assertIsNone(old.capex)

    def test_flight_equipment_and_ifrs_depreciation(self):
        aer = sec.OfficialSecEdgarCollector.extract_aligned_financial_facts(_facts(1378789))
        self.assertEqual(aer.capex_basis, "PaymentsForFlightEquipment")
        self.assertGreater(aer.capex, 0)
        vale = _facts(917851)
        got = sec.OfficialSecEdgarCollector.extract_aligned_financial_facts(vale)
        self.assertGreater(got.depreciation or 0, 0)
        with patch.object(sec, "load_valuation_params", return_value=_params(depreciation_extra_tags=[], capex_extra_fallback_tags=[])):
            old = sec.OfficialSecEdgarCollector.extract_aligned_financial_facts(vale)
        self.assertIsNone(old.depreciation)
        self.assertIsNone(old.capex)


class DepreciationProxy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService
        cls.svc = WatersourceTerminalService()
        cls.quotes = {"DTE": {"ticker": "DTE", "price": 135.0, "raw_price": 135.0, "is_valid": True, "market": "US",
                              "currency": "USD", "timestamp_iso": "2026-12-11T21:00:00Z", "staleness_status": "fresh",
                              "data_status": "VERIFIED"},
                      "^TNX": {"ticker": "^TNX", "price": 4.5, "is_valid": True, "market": "US",
                               "timestamp_iso": "2026-12-11T21:00:00Z"}}

    def _run(self):
        return self.svc.auto_calculate_company_valuation("DTE", quotes_map=self.quotes, as_of_iso="2026-12-11T21:00:00Z",
                                                         skip_ledger_verify=True)

    def tearDown(self):
        import subprocess
        subprocess.run(["git", "checkout", "-q", "--", "data/financial"], cwd=PROJECT_ROOT, check=False)

    def test_utility_with_custom_capex_tag_is_valued_with_estimate(self):
        code, env = self._run()
        self.assertEqual(code, 200, env.get("error"))
        diags = " ".join(env["data"].get("valuation_diagnostics") or [])
        self.assertIn("资本开支/折旧比", diags)
        self.assertNotIn("扩张期资本开支", diags)

    def test_switch_off_restores_waiting(self):
        from financial_reporting.terminal_mixins import valuation_mixin as vm
        params = _params()
        params["financial_basis"]["capex_from_depreciation_proxy"]["enabled"] = False
        with patch.object(vm, "load_valuation_params", return_value=params):
            code, env = self._run()
        self.assertNotEqual(code, 200)


class ParamsPage(unittest.TestCase):
    def test_ratio_and_evidence_listed(self):
        from financial_reporting.valuation_param_catalog import build_valuation_param_catalog
        cat = build_valuation_param_catalog()
        self.assertIn("capex_proxy", cat["evidence"]["method"])
        util = next(i for i in cat["industries"] if i["industry_id"] == "regulated_utilities")
        item = next(p for p in util["params"] if p["key"] == "capex_proxy_ratio")
        self.assertGreater(item["value"], 1.5)
        self.assertEqual(item["evidence"]["verdict"], "用本行业比值")
        keys = {c["key"] for c in cat["common"]}
        self.assertTrue({"capex_proxy_on", "capex_proxy_default", "capex_excerpts_on"} <= keys)


if __name__ == "__main__":
    unittest.main()

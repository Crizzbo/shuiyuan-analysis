"""列表页估值索引的规则版本回归。

覆盖：按旧估值规则算出的记录读取时不出数；按市场重算只覆盖该市场已收录记录；
记录带规则版本、估值时间与财报是否官方来源；财报未核实的估值不进价值优选。
全部离线：索引写入项目 .cache 临时目录，估值服务用桩代替，不读写 data/。
"""

import json
from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_reporting import screener_valuation_indexer as svi  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402


def _write_index(data_dir: Path, records):
    path = data_dir / svi.INDEX_REL_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"version": "1.0.0", "records": records}, ensure_ascii=False), encoding="utf-8")
    return path


def _ok(fair, mos, stamp, **extra):
    return {"valuation_status": "OK", "fair_value": fair, "margin_of_safety_pct": mos, **stamp, **extra}


class TestStaleRules(unittest.TestCase):
    def setUp(self):
        self.data_dir = project_temp(self, "screener-index-") / "data"
        self.stamp = svi.current_rule_stamp()

    def test_records_from_older_rules_show_no_value(self):
        old = {"valuation_params_version": "2026-11-01.1", "base_rates_version": self.stamp["base_rates_version"]}
        _write_index(self.data_dir, {
            "NEW": _ok(120.0, 20.0, self.stamp),
            "RI": _ok(50.0, 5.0, {**self.stamp, "base_rates_version": None}),   # 没用历史规律表的估值
            "OLD": _ok(58.7, -300.0, old),
            "LEGACY": {"valuation_status": "OK", "fair_value": 10.0, "margin_of_safety_pct": 1.0},  # 改版前无版本
            "BAD": {"valuation_status": "UNAVAILABLE", "fair_value": None, **self.stamp, "base_rates_version": None},
        })
        idx = svi.load_screener_valuation_index(self.data_dir)
        self.assertEqual((idx["NEW"]["fair_value"], idx["RI"]["fair_value"]), (120.0, 50.0))
        for tk in ("OLD", "LEGACY"):
            self.assertEqual(idx[tk]["valuation_status"], svi.STALE_RULES_STATUS)
            self.assertIsNone(idx[tk]["fair_value"])
            self.assertIsNone(idx[tk]["margin_of_safety_pct"])
        self.assertEqual(idx["BAD"]["valuation_status"], "UNAVAILABLE")
        old_base = {**self.stamp, "base_rates_version": "older-table"}
        self.assertFalse(svi.is_current_rule(_ok(1.0, 1.0, old_base), self.stamp))

    def test_market_refresh_covers_that_market_and_keeps_raw_records(self):
        _write_index(self.data_dir, {
            "AAA": _ok(1.0, 1.0, {"valuation_params_version": "old"}),
            "7203": _ok(2.0, 2.0, {"valuation_params_version": "old"}),
        })
        universe = [{"ticker": "AAA", "market": "US"}, {"ticker": "BBB", "market": "US"}, {"ticker": "7203", "market": "JP"}]
        svc = mock.Mock(data_dir=self.data_dir)
        svc._get_full_universe_index.return_value = universe
        svc._read_latest_raw_quotes.return_value = ({}, "2026-12-04T21:00:00+00:00")
        seen = []

        def fake_record(_svc, item, **_kw):
            seen.append(item["ticker"])
            return item["ticker"], _ok(9.0, 9.0, self.stamp)

        with mock.patch.object(svi, "_extract_index_record", side_effect=fake_record):
            res = svi.build_screener_valuation_index(svc, market="US")
        self.assertEqual((seen, res["updated"]), (["AAA"], 1))  # BBB 未收录、7203 属日股，都不重算
        raw = json.loads((self.data_dir / svi.INDEX_REL_PATH).read_text(encoding="utf-8"))["records"]
        self.assertEqual(raw["7203"]["valuation_params_version"], "old")  # 未重算的原样保留，读取时不出数
        idx = svi.load_screener_valuation_index(self.data_dir)
        self.assertEqual((idx["AAA"]["fair_value"], idx["7203"]["valuation_status"]), (9.0, svi.STALE_RULES_STATUS))


class TestRecordStamp(unittest.TestCase):
    def test_record_carries_rule_version_and_filing_flag(self):
        stamp = svi.current_rule_stamp()

        def valuation(provenance):
            return 200, {"ok": True, "data": {
                "valuation_params_version": stamp["valuation_params_version"],
                "capital_cost_wacc": {"base_rates_version": stamp["base_rates_version"]},
                "valuation_corridor": {"base_fair_value": {"value_per_share": 100.0}, "margin_of_safety_pct": 25.0},
                "underlying_facts": {"filing_provenance": provenance, "period_end": "FY2024"},
                "valuation_mode": "DCF",
            }}

        svc = mock.Mock(data_dir=project_temp(self, "screener-rec-") / "data")
        with mock.patch.object(svi, "load_sec_history_and_quarter", return_value=(None, None)), \
                mock.patch.object(svi.AIEngineAdapter, "get_analysis", return_value={}):
            for provenance, verified in (("SEC_EDGAR_COMPANYFACTS", True), ("UNVERIFIED", False)):
                svc.auto_calculate_company_valuation.return_value = valuation(provenance)
                _, rec = svi._extract_index_record(svc, {"ticker": "AAA", "market": "US"}, as_of_iso="2026-12-04T21:00:00+00:00")
                self.assertTrue(svi.is_current_rule(rec, stamp))
                self.assertEqual((rec["filing_verified"], rec["period_end"]), (verified, "FY2024"))
                self.assertEqual((rec["fair_value"], rec["quote_as_of"]), (100.0, "2026-12-04T21:00:00+00:00"))
                self.assertTrue(rec["valued_at"].endswith("Z"))


if __name__ == "__main__":
    unittest.main()

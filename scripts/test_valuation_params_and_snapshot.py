"""估值参数外置与每日分析快照回归。

1. 估值假设全部来自 config/valuation_params.json：改参数文件即改结果，结果记录参数版本；
2. 分析快照只追加不覆盖、同日内容不变不重复写、按交易所当地日期归档；
3. 页面优先展示与当前行情同一交易日的快照，不再现场重算；没有快照才实时试算。
全部在项目 .cache 临时目录内运行，不读写 data/。
"""

import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines import valuation_corridor_builder as vcb  # noqa: E402
from financial_core.engines.valuation_params import (  # noqa: E402
    load_valuation_params,
    pick_by_membership,
    valuation_params_version,
)
from financial_reporting import analysis_snapshot as snap_mod  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402

SCENARIO_ARGS = dict(
    clean_ticker="ZZZ", market="US", industry_id="retail", rev=1e9, op_inc=2e8, net_debt=None,
    market_equity=5e9, risk_free_rate=0.04, base_wacc=0.07, long_run_wacc=0.09, base_terminal_wacc=0.075,
    long_run_terminal_wacc=0.09, raw_growth=None,
    raw_rev_cagr=None, raw_fcf_cagr=None, adj_discount_rate=None, adj_terminal_growth=None,
)


class TestValuationParams(unittest.TestCase):
    def test_params_file_is_versioned_and_drives_results(self):
        self.assertTrue(valuation_params_version())
        base = vcb.build_growth_and_discount_scenarios(**SCENARIO_ARGS, diagnostics=[])
        self.assertEqual(base["params_version"], valuation_params_version())
        fallback = load_valuation_params()["growth"]["fallback_paths"][-1]["rates"]
        self.assertEqual(base["base_growth_rates"][: len(fallback)], fallback)
        self.assertEqual(len(base["base_growth_rates"]), load_valuation_params()["forecast_years"])

        changed = copy.deepcopy(load_valuation_params())
        changed["version"] = "test"
        changed["discount"]["terminal_growth"]["US"] = 0.02
        with patch.object(vcb, "load_valuation_params", return_value=changed):
            out = vcb.build_growth_and_discount_scenarios(**SCENARIO_ARGS, diagnostics=[])
        self.assertEqual((out["params_version"], out["base_terminal_growth"]), ("test", 0.02))

    def test_membership_rules_match_in_order_and_require_default(self):
        rules = [{"tickers": ["NVDA"], "v": 1}, {"industries": ["autos"], "v": 2}, {"v": 3}]
        self.assertEqual([pick_by_membership(rules, ticker=t, industry=i)["v"]
                          for t, i in (("NVDA", "autos"), ("F", "autos"), ("F", "retail"))], [1, 2, 3])
        with self.assertRaises(ValueError):
            pick_by_membership(rules[:2], ticker="F", industry="retail")


def _fake_service(data_dir, price=145.99, fair=57.97, ok=True):
    svc = MagicMock()
    svc.data_dir = data_dir
    svc._read_latest_raw_quotes.return_value = ({"NVDA": {
        "price": price, "timestamp_iso": "2026-12-03T21:00:00Z", "session_type": "regular_trading",
        "data_status": "FRESH", "source_file": "x_NVDA_market_quote.json", "market": "US",
    }}, "2026-12-04T03:40:00Z")
    envelope = ({"ok": True, "data": {"valuation_corridor": {"base_fair_value": {"value_per_share": fair}}}}
                if ok else {"ok": False, "error": {"code": "VALUATION_INPUT_BLOCKED", "message": "等待补全财报"}})
    svc.auto_calculate_company_valuation.return_value = (200 if ok else 422, envelope)
    return svc


class TestAnalysisSnapshot(unittest.TestCase):
    def setUp(self):
        self.data_dir = project_temp(self, "snapshot-") / "data"

    def test_trading_date_follows_exchange_local_day(self):
        self.assertEqual(snap_mod.quote_trading_date({"timestamp_iso": "2026-12-03T21:00:00Z"}, "US"), "2026-12-03")
        self.assertEqual(snap_mod.quote_trading_date({"timestamp_iso": "2026-12-03T23:30:00Z"}, "JP"), "2026-12-04")
        self.assertIsNone(snap_mod.quote_trading_date({}, "US"))

    def test_append_only_and_deduplicated(self):
        first = snap_mod.write_snapshot(self.data_dir, snap_mod.build_snapshot(_fake_service(self.data_dir), "nvda"))
        again = snap_mod.write_snapshot(self.data_dir, snap_mod.build_snapshot(_fake_service(self.data_dir), "NVDA"))
        self.assertEqual(first, again)  # 内容未变不重复写
        changed = snap_mod.write_snapshot(self.data_dir, snap_mod.build_snapshot(_fake_service(self.data_dir, fair=60.0), "NVDA"))
        self.assertNotEqual(first, changed)
        self.assertTrue(first.exists())  # 旧快照保留
        self.assertEqual(first.parent.name, "2026-12-03")
        latest = snap_mod.read_latest_snapshot(self.data_dir, "NVDA")
        self.assertEqual(latest["valuation"]["valuation_corridor"]["base_fair_value"]["value_per_share"], 60.0)
        self.assertEqual(latest["valuation_params_version"], valuation_params_version())

    def test_blocked_valuation_recorded_with_reason(self):
        snap = snap_mod.build_snapshot(_fake_service(self.data_dir, ok=False), "NVDA")
        self.assertEqual((snap["status"], snap["valuation"], snap["blocked_reason"]["message"]),
                         ("BLOCKED", None, "等待补全财报"))

    def test_refuses_snapshot_without_trading_date(self):
        svc = _fake_service(self.data_dir)
        svc._read_latest_raw_quotes.return_value = ({}, "2026-12-04T03:40:00Z")
        with self.assertRaises(ValueError):
            snap_mod.write_snapshot(self.data_dir, snap_mod.build_snapshot(svc, "NVDA"))

    def test_display_marks_snapshot_current_only_for_same_trading_day(self):
        snap_mod.write_snapshot(self.data_dir, snap_mod.build_snapshot(_fake_service(self.data_dir), "NVDA"))
        same_day = snap_mod.snapshot_for_display(self.data_dir, "NVDA", {"timestamp_iso": "2026-12-03T22:00:00Z"}, "US")
        next_day = snap_mod.snapshot_for_display(self.data_dir, "NVDA", {"timestamp_iso": "2026-12-04T21:00:00Z"}, "US")
        self.assertTrue(same_day["is_current"])
        self.assertFalse(next_day["is_current"])
        self.assertIsNone(snap_mod.snapshot_for_display(self.data_dir, "AAPL", {}, "US"))


class TestCompanyAnalysisReadsSnapshot(unittest.TestCase):
    """页面估值：有当日快照时直接读快照，不调用估值计算。"""

    @classmethod
    def setUpClass(cls):
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService

        cls.svc = WatersourceTerminalService()

    def _analysis(self, snapshot):
        target = "financial_reporting.terminal_mixins.company_analysis_mixin.snapshot_for_display"
        live = MagicMock(return_value=(200, {"ok": True, "data": {"from": "live"}}))
        with patch(target, return_value=snapshot), patch.object(self.svc, "auto_calculate_company_valuation", live):
            data = self.svc.get_company_analysis("NVDA")["data"]
        return data, live

    def test_current_snapshot_served_without_recalculation(self):
        snapshot = {"is_current": True, "valuation": {"from": "snapshot"}, "blocked_reason": None,
                    "trading_date": "2026-12-03", "generated_at": "t", "valuation_params_version": "v", "snapshot_file": "f"}
        data, live = self._analysis(snapshot)
        live.assert_not_called()
        # 快照内容原样返回，只有公司名按名称表重查（config/company_names.json）
        self.assertEqual(data["automated_valuation"], {"from": "snapshot", "company_name": "英伟达"})
        self.assertEqual(data["valuation_source"]["kind"], "SNAPSHOT")

    def test_stale_or_missing_snapshot_falls_back_to_labelled_live_calculation(self):
        data, live = self._analysis({"is_current": False, "trading_date": "2026-12-01"})
        live.assert_called_once()
        self.assertEqual(data["automated_valuation"], {"from": "live"})
        self.assertEqual(data["valuation_source"], {"kind": "LIVE", "stale_snapshot_date": "2026-12-01"})


if __name__ == "__main__":
    unittest.main()

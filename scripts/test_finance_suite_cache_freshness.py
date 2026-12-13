"""25 模型核算缓存的行情时效守卫。

缓存结果里含“报价是否有效”的判定，而该判定随时间推移会变（周五盘中有效，周一可能已过期）。
读取缓存时必须按当前时间重新判定报价状态，与落盘时不一致则重算，不得把旧时段结论当作当前结论。
本测试不运行真实核算、不读写 data/indicators，全部在临时目录内完成。
"""

import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_reporting import comprehensive_finance_suite as suite  # noqa: E402
from financial_reporting.watersource_terminal_service import WatersourceTerminalService  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402

FRESH_QUOTE = {
    "ticker": "NVDA", "price": 147.16, "is_valid": True, "data_status": "PREVIOUS_CLOSE",
    "session_type": "previous_close", "source_file": "20261130T125026_827848Z_NVDA_market_quote.json",
}
STALE_QUOTE = dict(FRESH_QUOTE, price=None, is_valid=False, data_status="STALE_BLOCKED", session_type="stale_blocked")


class TestFinanceSuiteCacheFreshness(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.svc = WatersourceTerminalService()

    def setUp(self) -> None:
        self.cache_dir = project_temp(self, "suite-cache-")
        for p in (
            patch.object(suite, "suite_cache_dir", lambda _data_dir: self.cache_dir),
            patch.object(suite, "run_all_25_financial_models", return_value={"ticker": "NVDA", "as_of": "RECOMPUTED"}),
        ):
            self.mocked = p.start()
            self.addCleanup(p.stop)

    def _write_cache(self, quote_basis) -> None:
        cached = {
            "engine_version": suite.SUITE_ENGINE_VERSION, "ticker": "NVDA", "total_models": 25,
            "as_of": "CACHED", "models": [],
        }
        if quote_basis is not None:
            cached["quote_basis"] = quote_basis
        (self.cache_dir / "finance_calc_NVDA.json").write_text(json.dumps(cached), encoding="utf-8")

    def _models_with_quote(self, quote):
        with patch.object(self.svc, "_read_latest_raw_quotes", return_value=({"NVDA": quote}, "now")):
            return self.svc.get_finance_models("NVDA")

    def test_cache_reused_when_quote_state_unchanged(self):
        self._write_cache(suite.quote_basis_fingerprint({"NVDA": FRESH_QUOTE}, "NVDA"))
        res = self._models_with_quote(FRESH_QUOTE)
        self.assertEqual(res["data"]["as_of"], "CACHED")
        self.mocked.assert_not_called()

    def test_recomputed_when_quote_turned_stale_since_caching(self):
        # 落盘时报价有效；时间推移后同一份行情被判为过期，缓存的“有效”结论不得再用
        self._write_cache(suite.quote_basis_fingerprint({"NVDA": FRESH_QUOTE}, "NVDA"))
        res = self._models_with_quote(STALE_QUOTE)
        self.assertEqual(res["data"]["as_of"], "RECOMPUTED")
        self.mocked.assert_called_once()

    def test_legacy_cache_without_quote_state_is_recomputed(self):
        self._write_cache(None)
        res = self._models_with_quote(FRESH_QUOTE)
        self.assertEqual(res["data"]["as_of"], "RECOMPUTED")


if __name__ == "__main__":
    unittest.main()

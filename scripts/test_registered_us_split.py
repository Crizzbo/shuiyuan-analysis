# -*- coding: utf-8 -*-
"""登记过的美股拆股：财报期在生效日之前、股数仍是拆股前口径时按比例换算；开关关掉恢复旧做法。"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines import company_facts_normalizer as norm  # noqa: E402

_PARAMS = {"corporate_actions": {"registered_splits": True, "us_splits": {
    "SNDK": {"ratio": 8, "effective": "2026-11-19", "max_pre_split_shares": 500_000_000}}}}


class RegisteredUsSplitTest(unittest.TestCase):
    def _call(self, params, ticker="SNDK", period="2026-07-03", shares=155_000_000):
        with mock.patch.object(norm, "load_valuation_params", return_value=params):
            return norm.registered_us_split(ticker, period, shares)

    def test_pre_split_filing_is_scaled(self) -> None:
        ratio, note = self._call(_PARAMS)
        self.assertEqual(ratio, 8.0)
        self.assertIn("8 拆 1", note)

    def test_post_split_filing_untouched(self) -> None:
        self.assertIsNone(self._call(_PARAMS, period="2026-12-31"))
        self.assertIsNone(self._call(_PARAMS, shares=1_200_000_000))

    def test_unregistered_or_switched_off(self) -> None:
        self.assertIsNone(self._call(_PARAMS, ticker="AAPL"))
        off = {"corporate_actions": {**_PARAMS["corporate_actions"], "registered_splits": False}}
        self.assertIsNone(self._call(off))

    def test_shipped_config_registers_sandisk(self) -> None:
        from financial_core.engines.valuation_params import load_valuation_params
        entry = load_valuation_params()["corporate_actions"]["us_splits"]["SNDK"]
        self.assertEqual((entry["ratio"], entry["effective"]), (8, "2026-11-19"))


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
"""现金流长期高于利润的公司：近 5 年自由现金流率稳定时，转化率不按全市场规律回落。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.valuation_params import load_valuation_params  # noqa: E402
from financial_reporting.terminal_mixins import valuation_mixin as vm  # noqa: E402

MOD = "financial_reporting.terminal_mixins.valuation_mixin"

# 派拓网络 2022–2026 财年 SEC 年报营收与自由现金流（与 data 里的 companyfacts 同值）
PANW_ROWS = [
    {"revenue": 5_501_500_000.0, "free_cash_flow": 1_791_900_000.0},
    {"revenue": 6_892_700_000.0, "free_cash_flow": 2_631_200_000.0},
    {"revenue": 8_027_000_000.0, "free_cash_flow": 3_101_000_000.0},
    {"revenue": 9_221_000_000.0, "free_cash_flow": 3_469_000_000.0},
    {"revenue": 11_480_000_000.0, "free_cash_flow": 4_113_000_000.0},
]


class _Svc:
    data_dir = Path("data")
    _persistent_cash_conversion = vm.TerminalValuationMixin._persistent_cash_conversion


def _params(**pc):
    base = load_valuation_params()
    g = dict(base["growth"])
    g["persistent_conversion"] = dict(g["persistent_conversion"], **pc)
    return dict(base, growth=g)


def _run(rows, start=4.19, rev=11_480_000_000.0, fcf=4_113_000_000.0, market="US", params=None):
    diags: list = []
    with patch(f"{MOD}.load_sec_history_and_quarter", return_value=(rows, None)), \
         patch(f"{MOD}.load_valuation_params", return_value=params or load_valuation_params()):
        out = _Svc()._persistent_cash_conversion("PANW", market, start, rev, fcf, diags)
    return out, diags


class PersistentConversionTests(unittest.TestCase):
    def test_panw_history_keeps_conversion(self):
        out, diags = _run(PANW_ROWS)
        self.assertTrue(out)
        self.assertIn("33% 到 39%", diags[0])

    def test_unstable_history_falls_back(self):
        rows = [dict(r) for r in PANW_ROWS]
        rows[1]["free_cash_flow"] = 500_000_000.0
        self.assertFalse(_run(rows)[0])

    def test_negative_year_falls_back(self):
        rows = [dict(r) for r in PANW_ROWS]
        rows[0]["free_cash_flow"] = -1.0
        self.assertFalse(_run(rows)[0])

    def test_short_history_or_low_start(self):
        self.assertFalse(_run(PANW_ROWS[-3:])[0])
        self.assertFalse(_run(PANW_ROWS, start=1.2)[0])
        self.assertFalse(_run(PANW_ROWS, start=None)[0])

    def test_current_year_out_of_range(self):
        self.assertFalse(_run(PANW_ROWS, fcf=1_000_000_000.0)[0])

    def test_non_us_and_switch_off(self):
        self.assertFalse(_run(PANW_ROWS, market="JP")[0])
        self.assertFalse(_run(PANW_ROWS, params=_params(enabled=False))[0])

    def test_config_and_catalog(self):
        cfg = load_valuation_params()["growth"]["persistent_conversion"]
        self.assertTrue(cfg["enabled"])
        self.assertEqual(cfg["years"], 5)
        from financial_reporting.valuation_param_catalog import COMMON_PARAMS
        paths = {p["path"] for p in COMMON_PARAMS}
        self.assertIn("growth.persistent_conversion.enabled", paths)
        self.assertIn("adr.add_registered_other_share_classes", paths)


if __name__ == "__main__":
    unittest.main()

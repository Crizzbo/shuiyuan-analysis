# -*- coding: utf-8 -*-
"""扩张期资本开支只按折旧扣维持性开支（估值参数 2026-12-06.2）：
- 资本开支超过折旧摊销 1.5 倍、营业利润为正、非周期行业：自由现金流加回（资本开支 − 折旧），写明倍数；
- 不触发：周期行业（采矿开发投入弥补资源消耗）、营业利润不为正、倍数未超、缺折旧、现金流已远超净利润（放贷/营运资金驱动）；
- 日报卡片与初筛体检写明“估值只按折旧扣维持性开支”，未触发不写。
只用内存数据与项目配置，不读写 data/。
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_core.engines.valuation_corridor_builder import add_back_growth_capex  # noqa: E402
from financial_core.engines.valuation_params import load_valuation_params  # noqa: E402
from scripts.daily_briefing_input import growth_capex_note  # noqa: E402

# META 类：资本开支 104.4、折旧 24.9、报表自由现金流 28.6、营业利润 79.4、净利润 75.2（单位 B）
BASE = dict(fcf=28.6e9, capex=104.4e9, depreciation=24.9e9, operating_income=79.4e9, net_income=75.2e9,
            industry_id="internet_platform", currency_symbol="$")


class TestAddBackGrowthCapex(unittest.TestCase):
    def test_adds_back_spend_above_depreciation(self):
        diag = []
        fcf, growth = add_back_growth_capex(**BASE, diagnostics=diag)
        self.assertAlmostEqual(growth, 104.4e9 - 24.9e9)
        self.assertAlmostEqual(fcf, 28.6e9 + 104.4e9 - 24.9e9)
        self.assertIn("4.2 倍", diag[0])
        self.assertIn("只按折旧扣维持性开支", diag[0])
        # 资本开支以负数记账时同样按金额判断
        fcf2, growth2 = add_back_growth_capex(**{**BASE, "capex": -104.4e9}, diagnostics=[])
        self.assertEqual((fcf2, growth2), (fcf, growth))

    def test_skips(self):
        params = load_valuation_params()
        # 矿业等列在 maintenance_capex.cyclical_add_back_industries 的周期行业照常加回，这里取其余周期行业
        add_back = params["maintenance_capex"].get("cyclical_add_back_industries") or []
        cyclical = next(i for i in params["cyclical"]["industries"] if i not in add_back)
        cases = {
            "周期行业": {"industry_id": cyclical},
            "营业利润为负": {"operating_income": -1.0e9},
            "倍数未超": {"capex": 24.9e9 * 1.5},
            "缺折旧": {"depreciation": None},
            "缺资本开支": {"capex": None},
            "现金流远超净利润": {"fcf": 12.25e9, "net_income": 1.89e9, "capex": 1.64e9, "depreciation": 1.08e9},
        }
        for name, change in cases.items():
            diag = []
            fcf, growth = add_back_growth_capex(**{**BASE, **change}, diagnostics=diag)
            self.assertIsNone(growth, name)
            self.assertEqual(fcf, change.get("fcf", BASE["fcf"]), name)
            self.assertEqual(diag, [], name)


class TestBriefingNote(unittest.TestCase):
    def test_note_only_when_triggered(self):
        note = growth_capex_note({"growth_capex_added_back": 79.5e9, "capex_to_depreciation": 4.19})
        self.assertIn("4.2 倍", note)
        self.assertIn("估值偏高", note)
        self.assertIsNone(growth_capex_note({"growth_capex_added_back": None}))
        self.assertIsNone(growth_capex_note({}))


class TestConfig(unittest.TestCase):
    def test_section(self):
        params = load_valuation_params()
        self.assertGreaterEqual(params["version"], "2026-12-06.2")
        rules = params["maintenance_capex"]
        self.assertGreater(rules["capex_to_depreciation_trigger"], 1.0)
        self.assertGreater(rules["skip_when_fcf_over_net_income"], 1.0)


if __name__ == "__main__":
    unittest.main()

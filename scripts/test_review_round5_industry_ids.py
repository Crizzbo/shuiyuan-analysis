# -*- coding: utf-8 -*-
"""第五轮：估值参数里的行业名单必须用估值实际拿到的行业代号，否则规则永远不生效。"""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.industry_catalog_data import INDUSTRY_RECORDS
from financial_core.engines.valuation_params import load_valuation_params, pick_by_membership
from financial_reporting._suite_models_valuation import industry_ev_ebitda_multiple

# 不是行业代号但保留在名单里的旧写法（增量保留，不物理删除）：板块名、公司档案里的旧行业名、未入目录的细分名
LEGACY_NAMES = {
    "utilities", "metals_mining", "gold_mining",
    "cybersecurity", "cloud_infrastructure", "ai_data_center_liquid_cooling",
}


def _industry_lists(params):
    yield "discount.low_risk_industries", params["discount"]["low_risk_industries"]
    yield "growth.low_margin_cap.exempt_industries", params["growth"]["low_margin_cap"]["exempt_industries"]
    for i, rule in enumerate(params["growth"]["fallback_paths"]):
        if "industries" in rule:
            yield f"growth.fallback_paths[{i}].industries", rule["industries"]
    yield "cyclical.industries", params["cyclical"]["industries"]
    yield "cyclical.process_inventory_industries", params["cyclical"]["process_inventory_industries"]
    yield "relative_multiple.by_industry", list(params["relative_multiple"]["by_industry"])


class TestIndustryNamesMatchCatalog(unittest.TestCase):
    def test_every_name_is_a_catalog_industry_or_known_legacy(self) -> None:
        params = load_valuation_params()
        for where, names in _industry_lists(params):
            unknown = [n for n in names if n not in INDUSTRY_RECORDS and n not in LEGACY_NAMES]
            self.assertEqual(unknown, [], where)

    def test_each_list_has_a_live_industry(self) -> None:
        params = load_valuation_params()
        for where, names in _industry_lists(params):
            self.assertTrue(any(n in INDUSTRY_RECORDS for n in names), where)

    def test_sector_keys_are_catalog_sectors(self) -> None:
        sectors = {r.sector_id for r in INDUSTRY_RECORDS.values()}
        for key in load_valuation_params()["relative_multiple"]["by_sector"]:
            self.assertIn(key, sectors)


class TestRulesReachTheirIndustries(unittest.TestCase):
    def test_regulated_utilities_get_low_risk_spread(self) -> None:
        self.assertIn("regulated_utilities", load_valuation_params()["discount"]["low_risk_industries"])

    def test_mining_uses_cyclical_fallback_path(self) -> None:
        paths = load_valuation_params()["growth"]["fallback_paths"]
        mining = pick_by_membership(paths, ticker="FCX", industry="mining")["rates"]
        oil = pick_by_membership(paths, ticker="XOM", industry="oil_gas")["rates"]
        self.assertEqual(mining, oil)

    def test_ev_ebitda_anchor_by_industry_then_sector(self) -> None:
        self.assertEqual(industry_ev_ebitda_multiple("regulated_utilities", 0.06), 11.5)
        self.assertEqual(industry_ev_ebitda_multiple("food_beverage", 0.06), 15.0)
        self.assertEqual(industry_ev_ebitda_multiple("staples_retail", 0.06), 15.0)
        self.assertEqual(industry_ev_ebitda_multiple("mining", 0.06), 9.5)
        # 原本就对得上的行业保持原值
        self.assertEqual(industry_ev_ebitda_multiple("software", 0.06), 24.0)
        self.assertEqual(industry_ev_ebitda_multiple("software", 0.20), 26.5)
        self.assertEqual(industry_ev_ebitda_multiple("telecom", 0.02), 8.0)
        self.assertEqual(industry_ev_ebitda_multiple("general", 0.08), 15.5)

    def test_suite_has_no_private_multiple_table(self) -> None:
        text = (ROOT / "financial_reporting/_suite_models_valuation.py").read_text(encoding="utf-8")
        self.assertNotIn('"utilities": 11.5', text)
        self.assertIn("industry_ev_ebitda_multiple(", text)


if __name__ == "__main__":
    unittest.main()

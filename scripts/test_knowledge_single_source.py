"""行业知识库与行业目录同一份数，公司页存货快慢与行业对标同一句结论（2026-12-14）。

- financial_core/engines/industry_catalog_data.py 的营业成本率、加价率必须与 data/industry_knowledge/ 一致：
  供应链传导测算读目录，页面读知识库，两边不一致时同一行业会给出两套数；
- 公司页存货探针不再用固定 150 天判断快慢，改由行业对标按本行业健康线与警戒线给出。
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from financial_core.engines.industry_catalog_data import INDUSTRY_RECORDS  # noqa: E402


class TestCatalogMatchesKnowledgeBase(unittest.TestCase):
    def test_same_industries_same_numbers(self) -> None:
        files = sorted((ROOT / "data" / "industry_knowledge").glob("*.json"))
        self.assertEqual({p.stem for p in files}, set(INDUSTRY_RECORDS))
        for p in files:
            econ = json.loads(p.read_text(encoding="utf-8"))["economic_structure"]
            rec = INDUSTRY_RECORDS[p.stem]
            self.assertEqual(rec.typical_cogs_ratio, econ["typical_cogs_ratio"], p.stem)
            self.assertEqual(rec.typical_markup_ratio, econ["typical_markup_ratio"], p.stem)


class TestInventoryProbeHasNoFixedThreshold(unittest.TestCase):
    def test_probe_wording_is_neutral(self) -> None:
        src = (ROOT / "financial_reporting" / "terminal_mixins" / "_company_probes.py").read_text(encoding="utf-8")
        self.assertNotIn("dio < 150", src)
        self.assertIn("快慢见行业对标", src)

    def test_company_page_uses_industry_verdict(self) -> None:
        src = (ROOT / "financial_reporting" / "terminal_mixins" / "company_analysis_mixin.py").read_text(encoding="utf-8")
        self.assertIn('inventory_probe["dio_health"] = company_vs_industry["dio_verdict"]', src)


if __name__ == "__main__":
    unittest.main()

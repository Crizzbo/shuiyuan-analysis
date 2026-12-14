"""知识库行业区间与存货线由同行年报生成（2026-12-14 起，scripts/refresh_industry_benchmarks.py）。

- 毛利率区间取同行第 25 到第 75 百分位，存货健康线取中位数，警戒线取第 90 百分位；
- 样本不足 8 家的项保留原数，标明未经财报核对；原本不设存货基准的行业不新增；
- 写回时只改这三处数值并追加来源节，保留原排版，重复运行结果不变；
- 行业对标把来源说明带到页面。
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from refresh_industry_benchmarks import UNVERIFIED_ZH, compute_update, percentile, render, render_catalog  # noqa: E402

RULES = json.loads((ROOT / "config" / "industry_peer_exclusions.json").read_text(encoding="utf-8"))["knowledge_benchmarks"]
KB = ROOT / "data" / "industry_knowledge"


def _profile(dio=(40.0, 80.0)):
    return {"meta": {"industry_id": "x"},
            "economic_structure": {"typical_cogs_ratio": 0.7, "typical_markup_ratio": 1.1, "typical_gross_margin_range": [0.15, 0.45]},
            "financial_guardrails": {"dio_healthy_days": dio[0], "dio_warning_days": dio[1], "rd_capitalization_max_allowed": 0.05}}


def _rows(n, gm_start=30.0, dio_start=50.0):
    return [{"ticker": f"T{i}", "fiscal_year": 2025, "gross_margin_pct": gm_start + i, "dio_days": dio_start + 10 * i} for i in range(n)]


class TestRules(unittest.TestCase):
    def test_config(self) -> None:
        self.assertEqual((RULES["gross_margin_low_pct"], RULES["gross_margin_high_pct"]), (25, 75))
        self.assertEqual((RULES["dio_healthy_pct"], RULES["dio_warning_pct"]), (50, 90))
        self.assertEqual(RULES["min_samples"], 8)

    def test_percentile_matches_linear_interpolation(self) -> None:
        self.assertEqual(percentile([1, 2, 3, 4], 50), 2.5)
        self.assertAlmostEqual(percentile(list(range(11)), 90), 9.0)


class TestComputeUpdate(unittest.TestCase):
    def test_enough_samples_replaces_band_and_lines(self) -> None:
        new = compute_update(_profile(), _rows(9), RULES, "2026-12-14")
        self.assertEqual(new["economic_structure"]["typical_gross_margin_range"], [0.32, 0.36])
        self.assertEqual(new["financial_guardrails"]["dio_healthy_days"], 90.0)
        self.assertEqual(new["financial_guardrails"]["dio_warning_days"], 122.0)
        src = new["benchmark_source"]
        self.assertTrue(src["gross_margin"]["verified"])
        self.assertEqual(src["gross_margin"]["sample_n"], 9)
        self.assertIn("2025 财年", src["gross_margin"]["basis_zh"])
        self.assertEqual(new["economic_structure"]["typical_markup_ratio"], 1.1)  # 其他字段不动（成本率另有测试）

    def test_narrow_band_widened_only_for_named_industries(self) -> None:
        # 中间一半 32%~36% 只有 4 个点：点名的行业两端各放宽 3 个点到 10 个点，其他行业不动
        self.assertIn("pharma", RULES["gross_margin_min_width_industries"])
        prof = _profile()
        prof["meta"]["industry_id"] = "pharma"
        new = compute_update(prof, _rows(9), RULES, "2026-12-14")
        self.assertEqual(new["economic_structure"]["typical_gross_margin_range"], [0.29, 0.39])
        self.assertTrue(new["benchmark_source"]["gross_margin"]["widened_to_min_width"])
        self.assertIn("补足到 10 个百分点", new["benchmark_source"]["gross_margin"]["basis_zh"])
        other = compute_update(_profile(), _rows(9), RULES, "2026-12-14")
        self.assertEqual(other["economic_structure"]["typical_gross_margin_range"], [0.32, 0.36])
        off = compute_update(prof, _rows(9), dict(RULES, gross_margin_min_width_pct=0), "2026-12-14")
        self.assertEqual(off["economic_structure"]["typical_gross_margin_range"], [0.32, 0.36])

    def test_too_few_samples_keeps_handwritten_and_marks_unverified(self) -> None:
        new = compute_update(_profile(), _rows(7), RULES, "2026-12-14")
        self.assertEqual(new["economic_structure"]["typical_gross_margin_range"], [0.15, 0.45])
        self.assertEqual(new["financial_guardrails"]["dio_warning_days"], 80.0)
        self.assertFalse(new["benchmark_source"]["gross_margin"]["verified"])
        self.assertEqual(new["benchmark_source"]["inventory"]["basis_zh"], UNVERIFIED_ZH)

    def test_industry_without_inventory_rule_stays_without(self) -> None:
        new = compute_update(_profile(dio=(0.0, 0.0)), _rows(12), RULES, "2026-12-14")
        self.assertEqual(new["financial_guardrails"]["dio_warning_days"], 0.0)
        self.assertFalse(new["benchmark_source"]["inventory"]["verified"])

    def test_absurd_margins_are_left_out(self) -> None:
        rows = _rows(8) + [{"ticker": "BAD", "fiscal_year": 2025, "gross_margin_pct": -4270.0, "dio_days": None}]
        new = compute_update(_profile(), rows, RULES, "2026-12-14")
        self.assertNotIn("BAD", new["benchmark_source"]["gross_margin"]["tickers"])


class TestCogsRatioFollowsGrossMargin(unittest.TestCase):
    def test_verified_margin_sets_cogs_from_median(self) -> None:
        new = compute_update(_profile(), _rows(9), RULES, "2026-12-14")  # 毛利率 30..38，中位数 34
        self.assertEqual(new["economic_structure"]["typical_cogs_ratio"], 0.66)
        self.assertTrue(new["benchmark_source"]["cogs_ratio"]["verified"])

    def test_unverified_keeps_value_inside_band(self) -> None:
        new = compute_update(_profile(), _rows(3), RULES, "2026-12-14")  # 区间 15%~45% → 成本率 0.55~0.85
        self.assertEqual(new["economic_structure"]["typical_cogs_ratio"], 0.7)
        self.assertFalse(new["benchmark_source"]["cogs_ratio"]["verified"])

    def test_unverified_outside_band_moves_to_band_midpoint(self) -> None:
        prof = _profile()
        prof["economic_structure"]["typical_cogs_ratio"] = 0.40  # 航空国防、餐饮那类自相矛盾
        new = compute_update(prof, _rows(3), RULES, "2026-12-14")
        self.assertEqual(new["economic_structure"]["typical_cogs_ratio"], 0.70)
        again = compute_update(new, _rows(3), RULES, "2026-12-14")  # 再算一遍不再变
        self.assertEqual(again["economic_structure"], new["economic_structure"])

    def test_every_industry_cogs_ratio_agrees_with_band(self) -> None:
        tol = RULES["cogs_ratio_band_tolerance"]
        for p in sorted(KB.glob("*.json")):
            econ = json.loads(p.read_text(encoding="utf-8"))["economic_structure"]
            lo, hi = econ["typical_gross_margin_range"]
            self.assertTrue(1 - hi - tol <= econ["typical_cogs_ratio"] <= 1 - lo + tol, p.stem)

    def test_catalog_rewrite_touches_only_that_industry(self) -> None:
        text = ('"a": IndustryMappingRecord(\n    typical_cogs_ratio=0.50,\n    typical_markup_ratio=1.10,\n),\n'
                '"b": IndustryMappingRecord(\n    typical_cogs_ratio=0.60,\n    typical_markup_ratio=1.20,\n),\n')
        out = render_catalog(text, {"b": 0.66})
        self.assertIn("typical_cogs_ratio=0.50", out)
        self.assertIn("typical_cogs_ratio=0.66", out)
        with self.assertRaises(ValueError):
            render_catalog(text, {"c": 0.1})


class TestRenderKeepsLayout(unittest.TestCase):
    def test_render_is_idempotent_and_minimal(self) -> None:
        text = (KB / "retail.json").read_text(encoding="utf-8")
        data = json.loads(text)
        self.assertEqual(render(text, data), text)  # 重复运行结果不变

    def test_render_changes_only_numbers(self) -> None:
        original = '{\n  "meta": {"industry_id": "x"},\n  "economic_structure": {\n    "typical_gross_margin_range": [0.15, 0.45]\n  },\n' \
                   '  "financial_guardrails": {\n    "dio_healthy_days": 40.0,\n    "dio_warning_days": 80.0\n  }\n}\n'
        prof = json.loads(original)
        prof["economic_structure"]["typical_cogs_ratio"] = 0.7
        new = compute_update({**prof, "economic_structure": {**prof["economic_structure"]}}, _rows(9), RULES, "2026-12-14")
        new["economic_structure"].pop("typical_cogs_ratio")
        out = render(original, new)
        self.assertIn('"typical_gross_margin_range": [0.32, 0.36]', out)
        self.assertIn('"dio_warning_days": 122.0', out)
        self.assertEqual(json.loads(out), new)


class TestKnowledgeBaseIsSourced(unittest.TestCase):
    def test_every_industry_says_where_its_numbers_come_from(self) -> None:
        files = sorted(KB.glob("*.json"))
        self.assertEqual(len(files), 41)
        verified = 0
        for p in files:
            d = json.loads(p.read_text(encoding="utf-8"))
            src = d["benchmark_source"]
            for part in ("gross_margin", "inventory"):
                self.assertIn("basis_zh", src[part], p.stem)
                if src[part]["verified"]:
                    self.assertGreaterEqual(src[part]["sample_n"], RULES["min_samples"], p.stem)
                    self.assertEqual(len(src[part]["tickers"]), src[part]["sample_n"], p.stem)
            if src["gross_margin"]["verified"]:
                verified += 1
                lo, hi = d["economic_structure"]["typical_gross_margin_range"]
                self.assertLessEqual(lo, src["gross_margin"]["median_pct"] / 100.0 + 0.005, p.stem)
                self.assertGreaterEqual(hi, src["gross_margin"]["median_pct"] / 100.0 - 0.005, p.stem)
            rails = d["financial_guardrails"]
            if rails["dio_warning_days"] > 0:
                self.assertLess(rails["dio_healthy_days"], rails["dio_warning_days"], p.stem)
        self.assertGreaterEqual(verified, 10)


class TestBenchmarkCarriesBasis(unittest.TestCase):
    class _NoUniverse:
        data_dir = ROOT / ".cache"

    def test_basis_reaches_company_page(self) -> None:
        from types import SimpleNamespace
        from financial_reporting.terminal_mixins._common import build_industry_peers_and_benchmark
        ind = SimpleNamespace(industry_id="retail", industry_name_zh="零售", representative_tickers=(),
                              economic_structure={"typical_gross_margin_range_pct": [33.0, 54.0]},
                              financial_guardrails={"dio_healthy_days": 110.0, "dio_warning_days": 199.0})
        _, bench = build_industry_peers_and_benchmark(self._NoUniverse(), "TEST", "US", ind, 100.0, 60.0, 120.0)
        self.assertIn("同行", bench["gross_margin_range_basis_zh"])
        self.assertIn("最慢的十分之一", bench["dio_benchmark_basis_zh"])
        self.assertEqual(bench["dio_status"], "SLOW")


if __name__ == "__main__":
    unittest.main()

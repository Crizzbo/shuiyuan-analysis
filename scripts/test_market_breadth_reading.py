# -*- coding: utf-8 -*-
"""大盘广度解读回归（config/market_breadth_params.json 2026-12-06.1）：
- 解读按读数落档生成，不再出现与读数矛盾的固定文字（2026-12-04 实测 50 日线 33.2% 时页面仍写“超 50%”）；
- 样本不足时不给读数，不拿当日上涨家数占比顶替；
- 50 日线 45%/60% 与 52 周净新高 +50/-100 的分界与大盘六维综合研判一致；
- 页面组件不再自带结论文字。
只用内存数据，不读写 data/。
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_reporting.market_breadth_reading import high_low_reading, load_breadth_params, ma_tier_readings  # noqa: E402

PARAMS = load_breadth_params()
ELIGIBLE = {20: 1000, 50: 1000, 150: 1000, 200: 1000}


def readings(pcts, eligible=ELIGIBLE):
    above = {w: round(eligible[w] * p / 100) for w, p in pcts.items()}
    return {t["id"]: t for t in ma_tier_readings(above, eligible, PARAMS)}


class TestTiers(unittest.TestCase):
    def test_reading_of_2026_12_04(self):
        r = readings({20: 47.7, 50: 33.2, 150: 29.8, 200: 30.4})
        self.assertEqual([r[k]["status_zh"] for k in ("ma20", "ma50", "ma150", "ma200")],
                         ["短线偏弱", "中期偏弱", "趋势普遍未确立", "长期偏弱"])
        self.assertIn("33.2% 的股票站上 50 日均线（1000 只有足够历史）", r["ma50"]["reflection_zh"])
        for t in r.values():
            self.assertNotIn("牛市", t["reflection_zh"])

    def test_boundaries_match_market_synthesis(self):
        self.assertEqual(readings({50: 44.9})["ma50"]["status"], "SOFT")
        self.assertEqual(readings({50: 45.0})["ma50"]["status"], "NEUTRAL")
        self.assertEqual(readings({50: 60.0})["ma50"]["status"], "TAILWIND")
        self.assertEqual(readings({20: 85.0})["ma20"]["status"], "OVERBOUGHT")

    def test_insufficient_sample_has_no_reading(self):
        r = readings({20: 50.0}, eligible={20: 12, 50: 0, 150: 0, 200: 0})
        self.assertIsNone(r["ma20"]["pct"])
        self.assertEqual(r["ma20"]["status"], "NO_DATA")
        self.assertIn("只有 12 只", r["ma20"]["reflection_zh"])


class TestHighLow(unittest.TestCase):
    def test_bands(self):
        self.assertEqual(high_low_reading(120, 40, 900, PARAMS)["status_code"], "NET_EXPANSION")
        self.assertEqual(high_low_reading(40, 60, 900, PARAMS)["status_code"], "BALANCED")  # 净差 -20 不算收缩
        weak = high_low_reading(20, 180, 900, PARAMS)
        self.assertEqual((weak["status_code"], weak["regime"]), ("NET_CONTRACTION", "新低明显占优"))
        self.assertIn("净差 -160", weak["reflection_zh"])
        self.assertEqual(weak["role"], "新高新低对比")  # 标签取自配置，不再固定写“多头广度指标”
        self.assertEqual(high_low_reading(5, 0, 10, PARAMS)["status_code"], "NO_DATA")


class TestNoHardcodedConclusions(unittest.TestCase):
    def test_component_has_no_fixed_readings(self):
        src = (ROOT / "web" / "src" / "components" / "dashboard" / "MarketBreadthAndSectorsCard.tsx").read_text(encoding="utf-8")
        for phrase in ("超 60%", "超 50%", "牛市广度健康", "假跌风险低", "多头优势", "param_reflection", "多头广度指标"):
            self.assertNotIn(phrase, src)

    def test_mixin_no_longer_substitutes_up_ratio(self):
        src = (ROOT / "financial_reporting" / "terminal_mixins" / "_dashboard_stats_mixin.py").read_text(encoding="utf-8")
        self.assertNotIn("else up_ratio", src)


if __name__ == "__main__":
    unittest.main()

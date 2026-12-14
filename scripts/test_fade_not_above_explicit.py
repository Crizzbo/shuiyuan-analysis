# -*- coding: utf-8 -*-
"""第 6–10 年过渡终点不高于前五年营收增速（growth.fade_end_not_above_explicit，2026-12-14.37）。"""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines import base_rate_paths as brp


class FadeNotAboveExplicitTests(unittest.TestCase):
    def test_slow_company_does_not_speed_up(self):
        old = brp.revenue_growth_path(0.0, "p50", 0.025, 10, fade_end=0.035)
        new = brp.revenue_growth_path(0.0, "p50", 0.025, 10, fade_end=0.035, fade_not_above_start=True)
        self.assertEqual(old[:5], new[:5])
        g = new[0]
        for later in new[5:]:
            self.assertLessEqual(later, max(g, 0.025) + 1e-9)
        if g < 0.035:
            self.assertGreater(old[-1], new[-1])

    def test_never_below_terminal(self):
        path = brp.revenue_growth_path(-0.08, "p50", 0.025, 10, fade_end=0.035, fade_not_above_start=True)
        self.assertAlmostEqual(path[-1], max(0.025, min(0.035, path[0])))

    def test_fast_company_unchanged(self):
        old = brp.revenue_growth_path(0.15, "p50", 0.025, 10, fade_end=0.035)
        new = brp.revenue_growth_path(0.15, "p50", 0.025, 10, fade_end=0.035, fade_not_above_start=True)
        self.assertEqual(old, new)


if __name__ == "__main__":
    unittest.main()

# -*- coding: utf-8 -*-
"""首页涨跌分布形状按当日数据计算，且不被个别异常涨跌拉偏（回归：曾写死“多头倾斜”，改用三阶矩后又被一只异常股拉到 107）。"""

from __future__ import annotations

from pathlib import Path
import random
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_reporting.terminal_mixins._dashboard_stats_mixin import _return_distribution_shape  # noqa: E402


class TestReturnDistributionShape(unittest.TestCase):
    def setUp(self):
        rng = random.Random(7)
        self.symmetric = [rng.gauss(0.0, 2.0) for _ in range(5000)]

    def test_outliers_do_not_flip_label(self):
        self.assertEqual(_return_distribution_shape(self.symmetric)["label"], "大致对称")
        self.assertEqual(_return_distribution_shape(self.symmetric + [150.0, 140.0])["label"], "大致对称")

    def test_label_follows_data_direction(self):
        right = [abs(x) * 3 if x > 0 else x for x in self.symmetric]
        left = [-x for x in right]
        self.assertTrue(_return_distribution_shape(right)["label"].startswith("右偏"))
        self.assertTrue(_return_distribution_shape(left)["label"].startswith("左偏"))

    def test_too_few_samples(self):
        self.assertIsNone(_return_distribution_shape([1.0] * 10))


if __name__ == "__main__":
    unittest.main()

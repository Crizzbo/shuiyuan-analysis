# -*- coding: utf-8 -*-
"""分析理念与实战效果四阶段评估引擎回归测试 (pstack)."""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from scripts.evaluate_philosophy_and_effectiveness import (
    _spearman_rank_ic,
    run_phase1_ablation,
    run_phase2_ledger_calibration,
    run_phase3_regime_and_guards,
    run_phase4_failure_audit,
)


class TestPhilosophyEffectivenessPstack(unittest.TestCase):
    """验证分析理念消融、账本对账、体制切片与失败归因评估契约."""

    def test_spearman_rank_ic_exact_monotonicity(self) -> None:
        self.assertEqual(_spearman_rank_ic([1.0, 2.0, 3.0, 4.0], [10.0, 20.0, 30.0, 40.0]), 1.0)
        self.assertEqual(_spearman_rank_ic([1.0, 2.0, 3.0, 4.0], [40.0, 30.0, 20.0, 10.0]), -1.0)
        self.assertIsNone(_spearman_rank_ic([1.0, 2.0], [1.0, 2.0]))

    def test_full_four_phase_philosophy_verification_pipeline(self) -> None:
        p1_raw = run_phase1_ablation()
        models = p1_raw["models"]
        for name in ("FULL_QUANTAMENTAL", "MOMENTUM_SEPA", "MOAT_VALUE", "VAR_TAIL_RISK"):
            self.assertIn(name, models)
            self.assertGreater(models[name]["total_trades"], 0)

        # 双共振核心断言：FULL_QUANTAMENTAL 夏普比率高于纯单一维度策略
        self.assertGreater(models["FULL_QUANTAMENTAL"]["sharpe"], models["MOMENTUM_SEPA"]["sharpe"])
        self.assertGreater(models["FULL_QUANTAMENTAL"]["sharpe"], models["MOAT_VALUE"]["sharpe"])

        # 阶段二：真实账本存在可验证样本，且定量双共振跑赢基准
        p2 = run_phase2_ledger_calibration()
        self.assertTrue(p2["available"])
        self.assertGreater(p2["matched_outcomes_count"], 100)
        gsz = p2["rating_buckets"]["1_GOLDEN_STRIKE_ZONE (定量双共振)"]
        self.assertGreater(gsz["avg_excess_vs_benchmark_pct"], 0.0)

        # 阶段三：硬止损确实压缩最大回撤
        p3 = run_phase3_regime_and_guards(p1_raw["_full_snapshots"])
        self.assertGreater(
            p3["guard_ablation"]["ALL_GUARDS_AND_STOP_ON"]["max_drawdown_pct"],
            p3["guard_ablation"]["ALL_GUARDS_ON_NO_HARD_STOP"]["max_drawdown_pct"],
        )

        # 阶段四：失败归因输出完整平仓原因与最差 5 笔明细
        p4 = run_phase4_failure_audit(p1_raw["_full_trades"], p1_raw["_moat_trades"])
        self.assertGreater(len(p4["FULL_QUANTAMENTAL"]["worst_5_losses"]), 0)
        self.assertTrue(
            any("STOP_LOSS" in k for k in p4["FULL_QUANTAMENTAL"]["exit_reason_breakdown"]),
            f"Expected STOP_LOSS in {p4['FULL_QUANTAMENTAL']['exit_reason_breakdown'].keys()}",
        )


if __name__ == "__main__":
    unittest.main()

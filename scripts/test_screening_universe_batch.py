#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""万家企业初筛批处理流水线与候选池排序单元测试 (Unit Tests for Batch Pipeline & Ranker)."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from finance_tools.screening_candidate_ranker import ScreeningCandidateRanker
from scripts.run_screening_universe_batch import ScreeningUniverseBatchPipeline


class TestScreeningUniverseBatchPipeline(unittest.TestCase):
    """测试初筛批处理管道与断点续传检查点逻辑."""

    def test_pipeline_execution_and_checkpointing(self):
        """测试在临时目录下分块批处理执行、检查点更新与总账落盘."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            us_chunk_dir = tmp_root / "screening" / "us_10k"
            us_chunk_dir.mkdir(parents=True, exist_ok=True)

            # 构造模拟分块文件
            sample_chunk = {
                "market": "US",
                "chunk_index": 1,
                "total_items": 3,
                "items": [
                    {"ticker": "NVDA", "title": "NVIDIA Corp", "cik_str": 1045810},
                    {"ticker": "INTC", "title": "Intel Corp", "cik_str": 50863},
                    {"ticker": "TSM", "title": "TSMC", "cik_str": 1046179},
                ],
            }
            chunk_file = us_chunk_dir / "us_screening_chunk_001.json"
            chunk_file.write_text(json.dumps(sample_chunk), encoding="utf-8")

            with self.assertRaises(RuntimeError):  # 行情输入是模拟的，默认拒绝运行
                ScreeningUniverseBatchPipeline(data_root=tmp_root).run_pipeline(market_filter="US", max_chunks=1, verbose=False)

            pipeline = ScreeningUniverseBatchPipeline(data_root=tmp_root, allow_simulated=True)
            summary = pipeline.run_pipeline(market_filter="US", max_chunks=1, verbose=False)

            self.assertEqual(summary["total_completed_chunks"], 1)
            self.assertEqual(summary["total_processed_companies"], 3)
            self.assertTrue(pipeline.checkpoint_file.exists())
            self.assertTrue(pipeline.summary_file.exists())

            # 验证断点续传跳过已完成批次
            checkpoint = pipeline.load_checkpoint()
            self.assertIn("us_screening_chunk_001.json", checkpoint["completed_chunks"])

            result = json.loads((pipeline.results_dir / "screened_us_screening_chunk_001.json").read_text(encoding="utf-8"))
            self.assertEqual(result["input_mode"], "SIMULATED_HASH")

            # 再次运行应跳过已完成批次
            summary2 = pipeline.run_pipeline(market_filter="US", max_chunks=1, verbose=False)
            self.assertEqual(summary2["performance_metrics"]["processed_this_run_chunks"], 0)

    def test_candidate_ranker(self):
        """测试候选池排序聚合器正确汇总与地量抽干度排序."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            results_dir = tmp_root / "screening" / "results"
            results_dir.mkdir(parents=True, exist_ok=True)

            mock_results = {
                "chunk_name": "mock_chunk_001.json",
                "market": "US",
                "records": [
                    {
                        "ticker": "WIN1",
                        "market": "US",
                        "company_name": "Winner 1 Corp",
                        "cik_or_code": "001",
                        "price_and_moving_averages": {"latest_price": 100.0},
                        "cycle_and_high_low_positions": {
                            "gain_from_52w_low_pct": 50.0,
                            "pullback_from_52w_high_pct": 5.0,
                        },
                        "volume_and_supply_dryup": {"dryup_ratio": 0.30},
                        "vcp_pattern_footprints": {
                            "pivot_price": 102.0,
                            "vcp_code": "8W 24/2 4T",
                            "contraction_sequence": [24.0, 12.0, 5.0, 2.0],
                        },
                        "sepa_qualification": {
                            "decision_action": "Stage_2_Pivot_Ready",
                            "business_rationale_zh": "测试买点",
                        },
                    },
                    {
                        "ticker": "WATCH1",
                        "market": "US",
                        "company_name": "Watchlist 1 Corp",
                        "cik_or_code": "002",
                        "price_and_moving_averages": {"latest_price": 80.0},
                        "cycle_and_high_low_positions": {
                            "gain_from_52w_low_pct": 40.0,
                            "pullback_from_52w_high_pct": 10.0,
                        },
                        "volume_and_supply_dryup": {"dryup_ratio": 0.65},
                        "vcp_pattern_footprints": {
                            "pivot_price": 85.0,
                            "vcp_code": "8W 28/15 2T",
                            "contraction_sequence": [28.0, 15.0],
                        },
                        "sepa_qualification": {
                            "decision_action": "Watchlist_Forming",
                            "business_rationale_zh": "测试观察池",
                        },
                    },
                    {
                        "ticker": "FAIL1",
                        "market": "US",
                        "company_name": "Failed 1 Corp",
                        "cik_or_code": "003",
                        "sepa_qualification": {
                            "decision_action": "Trend_Disqualified",
                            "business_rationale_zh": "测试淘汰",
                        },
                    },
                ],
            }
            mock_results["input_mode"] = "REAL_OHLCV"
            res_file = results_dir / "screened_mock_chunk_001.json"
            res_file.write_text(json.dumps(mock_results), encoding="utf-8")

            ranker = ScreeningCandidateRanker(data_root=tmp_root)
            ranked_data = ranker.aggregate_and_rank_candidates()

            self.assertEqual(ranked_data["source_result_chunks_count"], 1)
            self.assertEqual(ranked_data["tier0_pivot_ready_count"], 1)
            self.assertEqual(ranked_data["tier1_watchlist_count"], 1)
            self.assertEqual(ranked_data["pivot_ready_candidates"][0]["ticker"], "WIN1")
            self.assertEqual(ranked_data["watchlist_candidates"][0]["ticker"], "WATCH1")
            self.assertTrue(ranker.qualified_file.exists())

    def test_ranker_skips_simulated_chunks(self):
        """行情输入是模拟的分块不进候选池."""
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp_root = Path(tmpdir)
            results_dir = tmp_root / "screening" / "results"
            results_dir.mkdir(parents=True, exist_ok=True)
            fake = {"chunk_name": "us_x.json", "market": "US", "input_mode": "SIMULATED_HASH", "records": [{
                "ticker": "FAKE", "market": "US", "company_name": "Fake", "cik_or_code": "1",
                "price_and_moving_averages": {"latest_price": 10.0},
                "cycle_and_high_low_positions": {"gain_from_52w_low_pct": 50.0, "pullback_from_52w_high_pct": 5.0},
                "volume_and_supply_dryup": {"dryup_ratio": 0.3},
                "vcp_pattern_footprints": {"pivot_price": 10.5, "vcp_code": "x", "contraction_sequence": [24.0, 2.0]},
                "sepa_qualification": {"decision_action": "Stage_2_Pivot_Ready", "business_rationale_zh": "模拟"},
            }]}
            (results_dir / "screened_us_x.json").write_text(json.dumps(fake), encoding="utf-8")
            data = ScreeningCandidateRanker(data_root=tmp_root).aggregate_and_rank_candidates()
            self.assertEqual(data["source_result_chunks_count"], 0)
            self.assertEqual(data["tier0_pivot_ready_count"], 0)

    def _write_unmarked_chunk(self, results_dir):
        fake = {"chunk_name": "us_old.json", "market": "US", "records": [{
            "ticker": "OLD", "market": "US", "company_name": "Old", "cik_or_code": "1",
            "price_and_moving_averages": {"latest_price": 10.0},
            "cycle_and_high_low_positions": {"gain_from_52w_low_pct": 50.0, "pullback_from_52w_high_pct": 5.0},
            "volume_and_supply_dryup": {"dryup_ratio": 0.3},
            "vcp_pattern_footprints": {"pivot_price": 10.5, "vcp_code": "x", "contraction_sequence": [24.0, 2.0]},
            "sepa_qualification": {"decision_action": "Stage_2_Pivot_Ready", "business_rationale_zh": "旧模拟"},
        }]}
        (results_dir / "screened_us_old.json").write_text(json.dumps(fake), encoding="utf-8")

    def test_ranker_skips_unmarked_legacy_chunks(self):
        """没写明真实行情的旧分块（2026-11 以前的模拟批处理）不进候选池."""
        with tempfile.TemporaryDirectory() as tmpdir:
            results_dir = Path(tmpdir) / "screening" / "results"
            results_dir.mkdir(parents=True, exist_ok=True)
            self._write_unmarked_chunk(results_dir)
            data = ScreeningCandidateRanker(data_root=Path(tmpdir)).aggregate_and_rank_candidates()
            self.assertEqual(data["source_result_chunks_count"], 0)
            self.assertEqual(data["tier0_pivot_ready_count"], 0)
            self.assertEqual(data["skipped_unmarked_legacy_chunks_count"], 1)

    def test_switch_off_restores_legacy_aggregation(self):
        """data_hygiene.skip_unmarked_screening_chunks = false 时恢复旧做法."""
        from unittest import mock

        ranker_globals = ScreeningCandidateRanker.aggregate_and_rank_candidates.__globals__
        with tempfile.TemporaryDirectory() as tmpdir, mock.patch.dict(
            ranker_globals, {"_unmarked_chunk_policy": lambda: (False, {"REAL_OHLCV"})}
        ):
            results_dir = Path(tmpdir) / "screening" / "results"
            results_dir.mkdir(parents=True, exist_ok=True)
            self._write_unmarked_chunk(results_dir)
            data = ScreeningCandidateRanker(data_root=Path(tmpdir)).aggregate_and_rank_candidates()
            self.assertEqual(data["tier0_pivot_ready_count"], 1)

    def test_default_policy_reads_config(self):
        from finance_tools.screening.screening_candidate_ranker import _unmarked_chunk_policy

        skip, modes = _unmarked_chunk_policy()
        self.assertTrue(skip)
        self.assertIn("REAL_OHLCV", modes)


if __name__ == "__main__":
    unittest.main()

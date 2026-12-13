"""预测入账契约与复盘口径回归。

守护三件事：
1. 评级只有五档，历史二十多种评级用语都能折算，折算不了的拒绝入账；
2. 买入价必须引用归档行情文件且价格一致，模型输入价、卡片文字价、默认值都进不了账本；
3. 复盘成绩只统计买入价能对上当日归档收盘价的记录（旧记录曾因买入价错误把超额收益算成 +19%）。
全部在项目 .cache 临时目录内运行，不读写正式账本。
"""

from dataclasses import replace
from pathlib import Path
import sqlite3
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.prediction_contract import (  # noqa: E402
    ReviewRow,
    build_review_scorecard,
    normalize_rating,
    require_rating,
)
from financial_core.engines.prediction_ledger import PredictionLedger  # noqa: E402
from financial_core.engines.retrospective_review_engine import HistoricalPredictionSnapshot  # noqa: E402
from scripts.test_support.fixtures import archived_quote, project_temp  # noqa: E402

# 正式账本中实际出现过的评级用语（2026-12-04 盘点）
LEGACY_RATINGS = {
    "BUY": "BUY", "HOLD": "HOLD", "SELL": "SELL",
    "GOLDEN_STRIKE_ZONE": "BUY", "NEUTRAL_HOLD": "HOLD", "PREMIUM_OVERVALUED": "REDUCE",
    "强烈推荐买入 (Strong Buy)": "STRONG_BUY", "强力买入 (Strong Buy)": "STRONG_BUY",
    "长期首推 (Top Pick)": "STRONG_BUY", "旗舰核心重仓 (Top Pick)": "STRONG_BUY",
    "全球先进制程绝对霸主 (Top Pick)": "STRONG_BUY", "高带宽内存测试霸主 (Top Pick)": "STRONG_BUY",
    "长期防守与成长 (Outperform)": "BUY", "稳健增持 (Outperform)": "BUY",
    "企业级AI操作系统龙头 (Outperform)": "BUY", "高弹性周期与AI存储成长 (Outperform)": "BUY",
    "优质防御与次世代主机弹性 (Outperform)": "BUY", "定制AI与以太网光互联霸主 (Outperform)": "BUY",
    "AI 生态主权投资航母 (Outperform)": "BUY", "纯现金防御与IP周期龙头 (Outperform)": "BUY",
    "稳健增持防御基石 (Outperform)": "BUY", "HBM与AI芯片测试霸主 (Outperform)": "BUY",
    "长期防守与成长基石 (Outperform)": "BUY", "AI大容量存储核心龙头 (Outperform)": "BUY",
    "半导体设备核心龙头 (Watch / Accumulate on Dip)": "BUY",
    "AI 生态高贝塔控股 (Neutral / Tactical)": "HOLD",
    "高波动非对称期权型配置 (Speculative Buy)": "BUY",
    "分批吸纳 (Accumulate)": "BUY",
}


def _snapshot(source: str, **overrides) -> HistoricalPredictionSnapshot:
    base = dict(
        prediction_id="PRED-20261204-US-NVDA", prediction_date="2026-12-04", market="US",
        ticker="NVDA", company_name="NVIDIA", baseline_price=150.0, rating="BUY",
        safe_entry_trigger=140.0, pessimistic_floor=120.0, pessimistic_event="资本开支放缓",
        neutral_fair_value=170.0, optimistic_target=200.0, optimistic_event="新品放量",
        tactical_action="分批建仓", baseline_source=source,
    )
    base.update(overrides)
    return HistoricalPredictionSnapshot(**base)


class TestRatingScale(unittest.TestCase):
    def test_every_legacy_rating_maps_to_a_tier(self):
        for raw, code in LEGACY_RATINGS.items():
            self.assertEqual(normalize_rating(raw), code, raw)

    def test_unknown_rating_rejected(self):
        self.assertIsNone(normalize_rating("值得关注"))
        with self.assertRaises(ValueError):
            require_rating("值得关注")


class TestLedgerEntryGate(unittest.TestCase):
    def setUp(self):
        self.dir = project_temp(self, "ledger-gate-")
        self.ledger = PredictionLedger(self.dir / "ledger.sqlite3")
        self.source = archived_quote(self.dir, "NVDA", 150.0)

    def test_verified_prediction_recorded_with_source(self):
        self.ledger.record_prediction(_snapshot(self.source))
        saved = self.ledger.get_prediction("PRED-20261204-US-NVDA")
        self.assertEqual(saved.baseline_source, self.source)
        self.assertTrue(self.ledger.verify_integrity().is_valid)

    def test_rejected_inputs_never_reach_ledger(self):
        cases = {
            "自由评级用语": _snapshot(self.source, rating="强烈推荐买入 (Strong Buy)"),
            "没有行情出处": _snapshot(""),
            "买入价与归档报价不一致": _snapshot(self.source, baseline_price=180.0),
            "出处是绝对路径": _snapshot(str((self.dir / "NVDA_market_quote.json").resolve())),
            "出处越出项目": _snapshot("../outside_market_quote.json"),
            "出处里没有该标的": _snapshot(self.source, ticker="AAPL"),
        }
        for name, snap in cases.items():
            with self.subTest(name), self.assertRaises(ValueError):
                self.ledger.record_prediction(snap)
        self.assertEqual(self.ledger.get_stats()["total_predictions"], 0)

    def test_tampering_with_source_detected(self):
        self.ledger.record_prediction(_snapshot(self.source))
        with sqlite3.connect(self.ledger.db_path) as conn:
            conn.execute("UPDATE predictions SET baseline_source = 'data/elsewhere.json'")
        self.assertFalse(self.ledger.verify_integrity().is_valid)


class TestReviewScorecard(unittest.TestCase):
    def _row(self, pid, baseline, excess, ret=1.0, hit=True, ticker="NVDA"):
        return ReviewRow(pid, ticker, "US", "2026-10-16", baseline, "BUY", ret, excess, hit)

    def test_only_reviews_with_verifiable_buy_price_count(self):
        closes = {"NVDA": 100.0, "AAPL": 344.63}
        rows = [
            self._row("PRED-A", 101.0, -2.0, ret=-1.0, hit=True),             # 偏差 1%：计入
            self._row("PRED-B", 99.0, 4.0, ret=3.0, hit=False),               # 偏差 1%：计入
            self._row("PRED-C", 180.0, 48.0, ticker="AAPL"),                  # 买入价记低 48%：排除
            self._row("PRED-D", 50.0, 30.0, ticker="MSFT"),                   # 无对照收盘价：排除
            self._row("PRED-TEST-UNIT-1", 100.0, 99.0),                       # 测试记录：排除
        ]
        card = build_review_scorecard(rows, lambda t, _m, _d: closes.get(t))
        self.assertEqual((card["total_reviews"], card["verified_reviews"]), (5, 2))
        self.assertEqual(card["excess_alpha_mean_pct"], 1.0)
        self.assertEqual(card["win_rate_pct"], 50.0)
        self.assertEqual(card["corridor_hit_rate_pct"], 50.0)
        self.assertEqual({e["reason"]: e["count"] for e in card["excluded"]},
                         {"BASELINE_MISMATCH": 1, "NO_REFERENCE": 1, "TEST_RECORD": 1})
        self.assertEqual(card["verified_by_rating"], {"买入": 2})

    def test_ledger_api_reports_scorecard_and_tier_labels(self):
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService

        data_dir = project_temp(self, "ledger-api-")
        ledger = PredictionLedger(data_dir / "ledger" / "predictions_ledger.sqlite3")
        ledger.record_prediction(_snapshot(archived_quote(data_dir, "NVDA", 150.0), rating="STRONG_BUY"))
        svc = WatersourceTerminalService()
        with patch.object(svc, "data_dir", data_dir), \
             patch.object(svc, "ledger_reference_close", return_value=lambda *_: None):
            data = svc.get_ledger_entries()["data"]
        self.assertEqual(data["items"][0]["rating_zh"], "强烈买入")
        self.assertEqual(data["scorecard"]["total_reviews"], 0)


class TestSingleLedgerWriter(unittest.TestCase):
    def test_canyon_does_not_record_quote_without_archive_source(self):
        from scripts.test_canyon_linear_pipeline import TestCanyonLinearPipeline

        case = TestCanyonLinearPipeline("test_end_to_end_linear_flow_success")
        case.setUp()
        self.addCleanup(case.doCleanups)
        card = case.pipeline.run(replace(case.valid_input, quote_source_path=""))
        self.assertEqual(card.ledger_hash, "")
        self.assertIn("未入账", card.ledger_note)
        self.assertEqual(case.ledger.get_stats()["total_predictions"], 0)


if __name__ == "__main__":
    unittest.main()

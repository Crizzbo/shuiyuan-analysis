"""预测账本只追加事件账的回归测试.

审查发现的漏洞（对账结果能被同编号新结果覆盖、签名为空的结果行直接放过、部分字段与复盘表不在签名里、
删除记录查不出、两个进程同时写会分叉）逐条复现，断言现在要么被拒绝写入，要么验签失败。
"""

from __future__ import annotations

from contextlib import closing
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.prediction_ledger import PredictionLedger  # noqa: E402
from financial_core.engines.retrospective_review_engine import (  # noqa: E402
    ActualMarketOutcome,
    HistoricalPredictionSnapshot,
)
from scripts.test_support.fixtures import archived_quote, project_temp  # noqa: E402


def _snapshot(source: str, pid: str = "PRED-20261201-US-NVDA") -> HistoricalPredictionSnapshot:
    return HistoricalPredictionSnapshot(
        prediction_id=pid, prediction_date="2026-12-01", market="US", ticker="NVDA", company_name="NVIDIA",
        baseline_price=150.0, rating="BUY", safe_entry_trigger=140.0, pessimistic_floor=120.0,
        pessimistic_event="资本开支放缓", neutral_fair_value=170.0, optimistic_target=200.0,
        optimistic_event="新品放量", tactical_action="分批建仓", kelly_fraction=0.1, options_warning="",
        falsification_signals=["毛利率跌破 70%"], second_order_thesis="上游产能紧张", baseline_source=source,
    )


def _outcome(price: float, day: str = "2026-12-05") -> ActualMarketOutcome:
    return ActualMarketOutcome(outcome_date=day, current_price=price, quote_timestamp=f"{day} 收盘",
                               benchmark_return_pct=1.0, realized_catalysts=["到期对账"])


REVIEW = {"prediction_id": "PRED-20261201-US-NVDA", "review_id": "REV-2026-12-05-NVDA", "review_date": "2026-12-05",
          "realized_return_pct": -46.7, "excess_alpha_pct": -47.7, "corridor_hit": False}


class LedgerCase(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = project_temp(self, "ledger-events-")
        self.db = self.dir / "ledger.sqlite3"
        self.source = archived_quote(self.dir, "NVDA", 150.0)
        self.ledger = PredictionLedger(self.db)

    def settled(self) -> PredictionLedger:
        self.ledger.record_prediction(_snapshot(self.source))
        self.ledger.record_outcome("PRED-20261201-US-NVDA", _outcome(80.0))
        self.ledger.record_review(REVIEW)
        self.assertTrue(self.ledger.verify_integrity().is_valid)
        return self.ledger

    def sql(self, statement: str, params=()) -> None:
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute(statement, params)

    def assert_tampered(self, fragment: str) -> None:
        result = self.ledger.verify_integrity()
        self.assertFalse(result.is_valid)
        self.assertIn(fragment, result.error)


class TestOnlyAppend(LedgerCase):
    def test_outcome_cannot_be_silently_replaced(self) -> None:
        self.settled()
        with self.assertRaisesRegex(ValueError, "已有对账结果"):
            self.ledger.record_outcome("PRED-20261201-US-NVDA", _outcome(30.0))
        self.assertEqual(self.ledger.get_outcome("PRED-20261201-US-NVDA").current_price, 80.0)
        self.ledger.record_outcome("PRED-20261201-US-NVDA", _outcome(80.0))  # 同样内容重复登记：不报错、不新增
        self.assertTrue(self.ledger.verify_integrity().is_valid)

    def test_supersede_keeps_the_old_result_and_the_reason(self) -> None:
        self.settled()
        self.ledger.record_outcome("PRED-20261201-US-NVDA", _outcome(90.0, "2026-12-20"), supersede_reason="到期对账")
        self.assertEqual(self.ledger.get_outcome("PRED-20261201-US-NVDA").current_price, 90.0)
        with closing(sqlite3.connect(self.db)) as conn:
            notes = [n for (n,) in conn.execute(
                "SELECT note FROM ledger_events WHERE kind = 'outcome' ORDER BY seq")]
            prices = [p for (p,) in conn.execute(
                "SELECT json_extract(payload, '$.current_price') FROM ledger_events WHERE kind = 'outcome' ORDER BY seq")]
        self.assertEqual((notes, prices), (["", "到期对账"], [80.0, 90.0]))
        self.assertTrue(self.ledger.verify_integrity().is_valid)

    def test_review_is_append_only(self) -> None:
        self.settled()
        self.ledger.record_review(REVIEW)
        with self.assertRaisesRegex(ValueError, "复盘只追加"):
            self.ledger.record_review({**REVIEW, "realized_return_pct": 5.0})
        with self.assertRaisesRegex(ValueError, "不存在"):
            self.ledger.record_review({**REVIEW, "prediction_id": "PRED-NONE", "review_id": "REV-NONE"})
        self.assertEqual(self.ledger.get_stats()["total_reviews"], 1)
        self.assertTrue(self.ledger.verify_integrity().is_valid)


class TestTamperingIsDetected(LedgerCase):
    def test_outcome_rewritten_with_blank_signature(self) -> None:
        self.settled()
        self.sql("UPDATE outcomes SET current_price = 999, hash = NULL")
        self.assert_tampered("对账结果 PRED-20261201-US-NVDA 的内容与事件账不符")

    def test_fields_outside_the_old_prediction_signature(self) -> None:
        for column, value in (("falsification_signals_json", "[]"), ("second_order_thesis", "改过"),
                              ("liquidity_profile", "改过"), ("counterparty_type", "改过")):
            with self.subTest(column):
                self.setUp()
                self.settled()
                self.sql(f"UPDATE predictions SET {column} = ?", (value,))
                self.assert_tampered("预测 PRED-20261201-US-NVDA 的内容与事件账不符")

    def test_review_rewritten_or_deleted(self) -> None:
        self.settled()
        self.sql("UPDATE retrospective_reviews SET excess_alpha_pct = 12.0")
        self.assert_tampered("复盘 REV-2026-12-05-NVDA 的内容与事件账不符")
        self.sql("DELETE FROM retrospective_reviews")
        self.assert_tampered("被删除")

    def test_outcome_deleted(self) -> None:
        self.settled()
        self.sql("DELETE FROM outcomes")
        self.assert_tampered("对账结果 PRED-20261201-US-NVDA 等 1 条记录被删除")

    def test_row_inserted_around_the_ledger(self) -> None:
        self.settled()
        self.sql("INSERT INTO retrospective_reviews (review_id, prediction_id, review_date, realized_return_pct,"
                 " excess_alpha_pct, corridor_hit, cognitive_bias_audit, bayesian_prior_shift, raw_json, created_at)"
                 " VALUES ('REV-FAKE', 'PRED-20261201-US-NVDA', '2026-12-06', 50, 50, 1, '', 0, '{}', 'x')")
        self.assert_tampered("复盘 REV-FAKE 不在事件账里")

    def test_status_must_match_reviews(self) -> None:
        self.settled()
        self.sql("UPDATE predictions SET status = 'ACTIVE'")
        self.assert_tampered("结案状态与复盘记录不符")

    def test_event_log_edited_or_dropped(self) -> None:
        self.settled()
        self.sql("UPDATE ledger_events SET payload = replace(payload, '80.0', '30.0') WHERE kind = 'outcome'")
        self.assert_tampered("断链或被改动")
        self.sql("DROP TABLE ledger_events")
        self.assert_tampered("事件账整张表不见了")


class TestLegacyLedger(LedgerCase):
    """启用事件账前写入的旧账本：旧记录一字不改，第一次写入时逐行封存；之后再改旧记录同样查得出。"""

    def setUp(self) -> None:
        super().setUp()
        self.settled()
        # 退回旧账本：没有事件账，对账结果没有签名（启用结果签名前写入的那 9 条就是这样）
        self.sql("DROP TABLE ledger_events")
        self.sql("PRAGMA user_version = 0")
        self.sql("UPDATE outcomes SET hash = NULL")
        self.before = self.db.read_bytes()

    def test_reading_an_old_ledger_changes_nothing(self) -> None:
        self.assertTrue(self.ledger.verify_integrity().is_valid)
        self.ledger.record_prediction(_snapshot(self.source))  # 重复登记同一预测不算写入
        self.ledger.record_review(REVIEW)
        self.assertEqual(self.db.read_bytes(), self.before)

    def test_first_write_seals_old_rows(self) -> None:
        self.ledger.record_prediction(_snapshot(self.source, "PRED-20261202-US-NVDA"))
        self.assertTrue(self.ledger.verify_integrity().is_valid)
        self.sql("UPDATE outcomes SET current_price = 999")  # 旧规则下没有签名的结果行会被直接放过
        self.assert_tampered("对账结果 PRED-20261201-US-NVDA 的内容与事件账不符")

    def test_superseding_an_old_result_records_the_original_first(self) -> None:
        self.ledger.record_outcome("PRED-20261201-US-NVDA", _outcome(90.0, "2026-12-20"), supersede_reason="到期对账")
        with closing(sqlite3.connect(self.db)) as conn:
            rows = conn.execute("SELECT kind, note, json_extract(payload, '$.current_price') FROM ledger_events"
                                " ORDER BY seq").fetchall()
        self.assertEqual(rows[0][0], "seal")
        self.assertEqual(rows[1:], [("outcome", "改写前的原结果", 80.0), ("outcome", "到期对账", 90.0)])
        self.assertTrue(self.ledger.verify_integrity().is_valid)


CHILD = """
import sys
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
from financial_core.engines.prediction_ledger import PredictionLedger
from scripts.test_ledger_event_log import _snapshot
ledger = PredictionLedger(sys.argv[2])
with patch("financial_core.engines.prediction_ledger.verify_baseline_evidence"):
    for i in range(30):
        ledger.record_prediction(_snapshot("", f"PRED-{sys.argv[3]}-{i:02d}"))
"""


class TestTwoProcessesWritingAtOnce(LedgerCase):
    def test_chain_does_not_fork(self) -> None:
        children = [subprocess.Popen([sys.executable, "-c", CHILD, str(ROOT), str(self.db), tag])
                    for tag in ("A", "B")]
        self.assertEqual([c.wait(timeout=120) for c in children], [0, 0])
        self.assertEqual(self.ledger.get_stats()["total_predictions"], 60)
        result = self.ledger.verify_integrity()
        self.assertTrue(result.is_valid, result.error)


if __name__ == "__main__":
    unittest.main()

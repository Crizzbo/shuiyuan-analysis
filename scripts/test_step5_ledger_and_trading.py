# -*- coding: utf-8 -*-
"""Step 5 prediction ledger reconciliation and trading position K-line context tests."""

from contextlib import closing
import sqlite3
import tempfile
import unittest
from pathlib import Path

from financial_core.engines.prediction_ledger import PredictionLedger
from financial_reporting.trader_workspace_store import TraderWorkspaceStore
from financial_reporting.watersource_terminal_service import WatersourceTerminalService
from scripts.run_retrospective_review_pipeline import reconcile_mature_ledger_predictions
from scripts.test_support.frozen_clock import pinned_to_quote_archive


@pinned_to_quote_archive
class TestStep5LedgerAndTrading(unittest.TestCase):
    """Verify ledger reconciliation idempotency, integrity, and trader position overlay."""

    def test_production_ledger_reconciled_and_idempotent(self) -> None:
        production = PredictionLedger()
        stats = production.get_stats()
        self.assertGreaterEqual(stats["total_outcomes"], 200)
        self.assertGreaterEqual(stats["total_reviews"], 200)
        integ = production.verify_integrity()
        self.assertTrue(integ.is_valid, msg=f"Ledger integrity broken: {integ.error}")

        # 旧对账会写账本：只在正式账本的临时副本上跑，正式账本不动
        with tempfile.TemporaryDirectory() as tmp:
            copy_path = Path(tmp) / "ledger.sqlite3"
            with closing(sqlite3.connect(str(production.db_path))) as src, closing(sqlite3.connect(str(copy_path))) as dst:
                src.backup(dst)
            ledger = PredictionLedger(db_path=copy_path)

            def traceable_status():
                with closing(sqlite3.connect(str(copy_path))) as conn:
                    return conn.execute(
                        "SELECT prediction_id, status FROM predictions WHERE baseline_source <> '' ORDER BY id"
                    ).fetchall()

            before = traceable_status()
            first = reconcile_mature_ledger_predictions(min_age_days=1, ledger=ledger)
            self.assertTrue(first["integrity_valid"], msg=str(first.get("integrity_error")))
            # 有买入价出处的预测只归到期对账管，旧的一日对账不碰
            self.assertEqual(traceable_status(), before)
            # 再跑一次不重复结案
            again = reconcile_mature_ledger_predictions(min_age_days=1, ledger=ledger)
            self.assertEqual(again["reconciled_count"], 0)
        self.assertEqual(production.get_stats(), stats)

    def test_trader_position_context_attached_to_company_analysis(self) -> None:
        svc = WatersourceTerminalService()
        orig_ws = svc.trader_workspace
        with tempfile.TemporaryDirectory() as tmp:
            svc.trader_workspace = TraderWorkspaceStore(Path(tmp) / "test_ws.sqlite3")
            try:
                svc.trader_workspace.mutate_watchlist(
                    action="add", ticker="NVDA", alert_above=180.0, alert_below=125.0
                )
                svc.trader_workspace.open_position(
                    ticker="NVDA",
                    market="US",
                    shares=50,
                    entry_price=140.0,
                    stop_price=130.0,
                    target_price=175.0,
                )
                nvda = svc.get_company_analysis("NVDA")["data"]
                tctx = nvda.get("trader_position_context")
                self.assertIsNotNone(tctx)
                self.assertTrue(tctx["has_open_position"])
                self.assertEqual(len(tctx["open_positions"]), 1)
                pos0 = tctx["open_positions"][0]
                self.assertAlmostEqual(pos0["entry_price"], 140.0)
                self.assertAlmostEqual(pos0["stop_price"], 130.0)
                self.assertAlmostEqual(pos0["target_price"], 175.0)
                self.assertIsNotNone(pos0["r_multiple"])
                self.assertEqual(tctx["watchlist_alert"]["alert_above"], 180.0)
                self.assertEqual(tctx["watchlist_alert"]["alert_below"], 125.0)
            finally:
                svc.trader_workspace = orig_ws


if __name__ == "__main__":
    unittest.main()

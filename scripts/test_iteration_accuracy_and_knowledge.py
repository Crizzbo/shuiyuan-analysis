# -*- coding: utf-8 -*-
"""Regression tests for Knowledge Hub APIs, path containment, and multi-market accuracy."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_reporting.watersource_terminal_service import WatersourceTerminalService


class TestKnowledgeLibraryAndTerminalAccuracy(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.svc = WatersourceTerminalService(PROJECT_ROOT)

    def test_knowledge_catalog_indexes_structured_pillars(self) -> None:
        res = self.svc.get_knowledge_catalog(q="", category="ALL", limit=300)
        self.assertTrue(res.get("ok"))
        data = res["data"]
        summary = data["summary"]
        self.assertGreaterEqual(summary["sectors_count"], 11)
        self.assertGreaterEqual(summary["industries_count"], 41)
        self.assertGreaterEqual(summary["sectors_count"] + summary["industries_count"], 52)
        self.assertGreaterEqual(summary["business_models_count"], 15)
        self.assertGreaterEqual(summary["metrics_count"], 140)
        self.assertGreaterEqual(summary["macro_transmissions_count"], 5)
        self.assertGreater(summary["total_items"], 200)

        # Search metrics and industries
        ind_res = self.svc.get_knowledge_catalog(q="半导体", category="industry", limit=20)
        self.assertGreaterEqual(ind_res["data"]["total_matched"], 1)
        met_res = self.svc.get_knowledge_catalog(q="roe", category="metric", limit=20)
        self.assertGreaterEqual(met_res["data"]["total_matched"], 1)

    def test_knowledge_document_read_and_traversal_block(self) -> None:
        status, doc = self.svc.get_knowledge_document("ind:semiconductors")
        self.assertEqual(status, 200)
        self.assertTrue(doc.get("ok"))
        # 阅读内容只给业务说法；存放位置归在技术信息里（2026-12-14 起业务与技术分开）
        self.assertEqual(doc["data"]["kind"], "document")
        technical = {row["label"]: row["value"] for row in doc["data"]["technical_info"]}
        self.assertIn("knowledge/", technical["存放位置"])
        self.assertGreaterEqual(len(doc["data"]["related"]), 1)

        # Path containment guard must reject traversal and external files
        for unsafe_path in ("../AGENTS.md", "../../etc/passwd", "scripts/build_web.py", "C:/Windows/win.ini"):
            bad_status, bad_body = self.svc.get_knowledge_document(unsafe_path)
            self.assertEqual(bad_status, 404, f"Expected 404 for unsafe path {unsafe_path}")
            self.assertFalse(bad_body.get("ok"))

    def test_company_knowledge_context_attaches_industry_and_dossier(self) -> None:
        ctx = self.svc.get_company_knowledge_context("NVDA", industry_id="semiconductors", industry_name_zh="半导体与算力芯片")
        self.assertIsNotNone(ctx.get("industry_doc"))
        self.assertEqual(ctx["industry_doc"]["id"], "ind:semiconductors")
        self.assertGreaterEqual(len(ctx.get("business_models") or []), 1)
        self.assertGreaterEqual(len(ctx.get("key_metrics") or []), 3)
        self.assertGreaterEqual(len(ctx.get("macro_links") or []), 1)

    def test_jp_company_currency_and_corridor_isolation(self) -> None:
        res = self.svc.get_company_analysis("8035")
        self.assertTrue(res.get("ok"))
        d = res["data"]
        self.assertEqual(d.get("market"), "JP")
        val = d.get("automated_valuation")
        if val:
            self.assertEqual(val.get("currency"), "JPY")
            # 日股用日本 10 年期国债利率（标签已去工程代号：旧版“JGB 10Y 官方 MOF”，现为“日本财务省 日本 10 年期国债”）
            self.assertIn("日本 10 年期国债", str(val.get("underlying_facts", {}).get("risk_free_rate_label", "")))
        kmv = (d.get("quantitative_probes") or {}).get("credit_kmv_probe") or {}
        if kmv.get("status") == "CALCULATED_VERIFIED":
            self.assertEqual(kmv.get("symbol"), "8035")
        kc = d.get("knowledge_context") or {}
        self.assertIsNotNone(kc.get("industry_doc"))
        self.assertEqual(kc["industry_doc"]["id"], "ind:semi_equipment")

    def test_live_indicators_and_real_sepa_funnel(self) -> None:
        ind_res = self.svc.get_latest_indicators()
        self.assertTrue(ind_res.get("ok"))
        inds = {item["id"]: item for item in ind_res["data"]["indicators"]}
        if "JGB10Y" in inds:
            self.assertIsNotNone(inds["JGB10Y"].get("value"))
            self.assertTrue(bool(inds["JGB10Y"].get("signal_zh")))
        if "SEPA_BREADTH" in inds:
            self.assertEqual(inds["SEPA_BREADTH"].get("signal"), "LIVE_SEPA_FUNNEL")

        stats = self.svc.get_market_statistics()
        funnel = stats.get("sepa_funnel") or {}
        self.assertGreater(funnel.get("total_screened", 0), 1000)
        self.assertGreater(len(funnel.get("top_candidates") or []), 0)


if __name__ == "__main__":
    unittest.main()

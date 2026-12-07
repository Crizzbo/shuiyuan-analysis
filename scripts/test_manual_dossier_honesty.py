"""人工整理档案的来源标注与初筛“有财报”口径回归（阶段 2 D4）.

- 初筛“有财报”只认官方底账（目前只有 SEC），人工整理档案另记 has_manual_dossier；
- 分析页回放人工档案文字时附来源提示，缺项留空，不代写结论；
- 研判档位按三表事实给出，人工档案与三表合成共用一条规则，不再写死“买入”；
- 三表不是官方底账时，口径与估值走廊说明写明“人工整理”。
"""

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from financial_reporting.ai_research_agent import AIEngineAdapter  # noqa: E402
from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway as G  # noqa: E402

# 旧回放在档案缺项时代写的套话与写死结论
_FABRICATED = ("高转换成本护城河", "全球头部高精度供应商协同网络", "估值洼地 (积极布局)", "首期底仓配置 20%~30%")


class OfficialFilingTests(unittest.TestCase):
    def test_official_filing_only_counts_sec_archive(self):
        self.assertIsNotNone(G.official_filing_path("NVDA"))
        self.assertIsNotNone(G.official_filing_path("brk-b"))  # 同一 CIK 的其他股票代码共用底账
        self.assertIsNone(G.official_filing_path("7203"))  # 日股目前只有人工整理档案
        self.assertTrue(G.is_manual_dossier("7203"))
        self.assertFalse(G.is_manual_dossier("ZZNOTEXIST"))

    def test_manual_dossier_notice(self):
        notice = G.manual_dossier_notice("7203")
        self.assertEqual(notice["kind"], "MANUAL_UNVERIFIED")
        self.assertIn("人工整理", notice["text"])
        self.assertIn("未与公司公告原件核对", notice["text"])
        self.assertIn(notice["file_name"], notice["text"])
        self.assertIsNone(G.manual_dossier_notice("ZZNOTEXIST"))


class VerdictTests(unittest.TestCase):
    def test_basis_follows_filing_provenance(self):
        facts = {"operating_income": 10.0, "net_income": 8.0, "free_cash_flow": 5.0}
        official = AIEngineAdapter.fact_based_verdict({**facts, "filing_verified": True}, "半导体")
        manual = AIEngineAdapter.fact_based_verdict(facts, "半导体")
        self.assertEqual(official["rating"], "审慎增持")
        self.assertTrue(official["stance"].startswith("SEC/官方三表已平账"))
        self.assertTrue(manual["stance"].startswith("人工整理三表（未与原件核对）"))

    def test_loss_and_missing_profit(self):
        loss = AIEngineAdapter.fact_based_verdict({"operating_income": -1.0, "net_income": -2.0}, "医药")
        self.assertEqual(loss["rating"], "谨慎防守")
        empty = AIEngineAdapter.fact_based_verdict({"revenue": 100.0}, "医药")
        self.assertEqual(empty["rating"], "观望")  # 利润数据全缺不定档


class DossierPlaybackTests(unittest.TestCase):
    def _analysis(self, ticker, market, facts):
        return AIEngineAdapter.get_analysis(
            ticker=ticker, market=market, company_name=ticker, industry_name="测试行业",
            audited_facts=facts, live_mode=False,
        )

    def test_playback_is_labelled_and_not_fabricated(self):
        ai = self._analysis("7203", "JP", {})
        self.assertIn("人工整理", ai["source_notice"]["text"])
        self.assertEqual(ai["rating"], "观望")  # 没给三表事实，不再写死“买入”
        text = json.dumps(ai, ensure_ascii=False)
        for phrase in _FABRICATED:
            self.assertNotIn(phrase, text)

    def test_playback_rating_follows_facts(self):
        ai = self._analysis("NVDA", "US", {
            "revenue": 100.0, "operating_income": 30.0, "net_income": 25.0,
            "free_cash_flow": 20.0, "filing_verified": True,
        })
        self.assertEqual(ai["rating"], "审慎增持")
        self.assertTrue(ai["stance"].startswith("SEC/官方三表已平账"))


class StaleVerdictTests(unittest.TestCase):
    def test_index_hides_verdict_from_old_rule(self):
        import tempfile
        from financial_reporting.screener_valuation_indexer import INDEX_REL_PATH, current_rule_stamp, load_screener_valuation_index
        stamp = current_rule_stamp()
        old = {**stamp, "fair_value": 100.0, "fundamental_rating": "买入", "fundamental_stance": "估值洼地 (积极布局)"}
        new = {**old, "fundamental_rating": "审慎增持", "verdict_rules_version": AIEngineAdapter.VERDICT_RULES_VERSION}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / INDEX_REL_PATH
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({"records": {"OLD": old, "NEW": new}}, ensure_ascii=False), encoding="utf-8")
            recs = load_screener_valuation_index(Path(tmp))
        self.assertIsNone(recs["OLD"]["fundamental_rating"])
        self.assertIsNone(recs["OLD"]["fundamental_stance"])
        self.assertEqual(recs["OLD"]["fair_value"], 100.0)  # 估值规则没变，估值照常展示
        self.assertEqual(recs["NEW"]["fundamental_rating"], "审慎增持")


class ScreenerFlagTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService
        svc = WatersourceTerminalService()
        cls.items = {x["ticker"]: x for x in svc._get_full_universe_index()}

    def test_has_filing_counts_only_official(self):
        self.assertTrue(self.items["NVDA"]["has_sec_filing"])
        jp = self.items["7203"]
        self.assertFalse(jp["has_sec_filing"])
        self.assertTrue(jp["has_manual_dossier"])
        self.assertNotIn("财报已归档", jp["readiness_status"])
        self.assertFalse(any(x["has_sec_filing"] for x in self.items.values() if x["market"] == "JP"))


if __name__ == "__main__":
    unittest.main()

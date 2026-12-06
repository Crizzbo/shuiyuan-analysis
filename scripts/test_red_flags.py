# -*- coding: utf-8 -*-
"""日报风险红旗拦截回归（日报参数 2026-12-06.2，方案 A）：
- 拦截：违约距离落入困境级 / 濒临违约级；造假筛查超可疑线且连续两年财报亮了核心异常项（应收账款、利润与现金流背离、资产资本化）；
  被拦截的公司不进推荐卡、仍入账，原因写入 card_exclusions；
- 只提示：造假筛查超线但无核心异常项（多为高增长推高分数）、只亮毛利率或折旧项、只有单期财报；卡片带风险提示；
- 快照里没有探针结果（旧快照）不亮灯；初筛体检把红旗与提示列入“需复核”；
- 快照记录公司页同一出处的探针摘要，探针失败如实记 UNAVAILABLE、不阻断估值。
只用内存数据，不读写 data/。
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_reporting.analysis_snapshot import company_page_summary  # noqa: E402
from scripts import daily_briefing_input as dbi  # noqa: E402
from scripts.test_daily_briefing_and_settlement import build, snap  # noqa: E402

PARAMS = dbi.load_params()
SAFE_CREDIT = {"status": "COMPUTED_FROM_SEC_AND_QUOTE", "distance_to_default": 8.0,
               "credit_health_status": "INVESTMENT_GRADE_AAA", "is_black_swan_alert": False}
CLEAN = {"status": "COMPUTED_VERIFIED", "m_score": -2.5, "risk_rating": "CLEAN", "is_manipulation_suspect": False,
         "flagged_dimensions": []}


def flagged(ticker, *, forensics=None, credit=None, price=100.0, base=160.0):
    s = snap(ticker, price, base)
    s["risk_probes"] = {"status": "RECORDED", "forensics": {**CLEAN, **(forensics or {})}, "credit": {**SAFE_CREDIT, **(credit or {})}}
    return s


SUSPECT = {"m_score": 0.95, "risk_rating": "MANIPULATOR_ALERT", "is_manipulation_suspect": True}


class TestRedFlagRules(unittest.TestCase):
    def test_blocks(self):
        distress = flagged("IREN", credit={"distance_to_default": 0.63, "credit_health_status": "CRITICAL_DEFAULT_D",
                                           "is_black_swan_alert": True})
        block, note = dbi.red_flags(distress, PARAMS)
        self.assertIn("违约距离 0.63（濒临违约级", block)
        self.assertIsNone(note)
        core = flagged("IONQ", forensics={**SUSPECT, "flagged_dimensions": [
            "应收账款增速异常远超营业收入(DSRI)", "毛利率严重恶化提示粉饰报表动机(GMI)"]})
        block, _ = dbi.red_flags(core, PARAMS)
        self.assertIn("超过可疑线", block)
        self.assertIn("应收账款增速异常远超营业收入", block)
        self.assertNotIn("DSRI", block)  # 不暴露指标代号
        self.assertNotIn("毛利率", block)  # 非核心项不列为拦截理由
        self.assertIn("未经本项目历史样本校准", block)

    def test_notes_only(self):
        cases = {
            "growth": ({**SUSPECT, "m_score": -1.04, "flagged_dimensions": []}, "多由营收高增长推高分数"),
            "weak": ({**SUSPECT, "m_score": -1.46, "flagged_dimensions": ["固定资产折旧率放缓虚增当期利润(DEPI)"]},
                     "不属于核心造假迹象"),
            "single": ({**SUSPECT, "status": "SINGLE_PERIOD_PARTIAL",
                        "flagged_dimensions": ["应收账款增速异常远超营业收入(DSRI)"]}, "只有单期财报"),
        }
        for name, (forensics, expected) in cases.items():
            block, note = dbi.red_flags(flagged(name.upper(), forensics=forensics), PARAMS)
            self.assertIsNone(block, name)
            self.assertIn(expected, note, name)
            self.assertIn("不拦截", note, name)

    def test_no_probes_or_clean(self):
        self.assertEqual(dbi.red_flags(snap("OLD", 100.0, 160.0), PARAMS), (None, None))  # 旧快照无探针
        self.assertEqual(dbi.red_flags(flagged("OK"), PARAMS), (None, None))
        self.assertEqual(dbi.red_flags({**flagged("NA"), "risk_probes": {"status": "UNAVAILABLE"}}, PARAMS), (None, None))


class TestBriefingIntegration(unittest.TestCase):
    def test_blocked_names_recorded_not_recommended_and_notes_on_cards(self):
        data = build([
            flagged("GOOD", forensics={**SUSPECT, "m_score": -1.04}),  # 只提示，仍进推荐卡
            flagged("BAD", credit={"distance_to_default": 0.8, "credit_health_status": "DISTRESSED_CCC",
                                   "is_black_swan_alert": True}),
        ])
        self.assertEqual([c["ticker"] for c in data["recommended_stocks"]], ["GOOD"])
        self.assertIn("风险提示", data["recommended_stocks"][0]["risk_flag_note"])
        self.assertEqual([c["ticker"] for c in data["tracked_valuations"]], ["BAD"])  # 仍入账
        self.assertTrue(data["generation"]["card_exclusions"]["BAD"].startswith("风险红旗：违约距离 0.80（财务困境级"))

    def test_screening_checkup_lists_flags(self):
        pick = {"ticker": "IONQ", "company_name": "IonQ", "stage_zh": "观察池", "latest_price": 100.0,
                "pivot_price": None, "rs_rank": None}
        item = dbi.screening_checkup_item(
            pick, flagged("IONQ", forensics={**SUSPECT, "flagged_dimensions": ["应收账款增速异常远超营业收入(DSRI)"]}),
            "US", PARAMS)
        self.assertTrue(any(f.startswith("风险红旗：") for f in item["review_flags"]))


class _BrokenSvc:
    def get_company_analysis(self, ticker):
        raise RuntimeError("探针数据缺失")


class _Svc:
    def get_company_analysis(self, ticker):
        return {"ok": True, "data": {"quantitative_probes": {
            "forensics_m_score_probe": {"status": "COMPUTED_VERIFIED", "m_score": -1.0, "risk_rating": "MANIPULATOR_ALERT",
                                        "is_manipulation_suspect": True, "flagged_dimensions": [], "variables": {"x": 1}},
            "credit_kmv_probe": {"status": "COMPUTED_FROM_SEC_AND_QUOTE", "distance_to_default_DD": 6.2,
                                 "credit_health_status": "INVESTMENT_GRADE_AAA", "is_black_swan_alert": False}}}}


class TestSnapshotProbeSummary(unittest.TestCase):
    def test_summary_and_failure(self):
        out = company_page_summary(_Svc(), "NVDA")["risk_probes"]
        self.assertEqual(out["status"], "RECORDED")
        self.assertEqual(out["forensics"]["m_score"], -1.0)
        self.assertNotIn("variables", out["forensics"])  # 只记判断所需字段
        self.assertEqual(out["credit"]["distance_to_default"], 6.2)
        broken = company_page_summary(_BrokenSvc(), "NVDA")["risk_probes"]
        self.assertEqual(broken["status"], "UNAVAILABLE")
        self.assertIn("探针数据缺失", broken["note"])


class TestConfig(unittest.TestCase):
    def test_params(self):
        self.assertGreaterEqual(PARAMS["version"], "2026-12-06.2")
        self.assertEqual(PARAMS["red_flags"]["core_dimensions"], ["DSRI", "TATA", "AQI"])


if __name__ == "__main__":
    unittest.main()

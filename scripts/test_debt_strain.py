# -*- coding: utf-8 -*-
"""“偿债吃紧”规则回归（估值参数 leverage.debt_strain，2026-12-17 用户定）。

营业利润不到利息的 2 倍、且净负债超过市值的公司：合理价照常显示，但标“偿债吃紧”，
不给买入类评级，也不参与便宜程度排名（列表页、自选榜价值买区、日报推荐卡同一结论）。
覆盖：判定边界与缺数、估值结论改写、研判档位封顶、列表排序、日报评级与入账、初筛体检。
全部离线：只用内存数据与临时目录，不读写 data/。
"""

from pathlib import Path
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.debt_strain import STRAIN_LABEL_ZH, STRAIN_VERDICT_GRADE, assess_debt_strain  # noqa: E402
from financial_core.engines.reit_and_relative_valuation import assemble_valuation_payload  # noqa: E402
from financial_core.engines.valuation_params import load_valuation_params  # noqa: E402
from financial_reporting.ai_research_agent import AIEngineAdapter  # noqa: E402
from financial_reporting.terminal_mixins import _company_screener_mixin as csm  # noqa: E402
from scripts import daily_briefing_input as dbi  # noqa: E402
from scripts.cloud_daily_pipeline import VERDICT_COLOR, _read_price  # noqa: E402
from scripts.test_daily_briefing_and_settlement import build, snap  # noqa: E402
from scripts.test_screening_intake import PICK, _snap as screening_snap  # noqa: E402

PARAMS = dbi.load_params()
STRAIN = assess_debt_strain(operating_income=1.8e9, interest_expense=1.6e9, net_debt=18e9, market_equity=3.3e9)


class TestAssess(unittest.TestCase):
    def test_both_conditions_are_required(self):
        self.assertIsNotNone(STRAIN)
        self.assertEqual(STRAIN["label_zh"], STRAIN_LABEL_ZH)
        self.assertEqual((STRAIN["interest_coverage"], STRAIN["net_debt_to_market_cap"]), (1.12, 5.45))
        self.assertIn("1.1 倍", STRAIN["note_zh"])
        self.assertIn("5.5 倍", STRAIN["note_zh"])
        ok = dict(interest_expense=1e9, net_debt=5e9, market_equity=3e9)
        self.assertIsNone(assess_debt_strain(operating_income=2.0e9, **ok))       # 正好 2 倍，不算吃紧
        self.assertIsNotNone(assess_debt_strain(operating_income=1.99e9, **ok))
        self.assertIsNone(assess_debt_strain(operating_income=1e9, interest_expense=1e9, net_debt=3e9, market_equity=3e9))  # 正好等于市值

    def test_operating_loss_is_worded_as_loss(self):
        loss = assess_debt_strain(operating_income=-1e9, interest_expense=1e9, net_debt=5e9, market_equity=3e9)
        self.assertIn("营业亏损", loss["note_zh"])

    def test_missing_or_zero_inputs_give_no_verdict(self):
        full = dict(operating_income=1e9, interest_expense=1e9, net_debt=5e9, market_equity=3e9)
        for key in full:
            self.assertIsNone(assess_debt_strain(**{**full, key: None}), key)
        self.assertIsNone(assess_debt_strain(**{**full, "interest_expense": 0.0}))
        self.assertIsNone(assess_debt_strain(**{**full, "market_equity": 0.0}))

    def test_bank_valued_on_book_value_is_exempt(self):
        bank = dict(operating_income=1e9, interest_expense=1e9, net_debt=5e9, market_equity=3e9)
        self.assertIsNone(assess_debt_strain(**bank, book_value_model=True))

    def test_thresholds_come_from_params(self):
        rule = load_valuation_params()["leverage"]["debt_strain"]
        self.assertEqual((rule["min_interest_coverage"], rule["max_net_debt_to_market_cap"]), (2.0, 1.0))


def _payload(grade, strain):
    facts = {"debt_strain": strain}
    corridor = {"base_fair_value": {"value_per_share": 54.5}, "margin_of_safety_pct": 84.2,
                "verdict_grade": grade, "valuation_verdict": "原结论"}
    return assemble_valuation_payload(
        ticker="X", company_name="X", market="US", currency="USD", currency_symbol="$", valuation_mode="DCF",
        valuation_model="M", valuation_model_zh="模型", industry_id="i", industry_name_zh="行业", cur_price=8.6,
        quote_timestamp="t", underlying_facts=facts, valuation_corridor=corridor, capital_cost_wacc={},
        profitability_ratios={}, valuation_multiples={}, valuation_diagnostics=["甲"], method_version=None,
        input_sha256=None, implementation_path=None)


class TestValuationVerdict(unittest.TestCase):
    def test_undervalued_wording_is_replaced_but_numbers_stay(self):
        out = _payload("DEEPLY_UNDERVALUED", STRAIN)
        cor = out["valuation_corridor"]
        self.assertEqual(cor["verdict_grade"], STRAIN_VERDICT_GRADE)
        self.assertTrue(cor["valuation_verdict"].startswith(STRAIN_LABEL_ZH))
        self.assertEqual((cor["base_fair_value"]["value_per_share"], cor["margin_of_safety_pct"]), (54.5, 84.2))
        self.assertEqual(out["valuation_diagnostics"], ["甲", STRAIN["note_zh"]])

    def test_overvalued_wording_is_kept(self):
        out = _payload("OVERVALUED", STRAIN)
        self.assertEqual((out["valuation_corridor"]["verdict_grade"], out["valuation_corridor"]["valuation_verdict"]),
                         ("OVERVALUED", "原结论"))
        self.assertIn(STRAIN["note_zh"], out["valuation_diagnostics"])

    def test_healthy_company_is_untouched(self):
        out = _payload("DEEPLY_UNDERVALUED", None)
        self.assertEqual(out["valuation_corridor"]["verdict_grade"], "DEEPLY_UNDERVALUED")
        self.assertEqual(out["valuation_diagnostics"], ["甲"])


class TestFundamentalRating(unittest.TestCase):
    FACTS = {"operating_income": 1.8e9, "net_income": 1e8, "free_cash_flow": 1.6e9, "filing_verified": True}

    def test_buy_class_rating_is_capped(self):
        self.assertEqual(AIEngineAdapter.fact_based_verdict(self.FACTS, "制药")["rating"], "审慎增持")
        capped = AIEngineAdapter.fact_based_verdict({**self.FACTS, "debt_strain": STRAIN}, "制药")
        self.assertEqual(capped["rating"], "中性观察")
        self.assertIn(STRAIN_LABEL_ZH, capped["stance"])

    def test_lower_rating_is_not_raised(self):
        loss = AIEngineAdapter.fact_based_verdict({**self.FACTS, "operating_income": -1e9, "debt_strain": STRAIN}, "制药")
        self.assertEqual(loss["rating"], "谨慎防守")
        self.assertIn(STRAIN_LABEL_ZH, loss["stance"])


class TestListRanking(unittest.TestCase):
    def _tickers(self, **query):
        def item(ticker):
            return {"ticker": ticker, "market": "US", "company_name": ticker, "asset_category": "Growth_Equity", "priority": 1,
                    "latest_price": 10.0, "has_quote": True, "has_sec_filing": True, "sepa_stage": "NONE"}

        def rec(fair, rating, strain=None):
            return {"valuation_status": "OK", "filing_verified": True, "fair_value": fair, "fundamental_rating": rating,
                    "roic_minus_wacc_pct": 3.0, "debt_strain": strain}

        index = {"STRAINED": rec(60.0, "中性观察", STRAIN), "CHEAP": rec(20.0, "审慎增持"),
                 "DEAR": rec(5.0, "审慎增持"), "FAIR": rec(10.0, "审慎增持")}
        svc = mock.Mock(spec=["_get_full_universe_index", "_envelope", "data_dir"], data_dir=ROOT / "data")
        svc._get_full_universe_index.return_value = [item(t) for t in ("STRAINED", "CHEAP", "DEAR", "FAIR", "NOVAL")]
        svc._envelope.side_effect = lambda data, **_kw: {"data": data}
        with mock.patch.object(csm, "load_screener_valuation_index", return_value=index):
            data = csm._CompanyScreenerMixin.get_analytics_candidates(svc, page_size=50, **query)["data"]
        return data

    def _order(self, **query):
        return [c["ticker"] for c in self._tickers(**query)["candidates"]]

    def test_strained_company_is_not_ranked_by_cheapness(self):
        for sort_by in ("mos_desc", "value_quality"):
            order = self._order(sort_by=sort_by)
            self.assertEqual(order[:3], ["CHEAP", "FAIR", "DEAR"], sort_by)
            self.assertEqual(set(order[3:]), {"STRAINED", "NOVAL"}, sort_by)

    def test_strained_company_still_shows_value_and_is_not_value_quality(self):
        data = self._tickers(sort_by="mos_desc")
        row = next(c for c in data["candidates"] if c["ticker"] == "STRAINED")
        self.assertEqual((row["fair_value"], row["margin_of_safety_pct"]), (60.0, 83.3))
        self.assertEqual(row["debt_strain"]["label_zh"], STRAIN_LABEL_ZH)
        self.assertEqual(data["value_quality_count"], 1)
        self.assertEqual(self._order(value_only=True), ["CHEAP"])


def _strained(snapshot):
    snapshot["valuation"]["underlying_facts"]["debt_strain"] = STRAIN
    return snapshot


class TestDailyReport(unittest.TestCase):
    def test_not_recommended_rated_hold_and_still_recorded(self):
        data = build([snap("AAA", 100.0, 140.0), _strained(snap("BHC", 8.62, 54.5, net_debt=18e9))])
        self.assertEqual([c["ticker"] for c in data["recommended_stocks"]], ["AAA"])
        card = next(c for c in data["tracked_valuations"] if c["ticker"] == "BHC")
        self.assertEqual(card["rating"], "持有 (HOLD)")
        self.assertIn(STRAIN_LABEL_ZH, data["generation"]["card_exclusions"]["BHC"])
        self.assertEqual(card["neutral_deduction"]["implied_price"], "$54.50")     # 合理价照常
        self.assertIsInstance(_read_price(card["margin_of_safety_trigger"], "US"), float)  # 账本仍能读到价格
        for text in (card["margin_of_safety_trigger"], card["tactical_action"]):
            self.assertNotIn("分批建仓", text)
            self.assertNotIn("分批买入", text)
            self.assertIn(STRAIN_LABEL_ZH, text)

    def test_reduce_rating_is_not_raised(self):
        data = build([_strained(snap("HOT", 100.0, 20.0))])
        self.assertEqual(data["tracked_valuations"][0]["rating"], "减持 (REDUCE)")

    def test_screening_checkup_has_its_own_verdict(self):
        item = dbi.screening_checkup_item(PICK, _strained(screening_snap(price=50.0)), "US", PARAMS)
        self.assertEqual((item["verdict_code"], item["rating"]), ("DEBT_STRAINED", "HOLD"))
        self.assertIn(STRAIN_LABEL_ZH, item["verdict"])
        self.assertTrue(any("5.5 倍" in f for f in item["review_flags"]))
        self.assertIn("DEBT_STRAINED", VERDICT_COLOR)
        intake = {"market": "US", "trading_date": "2026-12-04", "selected": [PICK]}
        sec = dbi.screening_checkup(intake, {"TTT": _strained(screening_snap(price=50.0))}, PARAMS)
        self.assertIn("偿债吃紧 1 只", sec["summary"])


if __name__ == "__main__":
    unittest.main()

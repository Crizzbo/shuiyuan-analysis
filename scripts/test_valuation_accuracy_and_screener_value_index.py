# -*- coding: utf-8 -*-
"""估值精度边界校准、单季 10-Q 脉冲与全市场价值共振选股索引回归测试."""
from __future__ import annotations

import io
import json
from pathlib import Path
import sys
import unittest
from unittest import mock

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_core.engines.debt_strain import STRAIN_LABEL_ZH
from financial_core.engines.sec_edgar_collector import OfficialSecEdgarCollector
from financial_reporting.ai_research_agent import AIEngineAdapter
from financial_reporting.screener_valuation_indexer import (
    _index_path, current_rule_stamp, load_screener_valuation_index,
)
from financial_reporting.watersource_terminal_service import WatersourceTerminalService
from scripts.serve_watersource_terminal import WatersourceRequestHandler, _inspect_env
from scripts.test_support.fixtures import project_temp
from scripts.test_support.frozen_clock import OUT_OF_UNIVERSE_BATCH, pinned_to_quote_archive


class _OfflineMemSock:
    def __init__(self, raw_req: bytes) -> None:
        self._r = io.BytesIO(raw_req)
        self._w = io.BytesIO()

    def makefile(self, mode: str, *_a, **_kw):
        return self._r if "r" in mode else self._w

    def sendall(self, data: bytes) -> None:
        self._w.write(data)

    def close(self) -> None:
        return None


def _dispatch_http(server: object, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    payload = json.dumps(body).encode("utf-8") if body is not None else b""
    hdrs = [f"{method} {path} HTTP/1.1", "Host: 127.0.0.1", "Connection: close"]
    if body is not None:
        hdrs.extend(["Content-Type: application/json", f"Content-Length: {len(payload)}"])
    sock = _OfflineMemSock(("\r\n".join(hdrs) + "\r\n\r\n").encode("utf-8") + payload)
    WatersourceRequestHandler(sock, ("127.0.0.1", 0), server)
    raw = sock._w.getvalue()
    head, _, raw_body = raw.partition(b"\r\n\r\n")
    code = int(head.decode("utf-8", errors="replace").split("\r\n")[0].split()[1])
    return code, json.loads(raw_body.decode("utf-8"))


@pinned_to_quote_archive(batch=OUT_OF_UNIVERSE_BATCH)
class TestValuationAccuracyAndScreenerValueIndex(unittest.TestCase):
    """验证 SEC 异常边界防护、DCF 校准规则、单季 10-Q 提取及价值选股索引 API 契约."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.svc = WatersourceTerminalService(
            project_root=PROJECT_ROOT,
            auto_seed_board=False,
            env_inspector=_inspect_env,
        )

        class _ServerStub:
            service = cls.svc
            frontend_html_path = PROJECT_ROOT / "financial_reporting" / "watersource_terminal_prototype.html"

        cls.server = _ServerStub()

    def test_01_sec_xbrl_cash_debt_and_share_guards(self) -> None:
        """IPAR 不采信超总资产旧现金；MA/V/WMG 避开陈旧股数；CAH/UPBD 识别资本租赁债务."""
        for tk, fn in (
            ("IPAR", lambda f: self.assertLess(f.cash_and_equivalents, f.total_assets)),
            ("MA", lambda f: self.assertGreater(f.diluted_shares, 800_000_000)),
            ("V", lambda f: self.assertGreater(f.diluted_shares, 1_500_000_000)),
            ("WMG", lambda f: self.assertGreater(f.diluted_shares, 400_000_000)),
            ("CAH", lambda f: self.assertGreater(f.total_debt, 5_000_000_000)),
            ("UPBD", lambda f: self.assertGreater(f.total_debt, 500_000_000)),
        ):
            rec = self.svc._get_universe_entry(tk)
            self.assertIsNotNone(rec, tk)
            # 通过已验证个股深度档案直接检查 SEC CIK JSON 提取精度
            from financial_core.engines.tiered_universe_manager import TieredUniverseManager
            u = TieredUniverseManager.get_instance()
            u.load_universe()
            ur = u.lookup(tk, "US")
            self.assertIsNotNone(ur, tk)
            cf_path = PROJECT_ROOT / "data" / "official_filings" / "sec" / f"CIK{str(ur.cik).zfill(10)}.json"
            if not cf_path.is_file():
                self.skipTest(f"missing {cf_path}")
            facts = OfficialSecEdgarCollector.extract_aligned_financial_facts(
                json.loads(cf_path.read_text(encoding="utf-8")), ticker=tk
            )
            fn(facts)

        # 陈旧股数 (>400天) 禁止回退为虚假 1 亿股
        synthetic_cf = {
            "cik": "999999",
            "entityName": "Stale Shares Corp",
            "facts": {
                "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [{"form": "10-K", "end": "2018-12-31", "fy": 2018, "filed": "2019-02-01", "val": 1000}]}}},
                "us-gaap": {
                    "Assets": {"units": {"USD": [{"form": "10-K", "end": "2025-12-31", "fy": 2025, "filed": "2026-02-01", "val": 500_000_000}]}},
                    "Liabilities": {"units": {"USD": [{"form": "10-K", "end": "2025-12-31", "fy": 2025, "filed": "2026-02-01", "val": 200_000_000}]}},
                    "StockholdersEquity": {"units": {"USD": [{"form": "10-K", "end": "2025-12-31", "fy": 2025, "filed": "2026-02-01", "val": 300_000_000}]}},
                    "NetIncomeLoss": {"units": {"USD": [{"form": "10-K", "end": "2025-12-31", "fy": 2025, "filed": "2026-02-01", "val": 40_000_000}]}},
                },
            },
        }
        res_stale = OfficialSecEdgarCollector.extract_aligned_financial_facts(synthetic_cf, ticker="STALE")
        self.assertEqual(res_stale.diluted_shares, 0.0)

    def test_02_valuation_calibrations_and_negative_cagr_rating(self) -> None:
        """CLMB 低利润率分销限速、CRCT 衰退降级中性观察、6758 拆股对齐与 BHC 高杠杆防护."""
        c_clmb, r_clmb = _dispatch_http(self.server, "GET", "/api/analytics/company?ticker=CLMB")
        self.assertEqual(c_clmb, 200)
        d_clmb = r_clmb["data"]
        self.assertEqual(d_clmb["industry_profile"]["industry_id"], "it_services")
        self.assertEqual(d_clmb["industry_profile"].get("sec_sic"), "5045")
        lq = d_clmb["quantitative_probes"]["financial_audit"].get("latest_quarter")
        self.assertIsInstance(lq, dict)
        self.assertTrue(str(lq.get("frame", "")).startswith("CY"))
        g_rates = d_clmb["automated_valuation"]["valuation_corridor"]["base_fair_value"]["growth_rates_pct"]
        self.assertLessEqual(float(g_rates[0]), 15.0)

        c_crct, r_crct = _dispatch_http(self.server, "GET", "/api/analytics/company?ticker=CRCT")
        self.assertEqual(c_crct, 200)
        self.assertEqual(r_crct["data"]["ai_qualitative_analysis"]["rating"], "中性观察")

        c_bhc, r_bhc = self.svc.auto_calculate_company_valuation("BHC", skip_ledger_verify=True)
        self.assertEqual(c_bhc, 200)
        bhc_corridor = r_bhc["data"]["valuation_corridor"]
        # 高杠杆防护：净负债约为市值 5 倍以上、营业利润刚够付利息。合理价随季报变化照常给出，
        # 但标“偿债吃紧”，不说“低估”（2026-12-17.2 起，leverage.debt_strain）。
        self.assertEqual(r_bhc["data"]["underlying_facts"]["debt_strain"]["label_zh"], STRAIN_LABEL_ZH)
        self.assertNotIn(bhc_corridor["verdict_grade"], ("DEEPLY_UNDERVALUED", "FAIR_TO_UNDERVALUED"))

        c_sony, r_sony = self.svc.auto_calculate_company_valuation("6758", skip_ledger_verify=True)
        self.assertEqual(c_sony, 200)
        self.assertGreater(float(r_sony["data"]["underlying_facts"]["diluted_shares"]), 5_000_000_000)

        from financial_core.engines.filing_mapper import OfficialFilingMapper
        from financial_core.engines.multi_asset_screening_engine import AssetClassClassifier
        self.assertEqual(OfficialFilingMapper.parse_optional_financial_number("¥2,00.6B", "net_income"), 200_600_000_000.0)
        self.assertFalse(AssetClassClassifier.is_non_corporate_instrument("1878", "大東建託株式会社 (Daito Trust Construction Co., Ltd.)"))

        c_docu, r_docu = self.svc.auto_calculate_company_valuation("DOCU", skip_ledger_verify=True)
        self.assertEqual(c_docu, 200)
        self.assertTrue(r_docu["data"]["valuation_multiples"]["sbc_adjusted"])
        self.assertLess(float(r_docu["data"]["valuation_corridor"]["base_fair_value"]["value_per_share"]), 75.0)

        c_hitachi, r_hitachi = self.svc.auto_calculate_company_valuation("6501", skip_ledger_verify=True)
        self.assertEqual(c_hitachi, 200)
        self.assertGreater(float(r_hitachi["data"]["underlying_facts"]["diluted_shares"]), 4_000_000_000)

        c_ds, r_ds = self.svc.auto_calculate_company_valuation("4568", skip_ledger_verify=True)
        self.assertEqual(c_ds, 200)
        self.assertGreater(float(r_ds["data"]["underlying_facts"]["net_income"]), 150_000_000_000)

        c_tm, _ = self.svc.auto_calculate_company_valuation("8766", skip_ledger_verify=True)
        self.assertEqual(c_tm, 422)

    def test_03_screener_value_quality_sort_and_refresh_endpoint(self) -> None:
        """POST 刷新索引接口与 GET 价值共振选股筛选契约验证（索引写在临时副本，不动正式列表页数据）."""
        real_index = _index_path(PROJECT_ROOT / "data")
        before = real_index.read_bytes()
        temp_index = project_temp(self, "screener-refresh-") / real_index.name
        # 副本里的记录盖上当前规则版本：刚升估值参数版本、正式索引还没重算时，本测试也不受影响
        payload = json.loads(before)
        for record in payload["records"].values():
            record.update(current_rule_stamp(), verdict_rules_version=AIEngineAdapter.VERDICT_RULES_VERSION)
        temp_index.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        patcher = mock.patch("financial_reporting.screener_valuation_indexer._index_path", return_value=temp_index)
        patcher.start()
        self.addCleanup(patcher.stop)
        c_post, r_post = _dispatch_http(
            self.server, "POST", "/api/pipeline/refresh-value-index", {"tickers": ["CLMB"]}
        )
        self.assertEqual(c_post, 200)
        self.assertEqual(r_post["data"]["status"], "COMPLETED")
        idx = load_screener_valuation_index(PROJECT_ROOT / "data")
        self.assertIn("CLMB", idx)

        c_get, r_get = _dispatch_http(
            self.server,
            "GET",
            "/api/analytics/candidates?market=US&sort_by=value_quality&value_only=true&max_budget_jpy=50000&limit=15",
        )
        self.assertEqual(c_get, 200)
        gd = r_get["data"]
        self.assertTrue(gd["value_only"])
        self.assertGreater(len(gd["candidates"]), 0)
        for cand in gd["candidates"]:
            self.assertEqual(cand["valuation_status"], "OK")
            self.assertGreater(float(cand["margin_of_safety_pct"]), 0.0)
            self.assertIn(cand["fundamental_rating"], ("买入", "审慎增持"))
            self.assertGreaterEqual(int(cand.get("affordable_shares") or 0), 1)
        self.assertEqual(real_index.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()

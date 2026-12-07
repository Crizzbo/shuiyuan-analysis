# -*- coding: utf-8 -*-
"""公司显示名称唯一入口回归（config/company_names.json 2026-12-07.1，阶段 2 打样）：
- 名称表只写简称：不带括号说明、不含夸大用语，同一代码只能出现一次；
- 查名顺序：名称表简称 > 官方登记名（东证全角转半角）> 代码；指数、汇率不查登记名；
- 个股分析页与估值页的显示名一律查名称表，行情归档与分析快照里存的旧名不再采用（快照文件不改）；
  估值页核心标的的行业取行业归类，不再写业务描述。
只用内存数据与项目内临时目录，不读写 data/。
"""

from __future__ import annotations

import json
from pathlib import Path
import re
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from finance_tools.governance_and_pipeline import company_names as cn  # noqa: E402
from finance_tools.governance_and_pipeline.financial_analysis_gateway import FinancialAnalysisGateway  # noqa: E402
from financial_reporting.analysis_snapshot import write_snapshot  # noqa: E402
from financial_reporting.watersource_terminal_service import WatersourceTerminalService  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402

HYPE_PATTERNS = json.loads((ROOT / "config/display_honesty_rules.json").read_text(encoding="utf-8"))[
    "checks"]["hype_terms"]["patterns"]


class FakeUniverse:
    """只认识少数代码的官方登记表替身，记录被查过的键。"""

    def __init__(self, records):
        self.records = records
        self.queries = []

    def lookup(self, key, market=None):
        self.queries.append((key, market))
        name = self.records.get(key)
        return SimpleNamespace(company_name=name) if name is not None else None


class TestNameTable(unittest.TestCase):
    def test_names_are_plain_short_names(self):
        for code, name in cn.load_company_names().items():
            self.assertNotRegex(name, r"[()（）]", code)  # 业务说明不进名称
            for pattern in HYPE_PATTERNS:
                self.assertIsNone(re.search(pattern, name), f"{code}: {name}")

    def test_duplicate_code_is_rejected(self):
        path = project_temp(self, "names-dup-") / "names.json"
        path.write_text(json.dumps({"names": {"US": {"NVDA": "英伟达"}, "INDEX": {"NVDA": "重复"}}}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "NVDA"):
            cn.load_company_names(path)

    def test_normalize_ticker(self):
        for raw, code in (("TYO:8035", "8035"), ("1306.T", "1306"), (" nvda ", "NVDA"), ("NASDAQ:AAPL", "AAPL")):
            self.assertEqual(cn.normalize_ticker(raw), code)


class TestLookupOrder(unittest.TestCase):
    def identity(self, ticker, market=None, records=None):
        fake = FakeUniverse(records or {})
        with patch.object(cn.TieredUniverseManager, "get_instance", return_value=fake):
            return cn.company_identity(ticker, market), fake

    def test_table_name_wins_and_official_name_is_kept(self):
        ident, _ = self.identity("NVDA", "US", {"NVDA": "NVIDIA CORP"})
        self.assertEqual((ident["display_name"], ident["official_name"], ident["name_source"]),
                         ("英伟达", "NVIDIA CORP", "NAME_TABLE"))

    def test_unlisted_company_uses_official_name(self):
        ident, fake = self.identity("1301", None, {"TYO:1301": "極洋"})
        self.assertEqual((ident["display_name"], ident["name_source"]), ("極洋", "OFFICIAL_REGISTRY"))
        self.assertEqual(fake.queries, [("TYO:1301", "JP")])  # 日股按 TYO: 键直接命中，不逐条扫描

    def test_full_width_registry_name_is_normalized(self):
        ident, _ = self.identity("1305", "JP", {"TYO:1305": "ｉＦｒｅｅＥＴＦ　ＴＯＰＩＸ"})
        self.assertEqual(ident["display_name"], "iFreeETF TOPIX")

    def test_ticker_only_entry_falls_back_to_ticker(self):
        ident, _ = self.identity("ZZZZ", "US", {"ZZZZ": "ZZZZ"})
        self.assertEqual((ident["display_name"], ident["official_name"], ident["name_source"]), ("ZZZZ", None, "TICKER"))

    def test_index_skips_registry(self):
        ident, fake = self.identity("^VIX")
        self.assertEqual(ident["display_name"], "标普500波动率指数")
        self.assertEqual(fake.queries, [])


class TestPagesUseNameTable(unittest.TestCase):
    def setUp(self):
        root = project_temp(self, "names-pages-")
        raw = root / "data" / "google-finance" / "raw"
        raw.mkdir(parents=True)
        # 归档里存着采集当时写入的带宣传语旧名
        (raw / "20261204T210000_000001Z_NVDA_market_quote.json").write_text(json.dumps(
            {"source": "google_sheets_concurrent_collector", "quotes": {"NVDA": {
                "ticker": "NVDA", "company_name": "英伟达 (AI 算力 GPU 全球垄断霸主)", "current_price": 140.0,
                "is_valid": True, "currency": "USD", "market": "US", "timestamp_iso": "2026-12-04T21:00:00Z"}}},
            ensure_ascii=False), encoding="utf-8")
        self.svc = WatersourceTerminalService(project_root=root, auto_seed_board=False)

    def test_analysis_page_ignores_archived_name(self):
        result = self.svc.get_company_analysis("NVDA")
        data = result.get("data", result)
        self.assertEqual(data["company_name"], "英伟达")
        self.assertEqual(data["quote"]["company_name"], "英伟达")

    def test_snapshot_name_is_resolved_on_read(self):
        path = write_snapshot(self.svc.data_dir, {
            "ticker": "NVDA", "market": "US", "trading_date": "2026-12-04", "generated_at": "2026-12-05T00:00:00+00:00",
            "status": "VALUED",
            "valuation": {"company_name": "英伟达 (NVIDIA)", "fair_value": 1.0}, "blocked_reason": None})
        quotes_map, as_of = self.svc._read_latest_raw_quotes()
        valuation, _, source = self.svc.resolve_display_valuation(
            "NVDA", quotes_map=quotes_map, as_of_iso=as_of, market="US")
        self.assertEqual(source["kind"], "SNAPSHOT")
        self.assertEqual(valuation["company_name"], "英伟达")
        stored = json.loads(Path(path).read_text(encoding="utf-8"))
        self.assertEqual(stored["valuation"]["company_name"], "英伟达 (NVIDIA)")  # 快照文件不改

    def test_quote_list_and_watchlist_ignore_archived_name(self):
        quotes_map, _ = self.svc._read_latest_raw_quotes()
        self.assertEqual(quotes_map["NVDA"]["company_name"], "英伟达")
        data = self.svc.get_market_quotes("US")["data"]
        market = {q["ticker"]: q for q in data["all_quotes"]}
        self.assertEqual({q["ticker"]: q["company_name"] for q in data["us_indices"]}["RUT"], "罗素2000指数")
        self.assertEqual(market["NVDA"]["company_name"], "英伟达")
        rows = self.svc.get_watchlist_monitor(["NVDA"])["data"]["items"]
        self.assertEqual(rows[0]["company_name"], "英伟达")

    def test_name_index_for_frontend(self):
        data = self.svc.get_company_names()["data"]
        self.assertEqual(data["names"]["NVDA"], "英伟达")
        self.assertEqual(data["aliases"]["英伟达"], "NVDA")
        self.assertEqual(data["aliases"]["丰田"], "7203")          # 检索补充词
        self.assertEqual(data["aliases"]["软银"], "9984")          # 软银公司（9434）另有简称，“软银”只指软银集团
        self.assertNotIn("伯克希尔·哈撒韦 B 类股", data["aliases"])  # BRK.B 与 BRKB 同名，跳转会有歧义，不收
        self.assertIn("英伟达", cn.company_aliases("NVDA"))
        self.assertIn("NVIDIA CORP", cn.company_aliases("NVDA"))

    def test_valuation_list_uses_table_and_industry(self):
        items = {i["ticker"]: i for i in self.svc.get_finance_companies()["data"]["companies"] if i["is_core"]}
        gw = FinancialAnalysisGateway.get_instance()
        self.assertEqual(items["NVDA"]["company_name"], "英伟达")
        self.assertEqual(items["8035"]["company_name"], "东京电子")
        for ticker, item in items.items():
            self.assertEqual(item["sector_zh"], gw.analyze_industry(ticker).industry_name_zh, ticker)


if __name__ == "__main__":
    unittest.main()

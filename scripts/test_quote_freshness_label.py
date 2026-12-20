# -*- coding: utf-8 -*-
"""行情时效标签回归（config/quote_freshness_labels.json 2026-12-06.1）：
- 日期按市场当地时间换算：美股 21:00 UTC 为美东 16:00 收盘，日股 06:30 UTC 为东京 15:30 收盘，均归 2026-12-04；
- 盘中标签带当地时间；行情过期标“行情已过期”，不再混称“前收盘基准”；
- 不认识的状态标“时效未知”，不默认成“前收盘基准”；没有时间只给标签。
- 2026-12-07.1：官方数据源逐个列名（财政部、日本财务省、劳工统计局月度不再统称“官方日度数据”）；
  大盘基准指数、多资产矩阵、宏观指标三处不再各自写映射，统一附带 freshness；价格取自本地日线时标“本地日线收盘”。
- 2026-12-07.2：“暂无行情”“未接入数据源”不附日期；个股分析的行情附带 freshness（复制后再加，不改行情缓存），
  分析页抬头、标的概况与导出备忘录显示后端标签，前端词典不再自带行情时效文字。
- 批量采集结果每行附 freshness：入账行带日期，未入账行只标状态（暂无行情 / 已过期 / 核验失败）。
只用内存数据与项目内临时目录，不读写 data/。
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_reporting.quote_freshness_label import freshness_label, load_freshness_labels, quote_data_status  # noqa: E402
from financial_reporting.watersource_terminal_service import WatersourceTerminalService  # noqa: E402
from scripts.test_support.fixtures import freeze_quote_clock, project_temp  # noqa: E402
from scripts.test_terminal_refresh_performance import write_quote  # noqa: E402

LABELS = load_freshness_labels()


class TestFreshnessLabel(unittest.TestCase):
    def test_previous_close_dates_by_market(self):
        us = freshness_label("PREVIOUS_CLOSE", "2026-12-04T21:00:00Z", "US", LABELS)
        self.assertEqual((us["as_of_date"], us["text_zh"], us["tone"]), ("2026-12-04", "前收盘基准 · 2026-12-04", "baseline"))
        jp = freshness_label("PREVIOUS_CLOSE", "2026-12-04T06:30:00Z", "JP", LABELS)
        self.assertEqual(jp["as_of_date"], "2026-12-04")
        late_us = freshness_label("PREVIOUS_CLOSE", "2026-12-05T01:30:00Z", "US", LABELS)
        self.assertEqual(late_us["as_of_date"], "2026-12-04")  # UTC 已跨日，美东仍是 12-04

    def test_live_carries_local_time(self):
        live = freshness_label("FRESH", "2026-12-07T15:31:00Z", "US", LABELS)
        self.assertEqual(live["text_zh"], "盘中 · 2026-12-07 10:31 美东时间")
        self.assertEqual(live["tone"], "live")

    def test_each_session_has_its_own_label(self):
        """盘前、午间休市、盘后的报价各有自己的标注，不再一律写成“盘中”。"""
        for status, stamp, market, expected in (
            ("PRE_MARKET", "2026-12-15T09:51:00Z", "US", "盘前 · 2026-12-15 04:51 美东时间"),
            ("AFTER_HOURS", "2026-12-14T22:30:00Z", "US", "盘后 · 2026-12-14 17:30 美东时间"),
            ("LUNCH_BREAK", "2026-12-15T03:00:00Z", "JP", "午间休市 · 2026-12-15 12:00 东京时间"),
        ):
            with self.subTest(status=status):
                label = freshness_label(status, stamp, market, LABELS)
                self.assertEqual((label["status"], label["text_zh"], label["tone"]), (status, expected, "live"))

    def test_status_comes_from_the_session_table(self):
        for session, expected in (("regular_trading", "FRESH"), ("pre_market", "PRE_MARKET"),
                                  ("lunch_break", "LUNCH_BREAK"), ("after_hours", "AFTER_HOURS"),
                                  ("previous_close_baseline", "PREVIOUS_CLOSE")):
            with self.subTest(session=session):
                self.assertEqual(quote_data_status(True, session, LABELS), expected)
                self.assertIn(expected, LABELS["statuses"])  # 每个状态都有标签
        self.assertEqual(quote_data_status(False, "regular_trading", LABELS), "STALE_BLOCKED")
        # 表里没有的时段不猜：页面显示“时效未知”
        unknown = quote_data_status(True, "some_new_session", LABELS)
        self.assertEqual(freshness_label(unknown, "2026-12-15T09:51:00Z", "US", LABELS)["label_zh"], "时效未知")

    def test_status_is_derived_in_one_place(self):
        """从核验结果得出行情状态只有 quote_data_status 一处，各处不再自己写“不是前收盘就算盘中”。"""
        mixins = ROOT / "financial_reporting" / "terminal_mixins"
        for name in ("_quotes_ohlcv_mixin.py", "quotes_mixin.py"):
            source = (mixins / name).read_text(encoding="utf-8")
            self.assertIn("quote_data_status(", source, name)
            self.assertNotIn('"previous_close_baseline" else "FRESH"', source, name)  # 旧写法：不是前收盘就算盘中
            self.assertNotIn('"FRESH" if verified', source, name)  # 旧写法：不是盘中就算前收盘

    def test_stale_and_unknown_are_not_called_previous_close(self):
        stale = freshness_label("STALE_BLOCKED", "2026-11-20T21:00:00Z", "US", LABELS)
        self.assertEqual(stale["text_zh"], "行情已过期 · 2026-11-20")
        unknown = freshness_label("SOMETHING_NEW", "2026-12-04T21:00:00Z", "US", LABELS)
        self.assertEqual((unknown["status"], unknown["label_zh"]), ("UNKNOWN", "时效未知"))
        for result in (stale, unknown):
            self.assertNotIn("前收盘", result["text_zh"])

    def test_missing_or_bad_timestamp(self):
        self.assertEqual(freshness_label("NO_QUOTE", None, "US", LABELS)["text_zh"], "暂无行情")
        self.assertEqual(freshness_label("PREVIOUS_CLOSE", "不是时间", "US", LABELS)["text_zh"], "前收盘基准")
        self.assertEqual(freshness_label("PREVIOUS_CLOSE", "2026-12-04T16:00:00", "US", LABELS)["as_of_date"], "2026-12-04")

    def test_missing_quote_has_no_date(self):
        for status, label in (("NO_QUOTE", "暂无行情"), ("NOT_CONFIGURED", "未接入数据源")):
            result = freshness_label(status, "2026-12-04T21:00:00Z", "US", LABELS)
            self.assertEqual((result["text_zh"], result["as_of_date"]), (label, None))


class TestOfficialSources(unittest.TestCase):
    def test_each_official_source_named(self):
        cases = {
            "OFFICIAL_TREASURY_DAILY": "美国财政部日度数据",
            "OFFICIAL_MOF_DAILY": "日本财务省日度数据",
            "OFFICIAL_BLS_MONTHLY": "美国劳工统计局月度数据",
            "CBOE_OFFICIAL_DAILY": "CBOE 官方日度数据",
            "REALIZED_VOL_PROXY": "以 21 日实际波动率代替",
            "VERIFICATION_ERROR": "行情核验失败",
        }
        for status, label in cases.items():
            self.assertEqual(freshness_label(status, "2026-12-04", "US", LABELS)["text_zh"], f"{label} · 2026-12-04")


class TestDashboardUsesLabels(unittest.TestCase):
    def test_backend_has_no_private_maps(self):
        src = (ROOT / "financial_reporting" / "terminal_mixins" / "dashboard_mixin.py").read_text(encoding="utf-8")
        for stale_map in ("status_zh_map", "def _status_zh", '"STALE_BLOCKED": "前收盘基准"'):
            self.assertNotIn(stale_map, src)
        self.assertEqual(src.count('"freshness": freshness'), 2)  # 基准指数、多资产矩阵
        self.assertIn('return {"data_status_zh": label["label_zh"], "freshness": label}', src)  # 宏观指标

    def test_pages_show_backend_label(self):
        compass = (ROOT / "web/src/components/dashboard/MacroCompassCard.tsx").read_text(encoding="utf-8")
        self.assertNotIn("function getStatusBadge", compass)
        self.assertEqual(compass.count("<FreshnessBadge freshness={idx.freshness}"), 2)
        self.assertIn("<FreshnessBadge freshness={g.freshness}", compass)
        matrix = (ROOT / "web/src/components/dashboard/MacroMultiAssetMatrixCard.tsx").read_text(encoding="utf-8")
        self.assertIn("<FreshnessBadge freshness={row.freshness}", matrix)


class TestCompanyQuoteFreshness(unittest.TestCase):
    def setUp(self):
        root = project_temp(self, "freshness-company-")
        raw = root / "data" / "google-finance" / "raw"
        raw.mkdir(parents=True)
        write_quote(raw, "20261204T210000", "NVDA", 140.0)
        # 行情是 12 月 4 日（周五）收盘价；把时钟固定在紧接着的周六，时效判断不随运行日期变化
        freeze_quote_clock(self, datetime(2026, 12, 5, 2, 0, tzinfo=timezone.utc))
        self.svc = WatersourceTerminalService(project_root=root, auto_seed_board=False)

    def quote(self, ticker):
        result = self.svc.get_company_analysis(ticker)
        return result.get("data", result)["quote"]

    def test_quote_carries_label_without_touching_cache(self):
        self.assertEqual(self.quote("NVDA")["freshness"]["text_zh"], "前收盘基准 · 2026-12-04")
        cached, _ = self.svc._read_latest_raw_quotes()
        self.assertNotIn("freshness", cached["NVDA"])

    def test_unlisted_quote_says_not_configured(self):
        self.assertEqual(self.quote("ZZZZ")["freshness"]["text_zh"], "未接入数据源")


class TestBatchCollectLabels(unittest.TestCase):
    def test_rows_carry_labels(self):
        root = project_temp(self, "freshness-batch-")
        (root / "data" / "google-finance" / "raw").mkdir(parents=True)
        svc = WatersourceTerminalService(project_root=root, auto_seed_board=False)
        spark = {"NVDA": {"symbol": "NVDA", "latest_price": 149.3, "previous_close": 155.38,
                          "change": -6.08, "change_percent": -3.91}}
        with (
            patch("data_ingestion.providers.fetch_yahoo_spark_batch", return_value=spark),
            patch("finance_tools.governance_and_pipeline.concurrent_sheets_quote_collector."
                  "ConcurrentSheetsQuoteCollector.collect_all", return_value=[]),
        ):
            _, res = svc.batch_collect_stock_quotes(["NVDA", "SPY"], force_refresh=True)
        rows = {item["ticker"]: item for item in res["data"]["items"]}
        self.assertEqual(rows["NVDA"]["freshness"]["status"], rows["NVDA"]["data_status"])
        self.assertIsNotNone(rows["NVDA"]["freshness"]["as_of_date"])
        self.assertEqual(rows["SPY"]["freshness"]["text_zh"], "暂无行情")
        page = (ROOT / "web/src/components/collection/BatchQuotesWorkbench.tsx").read_text(encoding="utf-8")
        self.assertIn("item.freshness?.text_zh", page)
        self.assertNotIn("session_type", page)


class TestAnalyticsUsesLabels(unittest.TestCase):
    def test_frontend_dictionary_has_no_freshness_words(self):
        fmt = (ROOT / "web/src/utils/format.ts").read_text(encoding="utf-8")
        labels = fmt.split("export const CHINESE_LABELS", 1)[1].split("export function toChinese", 1)[0]
        for key in ("FRESH:", "PREVIOUS_CLOSE:", "STALE_BLOCKED:", "previous_close_baseline:", "regular_trading:"):
            self.assertNotIn(key, labels)

    def test_pages_show_backend_label(self):
        for rel in ("web/src/components/analytics/CompanyHeaderCard.tsx", "web/src/components/AnalyticsTab.tsx"):
            src = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("<FreshnessBadge freshness={quote?.freshness}", src, rel)
            self.assertNotIn("session_type", src, rel)
        memo = (ROOT / "web/src/utils/exportResearchMemo.ts").read_text(encoding="utf-8")
        self.assertIn("quote?.freshness?.text_zh", memo)
        self.assertNotIn("toChinese", memo)


class TestWatchlistUsesLabels(unittest.TestCase):
    def test_endpoint_wiring(self):
        src = (ROOT / "financial_reporting" / "terminal_mixins" / "_quotes_ohlcv_mixin.py").read_text(encoding="utf-8")
        self.assertIn('"freshness": freshness_label(data_status if cur_px is not None else "NO_QUOTE"', src)


if __name__ == "__main__":
    unittest.main()

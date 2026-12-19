"""时效说法只来自后端实际数据：缺数时不自填日期、来源或“已核对”之类的话（审查汇总第 8 项）.

审查实测：期限利差缺数时日期写死 2026-11-27，失业率与人民币汇率写死“BLS 2026-10 · FX 2026-11-28”并标
“美国劳工统计局月度数据”，联邦基金利率缺日期写 2025-12-31，日本十年期国债取到盘面价也标“日本财务省官方归档”，
恐慌指数、美元指数、美元兑日元没有报价时标“前收盘基准”并盖上批次时间。全部在项目内临时目录运行，不联网。
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_reporting.watersource_terminal_service import WatersourceTerminalService  # noqa: E402
from scripts import verify_display_honesty  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402

FRONTEND = ROOT / "web" / "src"


def _service(test, quotes=None):
    root = project_temp(test, "freshness-wording-")
    raw = root / "data" / "google-finance" / "raw"
    raw.mkdir(parents=True)
    if quotes:
        (raw / "20261218T210000_000001Z_batch_market_quote.json").write_text(
            json.dumps({"source": "test", "quotes": quotes}, ensure_ascii=False), encoding="utf-8")
    return WatersourceTerminalService(project_root=root, auto_seed_board=False)


class TestMacroIndicatorsWithoutData(unittest.TestCase):
    def setUp(self) -> None:
        self.data = _service(self).get_latest_indicators()["data"]
        self.by_id = {i["id"]: i for i in self.data["indicators"]}

    def test_no_hard_coded_dates_or_claims(self) -> None:
        text = json.dumps(self.data, ensure_ascii=False)
        for literal in ("2026-11-27", "2026-11-28", "BLS 2026-10", "2025-12-31", "日本财务省官方"):
            self.assertNotIn(literal, text)

    def test_missing_archive_items_read_as_missing(self) -> None:
        for ind_id in ("T10Y2Y", "US_U3_ARCHIVED"):
            item = self.by_id[ind_id]
            self.assertEqual((item["data_status"], item["as_of"], item["signal_zh"]), ("NO_QUOTE", None, "暂无归档数据"))

    def test_missing_quotes_are_not_previous_close(self) -> None:
        for ind_id in ("^VIX", "DXY", "USDJPY"):
            item = self.by_id[ind_id]
            self.assertEqual((item["data_status"], item["as_of"]), ("NO_QUOTE", None), ind_id)
        self.assertEqual(self.by_id["^VIX"]["signal_zh"], "暂无行情")  # 以前没有报价也写“平稳区间”


class TestJgbSourceFollowsTheData(unittest.TestCase):
    def test_market_quote_fallback_is_labelled_as_such(self) -> None:
        quote = {"ticker": "^JGB10Y", "current_price": 1.95, "is_valid": True, "currency": "JPY", "market": "JP",
                 "timestamp_iso": "2026-12-18T06:00:00Z"}
        by_id = {i["id"]: i for i in _service(self, {"^JGB10Y": quote}).get_latest_indicators()["data"]["indicators"]}
        jgb = by_id["JGB10Y"]
        self.assertEqual(jgb["source"], "盘面报价（官方归档缺失）")
        self.assertEqual(jgb["as_of"], "2026-12-18T06:00:00Z")
        self.assertNotIn("财务省", jgb["signal_zh"])


class TestFrontendDoesNotInventFreshness(unittest.TestCase):
    """页面在缺值时只显示缺值符号或“未提供”，不自填时效或核对结论；保存时间只用后端给的时间。"""

    def test_gate_rule_catches_fallback_claims(self) -> None:
        rules = verify_display_honesty.load_json(verify_display_honesty.RULES_PATH)
        check = rules["checks"]["freshness_fallback_claim"]
        claims = ["{note || '已按当前交易时段核对'}", "{ts ?? '实时更新'}", "{day || '最新交易日'}", "{x || `全量官方收盘统计`}"]
        honest = ["{note || MISSING_VALUE}", "{src || '等待官方原档'}", "{src || '待补全官方披露'}", "{day || '未提供'}"]
        self.assertEqual([verify_display_honesty._matches(check, c) for c in claims], [1, 1, 1, 1])
        self.assertEqual([verify_display_honesty._matches(check, c) for c in honest], [0, 0, 0, 0])

    def test_pages_have_no_fallback_claims(self) -> None:
        rules = verify_display_honesty.load_json(verify_display_honesty.RULES_PATH)
        counts = verify_display_honesty.scan(ROOT, {"checks": {"c": rules["checks"]["freshness_fallback_claim"]}})
        self.assertEqual(counts, {})

    def test_full_market_result_keeps_backend_time(self) -> None:
        text = (FRONTEND / "components" / "CollectionTab.tsx").read_text(encoding="utf-8")
        self.assertFalse("new Date().toISOString()" in text, "全市场更新结果不得拿浏览器时钟当保存时间")


if __name__ == "__main__":
    unittest.main()

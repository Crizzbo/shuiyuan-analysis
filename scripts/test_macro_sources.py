"""官方宏观来源与统一读数入口回归。

覆盖：财政部收益率曲线、纽约联储政策利率、Cboe 期权统计的解析（用录下的样例原文，不联网）；
统一读数入口按交易日取最近官方观测、校验归档摘要、展开日本央行接口结果；
研报宏观字段的“前值”标注、利差、日股专属利率与期权文字；每小时任务的指标投影与估值无风险利率。
全部离线：归档库与结果文件写入项目 .cache 临时目录，不读写 data/。
"""

from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data_ingestion.core import IngestionError  # noqa: E402
from data_ingestion.providers import Providers  # noqa: E402
from finance_tools.governance_and_pipeline import macro_snapshot as ms  # noqa: E402
from financial_reporting.terminal_mixins._quotes_macro_mixin import _QuotesMacroMixin  # noqa: E402
from scripts import daily_briefing_input as dbi  # noqa: E402
from scripts._scheduler_execution_mixin import _SchedulerExecutionMixin  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402

# 录下的官方原文样例（截取）
TREASURY_CSV = (
    'Date,"1 Mo","3 Mo","2 Yr","10 Yr","30 Yr"\n'
    "12/03/2026,4.29,4.34,4.86,5.08,5.42\n"
    "12/02/2026,4.29,4.33,N/A,5.07,5.42\n"  # 2 年期当日未发布：整行不收
    "12/01/2026,4.28,4.33,4.85,5.06,5.41\n"
).encode()
NYFED_JSON = json.dumps({"refRates": [
    {"effectiveDate": "2026-12-03", "type": "EFFR", "percentRate": 3.89, "targetRateFrom": 3.75,
     "targetRateTo": 4.00, "volumeInBillions": 96},
    {"effectiveDate": "2026-12-02", "type": "EFFR", "percentRate": 3.88, "targetRateFrom": 3.75, "targetRateTo": 4.00},
]}).encode()
# Cboe 页面把数据块拆在多段脚本里（真实页面即如此），并对引号转义
CBOE_HTML = (
    '<script>self.__next_f.push([1,"25:[\\"$\\",{\\"selectedDate\\":\\"2026-12-03\\",\\"optionsData\\":{\\"ratios\\":['
    '{\\"name\\":\\"TOTAL PUT/CALL RATIO\\",\\"value\\":\\"0.80\\"},{\\"name\\":\\"INDEX PUT/CALL RATIO\\",\\"value\\":\\"0.93\\"},'
    '{\\"name\\":\\"EQUITY PUT/CALL RATIO\\",\\"value\\":\\"0.47\\"}],\\"SUM OF ALL PRODUCTS\\":[{\\"name\\":\\"VOLUME\\",'
    '\\"call\\":7764774,\\"put\\":6245094,\\"total\\":14009868}],\\"XSPBX\\":[{\\"name\\":\\"VOLUME\\",\\"total\\":0'
    '"])</script><script>self.__next_f.push([1,"}]}}]"])</script>'
).encode()
BOJ_PAYLOAD = {"STATUS": 200, "RESULTSET": [{"SERIES_CODE": "STRDCLUCON", "VALUES": {
    "SURVEY_DATES": [20261130, 20261201, 20261202, 20261203], "VALUES": [1.228, 1.227, None, 1.229]}}]}


class FakeHttp:
    sources = {}

    def __init__(self, body):
        self.body, self.calls = body, []

    def fetch(self, provider, url, **kwargs):
        self.calls.append((provider, url, kwargs.get("params")))
        return self.body, {"origin_url": url}


class TestOfficialProviders(unittest.TestCase):
    def test_treasury_curve_keeps_complete_days_in_date_order(self):
        http = FakeHttp(TREASURY_CSV)
        rows, _notes = Providers(http).source_us_treasury("par_yield_curve", {"year": "2026"})
        self.assertEqual([r["observation_date"] for r in rows], ["2026-12-01", "2026-12-03"])
        self.assertEqual((rows[-1]["UST2Y"], rows[-1]["UST10Y"], rows[-1]["UST3M"]), (4.86, 5.08, 4.34))
        self.assertEqual(http.calls[0][0], "us_treasury")
        self.assertIn("/2026/all", http.calls[0][1])
        with self.assertRaises(IngestionError):
            Providers(FakeHttp(b"Date,foo\n12/03/2026,1\n")).source_us_treasury("par_yield_curve", {"year": "2026"})

    def test_nyfed_effr_with_target_band(self):
        rows, _ = Providers(FakeHttp(NYFED_JSON)).source_nyfed("effr", {"last": "10"})
        self.assertEqual(rows[-1], {"observation_date": "2026-12-03", "EFFR": 3.89, "target_from": 3.75,
                                    "target_to": 4.0, "volume_bn": 96})
        self.assertEqual(rows[0]["observation_date"], "2026-12-02")

    def test_cboe_ratios_and_volume_across_split_scripts(self):
        rows, _ = Providers(FakeHttp(CBOE_HTML)).source_cboe("daily_market_statistics", {})
        self.assertEqual(rows, [{"observation_date": "2026-12-03", "TOTAL_PCR": 0.8, "EQUITY_PCR": 0.47,
                                 "INDEX_PCR": 0.93, "TOTAL_CALL_VOLUME": 7764774, "TOTAL_PUT_VOLUME": 6245094}])
        with self.assertRaises(IngestionError):  # 页面结构变化：明确失败，不出数
            Providers(FakeHttp(b"<html>maintenance</html>")).source_cboe("daily_market_statistics", {})


def _archive(test, results):
    """在项目 .cache 下写结果文件与 market_archive；results: 归档编号 → records。返回归档库路径。"""
    tmp = project_temp(test, "macro-")
    db = tmp / ".cache" / "terminal" / "queue.sqlite3"
    db.parent.mkdir(parents=True)
    rows = []
    for archive_id, records in results.items():
        path = tmp / f"{archive_id}.json"
        content = json.dumps({"records": records}).encode()
        path.write_bytes(content)
        rel = path.relative_to(ROOT).as_posix()
        rows.append({"id": archive_id, "status": "collected", "record_count": len(records), "result_path": rel,
                     "result_sha256": sha256(content).hexdigest(),
                     "artifacts": [{"origin_url": f"https://example.gov/{archive_id}"}]})
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE market_archive (market TEXT, symbol TEXT, result TEXT, PRIMARY KEY(market, symbol))")
        conn.executemany("INSERT INTO market_archive VALUES (?,?,?)", ms.archive_rows(rows))
    return db


SAMPLE = {
    "UST_CURVE": [{"observation_date": "2026-12-02", "UST2Y": 4.80, "UST10Y": 5.07},
                  {"observation_date": "2026-12-03", "UST2Y": 4.86, "UST10Y": 5.08},
                  {"observation_date": "2026-12-04", "UST2Y": 4.90, "UST10Y": 5.02}],
    "NYFED_EFFR": [{"observation_date": "2026-12-03", "EFFR": 3.89, "target_from": 3.75, "target_to": 4.0}],
    "CBOE_DAILY": [{"observation_date": "2026-12-03", "TOTAL_PCR": 0.8, "EQUITY_PCR": 0.47, "INDEX_PCR": 0.93,
                    "TOTAL_CALL_VOLUME": 7764774, "TOTAL_PUT_VOLUME": 6245094}],
    "JGB_CURVE": [{"observation_date": "2026-12-03", "JGB2Y": 1.862, "JGB10Y": 2.81}],
    "BOJ_CALL_RATE": [BOJ_PAYLOAD],
}


class TestMacroSnapshot(unittest.TestCase):
    def test_latest_official_reading_on_or_before_the_day(self):
        db = _archive(self, SAMPLE)
        snap = ms.load_macro_snapshot(db, as_of_day="2026-12-03")
        self.assertEqual((snap["us_10y"].value, snap["us_10y"].observation_date), (5.08, "2026-12-03"))
        self.assertEqual(snap["us_10y"].source_url, "https://example.gov/UST_CURVE")
        self.assertEqual(snap["effr"].extra["target_to"], 4.0)
        self.assertEqual((snap["boj_call_rate"].value, snap["boj_call_rate"].observation_date), (1.229, "2026-12-03"))
        self.assertEqual(ms.load_macro_snapshot(db)["us_10y"].observation_date, "2026-12-04")
        self.assertEqual(ms.load_macro_snapshot(db, as_of_day="2026-12-02")["boj_call_rate"].value, 1.227)  # 跳过休市空值
        self.assertNotIn("effr", ms.load_macro_snapshot(db, as_of_day="2026-12-02"))

    def test_tampered_archive_is_not_read(self):
        db = _archive(self, {"UST_CURVE": SAMPLE["UST_CURVE"]})
        with sqlite3.connect(db) as conn:
            item = json.loads(conn.execute("SELECT result FROM market_archive").fetchone()[0])
        (ROOT / item["result_path"]).write_text(json.dumps({"records": [{"observation_date": "2026-12-03", "UST10Y": 9.9}]}))
        ms._CACHE.clear()
        self.assertEqual(ms.load_macro_snapshot(db), {})

    def test_collection_jobs_fill_period_parameters(self):
        jobs = {j["id"]: j for j in ms.macro_collection_jobs(date(2027, 1, 5))}
        self.assertEqual(set(jobs), set(ms.MACRO_SOURCES))
        self.assertEqual(jobs["UST_CURVE"]["params"]["year"], "2027")
        self.assertEqual(jobs["BOJ_CALL_RATE"]["params"]["startDate"], "202612")  # 跨年取上月
        self.assertEqual(ms.archive_rows([{"id": "X", "status": "network_error"}, {"id": "Y", "status": "collected", "record_count": 0}]), [])


class TestBriefingMacroText(unittest.TestCase):
    def setUp(self):
        self.snap = ms.load_macro_snapshot(_archive(self, SAMPLE), as_of_day="2026-12-03")

    def test_us_fields_mark_previous_values_and_spread(self):
        tnx = {"price": 5.022, "change_percent": -1.06, "timestamp_iso": "2026-12-04T21:00:00Z"}
        out = dbi.macro_fields("US", "2026-12-04", self.snap, tnx)
        self.assertEqual(out["us_2y_yield"], "4.86%（美国财政部 2026-12-03，前值）")
        self.assertIn("5.08%（美国财政部 2026-12-03，前值）；盘面 ^TNX 5.022%", out["us_10y_yield"])
        self.assertIn("+0.22 个百分点（长端高于短端", out["yield_spread_10_2"])
        self.assertIn("联储目标区间 3.75%~4.00%", out["effr_policy_rate"])
        self.assertNotIn("jgb_10y_yield", out)
        same_day = dbi.macro_fields("US", "2026-12-03", self.snap, None)
        self.assertEqual(same_day["us_2y_yield"], "4.86%（美国财政部 2026-12-03）")
        inverted = dict(self.snap, us_2y=ms.MacroReading(5.5, "2026-12-03", "美国财政部"))
        self.assertIn("曲线倒挂", dbi.macro_fields("US", "2026-12-03", inverted, None)["yield_spread_10_2"])
        no_2y = {k: v for k, v in self.snap.items() if k != "us_2y"}
        self.assertEqual(dbi.macro_fields("US", "2026-12-03", no_2y, None)["us_2y_yield"], dbi.NO_SOURCE)

    def test_jp_fields_and_option_text(self):
        out = dbi.macro_fields("JP", "2026-12-04", self.snap, None)
        self.assertEqual(out["jgb_10y_yield"], "2.810%（日本财务省 2026-12-03，前值）")
        self.assertEqual(out["boj_call_rate"], "1.229%（日本央行 2026-12-03，前值）")
        us_opt = dbi.options_fields("US", "2026-12-03", self.snap)
        self.assertEqual(us_opt["put_call_ratio"], "全市场 0.80、个股 0.47、指数 0.93（Cboe 官网 2026-12-03）")
        self.assertIn("看涨 776.5 万张、看跌 624.5 万张", us_opt["options_market_dynamics"])
        self.assertIn("大单明细", us_opt["options_market_dynamics"])
        jp_opt = dbi.options_fields("JP", "2026-12-03", self.snap)
        self.assertTrue(jp_opt["put_call_ratio"].startswith("日本期权市场暂无可靠来源"))
        self.assertEqual(dbi.options_fields("US", "2026-12-03", {}), {"put_call_ratio": dbi.NO_SOURCE,
                                                                       "options_market_dynamics": dbi.NO_SOURCE})

    def test_briefing_carries_required_macro_fields(self):
        inputs = {"snapshots": [], "calibration": None, "close": None, "screening": {}}
        data = dbi.build_briefing_input("JP", "2026-12-03", inputs=inputs, quotes={}, news=[], macro=self.snap,
                                        params=dbi.load_params())
        for key in ("us_10y_yield", "us_2y_yield", "yield_spread_10_2", "dxy_index", "usd_jpy_rate", "jgb_2y_yield"):
            self.assertIn(key, data["macro_and_liquidity"])
        self.assertEqual(data["market_sentiment_and_options"]["fear_greed_gauge"], dbi.NO_SOURCE)


class TestConsumers(unittest.TestCase):
    def test_indicator_projection_and_risk_free_rate_use_official_readings(self):
        db = _archive(self, SAMPLE)
        inds = {i["id"]: i for i in _SchedulerExecutionMixin.macro_indicators(SimpleNamespace(path=db))}
        self.assertEqual((inds["DGS10"]["value"], inds["DGS10"]["as_of"]), (5.02, "2026-12-04"))
        self.assertEqual(inds["EFFR"]["source"], "纽约联储官方归档")
        self.assertEqual(inds["JGB10Y"]["value"], 2.81)

        svc = SimpleNamespace(root=db.parents[2])
        tnx = {"^TNX": {"price": 4.0, "timestamp_iso": "2026-12-05T00:00:00Z"}}
        rf, as_of, label = _QuotesMacroMixin._resolve_risk_free_baseline(svc, "US", quotes_map=tnx)
        self.assertEqual((rf, as_of), (0.0502, "2026-12-04"))  # 官方优先，不取盘面
        self.assertIn("美国财政部", label)
        self.assertEqual(_QuotesMacroMixin._resolve_risk_free_baseline(svc, "JP", quotes_map={})[0], 0.0281)
        empty = SimpleNamespace(root=project_temp(self, "no-archive-"))
        rf, _, label = _QuotesMacroMixin._resolve_risk_free_baseline(empty, "US", quotes_map=tnx)
        self.assertEqual(rf, 0.04)
        self.assertIn("官方归档缺失", label)


if __name__ == "__main__":
    unittest.main()

"""收盘后并入日线归档回归：接续规则（缺口、拆股、冷门股）、三步并入、量价股不降级、限流中止、缓存随归档失效。

全部离线：归档库、结果文件写入项目 .cache 临时目录；行情请求用替身，不读写 data/。
"""

from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data_ingestion.core import encode  # noqa: E402
from scripts import daily_archive_merge as dam  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402

DAYS = ["2026-11-20", "2026-11-24", "2026-11-25", "2026-11-27", "2026-11-30", "2026-12-01", "2026-12-02", "2026-12-03"]
WINDOW = DAYS[3:]  # 收盘汇总里的 5 天走势：11-27 起（11-26 感恩节休市）


def close_bars(days, price=10.0):
    return [{"Date": d, "Close": price, "price_basis": "close_series"} for d in days]


def ohlcv_bars(days):
    return [{"Date": f"{d}T09:30:00-05:00", "Open": 10, "High": 11, "Low": 9, "Close": 10, "Volume": 1000} for d in days]


class TestExtendCloseSeries(unittest.TestCase):
    since = "2026-11-25"  # 窗口首日 11-27 的前一个交易日

    def test_contiguous_series_is_extended(self):
        merged, verdict = dam.extend_close_series(close_bars(DAYS[:4]), close_bars(WINDOW), self.since)
        self.assertEqual(verdict, "APPENDED")
        self.assertEqual([r["Date"] for r in merged], DAYS)

    def test_thinly_traded_stock_without_bars_in_between_is_not_a_gap(self):
        merged, verdict = dam.extend_close_series(close_bars(DAYS[:3]), close_bars(["2026-12-03"]), self.since)
        self.assertEqual(verdict, "APPENDED")  # 11-27 至 12-02 没有成交，不是缺数据
        self.assertEqual(merged[-1]["Date"], "2026-12-03")

    def test_missing_trading_days_need_full_refetch(self):
        self.assertEqual(dam.extend_close_series(close_bars(DAYS[:1]), close_bars(WINDOW), self.since), (None, "GAP"))

    def test_split_on_overlap_day_is_not_spliced(self):
        verdict = dam.extend_close_series(close_bars(DAYS[:4], 20.0), close_bars(WINDOW, 10.0), self.since)[1]
        self.assertEqual(verdict, "PRICE_MISMATCH")

    def test_nothing_newer(self):
        self.assertEqual(dam.extend_close_series(close_bars(DAYS), close_bars(WINDOW), self.since), (None, "NOTHING_NEW"))

    def test_series_trimmed_to_one_year_window(self):
        old = close_bars(["2025-11-01", "2025-12-20", *DAYS[:4]])
        merged, _ = dam.extend_close_series(old, close_bars(WINDOW), self.since)
        self.assertEqual(merged[0]["Date"], "2025-12-20")


class _Dummy:
    def close(self):
        pass


class TestMergeCloseIntoArchive(unittest.TestCase):
    def setUp(self):
        self.tmp = project_temp(self, "archive-merge-")
        self.db = self.tmp / "queue.sqlite3"
        self.results = self.tmp / "results"
        self.results.mkdir()
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("CREATE TABLE market_archive (market TEXT NOT NULL, symbol TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(market, symbol))")
        self._archive("AAA", close_bars(DAYS[:4]))  # 可直接接上
        self._archive("BBB", close_bars(DAYS[:1]))  # 缺交易日，重拉一年
        self._archive("CCC", close_bars(DAYS[:4], 20.0))  # 拆股，重拉一年但上游没有返回
        self._archive("DDD", ohlcv_bars(DAYS[:4]), dataset="daily")  # 量价股，最旧先刷新
        self._archive("EEE", ohlcv_bars(DAYS[:5]), dataset="daily")  # 量价股，刷新时被限流
        self._archive("FFF", close_bars(DAYS))  # 已是最新
        source = self._file("source.json", {"records": [
            {"symbol": s, "bars": close_bars(WINDOW)} for s in ("AAA", "BBB", "CCC", "DDD", "EEE", "FFF")]})
        self.payload = {"trading_date": "2026-12-03", "generated_at": "2026-12-04T08:50:00+00:00", "source_results": [source]}
        self.jobs = []

    def _file(self, name, doc):
        path = self.tmp / name
        path.write_bytes(encode(doc))
        return path.relative_to(ROOT).as_posix()

    def _archive(self, code, records, dataset="spark_batch"):
        rel = self._file(f"{code}-old.json", {"records": records})
        item = {"id": code, "dataset": dataset, "status": "collected", "result_path": rel,
                "result_sha256": sha256((ROOT / rel).read_bytes()).hexdigest(), "summary": dam.build_summary(records)}
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("INSERT INTO market_archive VALUES ('US', ?, ?)", (code, json.dumps(item)))

    def _plan(self, plan, archive, sources, refresh):
        out = []
        for job in plan["jobs"]:
            self.jobs.append((job["dataset"], job["params"].get("symbols") or job["params"]["symbol"]))
            if job["dataset"] == "spark_batch":
                path = self._file(f"{job['id']}.json", {"records": [{"symbol": "BBB", "bars": close_bars(DAYS)}]})
                out.append({"id": job["id"], "status": "collected", "result_path": path, "artifacts": ["raw"]})
            elif job["id"] == "EEE":
                out.append({"id": "EEE", "status": "rate_limited"})
            else:
                path = self._file(f"{job['id']}-new.json", {"records": ohlcv_bars(DAYS)})
                out.append({"id": job["id"], "dataset": "daily", "status": "collected", "result_path": path,
                            "result_sha256": sha256((ROOT / path).read_bytes()).hexdigest()})
        return out

    def _merge(self):
        return dam.merge_close_into_archive("US", self.payload, db_path=self.db, results_dir=self.results,
                                            plan_runner=self._plan, sources={}, archive_factory=_Dummy)

    def _row(self, code):
        with closing(sqlite3.connect(self.db)) as conn:
            return json.loads(conn.execute("SELECT result FROM market_archive WHERE symbol=?", (code,)).fetchone()[0])

    def test_three_steps_bring_archive_to_latest_close(self):
        summary = self._merge()
        self.assertEqual({k: summary[k] for k in ("already_fresh", "appended", "refetched", "refetch_failed",
                                                   "ohlcv_refreshed", "ohlcv_pending", "stop_reason")},
                         {"already_fresh": 1, "appended": 1, "refetched": 1, "refetch_failed": 1,
                          "ohlcv_refreshed": 1, "ohlcv_pending": 1, "stop_reason": "rate_limited"})
        self.assertEqual(self.jobs, [("spark_batch", ["BBB", "CCC"]), ("daily", "DDD"), ("daily", "EEE")])

        for code in ("AAA", "BBB", "DDD"):
            row = self._row(code)
            self.assertEqual(row["summary"]["last_date"], "2026-12-03", code)
            content = (ROOT / row["result_path"]).read_bytes()
            self.assertEqual(sha256(content).hexdigest(), row["result_sha256"])  # 初筛读归档时会核对摘要
        self.assertEqual(self._row("AAA")["summary"]["count"], len(DAYS))
        self.assertEqual(self._row("DDD")["summary"]["price_basis"], "ohlcv")  # 量价股不降级
        self.assertTrue(self._row("DDD")["summary"]["has_volume"])
        self.assertEqual(self._row("CCC")["summary"]["last_date"], "2026-11-27")  # 重拉失败保留原样
        self.assertEqual(self._row("EEE")["summary"]["last_date"], "2026-11-30")  # 限流未刷新，下次再做
        self.assertIn("余 1 只量价下次收盘后续刷", dam.archive_message(summary))

    def test_rerun_is_idempotent_for_already_merged(self):
        self._merge()
        self.jobs.clear()
        summary = self._merge()
        self.assertEqual(summary["appended"], 0)
        self.assertEqual(self.jobs, [("spark_batch", ["CCC"]), ("daily", "EEE")])


class TestArchiveCacheFollowsReplacedRows(unittest.TestCase):
    def test_replaced_row_is_visible_after_invalidation(self):
        import scripts.terminal_scheduler as ts

        tmp = project_temp(self, "archive-cache-")
        sched = ts.TerminalScheduler(tmp, None, True, handlers={t: (lambda _r: ("SUCCESS", {})) for t in ts.TASKS})

        def put(days):
            rel = (tmp / f"x{len(days)}.json")
            rel.write_bytes(encode({"records": close_bars(days)}))
            item = {"id": "AAA", "status": "collected", "result_path": rel.relative_to(ROOT).as_posix(),
                    "result_sha256": sha256(rel.read_bytes()).hexdigest()}
            with sched._connect() as conn:
                conn.execute("INSERT OR REPLACE INTO market_archive VALUES ('US','AAA',?)", (json.dumps(item),))

        def last_day():
            return [records[-1]["Date"] for _item, records in sched._archived_records("US_DAILY")]

        put(DAYS[:4])
        self.assertEqual(last_day(), ["2026-11-27"])
        put(DAYS)
        sched._invalidate_caches(archive_changed=True)
        self.assertEqual(last_day(), ["2026-12-03"])


if __name__ == "__main__":
    unittest.main()

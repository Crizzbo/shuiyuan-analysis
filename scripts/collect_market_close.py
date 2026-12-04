# -*- coding: utf-8 -*-
"""全名录收盘价采集：收盘后把一个市场全部上市代码的当日收盘价写成一个汇总文件。

用法：python scripts/collect_market_close.py --market JP
- 只在收盘后或开盘前运行：盘中（含东证午休）拒绝，避免把盘中价当作收盘价；
- 先核对参照标的的常规时段成交时间已到当日收盘时刻（数据源公布收盘价有延迟，实测东证约十几分钟），未到则不生成；
- 经项目数据接入管道请求（共享额度与限速、原始响应先归档），每 20 只一个请求；
- 只收录日线日期等于目标交易日的标的；当日无成交或停牌的单列，不当作当日收盘价；
- 结果只追加写入 data/market_close/<交易日>/<市场>__<生成时间>.json。
退出码：0 写入成功；1 盘中拒绝或额度耗尽等未完成。
"""

from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data_ingestion.core import Archive, project_path  # noqa: E402
from data_ingestion.providers import fetch_yahoo_regular_market_time  # noqa: E402
from finance_tools.governance_and_pipeline.concurrent_sheets_quote_collector import ConcurrentSheetsQuoteCollector  # noqa: E402
from finance_tools.governance_and_pipeline.market_close_store import build_close_payload, write_market_close  # noqa: E402
from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine  # noqa: E402
from financial_core.engines.universe_filter_engine import to_yahoo_symbol  # noqa: E402
from scripts._scheduler_config import market_symbols  # noqa: E402
from scripts.ingest_data import read, run_plan  # noqa: E402

BATCH = 20  # Yahoo 批量接口单次上限
PLAN_JOBS = 50  # 每次提交给数据接入管道的请求数（管道上限 200）
STOP_STATUSES = {"quota_exhausted", "rate_limited", "browser_required"}
UNIVERSE_FILE = {"US": "data/universe/sec_company_tickers.json", "JP": "data/universe/jpx_company_tickers.json"}
CLOSE_REFERENCE = {"US": "SPY", "JP": "7203.T"}  # 判断收盘价是否已公布的高流动性参照标的


class SessionOpenError(RuntimeError):
    """盘中，或数据源尚未公布当日收盘价：不生成收盘汇总，留待下次运行。"""


def universe_names(market: str) -> Dict[str, str]:
    rows = read(UNIVERSE_FILE[market])
    rows = rows.values() if isinstance(rows, dict) else rows
    if market == "US":
        return {str(r.get("ticker") or "").upper(): str(r.get("title") or "") for r in rows}
    return {str(r.get("code") or "").upper(): str(r.get("name") or "") for r in rows}


def symbol_plan(market: str) -> List[Tuple[str, str]]:
    """全名录（代码, 行情接口代码），接口代码去重。"""
    pairs, seen = [], set()
    for code in market_symbols(market):
        ysym = to_yahoo_symbol(market, code)
        if ysym and ysym not in seen:
            seen.add(ysym)
            pairs.append((code, ysym))
    return pairs


def collect_market_close(
    market: str,
    *,
    data_dir: Path,
    now: Optional[datetime] = None,
    pairs: Optional[List[Tuple[str, str]]] = None,
    names: Optional[Dict[str, str]] = None,
    plan_runner: Callable[..., List[Dict[str, Any]]] = run_plan,
    close_probe: Callable[[str], Dict[str, Any]] = fetch_yahoo_regular_market_time,
    sources: Optional[Dict[str, Any]] = None,
    archive_factory: Callable[[], Any] = Archive,
    progress: Callable[[str], None] = lambda _msg: None,
) -> Tuple[Dict[str, Any], Path]:
    now = now or datetime.now(timezone.utc)
    status = ExchangeCalendarEngine.get_session_status(market, now)
    if status.is_today_trading_day and status.session_phase in ("REGULAR_TRADING", "LUNCH_BREAK"):
        raise SessionOpenError(f"{market} 正在交易（{status.session_label_zh}），收盘后再生成收盘汇总")
    trading_day = status.target_trading_day
    close_utc = ConcurrentSheetsQuoteCollector.session_close_utc(market, trading_day)
    probe = close_probe(CLOSE_REFERENCE[market])
    if probe["time"] < close_utc.timestamp():
        published = datetime.fromtimestamp(probe["time"], timezone.utc).isoformat()
        raise SessionOpenError(f"{market} {trading_day} 收盘价尚未公布（参照 {CLOSE_REFERENCE[market]} 最新成交 {published}），稍后再采")
    close_time = close_utc.isoformat().replace("+00:00", "Z")
    pairs = pairs if pairs is not None else symbol_plan(market)
    names = names if names is not None else universe_names(market)
    sources = sources if sources is not None else read("data/ingestion-sources.json")["sources"]

    sym_to_code = {ysym: code for code, ysym in pairs}
    chunks = [pairs[i:i + BATCH] for i in range(0, len(pairs), BATCH)]
    jobs = [{
        "id": f"close-{market}-{trading_day}-{i:04d}",
        "provider": "yfinance",
        "dataset": "spark_batch",
        "params": {"symbols": [y for _, y in chunk], "range": "5d", "as_of": trading_day},
    } for i, chunk in enumerate(chunks)]

    closes: Dict[str, Dict[str, Any]] = {}
    not_on_day: Dict[str, str] = {}
    answered: set = set()
    source_results: List[str] = []
    stop_reason: Optional[str] = None
    with closing(archive_factory()) as archive:
        for start in range(0, len(jobs), PLAN_JOBS):
            results = plan_runner({"schema_version": "1.0.0", "jobs": jobs[start:start + PLAN_JOBS]}, archive, sources, refresh=True)
            for res in results:
                if res.get("status") in STOP_STATUSES:
                    stop_reason = res["status"]
                    break
                if res.get("status") != "collected" or not res.get("result_path"):
                    continue
                source_results.append(res["result_path"])
                for row in json.loads(project_path(res["result_path"]).read_bytes()).get("records", []):
                    code = sym_to_code.get(str(row.get("symbol") or ""))
                    if not code:
                        continue
                    answered.add(code)
                    if row.get("last_date") != trading_day:
                        not_on_day[code] = str(row.get("last_date"))
                        continue
                    entry = {"close": row["latest_price"], "previous_close": row.get("previous_close")}
                    if row.get("extended_hours_price"):
                        entry["extended_hours_price"] = row["extended_hours_price"]
                    if names.get(code):
                        entry["name"] = names[code]
                    closes[code] = entry
            progress(f"{market} 已处理 {min(start + PLAN_JOBS, len(jobs))}/{len(jobs)} 个请求，收盘价 {len(closes)} 只")
            if stop_reason:
                break

    payload = build_close_payload(
        market=market, trading_date=trading_day, close_time_utc=close_time,
        generated_at=now.isoformat(), requested=len(pairs),
        closes=closes, not_on_trading_date=not_on_day,
        failed=[code for code, _ in pairs if code not in answered], stop_reason=stop_reason,
        source_results=source_results,
    )
    return payload, write_market_close(data_dir, payload)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="全名录收盘价采集（每市场每日一个汇总文件）")
    parser.add_argument("--market", choices=("US", "JP"), required=True)
    args = parser.parse_args(argv)
    try:
        payload, path = collect_market_close(args.market, data_dir=PROJECT_ROOT / "data", progress=print)
    except SessionOpenError as exc:
        print(f"[未生成] {exc}")
        return 1
    print(
        f"[{payload['trading_date']}] {args.market} 名录 {payload['requested']} 只 · 收盘价 {payload['collected']} 只 · "
        f"当日无成交/停牌 {len(payload['not_on_trading_date'])} 只 · 未取到 {len(payload['failed'])} 只"
        + (f" · 中止原因 {payload['stop_reason']}" if payload["stop_reason"] else "")
        + f" -> {path.relative_to(PROJECT_ROOT).as_posix()}"
    )
    return 1 if payload["stop_reason"] else 0


if __name__ == "__main__":
    sys.exit(main())

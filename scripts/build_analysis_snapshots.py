# -*- coding: utf-8 -*-
"""生成每日分析快照（收盘采集后运行）。

用法：python scripts/build_analysis_snapshots.py --tickers NVDA 8035
先为涉及的市场生成当日市场校准（市场隐含回报、行业贝塔收缩目标），再逐只生成估值快照。
只使用本地已归档的行情与财报，不联网；结果只追加写入 data/snapshots/market_calibration/ 与 data/snapshots/analysis/。
退出码：0 全部生成（含“估值被拦截”的快照）；1 有标的缺少有效行情交易日、未生成快照。
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
from typing import Any, Callable, Dict, List

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_reporting.analysis_snapshot import build_snapshot, write_snapshot  # noqa: E402
from financial_reporting.market_calibration import build_market_calibration, write_calibration  # noqa: E402
from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway  # noqa: E402


def rebuild_market(svc: Any, market: str, tickers: List[str], progress: Callable[[str], None] = print) -> Dict[str, Any]:
    """先生成该市场当日校准，再逐只生成估值快照；返回摘要（定时任务与命令行共用）。"""
    cal = build_market_calibration(svc, market)
    summary: Dict[str, Any] = {"market": market, "calibration": None, "snapshots": [], "failed": []}
    try:
        cal_path = write_calibration(svc.data_dir, cal)
    except ValueError as exc:
        progress(f"[市场校准未生成] {exc}")
    else:
        erp = f"{cal['implied_erp'] * 100:.2f}%" if cal["implied_erp"] is not None else "无"
        summary["calibration"] = {
            "trading_date": cal["trading_date"], "status": cal["status"], "constituents": cal["constituents"],
            "excluded_unofficial_filings": cal["excluded_unofficial_filings"], "implied_erp": cal["implied_erp"],
            "path": cal_path.relative_to(PROJECT_ROOT).as_posix(),
        }
        progress(
            f"[市场校准 {cal['trading_date']}] {market} 状态 {cal['status']} · 官方财报成分股 {cal['constituents']} 家"
            f"（非官方财报未计入 {cal['excluded_unofficial_filings']} 家） · 隐含风险溢价 {erp} · "
            f"按长期常规回报整体偏贵 {cal['market_premium_over_long_run_pct']}% -> {summary['calibration']['path']}"
        )
    for ticker in tickers:
        snap = build_snapshot(svc, ticker)
        try:
            path = write_snapshot(svc.data_dir, snap)
        except ValueError as exc:
            summary["failed"].append(ticker)
            progress(f"[未生成] {ticker}: {exc}")
            continue
        val = snap["valuation"] or {}
        corridor = val.get("valuation_corridor") or {}
        detail = (
            f"现价 {snap['quote']['price']} · 公允价 {corridor.get('base_fair_value', {}).get('value_per_share')} · "
            f"安全边际 {corridor.get('margin_of_safety_pct')}%"
            if snap["status"] == "VALUED"
            else f"估值被拦截：{snap['blocked_reason']['message']}"
        )
        summary["snapshots"].append({"ticker": snap["ticker"], "status": snap["status"]})
        progress(f"[{snap['trading_date']}] {snap['ticker']} {detail} -> {path.relative_to(PROJECT_ROOT).as_posix()}")
    return summary


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="生成每日分析快照")
    parser.add_argument("--tickers", nargs="+", required=True, help="股票代码，如 NVDA 8035")
    args = parser.parse_args(argv)

    from financial_reporting.watersource_terminal_service import WatersourceTerminalService

    svc = WatersourceTerminalService()
    failed = 0
    for market in ("US", "JP"):
        tickers = [t for t in args.tickers if QuoteFreshnessGateway.market_of_ticker(t) == market]
        if tickers:
            failed += len(rebuild_market(svc, market, tickers)["failed"])
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

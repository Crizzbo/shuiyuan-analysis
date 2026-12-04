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

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_reporting.analysis_snapshot import build_snapshot, write_snapshot  # noqa: E402
from financial_reporting.market_calibration import build_market_calibration, write_calibration  # noqa: E402


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="生成每日分析快照")
    parser.add_argument("--tickers", nargs="+", required=True, help="股票代码，如 NVDA 8035")
    args = parser.parse_args(argv)

    from financial_reporting.watersource_terminal_service import WatersourceTerminalService

    svc = WatersourceTerminalService()
    failed = 0
    markets = sorted({"JP" if t.strip()[:1].isdigit() else "US" for t in args.tickers})
    for market in markets:
        cal = build_market_calibration(svc, market)
        try:
            cal_path = write_calibration(svc.data_dir, cal)
        except ValueError as exc:
            print(f"[市场校准未生成] {exc}")
            continue
        erp = f"{cal['implied_erp'] * 100:.2f}%" if cal["implied_erp"] is not None else "无"
        print(
            f"[市场校准 {cal['trading_date']}] {market} 状态 {cal['status']} · 官方财报成分股 {cal['constituents']} 家（非官方财报未计入 {cal['excluded_unofficial_filings']} 家） · "
            f"隐含风险溢价 {erp} · 按长期常规回报整体偏贵 {cal['market_premium_over_long_run_pct']}% "
            f"-> {cal_path.relative_to(PROJECT_ROOT).as_posix()}"
        )
    for ticker in args.tickers:
        snap = build_snapshot(svc, ticker)
        try:
            path = write_snapshot(svc.data_dir, snap)
        except ValueError as exc:
            failed += 1
            print(f"[未生成] {ticker}: {exc}")
            continue
        val = snap["valuation"] or {}
        corridor = val.get("valuation_corridor") or {}
        summary = (
            f"现价 {snap['quote']['price']} · 公允价 {corridor.get('base_fair_value', {}).get('value_per_share')} · "
            f"安全边际 {corridor.get('margin_of_safety_pct')}%"
            if snap["status"] == "VALUED"
            else f"估值被拦截：{snap['blocked_reason']['message']}"
        )
        print(f"[{snap['trading_date']}] {snap['ticker']} {summary} -> {path.relative_to(PROJECT_ROOT).as_posix()}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

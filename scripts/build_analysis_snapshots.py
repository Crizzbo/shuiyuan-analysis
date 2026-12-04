# -*- coding: utf-8 -*-
"""生成每日分析快照（收盘采集后运行）。

用法：python scripts/build_analysis_snapshots.py --tickers NVDA 8035
只使用本地已归档的行情与财报，不联网；结果只追加写入 data/snapshots/analysis/。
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


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="生成每日分析快照")
    parser.add_argument("--tickers", nargs="+", required=True, help="股票代码，如 NVDA 8035")
    args = parser.parse_args(argv)

    from financial_reporting.watersource_terminal_service import WatersourceTerminalService

    svc = WatersourceTerminalService()
    failed = 0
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

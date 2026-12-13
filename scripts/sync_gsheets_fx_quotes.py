#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""通过授权 gsheets CLI 读取并本地归档 GOOGLEFINANCE 外汇实时/收盘牌价."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Dict, List

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

FX_LABELS = {
    "USDJPY": ("美元兑日元汇率 (USD/JPY)", "JPY", "¥"),
    "USDTWD": ("美元兑新台币汇率 (USD/TWD)", "TWD", "NT$"),
    "EURUSD": ("欧元兑美元汇率 (EUR/USD)", "USD", "$"),
    "GBPUSD": ("英镑兑美元汇率 (GBP/USD)", "USD", "$"),
    "USDCNY": ("美元兑人民币汇率 (USD/CNY)", "CNY", "¥"),
    "USDCAD": ("美元兑加元汇率 (USD/CAD)", "CAD", "C$"),
    "USDMXN": ("美元兑墨西哥比索汇率 (USD/MXN)", "MXN", "MX$"),
}


def archive_fx_tsv(
    tsv_text: str,
    raw_dir: Path = PROJECT_ROOT / "data" / "google-finance" / "raw",
    observed_at_utc: datetime | None = None,
) -> List[Dict[str, Any]]:
    """解析 gsheets CLI 标准制表符输出并按项目契约落盘本地二级行情源."""
    now_utc = observed_at_utc or datetime.now(timezone.utc)
    ts_prefix = now_utc.strftime("%Y%m%dT%H%M%S_%fZ")
    ts_iso = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    raw_dir.mkdir(parents=True, exist_ok=True)

    archived: List[Dict[str, Any]] = []
    for line in tsv_text.splitlines():
        parts = [p.strip() for p in line.split("\t")]
        if len(parts) < 3:
            continue
        label = parts[2].upper()
        if label not in FX_LABELS:
            continue
        try:
            px = float(parts[1])
        except ValueError:
            continue
        if px <= 0:
            continue

        cname, ccy, sym = FX_LABELS[label]
        payload = {
            "acquired_at": ts_iso,
            "source": "google_sheets_concurrent_collector",
            "session_type": "previous_close_baseline",
            "quotes": {
                label: {
                    "ticker": label,
                    "company_name": cname,
                    "current_price": round(px, 6),
                    "currency": ccy,
                    "timestamp_iso": ts_iso,
                    "timestamp_formatted": f"{ccy}{px:.4f} [{ts_iso} 授权 Google Sheets FX]",
                    "session_type": "previous_close_baseline",
                    "is_valid": True,
                    "staleness_status": "previous_close_baseline",
                    "formatted_price": f"{sym}{px:.4f}",
                }
            },
        }
        out_path = raw_dir / f"{ts_prefix}_{label}_market_quote.json"
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        archived.append({"ticker": label, "price": px, "file": out_path.name})
    return archived


if __name__ == "__main__":
    tsv_data = sys.stdin.read()
    res = archive_fx_tsv(tsv_data)
    print(f"Synced {len(res)} FX pairs:", res)

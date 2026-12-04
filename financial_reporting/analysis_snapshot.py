"""每日分析快照：收盘采集后为每只股票生成一次估值结果并落盘，页面只读快照。

为什么需要：过去页面每次打开都现场重算估值，结果随打开时间、行情刷新和代码改动而变，
无法回看“某天系统给出过什么结论”。快照把一次估值连同它所依据的行情出处、参数版本固定下来。

存放：data/snapshots/analysis/<交易日>/<代码>__<生成时间>.json，只追加、不覆盖；
同一交易日内容未变化时不重复写入。
有效性：快照所依据的交易日与当前最新行情的交易日一致时，页面直接展示快照；否则提示快照已过期。
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo

from financial_core.engines.valuation_params import valuation_params_version

SCHEMA = "analysis_snapshot.v1"
MARKET_TZ = {"US": ZoneInfo("America/New_York"), "JP": ZoneInfo("Asia/Tokyo")}


def snapshot_root(data_dir: Path) -> Path:
    return Path(data_dir) / "snapshots" / "analysis"


def quote_trading_date(quote: Dict[str, Any], market: str) -> Optional[str]:
    """报价所属交易日（按交易所当地日期）。"""
    ts = str(quote.get("timestamp_iso") or "")
    if not ts:
        return None
    try:
        instant = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    return instant.astimezone(MARKET_TZ.get(market, timezone.utc)).date().isoformat()


def _content_hash(snapshot: Dict[str, Any]) -> str:
    body = {k: v for k, v in snapshot.items() if k not in ("generated_at", "content_sha256")}
    return hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def build_snapshot(svc: Any, ticker: str) -> Dict[str, Any]:
    """用唯一估值实现（auto_calculate_company_valuation）为一只股票生成快照内容（不落盘）。"""
    clean = ticker.strip().upper()
    quotes_map, as_of_iso = svc._read_latest_raw_quotes()
    quote = quotes_map.get(clean) or {}
    market = quote.get("market") or ("JP" if clean.isdigit() else "US")
    code, envelope = svc.auto_calculate_company_valuation(clean, quotes_map=quotes_map, as_of_iso=as_of_iso)
    ok = code == 200 and envelope.get("ok")
    error = envelope.get("error") or {}
    snapshot = {
        "schema": SCHEMA,
        "ticker": clean,
        "market": market,
        "trading_date": quote_trading_date(quote, market),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "quote": {k: quote.get(k) for k in ("price", "timestamp_iso", "session_type", "data_status", "source_file")},
        "valuation_params_version": valuation_params_version(),
        "status": "VALUED" if ok else "BLOCKED",
        "valuation": envelope.get("data") if ok else None,
        "blocked_reason": None if ok else {"code": error.get("code"), "message": error.get("message")},
    }
    snapshot["content_sha256"] = _content_hash(snapshot)
    return snapshot


def write_append_only(root: Path, day: str, name: str, payload: Dict[str, Any]) -> Path:
    """按 <root>/<day>/<name>__<生成时间>.json 只追加写入；同日最新一份内容相同则不重复写，返回已有文件。"""
    payload["content_sha256"] = _content_hash(payload)
    day_dir = Path(root) / day
    day_dir.mkdir(parents=True, exist_ok=True)
    existing = sorted(day_dir.glob(f"{name}__*.json"))
    if existing:
        last = json.loads(existing[-1].read_text(encoding="utf-8"))
        if last.get("content_sha256") == payload["content_sha256"]:
            return existing[-1]
    stamp = datetime.fromisoformat(payload["generated_at"]).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    path = day_dir / f"{name}__{stamp}.json"
    if path.exists():
        raise FileExistsError(f"文件已存在，拒绝覆盖：{path.name}")
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def write_snapshot(data_dir: Path, snapshot: Dict[str, Any]) -> Path:
    """只追加写入；同一交易日最新快照内容相同则不重复写，返回已有文件。"""
    if not snapshot.get("trading_date"):
        raise ValueError(f"{snapshot['ticker']} 缺少有效行情交易日，不生成快照")
    return write_append_only(snapshot_root(data_dir), snapshot["trading_date"], snapshot["ticker"], snapshot)


def read_latest_snapshot(data_dir: Path, ticker: str) -> Optional[Dict[str, Any]]:
    """读取该股票最近一个交易日的最新快照；没有则返回 None。"""
    root = snapshot_root(data_dir)
    if not root.is_dir():
        return None
    files = sorted(root.glob(f"*/{ticker.strip().upper()}__*.json"), key=lambda p: (p.parent.name, p.name))
    if not files:
        return None
    snapshot = json.loads(files[-1].read_text(encoding="utf-8"))
    snapshot["snapshot_file"] = files[-1].relative_to(Path(data_dir).parent).as_posix()
    return snapshot


def snapshot_for_display(data_dir: Path, ticker: str, current_quote: Dict[str, Any], market: str) -> Optional[Dict[str, Any]]:
    """页面用：最新快照，并标注它是否对应当前最新行情的交易日。"""
    snapshot = read_latest_snapshot(data_dir, ticker)
    if snapshot is None:
        return None
    current_day = quote_trading_date(current_quote, market)
    snapshot["is_current"] = bool(current_day) and snapshot.get("trading_date") == current_day
    return snapshot

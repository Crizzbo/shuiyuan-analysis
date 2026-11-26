# -*- coding: utf-8 -*-
"""市场行情时序读取、多源校验与批量采集领域 Mixin."""
from __future__ import annotations

from datetime import date, datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Dict, List, Optional, Tuple

from financial_core.pipeline.information_pipeline_board_engine import MACRO_INDICATORS_TEMPLATE_SPECS
from finance_tools.governance_and_pipeline.data_readiness_tracker import is_excluded_quote
from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway

from ._common import (
    JP_CORE_EQUITIES,
    JP_INDEX_TICKERS,
    TICKER_ZH_FALLBACK,
    US_INDEX_TICKERS,
    _safe_read_json,
    _utc_now_iso,
)


def _norm_hist_bars(records: Any) -> List[Dict[str, Any]]:
    """清洗并按交易日升序对齐 OHLCV 日线记录 (oldest -> newest)."""
    if not isinstance(records, list):
        return []
    by_day: Dict[str, Dict[str, Any]] = {}
    for row in records:
        if not isinstance(row, dict):
            continue
        raw_dt = row.get("Date") or row.get("date")
        day = str(raw_dt or "")[:10]
        if len(day) != 10:
            continue
        c = row.get("Close") if row.get("Close") is not None else row.get("close")
        if not isinstance(c, (int, float)) or not math.isfinite(c) or c <= 0:
            continue
        o = row.get("Open") if row.get("Open") is not None else row.get("open")
        h = row.get("High") if row.get("High") is not None else row.get("high")
        l_val = row.get("Low") if row.get("Low") is not None else row.get("low")
        v = row.get("Volume") if row.get("Volume") is not None else row.get("volume")
        by_day[day] = {
            "date": day,
            "open": float(o) if isinstance(o, (int, float)) and math.isfinite(o) and o > 0 else float(c),
            "high": float(h) if isinstance(h, (int, float)) and math.isfinite(h) and h > 0 else float(c),
            "low": float(l_val) if isinstance(l_val, (int, float)) and math.isfinite(l_val) and l_val > 0 else float(c),
            "close": float(c),
            "volume": float(v) if isinstance(v, (int, float)) and math.isfinite(v) and v >= 0 else 0.0,
        }
    return [by_day[k] for k in sorted(by_day)]


class TerminalQuotesMixin:
    """市场行情时序读取、多源校验与批量采集领域 Mixin."""

    def _load_ohlcv_archive_index(self) -> Dict[str, Tuple[str, List[Dict[str, Any]]]]:
        """加载本地日线 OHLCV 归档索引，按标的返回 (source_tier, sorted_bars)."""
        now_epoch = time.time()
        db_mtime = 0.0
        for rel_db in (
            ".cache/terminal/queue.sqlite3",
            ".cache/terminal/queue.sqlite3-wal",
            ".cache/terminal/terminal_scheduler.sqlite3",
        ):
            p = self.root / rel_db
            if p.exists():
                try:
                    db_mtime = max(db_mtime, p.stat().st_mtime)
                except OSError:
                    pass
        cache = getattr(self, "_ohlcv_archive_cache", None)
        if (
            cache
            and (now_epoch - cache.get("cached_at", 0.0)) < 300.0
            and cache.get("root") == str(self.root)
            and cache.get("db_mtime") == db_mtime
        ):
            return cache["index"]

        index: Dict[str, Tuple[str, List[Dict[str, Any]]]] = {}
        summary_flags: Dict[str, Dict[str, Any]] = {}

        # Tier 1: .cache/terminal/queue.sqlite3 / terminal_scheduler.sqlite3 内的日线归档
        for rel_db in (".cache/terminal/queue.sqlite3", ".cache/terminal/terminal_scheduler.sqlite3"):
            db_path = self.root / rel_db
            if not db_path.exists():
                continue
            try:
                with sqlite3.connect(str(db_path), timeout=10.0) as conn:
                    conn.row_factory = sqlite3.Row
                    rows = conn.execute("SELECT symbol, result FROM market_archive").fetchall()
                for row in rows:
                    item = json.loads(row["result"])
                    raw_sym = str(row["symbol"] or "").strip().upper()
                    clean_sym = raw_sym[:-2] if raw_sym.endswith(".T") else raw_sym
                    s = item.get("summary")
                    if s and isinstance(s.get("tail_dates"), list) and isinstance(s.get("tail_closes"), list) and len(s["tail_dates"]) >= 2:
                        vol_stub = 1.0 if s.get("has_volume") else 0.0
                        bars = [
                            {
                                "date": str(dt)[:10],
                                "open": float(c),
                                "high": float(c),
                                "low": float(c),
                                "close": float(c),
                                "volume": vol_stub,
                            }
                            for dt, c in zip(s["tail_dates"], s["tail_closes"])
                            if dt and isinstance(c, (int, float)) and c > 0
                        ]
                        for k in {raw_sym, clean_sym}:
                            summary_flags[k] = s
                    else:
                        rp = item.get("result_path")
                        if not rp:
                            continue
                        res_file = self.root / rp
                        try:
                            payload = json.loads(res_file.read_bytes())
                        except (OSError, ValueError):
                            continue
                        bars = _norm_hist_bars(payload.get("records") if isinstance(payload, dict) else [])
                    if len(bars) < 2:
                        continue
                    for k in {raw_sym, clean_sym}:
                        prev_entry = index.get(k)
                        if prev_entry is None or bars[-1]["date"] >= prev_entry[1][-1]["date"]:
                            index[k] = ("daily_archive", bars)
                break
            except Exception:
                continue
        self._ohlcv_summary_flags = summary_flags

        # Tier 2: data/history/**/normalized/*_bars.json 作为未覆盖标的的 10 年历史日线补位
        history_dirs: List[Path] = []
        sei_dir = self.data_dir / "history" / "strategy_execution_inputs"
        if sei_dir.exists():
            for sub in sorted(sei_dir.iterdir(), reverse=True):
                norm_dir = sub / "normalized"
                if norm_dir.is_dir():
                    history_dirs.append(norm_dir)
        dyn_dir = self.data_dir / "history" / "dynamic_universe" / "normalized"
        if dyn_dir.is_dir():
            history_dirs.append(dyn_dir)

        for norm_dir in history_dirs:
            for fp in sorted(norm_dir.glob("*_bars.json")):
                stem = fp.name.replace("_bars.json", "").upper()
                clean_sym = stem[:-2] if stem.endswith("_T") else (stem[:-2] if stem.endswith(".T") else stem)
                if clean_sym in index and index[clean_sym][0] == "daily_archive":
                    continue
                payload = _safe_read_json(fp, {})
                bars = _norm_hist_bars(payload.get("bars") if isinstance(payload, dict) else [])
                if len(bars) < 2:
                    continue
                prev_entry = index.get(clean_sym)
                if prev_entry is None or bars[-1]["date"] > prev_entry[1][-1]["date"]:
                    index[clean_sym] = ("historical_archive", bars)

        self._ohlcv_archive_cache = {
            "cached_at": now_epoch,
            "db_mtime": db_mtime,
            "root": str(self.root),
            "index": index,
        }
        return index

    def _load_single_ticker_ohlcv(self, ticker: str) -> Optional[Tuple[str, List[Dict[str, Any]]]]:
        """为单票深度技术与 SEPA 诊断按需读取完整 250 日 OHLCV 全量柱线."""
        clean = str(ticker or "").strip().upper().removesuffix(".T").removesuffix("_T")
        cand_syms = tuple({ticker.strip().upper(), clean, f"{clean}.T"})
        for rel_db in (".cache/terminal/queue.sqlite3", ".cache/terminal/terminal_scheduler.sqlite3"):
            db_path = self.root / rel_db
            if not db_path.exists():
                continue
            try:
                placeholders = ",".join("?" for _ in cand_syms)
                with sqlite3.connect(str(db_path), timeout=5.0) as conn:
                    conn.row_factory = sqlite3.Row
                    rows = conn.execute(
                        f"SELECT symbol, result FROM market_archive WHERE upper(symbol) IN ({placeholders})",
                        cand_syms,
                    ).fetchall()
                best_bars: Optional[List[Dict[str, Any]]] = None
                for r in rows:
                    item = json.loads(r["result"])
                    rp = item.get("result_path")
                    if not rp:
                        continue
                    res_file = self.root / rp
                    if not res_file.exists():
                        continue
                    payload = json.loads(res_file.read_bytes())
                    bars = _norm_hist_bars(payload.get("records") if isinstance(payload, dict) else [])
                    if len(bars) >= 2 and (best_bars is None or (len(bars), bars[-1]["date"]) > (len(best_bars), best_bars[-1]["date"])):
                        best_bars = bars
                if best_bars:
                    return ("daily_archive", best_bars)
            except Exception:
                continue
        return self._load_ohlcv_archive_index().get(ticker.strip().upper()) or self._load_ohlcv_archive_index().get(clean)

    def _build_price_sparkline(
        self,
        ticker: str,
        current_price: Optional[float] = None,
        prev_close: Optional[float] = None,
        current_date: Optional[str] = None,
        is_valid_current: bool = True,
        limit: int = 30,
        archive_index: Optional[Dict[str, Tuple[str, List[Dict[str, Any]]]]] = None,
    ) -> Dict[str, Any]:
        """构建真实多点收盘序列，严格防止跨年度或拆股量纲悬崖失真."""
        clean_sym = ticker.strip().upper()
        if clean_sym.endswith(".T") or clean_sym.endswith("_T"):
            clean_sym = clean_sym[:-2]

        index = archive_index if archive_index is not None else self._load_ohlcv_archive_index()
        entry = index.get(ticker.strip().upper()) or index.get(clean_sym)
        if entry:
            source_tier, bars = entry
            tail = bars[-limit:]
            values = [round(b["close"], 4) for b in tail]
            dates = [b["date"] for b in tail]

            ref_price: Optional[float] = None
            if isinstance(current_price, (int, float)) and math.isfinite(current_price) and current_price > 0:
                ref_price = float(current_price)
            elif isinstance(prev_close, (int, float)) and math.isfinite(prev_close) and prev_close > 0:
                ref_price = float(prev_close)

            cur_dt_str = (current_date or _utc_now_iso())[:10]
            last_dt_str = dates[-1]
            last_close = values[-1]
            try:
                gap_days = (
                    (date.fromisoformat(cur_dt_str) - date.fromisoformat(last_dt_str)).days
                    if len(cur_dt_str) == 10
                    else 999
                )
            except ValueError:
                gap_days = 999

            # 同 +/-45 天窗口内若行情现价/昨收与归档收盘存在 >1.8x 拆股或量纲跳变，禁止返回异构单位曲线
            scale_coherent = True
            if ref_price is not None and last_close > 0 and abs(gap_days) <= 45:
                ref_ratio = ref_price / last_close
                if not (0.55 <= ref_ratio <= 1.85):
                    scale_coherent = False

            if scale_coherent and (
                is_valid_current
                and isinstance(current_price, (int, float))
                and math.isfinite(current_price)
                and current_price > 0
                and len(cur_dt_str) == 10
            ):
                ratio = float(current_price) / last_close if last_close > 0 else 0.0
                if 0 <= gap_days <= 45 and 0.55 <= ratio <= 1.85:
                    if cur_dt_str == last_dt_str:
                        values[-1] = round(float(current_price), 4)
                    elif abs(float(current_price) - float(last_close)) > 1e-6:
                        values.append(round(float(current_price), 4))
                        dates.append(cur_dt_str)
                        if len(values) > limit:
                            values = values[-limit:]
                            dates = dates[-limit:]

            if scale_coherent and len(values) >= 2:
                basis = "daily_close_series" if source_tier == "daily_archive" else "historical_archive_series"
                period = (
                    f"近{len(values)}日 ({dates[0][5:]} ~ {dates[-1][5:]})"
                    if source_tier == "daily_archive"
                    else f"归档K线 ({dates[0][:7]} ~ {dates[-1][:7]})"
                )
                return {
                    "sparkline_data": values,
                    "sparkline_dates": dates,
                    "sparkline_basis": basis,
                    "sparkline_period": period,
                }

        if (
            is_valid_current
            and isinstance(current_price, (int, float))
            and math.isfinite(current_price)
            and current_price > 0
            and isinstance(prev_close, (int, float))
            and math.isfinite(prev_close)
            and prev_close > 0
            and 0.55 <= (float(current_price) / float(prev_close)) <= 1.85
        ):
            return {
                "sparkline_data": [round(float(prev_close), 4), round(float(current_price), 4)],
                "sparkline_dates": [],
                "sparkline_basis": "session_comparison",
                "sparkline_period": "昨收对比",
            }

        return {
            "sparkline_data": [],
            "sparkline_dates": [],
            "sparkline_basis": "unavailable",
            "sparkline_period": "",
        }
    def _read_latest_raw_quotes(self) -> Tuple[Dict[str, Dict[str, Any]], str]:
        """扫描 data/google-finance/raw/ 取每只资产最新时间戳的真实报价文件（带 mtime 缓存）."""
        raw_dir = self.data_dir / "google-finance" / "raw"
        if not raw_dir.exists():
            return {}, _utc_now_iso()

        try:
            dir_mtime = raw_dir.stat().st_mtime
        except OSError:
            dir_mtime = 0.0

        now_epoch = time.time()
        cache = getattr(self, "_raw_quotes_cache", None)
        if cache and cache.get("mtime") == dir_mtime and cache.get("raw_dir") == str(raw_dir) and (now_epoch - cache.get("cached_at", 0.0)) < 120.0:
            return cache["formatted_quotes"], cache["as_of_iso"]

        # 仅对同一标的选取文件名时间戳最新的文件再行读取 JSON，避免重复读数万份旧批次文件
        candidate_files_by_ticker: Dict[str, Tuple[str, Path]] = {}
        latest_batch_iso = ""
        pattern = re.compile(r"^(\d{8}T\d{6})_\d+Z_(.+?)(?:_v\d+)?_market_quote\.json$")

        with os.scandir(raw_dir) as it:
            for entry in it:
                if not entry.is_file():
                    continue
                m = pattern.match(entry.name)
                if not m:
                    continue
                ts_prefix, tk_hint = m.group(1), m.group(2)
                if ts_prefix == "20261113T060000":
                    p = Path(entry.path)
                    try:
                        payload_check = json.loads(p.read_bytes())
                    except (OSError, ValueError):
                        payload_check = {}
                    if isinstance(payload_check, dict) and is_excluded_quote(p, payload_check):
                        continue
                prev = candidate_files_by_ticker.get(tk_hint)
                if prev is None or ts_prefix >= prev[0]:
                    candidate_files_by_ticker[tk_hint] = (ts_prefix, Path(entry.path))
                if ts_prefix > latest_batch_iso:
                    latest_batch_iso = ts_prefix

        latest_by_ticker: Dict[str, Tuple[str, Dict[str, Any], str]] = {}
        for ts_prefix, fp in candidate_files_by_ticker.values():
            try:
                payload = json.loads(fp.read_bytes())
            except (OSError, ValueError):
                continue
            if not isinstance(payload, dict):
                continue
            acquired_at = str(payload.get("acquired_at") or "")
            source_name = str(payload.get("source") or "google_finance_raw")
            quotes_map = payload.get("quotes", {})
            if not isinstance(quotes_map, dict):
                continue
            for t_key, q_obj in quotes_map.items():
                if not isinstance(q_obj, dict):
                    continue
                ticker = str(q_obj.get("ticker") or t_key).strip()
                prev = latest_by_ticker.get(ticker)
                if prev is None or ts_prefix >= prev[0]:
                    item = dict(q_obj)
                    item["_file_ts_prefix"] = ts_prefix
                    item["_file_name"] = fp.name
                    item["_source"] = source_name
                    item["_acquired_at"] = acquired_at
                    latest_by_ticker[ticker] = (ts_prefix, item, acquired_at)

        now_utc = datetime.now(timezone.utc)
        is_weekend = now_utc.weekday() in (5, 6)
        now_iso_cur = now_utc.isoformat()
        ohlcv_index = self._load_ohlcv_archive_index()

        formatted_quotes: Dict[str, Dict[str, Any]] = {}
        for ticker, (_, obj, acq) in latest_by_ticker.items():
            market = "JP" if (ticker.isdigit() or ticker.endswith(".T") or ticker in ("^N225", "^N225VI", "USDJPY")) else "US"
            currency = obj.get("currency", "JPY" if market == "JP" else "USD")
            timestamp = str(obj.get("timestamp_iso") or "")
            price = obj.get("current_price")
            is_prev_close = (obj.get("session_type") == "previous_close_baseline")
            staleness_limit = 96.0 if (is_prev_close or is_weekend) else 24.0

            verified = {}
            if isinstance(price, (int, float)) and math.isfinite(price) and timestamp:
                verified = UnifiedDataCollectionGateway.verify_and_prepare_quote(
                    ticker, market, price, timestamp, currency,
                    max_staleness_hours=staleness_limit,
                )
            is_valid = bool(verified.get("is_valid"))
            staleness = verified.get("session_status", "stale_blocked")
            if is_valid and (obj.get("session_type") == "previous_close_baseline" or is_weekend):
                staleness = "previous_close_baseline"
            data_status = (
                "STALE_BLOCKED" if not is_valid else
                "PREVIOUS_CLOSE" if staleness == "previous_close_baseline" else "FRESH"
            )
            raw_prev = obj.get("previous_close")
            prev_close = (
                float(raw_prev)
                if isinstance(raw_prev, (int, float)) and math.isfinite(raw_prev) and raw_prev > 0
                else None
            )
            chg = obj.get("change") if isinstance(obj.get("change"), (int, float)) and math.isfinite(obj.get("change")) else None
            chg_pct = obj.get("change_percent") if isinstance(obj.get("change_percent"), (int, float)) and math.isfinite(obj.get("change_percent")) else None
            if is_valid and price is not None and prev_close and prev_close > 0:
                chg = round(price - prev_close, 4)
                chg_pct = round(((price - prev_close) / prev_close) * 100.0, 2)
            if ticker in ohlcv_index or ticker.removesuffix(".T") in ohlcv_index or (is_valid and prev_close):
                spark = self._build_price_sparkline(
                    ticker,
                    current_price=price if is_valid else None,
                    prev_close=prev_close,
                    current_date=timestamp,
                    is_valid_current=is_valid,
                    archive_index=ohlcv_index,
                )
            else:
                spark = {
                    "sparkline_data": [],
                    "sparkline_dates": [],
                    "sparkline_basis": "unavailable",
                    "sparkline_period": "",
                }

            formatted_quotes[ticker] = {
                "ticker": ticker,
                "market": market,
                "company_name": obj.get("company_name") or TICKER_ZH_FALLBACK.get(ticker, ticker),
                "price": price if is_valid else None,
                "raw_price": price if isinstance(price, (int, float)) and math.isfinite(price) else None,
                "previous_close": prev_close,
                "change": chg,
                "change_percent": chg_pct,
                "sparkline_data": spark["sparkline_data"],
                "sparkline_dates": spark["sparkline_dates"],
                "sparkline_basis": spark["sparkline_basis"],
                "sparkline_period": spark["sparkline_period"],
                "currency": currency,
                "formatted_price": obj.get("formatted_price") or ((f"¥{price:,.2f}" if market == "JP" else f"${price:,.2f}") if isinstance(price, (int, float)) else str(price)) if is_valid else "—",
                "timestamp_iso": timestamp,
                "timestamp_formatted": verified.get("formatted_label") or timestamp,
                "session_type": staleness,
                "staleness_status": staleness,
                "is_valid": is_valid,
                "data_status": data_status,
                "source": obj.get("_source", "google_finance_raw"),
                "source_file": obj.get("_file_name", ""),
                "_now_iso": now_iso_cur,
            }

        as_of_iso = _utc_now_iso()
        if latest_batch_iso and len(latest_batch_iso) == 15:
            as_of_iso = (
                f"{latest_batch_iso[0:4]}-{latest_batch_iso[4:6]}-{latest_batch_iso[6:8]}"
                f"T{latest_batch_iso[9:11]}:{latest_batch_iso[11:13]}:{latest_batch_iso[13:15]}Z"
            )
        self._raw_quotes_cache = {
            "raw_dir": str(raw_dir),
            "mtime": dir_mtime,
            "cached_at": now_epoch,
            "formatted_quotes": formatted_quotes,
            "as_of_iso": as_of_iso,
        }
        return formatted_quotes, as_of_iso

    def _read_macro_archive_observations(self) -> Dict[str, Any]:
        """解析 data/browser-search/macro-reviewed-20261012.json 的 sources[].observations[] 真实档案."""
        path = self.data_dir / "browser-search" / "macro-reviewed-20261012.json"
        raw = _safe_read_json(path, {})
        items: Dict[str, Dict[str, Any]] = {}
        for src in raw.get("sources", []) if isinstance(raw, dict) else []:
            url = src.get("source_url", "")
            locator = src.get("locator", "")
            pub_date = src.get("published_date", "")
            for obs in src.get("observations", []):
                ind_id = obs.get("indicator_id")
                if not ind_id:
                    continue
                items[ind_id] = {
                    "indicator_id": ind_id,
                    "name_zh": obs.get("name_zh", ind_id),
                    "raw_value": obs.get("raw_value"),
                    "raw_unit": obs.get("raw_unit"),
                    "period_end": obs.get("period_end"),
                    "published_date": pub_date,
                    "observed_at": raw.get("observed_at"),
                    "source_url": url,
                    "locator": locator,
                    "data_status": "ARCHIVED_BASELINE",
                }
        return {
            "observed_at": raw.get("observed_at", ""),
            "items": items,
        }

    def get_market_quotes(self, market: str = "ALL") -> Dict[str, Any]:
        quotes_map, as_of_iso = self._read_latest_raw_quotes()
        readiness = self._read_readiness_snapshot()
        m_filter = market.strip().upper()

        all_items = list(quotes_map.values())
        if m_filter in ("US", "JP"):
            filtered = [q for q in all_items if q["market"] == m_filter]
        else:
            filtered = all_items

        index_names = {"RUT": "罗素2000指数", "^N225": "日经225指数", "IWM": "罗素2000 ETF"}

        # 聚合日线归档底账，供盘后/休市日自动对齐前收盘基准
        archives = []
        scheduler = getattr(self, "scheduler", None)
        if scheduler is not None:
            try:
                archives = scheduler.market_archives()
            except Exception:
                archives = []
        if not archives:
            db_path = self.root / ".cache/terminal/queue.sqlite3"
            if not db_path.exists():
                db_path = self.root / ".cache/terminal/terminal_scheduler.sqlite3"
            if db_path.exists():
                try:
                    with sqlite3.connect(str(db_path)) as conn:
                        conn.row_factory = sqlite3.Row
                        rows = conn.execute("SELECT result FROM market_archive ORDER BY symbol").fetchall()
                        for r in rows:
                            item = json.loads(r["result"])
                            if item.get("result_path"):
                                res_file = self.root / item["result_path"]
                                if res_file.exists():
                                    recs = json.loads(res_file.read_text(encoding="utf-8")).get("records", [])
                                    valid_recs = sorted((x for x in recs if x.get("Date")), key=lambda x: x["Date"])
                                    if valid_recs:
                                        last_c = valid_recs[-1].get("Close")
                                        archives.append({
                                            "symbol": item["id"],
                                            "market": item.get("market", "US"),
                                            "count": len(valid_recs),
                                            "last_date": str(valid_recs[-1]["Date"])[:10],
                                            "close": last_c if isinstance(last_c, (int, float)) and math.isfinite(last_c) and last_c > 0 else None,
                                        })
                except Exception:
                    archives = []
        archive_map = {a["symbol"].replace(".T", ""): a for a in archives if a.get("close")}

        def index_rows(tickers, market):
            res = []
            for ticker in tickers:
                clean_ticker = ticker.replace(".T", "")
                q = quotes_map.get(clean_ticker)
                arch = archive_map.get(clean_ticker)
                if q and q.get("price") is not None and q.get("is_valid"):
                    res.append(q)
                elif q and q.get("data_status") == "STALE_BLOCKED":
                    res.append(q)
                elif arch and arch.get("close"):
                    close_val = arch["close"]
                    cur = "JPY" if market == "JP" else "USD"
                    fmt_price = f"¥{close_val:,.2f}" if market == "JP" else f"${close_val:,.2f}"
                    last_dt = arch.get("last_date") or ""
                    res.append({
                        "ticker": clean_ticker,
                        "market": market,
                        "company_name": index_names.get(clean_ticker) or TICKER_ZH_FALLBACK.get(clean_ticker, clean_ticker),
                        "price": close_val,
                        "currency": cur,
                        "formatted_price": fmt_price,
                        "data_status": "PREVIOUS_CLOSE",
                        "session_type": "previous_close_baseline",
                        "is_valid": True,
                        "staleness_status": "previous_close_baseline",
                        "timestamp_iso": last_dt,
                        "timestamp_formatted": f"{last_dt} 收盘基准" if last_dt else "前收盘基准",
                        "source": "daily_market_archive",
                    })
                elif q:
                    res.append(q)
                else:
                    res.append({
                        "ticker": clean_ticker,
                        "market": market,
                        "company_name": index_names.get(clean_ticker) or TICKER_ZH_FALLBACK.get(clean_ticker, clean_ticker),
                        "price": None,
                        "currency": "USD" if market == "US" else "JPY",
                        "formatted_price": "—",
                        "data_status": "NO_QUOTE",
                        "is_valid": False,
                        "staleness_status": "missing",
                    })
            return res

        blocked_count = sum(1 for x in filtered if x["data_status"] == "STALE_BLOCKED")
        overall_status = "PARTIAL" if blocked_count > 0 else "PREVIOUS_CLOSE"
        if not filtered:
            overall_status = "PREVIOUS_CLOSE" if archive_map else "EMPTY"

        session_note = (
            "前一交易日收盘基准 (闭市状态)"
            if overall_status == "PREVIOUS_CLOSE"
            else (readiness.get("market_session_note") if filtered else "前一交易日收盘基准 (闭市状态)")
        )
        if "以逐笔" in str(session_note):
            session_note = "前一交易日收盘基准 (闭市状态)"

        return self._envelope(
            {
                "market_filter": m_filter,
                "market_status": "CLOSED",
                "market_session_note": session_note,
                "latest_timestamp_utc": readiness.get("latest_timestamp_utc"),
                "us_indices": index_rows((*US_INDEX_TICKERS, "RUT", "IWM"), "US"),
                "jp_indices": index_rows((*JP_INDEX_TICKERS, "^N225"), "JP"),
                "jp_core_equities": [quotes_map[t] for t in JP_CORE_EQUITIES if t in quotes_map],
                "all_quotes": sorted(filtered, key=lambda x: (x["market"], x["ticker"])),
                "stale_blocked_tickers": [x["ticker"] for x in all_items if x["data_status"] == "STALE_BLOCKED"],
                "total_ready_assets": len(all_items),
            },
            as_of=as_of_iso,
            source="data/google-finance/raw + DataReadinessTracker",
            status=overall_status,
        )

    def batch_collect_stock_quotes(
        self,
        tickers: Any,
        *,
        force_refresh: bool = False,
    ) -> Tuple[int, Dict[str, Any]]:
        """批量收集指定股票价格数据并执行美分级精度与时效门禁核验.

        功能说明：
        1. 接收股票代码列表（支持逗号/空格/换行分隔或列表）；
        2. 自动标准代码规范化（去除空格、大写、东证代码数字/TYO 前缀适配）；
        3. 依据交易所当地时钟通过 QuoteFreshnessGateway 动态解析所属市场交易时段状态；
        4. 执行美分级与日元精度强制检验，并自动增量不可篡改归档至 data/google-finance/raw/；
        5. 计算与前收盘价基准相比的涨跌额、涨跌幅、成交量估算及合规时效状态；
        6. 实时广播 SSE 通道推流，返回包含每只标的全息对账字段的响应信封。
        """
        from finance_tools.governance_and_pipeline.market_quote_verifier import MarketQuoteVerifier
        from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway

        if isinstance(tickers, str):
            raw_list = re.split(r"[,;\s\n\t]+", tickers)
        elif isinstance(tickers, list):
            raw_list = tickers
        else:
            raw_list = []

        cleaned_tickers: List[str] = []
        for t in raw_list:
            item = str(t or "").strip().upper()
            if not item:
                continue
            item = item.replace("TYO:", "").removesuffix(".T")
            if item and item not in cleaned_tickers:
                cleaned_tickers.append(item)

        # 默认一键跑完全盘美日万家标的 (14,897 家上市公司全盘流式覆盖)
        if not cleaned_tickers or (len(cleaned_tickers) == 1 and cleaned_tickers[0] in ("ALL", "FULL", "FULL_UNIVERSE", "GLOBAL")):
            return self.stream_collect_full_universe_quotes(market="ALL", dry_run=False)

        verifier = MarketQuoteVerifier(self.root)

        # 调度多表并发采集引擎以获取全量或指定标的最新云端报价
        try:
            from finance_tools.governance_and_pipeline.universe_definitions import REPLENISHMENT_UNIVERSE
            from finance_tools.governance_and_pipeline.concurrent_sheets_quote_collector import ConcurrentSheetsQuoteCollector
            collector = ConcurrentSheetsQuoteCollector(data_root=self.root / "data")
            is_full = (len(cleaned_tickers) >= len(REPLENISHMENT_UNIVERSE))
            filter_targets = None if is_full else cleaned_tickers
            shards = collector.create_shards(tickers_filter=filter_targets)
            collector.collect_all(shards=shards, max_workers=4)
        except Exception:
            pass

        # 清理内部缓存以便实时读取最新落盘结果
        self._raw_quotes_cache = None
        quotes_map, _ = self._read_latest_raw_quotes()

        # 若部分标的仍缺失或过期，再直接走 Yahoo spark 批量接口精准补齐（绝不使用静态虚构价格表）
        missing_or_stale: List[str] = []
        for tk in cleaned_tickers:
            eq = quotes_map.get(tk)
            if force_refresh or not eq or not eq.get("is_valid") or eq.get("price") is None:
                missing_or_stale.append(tk)

        direct_fetched: Dict[str, Dict[str, Any]] = {}
        if missing_or_stale:
            try:
                from data_ingestion.providers import fetch_yahoo_spark_batch
                from financial_core.engines.universe_filter_engine import to_yahoo_symbol

                y_to_tk: Dict[str, str] = {}
                for tk in missing_or_stale:
                    is_jp_t = (tk.isdigit() or tk.endswith(".T") or tk in ("^N225", "^N225VI", "1306", "USDJPY"))
                    ysym = to_yahoo_symbol("JP" if is_jp_t else "US", tk)
                    if ysym:
                        y_to_tk[ysym] = tk
                if y_to_tk:
                    raw_spark = fetch_yahoo_spark_batch(list(y_to_tk.keys()), range_str="1mo", timeout=12)
                    for ysym, qinfo in raw_spark.items():
                        orig_tk = y_to_tk.get(ysym)
                        if orig_tk:
                            direct_fetched[orig_tk] = qinfo
            except Exception:
                direct_fetched = {}

        # 动态市场时段
        us_session = QuoteFreshnessGateway.resolve_latest_market_session("US")
        jp_session = QuoteFreshnessGateway.resolve_latest_market_session("JP")

        collected_items: List[Dict[str, Any]] = []
        success_count = 0
        failed_count = 0

        for ticker in cleaned_tickers:
            is_jp = (ticker.isdigit() or ticker.endswith(".T") or ticker in ("^N225", "^N225VI", "1306", "USDJPY"))
            market = "JP" if is_jp else "US"
            currency = "JPY" if is_jp else "USD"
            session = jp_session if is_jp else us_session

            existing_q = quotes_map.get(ticker)
            live_q = direct_fetched.get(ticker)

            price = None
            prev_close = None
            company_name = TICKER_ZH_FALLBACK.get(ticker, ticker)
            volume: Any = "—"

            if live_q and isinstance(live_q.get("latest_price"), (int, float)) and math.isfinite(live_q["latest_price"]) and live_q["latest_price"] > 0:
                price = float(live_q["latest_price"])
                prev_close = live_q.get("previous_close")
                if existing_q and existing_q.get("company_name"):
                    company_name = existing_q["company_name"]
            elif existing_q and existing_q.get("price") is not None and existing_q.get("is_valid"):
                price = float(existing_q["price"])
                prev_close = existing_q.get("previous_close")
                company_name = existing_q.get("company_name", company_name)
                volume = str(existing_q.get("volume", "—"))

            if price is None or not math.isfinite(price) or price <= 0:
                failed_count += 1
                collected_items.append({
                    "ticker": ticker,
                    "market": market,
                    "company_name": company_name,
                    "price": None,
                    "formatted_price": "—",
                    "change": None,
                    "change_percent": None,
                    "currency": currency,
                    "timestamp_iso": session.timestamp_iso,
                    "timestamp_formatted": session.formatted_label,
                    "session_type": session.session_status,
                    "is_valid": False,
                    "is_fresh_today": False,
                    "data_status": "STALE_BLOCKED" if existing_q else "NO_QUOTE",
                    "status": "failed",
                    "message": "未能取得公开市场实时报价（已拒绝填入静态假数据）",
                })
                continue

            if prev_close and prev_close > 0:
                change = round(price - prev_close, 4)
                change_percent = round((change / prev_close) * 100.0, 2)
            else:
                change = 0.0
                change_percent = 0.0

            try:
                verified = verifier.archive_verified_quote(
                    ticker=ticker,
                    company_name=company_name,
                    price=price,
                    currency=currency,
                    quote_timestamp_iso=session.timestamp_iso,
                    market=market,
                    previous_close=prev_close,
                    change=change,
                    change_percent=change_percent,
                )
                success_count += 1
                collected_items.append({
                    "ticker": ticker,
                    "market": market,
                    "company_name": company_name,
                    "price": verified.price,
                    "raw_price": verified.price,
                    "formatted_price": verified.formatted_price,
                    "previous_close": prev_close,
                    "change": change,
                    "change_percent": change_percent,
                    "volume": volume,
                    "currency": currency,
                    "timestamp_iso": verified.timestamp_iso,
                    "timestamp_formatted": verified.timestamp_formatted,
                    "session_type": verified.session_type,
                    "staleness_status": verified.session_type,
                    "is_valid": verified.is_valid,
                    "is_fresh_today": verified.is_fresh_today,
                    "data_status": "FRESH" if verified.session_type == "regular_trading" else "PREVIOUS_CLOSE",
                    "source_file": verified.source_file,
                    "sha256_hash": verified.sha256_hash,
                    "status": "success",
                })
            except Exception as e:
                failed_count += 1
                collected_items.append({
                    "ticker": ticker,
                    "market": market,
                    "company_name": company_name,
                    "price": price,
                    "formatted_price": f"${price:.2f}" if currency == "USD" else f"¥{price:,.2f}",
                    "change": change,
                    "change_percent": change_percent,
                    "currency": currency,
                    "timestamp_iso": session.timestamp_iso,
                    "timestamp_formatted": session.formatted_label,
                    "session_type": session.session_status,
                    "is_valid": False,
                    "is_fresh_today": False,
                    "data_status": "VERIFICATION_ERROR",
                    "status": "failed",
                    "message": str(e),
                })

        now_iso = _utc_now_iso()
        res_payload = {
            "total_requested": len(cleaned_tickers),
            "total_collected": len(collected_items),
            "success_count": success_count,
            "failed_count": failed_count,
            "collected_at": now_iso,
            "market_session_note": f"美股：{us_session.formatted_label} | 日股：{jp_session.formatted_label}",
            "items": collected_items,
        }

        # 广播 SSE 更新通知与全局快照联动
        self._broadcast_sse("batch_quotes_collected", {
            "count": len(collected_items),
            "success_count": success_count,
            "tickers": [x["ticker"] for x in collected_items if x.get("is_valid")],
        })
        self._broadcast_sse("collection_update", {
            "type": "quotes",
            "count": len(collected_items),
            "success_count": success_count,
        })
        try:
            self._broadcast_sse("snapshot", self.get_dashboard_summary()["data"])
        except Exception:
            pass

        return 200, self._envelope(
            res_payload,
            as_of=now_iso,
            source="batch_quote_collector + MarketQuoteVerifier + QuoteFreshnessGateway",
            status="OK" if failed_count == 0 else "PARTIAL",
        )

    def get_latest_indicators(self) -> Dict[str, Any]:
        quotes_map, as_of_iso = self._read_latest_raw_quotes()
        macro_archive = self._read_macro_archive_observations()

        vix_q = quotes_map.get("^VIX", {})
        tnx_q = quotes_map.get("^TNX", {})
        dxy_q = quotes_map.get("DXY", {})
        n225vi_q = quotes_map.get("^N225VI", {})
        usdjpy_q = quotes_map.get("USDJPY", {})

        arch = macro_archive.get("items", {})
        t10y2y = arch.get("yield_curve_spread_10y_2y", {})
        dgs2 = arch.get("us_treasury_2y_yield", {})
        u3 = arch.get("us_unemployment_rate_u3", {})
        dexchus = arch.get("usd_cny_exchange_rate", {})

        vix_val = float(vix_q.get("price") or 0.0)
        indicators = [
            {
                "id": "^VIX",
                "name_zh": "标普500恐慌指数 (VIX)",
                "value": vix_q.get("price"),
                "display_value": f"{vix_val:.2f}" if vix_q.get("price") is not None else "N/A",
                "unit": "点",
                "signal": "HIGH_VOLATILITY_ALERT" if vix_val >= 25.0 else "NORMAL",
                "signal_zh": "波动率警戒 (>=25)" if vix_val >= 25.0 else "平稳区间",
                "data_status": vix_q.get("data_status", "PREVIOUS_CLOSE"),
                "as_of": vix_q.get("timestamp_iso", as_of_iso),
                "source": "Google Finance 授权行情",
            },
            {
                "id": "^TNX",
                "name_zh": "10年期美债收益率",
                "value": tnx_q.get("price"),
                "display_value": f"{tnx_q.get('price'):.2f}%" if tnx_q.get("price") is not None else "N/A",
                "unit": "%",
                "signal": "ELEVATED_RATE",
                "signal_zh": "无风险利率锚 (高息压制估值)",
                "data_status": tnx_q.get("data_status", "PREVIOUS_CLOSE"),
                "as_of": tnx_q.get("timestamp_iso", as_of_iso),
                "source": "Google Finance 授权行情",
            },
            {
                "id": "T10Y2Y",
                "name_zh": "10Y-2Y 美债期限利差 (FRED)",
                "value": float(t10y2y["raw_value"]) if t10y2y.get("raw_value") is not None else None,
                "display_value": (
                    f"+{t10y2y['raw_value']}% (2Y={dgs2.get('raw_value', '--')}%)"
                    if t10y2y.get("raw_value") is not None
                    else "N/A"
                ),
                "unit": "%",
                "signal": "POSITIVE_SLOPE",
                "signal_zh": f"官方归档基准 ({t10y2y.get('period_end', '历史')})",
                "data_status": "ARCHIVED_BASELINE",
                "as_of": t10y2y.get("period_end", "2025-12-31"),
                "source": "美联储官方经济数据归档",
            },
            {
                "id": "DXY",
                "name_zh": "美元指数 (DXY)",
                "value": dxy_q.get("price"),
                "display_value": f"{dxy_q.get('price'):.2f}" if dxy_q.get("price") is not None else "N/A",
                "unit": "点",
                "signal": "FX_WATCH",
                "signal_zh": "全球美元流动性松紧锚",
                "data_status": dxy_q.get("data_status", "PREVIOUS_CLOSE"),
                "as_of": dxy_q.get("timestamp_iso", as_of_iso),
                "source": "全球金融基准行情",
            },
            {
                "id": "USDJPY",
                "name_zh": "美元兑日元 (USD/JPY)",
                "value": usdjpy_q.get("price"),
                "display_value": (
                    f"{float(usdjpy_q['price']):.2f}"
                    if usdjpy_q.get("price") is not None
                    else (f"{float(usdjpy_q['raw_price']):.2f}" if usdjpy_q.get("raw_price") is not None else "N/A")
                ),
                "unit": "JPY",
                "signal": "STALE_BLOCKED" if usdjpy_q.get("data_status") == "STALE_BLOCKED" else "NORMAL",
                "signal_zh": "时效超期阻断 (周末闭市待补采)" if usdjpy_q.get("data_status") == "STALE_BLOCKED" else "全球美元流动性与汇率联动",
                "data_status": usdjpy_q.get("data_status", "PREVIOUS_CLOSE"),
                "as_of": usdjpy_q.get("timestamp_iso", as_of_iso),
                "source": "全球外汇基准行情",
            },
            {
                "id": "SEPA_BREADTH",
                "name_zh": "SEPA 全市场第二阶段宽度",
                "value": None,
                "display_value": "待正式初筛",
                "unit": "家",
                "signal": "PENDING_OHLCV",
                "signal_zh": "等待全市场日线、相对强度与形态输入",
                "data_status": "EMPTY",
                "as_of": "",
                "source": "正式初筛运行记录",
            },
            {
                "id": "^N225VI",
                "name_zh": "日经225波动率指数 (^N225VI)",
                "value": n225vi_q.get("price"),
                "display_value": (
                    f"{float(n225vi_q['price']):.2f}"
                    if n225vi_q.get("price") is not None
                    else (f"{float(n225vi_q['raw_price']):.2f}" if n225vi_q.get("raw_price") is not None else "N/A")
                ),
                "unit": "点",
                "signal": "JP_VOL_WATCH",
                "signal_zh": "东京市场风险溢价监测",
                "data_status": n225vi_q.get("data_status", "PREVIOUS_CLOSE"),
                "as_of": n225vi_q.get("timestamp_iso", as_of_iso),
                "source": "Google Finance 授权行情",
            },
            {
                "id": "US_U3_ARCHIVED",
                "name_zh": "美国官方失业率 (U-3) / 人民币汇率",
                "value": float(u3["raw_value"]) if u3.get("raw_value") is not None else None,
                "display_value": f"{u3.get('raw_value', '--')}% | CNY {dexchus.get('raw_value', '--')}",
                "unit": "%",
                "signal": "ARCHIVED_MACRO",
                "signal_zh": f"BLS/FRED 归档期 {u3.get('period_end', '2025-12-31')}",
                "data_status": "ARCHIVED_BASELINE",
                "as_of": u3.get("period_end", "2025-12-31"),
                "source": "BLS & FRED 官方归档",
            },
        ]

        scheduler = getattr(self, "scheduler", None)
        if scheduler is not None:
            existing_ids = {x["id"] for x in indicators}
            for macro_ind in scheduler.macro_indicators():
                # 若已有实时市场收益率 (^TNX)，避免输出冗余冲突的同一期限美债利率
                if macro_ind.get("id") == "DGS10" and "^TNX" in existing_ids:
                    continue
                if macro_ind.get("id") not in existing_ids:
                    ind_copy = dict(macro_ind)
                    if ind_copy.get("id") == "EFFR":
                        ind_copy["signal_zh"] = "美联储隔夜拆借基准利率"
                    indicators.append(ind_copy)
                    existing_ids.add(macro_ind.get("id"))
            for b_ind in scheduler.latest_sample_width():
                ind_copy = dict(b_ind)
                name = ind_copy.get("name_zh", "")
                if "样本" in name:
                    ind_copy["name_zh"] = name.replace("样本", "跟踪池")
                sig = ind_copy.get("signal_zh", "")
                if "个合格样本位于均线上方" in sig:
                    ind_copy["signal_zh"] = sig.replace("个合格样本位于均线上方", "个标的高于均线")
                indicators.append(ind_copy)
        return self._envelope(
            {
                "indicators": indicators,
                "sepa_breadth": {
                    "total_universe_scale": 0,
                    "stage_2_pivot_ready_count": 0,
                    "watchlist_forming_count": 0,
                    "trend_disqualified_count": 0,
                    "us_chunks": 0,
                    "jp_chunks": 0,
                    "elapsed_seconds": 0,
                    "updated_at": None,
                },
                "pipeline_macro_templates": MACRO_INDICATORS_TEMPLATE_SPECS,
            },
            as_of=as_of_iso,
            source="google-finance/raw + macro-reviewed-20261012 + terminal_scheduler",
            status="PARTIAL",
        )

    def stream_chunk_collect_quotes(
        self,
        start_chunk: int = 1,
        end_chunk: int = 5,
        dry_run: bool = False,
        max_workers: int = 4,
    ) -> Tuple[int, Dict[str, Any]]:
        """全盘流式分批并发采集 (Chunk-and-Stream Option 1)."""
        from finance_tools.governance_and_pipeline.concurrent_sheets_quote_collector import ConcurrentSheetsQuoteCollector

        collector = ConcurrentSheetsQuoteCollector(data_root=self.root / "data", max_workers=max_workers)
        result = collector.stream_collect_chunks(
            start_chunk=start_chunk,
            end_chunk=end_chunk,
            dry_run=dry_run,
            max_workers=max_workers,
        )
        sse_mgr = getattr(self, "sse_manager", None)
        if sse_mgr:
            try:
                sse_mgr.broadcast(
                    "stream_chunk_collected",
                    {
                        "start_chunk": start_chunk,
                        "end_chunk": end_chunk,
                        "total_tickers": result["total_tickers_collected"],
                        "elapsed": result["elapsed_seconds"],
                        "checkpoint": result["checkpoint"],
                    },
                )
            except Exception:
                pass
        return 200, {
            "status": "success",
            "message": f"成功流式采集分块 chunk_{start_chunk:03d} ~ chunk_{end_chunk:03d}，共入账 {result['total_tickers_collected']} 条权威报价",
            "data": result,
        }

    def get_stream_chunk_status(self) -> Tuple[int, Dict[str, Any]]:
        """获取全盘流式分批采集全局检查点与进度状态."""
        from finance_tools.governance_and_pipeline.concurrent_sheets_quote_collector import ConcurrentSheetsQuoteCollector

        collector = ConcurrentSheetsQuoteCollector(data_root=self.root / "data")
        status = collector.get_stream_chunk_status()
        return 200, {
            "status": "success",
            "data": status,
        }

    def stream_collect_full_universe_quotes(
        self,
        market: str = "ALL",
        chunk_size: int = 50,
        limit_chunks: Optional[int] = None,
        dry_run: bool = False,
        max_workers: int = 4,
    ) -> Tuple[int, Dict[str, Any]]:
        """全盘万家美日标的固化流式抽取 (14,897 家上市公司全覆盖)."""
        from finance_tools.governance_and_pipeline.concurrent_sheets_quote_collector import ConcurrentSheetsQuoteCollector

        collector = ConcurrentSheetsQuoteCollector(data_root=self.root / "data", max_workers=max_workers)
        result = collector.stream_collect_full_universe(
            market=market,
            chunk_size=chunk_size,
            max_workers=max_workers,
            dry_run=dry_run,
            limit_chunks=limit_chunks,
        )

        if hasattr(self, "_broadcast_sse"):
            try:
                self._broadcast_sse(
                    "full_universe_collected",
                    {
                        "market": market,
                        "total_tickers": result["total_tickers_collected"],
                        "total_shards": result["total_shards"],
                        "elapsed": result["elapsed_seconds"],
                    },
                )
                self._broadcast_sse(
                    "collection_update",
                    {
                        "type": "full_universe",
                        "market": market,
                        "total_tickers": result["total_tickers_collected"],
                    },
                )
                self._broadcast_sse("snapshot", self.get_dashboard_summary()["data"])
            except Exception:
                pass

        return 200, {
            "status": "success",
            "message": f"成功完成 {market} 市场全盘万家标的流式抽取，共处理 {result['successful_shards']}/{result['total_shards']} 个分片，入账 {result['total_tickers_collected']} 条权威报价",
            "data": result,
        }

    def get_ticker_sparkline(self, ticker: str) -> Dict[str, Any]:
        """为悬停卡片或轻量走势视图返回单只标的的真实报价与多点日线收盘序列."""
        raw_input = (ticker or "").strip()
        paren_match = re.search(r"\(([A-Za-z0-9.^_-]{1,12})\)", raw_input)
        clean_ticker = (paren_match.group(1) if paren_match else raw_input).strip().upper()
        quotes_map, as_of_iso = self._read_latest_raw_quotes()
        q = quotes_map.get(clean_ticker)
        market = (
            (q or {}).get("market")
            or ("JP" if clean_ticker.isdigit() or clean_ticker.endswith(".T") else "US")
        )
        cur_price = q.get("price") if (q and q.get("is_valid") and q.get("price") is not None) else None
        prev_close = q.get("previous_close") if (q and cur_price is not None) else None
        spark = (
            {
                "sparkline_data": q.get("sparkline_data", []),
                "sparkline_dates": q.get("sparkline_dates", []),
                "sparkline_basis": q.get("sparkline_basis", "unavailable"),
                "sparkline_period": q.get("sparkline_period", ""),
            }
            if q
            else self._build_price_sparkline(clean_ticker, is_valid_current=False)
        )
        if cur_price is None and spark["sparkline_data"]:
            cur_price = spark["sparkline_data"][-1]
            prev_close = spark["sparkline_data"][-2] if len(spark["sparkline_data"]) >= 2 else None

        chg_pct = (
            round(((cur_price - prev_close) / prev_close) * 100.0, 2)
            if (cur_price is not None and prev_close and prev_close > 0 and 0.55 <= (cur_price / prev_close) <= 1.85)
            else (q.get("change_percent") if (q and cur_price is not None) else None)
        )
        company_name = (q or {}).get("company_name") or TICKER_ZH_FALLBACK.get(clean_ticker, clean_ticker)
        return self._envelope(
            {
                "ticker": clean_ticker,
                "market": market,
                "company_name": company_name,
                "price": cur_price,
                "previous_close": prev_close,
                "change_percent": chg_pct,
                "currency": "JPY" if market == "JP" else "USD",
                "data_status": (q or {}).get("data_status") or ("HISTORICAL_ARCHIVE" if spark["sparkline_data"] else "UNAVAILABLE"),
                **spark,
            },
            as_of=(q or {}).get("timestamp_iso") or as_of_iso,
            source="WatersourceTerminalService.get_ticker_sparkline",
            status=(q or {}).get("data_status") or "PREVIOUS_CLOSE",
        )


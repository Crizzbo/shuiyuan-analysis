# -*- coding: utf-8 -*-
"""市场行情时序读取、多源校验与批量采集领域 Mixin."""
from __future__ import annotations

from collections import OrderedDict
from contextlib import closing
from datetime import date, datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway
from financial_core.pipeline.information_pipeline_board_engine import MACRO_INDICATORS_TEMPLATE_SPECS
from finance_tools.governance_and_pipeline.data_readiness_tracker import excluded_quote_stamps, is_excluded_quote
from finance_tools.governance_and_pipeline.company_names import company_identity, display_name
from finance_tools.governance_and_pipeline.market_close_store import close_quotes, close_root, load_latest_market_close
from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway
from financial_reporting.market_regime_rules import daily_history_is_current, load_regime_rules
from financial_reporting.quote_freshness_label import freshness_label, load_freshness_labels, quote_data_status

from ._common import (
    JP_CORE_EQUITIES,
    JP_INDEX_TICKERS,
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


_SHARED_OHLCV_ARCHIVE_CACHE: Dict[str, Any] = {}
_SHARED_OHLCV_LOCK = threading.RLock()
# 最新行情索引同一时刻只重建一次：并发请求排队取同一结果，不再各自扫描上万份文件
_RAW_QUOTES_LOCK = threading.RLock()


def _archive_content_sig(db_path: Path) -> Optional[Tuple[int, int]]:
    """日线归档表 market_archive 的内容签名（行数, 最大 rowid）；库或表不存在返回 None。

    所有写入都是 INSERT OR REPLACE，任何写入都会抬高最大 rowid，签名即可判断归档是否变化，不再另设过期时间。
    此前按库文件与 -wal/-shm 的修改时间签名：同库的任务状态、心跳一写，日线索引（约 4 秒）就整份重建。
    """
    if not db_path.is_file():
        return None
    try:
        with closing(sqlite3.connect(str(db_path), timeout=2.0)) as conn:
            row = conn.execute("SELECT COUNT(*), COALESCE(MAX(rowid), 0) FROM market_archive").fetchone()
    except sqlite3.Error:
        return None
    return int(row[0]), int(row[1])


class _QuotesOhlcvMixin:
    """OHLCV 日线索引、原始报价读取与自选盯盘辅助 Mixin."""

    def _load_ohlcv_archive_index(self) -> Dict[str, Tuple[str, List[Dict[str, Any]]]]:
        """加载本地日线 OHLCV 归档索引，按标的返回 (source_tier, sorted_bars)."""
        now_epoch = time.time()
        archive_sig: Tuple[Any, ...] = ("", 0, 0)
        for rel_db in (
            ".cache/terminal/queue.sqlite3",
            ".cache/terminal/terminal_scheduler.sqlite3",
        ):
            content_sig = _archive_content_sig(self.root / rel_db)
            if content_sig is not None:
                archive_sig = (rel_db, *content_sig)
                break
        root_key = str(self.root)
        with _SHARED_OHLCV_LOCK:
            cache = getattr(self, "_ohlcv_archive_cache", None) or _SHARED_OHLCV_ARCHIVE_CACHE.get(root_key)
            if (
                cache
                and cache.get("root") == root_key
                and cache.get("archive_sig") == archive_sig
            ):
                self._ohlcv_summary_flags = cache.get("summary_flags", {})
                self._ohlcv_archive_cache = cache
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
                        root_res = self.root.resolve()
                        res_file = (self.root / rp).resolve()
                        if not res_file.is_relative_to(root_res):
                            continue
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

        cache_payload = {
            "cached_at": now_epoch,
            "archive_sig": archive_sig,
            "root": str(self.root),
            "summary_flags": summary_flags,
            "index": index,
        }
        with _SHARED_OHLCV_LOCK:
            self._ohlcv_archive_cache = cache_payload
            _SHARED_OHLCV_ARCHIVE_CACHE[str(self.root)] = cache_payload
        return index

    _SINGLE_OHLCV_LOCK = threading.Lock()
    _SINGLE_OHLCV_CACHE: "OrderedDict[Tuple[str, str], Tuple[float, Tuple[Any, ...], Optional[Tuple[str, List[Dict[str, Any]]]]]]" = OrderedDict()
    _ARCHIVE_PATH_INDEX_CACHE: "OrderedDict[str, Tuple[float, Tuple[Any, ...], Dict[str, List[str]]]]" = OrderedDict()

    @classmethod
    def _load_db_archive_path_map(cls, db_path: Path, sig: Tuple[Any, ...]) -> Dict[str, List[str]]:
        """按 market_archive 内容签名缓存“代码 → 日线文件路径”映射（签名见 _archive_content_sig）."""
        key = str(db_path)
        now_m = time.monotonic()
        with cls._SINGLE_OHLCV_LOCK:
            cached = cls._ARCHIVE_PATH_INDEX_CACHE.get(key)
            if cached and cached[1] == sig:
                cls._ARCHIVE_PATH_INDEX_CACHE.move_to_end(key)
                return cached[2]
        mapping: Dict[str, List[str]] = {}
        with sqlite3.connect(key, timeout=5.0) as conn:
            has_tbl = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='market_archive'"
            ).fetchone()
            if not has_tbl:
                with cls._SINGLE_OHLCV_LOCK:
                    cls._ARCHIVE_PATH_INDEX_CACHE[key] = (now_m, sig, mapping)
                return mapping
            for sym, res_raw in conn.execute("SELECT symbol, result FROM market_archive").fetchall():
                try:
                    rp = json.loads(res_raw).get("result_path")
                except Exception:
                    rp = None
                if rp:
                    mapping.setdefault(str(sym or "").strip().upper(), []).append(str(rp))
        with cls._SINGLE_OHLCV_LOCK:
            cls._ARCHIVE_PATH_INDEX_CACHE[key] = (now_m, sig, mapping)
            cls._ARCHIVE_PATH_INDEX_CACHE.move_to_end(key)
            while len(cls._ARCHIVE_PATH_INDEX_CACHE) > 8:
                cls._ARCHIVE_PATH_INDEX_CACHE.popitem(last=False)
        return mapping

    def _load_single_ticker_ohlcv(self, ticker: str) -> Optional[Tuple[str, List[Dict[str, Any]]]]:
        """为单票深度技术与 SEPA 诊断按需读取完整 250 日 OHLCV 全量柱线."""
        clean = str(ticker or "").strip().upper().removesuffix(".T").removesuffix("_T")
        cand_syms = tuple({ticker.strip().upper(), clean, f"{clean}.T"})
        db_paths = [self.root / rel for rel in (".cache/terminal/queue.sqlite3", ".cache/terminal/terminal_scheduler.sqlite3")]
        db_sigs: List[Tuple[Path, Optional[Tuple[int, int]]]] = [(p, _archive_content_sig(p)) for p in db_paths]
        sig_key = tuple(s for _, s in db_sigs)
        cache_key = (str(self.root), clean)
        now = time.monotonic()
        with self._SINGLE_OHLCV_LOCK:
            hit = self._SINGLE_OHLCV_CACHE.get(cache_key)
            if hit and hit[1] == sig_key:
                self._SINGLE_OHLCV_CACHE.move_to_end(cache_key)
                return hit[2]

        root_res = self.root.resolve()
        result_entry: Optional[Tuple[str, List[Dict[str, Any]]]] = None
        for db_path, sig in db_sigs:
            if sig is None:
                continue
            try:
                path_map = self._load_db_archive_path_map(db_path, sig)
                best_bars: Optional[List[Dict[str, Any]]] = None
                for sym in cand_syms:
                    for rp in path_map.get(sym, ()):
                        res_file = (self.root / rp).resolve()
                        if not res_file.is_relative_to(root_res) or not res_file.exists():
                            continue
                        payload = json.loads(res_file.read_bytes())
                        bars = _norm_hist_bars(payload.get("records") if isinstance(payload, dict) else [])
                        if len(bars) >= 2 and (best_bars is None or (len(bars), bars[-1]["date"]) > (len(best_bars), best_bars[-1]["date"])):
                            best_bars = bars
                if best_bars:
                    result_entry = ("daily_archive", best_bars)
                    break
            except Exception:
                continue

        if result_entry is None:
            arch = self._load_ohlcv_archive_index()
            result_entry = arch.get(ticker.strip().upper()) or arch.get(clean)

        with self._SINGLE_OHLCV_LOCK:
            self._SINGLE_OHLCV_CACHE[cache_key] = (now, sig_key, result_entry)
            self._SINGLE_OHLCV_CACHE.move_to_end(cache_key)
            while len(self._SINGLE_OHLCV_CACHE) > 1024:
                self._SINGLE_OHLCV_CACHE.popitem(last=False)
        return result_entry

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
        # 全盘收盘汇总按交易日分目录，新文件只改变当日目录的修改时间，缓存签名需一并纳入
        close_dir = close_root(self.data_dir)
        close_sig = max((d.stat().st_mtime for d in close_dir.iterdir() if d.is_dir()), default=0.0) if close_dir.is_dir() else 0.0
        dir_mtime = (dir_mtime, close_sig)

        with _RAW_QUOTES_LOCK:
            cache = getattr(self, "_raw_quotes_cache", None)
            # 时效状态（盘中 / 前收盘 / 过期）随时间变化，整理结果仍只保留 120 秒；文件解析另有按文件名的长期缓存
            if cache and cache.get("mtime") == dir_mtime and cache.get("raw_dir") == str(raw_dir) and (time.time() - cache.get("cached_at", 0.0)) < 120.0:
                return cache["formatted_quotes"], cache["as_of_iso"]
            return self._rebuild_latest_raw_quotes(raw_dir, dir_mtime)

    def _quote_payload(self, path: Path) -> Optional[Dict[str, Any]]:
        """读一份行情文件。正式行情目录只追加、写后不改，解析结果按文件路径缓存，同一文件只读一次；
        读不出（正在写入或损坏）不缓存，下次再读。"""
        cache: Dict[str, Dict[str, Any]] = self.__dict__.setdefault("_raw_payload_cache", {})
        key = str(path)
        hit = cache.get(key)
        if hit is not None:
            return hit
        try:
            payload = json.loads(path.read_bytes())
        except (OSError, ValueError):
            return None
        if not isinstance(payload, dict):
            return None
        cache[key] = payload
        return payload

    def _rebuild_latest_raw_quotes(self, raw_dir: Path, dir_mtime: Tuple[float, float]) -> Tuple[Dict[str, Dict[str, Any]], str]:
        """重建“每只资产最新报价”索引：目录每次全量列名，只读尚未解析过的文件。"""
        now_epoch = time.time()
        # 仅对同一标的选取文件名时间戳最新的文件再行读取 JSON，避免重复读数万份旧批次文件
        candidate_files_by_ticker: Dict[str, Tuple[str, Path]] = {}
        latest_batch_iso = ""
        pattern = re.compile(r"^(\d{8}T\d{6})_\d+Z_(.+?)(?:_v\d+)?_market_quote\.json$")
        # 批次时间晚于当前时间的文件不可能是已发生的行情（时钟回拨或按历史时点回看时出现），一律不读
        now_prefix = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        excluded_stamps = excluded_quote_stamps()
        checked_names: set = set()

        with os.scandir(raw_dir) as it:
            for entry in it:
                if not entry.is_file():
                    continue
                m = pattern.match(entry.name)
                if not m:
                    continue
                ts_prefix, tk_hint = m.group(1), m.group(2)
                if ts_prefix > now_prefix:
                    continue
                if ts_prefix in excluded_stamps:
                    p = Path(entry.path)
                    payload_check = self._quote_payload(p)
                    checked_names.add(str(p))
                    if payload_check is not None and is_excluded_quote(p, payload_check):
                        continue
                prev = candidate_files_by_ticker.get(tk_hint)
                if prev is None or ts_prefix >= prev[0]:
                    candidate_files_by_ticker[tk_hint] = (ts_prefix, Path(entry.path))
                if ts_prefix > latest_batch_iso:
                    latest_batch_iso = ts_prefix

        # 解析缓存只留本轮仍会用到的文件（各标的最新一份与排除核对过的文件），旧批次随之释放
        keep = checked_names | {str(fp) for _, fp in candidate_files_by_ticker.values()}
        self._raw_payload_cache = {k: v for k, v in self.__dict__.get("_raw_payload_cache", {}).items() if k in keep}

        latest_by_ticker: Dict[str, Tuple[str, Dict[str, Any], str]] = {}
        for ts_prefix, fp in candidate_files_by_ticker.values():
            payload = self._quote_payload(fp)
            if payload is None:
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
                    # 出处存项目内相对路径，与收盘汇总同一写法；日报入账按它找归档文件
                    item["_file_name"] = fp.relative_to(self.data_dir.parent).as_posix()
                    item["_source"] = source_name
                    item["_acquired_at"] = acquired_at
                    latest_by_ticker[ticker] = (ts_prefix, item, acquired_at)

        # 合并全盘收盘汇总（每市场每日一个文件）：同一标的按采集时间较新者为准
        now_for_close = datetime.now(timezone.utc)
        for close_market in ("US", "JP"):
            close_payload = load_latest_market_close(self.data_dir, close_market, now_for_close)
            if not close_payload:
                continue
            stamp = close_payload["file_stamp"]
            latest_batch_iso = max(latest_batch_iso, stamp)
            for ticker, q_obj in close_quotes(close_payload):
                prev = latest_by_ticker.get(ticker)
                if prev is None or stamp >= prev[0]:
                    item = dict(q_obj)
                    item["_file_ts_prefix"] = stamp
                    item["_file_name"] = close_payload["close_file"]
                    item["_source"] = "market_close_summary"
                    item["_acquired_at"] = close_payload["generated_at"]
                    latest_by_ticker[ticker] = (stamp, item, close_payload["generated_at"])

        now_utc = datetime.now(timezone.utc)
        is_weekend = now_utc.weekday() in (5, 6)
        now_iso_cur = now_utc.isoformat()
        ohlcv_index = self._load_ohlcv_archive_index()
        freshness_labels = load_freshness_labels()

        formatted_quotes: Dict[str, Dict[str, Any]] = {}
        for ticker, (_, obj, acq) in latest_by_ticker.items():
            market = obj.get("market") or QuoteFreshnessGateway.market_of_ticker(ticker)
            currency = obj.get("currency", "JPY" if market == "JP" else "USD")
            timestamp = str(obj.get("timestamp_iso") or "")
            price = obj.get("current_price")
            staleness_limit = 96.0 if is_weekend else None

            verified = {}
            if type(price) in (int, float) and math.isfinite(price) and price > 0 and timestamp:
                verified = UnifiedDataCollectionGateway.verify_and_prepare_quote(
                    ticker, market, price, timestamp, currency,
                    max_staleness_hours=staleness_limit,
                )
            is_valid = bool(verified.get("is_valid"))
            staleness = verified.get("session_status", "stale_blocked")
            if is_valid and (obj.get("session_type") == "previous_close_baseline" or is_weekend):
                staleness = "previous_close_baseline"
            data_status = quote_data_status(is_valid, staleness, freshness_labels)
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
                # 显示名统一查名称表；行情文件里存的是采集当时写入的名字，可能是旧名，不用
                "company_name": display_name(ticker, market),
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
            "cached_at": now_epoch,  # 本轮重建开始时刻
            "formatted_quotes": formatted_quotes,
            "as_of_iso": as_of_iso,
        }
        return formatted_quotes, as_of_iso

    def get_ticker_sparkline(self, ticker: str) -> Dict[str, Any]:
        """为悬停卡片或轻量走势视图返回单只标的的真实报价与多点日线收盘序列."""
        raw_input = (ticker or "").strip()
        paren_match = re.search(r"\(([A-Za-z0-9.^_-]{1,12})\)", raw_input)
        clean_ticker = (paren_match.group(1) if paren_match else raw_input).strip().upper()
        quotes_map, as_of_iso = self._read_latest_raw_quotes()
        q = quotes_map.get(clean_ticker)
        market = (q or {}).get("market") or QuoteFreshnessGateway.market_of_ticker(clean_ticker)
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
        company_name = display_name(clean_ticker, market)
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

    def get_watchlist_monitor(self, tickers: Optional[List[str]] = None) -> Dict[str, Any]:
        """实时看盘盯盘接口：仅按需聚合指定自选股的最新价、涨跌幅、MA50多空与距突破枢轴百分比."""
        from statistics import fmean

        if tickers is None and hasattr(self, "trader_workspace"):
            try:
                raw_list = self.trader_workspace.get_watchlist_tickers()
            except Exception:
                raw_list = ["NVDA", "AAPL", "MSFT", "TSLA", "8035"]
        else:
            raw_list = tickers if tickers is not None else ["NVDA", "AAPL", "MSFT", "TSLA", "8035"]
        cleaned: List[str] = []
        for tk in raw_list:
            norm = str(tk or "").strip().upper().replace("TYO:", "").removesuffix(".T")
            if norm and norm not in cleaned:
                cleaned.append(norm)
            if len(cleaned) >= 30:
                break

        quotes_map, as_of_iso = self._read_latest_raw_quotes()
        wl_alerts_map: Dict[str, Dict[str, Any]] = {}
        if hasattr(self, "trader_workspace"):
            try:
                wl_alerts_map = {
                    str(r.get("ticker") or "").upper(): r
                    for r in self.trader_workspace.list_watchlist()
                }
            except Exception:
                wl_alerts_map = {}
        qualified_snap = _safe_read_json(self.data_dir / "screening" / "qualified_candidates.json", {})
        sepa_lookup: Dict[str, Dict[str, Any]] = {}
        for row in qualified_snap.get("watchlist_candidates", []) or []:
            rtk = str(row.get("ticker") or "").strip().upper()
            if rtk:
                sepa_lookup[rtk] = {**row, "_stage": "WATCHLIST"}
        for row in qualified_snap.get("pivot_ready_candidates", []) or []:
            rtk = str(row.get("ticker") or "").strip().upper()
            if rtk:
                sepa_lookup[rtk] = {**row, "_stage": "PIVOT_READY"}

        from financial_core.engines.multi_asset_screening_engine import AssetClassClassifier
        from financial_reporting.screener_valuation_indexer import load_screener_valuation_index

        val_idx = load_screener_valuation_index(self.data_dir)
        freshness_labels = load_freshness_labels()
        regime_rules = load_regime_rules()
        rows: List[Dict[str, Any]] = []
        for tk in cleaned:
            q = quotes_map.get(tk) or {}
            mkt = str(q.get("market") or QuoteFreshnessGateway.market_of_ticker(tk)).upper()
            curr = "JPY" if mkt == "JP" else "USD"
            sepa_meta = sepa_lookup.get(tk) or {}
            ohlcv_entry = self._load_single_ticker_ohlcv(tk)
            bars = ohlcv_entry[1] if (ohlcv_entry and ohlcv_entry[0] == "daily_archive") else []
            # 日线过旧时不拿来和当前价格比较：均线、量比、参考价与走势线都留空，并告诉页面日线止于哪一天
            history_as_of = bars[-1].get("date") if bars else None
            history_current = daily_history_is_current(regime_rules, history_as_of)
            if not history_current:
                bars = []
            # 报价自带的走势线同样可能来自旧归档：最后一天过旧就不画，并记下它止于哪一天
            quote_spark = q.get("sparkline_data") or []
            quote_spark_dates = q.get("sparkline_dates") or []
            if quote_spark and quote_spark_dates and not daily_history_is_current(regime_rules, quote_spark_dates[-1]):
                history_as_of = history_as_of or str(quote_spark_dates[-1])[:10]
                quote_spark = []
            identity = company_identity(tk, mkt)
            c_name = identity["display_name"]
            classify_name = identity["official_name"] or c_name  # 按名称关键词归类时用官方登记名，信息比中文简称完整
            asset_cat = AssetClassClassifier.classify(tk, classify_name)
            is_non_corp = AssetClassClassifier.is_non_corporate_instrument(tk, classify_name)

            cur_px = q.get("price") if (q.get("is_valid") and isinstance(q.get("price"), (int, float)) and q["price"] > 0) else None
            can_alert = cur_px is not None  # 有通过时效核验的价格才可设提醒（cur_px 已要求 is_valid）

            prev_c = q.get("previous_close")
            if (prev_c is None or prev_c <= 0) and len(bars) >= 2:
                prev_c = bars[-2]["close"]

            chg_pct = q.get("change_percent") if (q.get("is_valid") and isinstance(q.get("change_percent"), (int, float))) else None
            if chg_pct is None and cur_px and prev_c and prev_c > 0 and 0.5 <= (cur_px / prev_c) <= 2.0:
                chg_pct = round(((cur_px - prev_c) / prev_c) * 100.0, 2)

            ma50_val: Optional[float] = None
            above_ma50: Optional[bool] = None
            vol_ratio: Optional[float] = None
            spark_closes: List[float] = []
            if bars:
                closes = [b["close"] for b in bars]
                spark_closes = [round(c, 4) for c in closes[-25:]]
                if len(closes) >= 50 and cur_px:
                    ma50_val = round(fmean(closes[-50:]), 2)
                    above_ma50 = bool(cur_px >= ma50_val)
                vols = [b.get("volume", 0.0) for b in bars[-50:] if (b.get("volume") or 0) > 0]
                if len(vols) >= 10 and (bars[-1].get("volume") or 0) > 0:
                    avg_v = fmean(vols)
                    if avg_v > 0:
                        vol_ratio = round(float(bars[-1]["volume"]) / avg_v, 2)

            # 参考价的出处要标明：筛选给出的突破价，或在没有筛选结果时用近 60 日最高价代替
            piv_px = sepa_meta.get("pivot_price")
            pivot_basis = "screening" if (piv_px is not None and piv_px > 0) else None
            if pivot_basis is None and len(bars) >= 20:
                piv_px = round(max(b["high"] for b in bars[-60:]), 2)
                pivot_basis = "high_60d"
            dist_to_pivot_pct = (
                round(((float(cur_px) - float(piv_px)) / float(piv_px)) * 100.0, 2)
                if (cur_px and piv_px and float(piv_px) > 0 and 0.4 <= (float(cur_px) / float(piv_px)) <= 2.5)
                else None
            )

            w_meta = wl_alerts_map.get(tk) or {}
            a_above = w_meta.get("alert_above")
            a_below = w_meta.get("alert_below")
            a_above_val = round(float(a_above), 2) if isinstance(a_above, (int, float)) and a_above > 0 else None
            a_below_val = round(float(a_below), 2) if isinstance(a_below, (int, float)) and a_below > 0 else None
            vrec = val_idx.get(tk) or {}
            raw_fv = vrec.get("fair_value")
            fair_val = round(float(raw_fv), 2) if isinstance(raw_fv, (int, float)) and raw_fv > 0 else None
            raw_mos = vrec.get("margin_of_safety_pct")
            if fair_val is not None and fair_val > 0 and cur_px is not None and cur_px > 0:
                mos_pct: Optional[float] = round(((fair_val - float(cur_px)) / fair_val) * 100.0, 1)
            else:
                mos_pct = round(float(raw_mos), 1) if isinstance(raw_mos, (int, float)) and math.isfinite(raw_mos) else None
            raw_roic = vrec.get("roic_pct")
            roic_pct = round(float(raw_roic), 1) if isinstance(raw_roic, (int, float)) and math.isfinite(raw_roic) else None
            fund_rating = vrec.get("fundamental_rating")
            val_mode = vrec.get("valuation_mode")
            val_buy_zone = bool(
                not is_non_corp
                and vrec.get("valuation_status") == "OK"
                and vrec.get("filing_verified") is True  # 财报未经官方来源核实的估值不触发价值买区
                and not vrec.get("debt_strain")  # 偿债吃紧的公司不触发价值买区
                and mos_pct is not None
                and mos_pct >= 15.0
            )
            alert_triggered = False
            sym_c = "¥" if mkt == "JP" else "$"

            alert_tag = "MULTI_ASSET_WATCH" if is_non_corp else "WATCH"
            alert_zh = "多资产跟踪" if is_non_corp else "跟踪观察"
            if can_alert and a_above_val is not None and float(cur_px) >= a_above_val:
                alert_tag = "PRICE_ALERT_ABOVE"
                alert_zh = f"突破预警 ≥{sym_c}{a_above_val:g}"
                alert_triggered = True
            elif can_alert and a_below_val is not None and float(cur_px) <= a_below_val:
                alert_tag = "PRICE_ALERT_BELOW"
                alert_zh = f"跌破预警 ≤{sym_c}{a_below_val:g}"
                alert_triggered = True
            elif is_non_corp:
                if above_ma50 is True:
                    alert_tag = "CHANNEL_UPTREND"
                    alert_zh = "多头通道延续"
                elif above_ma50 is False:
                    alert_tag = "CHANNEL_CONSOLIDATING"
                    alert_zh = "均线下方整固"
            elif dist_to_pivot_pct is not None:
                if 0.0 <= dist_to_pivot_pct <= 5.0 and above_ma50 is not False:
                    alert_tag = "PIVOT_BUY_ZONE"
                    alert_zh = "击球买区 (0~+5%)"
                elif dist_to_pivot_pct > 5.0:
                    alert_tag = "EXTENDED_GT_5PCT"
                    alert_zh = "超买脱轨 (>+5%)"
                elif -3.0 <= dist_to_pivot_pct < 0.0 and above_ma50 is not False:
                    alert_tag = "APPROACHING_PIVOT"
                    alert_zh = "临界突破 (-3~0%)"
                elif above_ma50 is False:
                    alert_tag = "BELOW_MA50_WARN"
                    alert_zh = "破50日线警戒"
            elif above_ma50 is False:
                alert_tag = "BELOW_MA50_WARN"
                alert_zh = "破50日线警戒"

            if can_alert and not alert_triggered and val_buy_zone and alert_tag in ("PIVOT_BUY_ZONE", "APPROACHING_PIVOT"):
                alert_tag = "DUAL_RESONANCE_TRIGGER"
                alert_zh = f"价值×突破双共振 (MoS +{mos_pct:.0f}%)"
                alert_triggered = True

            data_status = q.get("data_status") or ("ARCHIVED_DAILY" if bars else "NO_QUOTE")
            quote_ts = q.get("timestamp_iso") if cur_px is not None else None
            rows.append({
                "ticker": tk,
                "market": mkt,
                "currency": curr,
                "company_name": c_name,
                "asset_category": asset_cat.value,
                "is_non_corporate": is_non_corp,
                "price": round(float(cur_px), 2) if cur_px is not None else None,
                "quote_timestamp": quote_ts,
                "change_percent": round(float(chg_pct), 2) if chg_pct is not None else None,
                "data_status": data_status,
                # 时效标签按 config/quote_freshness_labels.json 生成；没有有效价格时一律标“暂无行情”
                "freshness": freshness_label(data_status if cur_px is not None else "NO_QUOTE", quote_ts, mkt,
                                             freshness_labels),
                "session_type": q.get("session_type") or "previous_close_baseline",
                "sepa_stage": sepa_meta.get("_stage", "NONE"),
                "vcp_code": sepa_meta.get("vcp_code"),
                "rs_rank": sepa_meta.get("rs_rank"),
                "pivot_price": round(float(piv_px), 2) if isinstance(piv_px, (int, float)) else None,
                "pivot_basis": pivot_basis,
                "daily_history_as_of": history_as_of,
                "daily_history_current": history_current,
                "dist_to_pivot_pct": dist_to_pivot_pct,
                "ma50": ma50_val,
                "above_ma50": above_ma50,
                "vol_ratio": vol_ratio,
                "fair_value": fair_val,
                "margin_of_safety_pct": mos_pct,
                "roic_pct": roic_pct,
                "fundamental_rating": fund_rating,
                "valuation_mode": val_mode,
                "valuation_status": vrec.get("valuation_status"),
                "valued_at": vrec.get("valued_at"),
                "filing_verified": vrec.get("filing_verified"),
                "period_end": vrec.get("period_end"),
                "valuation_buy_zone": val_buy_zone,
                "debt_strain": vrec.get("debt_strain"),
                "alert_above": a_above_val,
                "alert_below": a_below_val,
                "alert_triggered": alert_triggered,
                "alert_tag": alert_tag,
                "alert_zh": alert_zh,
                "sparkline_data": spark_closes or quote_spark,
            })

        return self._envelope(
            {"items": rows, "total": len(rows)},
            as_of=as_of_iso,
            source="quotes_raw + daily_market_archive + real_2stage_ohlcv_sepa",
            status="MIXED" if any(row["data_status"] != "FRESH" for row in rows) else "FRESH",
        )


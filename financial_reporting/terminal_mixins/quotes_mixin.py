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
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from financial_core.pipeline.information_pipeline_board_engine import MACRO_INDICATORS_TEMPLATE_SPECS
from finance_tools.governance_and_pipeline.company_names import display_name
from finance_tools.governance_and_pipeline.data_readiness_tracker import is_excluded_quote
from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway
from financial_reporting.quote_freshness_label import freshness_label, load_freshness_labels, quote_data_status

from ._common import (
    JP_CORE_EQUITIES,
    JP_INDEX_TICKERS,
    US_INDEX_TICKERS,
    _safe_read_json,
    _utc_now_iso,
)

from ._quotes_macro_mixin import _QuotesMacroMixin
from ._quotes_ohlcv_mixin import (
    _SHARED_OHLCV_ARCHIVE_CACHE,
    _SHARED_OHLCV_LOCK,
    _QuotesOhlcvMixin,
    _norm_hist_bars,
)


class TerminalQuotesMixin(_QuotesOhlcvMixin, _QuotesMacroMixin):
    """市场行情时序读取、多源校验与批量采集领域 Mixin."""

    def get_market_quotes(self, market: str = "ALL") -> Dict[str, Any]:
        quotes_map, as_of_iso = self._read_latest_raw_quotes()
        readiness = self._read_readiness_snapshot()
        m_filter = market.strip().upper()

        all_items = list(quotes_map.values())
        if m_filter in ("US", "JP"):
            filtered = [q for q in all_items if q["market"] == m_filter]
        else:
            filtered = all_items

        # 仅按需提取 ~12 个大盘指数符号的日线收盘基线（O(1) 命中缓存，避免序列化全市场 5,700+ 只标的）
        ohlcv_index = self._load_ohlcv_archive_index()
        archive_map: Dict[str, Dict[str, Any]] = {}
        for idx_tk in (*US_INDEX_TICKERS, "RUT", "IWM", *JP_INDEX_TICKERS, "^N225"):
            clean_tk = idx_tk.replace(".T", "")
            entry = ohlcv_index.get(idx_tk) or ohlcv_index.get(clean_tk)
            if entry and entry[1]:
                last_bar = entry[1][-1]
                close_v = last_bar.get("close")
                if isinstance(close_v, (int, float)) and math.isfinite(close_v) and close_v > 0:
                    archive_map[clean_tk] = {
                        "symbol": clean_tk,
                        "last_date": last_bar.get("date") or "",
                        "close": float(close_v),
                    }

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
                        "company_name": display_name(clean_ticker, market),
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
                        "company_name": display_name(clean_ticker, market),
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
        1. 接收股票代码列表（支持逗号/空格/换行分隔或列表）；名单为空直接拒绝，
           全市场采集只走专用入口 stream_collect_full_universe_quotes；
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

        # 不带名单不采集：漏传名单不能变成上万家公司的全市场采集。
        # “ALL”这类字样也按普通代码处理（ALL 本身就是好事达的股票代码），不当作全市场指令。
        if not cleaned_tickers:
            return self.error_envelope(
                "MISSING_TICKERS", "请至少提供一只股票代码；全市场采集请使用专用的全市场采集入口", status_code=400)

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
        except Exception as exc:
            self._append_log("WARN", "collection_hub", f"表格并发采集未完成，改由备用行情源补齐：{exc}")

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
                    ysym = to_yahoo_symbol(QuoteFreshnessGateway.market_of_ticker(tk), tk)
                    if ysym:
                        y_to_tk[ysym] = tk
                if y_to_tk:
                    raw_spark = fetch_yahoo_spark_batch(list(y_to_tk.keys()), range_str="1mo", timeout=12)
                    for ysym, qinfo in raw_spark.items():
                        orig_tk = y_to_tk.get(ysym)
                        if orig_tk:
                            direct_fetched[orig_tk] = qinfo
            except Exception as exc:
                direct_fetched = {}
                self._append_log("WARN", "collection_hub", f"备用行情源补齐失败，{len(missing_or_stale)} 只标的保持缺失：{exc}")

        # 动态市场时段
        us_session = QuoteFreshnessGateway.resolve_latest_market_session("US")
        jp_session = QuoteFreshnessGateway.resolve_latest_market_session("JP")

        collected_items: List[Dict[str, Any]] = []
        success_count = 0
        failed_count = 0
        labels = load_freshness_labels()  # 行情状态与时效标签同出 config/quote_freshness_labels.json

        for ticker in cleaned_tickers:
            market = QuoteFreshnessGateway.market_of_ticker(ticker)
            is_jp = market == "JP"
            currency = "JPY" if is_jp else "USD"
            session = jp_session if is_jp else us_session

            existing_q = quotes_map.get(ticker)
            live_q = direct_fetched.get(ticker)

            price = None
            prev_close = None
            company_name = display_name(ticker, market)
            volume: Any = "—"

            if live_q and isinstance(live_q.get("latest_price"), (int, float)) and math.isfinite(live_q["latest_price"]) and live_q["latest_price"] > 0:
                price = float(live_q["latest_price"])
                prev_close = live_q.get("previous_close")
            elif existing_q and existing_q.get("price") is not None and existing_q.get("is_valid"):
                price = float(existing_q["price"])
                prev_close = existing_q.get("previous_close")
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
                    "data_status": quote_data_status(verified.is_valid, verified.session_type, labels),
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

        # 时效标签按 config/quote_freshness_labels.json 生成；未入账的行只标状态（核验失败 / 已过期 / 暂无行情），
        # 不附日期：其 timestamp_iso 是本次采集的交易时段时间，不是某笔行情的成交时间
        for item in collected_items:
            item["freshness"] = freshness_label(item.get("data_status"),
                                                item.get("timestamp_iso") if item.get("is_valid") else None,
                                                item.get("market"), labels)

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
        try:
            status = collector.get_stream_chunk_status()
        except RuntimeError as exc:
            return self.error_envelope("CHECKPOINT_UNREADABLE", str(exc), status_code=500)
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

        done = f"完成 {result['successful_shards']}/{result['total_shards']} 批，保存 {result['total_tickers_collected']} 条报价"
        if result["failed_shards"]:
            first = result["errors"][0] if result["errors"] else "原因未记录"
            return 200, {
                "status": "partial",
                "message": f"全市场报价没有全部更新：{done}，{result['failed_shards']} 批失败（{first}）",
                "data": result,
            }
        return 200, {"status": "success", "message": f"全市场报价更新完成：{done}", "data": result}

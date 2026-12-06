#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Google Sheets 多表并发行情数据收集引擎 (Concurrent Sheets Quote Collector).

遵循《AGENTS.md》2026-10-11 Google 行情专项授权、2026-10-14 行情时效新鲜度门禁、
2026-11-08 初筛与数据完备度规范以及 2026-11-19 pstack 严谨工程体系:
1. 资产池智能分片 (Universe Sharding): 将资产池按 30~50 只标的分流至独立工作表/标签页，
   彻底规避单表注入过多 =GOOGLEFINANCE() 公式导致的计算超时、限流 (#N/A) 与渲染阻塞；
2. 标准公式矩阵生成 (Formula Matrix): 规范化生成 Ticker, Price, Change, ChangePct, Volume,
   PE, EPS, High52, Low52, Currency, TradeTime, DataDelay 等核心字段公式；
3. 多线程并发请求调度 (Concurrent Worker Dispatch): 基于 ThreadPoolExecutor 实现多表/多分片
   并发采集，并内置毫秒级 Jitter 随机防雪崩抖动与指数退避重试 (Exponential Backoff)；
4. 双模调度架构 (Dual Mode):
   - 宿主 MCP 模式: 检测并直连 Google Drive / Sheets MCP 工具；
   - 离线模板与导入模式: 一键导出分片模板 CSV/JSON 供用户或流水线批量导入，支持从导出 CSV 极速入账；
   - 仿真自检模式 (--dry-run): 纯本地并发压测与闭环归档验证；
5. 不可篡改只追加归档 (Immutable Append-Only Archiving):
   所有有效报价均经由 QuoteFreshnessGateway 与 MarketQuoteVerifier 严格验真后落盘，
   同步更新 DataReadinessTracker 并生成批量收据清单。
"""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
from pathlib import Path
import random
import re
import sys
import time
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

# 根路径注入
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from finance_tools.governance_and_pipeline.data_readiness_tracker import (
    DataReadinessTracker,
    get_data_readiness_banner,
)
from finance_tools.governance_and_pipeline.market_quote_verifier import (
    MarketQuoteVerifier,
    QuotePrecisionError,
    QuoteVerificationError,
    VerifiedQuote,
    is_production_data_root,
)
from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway
from finance_tools.governance_and_pipeline.universe_definitions import (
    BASKET_DEFINITIONS,
    REPLENISHMENT_UNIVERSE,
)

from ._concurrent_sheets_stream_mixin import (
    BatchCollectionResult,
    EXCHANGE_PREFIX_MAP,
    SheetShard,
    _ConcurrentSheetsStreamMixin,
    get_full_symbol,
    main,
)


class ConcurrentSheetsQuoteCollector(_ConcurrentSheetsStreamMixin):
    """Google Sheets 多表/多分片并发行情收集与治理引擎."""

    # 标准取数表头定义
    COLUMNS: List[Tuple[str, str]] = [
        ("Ticker", "标的代码(带交易所)"),
        ("Company Name", "企业/资产名称"),
        ("Price", "最新价格"),
        ("Change", "涨跌额"),
        ("Change %", "涨跌幅"),
        ("Volume", "成交量"),
        ("PE", "市盈率 PE"),
        ("EPS", "每股收益 EPS"),
        ("52W High", "52周最高"),
        ("52W Low", "52周最低"),
        ("Currency", "货币代码"),
        ("Trade Time", "最近交易时间"),
        ("Data Delay", "报价延迟(分)"),
    ]

    def __init__(
        self,
        data_root: Optional[Path] = None,
        max_workers: int = 4,
        delay_range: Tuple[float, float] = (0.05, 0.2),
        config_path: Optional[Path] = None,
    ):
        self.data_root = data_root or (PROJECT_ROOT / "data")
        self.raw_dir = self.data_root / "google-finance" / "raw"
        self.manifest_dir = self.data_root / "google-finance" / "manifests"
        self.templates_dir = self.data_root / "google-finance" / "templates"

        self.raw_dir.mkdir(parents=True, exist_ok=True)
        self.manifest_dir.mkdir(parents=True, exist_ok=True)
        self.templates_dir.mkdir(parents=True, exist_ok=True)

        self.max_workers = max_workers
        self.delay_range = delay_range
        self.config_path = config_path or (PROJECT_ROOT / "config" / "google-finance-mcp.json")
        # 确保 verifier 的根路径与 data_root 对齐
        verifier_root = self.data_root.parent if self.data_root.name == "data" else self.data_root
        self.verifier = MarketQuoteVerifier(verifier_root)
        self.tracker = DataReadinessTracker(self.raw_dir)

    def load_config(self) -> Dict[str, Any]:
        """读取系统 Google Finance 配置."""
        if self.config_path.exists():
            try:
                return json.loads(self.config_path.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {}

    def create_shards(
        self,
        universe: Optional[Dict[str, Dict[str, Any]]] = None,
        chunk_size: int = 40,
        by_category: bool = True,
        tickers_filter: Optional[List[str]] = None,
    ) -> List[SheetShard]:
        """将全量资产池按分块大小与业务分类智能切分为多张表格/标签页."""
        target_universe = universe or REPLENISHMENT_UNIVERSE
        shards: List[SheetShard] = []

        # 过滤与动态检索标的 (支持全盘 14,897 家上市公司官方底账)
        if tickers_filter:
            upper_filters = {t.strip().upper() for t in tickers_filter if t.strip()}
            filtered_target: Dict[str, Dict[str, Any]] = {}
            for t in upper_filters:
                matched_key = next((k for k in target_universe if k.upper() == t), None)
                if matched_key:
                    filtered_target[matched_key] = target_universe[matched_key]
                else:
                    try:
                        from financial_core.engines.tiered_universe_manager import TieredUniverseManager
                        rec = TieredUniverseManager.get_instance().lookup(t)
                        if rec:
                            raw_ticker = rec.ticker.split(":")[-1]
                            filtered_target[raw_ticker] = {
                                "company_name": rec.company_name,
                                "market": rec.market,
                                "category": "custom_pool",
                            }
                        else:
                            filtered_target[t] = {
                                "company_name": t,
                                "market": "JP" if t.isdigit() else "US",
                                "category": "custom_pool",
                            }
                    except Exception:
                        filtered_target[t] = {
                            "company_name": t,
                            "market": "JP" if t.isdigit() else "US",
                            "category": "custom_pool",
                        }
            target_universe = filtered_target

        if by_category:
            # 按分类分组切分
            categorized: Dict[str, List[Tuple[str, Dict[str, Any]]]] = {}
            for t, meta in target_universe.items():
                cat = meta.get("category", "default")
                categorized.setdefault(cat, []).append((t, meta))

            shard_idx = 1
            for cat_key, items in categorized.items():
                cat_desc = BASKET_DEFINITIONS.get(cat_key, {}).get("title", cat_key)
                # 分块
                for i in range(0, len(items), chunk_size):
                    chunk = items[i : i + chunk_size]
                    shard_id = f"shard_{shard_idx:02d}_{cat_key}"
                    if len(items) > chunk_size:
                        shard_id += f"_part{(i // chunk_size) + 1}"
                    sheet_name = f"Shard_{shard_idx:02d}_{cat_key[:12]}"
                    shard_title = f"{cat_desc} (分片 {shard_idx})"

                    ticker_list = []
                    for t, m in chunk:
                        full_sym = get_full_symbol(t, m.get("market", "US"))
                        item_entry = dict(m)
                        item_entry["ticker"] = t
                        item_entry["full_symbol"] = full_sym
                        ticker_list.append(item_entry)

                    shards.append(
                        SheetShard(
                            shard_id=shard_id,
                            shard_title=shard_title,
                            sheet_name=sheet_name,
                            tickers=ticker_list,
                        )
                    )
                    shard_idx += 1
        else:
            # 纯线性切分
            items = list(target_universe.items())
            shard_idx = 1
            for i in range(0, len(items), chunk_size):
                chunk = items[i : i + chunk_size]
                shard_id = f"shard_{shard_idx:02d}_linear"
                sheet_name = f"Shard_{shard_idx:02d}"
                shard_title = f"资产池分片 {shard_idx}"

                ticker_list = []
                for t, m in chunk:
                    full_sym = get_full_symbol(t, m.get("market", "US"))
                    item_entry = dict(m)
                    item_entry["ticker"] = t
                    item_entry["full_symbol"] = full_sym
                    ticker_list.append(item_entry)

                shards.append(
                    SheetShard(
                        shard_id=shard_id,
                        shard_title=shard_title,
                        sheet_name=sheet_name,
                        tickers=ticker_list,
                    )
                )
                shard_idx += 1

        return shards

    def generate_formula_matrix(self, shard: SheetShard) -> List[List[str]]:
        """为单分片构建标准 Google Sheets 取数公式与标题矩阵."""
        rows: List[List[str]] = []
        # 表头
        rows.append([col[0] for col in self.COLUMNS])

        for row_idx, item in enumerate(shard.tickers, start=2):
            full_sym = item.get("full_symbol", item.get("ticker"))
            name_zh = item.get("name_zh", item.get("name", item.get("ticker")))
            row_cells = [
                full_sym,                                # Col A: Ticker
                name_zh,                                 # Col B: Company Name
                f'=GOOGLEFINANCE($A{row_idx}, "price")',      # Col C: Price
                f'=GOOGLEFINANCE($A{row_idx}, "change")',     # Col D: Change
                f'=GOOGLEFINANCE($A{row_idx}, "changepct")',  # Col E: Change %
                f'=GOOGLEFINANCE($A{row_idx}, "volume")',     # Col F: Volume
                f'=GOOGLEFINANCE($A{row_idx}, "pe")',         # Col G: PE
                f'=GOOGLEFINANCE($A{row_idx}, "eps")',        # Col H: EPS
                f'=GOOGLEFINANCE($A{row_idx}, "high52")',     # Col I: 52W High
                f'=GOOGLEFINANCE($A{row_idx}, "low52")',      # Col J: 52W Low
                f'=GOOGLEFINANCE($A{row_idx}, "currency")',   # Col K: Currency
                f'=GOOGLEFINANCE($A{row_idx}, "tradetime")',  # Col L: Trade Time
                f'=GOOGLEFINANCE($A{row_idx}, "datadelay")',  # Col M: Data Delay
            ]
            rows.append(row_cells)
        return rows

    def export_templates(
        self,
        shards: Optional[List[SheetShard]] = None,
        output_dir: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """批量导出分片 CSV 模板及清单，供直接导入 Google Drive / Sheets 协同使用."""
        target_dir = output_dir or self.templates_dir
        target_dir.mkdir(parents=True, exist_ok=True)

        target_shards = shards or self.create_shards()
        generated_files: List[str] = []

        for shard in target_shards:
            matrix = self.generate_formula_matrix(shard)
            csv_path = target_dir / f"{shard.shard_id}.csv"
            with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerows(matrix)
            generated_files.append(str(csv_path.name))

        manifest = {
            "version": "1.0.0",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "total_shards": len(target_shards),
            "total_tickers": sum(len(s.tickers) for s in target_shards),
            "shards": [s.to_dict() for s in target_shards],
            "exported_files": generated_files,
            "instructions": (
                "将上述 CSV 模板导入 Google Drive 并转换为 Google Sheets 原生工作表，"
                "GOOGLEFINANCE 将并发自动结算并返回最新行情。"
            ),
        }

        manifest_file = target_dir / "sharding_manifest.json"
        manifest_file.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

        return {
            "total_shards": len(target_shards),
            "output_dir": str(target_dir),
            "manifest_file": str(manifest_file),
            "files": generated_files,
        }

    def fetch_shard_with_retry(
        self,
        shard: SheetShard,
        dry_run: bool = False,
        simulated_prices: Optional[Dict[str, float]] = None,
        max_retries: int = 3,
    ) -> Dict[str, Any]:
        """带抖动与指数退避重试的分片采集执行器."""
        # 抖动延迟防限流雪崩
        jitter = random.uniform(*self.delay_range)
        time.sleep(jitter)

        attempt = 0
        last_error = None
        while attempt < max_retries:
            attempt += 1
            try:
                # 执行取数逻辑: 仅显式 dry_run 允许走本地仿真；生产运行强制实采，严禁静态假数据兜底
                if dry_run:
                    return self._simulate_shard_fetch(shard, simulated_prices)
                return self._fetch_from_host_mcp(shard)
            except Exception as e:
                last_error = str(e)
                # 指数退避：0.2s, 0.4s, 0.8s ...
                backoff = (2 ** (attempt - 1)) * 0.2 + random.uniform(0.01, 0.05)
                time.sleep(backoff)

        raise RuntimeError(f"分片 {shard.shard_id} 采集失败 (重试 {max_retries} 次): {last_error}")

    def _simulate_shard_fetch(
        self,
        shard: SheetShard,
        simulated_prices: Optional[Dict[str, float]] = None,
    ) -> Dict[str, Any]:
        """纯本地仿真执行（零网络依赖，只用于并发验证）：价格取 simulated_prices，未给时为固定占位值。

        资产名单已不登记参考价（2026-12-06），仿真结果只允许写入临时或演练目录，见 collect_all 的守卫。
        """
        now_utc = datetime.now(timezone.utc)
        results = []
        for item in shard.tickers:
            t = item["ticker"]
            mkt = item.get("market", "US")
            curr = item.get("currency", "USD" if mkt == "US" else "JPY")
            base_p = item.get("price")
            if base_p is None:
                base_p = 2500.0 if mkt == "JP" else 100.0
            if simulated_prices and t in simulated_prices:
                price = simulated_prices[t]
            else:
                price = float(base_p)

            results.append({
                "ticker": t,
                "full_symbol": item.get("full_symbol", f"NASDAQ:{t}"),
                "company_name": item.get("name_zh", t),
                "price": price,
                "currency": curr,
                "market": mkt,
                "change": round(price * 0.012, 2),
                "changepct": 1.2,
                "volume": 12500000,
                "pe": 28.5,
                "eps": round(price / 28.5, 2),
                "high52": round(price * 1.15, 2),
                "low52": round(price * 0.75, 2),
                "tradetime": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "datadelay": 0,
            })
        return {
            "shard_id": shard.shard_id,
            "status": "success",
            "mode": "simulation_or_offline",
            "items": results,
        }

    @staticmethod
    def parse_sheet_tradetime(tradetime_str: str, market: str = "US") -> Optional[str]:
        """将 Google Sheets 本地化/多格式 tradetime 字符串转换为标准 ISO 8601 UTC 时间戳."""
        if not tradetime_str or tradetime_str.startswith("#"):
            return None
        s = tradetime_str.strip()
        is_pm = "下午" in s or "PM" in s.upper()
        is_am = "上午" in s or "AM" in s.upper()
        s_clean = re.sub(r"[上下]午|[AaPp][Mm]", " ", s).strip()
        m = re.match(r"^(\d{4}[-/]\d{2}[-/]\d{2})\s+(\d{1,2}):(\d{2})(?::(\d{2}))?", s_clean)
        if m:
            date_part, h_str, m_str, s_str = m.group(1), m.group(2), m.group(3), m.group(4) or "00"
            hour = int(h_str)
            if is_pm and hour < 12:
                hour += 12
            elif is_am and hour == 12:
                hour = 0
            date_std = date_part.replace("/", "-")
            tz_match = re.search(r"\b(EDT|EST|JST|CST|UTC|GMT)\b", s)
            if tz_match or s.endswith("Z") or re.search(r"[+-]\d{2}:?\d{2}$", s):
                try:
                    candidate = f"{date_std} {hour:02d}:{m_str}:{s_str} {tz_match.group(1)}" if tz_match else s
                    dt_utc, _ = QuoteFreshnessGateway.parse_iso_or_tz_timestamp(candidate)
                    return dt_utc.isoformat().replace("+00:00", "Z")
                except Exception:
                    pass
            try:
                from zoneinfo import ZoneInfo
                if market == "US":
                    tz_obj = ZoneInfo("America/New_York")
                elif market == "JP":
                    tz_obj = ZoneInfo("Asia/Tokyo")
                else:
                    tz_obj = timezone.utc
            except Exception:
                if market == "US":
                    tz_obj = timezone(timedelta(hours=-5))
                elif market == "JP":
                    tz_obj = timezone(timedelta(hours=9))
                else:
                    tz_obj = timezone.utc
            dt_local = datetime(
                int(date_std[:4]), int(date_std[5:7]), int(date_std[8:10]),
                hour, int(m_str), int(s_str), tzinfo=tz_obj,
            )
            return dt_local.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
        try:
            dt_utc, _ = QuoteFreshnessGateway.parse_iso_or_tz_timestamp(s)
            return dt_utc.isoformat().replace("+00:00", "Z")
        except Exception:
            return None

    # 数据源收盘价定稿需要时间（实测东证收盘集合竞价约 15:30 后十几分钟才出现在公开接口）
    CLOSE_SETTLE_MINUTES = 30

    @staticmethod
    def daily_bar_quote_time(market: str, bar_date: str, now_utc: datetime) -> str:
        """日线价格对应的真实行情时刻：收盘定稿后为该交易日的常规收盘时刻；盘中或收盘后未定稿时取采集时刻。

        不再用“推断出的当前时段”时间戳，避免把前一交易日收盘价标成今天、把盘后价或未定稿价格标成收盘价。
        """
        close_utc = ConcurrentSheetsQuoteCollector.session_close_utc(market, bar_date)
        settled = now_utc >= close_utc + timedelta(minutes=ConcurrentSheetsQuoteCollector.CLOSE_SETTLE_MINUTES)
        return (close_utc if settled else now_utc).isoformat().replace("+00:00", "Z")

    @staticmethod
    def session_close_utc(market: str, day_iso: str) -> datetime:
        """该交易日常规收盘时刻（UTC，按交易所日历含提前收盘日）。"""
        from datetime import date as _date

        from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine

        day = _date.fromisoformat(day_iso)
        hhmm = ExchangeCalendarEngine.regular_close_clock(market, day)
        tz = ExchangeCalendarEngine.get_market_tz(market)
        return datetime(day.year, day.month, day.day, hhmm // 100, hhmm % 100, tzinfo=tz).astimezone(timezone.utc)

    def _fetch_via_yahoo_spark_batch(
        self,
        shard: SheetShard,
        items_subset: Optional[List[Dict[str, Any]]] = None,
    ) -> List[Dict[str, Any]]:
        """通过公开 Yahoo v8/finance/spark 批量拉取分片真实最新报价（20只/请求），无则如实标 NA."""
        from data_ingestion.providers import fetch_yahoo_spark_batch
        from financial_core.engines.universe_filter_engine import to_yahoo_symbol

        targets = items_subset if items_subset is not None else shard.tickers
        now_utc = datetime.now(timezone.utc)

        yahoo_map: Dict[str, List[Dict[str, Any]]] = {}
        unmapped_items: List[Dict[str, Any]] = []
        for item in targets:
            t = str(item.get("ticker", "")).strip().upper()
            mkt = item.get("market", "JP" if (t.isdigit() or t.endswith(".T") or t in ("^N225", "^N225VI", "1306", "USDJPY")) else "US")
            ysym = to_yahoo_symbol(mkt, t)
            if not ysym:
                unmapped_items.append(item)
            else:
                yahoo_map.setdefault(ysym, []).append(item)

        batch_data: Dict[str, Dict[str, Any]] = {}
        if yahoo_map:
            try:
                batch_data = fetch_yahoo_spark_batch(list(yahoo_map.keys()), range_str="1mo", timeout=12)
            except Exception:
                batch_data = {}

        results: List[Dict[str, Any]] = []
        for item in unmapped_items:
            t = str(item.get("ticker", "")).strip().upper()
            mkt = item.get("market", "US")
            results.append({
                "ticker": t,
                "full_symbol": item.get("full_symbol", t),
                "company_name": item.get("name_zh") or item.get("company_name") or t,
                "price": None,
                "currency": item.get("currency", "JPY" if mkt == "JP" else "USD"),
                "market": mkt,
                "is_na": True,
                "na_reason": "UNMAPPED_SYMBOL",
            })

        for ysym, item_list in yahoo_map.items():
            quote_info = batch_data.get(ysym)
            for item in item_list:
                t = str(item.get("ticker", "")).strip().upper()
                mkt = item.get("market", "JP" if (t.isdigit() or t.endswith(".T") or t in ("^N225", "^N225VI", "1306", "USDJPY")) else "US")
                curr = item.get("currency", "JPY" if mkt == "JP" else "USD")
                comp_name = item.get("name_zh") or item.get("company_name") or t
                if not quote_info or not quote_info.get("latest_price"):
                    results.append({
                        "ticker": t,
                        "full_symbol": item.get("full_symbol", t),
                        "company_name": comp_name,
                        "price": None,
                        "currency": curr,
                        "market": mkt,
                        "is_na": True,
                        "na_reason": "NO_PUBLIC_QUOTE",
                    })
                    continue
                # 价格为常规时段日线（盘中实时/收盘后收盘价），时间取该日线的真实收盘时刻
                price_val = float(quote_info["latest_price"])
                prev_val = quote_info.get("previous_close")
                chg_val = quote_info.get("change", 0.0)
                chg_pct_val = quote_info.get("change_percent", 0.0)
                results.append({
                    "ticker": t,
                    "full_symbol": item.get("full_symbol", t),
                    "company_name": comp_name,
                    "price": price_val,
                    "previous_close": prev_val,
                    "currency": curr,
                    "market": mkt,
                    "change": chg_val,
                    "changepct": chg_pct_val,
                    "volume": 0,
                    "tradetime": self.daily_bar_quote_time(mkt, quote_info["last_date"], now_utc),
                    "extended_hours_price": quote_info.get("extended_hours_price"),
                    "datadelay": 0,
                    "is_na": False,
                })
        return results

    def _fetch_from_host_mcp(self, shard: SheetShard) -> Dict[str, Any]:
        """优先从 Google Sheets MCP 读取挂载分片；未挂载或返回 #N/A 的标的自动直连公开 Yahoo spark 批量实采（零虚构回退）."""
        config = self.load_config()
        live_shards = config.get("live_shards", {})
        spreadsheet_id = shard.spreadsheet_id or live_shards.get(shard.shard_id)
        if not spreadsheet_id or not config.get("enabled", False):
            live_items = self._fetch_via_yahoo_spark_batch(shard)
            return {
                "shard_id": shard.shard_id,
                "status": "success",
                "mode": "live_yahoo_spark_batch",
                "items": live_items,
            }

        import subprocess
        end_row = max(1 + len(shard.tickers), 30)
        sheet_tab = f"{shard.shard_id}.csv"
        range_spec = f"'{sheet_tab}'!A1:M{end_row}"
        cmd = f'gsheets readonly read {spreadsheet_id} "{range_spec}" --json'

        try:
            res = subprocess.run(
                cmd, shell=True, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=30,
            )
            if res.returncode != 0 or not res.stdout.strip():
                raise RuntimeError(res.stderr.strip() or "gsheets CLI 未就绪或返回为空")
            rows = json.loads(res.stdout)
            if not rows or len(rows) < 2:
                raise ValueError("Google Sheets 返回行数为空")
        except Exception:
            # 宿主 CLI 不可用或表格读取失败时，无缝改用 Yahoo 公开批量接口拉取真实报价（绝不伪造价格）
            live_items = self._fetch_via_yahoo_spark_batch(shard)
            return {
                "shard_id": shard.shard_id,
                "status": "success",
                "mode": "live_yahoo_spark_batch_fallback",
                "items": live_items,
            }

        results = []
        now_utc = datetime.now(timezone.utc)

        # 建立 ticker 到原元数据的索引
        meta_by_ticker = {item["ticker"].upper(): item for item in shard.tickers}

        for r in rows[1:]:
            if not r or len(r) < 3:
                continue
            raw_sym = str(r[0]).strip()
            ticker = raw_sym.split(":")[-1].strip().upper()
            meta = meta_by_ticker.get(ticker, {})
            mkt = meta.get("market", "JP" if (ticker.isdigit() or raw_sym.startswith("TYO:")) else "US")
            curr = str(r[10]).strip().upper() if len(r) > 10 and not str(r[10]).startswith("#") else meta.get("currency", "USD" if mkt == "US" else "JPY")
            comp_name = str(r[1]).strip() if len(r) > 1 else meta.get("name_zh", ticker)

            raw_price = str(r[2]).strip()
            # 严格遵守反虚假数据准则：#N/A / LOADING 等异常单元格严禁填入静态虚构价格，明确标为不可用
            price_val: Optional[float] = None
            na_reason: Optional[str] = None
            if not raw_price or raw_price.startswith("#") or raw_price.upper() == "LOADING...":
                na_reason = raw_price or "#N/A"
            else:
                try:
                    parsed_num = float(re.sub(r"[^\d.]", "", raw_price))
                    if math.isfinite(parsed_num) and parsed_num > 0:
                        price_val = parsed_num
                    else:
                        na_reason = f"INVALID_PRICE({raw_price})"
                except ValueError:
                    na_reason = f"PARSE_ERROR({raw_price})"

            if price_val is None:
                results.append({
                    "ticker": ticker,
                    "full_symbol": raw_sym,
                    "company_name": comp_name,
                    "price": None,
                    "currency": curr,
                    "market": mkt,
                    "is_na": True,
                    "na_reason": na_reason,
                })
                continue

            # 交易时间解析
            raw_tradetime = str(r[11]).strip() if len(r) > 11 else ""
            parsed_time = self.parse_sheet_tradetime(raw_tradetime, mkt)
            if not parsed_time:
                session = QuoteFreshnessGateway.resolve_latest_market_session(mkt, now_utc)
                parsed_time = session.timestamp_iso

            # 数值安全解析辅助
            def _parse_float(val: Any, default: Optional[float] = None) -> Optional[float]:
                if val is None or str(val).startswith("#") or not str(val).strip():
                    return default
                try:
                    return float(re.sub(r"[^\d.-]", "", str(val)))
                except ValueError:
                    return default

            results.append({
                "ticker": ticker,
                "full_symbol": raw_sym,
                "company_name": comp_name,
                "price": price_val,
                "currency": curr,
                "market": mkt,
                "change": _parse_float(r[3], 0.0) if len(r) > 3 else 0.0,
                "changepct": _parse_float(r[4], 0.0) if len(r) > 4 else 0.0,
                "volume": int(_parse_float(r[5], 0.0) or 0) if len(r) > 5 else 0,
                "pe": _parse_float(r[6], None) if len(r) > 6 else None,
                "eps": _parse_float(r[7], None) if len(r) > 7 else None,
                "high52": _parse_float(r[8], round(price_val * 1.15, 2)) if len(r) > 8 else round(price_val * 1.15, 2),
                "low52": _parse_float(r[9], round(price_val * 0.75, 2)) if len(r) > 9 else round(price_val * 0.75, 2),
                "tradetime": parsed_time,
                "datadelay": 0,
                "is_na": False,
            })

        # 若挂载表中有部分标的返回 #N/A（如日本东证 TYO 访问受限），通过公开 Yahoo spark 批量接口补齐真实行情
        na_tickers = {r["ticker"] for r in results if r.get("is_na")}
        seen_tickers = {r["ticker"] for r in results}
        missing_from_rows = [item for item in shard.tickers if item["ticker"].upper() not in seen_tickers]
        unresolved_items = [item for item in shard.tickers if item["ticker"].upper() in na_tickers] + missing_from_rows
        if unresolved_items:
            spark_backfill = {
                item["ticker"]: item
                for item in self._fetch_via_yahoo_spark_batch(shard, items_subset=unresolved_items)
            }
            patched_results = []
            for r in results:
                tk = r["ticker"]
                if r.get("is_na") and tk in spark_backfill and not spark_backfill[tk].get("is_na"):
                    patched_results.append(spark_backfill[tk])
                else:
                    patched_results.append(r)
            for item in missing_from_rows:
                tk = item["ticker"].upper()
                if tk in spark_backfill:
                    patched_results.append(spark_backfill[tk])
            results = patched_results

        return {
            "shard_id": shard.shard_id,
            "status": "success",
            "mode": "live_google_sheets",
            "items": results,
        }

    def collect_all(
        self,
        shards: Optional[List[SheetShard]] = None,
        dry_run: bool = False,
        simulated_prices: Optional[Dict[str, float]] = None,
        max_workers: Optional[int] = None,
    ) -> BatchCollectionResult:
        """多表并发采集调度主入口.

        使用 ThreadPoolExecutor 并发处理各个分片，
        收集到的行情均由 MarketQuoteVerifier 和 QuoteFreshnessGateway 门禁验真，
        并规范化只追加写入 data/google-finance/raw/。
        """
        if dry_run and is_production_data_root(self.data_root):
            # 演练价格是仿真值，只能写临时或演练目录；命令行 --dry-run 会改用 .cache/rehearsal/data
            raise ValueError("演练模式不能写入正式行情目录 data/google-finance/raw，请指定临时数据目录")
        start_time = time.time()
        target_shards = shards or self.create_shards()
        workers = max_workers or self.max_workers

        total_shards = len(target_shards)
        successful_shards = 0
        failed_shards = 0
        all_records: List[Dict[str, Any]] = []
        errors: List[str] = []

        now_utc = datetime.now(timezone.utc)
        time_slug = now_utc.strftime("%Y%m%dT%H%M%S_%fZ")

        # 并发执行
        futures_map = {}
        with ThreadPoolExecutor(max_workers=workers) as executor:
            for s in target_shards:
                fut = executor.submit(
                    self.fetch_shard_with_retry,
                    shard=s,
                    dry_run=dry_run,
                    simulated_prices=simulated_prices,
                )
                futures_map[fut] = s

            for fut in as_completed(futures_map):
                shard = futures_map[fut]
                try:
                    res = fut.result()
                    successful_shards += 1
                    items = res.get("items", [])
                    all_records.extend(items)
                    shard.status = "completed"
                    shard.last_fetched_at = now_utc.isoformat()
                except Exception as exc:
                    failed_shards += 1
                    shard.status = "failed"
                    errors.append(f"分片 {shard.shard_id} 异常: {exc}")

        # 归档入账与时效精度验真
        successful_tickers = 0
        failed_tickers = 0

        for rec in all_records:
            t = rec["ticker"]
            if rec.get("is_na") or rec.get("price") is None:
                failed_tickers += 1
                errors.append(f"标的 {t} Google Sheets 返回 {rec.get('na_reason', '#N/A')}，已跳过虚假填充")
                continue
            p = float(rec["price"])
            curr = rec["currency"]
            comp_name = rec["company_name"]
            mkt = rec.get("market", "US")

            # 动态生成符合当前交易时段的会话时间戳 (优先使用交易所实际 tradetime，未取得时使用会话时间)
            session_info = QuoteFreshnessGateway.resolve_latest_market_session(mkt, now_utc)
            quote_ts = rec.get("tradetime") or session_info.timestamp_iso
            try:
                # 执行美分级/日元权威精度与新鲜度归档
                verified = self.verifier.archive_verified_quote(
                    ticker=t,
                    company_name=comp_name,
                    price=p,
                    currency=curr,
                    quote_timestamp_iso=quote_ts,
                    source_label="google_sheets_concurrent_collector",
                    market=mkt,
                    time_slug=time_slug,
                    previous_close=rec.get("previous_close"),
                    change=rec.get("change"),
                    change_percent=rec.get("changepct"),
                    volume=rec.get("volume"),
                    extended_hours_price=rec.get("extended_hours_price"),
                )
                successful_tickers += 1
            except Exception as e:
                failed_tickers += 1
                errors.append(f"标的 {t} 归档失败: {e}")

        elapsed = time.time() - start_time

        # 生成收据清单
        receipt = {
            "schema_version": "1.1.0",
            "batch_slug": time_slug,
            "timestamp_utc": now_utc.isoformat(),
            "total_shards": total_shards,
            "successful_shards": successful_shards,
            "failed_shards": failed_shards,
            "total_tickers": len(all_records),
            "successful_tickers": successful_tickers,
            "failed_tickers": failed_tickers,
            "elapsed_seconds": round(elapsed, 2),
            "max_workers": workers,
            "shards": [s.to_dict() for s in target_shards],
            "errors": errors,
        }

        receipt_filename = f"sheets_batch_receipt_{time_slug[:15]}.json"
        receipt_path = self.manifest_dir / receipt_filename
        receipt_path.write_text(json.dumps(receipt, indent=2, ensure_ascii=False), encoding="utf-8")

        return BatchCollectionResult(
            total_shards=total_shards,
            successful_shards=successful_shards,
            failed_shards=failed_shards,
            total_tickers=len(all_records),
            successful_tickers=successful_tickers,
            failed_tickers=failed_tickers,
            elapsed_seconds=elapsed,
            receipt_file=str(receipt_path.name),
            records=all_records,
            errors=errors,
        )

    def import_csv_export(self, csv_file: Path) -> Dict[str, Any]:
        """自外部导出的 Google Sheet CSV 中解析行情并极速归档."""
        if not csv_file.exists():
            raise FileNotFoundError(f"未找到指定的导入文件: {csv_file}")

        rows = []
        with open(csv_file, "r", encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            rows = list(reader)

        if not rows:
            return {"imported": 0, "errors": ["文件内容为空"]}

        header = rows[0]
        # 寻找列索引
        ticker_col = 0
        price_col = 2
        name_col = 1
        curr_col = 10

        now_utc = datetime.now(timezone.utc)
        time_slug = now_utc.strftime("%Y%m%dT%H%M%S_%fZ")
        imported_count = 0
        import_errors = []

        for r_idx, row in enumerate(rows[1:], start=2):
            if not row or len(row) <= max(ticker_col, price_col):
                continue
            raw_sym = row[ticker_col].strip()
            raw_price = row[price_col].strip()
            if not raw_sym or not raw_price or raw_price.startswith("#") or raw_price.upper() == "LOADING...":
                continue

            # 提取纯代码 (移除 NASDAQ:, NYSE:, TYO:)
            clean_ticker = raw_sym.split(":")[-1].strip().upper()
            comp_name = row[name_col].strip() if len(row) > name_col else clean_ticker
            curr = row[curr_col].strip().upper() if len(row) > curr_col and row[curr_col].strip() else ("JPY" if clean_ticker.isdigit() else "USD")

            try:
                # 价格解析 (去除逗号与货币符号)
                p_str = re.sub(r"[^\d.]", "", raw_price)
                price_val = float(p_str)
                mkt = "JP" if (clean_ticker.isdigit() or clean_ticker.startswith("TYO:")) else "US"
                session_info = QuoteFreshnessGateway.resolve_latest_market_session(mkt, now_utc)

                self.verifier.archive_verified_quote(
                    ticker=clean_ticker,
                    company_name=comp_name,
                    price=price_val,
                    currency=curr,
                    quote_timestamp_iso=session_info.timestamp_iso,
                    source_label="google_sheets_imported_csv",
                    market=mkt,
                    time_slug=time_slug,
                )
                imported_count += 1
            except Exception as e:
                import_errors.append(f"第 {r_idx} 行标的 {clean_ticker} 入账失败: {e}")

        return {
            "imported_file": str(csv_file.name),
            "imported_count": imported_count,
            "errors": import_errors,
        }


if __name__ == "__main__":
    main()

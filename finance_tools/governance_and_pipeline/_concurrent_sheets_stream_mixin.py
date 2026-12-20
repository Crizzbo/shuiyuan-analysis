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
)
from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway
from finance_tools.governance_and_pipeline.universe_definitions import (
    BASKET_DEFINITIONS,
    REPLENISHMENT_UNIVERSE,
)

# 标的交易所前缀映射字典 (确保 GOOGLEFINANCE 函数准确解析交易所并避免重名冲突)
EXCHANGE_PREFIX_MAP: Dict[str, str] = {
    # 核心 ETF (NYSE ARCA / NASDAQ)
    "SPY": "NYSEARCA:SPY",
    "QQQ": "NASDAQ:QQQ",
    "DIA": "NYSEARCA:DIA",
    "IWM": "NYSEARCA:IWM",
    "SMH": "NASDAQ:SMH",
    "XLK": "NYSEARCA:XLK",
    "XLE": "NYSEARCA:XLE",
    "XBI": "NYSEARCA:XBI",
    "SCHD": "NYSEARCA:SCHD",
    "VIG": "NYSEARCA:VIG",
    "TLT": "NASDAQ:TLT",
    "IEF": "NASDAQ:IEF",
    "HYG": "NYSEARCA:HYG",
    "GLD": "NYSEARCA:GLD",
    "IAU": "NYSEARCA:IAU",
    "SLV": "NYSEARCA:SLV",
    "GDX": "NYSEARCA:GDX",
    # 日股标的 (东证交易所 TYO)
    "1306": "TYO:1306",
    "8035": "TYO:8035",
    "6857": "TYO:6857",
    "9984": "TYO:9984",
    "7203": "TYO:7203",
    "6501": "TYO:6501",
    "7974": "TYO:7974",
    # 贵金属与矿业
    "NEM": "NYSE:NEM",
    "GOLD": "NYSE:GOLD",
    "AEM": "NYSE:AEM",
    "WPM": "NYSE:WPM",
    # 科技与 AI 巨头
    "NVDA": "NASDAQ:NVDA",
    "AMD": "NASDAQ:AMD",
    "TSM": "NYSE:TSM",
    "AVGO": "NASDAQ:AVGO",
    "MSFT": "NASDAQ:MSFT",
    "GOOGL": "NASDAQ:GOOGL",
    "META": "NASDAQ:META",
    "AAPL": "NASDAQ:AAPL",
    "AMZN": "NASDAQ:AMZN",
    "TSLA": "NASDAQ:TSLA",
    "STX": "NASDAQ:STX",
    "PLTR": "NASDAQ:PLTR",
    "IREN": "NASDAQ:IREN",
    # 成长新星
    "ARM": "NASDAQ:ARM",
    "VRT": "NYSE:VRT",
    "CRWD": "NASDAQ:CRWD",
    "NET": "NYSE:NET",
    "DDOG": "NASDAQ:DDOG",
    "MSTR": "NASDAQ:MSTR",
    "ASTS": "NASDAQ:ASTS",
    "JOBY": "NYSE:JOBY",
    "RKLB": "NASDAQ:RKLB",
    "MELI": "NASDAQ:MELI",
    "IONQ": "NYSE:IONQ",
    "RDDT": "NYSE:RDDT",
    "CAVA": "NYSE:CAVA",
    "DUOL": "NASDAQ:DUOL",
    # 蓝筹与防御
    "LLY": "NYSE:LLY",
    "RXRX": "NASDAQ:RXRX",
    "INTU": "NASDAQ:INTU",
    "BABA": "NYSE:BABA",
    "PDD": "NASDAQ:PDD",
    "TCOM": "NASDAQ:TCOM",
    "NTES": "NASDAQ:NTES",
    "BRK.B": "NYSE:BRK.B",
}


def get_full_symbol(ticker: str, market: str = "US") -> str:
    """获取带交易所限定前缀的完整代码，支持日股与美股."""
    t_clean = ticker.strip().upper()
    if t_clean in EXCHANGE_PREFIX_MAP:
        return EXCHANGE_PREFIX_MAP[t_clean]
    if market == "JP" or QuoteFreshnessGateway.is_jp_stock_code(t_clean):
        return f"TYO:{t_clean}"
    return f"NASDAQ:{t_clean}"


@dataclass


class SheetShard:
    """分片工作表定义契约."""

    shard_id: str
    shard_title: str
    sheet_name: str
    spreadsheet_id: str = ""
    tickers: List[Dict[str, Any]] = field(default_factory=list)
    range_a1: str = ""
    status: str = "pending"
    last_fetched_at: Optional[str] = None
    item_count: int = 0

    def __post_init__(self):
        if not self.item_count:
            self.item_count = len(self.tickers)
        if not self.range_a1:
            # 默认行范围 (第一行为标题行，第 2 行到 1 + item_count 行为数据行)
            end_row = 1 + max(1, self.item_count)
            self.range_a1 = f"'{self.sheet_name}'!A1:M{end_row}"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "shard_id": self.shard_id,
            "shard_title": self.shard_title,
            "sheet_name": self.sheet_name,
            "spreadsheet_id": self.spreadsheet_id,
            "item_count": len(self.tickers),
            "range_a1": self.range_a1,
            "status": self.status,
            "last_fetched_at": self.last_fetched_at,
            "tickers": [t.get("ticker") for t in self.tickers],
        }


@dataclass
class BatchCollectionResult:
    """多表并发采集全盘执行结果契约."""

    total_shards: int
    successful_shards: int
    failed_shards: int
    total_tickers: int
    successful_tickers: int
    failed_tickers: int
    elapsed_seconds: float
    receipt_file: Optional[str] = None
    records: List[Dict[str, Any]] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_shards": self.total_shards,
            "successful_shards": self.successful_shards,
            "failed_shards": self.failed_shards,
            "total_tickers": self.total_tickers,
            "successful_tickers": self.successful_tickers,
            "failed_tickers": self.failed_tickers,
            "elapsed_seconds": round(self.elapsed_seconds, 2),
            "receipt_file": self.receipt_file,
            "error_count": len(self.errors),
            "errors": self.errors,
        }




class _ConcurrentSheetsStreamMixin:
    """全盘分批流式切片调度与行情归档状态机 Mixin."""

    def get_status_overview(self) -> Dict[str, Any]:
        """获取系统当前分片配置、模板就绪度与底账拉取状态全景."""
        shards = self.create_shards()
        config = self.load_config()
        readiness = self.tracker.inspect_latest_readiness()

        templates_count = len(list(self.templates_dir.glob("*.csv")))
        manifest_exists = (self.templates_dir / "sharding_manifest.json").exists()

        return {
            "total_universe_tickers": len(REPLENISHMENT_UNIVERSE),
            "shards_count": len(shards),
            "shards_breakdown": [s.to_dict() for s in shards],
            "templates_generated": templates_count,
            "manifest_ready": manifest_exists,
            "google_mcp_enabled": config.get("enabled", False),
            "google_mcp_spreadsheet_id": config.get("spreadsheet_id", "未指定"),
            "data_readiness": readiness.to_dict(),
        }

    # =========================================================================
    # Chunk-and-Stream 全盘流式分批并发采集管线 (Option 1)
    # =========================================================================

    def get_stream_checkpoint_path(self) -> Path:
        """获取流式分批采集断点续传检查点文件路径."""
        return self.manifest_dir / "stream_chunk_checkpoint.json"

    def get_stream_chunk_status(self) -> Dict[str, Any]:
        """读取流式分批采集当前全局检查点与进度."""
        cp_path = self.get_stream_checkpoint_path()
        if cp_path.exists():
            try:
                return json.loads(cp_path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:  # 读坏时不静默换成全新状态，否则下次保存会抹掉历史进度
                raise RuntimeError(f"断点文件 {cp_path.name} 读不出来（{exc}）；为免覆盖已有进度已停止，"
                                   "请核对或移走该文件后重跑") from exc

        # 默认全新状态
        chunk_files = sorted(list((PROJECT_ROOT / "data" / "universe" / "chunks").glob("chunk_*.json")))
        total_chunks = max(len(chunk_files), 100)
        return {
            "schema_version": "1.0.0",
            "total_chunks_available": total_chunks,
            "completed_chunks": [],
            "completed_chunks_count": 0,
            "total_tickers_archived": 0,
            "last_run_at": None,
            "last_processed_chunk": 0,
            "next_chunk_to_process": 1,
            "chunk_records": {},
        }

    def _save_stream_chunk_checkpoint(self, checkpoint: Dict[str, Any]) -> None:
        """原子写入流式分批检查点."""
        cp_path = self.get_stream_checkpoint_path()
        cp_path.parent.mkdir(parents=True, exist_ok=True)
        checkpoint["last_run_at"] = datetime.now(timezone.utc).isoformat()
        checkpoint["completed_chunks_count"] = len(checkpoint.get("completed_chunks", []))
        tmp_path = cp_path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(checkpoint, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp_path.replace(cp_path)

    def load_chunk_universe(self, chunk_num: int) -> Dict[str, Dict[str, Any]]:
        """从官方 100 分块文件或全量底账加载指定分块的标的资产池."""
        chunk_file = PROJECT_ROOT / "data" / "universe" / "chunks" / f"chunk_{chunk_num:03d}.json"
        universe: Dict[str, Dict[str, Any]] = {}

        if chunk_file.exists():
            try:
                items = json.loads(chunk_file.read_text(encoding="utf-8"))
                for entry in items:
                    ov = entry.get("overview", {})
                    t = ov.get("ticker")
                    if not t:
                        continue
                    clean_t = t.split(":")[-1].strip().upper()
                    mkt = ov.get("market", "US")
                    name = ov.get("company_name", clean_t)
                    ind_zh = ov.get("industry_name_zh", "")

                    universe[clean_t] = {
                        "ticker": clean_t,
                        "name": name,
                        "company_name": name,
                        "market": mkt,
                        "category": f"chunk_{chunk_num:03d}",
                        "industry": ind_zh,
                        # 资产条目不带参考价：原先把 DCF 公允价或写死的 100 / 2500 当作 price，价格只来自实采行情
                        "price": None,
                        "currency": "USD" if mkt == "US" else "JPY",
                    }
                return universe
            except (OSError, ValueError, AttributeError) as exc:  # 分块文件坏了就停下，不改用另一批股票
                raise ValueError(f"分块文件 {chunk_file.name} 读不出来（{exc}），不改用其他名单") from exc

        # 若分块超出 100 (全盘 14,897 标的按 100/批扩展)
        try:
            from financial_core.engines.tiered_universe_manager import TieredUniverseManager
            tum = TieredUniverseManager.get_instance()
            tum.load_universe()
            all_recs = list(tum._us_companies.values()) + list(tum._jp_companies.values())
            start_idx = (chunk_num - 1) * 100
            end_idx = start_idx + 100
            batch = all_recs[start_idx:end_idx]
            for r in batch:
                clean_t = r.ticker.split(":")[-1].strip().upper()
                universe[clean_t] = {
                    "ticker": clean_t,
                    "name": r.company_name,
                    "company_name": r.company_name,
                    "market": r.market,
                    "category": f"chunk_{chunk_num:03d}",
                    "industry": r.industry or r.sector,
                    "price": None,
                    "currency": "USD" if r.market == "US" else "JPY",
                }
        except Exception:
            pass

        return universe

    def collect_chunk(
        self,
        chunk_num: int,
        dry_run: bool = False,
        max_workers: Optional[int] = None,
        chunk_size: int = 50,
    ) -> BatchCollectionResult:
        """执行单个分块 (Chunk) 的多表并发采集与归档，并更新断点续传检查点."""
        chunk_universe = self.load_chunk_universe(chunk_num)
        if not chunk_universe:
            raise ValueError(f"分块 chunk_{chunk_num:03d} 未找到有效标的数据")

        # 针对该分块切片为安全子分片 (每表 40~50 只)
        shards = self.create_shards(
            universe=chunk_universe,
            chunk_size=chunk_size,
            by_category=False,
        )

        # 执行并发拉取
        result = self.collect_all(
            shards=shards,
            dry_run=dry_run,
            max_workers=max_workers,
        )

        # 更新检查点
        # 有分片失败的分块不登记完成；下一个待采分块是编号最小的未完成分块（失败的会被重采）
        checkpoint = self.get_stream_chunk_status()
        comp_set = set(checkpoint.get("completed_chunks", []))
        if result.failed_shards == 0:
            comp_set.add(chunk_num)
        checkpoint["completed_chunks"] = sorted(comp_set)
        checkpoint["last_processed_chunk"] = chunk_num
        checkpoint["next_chunk_to_process"] = next(n for n in range(1, len(comp_set) + 2) if n not in comp_set)

        # 记录分块收据
        chunk_records = checkpoint.setdefault("chunk_records", {})
        chunk_records[f"chunk_{chunk_num:03d}"] = {
            "chunk_number": chunk_num,
            "item_count": len(chunk_universe),
            "successful_tickers": result.successful_tickers,
            "failed_tickers": result.failed_tickers,
            "failed_shards": result.failed_shards,
            "completed": result.failed_shards == 0,
            "elapsed_seconds": round(result.elapsed_seconds, 2),
            "completed_at": datetime.now(timezone.utc).isoformat(),
            "receipt_file": result.receipt_file,
            "dry_run": dry_run,
        }

        # 统计总已归档数
        total_archived = sum(r.get("successful_tickers", 0) for r in chunk_records.values())
        checkpoint["total_tickers_archived"] = total_archived

        self._save_stream_chunk_checkpoint(checkpoint)
        return result

    def stream_collect_chunks(
        self,
        start_chunk: int = 1,
        end_chunk: int = 5,
        dry_run: bool = False,
        max_workers: Optional[int] = None,
        chunk_delay: float = 0.2,
    ) -> Dict[str, Any]:
        """流式分批并发采集主管道 (Chunk-and-Stream 流水线)."""
        start_time = time.time()
        processed_chunks: List[int] = []
        chunk_results: List[Dict[str, Any]] = []
        total_collected = 0
        total_failed = 0
        overall_errors: List[str] = []

        for c_num in range(start_chunk, end_chunk + 1):
            try:
                res = self.collect_chunk(
                    chunk_num=c_num,
                    dry_run=dry_run,
                    max_workers=max_workers,
                )
                processed_chunks.append(c_num)
                total_collected += res.successful_tickers
                total_failed += res.failed_tickers
                if res.errors:
                    overall_errors.extend(res.errors)
                chunk_results.append({
                    "chunk": c_num,
                    "status": "success",
                    "tickers_collected": res.successful_tickers,
                    "elapsed_seconds": round(res.elapsed_seconds, 2),
                    "receipt_file": res.receipt_file,
                })
            except Exception as e:
                total_failed += 1
                overall_errors.append(f"分块 chunk_{c_num:03d} 异常: {e}")
                chunk_results.append({
                    "chunk": c_num,
                    "status": "failed",
                    "error": str(e),
                })
            if chunk_delay > 0 and c_num < end_chunk:
                time.sleep(chunk_delay)

        elapsed = time.time() - start_time
        return {
            "pipeline": "chunk_and_stream_quote_collector",
            "start_chunk": start_chunk,
            "end_chunk": end_chunk,
            "processed_chunks": processed_chunks,
            "total_chunks_processed": len(processed_chunks),
            "total_tickers_collected": total_collected,
            "total_tickers_failed": total_failed,
            "elapsed_seconds": round(elapsed, 2),
            "chunk_results": chunk_results,
            "errors": overall_errors,
            "checkpoint": self.get_stream_chunk_status(),
        }

    # =========================================================================
    # 美日全量 14,897 家上市公司全息固化抽取管线 (Solidified Full Universe)
    # =========================================================================

    def get_full_universe_records(self, market: str = "ALL") -> Dict[str, Dict[str, Any]]:
        """固化加载美日全量资产池（美股 10,450 家 + 日股 4,447 家 = 共 14,897 家上市主体）."""
        from financial_core.engines.tiered_universe_manager import TieredUniverseManager
        tum = TieredUniverseManager.get_instance()
        tum.load_universe()

        records: Dict[str, Dict[str, Any]] = {}
        m_upper = market.upper().strip()

        # 美股 SEC EDGAR 全量
        if m_upper in ("ALL", "US"):
            from financial_core.engines.universe_filter_engine import classify_us_ticker
            us_items = list(tum._us_companies.items())
            us_items.sort(key=lambda kv: (0 if classify_us_ticker(kv[0], kv[1].company_name) == "common_or_etf" else 1))
            for t, rec in us_items:
                records[t] = {
                    "ticker": t,
                    "name": rec.company_name,
                    "company_name": rec.company_name,
                    "market": "US",
                    "category": rec.tier,
                    "cik": rec.cik,
                    "currency": "USD",
                    "price": None,
                    "has_filing": rec.has_local_filing,
                }

        # 日股 JPX 东证全市场
        if m_upper in ("ALL", "JP"):
            from financial_core.engines.universe_filter_engine import classify_jp_ticker
            jp_items = list(tum._jp_companies.items())
            jp_items.sort(key=lambda kv: (0 if classify_jp_ticker(kv[1].jpx_code or kv[0]) == "common_or_etf" else 1))
            for t, rec in jp_items:
                clean_t = rec.ticker.split(":")[-1]
                records[clean_t] = {
                    "ticker": clean_t,
                    "name": rec.company_name,
                    "company_name": rec.company_name,
                    "market": "JP",
                    "category": rec.tier,
                    "jpx_code": rec.jpx_code,
                    "currency": "JPY",
                    "price": None,
                    "industry": rec.industry or rec.sector,
                    "has_filing": rec.has_local_filing,
                }

        return records

    def create_full_universe_shards(
        self,
        chunk_size: int = 50,
        market: str = "ALL",
    ) -> List[SheetShard]:
        """将全盘万家上市主体（14,897 家）切分为符合 Google Sheets 安全公式阈值（<=50/表）的分片矩阵."""
        full_uni = self.get_full_universe_records(market=market)
        shards: List[SheetShard] = []
        items = list(full_uni.items())
        total_items = len(items)

        for i in range(0, total_items, chunk_size):
            chunk = items[i : i + chunk_size]
            shard_idx = (i // chunk_size) + 1
            mkt_label = market.lower()
            shard_id = f"shard_{shard_idx:03d}_full_{mkt_label}"
            sheet_name = f"Shard_{shard_idx:03d}"
            shard_title = f"全量美日资产池分片 {shard_idx} ({len(chunk)} 只标的)"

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

        return shards

    def stream_collect_full_universe(
        self,
        market: str = "ALL",
        chunk_size: int = 50,
        max_workers: Optional[int] = None,
        dry_run: bool = False,
        chunk_delay: float = 0.05,
        limit_chunks: Optional[int] = None,
        on_progress: Optional[Callable[[int, int, Dict[str, Any]], None]] = None,
    ) -> Dict[str, Any]:
        """全盘美日万家上市公司固化流式分批采集主管道."""
        start_time = time.time()
        all_shards = self.create_full_universe_shards(chunk_size=chunk_size, market=market)
        target_shards = all_shards[:limit_chunks] if limit_chunks else all_shards
        total_shards = len(target_shards)

        successful_shards = 0
        failed_shards = 0
        total_tickers_collected = 0
        total_tickers_failed = 0
        errors: List[str] = []
        shard_summaries: List[Dict[str, Any]] = []

        workers = max_workers or self.max_workers
        checkpoint = self.get_stream_chunk_status()
        completed_shards = set(checkpoint.get("completed_shards", []))

        for s_idx, shard in enumerate(target_shards, start=1):
            try:
                res = self.collect_all(
                    shards=[shard],
                    dry_run=dry_run,
                    max_workers=workers,
                )
                # collect_all 把分片失败记在结果里而不抛出；失败的分片如实计入失败、不登记完成
                shard_ok = res.failed_shards == 0
                if shard_ok:
                    successful_shards += 1
                    completed_shards.add(shard.shard_id)
                else:
                    failed_shards += 1
                total_tickers_collected += res.successful_tickers
                total_tickers_failed += res.failed_tickers
                if res.errors:
                    errors.extend(res.errors)

                checkpoint["completed_shards"] = sorted(list(completed_shards))
                checkpoint["last_processed_shard"] = shard.shard_id
                checkpoint["total_tickers_archived"] = total_tickers_collected
                if s_idx % 10 == 0 or s_idx == total_shards:
                    self._save_stream_chunk_checkpoint(checkpoint)

                summary = {
                    "shard_index": s_idx,
                    "shard_id": shard.shard_id,
                    "status": "success" if shard_ok else "failed",
                    "collected": res.successful_tickers,
                    "failed": res.failed_tickers,
                    "elapsed": round(res.elapsed_seconds, 2),
                }
                if not shard_ok:
                    summary["error"] = res.errors[0] if res.errors else "原因未记录"
                shard_summaries.append(summary)

                if on_progress:
                    try:
                        on_progress(s_idx, total_shards, summary)
                    except Exception:
                        pass
            except Exception as e:
                failed_shards += 1
                err_msg = f"全量分片 {shard.shard_id} 抽取失败: {e}"
                errors.append(err_msg)
                shard_summaries.append({
                    "shard_index": s_idx,
                    "shard_id": shard.shard_id,
                    "status": "failed",
                    "error": str(e),
                })

            if chunk_delay > 0 and s_idx < total_shards:
                time.sleep(chunk_delay)

        elapsed = time.time() - start_time
        now_iso = datetime.now(timezone.utc).isoformat()

        # 固化全量执行报告
        full_report = {
            "pipeline": "full_universe_solidified_collector",
            "market": market,
            "total_universe_tickers": len(self.get_full_universe_records(market=market)),
            "total_shards": total_shards,
            "successful_shards": successful_shards,
            "failed_shards": failed_shards,
            "total_tickers_collected": total_tickers_collected,
            "total_tickers_failed": total_tickers_failed,
            "elapsed_seconds": round(elapsed, 2),
            "completed_at": now_iso,
            "dry_run": dry_run,
            "errors": errors[:50],
        }

        report_file = self.manifest_dir / f"full_universe_solidified_receipt_{market.lower()}.json"
        report_file.write_text(json.dumps(full_report, indent=2, ensure_ascii=False), encoding="utf-8")

        checkpoint["completed_shards"] = sorted(list(completed_shards))
        checkpoint["total_tickers_archived"] = total_tickers_collected
        checkpoint["last_stream_run_completed_at"] = now_iso
        self._save_stream_chunk_checkpoint(checkpoint)

        return full_report



def main():
    """CLI 命令行入口."""
    parser = argparse.ArgumentParser(description="Google Sheets 多表并发行情收集与分片调度器")
    parser.add_argument("--status", action="store_true", help="查看当前分片、模板与底账全景状态")
    parser.add_argument("--generate-templates", action="store_true", help="生成全分片 CSV 模板至 data/google-finance/templates/")
    parser.add_argument("--chunk-size", type=int, default=40, help="每张表/分片的标的容纳上限 (默认 40)")
    parser.add_argument("--workers", type=int, default=4, help="并发 Worker 线程数 (默认 4)")
    parser.add_argument("--basket", type=str, default=None, help="目标资产分类篮子 (例如 core_etfs, tech_ai, gold_metals)")
    parser.add_argument("--tickers", type=str, default=None, help="指定标的代码列表 (逗号分隔，如 NVDA,AAPL,7203)")
    parser.add_argument("--dry-run", action="store_true", help="本地仿真并发执行模式 (零网络，验证并发吞吐与归档)")
    parser.add_argument("--import-file", type=str, default=None, help="导入外部导出的 Google Sheet CSV 文件")
    parser.add_argument("--stream", action="store_true", help="启动流式分批并发采集管线 (Chunk-and-Stream Option 1)")
    parser.add_argument("--start-chunk", type=int, default=1, help="流式采集起始分块编号 (默认 1)")
    parser.add_argument("--end-chunk", type=int, default=5, help="流式采集终止分块编号 (默认 5)")
    parser.add_argument("--chunk", type=int, default=None, help="仅采集单个指定分块编号 (如 --chunk 1)")
    parser.add_argument("--stream-status", action="store_true", help="查看流式分批采集当前全局检查点与入账进度")
    parser.add_argument("--full-universe", action="store_true", help="固化抽取美日全量标的 (覆盖 14,897 家上市公司)")
    parser.add_argument("--market", type=str, default="ALL", choices=["ALL", "US", "JP"], help="指定市场 (ALL / US / JP)")
    parser.add_argument("--limit-chunks", type=int, default=None, help="限制抽取的分片数 (默认抽取全量)")

    args = parser.parse_args()

    # 演练写到项目内演练目录（已被 git 忽略），绝不写正式行情目录
    rehearsal_root = PROJECT_ROOT / ".cache" / "rehearsal" / "data" if args.dry_run else None
    collector = ConcurrentSheetsQuoteCollector(max_workers=args.workers, data_root=rehearsal_root)
    if rehearsal_root is not None:
        print(f"[演练] 仿真行情写入 {rehearsal_root.relative_to(PROJECT_ROOT).as_posix()}，不进入正式行情目录")

    if args.full_universe:
        print("\n" + "=" * 90)
        print("🌐 启动美日全量上市公司全息固化抽取管线 (Full Multi-Thousand Enterprise Universe)")
        print(f"- 目标市场: {args.market.upper()}")
        print(f"- 分片大小: {args.chunk_size} 只/表")
        print(f"- 限制分片: {args.limit_chunks or '全量抽取'}")
        print(f"- 执行模式: {'纯本地计算仿真 (0-Token Dry Run)' if args.dry_run else '生产并发采集调度'}")
        print("=" * 90)
        full_res = collector.stream_collect_full_universe(
            market=args.market,
            chunk_size=args.chunk_size,
            max_workers=args.workers,
            dry_run=args.dry_run,
            limit_chunks=args.limit_chunks,
        )
        print("\n" + "=" * 90)
        print("🎯 全量标的抽取完成！")
        print(f"- 处理分片: {full_res['successful_shards']}/{full_res['total_shards']} 个分片")
        print(f"- 标的入账: {full_res['total_tickers_collected']} 条权威报价已归档落盘")
        print(f"- 调度耗时: {full_res['elapsed_seconds']:.2f} 秒")
        print(f"- 产物收据: data/google-finance/manifests/full_universe_solidified_receipt_{args.market.lower()}.json")
        print("\n" + get_data_readiness_banner())
        print("=" * 90 + "\n")
        return

    if args.stream_status:
        cp = collector.get_stream_chunk_status()
        print("\n" + "=" * 90)
        print("【全盘流式分批并发采集 (Chunk-and-Stream) 检查点总览】")
        print(f"- 全盘可用分块数: {cp['total_chunks_available']} 个 Chunks (覆盖 14,897 家上市公司)")
        print(f"- 已完成采集分块: {cp['completed_chunks_count']} 个 (编号: {cp['completed_chunks']})")
        print(f"- 已落盘权威标的: {cp['total_tickers_archived']} 条行情")
        print(f"- 最近采集时间: {cp.get('last_run_at') or '未启动'}")
        print(f"- 下一个待采集分块: chunk_{cp['next_chunk_to_process']:03d}")
        print("=" * 90 + "\n")
        return

    if args.stream:
        print("\n" + "=" * 90)
        print(f"🌊 启动全盘流式分批并发采集管线 (Chunk-and-Stream Option 1)")
        print(f"- 目标分块区间: chunk_{args.start_chunk:03d} ~ chunk_{args.end_chunk:03d}")
        print(f"- 并发 Worker 线程: {args.workers} 个")
        print(f"- 执行模式: {'纯本地计算仿真 (0-Token Dry Run)' if args.dry_run else '生产并发采集调度'}")
        print("=" * 90)
        stream_res = collector.stream_collect_chunks(
            start_chunk=args.start_chunk,
            end_chunk=args.end_chunk,
            dry_run=args.dry_run,
            max_workers=args.workers,
        )
        print("\n" + "=" * 90)
        print(f"🎯 流式分批并发采集完成！")
        print(f"- 已处理分块: {stream_res['total_chunks_processed']} 个 ({stream_res['processed_chunks']})")
        print(f"- 成功落盘标的: {stream_res['total_tickers_collected']} 条权威报价")
        print(f"- 失败标的数: {stream_res['total_tickers_failed']}")
        print(f"- 总流式耗时: {stream_res['elapsed_seconds']:.2f} 秒")
        cp = stream_res['checkpoint']
        print(f"- 全局总归档标的: {cp['total_tickers_archived']} 条 (累计完成 {cp['completed_chunks_count']} 个 Chunks)")
        print("\n" + get_data_readiness_banner())
        print("=" * 90 + "\n")
        return

    if args.chunk is not None:
        print("\n" + "=" * 90)
        print(f"📦 启动指定分块并发采集: chunk_{args.chunk:03d}")
        print(f"- 执行模式: {'纯本地计算仿真 (0-Token Dry Run)' if args.dry_run else '生产并发采集调度'}")
        print("=" * 90)
        chunk_res = collector.collect_chunk(
            chunk_num=args.chunk,
            dry_run=args.dry_run,
            max_workers=args.workers,
        )
        print(f"🎯 分块 chunk_{args.chunk:03d} 采集完成！成功: {chunk_res.successful_tickers}, 耗时: {chunk_res.elapsed_seconds:.2f}s")
        print(f"📄 收据: {chunk_res.receipt_file}")
        print("\n" + get_data_readiness_banner())
        print("=" * 90 + "\n")
        return

    if args.status:
        st = collector.get_status_overview()
        print("\n" + "=" * 90)
        print("【Google Sheets 多表并发采集状态总览】")
        print(f"- 资产池标的数: {st['total_universe_tickers']} 只")
        print(f"- 分片工作表数: {st['shards_count']} 个 (每表 30~50 只标的)")
        print(f"- 本地模板已就绪: {st['templates_generated']} 个 CSV 文件 (Manifest: {'已就绪' if st['manifest_ready'] else '未生成'})")
        print(f"- Google Sheets MCP 状态: {'已激活' if st['google_mcp_enabled'] else '未启用/需宿主连接'}")
        print("\n分片明细:")
        for s in st["shards_breakdown"]:
            print(f"  • [{s['shard_id']}] {s['shard_title']}: {s['item_count']} 只标的, 单元格范围 {s['range_a1']}")
        print("\n" + st["data_readiness"]["banner_text"])
        print("=" * 90 + "\n")
        return

    if args.generate_templates:
        shards = collector.create_shards(chunk_size=args.chunk_size)
        res = collector.export_templates(shards=shards)
        print("\n" + "=" * 90)
        print(f"✅ 成功生成 {res['total_shards']} 个分片工作表模板！")
        print(f"📁 输出目录: {res['output_dir']}")
        print(f"📄 清单文件: {res['manifest_file']}")
        print("💡 您可将这些 CSV 上传至 Google Drive 直接转换为 Google Sheets，由 GOOGLEFINANCE 批量并发计算！")
        print("=" * 90 + "\n")
        return

    if args.import_file:
        import_path = Path(args.import_file)
        res = collector.import_csv_export(import_path)
        print("\n" + "=" * 90)
        print(f"📥 成功自 {res['imported_file']} 导入并归档 {res['imported_count']} 条行情！")
        if res["errors"]:
            print(f"⚠️ 入账错误 ({len(res['errors'])}):")
            for err in res["errors"][:5]:
                print(f"  - {err}")
        print("=" * 90 + "\n")
        return

    # 确定资产范围
    tickers_filter = [t.strip().upper() for t in args.tickers.split(",")] if args.tickers else None
    universe_filtered = dict(REPLENISHMENT_UNIVERSE)
    if args.basket and args.basket in BASKET_DEFINITIONS:
        universe_filtered = {k: v for k, v in universe_filtered.items() if v.get("category") == args.basket}

    shards = collector.create_shards(
        universe=universe_filtered,
        chunk_size=args.chunk_size,
        tickers_filter=tickers_filter,
    )

    print("\n" + "=" * 90)
    print(f"🚀 启动 Google Sheets 多表并发行情收集调度器")
    print(f"- 目标分片数: {len(shards)} 个工作表")
    print(f"- 并发 Worker 线程: {args.workers} 个")
    print(f"- 执行模式: {'本地纯计算仿真 (0-Token Dry Run)' if args.dry_run else '实时/离线混合调度'}")
    print("=" * 90)

    result = collector.collect_all(
        shards=shards,
        dry_run=args.dry_run,
        max_workers=args.workers,
    )

    print("\n" + "=" * 90)
    print(f"🎯 并发采集完成！")
    print(f"- 分片状态: {result.successful_shards}/{result.total_shards} 成功 ({result.failed_shards} 失败)")
    print(f"- 标的入账: {result.successful_tickers}/{result.total_tickers} 条权威行情已落盘归档")
    print(f"- 调度耗时: {result.elapsed_seconds:.2f} 秒")
    print(f"- 归档收据: {result.receipt_file}")
    if result.errors:
        print(f"⚠️ 遇到错误 ({len(result.errors)}):")
        for err in result.errors[:5]:
            print(f"  - {err}")
    print("\n" + get_data_readiness_banner())
    print("=" * 90 + "\n")


if __name__ == "__main__":
    main()

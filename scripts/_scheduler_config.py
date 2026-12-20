"""终端任务队列。SQLite 保留每次运行，工作线程与浏览器连接独立。"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import logging
import math
from pathlib import Path
import re
import sqlite3
from statistics import fmean
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
import uuid

from data_ingestion.core import Archive, encode, project_path
from finance_tools.events_and_verification.event_radar_collector import EventRadarCollector, RadarDatabaseManager
from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine
from financial_core.engines.market_reconciliation_engine import MarketReconciliationEngine
from financial_core.engines.universe_filter_engine import (
    classify_jp_ticker,
    classify_us_ticker,
    to_yahoo_symbol,
)
from financial_reporting.task_registry import load_task_registry
from scripts.ingest_data import read, run_plan

PROJECT_ROOT = Path(__file__).resolve().parent.parent

TOKYO = timezone(timedelta(hours=9))
NEW_YORK = ExchangeCalendarEngine.get_market_tz("US")
# 开盘前采集窗口：每个交易日从这一刻（交易所当地时间）起到开盘为止，该市场的日线采集任务到期。
# 起点是任务排程参数，不是市场时段；窗口的终点就是开盘时刻，它与时区都取自交易所日历。
DAILY_COLLECT_WINDOW_START = {"US": 800, "JP": 730}
MARKET_SESSIONS = {
    market: (ExchangeCalendarEngine.get_market_tz(market), start, ExchangeCalendarEngine.regular_open_clock(market))
    for market, start in DAILY_COLLECT_WINDOW_START.items()
}
# 任务清单只在 config/scheduler_tasks.json 定义一次；下面几个名字是它的几种查法，供调度器各处沿用
TASK_REGISTRY = load_task_registry()
TASKS = {task.id: (task.name, task.schedule) for task in TASK_REGISTRY.tasks}
COLLECTION_TASKS = tuple(task.id for task in TASK_REGISTRY.tasks if task.track == "collection")
AUTOMATIC_TASKS = {task.id for task in TASK_REGISTRY.tasks if task.automatic}
TASK_METADATA = {task.id: task.public() for task in TASK_REGISTRY.tasks}
REFRESH_DOMAINS_PATH = PROJECT_ROOT / "config" / "terminal_refresh_domains.json"


def refresh_domains(task: str) -> Optional[List[str]]:
    """任务完成后哪类数据变了（推送给前端，各页按需刷新）；查不到返回 None，前端按全部数据处理。"""
    cfg = json.loads(REFRESH_DOMAINS_PATH.read_text(encoding="utf-8"))
    dimension = TASK_METADATA.get(task, {}).get("dimension")
    return cfg["dimension_domains"].get(dimension) or cfg["task_domains"].get(task)


BENCHMARKS = {
    "US": ("SPY", "QQQ", "DIA", "IWM", "SMH", "^VIX"),
    "JP": ("1306.T", "^N225"),
}

_UNIVERSE_CODES_CACHE: Dict[str, Tuple[int, List[str]]] = {}


def market_symbols(market):
    """按交易代码去重。保留原代码作为日志和归档索引（带 mtime 缓存）."""
    rel = "data/universe/sec_company_tickers.json" if market == "US" else "data/universe/jpx_company_tickers.json"
    fp = project_path(rel)
    try:
        mtime = fp.stat().st_mtime_ns
    except OSError:
        mtime = 0
    cached = _UNIVERSE_CODES_CACHE.get(market)
    if cached and cached[0] == mtime:
        return cached[1]
    if market == "US":
        rows = read(rel).values()
        codes = (str(row.get("ticker") or "").strip().upper() for row in rows)
    else:
        rows = read(rel)
        codes = (str(row.get("code") or row.get("ticker") or "").strip().upper().removeprefix("TYO:")
                 for row in rows)
    res = sorted(set(codes) - {""})
    _UNIVERSE_CODES_CACHE[market] = (mtime, res)
    return res


def provider_symbol(market, code):
    if market == "JP":
        return f"{code}.T" if re.fullmatch(r"[0-9A-Z]{4}", code) else None
    return code.replace(".", "-") if re.fullmatch(r"[A-Z0-9]+(?:[.-][A-Z0-9]+)*", code) else None


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def due_slots(now):
    """在各市场当地盘前窗口补跑，交易日期按各市场当地日期去重。"""
    local = now.astimezone(TOKYO)
    # 每日研报已并入收盘后流水线（US_CLOSE / JP_CLOSE），US_BRIEFING / JP_BRIEFING 只供手动补跑
    yield "OFFICIAL_NEWS", local.strftime("%Y-%m-%dT%H")
    for market, (zone, start, end) in MARKET_SESSIONS.items():
        session = now.astimezone(zone)
        clock = session.hour * 100 + session.minute
        if session.weekday() < 5 and start <= clock < end and ExchangeCalendarEngine.is_trading_day(market, session.date()):
            yield f"{market}_DAILY", session.date().isoformat()
    if 1 <= local.weekday() <= 5 and local.hour >= 8:
        yield "STOCK_SCREENING", local.date().isoformat()
    yield "INDICATOR_UPDATE", local.strftime("%Y-%m-%dT%H")
    yield "INCREMENTAL_COLLECT", local.strftime("%Y-%m-%dT%H")
    yield "QUOTE_COLLECT", local.strftime("%Y-%m-%dT%H")
    yield "FULL_UNIVERSE_COLLECT", local.strftime("%Y-%m-%dT%H")
    yield from close_slots(now)


def close_slots(now):
    """收盘后流水线：收盘 30 分钟后起每个当地整点一个槽，失败自然在下个整点重试（当日是否已完成由排队方核对）。"""
    from scripts.market_close_pipeline import close_slot

    for market in ("US", "JP"):
        hit = close_slot(market, now)
        if hit:
            yield f"{market}_CLOSE", hit[1]


def briefing_slots(now):
    """deprecated：日报已由收盘后流水线生成，本函数不再参与自动排队；保留供手动补跑时推算目标交易日。

    东京定时槽映射至对应市场的交易日期，收盘后重启可补跑同一槽。"""
    local = now.astimezone(TOKYO)
    for market, hour, day in (("US", 7, local.date() - timedelta(days=1)), ("JP", 16, local.date())):
        if local.hour >= hour and ExchangeCalendarEngine.is_trading_day(market, day):
            yield f"{market}_BRIEFING", day.isoformat()


def catchup_daily_slots(now):
    """跨时段自动补偿归档：服务在任意时间运行，只要最新闭市交易日未补齐核心日线即自动入队。"""
    target_days = {}
    for market, (zone, _start, _end) in MARKET_SESSIONS.items():
        session = now.astimezone(zone)
        target_day = ExchangeCalendarEngine.resolve_target_trading_day(market, session).isoformat()
        target_days[market] = target_day
        yield f"{market}_DAILY", f"sync:{target_day}"
    # 每小时行情由 due_slots 的整点槽负责（服务运行时每小时无条件入队），此处不再重复生成 sync 槽，避免每小时双触发、消耗双倍额度
    yield "STOCK_SCREENING", f"sync:{target_days.get('US', '')}_{target_days.get('JP', '')}"


